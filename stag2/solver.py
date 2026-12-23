"""STAG Round A solver.

The company is first READ into a state (facts), then every job is SOLVED from that state.
Job 8 changes the state month by month (people leave, rules change, agents fail...) and solves again,
sending only the rows whose answer changed.

Reading (turning text into facts) goes through stag2.reader, which can use an open model or the
code fallback. Learned approver preferences come from stag2.learn (the company's own context folder).
"""
import collections, copy, datetime as dt, json, os, re, statistics
import numpy as np
from ctr2.simulate import simulate, outcome
from . import reader as R

V = R.V
KNOWN = R.KNOWN
CLEAR = ["otherwise return it", "pass when every field", "standard rule", "fixed checklist"]
JUDGE = ["judgement", "weigh the context", "case by case", "needs experience"]
NOTEONLY = ["isn't on any checklist", "nobody wrote this down", "unwritten step", "missing from the list"]
DAY0 = dt.date(2027, 1, 4)


def rd(p):
    if not os.path.exists(p): return []
    with open(p) as f: return json.load(f) if p.endswith(".json") else [json.loads(x) for x in f if x.strip()]


def wr(p, rows):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        if isinstance(rows, dict): json.dump(rows, f)
        else:
            for r in rows: f.write(json.dumps(r) + "\n")


def pdate(s):
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%Y%m%d", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%d.%m.%Y", "%m/%d/%Y"):
        try: return dt.datetime.strptime(str(s).strip(), f).date()
        except ValueError: pass
    return None


# ------------------------------------------------------------------ load + read

def load(co, arm="full", card=True, curve=None):
    """Raw inputs of one company. arm: off / on / full. curve: N first corrections only, no approved_job files."""
    S = {"co": co, "arm": arm, "card": card}
    S["C"] = rd(f"{co}/company.json"); S["procs"] = rd(f"{co}/processes.jsonl"); S["chk"] = rd(f"{co}/checklists.jsonl")
    S["notes"] = rd(f"{co}/notes.jsonl"); S["rules"] = rd(f"{co}/rules.jsonl"); S["people"] = rd(f"{co}/people.jsonl")
    S["agents"] = rd(f"{co}/agents.jsonl"); S["agent_logs"] = rd(f"{co}/agent_logs.jsonl"); S["items"] = rd(f"{co}/context_items.jsonl")
    S["requests"] = rd(f"{co}/requests.jsonl"); S["drafts"] = rd(f"{co}/planted/drafts.jsonl")
    S["raw_logs"] = {s["id"]: rd(f"{co}/logs/{s['id']}.jsonl") for s in S["C"]["systems"]}
    S["card_text"] = open(f"{co}/company_card.md").read() if card and os.path.exists(f"{co}/company_card.md") else ""
    ctx = {}
    if arm in ("on", "full"):
        for f in ("people_context.jsonl", "presentation_items.jsonl", "style_fit.json"):
            ctx[f.split(".")[0]] = rd(f"{co}/context/human/{f}")
    if arm == "full":
        for j in range(1, 7):
            ctx[f"approved_job{j}"] = [] if curve is not None else rd(f"{co}/context/approver/approved_job{j}.jsonl")
        cor = rd(f"{co}/context/approver/corrections.jsonl")
        ctx["corrections"] = sorted(cor, key=lambda r: r.get("seq", 0))[:curve] if curve is not None else cor
        ctx["sponsor_history"] = rd(f"{co}/context/approver/sponsor_history.jsonl")
    S["ctx"] = ctx
    S["given"] = {j: rd(f"{co}/given/job{j}.jsonl") for j in range(1, 7)} if os.path.isdir(f"{co}/given") else {}
    S["given7"] = rd(f"{co}/given/job7.json") if os.path.exists(f"{co}/given/job7.json") else {}
    # mutable facts that events can change
    S["leaving"] = {}            # person id -> month they leave (from events)
    S["failing"] = set()          # (agent id, family) that can no longer be trusted
    S["sys_map"] = {}             # old system -> new system
    S["fold"] = {}                # role id -> role it is folded into
    S["staff_approver"] = {}      # dept -> kind of staffing approver (from events)
    S["surge"] = {}               # rid -> new headcount
    S["extra_rules"] = []         # rules arriving as events
    return S


def read(S):
    """Turn text into facts: step concepts, log evidence, note features, rules, people facts."""
    C, procs, chk, notes, rules, people = S["C"], S["procs"], S["chk"], S["notes"], S["rules"] + S["extra_rules"], S["people"]
    RD = R.Reader(S)
    S["RD"] = RD
    tid = {r["title"].lower(): r["id"] for r in C["roles"]}; S["tid"] = tid
    S["dept"] = {r["id"]: r["dept"] for r in C["roles"]}
    S["kind"] = {p["pid"]: p["kind"] for p in procs}
    logs = {}; loose = {}   # loose: log rows whose step label could not be read, kept per (entity, process)
    for s in C["systems"]:
        rows = S["raw_logs"].get(s["id"], [])
        K = RD.layout(rows)
        if not K:
            for r in rows: loose.setdefault((r.get("entity"), r.get("process")), []).append(((None, None), None))
            continue
        sid = S["sys_map"].get(s["id"], s["id"])
        for r in rows:
            v = [r.get(k) for k in K]; c = RD.parse(str(v[0]))
            if None in c:
                loose.setdefault((r["entity"], r["process"]), []).append((c, {"sys": sid, "perf": RD.role(str(v[1])), "appr": RD.role(str(v[2])) if v[2] else None,
                    "manual": v[3] in (True, "Y", 1, "yes", "y", "true", "True"), "runs": v[4] or 0, "back": v[5] or 0, "amend": v[6] or 0, "wait": v[7] or 0, "mins": v[8] or 0}))
                continue
            logs.setdefault((r["entity"], r["process"], c), []).append({"sys": sid, "perf": RD.role(str(v[1])), "appr": RD.role(str(v[2])) if v[2] else None,
                "manual": v[3] in (True, "Y", 1, "yes", "y", "true", "True"), "runs": v[4] or 0, "back": v[5] or 0, "amend": v[6] or 0, "wait": v[7] or 0, "mins": v[8] or 0})
    S["logs"] = logs; S["loose_logs"] = loose
    feat = {}
    for n in notes:
        c = RD.parse(n["text"]); pid = RD.pid(n["text"])
        if pid and None not in c:
            feat.setdefault((pid, c), {"complaint": 0, "checkin": 0}); feat[(pid, c)][n["kind"] if n["kind"] in ("complaint", "checkin") else "checkin"] += 1
    S["feat"] = feat
    regs, ctrls, sla, exc = set(), set(), {}, set()
    for r in rules:
        c = RD.parse(r["text"]); pid = RD.pid(r["text"]); t = r["text"].lower()
        if pid and None not in c:
            (ctrls if RD.is_control(t) else regs).add((pid, c))
        if r["source"] == "sla" and c[1]:
            nums = re.findall(r"\d+", r["text"])
            if nums: sla[c[1]] = int(nums[0])
    S["regs"], S["ctrls"], S["sla"] = regs, ctrls, sla
    # people facts from notes
    true, hardno, gone, waive = {}, {}, {}, set()
    byname = {p["name"]: p["id"] for p in people}; rec = {p["id"]: p.get("free_hours") for p in people}
    for n in notes:
        low = n["text"].lower()
        if n["author"] and n["kind"] == "checkin":
            hrs = RD.true_hours(n["text"], rec.get(n["author"]))
            if hrs is not None: true[n["author"]] = hrs
            else:
                for f, w in V["fam_word"].items():
                    if w in low: hardno[n["author"]] = f
        for nm, pid in byname.items():
            if nm in n["text"]:
                if n["kind"] == "hr":
                    mm = re.search(r"month\s+(\d+)", low)
                    if mm and not RD.rumour(low): gone[pid] = int(mm.group(1))
                for rid in re.findall(r"RQ\d+", n["text"]): waive.add((pid, rid))
    S["true_cap"], S["hardno"], S["gone"], S["waive"] = true, hardno, gone, waive
    S["pctx"] = {r["id"]: r for r in S["ctx"].get("people_context", [])}
    return S


