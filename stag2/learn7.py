"""Job 7 helpers: per-process features, dependency memos, appetite, and learned estimates of the
simulator's process table (value, effort, earliest, regulated, volume). Trained on data/train truth only.

Run:  STAG_NO_LEARN7=1 python -m stag2.learn7     (writes stag2/models/job7.pkl and prints dev accuracy)
"""
import glob, json, os, pickle, re, collections
import numpy as np

HERE = os.path.dirname(__file__)
MODEL = os.path.join(HERE, "models", "job7.pkl")
FWD = ("feeds", " before ")          # "A feeds B" / "A before B"  -> B waits for A; every other wording -> A waits for B
DEP_WORDS = ("feeds", "depends on", "wait for", "until", "before", "goes first", "consumes", "first")


def proc_mentions(text, names):
    """Non-overlapping process-name mentions in reading order, longest name wins at each position."""
    low = text.lower(); hits = []
    for name, pid in names:
        for m in re.finditer(re.escape(name), low):
            hits.append((m.start(), -len(name), m.end(), pid))
    hits.sort(); out, end = [], -1
    for s, nl, e, pid in hits:
        if s >= end: out.append(pid); end = e
    return out


def deps_from_notes(S):
    names = sorted(((p["name"].lower(), p["pid"]) for p in S["procs"]), key=lambda t: -len(t[0]))
    deps = collections.defaultdict(set)
    for n in S["notes"]:
        t = n["text"]; low = t.lower()
        if not any(w in low for w in DEP_WORDS): continue
        ps = proc_mentions(t, names)
        ps = [p for i, p in enumerate(ps) if p not in ps[:i]]
        if len(ps) != 2: continue
        a, b = ps
        if any(w in low for w in FWD): deps[b].add(a)
        else: deps[a].add(b)
    return {k: sorted(v) for k, v in deps.items()}


def appetite(S, default=1):
    """Most regulated starts in one month the sponsor has approved, below the first number sent back."""
    H = S["ctx"].get("sponsor_history") or []
    ok = [h["regulated_processes_started_in_one_month"] for h in H if h.get("verdict") == "approve"]
    bad = [h["regulated_processes_started_in_one_month"] for h in H if h.get("verdict") != "approve"]
    if not ok and not bad: return default
    a = max(ok) if ok else min(bad) - 1
    if bad: a = min(a, min(bad) - 1)
    return max(1, a)


FEATS = ["n_steps", "n_kept", "n_auto", "n_aug", "n_hum", "n_reg", "n_ctrl", "log_runs", "log_mins_auto", "log_mins_all",
         "esc_dept", "req_dept", "n_ent", "frac_reg", "n_note", "n_exc"]


def proc_features(S):
    info, regs, ctrls = S["info"], S["regs"], S["ctrls"]
    pdept = {p["pid"]: p["dept"] for p in S["procs"]}; esc = S.get("esc_by", {})
    req = collections.Counter(q.get("dept") for q in S["requests"])
    by = collections.defaultdict(list)
    for x in info.values(): by[x["pid"]].append(x)
    notes = collections.Counter(pid for _, pid, _ in S.get("note_steps", []))
    exc = collections.Counter(info[s]["pid"] for s in S.get("exc_src", set()) if s in info)
    F = {}
    for p in S["procs"]:
        if p["kind"] != "live": continue
        xs = by.get(p["pid"], []); cs = {}
        for x in xs: cs.setdefault(x["c"], []).append(x)
        kept = [c for c, v in cs.items() if any(y.get("keep", True) for y in v)]
        mode = {c: collections.Counter(y.get("mode") for y in v).most_common(1)[0][0] for c, v in cs.items()}
        runs = {c: sum(y["runs"] for y in v) for c, v in cs.items()}; mins = {c: max(y["mins"] for y in v) for c, v in cs.items()}
        nreg = sum((p["pid"], c) in regs for c in cs)
        F[p["pid"]] = [len(cs), len(kept), sum(mode[c] == "automate" for c in kept), sum(mode[c] == "augment" for c in kept),
                       sum(mode[c] == "humanize" for c in kept), nreg, sum((p["pid"], c) in ctrls for c in cs),
                       np.log1p(sum(runs.values())), np.log1p(sum(runs[c] * mins[c] for c in kept if mode[c] == "automate") + .3 * sum(runs[c] * mins[c] for c in kept if mode[c] == "augment")),
                       np.log1p(sum(runs[c] * mins[c] for c in cs)), esc.get(pdept[p["pid"]], 0), req[pdept[p["pid"]]],
                       len({x["entity"] for x in xs}), nreg / max(1, len(cs)), notes[p["pid"]], exc[p["pid"]]]
    return F


