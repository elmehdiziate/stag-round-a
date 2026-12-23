"""Plan simulator. Runs a transformation plan forward for 12 months."""


def simulate(P, plan, capacity, appetite, q=None):
    """Run a plan for 12 months. plan = {"waves": {"1": [pid, ...]}}. """
    started, done, pending, slips, sched = {}, {}, [], 0, 0
    for m in range(1, 13):
        todo = pending + [x for x in plan.get("waves", {}).get(str(m), []) if x in P and x not in started and x not in pending]
        sched += len(plan.get("waves", {}).get(str(m), [])); cap, regs, pending = capacity, 0, []
        for pid in todo:
            x = P[pid]
            ok = all(done.get(d, 99) < m for d in x["deps"]) and m >= x["earliest"] and (x["effort"] <= cap or cap == capacity) \
                and not (x["regulated"] and regs >= appetite)
            if not ok: pending.append(pid); slips += 1; continue
            started[pid] = m; done[pid] = m + (1 if x["effort"] > 3 else 0); cap -= min(cap, x["effort"]); regs += x["regulated"]
    qq = lambda pid: 1 if q is None else q.get(pid, 0)
    total = sum(P[p]["value"] * max(0, 12 - f) * qq(p) for p, f in done.items())
    return {"value": round(total, 1), "rate12": round(sum(P[p]["value"] * qq(p) for p, f in done.items() if f < 12), 1),
            "live_volume": sum(P[p]["volume"] for p, f in done.items() if f < 12), "slips": slips, "scheduled": sched, "started": started}


def outcome(sim, K):
    return {"ratio": round((K["support"] - sim["rate12"] / 140) / K["front"], 4),
            "rework": round(K["base_rework"] * (1 - .6 * sim["live_volume"] / max(1, K["total_volume"])), 4),
            "adoption": round(1 - sim["slips"] / max(1, sim["scheduled"]), 4)}
