"""Job 6 staffing ranker v2: a gradient-boosted PAIRWISE model ("would the approver pick A over B?").

Features per candidate are the learn6 features (skill surplus, preferred skill, true capacity, years, track record,
evidence, task fit, development fit, readiness, grade), given three ways: raw, rescaled 0-1 inside the request's own
eligible pool, and "is the best in the pool". A pair is (A - B, A, B, approver type one-hot, team size).
The four approver types break ties differently, so the type is an input; an all-zero type means "unknown".
A candidate's score is the mean probability that it beats each rival (a Borda count).

Measured on unseen training companies: exact team (independent picks) 78% vs 68% for the linear ranker.

Train:  python -m stag2.learn6gb      (writes stag2/models/rank6gb.pkl; uses data/train truth only)
"""
import glob, json, os, pickle
import numpy as np

HERE = os.path.dirname(__file__)
MODEL = os.path.join(HERE, "models", "rank6gb.pkl")
TYPES = ["hr", "pm", "tech", "wfm"]
_M = None


def model():
    global _M
    if _M is None and os.path.exists(MODEL) and not os.environ.get("STAG_UNTRAINED") and not os.environ.get("STAG_NO_GB6"):
        with open(MODEL, "rb") as f: _M = pickle.load(f)
    return _M


def fe(F):
    A = np.array(F, float); lo, hi = A.min(0), A.max(0)
    N = (A - lo) / np.where(hi > lo, hi - lo, 1); top = (A == A.max(0)).astype(float)
    return np.hstack([A, N, top])


def onehot(typ): return [float(typ == k) for k in TYPES]


def borda(m, F, typ, n):
    """Mean win probability of each candidate against every other candidate in the pool."""
    k = len(F)
    if k == 1: return np.array([1.0])
    N = fe(F); oh = onehot(typ)
    X = np.array([np.r_[N[a] - N[b], N[a], N[b], oh, n] for a in range(k) for b in range(k) if a != b])
    P = m.predict_proba(X)[:, 1].reshape(k, k - 1)
    return P.mean(1)


def collect(paths, with_unknown=True):
    import sys; sys.path.insert(0, os.path.join(HERE, ".."))
    from stag2.solver import load, solve
    from stag2.learn6 import feats
    X, y = [], []
    for co in paths:
        S = load(co, "full", True, None); solve(S)
        T = json.load(open(f"{co}/truth/job6.json")); P = json.load(open(f"{co}/truth/prefs.json"))["staffing"]
        ppl = {p["id"]: p for p in S["people"]}
        for q in S["requests"]:
            t = T["rows"].get(q["rid"])
            if not t or not t["performers"]: continue
            inel = T["ineligible"].get(q["rid"], {})
            el = [ppl[i] for i in ppl if ppl[i]["dept"] in q["pool"] and i not in inel and q["family"] in ppl[i]["skills"]]
            if len(el) < 2: continue
            ids = [p["id"] for p in el]; N = fe([feats(S, q, p) for p in el]); win = set(t["performers"]); n = len(t["performers"])
            for oh in ([onehot(P[q["dept"]])] + ([onehot(None)] if with_unknown else [])):
                for a, ia in enumerate(ids):
                    for b, ib in enumerate(ids):
                        if a == b or (ia in win) == (ib in win): continue
                        X.append(np.r_[N[a] - N[b], N[a], N[b], oh, n]); y.append(ia in win)
    return np.array(X), np.array(y)


def main():
    os.environ["STAG_NO_GB6"] = "1"
    from sklearn.ensemble import HistGradientBoostingClassifier
    X, y = collect(sorted(glob.glob(os.path.join(HERE, "..", "data", "train", "T*"))))
    m = HistGradientBoostingClassifier(max_iter=400, learning_rate=.05, max_leaf_nodes=31, random_state=0).fit(X, y)
    os.makedirs(os.path.dirname(MODEL), exist_ok=True)
    with open(MODEL, "wb") as f: pickle.dump(m, f)
    print("pairs", len(y), "train acc", round(m.score(X, y), 3))


