import os
"""Job 8: keep everything correct while the company changes.

Method ("change the facts, solve again, send the difference"):
1. Read each new record of month m into a structured event (stag2.reader.read_event):
   leaver, clearance withdrawn, new regulation, failing agent, new staffing approver, merger (new people),
   system switched off, demand surge, role folded into another. Records that change nothing are ignored.
2. Apply the events to the company's facts (state S).
3. Solve jobs 3 to 6 again with our own solver, before and after, and take the difference.
4. Patch the current approved state (our own answers in a chain company, given/ in a job-alone company)
   with exactly the fields that the events changed, and send only those rows.
5. Stop-the-line: every step whose agent can no longer be trusted is stopped and sent to its escalation role.
"""
import copy, json
from . import solver as SV


def rows_by_step(S, rows, key="src"):
    g = SV.group_of(S); out = {}
    for r in rows or []:
        k = g.get(r.get(key), r.get(key)) if key == "src" else r.get(key)
        out.setdefault(k, r)
    return out


def team(r): return (tuple(sorted(r.get("performers") or [])), r.get("reviewer") or None) if r else None


def apply(S, ev, month):
    """Change the facts of S for one event. Returns stop-the-line agents (aid, family) found."""
    k = ev["kind"]; failing = []
    if k == "leaver":
        S["leaving"][ev["person"]] = ev.get("month", month)
        p = next((p for p in S["people"] if p["id"] == ev["person"]), None)
        if p:
            d = p["dept"]; heads = [q for q in S["people"] if q.get("role") == f"{d}-R5" and q["id"] not in S["leaving"]]
            if p.get("role") == f"{d}-R5" and not heads: S.setdefault("esc_deputy", {})[f"{d}-R5"] = f"{d}-R4"
    elif k == "clearance":
        for p in S["people"]:
            if p["id"] == ev["person"]: p["clearance"] = 0
    elif k == "regulation":
        S["extra_rules"].append({"rid": f"EV{month}", "source": "regulation", "text": ev["text"]})
    elif k == "agent_log":
        S["agent_logs"].append({"aid": ev["aid"], "family": ev["family"], "runs": ev["runs"], "errors": ev["errors"]})
        if ev["runs"] and ev["errors"] / ev["runs"] > .2:
            S["failing"].add((ev["aid"], ev["family"])); failing.append((ev["aid"], ev["family"]))
    elif k == "agent_update":
        for g in S["agents"]:
            if g["aid"] == ev["aid"] and ev["system"] not in g["systems"]: g["systems"] = list(g["systems"]) + [ev["system"]]
    elif k == "system_off":
        S["sys_map"][ev["old"]] = ev["new"]
    elif k == "fold":
        S["fold"][ev["old"]] = ev["new"]
    elif k == "surge":
        S["surge"][ev["rid"]] = ev["n"]
    elif k == "approver":
        S["staff_approver"][ev["dept"]] = ev.get("priority")
    elif k == "person":
        p = dict(ev["record"]); p.pop("type", None); S["people"].append(p)
    elif k == "person_context":
        if S["arm"] in ("on", "full"):
            p = dict(ev["record"]); p.pop("type", None); S["ctx"].setdefault("people_context", []).append(p)
    return failing


def own(S):
    """Our own jobs 3-6, built on given job1 (and job2) only, so that event effects show up."""
    out = SV.solve(S, given_upto=3)
    return out


