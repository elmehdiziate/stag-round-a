"""Learn the Work Contract approvers (job 4) from approved history.

Each company's approvers have unwritten habits: whether written policy or daily habit names the reviewer,
whether they always add a deadline trigger, how much autonomy they allow, how strict they are on evidence.
A hidden company shows its habits in its own approved history (context/approver/approved_job4.jsonl).

Method (meta-learning across companies):
  * step features: what the step is (mode, kind of work, tags, rules naming it, object, unit...)
  * candidate reviewers for the step: none, habit (the log's approver), policy (the written rule), owner,
    head, deputy, team lead. The reviewer field becomes "which candidate does this approver choose".
  * company-habit features: statistics of the company's own approved history computed the same way
    (share of reviewers that follow policy vs habit, share of deadline triggers, autonomy mix, ...).
  * one gradient-boosted classifier per field, trained on the 14 training companies' approved live contracts.
At run time the model reads a hidden company's history statistics and applies that company's habits.

python -m stag2.learn4   -> stag2/models/job4.pkl
"""
import glob, json, os, pickle, re, statistics
import numpy as np

MODES = ["automate", "augment", "humanize"]
FAMS = ["intake", "verification", "data_entry", "calculation", "approval", "communication", "reconciliation", "scheduling", "exception_handling"]
RTYPES = ["none", "policy", "habit", "owner", "head", "deputy", "lead", "other"]
EVID = ["any", "observed", "certified"]


def policy_map(S):
    """(dept, family) -> reviewer role named by a written policy rule."""
    V = S["RD"].__class__.__module__ and __import__("stag2.reader", fromlist=["V"]).V
    out = {}
    titles = sorted(((r["title"], r["id"]) for r in S["C"]["roles"]), key=lambda x: -len(x[0]))
    for r in S["rules"]:
        if r["source"] != "policy": continue
        t = r["text"]; low = t.lower()
        dept = next((d["id"] for d in sorted(S["C"]["depts"], key=lambda d: -len(d["name"])) if d["name"].lower() in low), None)
        fam = next((f for f, w in sorted(V["fam_word"].items(), key=lambda kv: -len(kv[1])) if w in low), None)
        role = None; pos = 10 ** 9
        for ti, rid in titles:
            i = t.find(ti)
            if i >= 0 and not any(ti != t2 and ti in t2 and t.find(t2) <= i < t.find(t2) + len(t2) for t2, _ in titles if t.find(t2) >= 0):
                if rid.split("-")[0] == dept or role is None: role = rid
        if dept and fam and role: out[(dept, fam)] = role
    return out


def candidates(S, x, pol):
    d = S["dept"].get(x["own"]) or (x["own"] or "D1-").split("-")[0]
    fam = S["V"]["family"].get(x["c"][0]) if x.get("c") else None
    return {"none": "NONE", "policy": pol.get((d, fam)), "habit": x.get("rev"), "owner": x.get("own"),
            "head": f"{d}-R5", "deputy": f"{d}-R4", "lead": f"{d}-R3"}


def rtype(S, x, pol, rv):
    if rv in (None, "NONE"): return "none"
    c = candidates(S, x, pol)
    for k in RTYPES[1:-1]:
        if c.get(k) == rv: return k
    return "other"


def group_runs(S):
    if "_grun" not in S:
        from .solver import group_of
        g = group_of(S); runs, own = {}, {}
        for src, y in S["info"].items():
            k = g.get(src, src); runs[k] = runs.get(k, 0) + (y.get("runs") or 0)
            o = own.setdefault(k, {}); o[y.get("own")] = o.get(y.get("own"), 0) + (y.get("runs") or 0)
        S["_grun"] = {src: runs[g.get(src, src)] for src in S["info"]}
        S["_gown"] = {src: max(own[g.get(src, src)], key=own[g.get(src, src)].get) for src in S["info"]}
    return S["_grun"], S["_gown"]


def step_feats(S, x, pol, sla):
    from .reader import V
    a, o = x["c"]; fam = V["family"].get(a); d = S["dept"].get(x["own"]) or ""
    sec = {dd["id"]: dd["secure"] for dd in S["C"]["depts"]}
    L = x.get("L") or []; runs = max(1, x.get("runs") or 0); back = sum(y["back"] for y in L) / runs
    c = candidates(S, x, pol); rank = lambda r: int(r.split("-R")[-1]) if r and "-R" in str(r) else 0
    f = [MODES.index(x["mode"]) if x.get("mode") in MODES else -1] + [int(fam == F) for F in FAMS]
    f += [int(t in (x.get("tags") or [])) for t in ("approval", "rekey", "handoff")]
    key = (x["pid"], x["c"])
    f += [int(key in S["regs"]), int(key in S["ctrls"]), int(o in V["amount"]), int(o in V["sensitive"]), int(bool(sec.get(d)))]
    instr = x.get("instr", "")
    f += [int(any(k in instr for k in ["judgement", "weigh the context", "case by case", "needs experience"])),
          int(any(k in instr for k in ["otherwise return it", "pass when every field", "standard rule", "fixed checklist"]))]
    f += [int(o in sla), max([y["wait"] for y in L] or [0]), back, rank(x.get("own")), int(bool(c["habit"])), rank(c["habit"]),
          int(bool(c["policy"])), rank(c["policy"]), int(bool(c["policy"]) and c["policy"] == c["habit"]), int(x.get("exception", False)),
          int(bool(c["habit"]) and c["habit"] == c["owner"]), int(bool(c["policy"]) and c["policy"] == c["owner"])]
    gr = group_runs(S)[0].get(x.get("src"), x.get("runs") or 0)
    lim = sla.get(o, 24); wait = max([y["wait"] for y in L] or [0])
    f += [gr, int(gr > 300), int("approval" in (x.get("tags") or []) and wait > lim)]
    return f


