"""Check a submission folder for one company before you send it.
python -m ctr2.validate --company data/round_a/R01 --sub submission/full/R01
"""
import argparse, json, os

NEED = {1: ["src", "process", "group", "owner", "system", "tags"], 2: ["src", "score"], 3: ["src", "keep", "mode", "exception"],
        4: ["src", "performer", "reviewer", "escalation", "autonomy", "triggers", "limit", "skill", "level", "evidence"],
        5: ["src", "agent", "reads", "capsule"], 6: ["rid", "performers", "reviewer", "escalate", "consult", "upskill"]}


def rows(p):
    with open(p) as f: return [json.loads(x) for x in f if x.strip()]


def check(company, sub):
    co = json.load(open(f"{company}/company.json")); probs = []; srcs = {r["src"] for r in rows(f"{company}/checklists.jsonl")} | {r["nid"] for r in rows(f"{company}/notes.jsonl")}
    rids = {r["rid"] for r in rows(f"{company}/requests.jsonl")}; roles = {r["id"] for r in co["roles"]} | {"AGENT", "NONE", None}
    for j in co["score_jobs"]:
        if j == 7:
            p = f"{sub}/job7.json"
            if not os.path.exists(p): probs.append("job7.json is missing"); continue
            d = json.load(open(p)); probs += [f"job7.json has no {k}" for k in ("pilot", "waves", "forecast") if k not in d]
            continue
        if j == 8:
            if not os.path.isdir(f"{sub}/job8"): probs.append("job8/ is missing (send an empty folder if you change nothing)")
            continue
        p = f"{sub}/job{j}.jsonl"
        if not os.path.exists(p): probs.append(f"job{j}.jsonl is missing"); continue
        try: rs = rows(p)
        except Exception as e: probs.append(f"job{j}.jsonl is not valid JSON Lines: {e}"); continue
        for i, r in enumerate(rs):
            miss = [k for k in NEED[j] if k not in r]
            if miss: probs.append(f"job{j}.jsonl line {i+1}: missing {miss}"); break
            key = r.get("rid") if j == 6 else r.get("src")
            if key not in (rids if j == 6 else srcs): probs.append(f"job{j}.jsonl line {i+1}: unknown id {key}"); break
            if j == 4 and (r["performer"] not in roles or r["reviewer"] not in roles): probs.append(f"job4.jsonl line {i+1}: unknown role"); break
            if j == 3 and r["mode"] not in ("automate", "augment", "humanize"): probs.append(f"job3.jsonl line {i+1}: unknown mode"); break
        if j == 2 and not os.path.exists(f"{sub}/job2_meta.json"): probs.append("job2_meta.json is missing")
    if not os.path.exists(f"{sub}/planted.jsonl"): probs.append("planted.jsonl is missing")
    return probs


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--company", required=True); ap.add_argument("--sub", required=True); a = ap.parse_args()
    pr = check(a.company, a.sub)
    print("OK: the folder has the right files and fields." if not pr else "Problems:\n- " + "\n- ".join(pr))
