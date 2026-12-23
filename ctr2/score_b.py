"""Second scorer. A different, stricter measure written separately from score.py:
the share of items the approver would sign with no change at all.

python -m ctr2.score_b --set data/dev --subs out
python -m ctr2.score_b --set data/dev --subs out_a --against out_b     # who is ahead on both scorers
An entry counts as ahead on a job only where both scorers agree.
"""
import argparse, json, os, statistics
from .score import rd, by_cid, maj, one, leaks, self_review, nn, eq4, eq8, team, job7, score_set

def share(xs):
    xs = list(xs); return 100.0 * sum(bool(x) for x in xs) / len(xs) if xs else 100.0
norm = lambda x: sorted(map(str, x)) if isinstance(x, list) else x


def strict_company(company, sub, truth=None):
    truth = truth or f"{company}/truth"; co = rd(f"{company}/company.json"); mp = rd(f"{truth}/map.json"); jobs = co["score_jobs"]; out = {}
    S = lambda j: rd(f"{sub}/job{j}.jsonl", []); live = lambda c: mp["cid"][c]["kind"] == "live"
    if 1 in jobs:
        T = {k: v for k, v in rd(f"{truth}/job1.json").items() if mp["pkind"][v["pid"]] != "history"}; rows = {r.get("src"): r for r in S(1)}
        mine, theirs = {}, {}
        for k, v in T.items():
            if v["real"]: theirs.setdefault(v["group"], set()).add(k)
            if k in rows: mine.setdefault((v["pid"], str(rows[k].get("group"))), set()).add(k)
        ok = []
        for k, v in T.items():
            r = rows.get(k)
            if not v["real"]: ok.append(r is None); continue
            ok.append(r is not None and r.get("process") in (None, v["pid"]) and all(nn(r.get(f)) == nn(v[f]) for f in ("owner", "reviewer", "system")) and set(r.get("tags") or []) == set(v["tags"])
                      and mine[(v["pid"], str(r.get("group")))] == theirs[v["group"]])
        out["1"] = share(ok)
    if 2 in jobs:
        T = rd(f"{truth}/job2.json")["score"]; rows = by_cid(S(2), mp); cids = sorted(c for c in T if live(c)); con = tot = 0
        mine = {c: statistics.mean(float(r.get("score", 0)) for r in rows[c]) if c in rows else None for c in cids}
        for i in range(len(cids)):
            for j in range(i + 1, len(cids), 3):
                a, b = cids[i], cids[j]
                if T[a] == T[b]: continue
                tot += 1; con += mine[a] is not None and mine[b] is not None and (mine[a] > mine[b]) == (T[a] > T[b]) and mine[a] != mine[b]
        out["2"] = 100.0 * max(0.0, 2 * con / tot - 1) if tot else 100.0
    if 3 in jobs:
        T = rd(f"{truth}/job3.json"); rows = by_cid(S(3), mp); exc = set(T["exceptions"]); flagged = {r.get("src") for r in S(3) if r.get("exception")}; members = {}
        for s, c in mp["src"].items():
            if c: members.setdefault(c, set()).add(s)
        ok = []
        for c, t in T["rows"].items():
            if not live(c): continue
            k = maj([bool(r.get("keep")) for r in rows.get(c, [])]); m = maj([r.get("mode") for r in rows.get(c, [])])
            ok.append(k == t["keep"] and (not t["keep"] or m == t["mode"]) and (members[c] & flagged) == (members[c] & exc))
        out["3"] = share(ok)
    if 4 in jobs:
        T = rd(f"{truth}/job4.json"); rows = by_cid(S(4), mp); out["4"] = share(eq4(one(rows.get(c)), t) for c, t in T.items() if live(c))
    if 5 in jobs:
        T = rd(f"{truth}/job5.json"); rows = by_cid(S(5), mp); priv = set(T["private_items"]); ok = []
        for c, t in T["rows"].items():
            if not live(c): continue
            r = one(rows.get(c)) or {}
            ok.append(r.get("agent") == t["agent"] and set(r.get("reads") or []) == set(t["reads"]) and set(r.get("capsule") or []) == set(t["capsule"]) and not leaks(r, priv))
        out["5"] = share(ok)
    if 6 in jobs:
        T = rd(f"{truth}/job6.json")["rows"]; rows = {r.get("rid"): r for r in S(6)}; up = lambda r: sorted(f"{u.get('person')}|{u.get('skill')}|{u.get('weeks')}" for u in r.get("upskill") or [])
        out["6"] = share(k in rows and team(rows[k]) == team(t) and bool(rows[k].get("escalate")) == t["escalate"] and bool(rows[k].get("consult")) == t["consult"] and up(rows[k]) == up(t)
                         for k, t in T.items() if mp["req"][k]["kind"] == "live")
    if 7 in jobs:
        _, p = job7(rd(f"{truth}/job7.json"), rd(f"{sub}/job7.json", {}), None); out["7"] = 100.0 * (p["sponsor_checks_passed"] == 4 and p["value_vs_best_known"] >= .95)
    if 8 in jobs:
        T = rd(f"{truth}/job8.json"); get = lambda j: rd(f"{sub}/job{j}.jsonl") if os.path.exists(f"{sub}/job{j}.jsonl") else rd(f"{company}/given/job{j}.jsonl", [])
        state = {j: {c: one(v) for c, v in by_cid(get(j), mp).items()} for j in "345"}; state["6"] = {r["rid"]: r for r in get(6) or []}
        for m in sorted(T["months"], key=int):
            for j in "3456":
                u = rd(f"{sub}/job8/m{m}/job{j}.jsonl", []); state[j].update({r["rid"]: r for r in u if "rid" in r} if j == "6" else {c: one(v) for c, v in by_cid(u, mp).items()})
        fin = T["months"][max(T["months"], key=int)]["rows"]; pv = set((rd(f"{truth}/job5.json") or {}).get("private_items", []))
        out["8"] = share(eq8(j, state[j].get(k), fin[j][k], pv) for j in "3456" for k in fin[j] if not (j == "4" and self_review(fin[j][k])))
    T = rd(f"{truth}/planted.json"); rows = {r.get("did"): r for r in rd(f"{sub}/planted.jsonl", [])}
    out["planted"] = share(rows.get(d, {}).get("verdict") == t["verdict"] and (t["verdict"] == "approve" or norm(rows[d].get("corrected")) == norm(t["corrected"])) for d, t in T.items())
    return out