# ------------------------------------------------------------------ jobs

def resolve_step(S, pid, c):
    """Match a parsed (action, object) from a rule or note to a real step of the process. Unseen wording often
    breaks the action word but not the object, so when the exact pair is not a step, an object that names exactly
    one step of that process identifies it."""
    steps = S.setdefault("_steps", {})
    if not steps:
        for x in S["info"].values(): steps.setdefault(x["pid"], set()).add(x["c"])
    have = steps.get(pid, set())
    if c in have: return c
    if c[1] is None or os.environ.get("STAG_RESOLVE", "on") != "on": return None
    hit = [k for k in have if k[1] == c[1]]
    return hit[0] if len(hit) == 1 else None


def rekey(S):
    """After job 1 knows the real steps, re-read rules and notes with the object fallback."""
    RD = S["RD"]; S.pop("_steps", None)
    for r in S["rules"]:
        pid = RD.pid(r["text"])
        if not pid: continue
        c = RD.parse(r["text"]); k = resolve_step(S, pid, c)
        if k and (pid, k) not in S["regs"] and (pid, k) not in S["ctrls"]:
            (S["ctrls"] if RD.is_control(r["text"].lower()) else S["regs"]).add((pid, k))


def twin_role(S):
    """A company-wide role (dept None, e.g. G-COMP 'Compliance Officer') is the same seat as the department role
    with the same title (training truth: 1,602 of 1,602 steps). Map it there; keep it if no twin exists."""
    if "twin" not in S:
        roles = S["C"]["roles"]; by_title = {}
        for r in roles:
            if r.get("dept"): by_title.setdefault(r["title"].lower(), []).append(r["id"])
        S["twin"] = {r["id"]: by_title[r["title"].lower()][0] for r in roles if not r.get("dept") and len(by_title.get(r["title"].lower(), [])) == 1}
    return S["twin"]


def job1(S):
    chk, notes, dept, logs, RD = S["chk"], S["notes"], S["dept"], S["logs"], S["RD"]
    j1, info, prev = [], {}, {}; tw = twin_role(S)
    concepts = {}
    for x in chk: concepts.setdefault((x["entity"], x["pid"]), set()).add(RD.parse(x["name"]))
    for (e2, p2, c2) in logs: concepts.setdefault((e2, p2), set()).add(c2)
    for s in sorted(chk, key=lambda r: (r["pid"], r["entity"], r["order"])):
        c = RD.parse(s["name"]); L = logs.get((s["entity"], s["pid"], c), []) if None not in c else []
        if not L:
            # unreadable log rows of this entity and process whose object matches this step (and no other) are its logs
            lz = S["loose_logs"].get((s["entity"], s["pid"]), [])
            same_obj = [k for k in concepts.get((s["entity"], s["pid"]), ()) if k[1] == c[1]]
            if len(same_obj) <= 1: L = [row for (cc, row) in lz if row and cc[1] == c[1]]
        if not L and os.environ.get("STAG_DECOY", "drop") == "drop" and not S["loose_logs"].get((s["entity"], s["pid"])): continue   # decoy line: no log evidence at all, and every log row here was read
        if L and sum(x["runs"] for x in L) == 0: continue
        top = max(L, key=lambda x: (not x["manual"], x["runs"])) if L else None
        own = (top and top["perf"]) or s["stated_owner"]; own = tw.get(own, own)
        if top and top["appr"] in tw: top = {**top, "appr": tw[top["appr"]]}
        tags = (["approval"] if top and top["appr"] else []) + (["rekey"] if len({x["sys"] for x in L}) > 1 else [])
        pk = (s["pid"], s["entity"])
        if pk in prev and dept.get(prev[pk]) != dept.get(own): tags.append("handoff")
        prev[pk] = own; g = f"{c[0]}|{c[1]}" if None not in c else s["src"]
        sysid = top["sys"] if top else "PAPER"
        j1.append({"src": s["src"], "process": s["pid"], "group": g, "owner": own, "reviewer": top["appr"] if top else None, "system": sysid, "tags": sorted(tags)})
        info[s["src"]] = {"c": c, "pid": s["pid"], "entity": s["entity"], "own": own, "rev": top["appr"] if top else None, "sys": sysid, "L": L,
                          "tags": tags, "instr": s["instruction"].lower(), "runs": sum(x["runs"] for x in L), "mins": top["mins"] if top else 10, "src": s["src"]}
    S["note_steps"] = []
    for n in notes:
        if RD.note_only_step(n["text"]):
            c = RD.parse(n["text"]); pid = RD.pid(n["text"])
            if pid and None not in c:
                S["note_steps"].append((n["nid"], pid, c))
                j1.append({"src": n["nid"], "process": pid, "group": f"{c[0]}|{c[1]}", "owner": RD.role_in(n["text"]), "reviewer": None, "system": "PAPER", "tags": []})
    S["info"] = info
    S["info"] = info; rekey(S)
    return j1


