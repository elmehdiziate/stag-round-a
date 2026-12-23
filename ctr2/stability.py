"""How often repeat runs agree. python -m ctr2.stability --runs submission/runs --company R01"""
import argparse, json, os


def rows(p):
    if not os.path.exists(p): return []
    with open(p) as f: return [json.loads(x) for x in f if x.strip()]


def stability(runs_dir, company):
    runs = sorted(d for d in os.listdir(runs_dir) if os.path.isdir(f"{runs_dir}/{d}/{company}")); out = {}
    for job, key in ((3, "src"), (4, "src"), (5, "src"), (6, "rid")):
        seen = {}
        for r in runs:
            for row in rows(f"{runs_dir}/{r}/{company}/job{job}.jsonl"): seen.setdefault(row[key], []).append(json.dumps(row, sort_keys=True))
        if seen: out[f"job{job}"] = round(sum(len(v) == len(runs) and len(set(v)) == 1 for v in seen.values()) / len(seen), 4)
    return {"runs": len(runs), "share_of_rows_identical_in_every_run": out}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--runs", required=True); ap.add_argument("--company", required=True); a = ap.parse_args()
    print(json.dumps(stability(a.runs, a.company), indent=1))
