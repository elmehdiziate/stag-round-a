"""Plain-code baseline. No model: string matching on the wording seen in the training companies
(train_vocab.json), the written rules, and the most common defaults. Reads no context folder (arm "off").

python -m baselines.plain_code --company data/dev/D01 --out out/D01

With --llm and --model, a general model does the reading (step names, log labels, notes, rules, unseen log layouts)
and the same written rules do the rest. That is the "general model with the written briefing" comparison:
python -m baselines.plain_code --set data/round_a --out out_general --llm http://localhost:8000/v1 --model <name>
"""
import argparse, datetime as dt, json, os, re, statistics
from ctr2.simulate import simulate, outcome

V = json.load(open(os.path.join(os.path.dirname(__file__), "train_vocab.json")))
OBJS = sorted(V["obj"], key=len, reverse=True); ACTS = sorted(V["act"], key=len, reverse=True)
KNOWN = [["activity", "performer", "approver", "manual", "runs", "sent_back", "amended", "wait_hours", "minutes"],
         ["task_label", "done_by", "approved_by", "keyed_by_hand", "volume", "returns", "edits", "queue_hours", "handling_mins"],
         ["step_desc", "actor_role", "signoff_role", "manual_entry_flag", "count_6m", "rework_count", "change_count", "pending_hrs", "duration_min"]]
CLEAR = ["otherwise return it", "pass when every field", "standard rule", "fixed checklist"]
JUDGE = ["judgement", "weigh the context", "case by case", "needs experience"]
MUST = ["requires it", "cannot change", "mandated by", "obliges"]
NOTEONLY = ["isn't on any checklist", "nobody wrote this down", "unwritten step", "missing from the list"]


def rd(p):
    if not os.path.exists(p): return []
    with open(p) as f: return json.load(f) if p.endswith(".json") else [json.loads(x) for x in f if x.strip()]


def wr(p, rows):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        if isinstance(rows, dict): json.dump(rows, f)
        else:
            for r in rows: f.write(json.dumps(r) + "\n")


LLM = {"url": None, "model": None, "cache": {}, "calls": 0}
ACTN = sorted(set(V["act"].values())); OBJN = sorted(set(V["obj"].values()))
SYS_PARSE = ("You label workplace text. Reply with exactly: action|object. Choose the action from: " + ", ".join(ACTN) +
             ". Choose the object from: " + ", ".join(OBJN) + ". The text may use other words for the same thing. If there is no clear action or object, use none for that part.")


def chat(system, user, max_tokens=24):
    import urllib.request
    body = json.dumps({"model": LLM["model"], "temperature": 0, "max_tokens": max_tokens, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}).encode()
    req = urllib.request.Request(LLM["url"].rstrip("/") + "/chat/completions", body, {"Content-Type": "application/json"})
    LLM["calls"] += 1
    return json.load(urllib.request.urlopen(req, timeout=120))["choices"][0]["message"]["content"].strip()


def ask_parse(text):
    try:
        a, _, o = chat(SYS_PARSE, text).lower().partition("|"); a, o = a.strip(), o.strip()
        return (a if a in ACTN else None, o if o in OBJN else None)
    except Exception: return (None, None)


def prime(texts):
    """Resolve every distinct text once, in parallel, before the rules run."""
    from concurrent.futures import ThreadPoolExecutor
    todo = sorted({t for t in texts if t and t not in LLM["cache"]})
    with ThreadPoolExecutor(32) as ex:
        for t, r in zip(todo, ex.map(ask_parse, todo)): LLM["cache"][t] = r


def ask_layout(row):
    """Map an unseen log layout onto the nine known fields."""
    try:
        ans = json.loads(chat("A system log row is given as JSON. Reply with a JSON list of its nine keys in this order: " + ", ".join(KNOWN[0]) +
                              ". Do not include the entity or process keys.", json.dumps(row), 120))
        return ans if isinstance(ans, list) and len(ans) == 9 and all(k in row for k in ans) else None
    except Exception: return None


def parse(text):
    if LLM["url"]:
        if text not in LLM["cache"]: LLM["cache"][text] = ask_parse(text)
        return LLM["cache"][text]
    t = " " + re.sub(r"[^a-z\- ]", " ", text.lower()) + " "; o = a = None
    for x in OBJS:
        if f" {x} " in t: o = V["obj"][x]; t = t.replace(f" {x} ", "  "); break
    for x in ACTS:
        if f" {x} " in t: a = V["act"][x]; break
    return a, o