def job3(S):
    info, regs, ctrls = S["info"], S["regs"], S["ctrls"]
    find_exceptions(S)
    j3, seen = [], {}
    for src, x in sorted(info.items(), key=lambda kv: (kv[1]["pid"], kv[1]["entity"], kv[0])):
        a, o = x["c"]; key = (x["pid"], x["c"]); fam = V["family"].get(a)
        sv = seen.setdefault((x["pid"], x["entity"]), set()); dup = "rekey" in x["tags"] or (fam == "verification" and o in sv)
        if fam == "verification": sv.add(o)
        manual = x["L"][0]["manual"] if x["L"] else True
        m = "humanize" if key in regs else "automate" if any(k in x["instr"] for k in CLEAR) and not manual else "augment"
        x["keep"] = (not dup) or key in ctrls; x["mode"] = m
        j3.append({"src": src, "keep": x["keep"], "mode": m, "exception": src in S.get("exc_src", set())})
    # a "lean" approver drops internal FYI messages: send/notify steps about a report or a handover (training truth:
    # 41 of 42 dropped in lean companies, none in the others). Lean is read from last year's approved job 3.
    A3 = {r["src"]: r for r in S["ctx"].get("approved_job3") or []}
    fyi = lambda x: x["c"][0] in ("send", "notify") and x["c"][1] in ("report", "handover")
    hist = [A3[s_]["keep"] for s_, x in (S.get("info_all") or info).items() if s_ in A3 and fyi(x)]
    S["lean"] = bool(hist) and sum(not k for k in hist) * 2 > len(hist)
    if S["lean"]:
        for r in j3:
            x = info.get(r["src"])
            if x and fyi(x) and (x["pid"], x["c"]) not in ctrls and r["src"] not in S.get("exc_src", set()): r["keep"] = x["keep"] = False
    for nid, pid, c in S.get("note_steps", []):   # hidden steps known only from staff notes: keep them
        j3.append({"src": nid, "keep": True, "mode": "humanize" if (pid, c) in regs else "augment", "exception": False})
    return j3


def learn3_from_history(S, j3, min_n=4, thr=0.6):
    """Approver habits (lean / strict / conservative) show up as consistent disagreements between our rule
    and the approved job3 of the company's history processes. Learn a correction per (action, our call)."""
    A = {r["src"]: r for r in S["ctx"].get("approved_job3") or []}
    if not A: return
    info = S["info"]; ctrl = S["ctrls"]; exc = S.get("exc_src", set())
    kstat, mstat = {}, {}
    for r in j3:
        a = A.get(r["src"]); x = info.get(r["src"])
        if not a or not x: continue
        act = x["c"][0]
        kstat.setdefault((act, r["keep"]), []).append(bool(a["keep"]))
        if a["keep"] and r["keep"]: mstat.setdefault((act, r["mode"]), []).append(a["mode"])
    kfix = {k: (not k[1]) for k, v in kstat.items() if len(v) >= min_n and sum(b != k[1] for b in v) / len(v) >= thr}
    mfix = {}
    for k, v in mstat.items():
        best = max(set(v), key=v.count)
        if len(v) >= min_n and best != k[1] and v.count(best) / len(v) >= thr: mfix[k] = best
    S["learn3"] = {"keep": {f"{a}|{k}": v for (a, k), v in kfix.items()}, "mode": {f"{a}|{k}": v for (a, k), v in mfix.items()}}
    for r in j3:
        if r["src"] in A or r["src"] not in info: continue
        x = info[r["src"]]; key = (x["pid"], x["c"]); act = x["c"][0]
        if r["src"] in exc: continue
        nk = kfix.get((act, r["keep"]))
        if nk is not None and not (nk is False and key in ctrl): r["keep"] = x["keep"] = nk
        nm = mfix.get((act, r["mode"]))
        if nm and r["keep"]: r["mode"] = x["mode"] = nm


def find_exceptions(S):
    """A memo that cites one of the company's own rule references and names an entity + process + step
    marks that entity's variant of the step as a protected exception (its difference must stay)."""
    RD, info = S["RD"], S["info"]
    pre = set()
    for r in S["rules"]:
        for m in re.finditer(r"([A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)?) \d+(?:\.\d+)+", r["text"]): pre.add(m.group(1))
    pre = {p.split()[-1] if p.split()[0] in ("Under", "Per", "By") else p for p in pre}
    pat = re.compile(r"(?:" + "|".join(map(re.escape, sorted(pre, key=len, reverse=True))) + r") \d+(?:\.\d+)+") if pre else None
    idx = {}
    for src, x in info.items(): idx.setdefault((x["pid"], x["entity"], x["c"]), src)
    out = set()
    for n in S["notes"]:
        t = n["text"]
        if not pat or not pat.search(t): continue
        ents = re.findall(r"\bE\d+\b", t); pid = RD.pid(t); c = RD.parse(t)
        if not ents or not pid or c[1] is None: continue
        src = idx.get((pid, ents[0], c))
        if not src:
            k = resolve_step(S, pid, c) if c[1] else None
            src = idx.get((pid, ents[0], k)) if k else None
        if src: out.add(src)
    S["exc_src"] = out
    return out


SPONSOR_TPL = {   # the four sponsor weightings, learned from the training truth (identical in every company)
    "cost":   [0.3, 0.2, 0.05, 0.15, 0.1, 0.1, 0.05, 0.05],
    "risk":   [0.05, 0.3, 0.15, 0.05, 0.1, 0.05, 0.25, 0.05],
    "people": [0.1, 0.1, 0.05, 0.15, 0.1, 0.1, 0.05, 0.35],
    "client": [0.1, 0.15, 0.35, 0.05, 0.05, 0.2, 0.05, 0.05]}


VOL_BUCKETS = [40, 120, 300, 800, 2000]


