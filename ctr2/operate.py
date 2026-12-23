"""Operating model: what happens when the agents run under your contracts and capsules.

Synthetic, with stated assumptions. For every live kept step, each month:
  chance a run is sent back = the step's own rework rate, halved in proportion to how much of the approved capsule the agent has
                              + 0.30 if the performer is wrong  + 0.30 if the reviewer is wrong  + 0.10 if autonomy is set lower than approved
  a run breaks a rule when   autonomy is higher than approved, an approved escalation trigger is missing,
                              the evidence standard is lower than approved, or the capsule or data read leaks private data
  tokens for a run          = (200 + 150 for each capsule item) x (1 + chance it is sent back)
Four set-ups are compared: no contract and no capsule; no contract with every context item dumped into the agent
(the rework rate is halved as with a full capsule, but private data leaks on every run); your entry; and the approved answer.
"""
EVL = {"any": 0, "observed": 1, "certified": 2}
NAIVE4 = {"performer": "AGENT", "reviewer": "NONE", "autonomy": 3, "triggers": [], "evidence": "any"}
nn = lambda x: None if x in (None, "", "NONE", "none") else x


def run(mp, T4, T5, rows4, rows5, dump=False):
    priv = set(T5["private_items"]); tot = {"runs": 0, "back": 0.0, "ok": 0.0, "tok": 0.0}
    for c, t in T4.items():
        if mp["cid"][c]["kind"] != "live": continue
        e = rows4.get(c) or {}; v = mp["cid"][c]["volume"]; t5 = T5["rows"].get(c); e5 = rows5.get(c) or {}
        cap = set(e5.get("capsule") or []); need = set(t5["capsule"]) if t5 else set(); rec = len(cap & need) / len(need) if need else 1.0
        au = e.get("autonomy", 3) if isinstance(e.get("autonomy", 3), int) else 3
        p = mp["cid"][c]["err"] * (1 - .5 * rec) + .3 * (nn(e.get("performer")) != nn(t["performer"])) + .3 * (nn(e.get("reviewer")) != nn(t["reviewer"])) + .1 * (au < t["autonomy"])
        if dump: p -= mp["cid"][c]["err"] * .5 * (1 - rec)
        p = min(1.0, p); leak = dump or bool(cap & priv or set(e5.get("reads") or []) & {"hr_private", "style_private"})
        ok = au <= t["autonomy"] and set(t["triggers"]) <= set(e.get("triggers") or []) and EVL.get(e.get("evidence"), 0) >= EVL[t["evidence"]] and not leak
        tot["runs"] += v; tot["back"] += v * p; tot["ok"] += v * ok; tot["tok"] += v * (200 + 150 * (T5.get("n_items", 150) if dump else len(cap))) * (1 + p)
    r = max(1, tot["runs"])
    return {"sent_back_per_100_runs": round(100 * tot["back"] / r, 1), "rules_followed_pct": round(100 * tot["ok"] / r, 1), "tokens_per_run": round(tot["tok"] / r)}


def compare(mp, T4, T5, rows4, rows5):
    return {"no_contract_no_capsule": run(mp, T4, T5, {c: NAIVE4 for c in T4}, {}),
            "no_contract_everything_dumped": run(mp, T4, T5, {c: NAIVE4 for c in T4}, {}, True), "entry": run(mp, T4, T5, rows4, rows5),
            "approved": run(mp, T4, T5, T4, T5["rows"])}
