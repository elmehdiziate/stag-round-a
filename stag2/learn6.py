"""Learn how each kind of staffing approver ranks eligible people (pairwise preference / learning to rank).

Trained on the 14 training companies only. For each approver kind (hr, pm, tech, wfm) and a pooled model,
we fit a logistic regression on pairs (approved person, eligible person not chosen): the classic
Bradley-Terry / RankNet set-up. Features follow the brief: skill level above the need, preferred skill,
true capacity, experience in the department, track record, evidence of skill, working-style fit to the task,
development fit, readiness, grade. Team fit is added when the team is built one person at a time.

python -m stag2.learn6   -> writes stag2/models/rank6.json
"""
import glob, json, os
import numpy as np
from sklearn.linear_model import LogisticRegression

EV = {"self": 0, "observed": 1, "certified": 2}
FEATS = ["surplus", "pref", "cap_ratio", "years", "track", "evid", "task_fit", "dev_fit", "readiness", "grade"]
TEAM_W = 3.0


def feats(S, q, p):
    f = q["family"]; sk = p["skills"][f]; cap = S["true_cap"].get(p["id"], p["free_hours"])
    ctx = S.get("pctx", {}); pc = ctx.get(p["id"], {}); sf = S["ctx"].get("style_fit") or {}
    tf = (sf.get("task_fit", {}).get(pc.get("work_style"), {}) or {}).get(f, 0.5) if pc else 0.5
    dev = (1.0 if pc.get("development_goal") in (f, q.get("preferred_skill")) else 0.0) if pc else 0.5
    return [sk["level"] - q["level"], p["skills"].get(q["preferred_skill"], {"level": 0})["level"], min(3, cap / max(1, q["hours"])),
            p["years_in_dept"].get(q["dept"], 0), p["track_record"], EV.get(sk.get("evidence"), 0), tf, dev, p.get("readiness", 0), p["grade"]]


def main():
    import sys; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from stag2.solver import load, solve
    root = os.path.join(os.path.dirname(__file__), "..", "data", "train")
    X = {t: [] for t in ("hr", "pm", "tech", "wfm", "pooled")}
    for co in sorted(glob.glob(f"{root}/*")):
        S = load(co); solve(S); T = json.load(open(f"{co}/truth/job6.json")); prefs = json.load(open(f"{co}/truth/prefs.json"))
        for q in S["requests"]:
            t = T["rows"].get(q["rid"])
            if not t or not t["performers"] or q["rid"] not in S["ranked"]: continue
            el = [c[2] for c in S["ranked"][q["rid"]]]; win = set(t["performers"]); fv = {p["id"]: np.array(feats(S, q, p)) for p in el}
            for w in win:
                if w not in fv: continue
                for p in el:
                    if p["id"] in win: continue
                    for typ in (prefs["staffing"][q["dept"]], "pooled"):
                        X[typ].append(fv[w] - fv[p["id"]])
    out = {"feats": FEATS, "team_w": TEAM_W, "models": {}}
    for typ, rows in X.items():
        A = np.array(rows); Xa = np.vstack([A, -A]); y = np.r_[np.ones(len(A)), np.zeros(len(A))]
        m = LogisticRegression(C=1.0, max_iter=3000, fit_intercept=False).fit(Xa, y)
        out["models"][typ] = [round(float(c), 4) for c in m.coef_[0]]
        print(typ, len(A), dict(zip(FEATS, out["models"][typ])))
    os.makedirs(os.path.join(os.path.dirname(__file__), "models"), exist_ok=True)
    json.dump(out, open(os.path.join(os.path.dirname(__file__), "models", "rank6.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