if __name__ == "__main__":
    main()


# ------------------------------------------------------------------ reviewer choice
REV_MODEL = os.path.join(HERE, "models", "rev6gb.pkl")
_R = None


def rev_model():
    global _R
    if _R is None and os.path.exists(REV_MODEL) and not os.environ.get("STAG_UNTRAINED") and not os.environ.get("STAG_NO_GB6"):
        with open(REV_MODEL, "rb") as f: _R = pickle.load(f)
    return _R


def rev_feats(S, q, p, team):
    from stag2.learn6 import feats
    f = q["family"]; mg = max([x["grade"] for x in team] or [0]); ml = max([x["skills"][f]["level"] for x in team] or [0])
    return feats(S, q, p) + [p["skills"][f]["level"] - ml, p["grade"] - mg, float(p["dept"] == q["dept"]), float(p.get("_hours_ok", True)),
                             float(p["skills"][f]["evidence"] == "certified")]


def pick_reviewer(S, q, V, team, typ):
    """V = people who pass every reviewer gate (hours not required). Highest mean pairwise win probability."""
    if not V: return None
    m = rev_model()
    if not m or len(V) == 1: return V[0] if len(V) == 1 or not m else None
    F = [rev_feats(S, q, p, team) for p in V]; k = len(V); N = fe(F); oh = onehot(typ if typ in TYPES else None)
    X = np.array([np.r_[N[a] - N[b], N[a], N[b], oh] for a in range(k) for b in range(k) if a != b])
    s = m.predict_proba(X)[:, 1].reshape(k, k - 1).mean(1)
    return V[int(np.argmax(s))]


def train_rev():
    import sys, pickle as pk; sys.path.insert(0, os.path.join(HERE, ".."))
    os.environ["STAG_NO_GB6"] = "1"
    from stag2.solver import load, read
    from sklearn.ensemble import HistGradientBoostingClassifier
    X, y = [], []
    for co in sorted(glob.glob(os.path.join(HERE, "..", "data", "train", "T*"))):
        S = load(co, "full", True, None); read(S)
        T = json.load(open(f"{co}/truth/job6.json")); ppl = {p["id"]: p for p in S["people"]}; P = json.load(open(f"{co}/truth/prefs.json"))["staffing"]
        for q in S["requests"]:
            t = T["rows"].get(q["rid"])
            if not t or not t["reviewer"]: continue
            f = q["family"]; team = [ppl[i] for i in t["performers"]]; mg = max([p["grade"] for p in team] or [0]); inel = T["ineligible"][q["rid"]]
            V = []
            for p in ppl.values():
                if p["dept"] in q["pool"] and p["id"] not in t["performers"] and f in p["skills"] and p["skills"][f]["level"] > q["level"] \
                        and p["grade"] >= mg and p["skills"][f]["evidence"] != "self" and inel.get(p["id"]) in (None, "availability", "capacity_truth"):
                    V.append(dict(p, _hours_ok=inel.get(p["id"]) is None))
            if len(V) < 2: continue
            ids = [p["id"] for p in V]; N = fe([rev_feats(S, q, p, team) for p in V]); w = t["reviewer"]
            for oh in (onehot(P[q["dept"]]), onehot(None)):
                for a in range(len(ids)):
                    for b in range(len(ids)):
                        if a != b and (ids[a] == w or ids[b] == w): X.append(np.r_[N[a] - N[b], N[a], N[b], oh]); y.append(ids[a] == w)
    m = HistGradientBoostingClassifier(max_iter=300, learning_rate=.05, random_state=0).fit(np.array(X), np.array(y))
    with open(REV_MODEL, "wb") as f: pk.dump(m, f)
    print("reviewer pairs", len(y))


if __name__ == "__main__" and os.environ.get("STAG_TRAIN_REV"):
    train_rev()