def company_feats(S, pol, sla):
    """Habits of this company's approvers, read from its own approved history."""
    hist = S["ctx"].get("approved_job4") or []
    cor = [c for c in S["ctx"].get("corrections", []) if c.get("job") == 4]
    if not hist and not cor: return [-1.0] * (len(RTYPES) + 4 + len(EVID) + 5 + 2)
    rows = []
    by = {}
    g = {}
    for r in S["ctx"].get("approved_job1", []): g[r["src"]] = r
    a3 = {r["src"]: r for r in S["ctx"].get("approved_job3", [])}
    a1 = {r["src"]: r for r in S["ctx"].get("approved_job1", [])}
    allinfo = S.get("info_all") or S["info"]
    for r in hist:
        x = allinfo.get(r["src"])
        if x:
            x = dict(x)
            if r["src"] in a3: x["mode"] = a3[r["src"]].get("mode"); x["keep"] = a3[r["src"]].get("keep")
            if r["src"] in a1: x["own"], x["rev"], x["tags"] = a1[r["src"]].get("owner"), a1[r["src"]].get("reviewer"), a1[r["src"]].get("tags") or []
            rows.append((x, r))
    n = max(1, len(rows))
    rt = [rtype(S, x, pol, r["reviewer"]) for x, r in rows]
    trig = lambda name: sum(name in (r.get("triggers") or []) for x, r in rows) / n
    out = [rt.count(k) / n for k in RTYPES]
    out += [sum(r.get("autonomy") == a for x, r in rows) / n for a in range(4)]
    out += [sum(r.get("evidence") == e for x, r in rows) / n for e in EVID]
    out += [trig(t) for t in ("deadline_risk", "missing_evidence", "amount_over_limit", "clearance_required", "sensitive_case")]
    # reviewer choice where policy and habit disagree: who wins?
    dis = [(x, r) for x, r in rows if candidates(S, x, pol)["policy"] and x.get("rev") and candidates(S, x, pol)["policy"] != x.get("rev")]
    out += [sum(r["reviewer"] == candidates(S, x, pol)["policy"] for x, r in dis) / max(1, len(dis)) if dis else -1.0]
    hv = [(x, r) for x, r in rows if (x.get("runs") or 0) > 150]
    out += [sum("deadline_risk" in (r.get("triggers") or []) for x, r in hv) / len(hv) if hv else -1.0]
    return out


TRIGS = ["deadline_risk", "missing_evidence", "amount_over_limit", "clearance_required", "sensitive_case"]


def features(S, x):
    if "_pol" not in S:
        S["_pol"] = policy_map(S); S["_cf"] = company_feats(S, S["_pol"], S["sla"])
    return step_feats(S, x, S["_pol"], S["sla"]) + S["_cf"]


def main():
    import sys; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    os.environ["STAG_NO_LEARN"] = "1"
    from stag2.solver import load, solve, V
    from sklearn.ensemble import HistGradientBoostingClassifier
    root = os.path.join(os.path.dirname(__file__), "..", "data", "train_alone")
    X, Y = [], {k: [] for k in ["rtype", "autonomy", "evidence", "level", "perf_agent"] + TRIGS}
    for co in sorted(glob.glob(f"{root}/*_J4")):
        S = load(co); out = solve(S, given_upto=4); S["V"] = V
        T = json.load(open(f"{co}/truth/job4.json")); mp = json.load(open(f"{co}/truth/map.json"))
        seen = set()
        for src, x in S["info"].items():
            c = mp["src"].get(src)
            if not c or c in seen or c not in T or mp["cid"][c]["kind"] != "live" or not x.get("keep"): continue
            seen.add(c); t = T[c]
            X.append(features(S, x))
            Y["rtype"].append(rtype(S, x, S["_pol"], t["reviewer"])); Y["autonomy"].append(t["autonomy"]); Y["evidence"].append(t["evidence"])
            Y["level"].append(t["level"]); Y["perf_agent"].append(int(t["performer"] == "AGENT"))
            for k in TRIGS: Y[k].append(int(k in (t["triggers"] or [])))
        print(co.split("/")[-1], len(X))
    X = np.array(X, dtype=float); models = {}
    for k, y in Y.items():
        m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, random_state=0).fit(X, np.array(y))
        models[k] = m; print(k, "train acc", round(m.score(X, np.array(y)), 3))
    os.makedirs(os.path.join(os.path.dirname(__file__), "models"), exist_ok=True)
    pickle.dump(models, open(os.path.join(os.path.dirname(__file__), "models", "job4.pkl"), "wb"))


if __name__ == "__main__":
    main()