def pdate(s):
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%Y%m%d"):
        try: return dt.datetime.strptime(s, f).date()
        except ValueError: pass
    return None


def run(co, out):
    C = rd(f"{co}/company.json"); procs = rd(f"{co}/processes.jsonl"); chk = rd(f"{co}/checklists.jsonl"); notes = rd(f"{co}/notes.jsonl")
    rules = rd(f"{co}/rules.jsonl"); people = rd(f"{co}/people.jsonl"); tid = {r["title"].lower(): r["id"] for r in C["roles"]}
    dept = {r["id"]: r["dept"] for r in C["roles"]}; pname = sorted(((p["name"].lower(), p["pid"]) for p in procs), key=lambda x: -len(x[0]))
    kind = {p["pid"]: p["kind"] for p in procs}; find_pid = lambda t: next((pid for n, pid in pname if n in t.lower()), None)
    role_in = lambda t: next((i for n, i in sorted(tid.items(), key=lambda x: -len(x[0])) if n in t.lower()), None)
    logs = {}; raw = {s["id"]: rd(f"{co}/logs/{s['id']}.jsonl") for s in C["systems"]}; layout = {}
    for sid, rows in raw.items():
        layout[sid] = next((k for k in KNOWN if rows and k[0] in rows[0]), None) or (ask_layout(rows[0]) if rows and LLM["url"] else None)
    if LLM["url"]:
        prime([s["name"] for s in chk] + [n["text"] for n in notes] + [r["text"] for r in rules] + [str(r[layout[sid][0]]) for sid, rows in raw.items() if layout[sid] for r in rows])
    for s in C["systems"]:
        for r in raw[s["id"]]:
            K = layout[s["id"]]
            if not K: continue  # a layout never seen in training
            v = [r.get(k) for k in K]; c = parse(str(v[0]))
            if None in c: continue
            logs.setdefault((r["entity"], r["process"], c), []).append({"sys": s["id"], "perf": tid.get(str(v[1]).lower()), "appr": tid.get(str(v[2]).lower()) if v[2] else None,
                "manual": v[3] in (True, "Y", 1, "yes"), "runs": v[4] or 0, "back": v[5] or 0, "amend": v[6] or 0, "wait": v[7] or 0, "mins": v[8] or 0})
    feat = {}
    for n in notes:
        c = parse(n["text"]); pid = find_pid(n["text"])
        if pid and None not in c: feat.setdefault((pid, c), {"complaint": 0, "checkin": 0}); feat[(pid, c)][n["kind"] if n["kind"] in ("complaint", "checkin") else "checkin"] += 1
    regs, ctrls, sla = set(), set(), {}
    for r in rules:
        c = parse(r["text"]); pid = find_pid(r["text"]); t = r["text"].lower()
        if pid and None not in c: (ctrls if "control" in t or "must stay" in t else regs).add((pid, c))
        if r["source"] == "sla" and c[1]: sla[c[1]] = int(re.findall(r"\d+", r["text"])[0])
    # job 1
    j1, info, prev = [], {}, {}
    for s in sorted(chk, key=lambda r: (r["pid"], r["entity"], r["order"])):
        c = parse(s["name"]); L = logs.get((s["entity"], s["pid"], c), []) if None not in c else []
        if L and sum(x["runs"] for x in L) == 0: continue
        top = max(L, key=lambda x: (not x["manual"], x["runs"])) if L else None
        own = (top and top["perf"]) or s["stated_owner"]; tags = (["approval"] if top and top["appr"] else []) + (["rekey"] if len({x["sys"] for x in L}) > 1 else [])
        pk = (s["pid"], s["entity"])
        if pk in prev and dept.get(prev[pk]) != dept.get(own): tags.append("handoff")
        prev[pk] = own; g = f"{c[0]}|{c[1]}" if None not in c else s["src"]
        j1.append({"src": s["src"], "process": s["pid"], "group": g, "owner": own, "reviewer": top["appr"] if top else None, "system": top["sys"] if top else "PAPER", "tags": sorted(tags)})
        info[s["src"]] = {"c": c, "pid": s["pid"], "entity": s["entity"], "own": own, "rev": top["appr"] if top else None, "sys": top["sys"] if top else "PAPER", "L": L,
                          "tags": tags, "instr": s["instruction"].lower(), "runs": sum(x["runs"] for x in L), "mins": top["mins"] if top else 10}
    for n in notes:
        if any(m in n["text"].lower() for m in NOTEONLY):
            c = parse(n["text"]); pid = find_pid(n["text"])
            if pid and None not in c: j1.append({"src": n["nid"], "process": pid, "group": f"{c[0]}|{c[1]}", "owner": role_in(n["text"]), "reviewer": None, "system": "PAPER", "tags": []})
    wr(f"{out}/job1.jsonl", j1)
    # job 3
    j3, seen, mode = [], {}, {}
    for src, x in info.items():
        a, o = x["c"]; key = (x["pid"], x["c"]); fam = V["family"].get(a)
        sv = seen.setdefault((x["pid"], x["entity"]), set()); dup = "rekey" in x["tags"] or (fam == "verification" and o in sv)
        if fam == "verification": sv.add(o)
        manual = x["L"][0]["manual"] if x["L"] else True
        m = "humanize" if key in regs else "automate" if any(k in x["instr"] for k in CLEAR) and not manual else "augment"
        mode[src] = m; x["keep"] = (not dup) or key in ctrls; x["mode"] = m
        j3.append({"src": src, "keep": x["keep"], "mode": m, "exception": False})
    wr(f"{out}/job3.jsonl", j3)
    # job 2
    rows = []
    for src, x in info.items():
        f = feat.get((x["pid"], x["c"]), {"complaint": 0, "checkin": 0}); r = max(1, x["runs"])
        rows.append((src, [x["runs"], sum(y["back"] for y in x["L"]) / r, f["complaint"], "rekey" in x["tags"], 0, max([y["wait"] for y in x["L"]] or [0]), sum(y["amend"] for y in x["L"]) / r, f["checkin"]]))
    rank = []
    for k in range(8):
        vals = sorted({float(r[1][k]) for r in rows}); pos = {v: i / max(1, len(vals) - 1) for i, v in enumerate(vals)}; rank.append(pos)
    wr(f"{out}/job2.jsonl", [{"src": s, "score": round(sum(rank[k][float(f[k])] for k in range(8)) / 8, 5)} for s, f in rows])
    auto = {}
    for p in procs:
        xs = [x for x in info.values() if x["pid"] == p["pid"]]; tot = sum(x["mins"] * max(1, x["runs"]) for x in xs) or 1
        auto[p["pid"]] = round(sum(x["mins"] * max(1, x["runs"]) for x in xs if x["keep"] and x["mode"] == "automate") / tot, 4)
    wr(f"{out}/job2_meta.json", {"weights": {d["id"]: [.125] * 8 for d in C["depts"]}, "automatable": auto})
    # jobs 4 and 5
    j4, j5, sec = [], [], {d["id"]: d["secure"] for d in C["depts"]}; agents = rd(f"{co}/agents.jsonl"); items = rd(f"{co}/context_items.jsonl")
    tot = {}
    for r in rd(f"{co}/agent_logs.jsonl"): a = tot.setdefault((r["aid"], r["family"]), [0, 0]); a[0] += r["errors"]; a[1] += r["runs"]
    med = statistics.median([sum(y["back"] for y in x["L"]) / max(1, x["runs"]) for x in info.values()] or [0]); title = {r["id"]: r["title"].lower() for r in C["roles"]}
    for src, x in info.items():
        if not x["keep"]: continue
        a, o = x["c"]; fam = V["family"].get(a, "intake"); key = (x["pid"], x["c"]); m = x["mode"]; d = dept.get(x["own"]) or C["depts"][0]["id"]
        amount = o in V["amount"]; appr = "approval" in x["tags"]; reg = key in regs; ctrl = key in ctrls; judge = any(k in x["instr"] for k in JUDGE)
        rev = (x["own"] if (appr or ctrl or amount) else "NONE") if m == "automate" else (x["rev"] or "NONE")
        trig = (["amount_over_limit"] if amount else []) + (["missing_evidence"] if reg or ctrl else []) + (["clearance_required"] if sec.get(d) else []) + (["sensitive_case"] if o in V["sensitive"] else [])
        j4.append({"src": src, "performer": "AGENT" if m == "automate" else x["own"], "reviewer": rev, "escalation": f"{d}-R5", "autonomy": 0 if m == "humanize" else 1 if m == "augment" else 2 if (appr or ctrl or amount) else 3,
                   "triggers": trig, "limit": sla.get(o, 24) if appr else 0, "skill": fam, "level": min(5, 2 + (sum(y["back"] for y in x["L"]) / max(1, x["runs"]) > med) + judge + reg),
                   "evidence": "certified" if reg or ctrl else "observed" if judge else "any"})
        if m == "humanize": continue
        dom = V["domain"].get(o); reads = sorted({dom} | ({"financial"} if amount else set())) if dom else []
        ok = [g for g in agents if fam in g["claims"] and tot.get((g["aid"], fam), [1, 1])[0] / tot.get((g["aid"], fam), [1, 1])[1] <= .15 and (x["sys"] == "PAPER" or x["sys"] in g["systems"])]
        cap = [i["cid"] for i in items if (i["domain"] in reads and i["text"].startswith("How to read")) or (rev != "NONE" and title.get(rev, "#") in i["text"].lower() and V["fam_word"][fam] in i["text"].lower())]
        j5.append({"src": src, "agent": min(ok, key=lambda g: (g["cost"], g["aid"]))["aid"] if ok else "NEW", "reads": reads, "capsule": cap})
    wr(f"{out}/job4.jsonl", j4); wr(f"{out}/job5.jsonl", j5)
    # job 6
    true, hardno, gone = {}, {}, {}; byname = {p["name"]: p["id"] for p in people}; waive = set()
    for n in notes:
        nums = re.findall(r"\d+", n["text"])
        if n["author"] and n["kind"] == "checkin" and len(nums) == 2: true[n["author"]] = int(nums[1])
        elif n["author"] and n["kind"] == "checkin":
            for f, w in V["fam_word"].items():
                if w in n["text"].lower(): hardno[n["author"]] = f
        for nm, pid in byname.items():
            if nm in n["text"]:
                if n["kind"] == "hr" and nums: gone[pid] = int(nums[-1])
                for rid in re.findall(r"RQ\d+", n["text"]): waive.add((pid, rid))
    j6, EV, REQ, day0 = [], {"certified": 2, "observed": 1, "self": 0}, {"any": 0, "observed": 1, "certified": 2}, dt.date(2027, 1, 4)
    esc_by = {}
    for q in rd(f"{co}/requests.jsonl"):
        start = pdate(q["start"]) or day0; end = start + dt.timedelta(weeks=q["weeks"]); f = q["family"]; cand = []
        for p in people:
            sk = p["skills"].get(f)
            if p["dept"] not in q["pool"] or not sk or sk["level"] < q["level"] or EV[sk["evidence"]] < REQ[q["evidence"]]: continue
            ce = pdate(p["certificates"].get(f, "")) if f in p["certificates"] else None
            if q["evidence"] == "certified" and (p["id"], q["rid"]) not in waive and ce and ce < end: continue
            cap = true.get(p["id"], p["free_hours"])
            if cap < q["hours"] or p["clearance"] < q["clearance_min"] or (q["site"] and p["site"] != q["site"]) or hardno.get(p["id"]) == f: continue
            if p["id"] in gone and gone[p["id"]] <= (end - day0).days // 30 + 1: continue
            B = 40 * min(1, (sk["level"] - q["level"] + 1) / 2) + 15 * p["skills"].get(q["preferred_skill"], {"level": 0})["level"] / 5 + 20 * min(1, cap / q["hours"] / 1.5) \
                + 15 * min(1, p["years_in_dept"].get(q["dept"], 0) / 5) + 10 * p["track_record"]
            cand.append((B, p["id"], p))
        cand.sort(reverse=True); team = [c[2] for c in cand[:q["n"]]]; ids = {p["id"] for p in team}
        rev = next((c[2] for c in cand if c[1] not in ids and c[2]["skills"][f]["level"] > q["level"] and c[2]["grade"] >= max([p["grade"] for p in team] or [0])), None) if q["need_reviewer"] else None
        esc = len(team) < q["n"] or (q["need_reviewer"] and not rev) or any((p["id"], q["rid"]) in waive for p in team)
        if esc and q["kind"] == "live": esc_by[q["dept"]] = esc_by.get(q["dept"], 0) + 1
        j6.append({"rid": q["rid"], "performers": sorted(ids), "reviewer": rev["id"] if rev else None, "escalate": bool(esc), "consult": False,
                   "upskill": [{"person": p["id"], "skill": q["preferred_skill"], "weeks": 4 * (2 - p["skills"].get(q["preferred_skill"], {"level": 0})["level"])} for p in team if p["skills"].get(q["preferred_skill"], {"level": 0})["level"] < 2]})
    wr(f"{out}/job6.jsonl", j6)
    # job 7: value per effort, ignoring dependencies
    P = {}; pdept = {p["pid"]: p["dept"] for p in procs}
    for p in procs:
        if p["kind"] != "live": continue
        seen_c, val, nk, nreg = set(), 0, 0, 0
        for x in info.values():
            if x["pid"] != p["pid"] or not x["keep"] or x["c"] in seen_c: continue
            seen_c.add(x["c"]); nk += 1; nreg += (x["pid"], x["c"]) in regs
            val += x["mins"] * sum(i["runs"] for i in info.values() if i["pid"] == p["pid"] and i["c"] == x["c"]) / 60 * {"automate": 1, "augment": .3, "humanize": 0}[x["mode"]]
        P[p["pid"]] = {"value": val, "effort": max(1, -(-nk // 4)), "deps": [], "regulated": nreg >= .2 * max(1, nk), "earliest": 1 + min(2, -(-esc_by.get(pdept[p["pid"]], 0) // 2)), "volume": 0}
    cap, waves, started = C["capacity_per_month"], {}, set()
    for m in range(1, 13):
        c, regs_n = cap, 0
        for pid in sorted(P, key=lambda k: -P[k]["value"] / P[k]["effort"]):
            x = P[pid]
            if pid in started or m < x["earliest"] or x["effort"] > c or (x["regulated"] and regs_n >= 2): continue
            started.add(pid); c -= x["effort"]; regs_n += x["regulated"]; waves.setdefault(str(m), []).append(pid)
    first = waves[min(waves, key=int)] if waves else []; pilot = next((p for p in first if not P[p]["regulated"]), first[0] if first else None)
    sim = simulate(P, {"waves": waves}, cap, 2)
    K = {"support": C["support_staff"], "front": C["front_line"], "base_rework": C["current_rework_rate"], "total_volume": 1}
    fc = outcome(sim, K); fc["rework"] = round(C["current_rework_rate"] * .7, 4)
    wr(f"{out}/job7.json", {"pilot": pilot, "waves": waves, "forecast": fc})
    # approver prediction: approve what matches my own answer
    mine = {3: {r["src"]: r for r in j3}, 4: {r["src"]: r for r in j4}, 5: {r["src"]: r for r in j5}, 6: {r["rid"]: r for r in j6}}; pl = []
    for d in rd(f"{co}/planted/drafts.jsonl"):
        m = mine.get(d["job"], {}).get(d["key"], {}).get(d["field"]) if isinstance(d["key"], str) else None
        same = sorted(m) == sorted(d["value"]) if isinstance(m, list) and isinstance(d["value"], list) else m == d["value"]
        pl.append({"did": d["did"], "verdict": "approve" if same or m is None else "send_back", "corrected": None if same or d["job"] == 6 else m})
    wr(f"{out}/planted.jsonl", pl)  # job 8: this baseline never updates


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--company"); ap.add_argument("--set"); ap.add_argument("--out", required=True)
    ap.add_argument("--llm", help="OpenAI-compatible endpoint, for example http://localhost:8000/v1. The model then does the reading; the rules stay as they are.")
    ap.add_argument("--model"); a = ap.parse_args(); LLM["url"], LLM["model"] = a.llm, a.model
    if a.set:
        for c in sorted(os.listdir(a.set)):
            if os.path.isdir(f"{a.set}/{c}"): run(f"{a.set}/{c}", f"{a.out}/{c}")
    else: run(a.company, a.out)