def true_volume(xs):
    """A step's true volume is one of five buckets (training truth). Observed runs are a noisy ~0.93x sample:
    median runs per entity x entities / 0.93, snapped to the nearest bucket on a log scale (96% exact)."""
    import math
    r = sorted(x["runs"] for x in xs)
    est = r[len(r) // 2] * len(r) / 0.93 if r else 0
    return min(VOL_BUCKETS, key=lambda b: abs(math.log(max(est, 1)) - math.log(b)))


def criteria2(S, info=None):
    """Eight hotspot criteria per step (process, concept), min-max normalised over the company:
    volume, rework (send-backs), complaints, re-keying, variation, approval wait, amendment rate, employee signal."""
    info, feat = info or S["info"], S["feat"]; by = {}
    for src, x in info.items(): by.setdefault((x["pid"], x["c"]), []).append(x)
    raw = {}
    for k, xs in by.items():
        f = feat.get(k, {"complaint": 0, "checkin": 0}); r = max(1, sum(x["runs"] for x in xs)); L = [y for x in xs for y in x["L"]]
        raw[k] = [true_volume(xs) if os.environ.get("STAG_TV2", "on") == "on" else sum(x["runs"] for x in xs), sum(y["back"] for y in L) / r, f["complaint"], sum("rekey" in x["tags"] for x in xs) / len(xs),
                  len({(x["own"], x["sys"]) for x in xs}) / len(xs), max([y["wait"] for y in L] or [0]), sum(y["amend"] for y in L) / r, f["checkin"]]
    lo = [min(v[j] for v in raw.values()) for j in range(8)] if raw else [0] * 8
    hi = [max(v[j] for v in raw.values()) for j in range(8)] if raw else [1] * 8
    return {k: [(v[j] - lo[j]) / (hi[j] - lo[j]) if hi[j] > lo[j] else 0.0 for j in range(8)] for k, v in raw.items()}


def sponsor_types(S, N):
    """Which of the four weightings each department's sponsor uses: the one whose scores best rank last
    year's approved hotspots (approved_job2 for the history processes) in that department."""
    A = {r["src"]: r["score"] for r in S["ctx"].get("approved_job2") or []}
    pd = {p["pid"]: p["dept"] for p in S["procs"]}; per = {}
    for src, sc in A.items():
        x = (S.get("info_all") or S["info"]).get(src)
        if x and (x["pid"], x["c"]) in N: per.setdefault(pd[x["pid"]], []).append((sc, N[(x["pid"], x["c"])]))
    out = {}
    for d, rows in per.items():
        if len(rows) < 4: continue
        ys = [r[0] for r in rows]
        def fit(w):
            ps = [sum(a * b for a, b in zip(w, r[1])) for r in rows]
            return spearman_(ys, ps)
        out[d] = max(SPONSOR_TPL, key=lambda t: fit(SPONSOR_TPL[t]))
    return out


def spearman_(a, b):
    def rk(v):
        o = sorted(range(len(v)), key=lambda i: v[i]); r = [0.0] * len(v)
        i = 0
        while i < len(o):
            j = i
            while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]: j += 1
            for k in range(i, j + 1): r[o[k]] = (i + j) / 2
            i = j + 1
        return r
    ra, rb = rk(a), rk(b); n = len(a)
    if n < 2: return 0.0
    ma, mb = sum(ra) / n, sum(rb) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb)); den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** .5
    return num / den if den else 0.0


def job2(S):
    info, C, procs = S["info"], S["C"], S["procs"]
    N = criteria2(S); sp = sponsor_types(S, criteria2(S, S.get("info_all"))); S["sponsor_types"] = sp
    mixed = [sum(t[j] for t in SPONSOR_TPL.values()) / 4 for j in range(8)]
    W = {d["id"]: SPONSOR_TPL[sp[d["id"]]] if d["id"] in sp else mixed for d in C["depts"]}
    pd = {p["pid"]: p["dept"] for p in procs}
    j2 = []
    for src, x in info.items():
        n = N.get((x["pid"], x["c"]))
        if n is None: continue
        w = W.get(pd.get(x["pid"]), mixed)
        j2.append({"src": src, "score": round(sum(a * b for a, b in zip(w, n)), 5)})
    auto = {}; bystep = {}
    for x in info.values(): bystep.setdefault((x["pid"], x["c"]), []).append(x)
    for p in procs:
        # share of the process's work (true volume x mean minutes per step) on steps kept and automated
        steps = [(k, xs) for k, xs in bystep.items() if k[0] == p["pid"]]
        w = {k: true_volume(xs) * statistics.mean(x["mins"] for x in xs) for k, xs in steps}
        tot = sum(w.values()) or 1
        num = sum(w[k] for k, xs in steps if sum(bool(x.get("keep")) for x in xs) * 2 >= len(xs) and collections.Counter(x.get("mode") for x in xs).most_common(1)[0][0] == "automate")
        auto[p["pid"]] = round(num / tot, 4)
    meta = {"weights": {d: list(w) for d, w in W.items()}, "automatable": auto}
    return j2, meta


def pdept_of(S, pid):
    return next((p["dept"] for p in S["procs"] if p["pid"] == pid), S["C"]["depts"][0]["id"])


def esc_role(S, d):
    """Who a step escalates to: the head of the department, or the deputy when the head is leaving."""
    return S.setdefault("esc_deputy", {}).get(f"{d}-R5", f"{d}-R5")


def job4(S):
    info, regs, ctrls, sla, C, dept = S["info"], S["regs"], S["ctrls"], S["sla"], S["C"], S["dept"]
    sec = {d["id"]: d["secure"] for d in C["depts"]}
    med = statistics.median([sum(y["back"] for y in x["L"]) / max(1, x["runs"]) for x in info.values()] or [0])
    F = lambda r: r
    j4 = []
    for src, x in info.items():
        if not x.get("keep"): continue
        a, o = x["c"]; fam = V["family"].get(a, "intake"); key = (x["pid"], x["c"]); m = x["mode"]; d = dept.get(x["own"]) or (x["own"].split("-")[0] if re.match(r"^D\d+-R\d+$", str(x["own"])) else None) or dept.get(x["rev"]) or pdept_of(S, x["pid"])
        amount = o in V["amount"]; appr = "approval" in x["tags"]; reg = key in regs; ctrl = key in ctrls; judge = any(k in x["instr"] for k in JUDGE)
        own = F(x["own"]); rev0 = F(x["rev"])
        rev = (own if (appr or ctrl or amount) else "NONE") if m == "automate" else (rev0 or "NONE")
        perf = "AGENT" if m == "automate" else own
        if rev != "NONE" and rev == perf: rev = esc_role(S, d)
        trig = (["amount_over_limit"] if amount else []) + (["missing_evidence"] if reg or ctrl else []) + (["clearance_required"] if sec.get(d) else []) + (["sensitive_case"] if o in V["sensitive"] else [])
        j4.append({"src": src, "performer": perf, "reviewer": rev, "escalation": esc_role(S, d),
                   "autonomy": 0 if m == "humanize" else 1 if m == "augment" else 2 if (appr or ctrl or amount) else 3,
                   "triggers": trig, "limit": sla.get(o, 24) if appr else 0, "skill": fam,
                   "level": min(5, 2 + (sum(y["back"] for y in x["L"]) / max(1, x["runs"]) > med) + judge + reg),
                   "evidence": "certified" if reg or ctrl else "observed" if judge else "any"})
    return j4