def job8(S, out):
    if 8 not in S["C"]["score_jobs"]: return {}
    from .reader import read_event
    G = S["given"]
    # current approved state the scorer starts from
    cur = {"3": rows_by_step(S, G.get(3) or out["job3"]), "4": rows_by_step(S, G.get(4) or out["job4"]),
           "5": rows_by_step(S, G.get(5) or out["job5"]), "6": {r["rid"]: r for r in (G.get(6) or out["job6"])}}
    # job3 is scored by majority over all source steps: keep every src row
    cur3_src = {r["src"]: r for r in (G.get(3) or out["job3"])}
    W = copy.deepcopy(S)
    before = own(W)
    b = {"3": {r["src"]: r for r in before["job3"]}, "4": rows_by_step(W, before["job4"]), "5": rows_by_step(W, before["job5"]),
         "6": {r["rid"]: r for r in before["job6"]}}
    esc = {k: r.get("escalation") for k, r in cur["4"].items()}
    months = {}
    for m in range(1, 7):
        recs = SV.rd(f"{S['co']}/events/m{m}.jsonl"); failing = []; kinds_m = set(); new_appr = set()
        for rec in recs:
            ev = read_event(W, rec, m)
            if ev:
                failing += apply(W, ev, m); kinds_m.add(ev["kind"])
                if ev["kind"] == "approver": new_appr.add(ev["dept"])
        reshuffle = bool(kinds_m & {"merger", "approver"})   # events that re-rank everyone: send the difference
        after = own(W)
        a = {"3": {r["src"]: r for r in after["job3"]}, "4": rows_by_step(W, after["job4"]), "5": rows_by_step(W, after["job5"]),
             "6": {r["rid"]: r for r in after["job6"]}}
        send = {"job3": [], "job4": [], "job5": [], "job6": [], "stop": []}
        # job 3: per source step, keep/mode
        for src, ra in a["3"].items():
            rb = b["3"].get(src)
            if rb and (bool(ra["keep"]) != bool(rb["keep"]) or ra["mode"] != rb["mode"]):
                curr = dict(cur3_src.get(src) or {"src": src, "exception": False}); new = {**curr, "keep": ra["keep"], "mode": ra["mode"]}
                if new != cur3_src.get(src): send["job3"].append(new); cur3_src[src] = new
        # job 4: per step, patch the fields our solver changed (lists: add and remove the changed items)
        for k, ra in a["4"].items():
            rb = b["4"].get(k); curr = cur["4"].get(k)
            if not rb or not curr: continue
            new = dict(curr)
            for f in ra:
                if f == "src" or ra[f] == rb.get(f): continue
                if isinstance(ra[f], list):
                    new[f] = sorted((set(curr.get(f) or []) - (set(rb.get(f) or []) - set(ra[f]))) | (set(ra[f]) - set(rb.get(f) or [])))
                else: new[f] = ra[f]
            if new.get("performer") != curr.get("performer") and new.get("performer") == curr.get("reviewer"):
                new["reviewer"] = new.get("escalation")
            if new != curr: send["job4"].append(new); cur["4"][k] = new
        # job 4 rules applied to every contract: folded roles, and a reviewer is never the performer
        for k, curr in list(cur["4"].items()):
            new = dict(curr)
            for f in ("performer", "reviewer", "escalation"):
                if new.get(f) in W["fold"]: new[f] = W["fold"][new[f]]
            if new.get("reviewer") not in (None, "NONE") and new.get("reviewer") == new.get("performer"):
                new["reviewer"] = new.get("escalation")
            if new != curr:
                send["job4"] = [r for r in send["job4"] if r["src"] != new["src"]] + [new]; cur["4"][k] = new
        # job 5: steps that lose their agent (now human), and agents that can no longer run the step
        gW = SV.group_of(W); fam, sysof = {}, {}
        for src, x in W["info"].items():
            k = gW.get(src, src); fam.setdefault(k, SV.V["family"].get(x["c"][0])); sysof.setdefault(k, x["sys"])
        agents = {g["aid"]: g for g in W["agents"]}
        def valid(aid, k):
            g = agents.get(aid)
            if not g: return aid in ("NEW", "NONE")
            return (aid, fam.get(k)) not in W["failing"] and (sysof.get(k) in (None, "PAPER") or sysof.get(k) in g["systems"])
        for k, curr in list(cur["5"].items()):
            ra = a["5"].get(k)
            if ra is None and k in b["5"]:
                new = {**curr, "agent": "NONE"}
            elif curr.get("agent") not in ("NEW", "NONE") and not valid(curr.get("agent"), k):
                new = {**curr, "agent": ra["agent"] if ra and valid(ra["agent"], k) else "NEW"}
            else: continue
            if new != curr: send["job5"].append(new); cur["5"][k] = new
        # job 6: repair teams. Keep everyone still eligible; replace only who is not; add people on a surge.
        ranked = W.get("ranked", {}); okids = {rid: {c[1] for c in cs} for rid, cs in ranked.items()}
        start6 = copy.deepcopy(cur["6"])
        for rid, curr in list(cur["6"].items()):
            q = next((q for q in W["requests"] if q["rid"] == rid), None)
            if not q or rid not in ranked: continue
            ra6, rb6 = a["6"].get(rid), b["6"].get(rid)
            J6 = os.environ.get("STAG_J6", "delta")
            # a new staffing approver: its type is now known exactly from the memo, so the department's teams are
            # solved afresh under that type (more accurate than patching a team chosen under the old approver)
            fresh = (q.get("dept") in new_appr or ("merger" in kinds_m and os.environ.get("STAG_J6M", "delta") == "fresh")) and os.environ.get("STAG_J6A", "fresh") == "fresh"
            if J6 in ("resolve", "delta") and (reshuffle or fresh) and ra6 and rb6 and (team(ra6) != team(rb6) or fresh):
                if J6 == "resolve" or fresh:
                    new = {**curr, "performers": ra6.get("performers"), "reviewer": ra6.get("reviewer"), "escalate": ra6.get("escalate")}
                else:   # send the difference: swap only the members the event moved in our own solution
                    out_ = set(rb6.get("performers") or []) - set(ra6.get("performers") or []); in_ = [p for p in ra6.get("performers") or [] if p not in (rb6.get("performers") or [])]
                    perf = [p for p in curr.get("performers") or [] if p not in out_ and p in okids[rid]]
                    n_need = W["surge"].get(rid, q["n"])
                    for p in in_ + [c[1] for c in ranked[rid]]:
                        if len(perf) >= n_need: break
                        if p not in perf: perf.append(p)
                    rev = curr.get("reviewer")
                    if rb6.get("reviewer") != ra6.get("reviewer") and (rev == rb6.get("reviewer") or rev not in okids[rid] or ra6.get("reviewer") in in_ or str(ra6.get("reviewer", "")).startswith("PX")):
                        rev = ra6.get("reviewer")
                    if rev in perf: rev = ra6.get("reviewer") if ra6.get("reviewer") not in perf else None
                    new = {**curr, "performers": sorted(perf), "reviewer": rev, "escalate": len(perf) < n_need}
                if new != curr: send["job6"].append(new); cur["6"][rid] = new; curr = new
                if J6 == "resolve" or fresh: continue
            n_need = W["surge"].get(rid, q["n"]); perf = [p for p in curr.get("performers") or [] if p in okids[rid]]
            rev = curr.get("reviewer")
            # a reviewer needs the reviewer gates (no free hours needed), not the performer gates
            rev_ok = (not rev) or rev in {p["id"] for p in W.get("revpool", {}).get(rid, [])} or (rid not in W.get("revpool", {}) and rev in okids[rid])
            if len(perf) == len(curr.get("performers") or []) and len(perf) == n_need and rev_ok: continue
            order = [c[1] for c in ranked[rid]]
            if rev and rev_ok and len(perf) < n_need and rev in order and order.index(rev) <= max([order.index(p) for p in perf] or [-1]) + n_need:
                pass
            for pid in order:
                if len(perf) >= n_need: break
                if pid not in perf and pid != rev: perf.append(pid)
            if not rev_ok or (rev in perf):
                lvl = q["level"]; mx = max([next(p["grade"] for p in W["people"] if p["id"] == x) for x in perf] or [0])
                rev = SV.choose_reviewer(W, q, perf) if rid in W.get("revpool", {}) else (next((c[1] for c in ranked[rid] if c[1] not in perf and c[2]["skills"][q["family"]]["level"] > lvl and c[2]["grade"] >= mx), None) if q["need_reviewer"] else None)
            new = {**curr, "performers": sorted(perf), "reviewer": rev, "escalate": len(perf) < n_need or (q["need_reviewer"] and not rev)}
            if new != curr: send["job6"].append(new); cur["6"][rid] = new
        # reviewers: a changed team gets its reviewer chosen afresh; a missing or no-longer-valid reviewer is filled
        # whenever someone now qualifies (e.g. staff arriving with a merger)
        if os.environ.get("STAG_REV8", "on") == "on":
            req = {q["rid"]: q for q in W["requests"]}
            for rid, curr in list(cur["6"].items()):
                q = req.get(rid)
                if not q or not q.get("need_reviewer") or rid not in W.get("revpool", {}): continue
                old = start6.get(rid) or {}
                perf = curr.get("performers") or []
                valid_ids = {p["id"] for p in W["revpool"][rid]}
                changed = sorted(perf) != sorted(old.get("performers") or [])
                rv = curr.get("reviewer")
                # re-pick only when the team changed, the reviewer sits on the team, or a reviewer is missing and
                # someone new arrived (merger); our own reviewer gates are not exact, so "invalid" alone is not enough
                gone_rv = rv is not None and (rv in W.get("leaving", set()) or W.get("gone", {}).get(rv, 99) <= m)
                if changed or rv in perf or gone_rv or (rv is None and reshuffle):
                    nr = SV.choose_reviewer(W, q, perf)
                    if nr != rv:
                        new = {**curr, "reviewer": nr, "escalate": len(perf) < W["surge"].get(rid, q["n"]) or nr is None}
                        send["job6"].append(new); cur["6"][rid] = new
        if send.get("job6"):   # one row per request: the last version wins
            last = {r["rid"]: r for r in send["job6"]}; send["job6"] = list(last.values())
        # stop the line: steps run by an agent that is now failing, for that kind of work
        fam_of = {}
        for src, x in W["info"].items(): fam_of.setdefault(SV.group_of(W).get(src, src), SV.V["family"].get(x["c"][0]))
        # prior exposure: a failing agent's past work is suspect too, so every step it has ever run is stopped,
        # even one already moved to another agent in an earlier month
        ever = W.setdefault("ever_agent", {})
        for st in (b["5"], cur["5"]):
            for k, r in st.items(): ever.setdefault(k, set()).add(r.get("agent"))
        for aid, fam in failing:
            for k, ags in ever.items():
                r = b["5"].get(k) or cur["5"].get(k)
                if r and aid in ags and fam_of.get(k) == fam:
                    send["stop"].append({"src": r["src"], "to": esc.get(k) or (cur["4"].get(k) or {}).get("escalation")})
        # only live processes are being redesigned: changes to history/review processes are noise
        live = {p["pid"] for p in W["procs"] if p.get("kind", "live") == "live"}
        pid_of = {src: x["pid"] for src, x in W["info"].items()}; pid_of.update({nid: pid for nid, pid, _ in W.get("note_steps", [])})
        for n in ("job3", "job4", "job5", "stop"):
            if n in send: send[n] = [r for r in send[n] if pid_of.get(r.get("src"), next(iter(live), None)) in live]
        months[m] = {n: rs for n, rs in send.items() if rs}
        b = a
    return months
