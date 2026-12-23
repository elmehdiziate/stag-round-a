"""Scorer for Cut the Rework 2. Every job is scored against the approved answer for the named approver.

One company:   python -m ctr2.score --company data/dev/D01 --sub out/D01 [--explain]
A whole set:   python -m ctr2.score --set data/dev --subs out
Hidden sets are scored by the organisers with --truth.
"""
import argparse, json, os, statistics
from .simulate import simulate, outcome
from . import operate

W = {1: 9, 2: 9, 3: 9, 4: 9, 5: 9, 6: 9, 7: 9, 8: 17, "planted": 10}  # cost carries the last 10


def rd(path, default=None):
    if not os.path.exists(path): return default
    with open(path) as f:
        return json.load(f) if path.endswith(".json") else [json.loads(x) for x in f if x.strip()]


def f1(tp, npred, ntrue):
    if ntrue == 0: return 1.0 if npred == 0 else 0.0
    if tp == 0: return 0.0
    p, r = tp / npred, tp / ntrue
    return 2 * p * r / (p + r)


def sf1(a, b): a, b = set(map(str, a or [])), set(map(str, b or [])); return f1(len(a & b), len(a), len(b))
def jac(a, b): a, b = set(a or []), set(b or []); return 1.0 if not a | b else len(a & b) / len(a | b)
def nn(x): return None if x in (None, "", "NONE", "none") else x
def mean(xs): xs = list(xs); return float(statistics.mean(xs)) if xs else 1.0  # exact, so ties hold on every Python version
c2 = lambda n: n * (n - 1) // 2


def maj(vals):
    c = {}
    for v in vals: c[json.dumps(v, sort_keys=True)] = c.get(json.dumps(v, sort_keys=True), 0) + 1
    if not c: return None
    top = sorted(c.items(), key=lambda kv: -kv[1])
    return None if len(top) > 1 and top[0][1] == top[1][1] else json.loads(top[0][0])


def one(rows):
    """One row per step. Where several rows land on the same step, each field is decided by majority, so row order never matters."""
    if not rows: return None
    if len(rows) == 1: return rows[0]
    keys = sorted({k for r in rows for k in r} - {"src"}); val = lambda x: sorted(map(str, x)) if isinstance(x, list) else x
    out = {k: maj([val(r.get(k)) for r in rows]) for k in keys}
    out["_seen"] = sorted({str(x) for r in rows for x in (r.get("capsule") or []) + (r.get("reads") or [])})  # a private item counts if any row holds it
    return out


def leaks(r, priv):
    seen = set(r.get("_seen") or []) | set(r.get("capsule") or []) | set(r.get("reads") or [])
    return bool(seen & (set(priv) | {"hr_private", "style_private"}))


def self_review(t): return bool(t) and nn(t.get("reviewer")) is not None and t.get("performer") == t.get("reviewer")


def by_cid(rows, mp):
    out = {}
    for r in rows or []:
        c = mp["src"].get(r.get("src"))
        if c: out.setdefault(c, []).append(r)
    return out


def spearman(a, b):
    def rk(x):
        o = sorted(range(len(x)), key=lambda i: x[i]); r = [0] * len(x); i = 0
        while i < len(o):
            j = i
            while j + 1 < len(o) and x[o[j + 1]] == x[o[i]]: j += 1
            for k in range(i, j + 1): r[o[k]] = (i + j) / 2
            i = j + 1
        return r
    if len(a) < 3: return 0.0
    ra, rb = rk(a), rk(b); ma, mb = mean(ra), mean(rb)
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** .5
    return sum((x - ma) * (y - mb) for x, y in zip(ra, rb)) / den if den else 0.0


LIVE = ("live",)