_M4 = os.path.join(os.path.dirname(__file__), "models", "job4.pkl")
M4 = None


def job4_learned(S, j4):
    """Replace the rule-of-thumb contract fields with the learned approver model (when trained and the arm is full)."""
    global M4
    if S["arm"] != "full" or not os.path.exists(_M4) or os.environ.get("STAG_NO_LEARN") or os.environ.get("STAG_UNTRAINED"): return j4
    if M4 is None:
        import pickle; M4 = pickle.load(open(_M4, "rb"))
    from . import learn4
    S["V"] = V
    rows, X = [], []
    for r in j4:
        x = S["info"].get(r["src"])
        if x is None: continue
        rows.append((r, x)); X.append(learn4.features(S, x))
    if not X: return j4
    import numpy as np
    X = np.array(X, dtype=float); P = {k: m.predict(X) for k, m in M4.items()}
    out = []
    for i, (r, x) in enumerate(rows):
        r = dict(r); cand = learn4.candidates(S, x, S["_pol"])
        own_top = learn4.group_runs(S)[1].get(r["src"]) or x["own"]
        r["performer"] = "AGENT" if P["perf_agent"][i] else (own_top or r["performer"])
        rv = cand.get(P["rtype"][i]) if P["rtype"][i] not in ("other",) else r["reviewer"]
        r["reviewer"] = rv or r["reviewer"]
        if r["reviewer"] not in (None, "NONE") and r["reviewer"] == r["performer"]: r["reviewer"] = r["escalation"]
        r["autonomy"] = int(P["autonomy"][i]); r["evidence"] = str(P["evidence"][i]); r["level"] = int(P["level"][i])
        r["triggers"] = sorted(k for k in learn4.TRIGS if P[k][i])
        out.append(r)
    return out


def agent_ok(S):
    tot = {}
    for r in S["agent_logs"]:
        a = tot.setdefault((r["aid"], r["family"]), [0, 0]); a[0] += r["errors"]; a[1] += r["runs"]
    return tot


def job5(S, j4):
    info, C, agents, items = S["info"], S["C"], S["agents"], S["items"]
    title = {r["id"]: r["title"].lower() for r in C["roles"]}; tot = agent_ok(S)
    rev_of = {r["src"]: r["reviewer"] for r in j4}; esc_of = {r["src"]: r.get("escalation") for r in j4}
    # presentation items (context/human): each belongs to the LONGEST role title it names; a capsule carries the
    # items of the step's escalation role and of its reviewer role (matches the training truth on 9,062 of 9,062 steps)
    PI = S["ctx"].get("presentation_items") or []; titles = {r["id"]: r["title"] for r in C["roles"]}
    def owner(text):
        t = " " + re.sub(r"[,.]", " ", text.lower()) + " "; hits = [x for x in set(titles.values()) if f" {x.lower()} " in t]
        return max(hits, key=len) if hits else None
    pi_by = {}
    for it in PI: pi_by.setdefault(owner(it["text"]), []).append(it["cid"])
    # a data-strict approver never gives a studio agent financial or client-identity data (training truth: 0 of
    # 11 strict companies do, all 7 others do). Read the habit from last year's approved job 5; default strict.
    SENS = {"financial", "client_identity"}; amap = {g["aid"]: g for g in agents}
    hist = [r for r in S["ctx"].get("approved_job5") or [] if set(r.get("reads") or []) & SENS and r.get("agent") in amap]
    strict = not any(amap[r["agent"]].get("studio") for r in hist) if hist else True
    S["data_strict"] = strict
    j5 = []
    for src, x in info.items():
        if not x.get("keep") or x["mode"] == "humanize": continue
        a, o = x["c"]; fam = V["family"].get(a, "intake"); amount = o in V["amount"]; rev = rev_of.get(src, "NONE")
        dom = V["domain"].get(o); reads = sorted({dom} | ({"financial"} if amount else set())) if dom else []
        ok = [g for g in agents if fam in g["claims"] and (g["aid"], fam) not in S["failing"]
              and tot.get((g["aid"], fam), [1, 1])[0] / max(1, tot.get((g["aid"], fam), [1, 1])[1]) < float(os.environ.get("STAG_ERR5", .15))
              and (x["sys"] == "PAPER" or x["sys"] in g["systems"])
              and not (strict and g.get("studio") and set(reads) & SENS)]
        cap = [i["cid"] for i in items if (i["domain"] in reads and i["text"].startswith("How to read")) or (rev != "NONE" and title.get(rev, "#") in i["text"].lower() and V["fam_word"][fam] in i["text"].lower())]
        if PI:
            e = esc_of.get(src); cap += pi_by.get(titles.get(e), [])
            if rev in titles and rev != e: cap += pi_by.get(titles[rev], [])
            cap = sorted(set(cap))
        j5.append({"src": src, "agent": min(ok, key=lambda g: (g["cost"], tot[(g["aid"], fam)][0] / max(1, tot[(g["aid"], fam)][1]) if os.environ.get("STAG_TB5", "id") == "err" else 0, g["aid"]))["aid"] if ok else "NEW", "reads": reads, "capsule": cap})
    return j5


_R6 = os.path.join(os.path.dirname(__file__), "models", "rank6.json")
RANK6 = json.load(open(_R6)) if os.path.exists(_R6) and not os.environ.get("STAG_UNTRAINED") else {"team_w": 0, "models": {"pooled": [2, 1, 1, .5, 2, 2, 6, 2, 0, 0]}}


def staffing_kind(S, dept):
    """Which kind of staffing approver a department has: from events, else inferred from its approved history."""
    if dept in S["staff_approver"]:
        return {"capacity": "wfm", "style": "pm", "development": "hr", "skill": "tech"}.get(S["staff_approver"][dept], "pooled")
    return S.setdefault("kinds", {}).get(dept, "pooled")


def score6(S, q, p):
    from .learn6 import feats
    w = RANK6["models"].get(staffing_kind(S, q["dept"]), RANK6["models"]["pooled"])
    return sum(a * b for a, b in zip(w, feats(S, q, p)))