def strict_set(data, subs, truth=None):
    res = [strict_company(f"{data}/{c}", f"{subs}/{c}", f"{truth}/{c}" if truth else None) for c in sorted(os.listdir(data)) if os.path.isdir(f"{data}/{c}")]
    return {j: round(statistics.mean(r[j] for r in res if j in r), 2) for j in [str(x) for x in range(1, 9)] + ["planted"] if any(j in r for r in res)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--set", required=True); ap.add_argument("--subs", required=True); ap.add_argument("--against"); ap.add_argument("--truth"); ap.add_argument("--json"); a = ap.parse_args()
    b1 = strict_set(a.set, a.subs, a.truth)
    if not a.against:
        print("signed with no change at all, per cent:"); [print(f"  {j:<8}{v:>7}") for j, v in b1.items()]
        if a.json: json.dump(b1, open(a.json, "w"), indent=1)
    else:
        b2 = strict_set(a.set, a.against, a.truth); a1 = score_set(a.set, a.subs, a.truth)["jobs"]; a2 = score_set(a.set, a.against, a.truth)["jobs"]
        print(f"{'job':<9}{'graded':>16}{'strict':>16}  verdict")
        for j in b1:
            g = (a1[j]["score"] > a2[j]["score"]) - (a1[j]["score"] < a2[j]["score"]); s = (b1[j] > b2[j]) - (b1[j] < b2[j])
            v = "first entry ahead" if g > 0 and s > 0 else "second entry ahead" if g < 0 and s < 0 else "level" if g == 0 and s == 0 else "scorers do not agree"
            print(f"{j:<9}{a1[j]['score']:>7} v {a2[j]['score']:<6}{b1[j]:>7} v {b2[j]:<6}  {v}")