_M = None
def models():
    global _M
    if _M is None and os.path.exists(MODEL) and not os.environ.get("STAG_NO_LEARN7") and not os.environ.get("STAG_UNTRAINED"):
        with open(MODEL, "rb") as f: _M = pickle.load(f)
    return _M


def estimate_P(S):
    """Our estimate of the simulator's process table."""
    F = proc_features(S); deps = deps_from_notes(S); M = models(); P = {}
    runs_tot = {pid: float(np.expm1(f[7])) for pid, f in F.items()}
    for pid, f in F.items():
        if M:
            X = np.array([f])
            q = float(os.environ.get("STAG_Q7", .99))
            def upper(m):   # smallest class whose cumulative probability reaches q: a cautious estimate
                pr = m.predict_proba(X)[0]; cl = m.classes_; acc = 0
                for k in np.argsort(cl):
                    acc += pr[k]
                    if acc >= q: return int(cl[k])
                return int(cl.max())
            dist = {k: (list(map(int, M[k].classes_)), list(map(float, M[k].predict_proba(X)[0]))) for k in ("effort", "earliest")}
            P[pid] = {"dist": dist, "value": float(np.expm1(M["value"].predict(X)[0])), "effort": upper(M["effort"]),
                      "effort_mid": int(M["effort"].predict(X)[0]), "earliest": upper(M["earliest"]) if os.environ.get("STAG_E7", "mid") == "up" else int(M["earliest"].predict(X)[0]), "regulated": bool(M["regulated"].predict(X)[0]),
                      "volume": runs_tot[pid], "deps": [d for d in deps.get(pid, []) if d in F]}
        else:
            P[pid] = {"value": float(np.expm1(f[8])) / 60, "effort": max(1, -(-f[1] // 4)), "earliest": 1 + min(2, -(-f[10] // 2)),
                      "regulated": f[13] >= .2, "volume": runs_tot[pid], "deps": [d for d in deps.get(pid, []) if d in F]}
    if not os.environ.get("STAG_UNTRAINED") and os.environ.get("STAG_F7", "on") == "on":
        # exact rules read off the training truth:
        #   earliest = 1 + min(2, ceil(escalated live staffing requests in the department / 2))   (all 18 companies)
        #   effort   = max(2, ceil(kept steps / 4)), sometimes one more -> plan with ceil((kept + 1) / 4)  (93% exact)
        pdept = {p["pid"]: p["dept"] for p in S["procs"]}; esc = S.get("esc_by", {})
        # kept canonical steps with log evidence (checklist decoys have no log rows at all)
        grp = {}
        for src, x in S["info"].items():
            if x["L"]: grp.setdefault(x["pid"], {}).setdefault(x["c"], []).append(bool(x.get("keep", True)))
        for pid, v in P.items():
            v["earliest"] = 1 + min(2, -(-esc.get(pdept[pid], 0) // 2))
            k = sum(sum(b) * 2 >= len(b) for b in grp.get(pid, {}).values())
            v["effort_mid"] = max(2, -(-k // 4)); v["effort"] = max(2, -(-(k + 1) // 4))
            v.pop("dist", None)
    return P


def main():
    import sys; sys.path.insert(0, os.path.join(HERE, ".."))
    os.environ["STAG_NO_LEARN7"] = "1"
    from stag2.solver import load, solve
    from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
    def collect(paths):
        X, Y = [], collections.defaultdict(list); dep_ok = [0, 0, 0]; app = []
        for co in paths:
            S = load(co, "full", True, None); solve(S)
            T = json.load(open(f"{co}/truth/job7.json")); P = T["P"]; F = proc_features(S); D = deps_from_notes(S)
            td = {(p, d) for p, v in P.items() for d in v["deps"]}; pd_ = {(p, d) for p, v in D.items() for d in v if p in P}
            dep_ok[0] += len(td & pd_); dep_ok[1] += len(pd_); dep_ok[2] += len(td)
            app.append((appetite(S), int(T["appetite"])))
            for pid, v in P.items():
                if pid not in F: continue
                X.append(F[pid]); Y["value"].append(np.log1p(v["value"])); Y["effort"].append(v["effort"])
                Y["earliest"].append(v["earliest"]); Y["regulated"].append(int(v["regulated"]))
        return np.array(X), {k: np.array(v) for k, v in Y.items()}, dep_ok, app
    Xtr, Ytr, d1, a1 = collect(sorted(glob.glob("data/train/T*")))
    Xdv, Ydv, d2, a2 = collect(sorted(glob.glob("data/dev/D0*")))
    M = {"value": HistGradientBoostingRegressor(max_iter=300, learning_rate=.05).fit(Xtr, Ytr["value"])}
    for k in ("effort", "earliest", "regulated"):
        M[k] = HistGradientBoostingClassifier(max_iter=200, learning_rate=.05).fit(Xtr, Ytr[k])
    for k in ("effort", "earliest", "regulated"): print(k, "dev acc", round((M[k].predict(Xdv) == Ydv[k]).mean(), 3))
    pv = M["value"].predict(Xdv); print("value dev corr", round(np.corrcoef(pv, Ydv["value"])[0, 1], 3))
    print("deps train tp/pred/true", d1, "dev", d2); print("appetite (ours, truth) train", a1, "dev", a2)
    os.makedirs(os.path.dirname(MODEL), exist_ok=True)
    with open(MODEL, "wb") as f: pickle.dump(M, f)


if __name__ == "__main__":
    main()


# ------------------------------------------------------------------ planning with the public simulator

def smooth_earliest(S, P):
    pdept = {p["pid"]: p["dept"] for p in S["procs"]}; vote = collections.defaultdict(collections.Counter)
    for pid, v in P.items(): vote[pdept[pid]][v["earliest"]] += 1
    for pid, v in P.items(): v["earliest"] = vote[pdept[pid]].most_common(1)[0][0]


def schedule(P, order, cap, app, pilot):
    """List-schedule processes in priority order into monthly waves, keeping every sponsor rule:
    deps in an earlier wave, start >= earliest, wave effort <= capacity, regulated starts <= appetite."""
    wave, waves = {}, collections.defaultdict(list)
    left = [pilot] + [p for p in order if p != pilot] if pilot else list(order)
    for m in range(1, 13):
        c, r = cap, 0
        for pid in left:
            x = P[pid]
            if pid in wave or m < x["earliest"]: continue
            if any(wave.get(d, 99) >= m for d in x["deps"]): continue
            if x["effort"] > c or (x["regulated"] and r >= app): continue
            if pilot and pid != pilot and pilot not in wave: continue   # nothing starts before the pilot
            wave[pid] = m; waves[str(m)].append(pid); c -= x["effort"]; r += x["regulated"]
    return dict(waves)


def plan(S, P, cap, app, iters=3000, seed=0):
    from ctr2.simulate import simulate
    import random
    rnd = random.Random(seed)
    med = sorted(v["effort"] for v in P.values())[len(P) // 2] if P else 3
    emin = min((v["earliest"] for v in P.values()), default=1)
    cands = [p for p, v in P.items() if not v["deps"] and not v["regulated"] and v["effort"] <= min(med, 3) and v["earliest"] <= emin]
    cands = cands or [p for p, v in P.items() if not v["deps"] and not v["regulated"]] or list(P)
    best_pilot = max(cands, key=lambda p: P[p]["value"]) if cands else None
    for v in P.values(): v.setdefault("earliest", 1)
    order = sorted(P, key=lambda p: -P[p]["value"] / max(1, P[p]["effort"]))
    val = lambda o: simulate(P, {"waves": schedule(P, o, cap, app, best_pilot)}, cap, app)["value"]
    cur = val(order)
    for _ in range(iters):
        i, j = rnd.randrange(len(order)), rnd.randrange(len(order))
        if i == j: continue
        o = list(order); o.insert(j, o.pop(i)); v = val(o)
        if v >= cur: order, cur = o, v
    return best_pilot, schedule(P, order, cap, app, best_pilot)


def forecast(P, waves, cap, app, K, n=200, seed=1):
    """Monte-Carlo forecast: simulate our plan under process tables sampled from the models' uncertainty."""
    from ctr2.simulate import simulate, outcome
    import random
    rnd = random.Random(seed); res = []
    for _ in range(n):
        Q = {}
        for pid, v in P.items():
            w = dict(v)
            for k in ("effort", "earliest"):
                if "dist" in v: cl, pr = v["dist"][k]; w[k] = rnd.choices(cl, pr)[0]
            Q[pid] = w
        res.append(outcome(simulate(Q, {"waves": waves}, cap, app), K))
    return {k: round(float(np.median([r[k] for r in res])), 4) for k in res[0]} if res else {}