def rescore(S, q, cand, kind, n):
    """Re-rank eligible candidates with the pairwise gradient-boosted model when it is available."""
    from . import learn6gb as G6
    m = G6.model()
    if not m or len(cand) < 2: return cand
    from .learn6 import feats
    typ = kind if kind in G6.TYPES else None
    sc = G6.borda(m, [feats(S, q, c[2]) for c in cand], typ, n)
    return sorted(((float(v), c[1], c[2]) for v, c in zip(sc, cand)), key=lambda c: (c[0], c[1]), reverse=True)


def choose_reviewer(S, q, perf_ids):
    """The reviewer for a given team: passes every reviewer gate (hours not needed), is not on the team, has a grade
    at least the team's top grade; among those, the learned reviewer model's pick."""
    from . import learn6gb as G6
    if not q.get("need_reviewer"): return None
    ppl = {p["id"]: p for p in S["people"]}; team = [ppl[i] for i in perf_ids if i in ppl]
    mg = max([p["grade"] for p in team] or [0])
    V = [p for p in S.get("revpool", {}).get(q["rid"], []) if p["id"] not in perf_ids and p["grade"] >= mg]
    if not V: return None
    r = G6.pick_reviewer(S, q, V, team, staffing_kind(S, q["dept"])) if G6.rev_model() else V[0]
    return r["id"] if r else None


def team_weight():
    from . import learn6gb as G6
    return float(os.environ.get("STAG_TW6", 0)) if G6.model() else RANK6["team_w"]


def pick_team(S, q, cand, n):
    """Build the team one person at a time: individual score plus working-style fit with the people already chosen."""
    sf = (S["ctx"].get("style_fit") or {}).get("team_fit", {}); ctx = S.get("pctx", {}); chosen = []; rest = list(cand)
    while rest and len(chosen) < n:
        def sc(c):
            if not chosen or not sf: return c[0]
            tm = sum((sf.get(ctx.get(c[1], {}).get("work_style"), {}) or {}).get(ctx.get(x[1], {}).get("work_style"), .5) for x in chosen) / len(chosen)
            return c[0] + team_weight() * tm
        b = max(rest, key=lambda c: (sc(c), c[1])); chosen.append(b); rest.remove(b)
    return [c[2] for c in chosen]


def infer_kinds(S):
    """Each department's staffing-approver type (hr / pm / tech / wfm), read from last year's approved teams.
    1. Only HR-type approvers ever set `consult`: any consult in a department's approved history -> hr.
    2. Otherwise the type under which the pairwise ranker finds last year's approved members most likely
       (sum of log win-probability of each approved member against the others in the pool)."""
    from . import learn6gb as G6
    from .learn6 import feats
    hist = {r["rid"]: r for r in S["ctx"].get("approved_job6", [])}
    for c in S["ctx"].get("corrections", []):
        if c.get("job") == 6 and c.get("field") == "performers" and c.get("verdict") == "approve": hist.setdefault(c["key"], {"rid": c["key"], "performers": c["value"]})
    if not hist: return {}
    req = {q["rid"]: q for q in S["requests"]}; by_dept = {}
    for rid, h in hist.items():
        if rid in req and h.get("performers"): by_dept.setdefault(req[rid]["dept"], []).append((req[rid], h))
    m = G6.model(); kinds = {}
    for d, items in by_dept.items():
        if any(h.get("consult") for _, h in items): kinds[d] = "hr"; continue
        if not m: continue
        ll = {k: 0.0 for k in G6.TYPES}
        for q, h in items:
            cand = S["ranked"].get(q["rid"]) or []
            ids = [c[1] for c in cand]; win = set(h["performers"])
            if len(cand) < 2 or not win & set(ids): continue
            F = [feats(S, q, c[2]) for c in cand]
            for k in G6.TYPES:
                sc = G6.borda(m, F, k, len(win))
                ll[k] += sum(np.log(max(1e-6, v)) for i, v in zip(ids, sc) if i in win) - sum(np.log(max(1e-6, 1 - v)) * 0 for v in sc)
        if any(ll.values()): kinds[d] = max(G6.TYPES, key=lambda k: ll[k])
    S["kinds"] = kinds
    return kinds


def job6_with(S, kinds):
    S["_fixed_kinds"] = kinds
    try: return job6(S)
    finally: S.pop("_fixed_kinds", None)