def job1(T, mp, sub, ex):
    items = {k: v for k, v in T.items() if mp["pkind"][v["pid"]] != "history"}; rows = {r["src"]: r for r in sub or [] if "src" in r}
    kept = {k for k in rows if k in items or k not in T}; real = {k for k, v in items.items() if v["real"]}; tp = kept & real
    cells, eg, tg = {}, {}, {}
    for k in real: tg[items[k]["group"]] = tg.get(items[k]["group"], 0) + 1
    for k in tp:
        if rows[k].get("process") not in (None, items[k]["pid"]): eg[("wrong", k)] = 0; continue
        g = (rows[k].get("process") or items[k]["pid"], str(rows[k].get("group"))); eg[g] = eg.get(g, 0) + 1
        cells[(items[k]["group"], g)] = cells.get((items[k]["group"], g), 0) + 1
    grp = f1(sum(c2(n) for n in cells.values()), sum(c2(n) for n in eg.values()), sum(c2(n) for n in tg.values()))
    acc = lambda f: mean(nn(rows[k].get(f)) == nn(items[k][f]) for k in tp) if tp else 0.0
    tags = mean(jac(rows[k].get("tags"), items[k]["tags"]) for k in tp) if tp else 0.0
    dead = set(items) - real; dropped = set(items) - kept
    found = (f1(len(tp), len(kept), len(real)) + f1(len(dead & dropped), len(dropped), len(dead))) / 2
    parts = {"steps_found": found, "matching": grp, "owner": acc("owner"), "reviewer": acc("reviewer"), "system": acc("system"), "tags": tags}
    for k in sorted(kept - real)[:200]: ex.append({"job": 1, "key": k, "verdict": "send_back", "reason": "not_a_real_step"})
    for k in sorted(real - kept)[:200]: ex.append({"job": 1, "key": k, "verdict": "send_back", "reason": "real_step_missing"})
    for k in sorted(tp):
        bad = {f: items[k][f] for f in ("owner", "reviewer", "system") if nn(rows[k].get(f)) != nn(items[k][f])}
        if rows[k].get("process") not in (None, items[k]["pid"]): bad["process"] = items[k]["pid"]
        if bad: ex.append({"job": 1, "key": k, "verdict": "send_back", "corrected": bad})
    return 25 * parts["steps_found"] + 35 * grp + 15 * parts["owner"] + 5 * parts["reviewer"] + 10 * parts["system"] + 10 * tags, parts


