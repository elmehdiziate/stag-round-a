"""Build job-alone test companies from companies that have answers (train/dev), in the hidden format:
score_jobs = [j], and given/ holds the approved output of every earlier job (for job 8: jobs 1 to 7).

python -m stag2.make_alone --src data/dev --dst data/dev_alone
"""
import argparse, json, os, shutil


def rd(p): return json.load(open(p))


def wr(p, rows):
    with open(p, "w") as f:
        if isinstance(rows, dict): json.dump(rows, f, indent=1)
        else:
            for r in rows: f.write(json.dumps(r) + "\n")


def given_rows(co):
    t = f"{co}/truth"; mp = rd(f"{t}/map.json"); T1 = rd(f"{t}/job1.json")
    first = {}
    for s in sorted(mp["src"]):
        c = mp["src"][s]
        if c: first.setdefault(c, s)
    out = {}
    out[1] = [{"src": s, "process": v["pid"], "group": v["group"], "owner": v["owner"], "reviewer": v["reviewer"], "system": v["system"], "tags": v["tags"]}
              for s, v in sorted(T1.items()) if v.get("real") and mp["pkind"].get(v["pid"]) != "history"]
    T2 = rd(f"{t}/job2.json")
    out[2] = [{"src": s, "score": T2["score"][c]} for s, c in sorted(mp["src"].items()) if c in T2["score"]]
    out["2m"] = {"weights": T2["weights"], "automatable": T2["automatable"]}
    T3 = rd(f"{t}/job3.json"); exc = set(T3["exceptions"])
    out[3] = [{"src": s, **T3["rows"][c], "exception": s in exc} for s, c in sorted(mp["src"].items()) if c in T3["rows"]]
    T4 = rd(f"{t}/job4.json"); out[4] = [{"src": first[c], **v} for c, v in sorted(T4.items()) if c in first]
    T5 = rd(f"{t}/job5.json"); out[5] = [{"src": first[c], **v} for c, v in sorted(T5["rows"].items()) if c in first]
    T6 = rd(f"{t}/job6.json"); out[6] = [{"rid": k, **v} for k, v in sorted(T6["rows"].items())]
    T7 = rd(f"{t}/job7.json"); out[7] = T7["ref_plan"]
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--src", required=True); ap.add_argument("--dst", required=True)
    ap.add_argument("--jobs", default="2,3,4,5,6,7,8"); a = ap.parse_args()
    for c in sorted(os.listdir(a.src)):
        co = f"{a.src}/{c}"
        if not os.path.isdir(f"{co}/truth"): continue
        G = given_rows(co)
        for j in map(int, a.jobs.split(",")):
            d = f"{a.dst}/{c}_J{j}"
            if os.path.exists(d): shutil.rmtree(d)
            shutil.copytree(co, d)
            C = rd(f"{d}/company.json"); C["score_jobs"] = [j]; C["id"] = f"{C['id']}_J{j}"; wr(f"{d}/company.json", C)
            os.makedirs(f"{d}/given", exist_ok=True)
            for k in range(1, min(j, 8)):
                if k == 2:
                    wr(f"{d}/given/job2.jsonl", G[2]); wr(f"{d}/given/job2_meta.json", G["2m"])
                elif k == 7:
                    wr(f"{d}/given/job7.json", G[7])
                else:
                    wr(f"{d}/given/job{k}.jsonl", G[k])
    print("done")


if __name__ == "__main__":
    main()