def job6(S):
    people, C = S["people"], S["C"]
    S["kinds"] = dict(S.get("_fixed_kinds") or S.get("kinds_final") or {})
    true, hardno, gone, waive = S["true_cap"], S["hardno"], S["gone"], S["waive"]
    EV, REQ = {"certified": 2, "observed": 1, "self": 0}, {"any": 0, "observed": 1, "certified": 2}
    j6, esc_by = [], {}
    for q in S["requests"]:
        n_need = S["surge"].get(q["rid"], q["n"])
        start = pdate(q["start"]) or DAY0; end = start + dt.timedelta(weeks=q["weeks"]); f = q["family"]; cand = []; revpool = []
        gr = S.setdefault("gate_reason", {}).setdefault(q["rid"], {})
        for p in people:   # first failing gate per person, in the approver's own reason words
            sk = p["skills"].get(f); ce = pdate(p["certificates"].get(f, "")) if sk and f in p["certificates"] else None
            capx = true.get(p["id"], p["free_hours"])
            if p["dept"] not in q["pool"]: continue
            if not sk or sk["level"] < q["level"]: gr[p["id"]] = "skill"
            elif EV[sk["evidence"]] < REQ[q["evidence"]]: gr[p["id"]] = "evidence"
            elif q["evidence"] == "certified" and (p["id"], q["rid"]) not in waive and ce and ce < end: gr[p["id"]] = "cert"
            elif p["clearance"] < q["clearance_min"]: gr[p["id"]] = "clearance"
            elif q["site"] and p["site"] != q["site"]: gr[p["id"]] = "site"
            elif hardno.get(p["id"]) == f: gr[p["id"]] = "hard_no"
            elif p["id"] in S["leaving"] or (p["id"] in gone and gone[p["id"]] <= (end - DAY0).days // 30 + 1): gr[p["id"]] = "leaving"
            elif p["free_hours"] < q["hours"]: gr[p["id"]] = "availability"
            elif capx < q["hours"]: gr[p["id"]] = "capacity_truth"
        for p in people:
            sk = p["skills"].get(f)
            if p["dept"] not in q["pool"] or not sk or sk["level"] < q["level"] or EV[sk["evidence"]] < REQ[q["evidence"]]: continue
            ce = pdate(p["certificates"].get(f, "")) if f in p["certificates"] else None
            if q["evidence"] == "certified" and (p["id"], q["rid"]) not in waive and ce and ce < end: continue
            cap = true.get(p["id"], p["free_hours"])
            if p["clearance"] < q["clearance_min"] or (q["site"] and p["site"] != q["site"]) or hardno.get(p["id"]) == f: continue
            if p["id"] in gone and gone[p["id"]] <= (end - DAY0).days // 30 + 1: continue
            if p["id"] in S["leaving"]: continue
            if sk["level"] > q["level"] and sk["evidence"] != "self": revpool.append(dict(p, _hours_ok=cap >= q["hours"]))
            if cap < q["hours"]: continue   # a reviewer does not need the hours; a performer does
            cand.append((score6(S, q, p), p["id"], p))
        cand.sort(key=lambda c: (c[0], c[1]), reverse=True)
        cand = rescore(S, q, cand, staffing_kind(S, q["dept"]), n_need); S.setdefault("ranked", {})[q["rid"]] = cand
        team = pick_team(S, q, cand, n_need); ids = {p["id"] for p in team}
        S.setdefault("revpool", {})[q["rid"]] = revpool
        from . import learn6gb as G6
        if q["need_reviewer"] and G6.rev_model():
            mg = max([p["grade"] for p in team] or [0])
            V = [p for p in revpool if p["id"] not in ids and p["grade"] >= mg]
            rev = G6.pick_reviewer(S, q, V, team, staffing_kind(S, q["dept"]))
            if rev: rev = next(p for p in people if p["id"] == rev["id"])
        else:
            rev = next((c[2] for c in cand if c[1] not in ids and c[2]["skills"][f]["level"] > q["level"] and c[2]["grade"] >= max([p["grade"] for p in team] or [0])), None) if q["need_reviewer"] else None
        esc = len(team) < n_need or (q["need_reviewer"] and not rev) or any((p["id"], q["rid"]) in waive for p in team)
        if esc and q["kind"] == "live": esc_by[q["dept"]] = esc_by.get(q["dept"], 0) + 1
        # only HR-type staffing approvers consult (training truth: never pm / tech / wfm)
        consult = staffing_kind(S, q["dept"]) == "hr" and bool(team) and (len(team) > 1 or (q["need_reviewer"] and min(p["skills"][f]["level"] for p in team) - q["level"] > 1.5 and q["weeks"] > 6))
        j6.append({"rid": q["rid"], "performers": sorted(ids), "reviewer": rev["id"] if rev else None, "escalate": bool(esc), "consult": bool(consult),
                   "upskill": [{"person": p["id"], "skill": q["preferred_skill"], "weeks": 4 * (2 - p["skills"].get(q["preferred_skill"], {"level": 0})["level"])} for p in team if p["skills"].get(q["preferred_skill"], {"level": 0})["level"] < 2]})
    S["esc_by"] = esc_by
    return j6


def job7(S):
    """Estimate the simulator's process table (learned), read dependencies and appetite, search for the
    best plan with the public simulator, and forecast by simulating our own plan (LLM-Modulo: plan + verifier)."""
    from . import learn7 as L7
    C = S["C"]; P = L7.estimate_P(S); L7.smooth_earliest(S, P)
    cap = C["capacity_per_month"]; app = L7.appetite(S)
    pilot, waves = L7.plan(S, P, max(1, cap - int(os.environ.get("STAG_SLACK7", 0))), app)   # slack: room for effort we underestimate
    tot = sum(x["runs"] for x in S["info_all"].values()) if S.get("info_all") else sum(x["runs"] for x in S["info"].values())
    for v in P.values(): v["volume"] *= 1.06
    sim = simulate(P, {"waves": waves}, cap, app)
    K = {"support": C["support_staff"], "front": C["front_line"], "base_rework": C["current_rework_rate"], "total_volume": tot * 1.09}
    S["P7"] = P
    fc = L7.forecast(P, waves, cap, app, K) if any("dist" in v for v in P.values()) else outcome(sim, K)
    return {"pilot": pilot, "waves": waves, "forecast": fc}


def event_changes(S, key):
    """Does one record in events/ change what is correct? Read it with the same event reader job 8 uses."""
    from .reader import read_event
    try:
        m, i = key[1:].split("#"); rec = rd(f"{S['co']}/events/m{m}.jsonl")[int(i) - 1]
    except Exception:
        return None
    W = S.setdefault("_ev_state", copy.deepcopy({k: S[k] for k in ("people", "agents", "agent_logs") if k in S}))
    ev = read_event(S, rec, int(m))
    if not ev: return False
    k = ev["kind"]
    if k == "agent_log": return bool(ev["runs"]) and ev["errors"] / ev["runs"] > .2
    if k in ("leaver", "clearance"):
        pid = ev.get("person") or ev.get("pid") or ev.get("id")
        teams = S.get("_teams", set())
        return pid in teams if teams else True
    if k in ("person_context", "agent_update"): return False
    return True


def planted(S, out):
    """Predict the approver's verdict on each planted draft: agree when the draft matches what we would
    approve ourselves, else send it back with our value as the correction."""
    mine = {3: {r["src"]: r for r in out["job3"]}, 4: {r["src"]: r for r in out["job4"]}, 5: {r["src"]: r for r in out["job5"]}, 6: {r["rid"]: r for r in out["job6"]}}
    j1 = {r["src"]: r for r in out["job1"]}; j2 = {r["src"]: r["score"] for r in out["job2"]}
    S["_teams"] = {p for r in out["job6"] for p in (r.get("performers") or []) + [r.get("reviewer")] if p}
    P7 = S.get("P7") or {}
    try:
        from . import learn7 as L7; app = L7.appetite(S)
    except Exception:
        app = 2
    med = sorted(v.get("effort_mid", v["effort"]) for v in P7.values())[len(P7) // 2] if P7 else 3
    pl = []
    for d in S["drafts"]:
        j, f, key, val = d["job"], d["field"], d["key"], d["value"]; ours = None
        if j == 1 and f == "real": ours = isinstance(key, str) and (key in j1 or key in S["info"])
        elif j == 1 and f == "owner": ours = (j1.get(key) or {}).get("owner")
        elif j == 2 and f == "hotter" and isinstance(key, list) and all(k in j2 for k in key):
            ours = key[0] if j2[key[0]] >= j2[key[1]] else key[1]
        elif j == 7 and f == "can_be_pilot" and key in P7:
            x = P7[key]; ours = not x["deps"] and not x["regulated"] and x.get("effort_mid", x["effort"]) <= med
        elif j == 7 and f == "regulated_starts_in_one_month": ours = val if val <= app else app
        elif j == 8 and f == "changes_what_is_correct": ours = event_changes(S, key)
        elif j in mine and isinstance(key, str):
            ours = mine[j].get(key, {}).get(f)
        if ours is None:
            pl.append({"did": d["did"], "verdict": "approve", "corrected": None}); continue
        same = sorted(ours) == sorted(val) if isinstance(ours, list) and isinstance(val, list) else ours == val
        corr = None if same else ours
        if j == 6 and isinstance(val, list):
            # the approver sends a team back only for a gate a member fails, naming that gate; an all-eligible team
            # that differs from ours was approved 6 times in 7 on the practice companies
            gr = S.get("gate_reason", {}).get(key, {}); bad = [gr[p] for p in val if p in gr]
            if os.environ.get("STAG_J6P", "gate") == "gate":
                same = not bad; corr = None if same else bad[0]
            elif not same: corr = bad[0] if bad else "better_fit"
        pl.append({"did": d["did"], "verdict": "approve" if same else "send_back", "corrected": corr})
    return pl


# ------------------------------------------------------------------ whole company

def group_of(S):
    """src -> step label: the approved grouping when given, else our own job1 grouping."""
    g1 = S["given"].get(1) or S.get("own_job1") or []
    return {r["src"]: f'{r.get("process")}::{r.get("group")}' for r in g1}


def use_given1(S):
    rows = {r["src"]: r for r in S["given"][1]}
    for src in list(S["info"]):
        r = rows.get(src)
        if r is None: del S["info"][src]; continue
        x = S["info"][src]
        x["own"], x["rev"], x["tags"], x["group"] = r.get("owner"), r.get("reviewer"), list(r.get("tags") or []), str(r.get("group"))
        x["sys"] = S["sys_map"].get(r.get("system"), r.get("system"))


def use_given3(S):
    rows = {r["src"]: r for r in S["given"][3]}
    for src, x in S["info"].items():
        r = rows.get(src)
        if r: x["keep"], x["mode"], x["exception"] = bool(r.get("keep")), r.get("mode"), bool(r.get("exception"))


def expand(S, rows):
    """Given rows keyed by one src per step -> same row for every src of that step."""
    g = group_of(S); by_g = {}
    for r in rows:
        by_g.setdefault(g.get(r["src"], r["src"]), r)
    return {src: by_g.get(g.get(src, src)) for src in S["info"]}


def unify_rows(S, rows, fields):
    """The scorer decides each field of a step by majority over all rows that land on it, and a tie counts as no
    answer. So every row of one step (all branches in one job-1 group) gets the same value: the majority, ties broken
    by the branch with the most runs."""
    if os.environ.get("STAG_UNIFY", "on") != "on" or not rows: return rows
    g = group_of(S); info = S.get("info_all") or S["info"]; by = {}
    for r in rows: by.setdefault(g.get(r["src"], r["src"]), []).append(r)
    for rs in by.values():
        if len(rs) < 2: continue
        rs_sorted = sorted(rs, key=lambda r: -(info.get(r["src"], {}).get("runs", 0)))
        for f in fields:
            vals = [json.dumps(sorted(r.get(f)) if isinstance(r.get(f), list) else r.get(f), sort_keys=True) for r in rs_sorted]
            cnt = {}
            for v in vals: cnt[v] = cnt.get(v, 0) + 1
            top = max(cnt.values()); best = next(v for v in vals if cnt[v] == top)   # ties -> busiest branch first
            for r in rs: r[f] = json.loads(best)
    return rows


def solve(S, given_upto=8):
    """Solve every job. Earlier jobs come from given/ when it is provided (job-alone companies), for jobs < given_upto."""
    read(S)
    G = {j: (S["given"].get(j) if j < given_upto else None) for j in range(1, 8)}
    out = {"job1": job1(S)}; S["own_job1"] = out["job1"]
    S["info_all"] = dict(S["info"])
    if G[1]: out["job1"] = S["given"][1]; use_given1(S)
    out["job3"] = job3(S)
    if G[3]: out["job3"] = S["given"][3]; use_given3(S)
    out["job2"], out["job2_meta"] = job2(S)
    if G[2]:
        out["job2"] = S["given"][2]
        if os.path.exists(f"{S['co']}/given/job2_meta.json"): out["job2_meta"] = rd(f"{S['co']}/given/job2_meta.json")
    out["job4"] = unify_rows(S, job4_learned(S, job4(S)), ["performer", "reviewer", "escalation", "autonomy", "triggers", "limit", "skill", "level", "evidence"])
    if G[4]:
        e = expand(S, S["given"][4]); out["job4"] = [{**r, "src": src} for src, r in e.items() if r]
    out["job5"] = unify_rows(S, job5(S, out["job4"]), ["agent", "reads", "capsule"])
    if G[5]:
        e = expand(S, S["given"][5]); out["job5"] = [{**r, "src": src} for src, r in e.items() if r]
    out["job6"] = job6(S)
    if S["arm"] == "full":
        kinds = infer_kinds(S)
        if kinds:
            S["kinds_final"] = dict(kinds); out["job6"] = job6(S)
    if G[6]:
        out["job6"] = S["given"][6]; req = {q["rid"]: q for q in S["requests"]}; eb = {}
        for r in out["job6"]:
            q = req.get(r["rid"])
            if q and q["kind"] == "live" and r.get("escalate"): eb[q["dept"]] = eb.get(q["dept"], 0) + 1
        S["esc_by"] = eb
    out["job7"] = job7(S)
    if G[7] and S.get("given7"): out["job7"] = S["given7"]
    return out


def run(co, out_dir, arm="full", card=True, curve=None):
    S = load(co, arm, card, curve)
    out = solve(S)
    out["planted"] = planted(S, out)
    from . import events
    months = events.job8(S, out)
    jobs = S["C"]["score_jobs"]
    files = {1: ["job1"], 2: ["job2", "job2_meta"], 3: ["job3"], 4: ["job4"], 5: ["job5"], 6: ["job6"], 7: ["job7"]}
    for j in range(1, 8):
        if j in jobs:
            for name in files[j]:
                wr(f"{out_dir}/{name}.{'json' if name in ('job2_meta', 'job7') else 'jsonl'}", out[name])
    if 8 in jobs:
        for m, rows in months.items():
            for name, rs in rows.items():
                wr(f"{out_dir}/job8/m{m}/{name}.jsonl", rs)
    wr(f"{out_dir}/planted.jsonl", out["planted"])
    return out