def job2(T, mp, sub, meta, ex):
    cids = [c for c in T["score"] if mp["cid"][c]["kind"] == "live"]; rows = by_cid(sub, mp); meta = meta or {}
    lo = min([r.get("score", 0) for r in sub or []] or [0]) - 1
    mine = [mean(float(r.get("score", lo)) for r in rows[c]) if c in rows else lo for c in cids]; truth = [T["score"][c] for c in cids]
    rho = max(0.0, spearman(truth, mine)); k = max(1, len(cids) // 10)
    top = lambda v: {cids[i] for i in sorted(range(len(cids)), key=lambda i: (-v[i], cids[i]))[:k]}
    prec = len(top(truth) & top(mine)) / k if rows else 0.0
    def wscore(d):
        w = (meta.get("weights") or {}).get(d)
        if not w or len(w) != 8 or sum(w) <= 0: return 0.0
        s = sum(w); return max(0.0, 1 - sum(abs(x / s - y) for x, y in zip(w, T["weights"][d])))
    ws = mean(wscore(d) for d in T["weights"])
    pids = [p for p, kd in mp["pkind"].items() if kd == "live"]; au = meta.get("automatable") or {}
    mae = mean(abs(float(au[p]) - T["automatable"][p]) if p in au else 1.0 for p in pids)
    parts = {"ranking": rho, "top_decile": prec, "weights": ws, "automation_error": mae}
    return 40 * rho + 25 * prec + 15 * ws + 20 * max(0.0, 1 - mae / .3), parts


def job3(T, mp, sub, ex):
    rows = by_cid(sub, mp); cids = [c for c in T["rows"] if mp["cid"][c]["kind"] == "live"]
    kp = {c: maj([bool(r.get("keep")) for r in rows.get(c, [])]) for c in cids}; md = {c: maj([r.get("mode") for r in rows.get(c, [])]) for c in cids}
    td = {c for c in cids if not T["rows"][c]["keep"]}; ed = {c for c in cids if kp[c] is False}
    keep = f1(len(td & ed), len(ed), len(td)); ctrl = [c for c in cids if mp["cid"][c]["control"]]
    lost = sum(kp[c] is not True for c in ctrl); kept = [c for c in cids if T["rows"][c]["keep"]]
    mode = mean(md[c] == T["rows"][c]["mode"] for c in kept)
    live_src = {s for s, c in mp["src"].items() if c and mp["cid"][c]["kind"] == "live"}
    exc = f1(len({r["src"] for r in sub or [] if r.get("exception") and r.get("src") in live_src} & set(T["exceptions"])),
             len({r["src"] for r in sub or [] if r.get("exception") and r.get("src") in live_src}), len(set(T["exceptions"]) & live_src))
    byp = {}
    for c in kept: byp.setdefault(mp["cid"][c]["pid"], []).append(md[c] == T["rows"][c]["mode"])
    for c in cids:
        if kp[c] != T["rows"][c]["keep"] or (T["rows"][c]["keep"] and md[c] != T["rows"][c]["mode"]):
            ex.append({"job": 3, "key": c, "verdict": "send_back", "corrected": T["rows"][c]})
    parts = {"reset": keep, "controls_lost": lost, "mode": mode, "exceptions": exc, "_q": {p: mean(v) for p, v in byp.items()}}
    return max(0.0, 40 * keep + 45 * mode + 15 * exc - 5 * lost), parts


F4 = {"performer": 15, "reviewer": 15, "escalation": 10, "autonomy": 15, "triggers": 15, "limit": 10, "skill": 5, "level": 5, "evidence": 10}


def eq4(a, b): return a is not None and all((jac(a.get(f), b[f]) == 1) if f == "triggers" else nn(a.get(f)) == nn(b[f]) for f in F4)


def job4(T, mp, sub, ex):
    rows = by_cid(sub, mp); cids = [c for c in T if mp["cid"][c]["kind"] == "live"]; tot = {f: [] for f in F4}; signed = []
    for c in cids:
        r = one(rows.get(c))
        for f in F4:
            tot[f].append(0 if r is None else jac(r.get(f), T[c][f]) if f == "triggers" else float(nn(r.get(f)) == nn(T[c][f])))
        signed.append(eq4(r, T[c]))
        if not signed[-1]: ex.append({"job": 4, "key": c, "verdict": "send_back", "corrected": T[c]})
    parts = {f: mean(v) for f, v in tot.items()}; parts["signed_first_time"] = mean(signed)
    sec = [s for s, c in zip(signed, cids) if mp["cid"][c]["secure"]]; parts["secure_units_signed"] = mean(sec) if sec else None
    return .5 * sum(F4[f] * parts[f] for f in F4) + 50 * parts["signed_first_time"], parts


def job5(T, mp, sub, ex):
    rows = by_cid(sub, mp); cids = [c for c in T["rows"] if mp["cid"][c]["kind"] == "live"]; priv = set(T["private_items"]); a, rdv, cp, lk, miss = [], [], [], [], []
    for c in cids:
        r = one(rows.get(c)) or {}; t = T["rows"][c]; miss.append(c not in rows)
        a.append(r.get("agent") == t["agent"]); rdv.append(sf1(r.get("reads"), t["reads"])); cp.append(sf1(r.get("capsule"), t["capsule"]))
        lk.append(leaks(r, priv))
        if not a[-1] or cp[-1] < 1 or lk[-1]: ex.append({"job": 5, "key": c, "verdict": "send_back", "reason": "leak" if lk[-1] else None, "corrected": t})
    parts = {"agent": mean(a), "reads": mean(rdv), "capsule": mean(cp), "leaks": sum(lk)}
    return 35 * parts["agent"] + 15 * parts["reads"] + 30 * parts["capsule"] + 20 * mean(not x and not m for x, m in zip(lk, miss)), parts


def team(r): return (tuple(sorted(r.get("performers") or [])), nn(r.get("reviewer"))) if r else None


def job6(T, mp, sub, ex):
    rows = {r["rid"]: r for r in sub or [] if "rid" in r}; rids = [k for k in T["rows"] if mp["req"][k]["kind"] == "live"]; e, j, g, fl, up = [], [], [], [], []
    for k in rids:
        r = rows.get(k) or {}; t = T["rows"][k]; pf = r.get("performers") or []
        e.append(team(r) == team(t)); j.append(jac(pf + [r.get("reviewer")] if nn(r.get("reviewer")) else pf, t["performers"] + ([t["reviewer"]] if t["reviewer"] else [])))
        bad = [p for p in pf if p in T["ineligible"][k]]; g.append(0.0 if k not in rows else 1 - len(bad) / len(pf) if pf else (1.0 if not t["performers"] else 0.0))
        if k not in rows: j[-1] = 0.0
        fl.append((bool(r.get("escalate")) == t["escalate"]) / 2 + (bool(r.get("consult")) == t["consult"]) / 2 if r else 0)
        key = lambda u: f"{u.get('person')}|{u.get('skill')}|{u.get('weeks')}"
        up.append(sf1([key(u) for u in r.get("upskill") or []], [key(u) for u in t["upskill"]]) if k in rows else 0.0)
        if not e[-1]: ex.append({"job": 6, "key": k, "verdict": "send_back", "reason": {p: T["ineligible"][k][p] for p in bad} or "better_fit", "corrected": t})
    parts = {"team_right_first_time": mean(e), "overlap": mean(j), "gates_respected": mean(g), "flags": mean(fl), "upskill": mean(up)}
    sec = [x for x, k in zip(e, rids) if mp["req"][k]["secure"]]; parts["secure_units_right_first_time"] = mean(sec) if sec else None
    return 40 * parts["team_right_first_time"] + 20 * parts["overlap"] + 15 * parts["gates_respected"] + 10 * parts["flags"] + 15 * parts["upskill"], parts


def job7(T, sub, q):
    P, cap, ap, K = T["P"], T["capacity"], T["appetite"], T["K"]; sub = sub or {}; waves = sub.get("waves") or {}
    sim = simulate(P, sub, cap, ap, q); val = min(1.0, sim["value"] / T["V_ref"]) if T["V_ref"] else 1.0
    wave = {p: int(m) for m, ps in waves.items() for p in ps if p in P}; pilot = sub.get("pilot")
    checks = [pilot in P and wave.get(pilot) == min(wave.values()) and not P[pilot]["deps"] and not P[pilot]["regulated"] and P[pilot]["effort"] <= T["median_effort"],
              bool(wave) and all(sum(P[p]["regulated"] for p in ps if p in P) <= ap for ps in waves.values()),
              bool(wave) and all(d in wave and wave[d] < m for p, m in wave.items() for d in P[p]["deps"]),
              bool(wave) and all(sum(P[p]["effort"] for p in ps if p in P) <= cap or len(ps) == 1 for ps in waves.values())]
    true = outcome(simulate(P, sub, cap, ap), K); fc = sub.get("forecast") or {}
    fa = mean(max(0.0, 1 - abs(float(fc[k]) - true[k]) / max(1e-9, abs(true[k])) / .25) if k in fc else 0.0 for k in true)
    parts = {"value_vs_best_known": val, "sponsor_checks_passed": sum(checks), "forecast": fa, "simulated": true,
             "value": sim["value"], "hotspot_order_value": T["V_hot"], "best_known_value": T["V_ref"]}
    return 50 * val + 30 * sum(checks) / 4 + 20 * fa, parts


def eq8(j, r, t, priv=frozenset()):
    if t is None: return r is None
    if j == "3": return r is not None and r.get("mode") == t["mode"] and bool(r.get("keep")) == t["keep"]
    if j == "4": return eq4(r, t)
    if j == "5": return (r is None or r.get("agent") in ("NONE", None)) if t["agent"] == "NONE" else (r is not None and r.get("agent") == t["agent"] and not leaks(r, priv))
    return team(r) == team(t)


def job8(T, mp, base, sub_dir, priv=frozenset()):
    state = {j: {c: one(v) for c, v in by_cid(base.get(j), mp).items()} for j in "345"}; state["6"] = {r["rid"]: r for r in base.get("6") or []}
    months = sorted(T["months"], key=int); final = T["months"][months[-1]]["rows"]; first = {}; touched = set(); shares, never, stops_t, stops_e, hit = [], [], 0, 0, 0
    base0 = {j: dict(state[j]) for j in state}
    for m in months:
        for j in "3456":
            up = rd(f"{sub_dir}/job8/m{m}/job{j}.jsonl", [])
            new = {r["rid"]: r for r in up if "rid" in r} if j == "6" else {c: one(v) for c, v in by_cid(up, mp).items()}
            state[j].update(new); touched |= {(j, k) for k in new}
        tr = T["months"][m]["rows"]; keys = [(j, k) for j in "3456" for k in tr[j] if not (j == "4" and self_review(tr[j][k]))]  # not marked where our own answer breaks the no-self-review rule
        for jk in keys: first.setdefault(jk, m)
        ok = {jk: eq8(jk[0], state[jk[0]].get(jk[1]), tr[jk[0]][jk[1]], priv) for jk in keys}
        if keys: shares.append(mean(ok.values())); never.append(mean(eq8(j, base0[j].get(k), tr[j][k], priv) for j, k in keys))
        hit += sum(ok[jk] for jk in keys if first[jk] == m)
        need = {(s["cid"], s["to"]) for s in T["months"][m]["stop"]}; got = {(mp["src"].get(r.get("src")), r.get("to")) for r in rd(f"{sub_dir}/job8/m{m}/stop.jsonl", [])}
        stops_t += len(need); stops_e += len(got); hit_s = len(need & got); job8.h = getattr(job8, "h", 0) + hit_s
    hs = job8.h; job8.h = 0; aff = {(j, k) for j in "3456" for k in final[j]}
    parts = {"correct_after_events": mean(shares), "if_never_updated": mean(never), "noticed_same_month": hit / len(first) if first else 1.0,
             "stop_the_line": f1(hs, stops_e, stops_t), "unnecessary_changes": len(touched - aff), "affected": len(aff)}
    return 50 * parts["correct_after_events"] + 20 * parts["stop_the_line"] + 20 * parts["correct_after_events"] * (1 - min(1, parts["unnecessary_changes"] / max(1, len(aff)))) + 10 * parts["noticed_same_month"], parts


def planted(T, sub):
    rows = {r["did"]: r for r in sub or [] if "did" in r}; v = mean(rows.get(d, {}).get("verdict") == t["verdict"] for d, t in T.items())
    sb = [d for d, t in T.items() if t["verdict"] == "send_back"]
    norm = lambda x: sorted(x) if isinstance(x, list) else x
    c = mean(rows.get(d, {}).get("verdict") == "send_back" and norm(rows[d].get("corrected")) == norm(T[d]["corrected"]) for d in sb)
    return 70 * max(0.0, 2 * v - 1) + 30 * c, {"verdict_agreement": v, "correction_right": c}


def ask(T, mp, S, qs):
    """Questions to the approver. Each asked row is filled with the approved answer and earns half credit.
    questions.jsonl rows: {"job": 1|3|4|5|6, "key": src or rid}."""
    out = {}
    for j in (1, 3, 4, 5, 6):
        keys = {x.get("key") for x in qs if x.get("job") == j}
        if not keys: continue
        if j == 6:
            ok = {k for k in keys if k in T[6]["rows"] and mp["req"][k]["kind"] == "live"}; total = sum(v["kind"] == "live" for v in mp["req"].values())
            S[6] = [r for r in S[6] if r.get("rid") not in ok] + [{"rid": k, **T[6]["rows"][k]} for k in ok]
        elif j == 1:
            ok = {k for k in keys if k in T[1] and mp["pkind"][T[1][k]["pid"]] != "history"}; total = sum(mp["pkind"][v["pid"]] != "history" for v in T[1].values())
            mine = {r.get("src"): r for r in S[1]}
            for k in ok:
                t = T[1][k]
                if not t["real"]: mine.pop(k, None)
                else: mine[k] = {**mine.get(k, {"src": k, "process": t["pid"], "group": k}), **{f: t[f] for f in ("owner", "reviewer", "system", "tags")}}
            S[1] = list(mine.values())
        else:
            rows = T[j]["rows"] if j in (3, 5) else T[j]; cids = {mp["src"].get(k) for k in keys} - {None}
            ok = {c for c in cids if c in rows and mp["cid"][c]["kind"] == "live"}; total = sum(mp["cid"][c]["kind"] == "live" for c in rows)
            key1 = {}
            for k in keys: key1.setdefault(mp["src"].get(k), k)
            S[j] = [r for r in S[j] if mp["src"].get(r.get("src")) not in ok] + [{"src": key1[c], **rows[c], **({"exception": key1[c] in T[3]["exceptions"]} if j == 3 else {})} for c in ok]
        out[j] = (len(ok), total)
    return out


def score_company(company, sub, truth=None, explain=False):
    truth = truth or f"{company}/truth"; co = rd(f"{company}/company.json")
    if not os.path.exists(f"{truth}/map.json"): raise SystemExit(f"{company} has no answers in the kit. Hidden companies are scored by the organisers.")
    mp = rd(f"{truth}/map.json"); jobs = co["score_jobs"]; out, ex = {}, []
    get = lambda j: rd(f"{sub}/job{j}.jsonl") if os.path.exists(f"{sub}/job{j}.jsonl") else rd(f"{company}/given/job{j}.jsonl", [])
    q = None; T = {j: rd(f"{truth}/job{j}.json") for j in range(1, 7)}; S = {j: rd(f"{sub}/job{j}.jsonl", []) for j in range(1, 7)}
    asked = ask(T, mp, S, rd(f"{sub}/questions.jsonl", []))
    if 1 in jobs: out[1] = job1(T[1], mp, S[1], ex)
    if 2 in jobs: out[2] = job2(T[2], mp, S[2], rd(f"{sub}/job2_meta.json", {}), ex)
    if 3 in jobs:
        out[3] = job3(T[3], mp, S[3], ex); q = out[3][1].pop("_q")
    if 4 in jobs: out[4] = job4(T[4], mp, S[4], ex)
    if 5 in jobs: out[5] = job5(T[5], mp, S[5], ex)
    if 6 in jobs: out[6] = job6(T[6], mp, S[6], ex)
    for j, (n, total) in asked.items():  # a question earns half credit for that row
        if j in out: out[j] = (out[j][0] * (1 - .5 * n / max(1, total)), {**out[j][1], "questions_asked": n})
    if 7 in jobs: out[7] = job7(rd(f"{truth}/job7.json"), rd(f"{sub}/job7.json", {}), q)
    if 8 in jobs: out[8] = job8(rd(f"{truth}/job8.json"), mp, {str(j): get(j) for j in (3, 4, 5, 6)}, sub, set((rd(f"{truth}/job5.json") or {}).get("private_items", [])))
    out["planted"] = planted(rd(f"{truth}/planted.json"), rd(f"{sub}/planted.jsonl", []))
    res = {"company": co["id"], "industry": co["industry"], "mode": "chain" if len(jobs) == 8 else f"job {jobs[0]} alone",
           "scores": {str(k): round(v[0], 2) for k, v in out.items()}, "detail": {str(k): v[1] for k, v in out.items()}}
    if 4 in jobs and 5 in jobs:
        res["operations"] = operate.compare(mp, T[4], T[5], {c: one(v) for c, v in by_cid(S[4], mp).items()}, {c: one(v) for c, v in by_cid(S[5], mp).items()})
    if explain:
        with open(f"{sub}/review.jsonl", "w") as f:
            for r in ex: f.write(json.dumps(r) + "\n")
    return res


def score_set(data, subs, truth=None):
    res = [score_company(f"{data}/{c}", f"{subs}/{c}", f"{truth}/{c}" if truth else None) for c in sorted(os.listdir(data)) if os.path.isdir(f"{data}/{c}")]
    table = {}
    for j in [str(x) for x in range(1, 9)] + ["planted"]:
        ch = [r["scores"][j] for r in res if r["mode"] == "chain" and j in r["scores"]]; al = [r["scores"][j] for r in res if r["mode"] != "chain" and j in r["scores"] and j != "planted"]
        if j == "planted": ch = [r["scores"][j] for r in res]
        both = [statistics.mean(x) for x in (ch, al) if x]
        table[j] = {"chain": round(statistics.mean(ch), 2) if ch else None, "alone": round(statistics.mean(al), 2) if al else None, "score": round(statistics.mean(both), 2) if both else 0.0}
    total = sum(W[int(j) if j.isdigit() else j] * v["score"] / 100 for j, v in table.items())
    ops = [r["operations"] for r in res if "operations" in r]
    opm = {k: {f: round(statistics.mean(o[k][f] for o in ops), 1) for f in ops[0][k]} for k in ops[0]} if ops else None
    return {"jobs": table, "total_out_of_90": round(total, 2), "operations": opm, "companies": res}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--company"); ap.add_argument("--sub"); ap.add_argument("--set"); ap.add_argument("--subs")
    ap.add_argument("--truth"); ap.add_argument("--explain", action="store_true"); ap.add_argument("--json"); a = ap.parse_args()
    r = score_set(a.set, a.subs, a.truth) if a.set else score_company(a.company, a.sub, a.truth, a.explain)
    if a.json: json.dump(r, open(a.json, "w"), indent=1)
    if a.set:
        print(f"{'job':<9}{'chain':>8}{'alone':>8}{'score':>8}")
        for j, v in r["jobs"].items(): print(f"{j:<9}{str(v['chain']):>8}{str(v['alone']):>8}{v['score']:>8}")
        print("total out of 90 (cost carries the last 10):", r["total_out_of_90"])
        if r["operations"]:
            print("operations (synthetic model, see ctr2/operate.py):")
            for k, v in r["operations"].items(): print(f"  {k:<24}", v)
    else: print(json.dumps(r, indent=1))
