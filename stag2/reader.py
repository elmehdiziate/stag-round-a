"""Reading: turn workplace text into facts.

Three layers, tried in order:
1. The company's own vocabulary, learned from its approved history (context/approver/approved_job1:
   steps that the approver grouped together are the same step, so their words are synonyms).
2. The vocabulary seen in the training companies (baselines/train_vocab.json).
3. An open model (when CTR2_LLM is set), for wording neither of the above knows.
"""
import json, os, re

V = json.load(open(os.path.join(os.path.dirname(__file__), "..", "baselines", "train_vocab.json")))
if os.environ.get("STAG_ABLATE"):   # test only: simulate unseen wording by keeping K phrases per meaning
    import random as _r
    _k = int(os.environ["STAG_ABLATE"]); _g = _r.Random(0)
    for _kind in ("act", "obj"):
        _by = {}
        for _ph, _c in V[_kind].items(): _by.setdefault(_c, []).append(_ph)
        V[_kind] = {_ph: _c for _c, _phs in _by.items() for _ph in _g.sample(sorted(_phs), min(_k, len(_phs)))}
KNOWN = [["activity", "performer", "approver", "manual", "runs", "sent_back", "amended", "wait_hours", "minutes"],
         ["task_label", "done_by", "approved_by", "keyed_by_hand", "volume", "returns", "edits", "queue_hours", "handling_mins"],
         ["step_desc", "actor_role", "signoff_role", "manual_entry_flag", "count_6m", "rework_count", "change_count", "pending_hrs", "duration_min"]]
LLM = {"url": None, "model": None}
NOTEONLY = ["isn't on any checklist", "nobody wrote this down", "unwritten step", "missing from the list"]


class Reader:
    def __init__(self, S):
        self.S = S
        C = S["C"]
        self.act = dict(V["act"]); self.obj = dict(V["obj"])
        self._sort()
        self.tid = {r["title"].lower(): r["id"] for r in C["roles"]}
        self.pname = sorted(((p["name"].lower(), p["pid"]) for p in S["procs"]), key=lambda x: -len(x[0]))
        self.cache = {}
        if S.get("arm") == "full" or S["given"].get(1): learn_vocab(self, S)

    def _sort(self):
        self.OBJS = sorted(self.obj, key=len, reverse=True); self.ACTS = sorted(self.act, key=len, reverse=True)

    def parse_known(self, text):
        sp = split_name(text)
        if sp and sp[0] in self.act and sp[1] in self.obj: return self.act[sp[0]], self.obj[sp[1]]
        return self._scan(text)

    def parse(self, text):
        if text in self.cache: return self.cache[text]
        sp = split_name(text)
        if sp and sp[0] in self.act and sp[1] in self.obj:
            self.cache[text] = (self.act[sp[0]], self.obj[sp[1]]); return self.cache[text]
        self.cache[text] = self._scan(text)
        return self.cache[text]

    def _scan(self, text):
        t = " " + re.sub(r"[^a-z\- ]", " ", text.lower()) + " "; o = a = None
        for x in self.OBJS:
            if f" {x} " in t: o = self.obj[x]; t = t.replace(f" {x} ", "  "); break
        for x in self.ACTS:
            if f" {x} " in t: a = self.act[x]; break
        return a, o

    def pid(self, text):
        return next((pid for n, pid in self.pname if n in text.lower()), None)

    def role(self, title):
        return self.tid.get(str(title).lower())

    def role_in(self, text):
        return next((i for n, i in sorted(self.tid.items(), key=lambda x: -len(x[0])) if n in text.lower()), None)

    def layout(self, rows):
        if not rows: return None
        k = next((k for k in KNOWN if k[0] in rows[0]), None)
        if k: return k
        keys = [x for x in rows[0] if x not in ("entity", "process")]
        if len(keys) == 9:
            v = [rows[0][x] for x in keys]
            if isinstance(v[0], str) and all(isinstance(x, (int, float)) for x in v[4:]): return keys
        return None

    def is_control(self, t):
        # phrasings measured on 18 practice companies: each marks a control 99-100% of the time
        return any(k in t for k in ("control", "must stay", "nobody may drop", "may not be removed", "removal prohibited",
                                    "compulsory", "auditors rely", "may not be dropped", "cannot be removed"))

    def note_only_step(self, text):
        return any(m in text.lower() for m in NOTEONLY)


# ------------------------------------------------------------------ events (job 8)
LEAVE_RUMOUR = ["might", "joked", "thinking of", "heard", "rumour", "rumor", "considering", "maybe", "perhaps", "possibly", "wondering"]
CLEAR_WORDS = ["clearance", "vetting", "security", "cleared"]
PRIORITY = {"capacity": ["capacity", "hours", "workload", "bandwidth", "availability", "free time", "workforce"],
            "style": ["working style", "way of working", "style", "suits the", "fits the", "fit the job", "temperament"],
            "development": ["development", "growth", "grow", "learn", "career", "people team"],
            "skill": ["proof of skill", "skill", "evidence", "certified", "competence", "technical"]}


def _names(S):
    return sorted(((p["name"], p["id"]) for p in S["people"]), key=lambda x: -len(x[0]))


def read_event(S, rec, month):
    """One new record -> one structured event, or None when it changes nothing."""
    t = rec.get("type")
    if t == "agent_log": return {"kind": "agent_log", "aid": rec["aid"], "family": rec["family"], "runs": rec.get("runs", 0), "errors": rec.get("errors", 0)}
    if t == "agent_update": return {"kind": "agent_update", "aid": rec["aid"], "system": rec.get("adds_system")}
    if t == "person": return {"kind": "person", "record": rec}
    if t == "person_context": return {"kind": "person_context", "record": rec}
    text = rec.get("text", ""); low = text.lower()
    if t == "rule":
        return {"kind": "regulation", "text": text} if rec.get("source", "regulation") == "regulation" else None
    if LLM.get("url"):
        ev = llm_event(S, rec, month)
        if ev is not False: return ev
    name = next(((n, i) for n, i in _names(S) if n in text), None)
    nums = [int(x) for x in re.findall(r"\b\d+\b", text)]
    if t == "hr" and name:
        if any(w in low for w in CLEAR_WORDS): return {"kind": "clearance", "person": name[1]}
        if any(w in low for w in LEAVE_RUMOUR): return None
        mm = re.search(r"month\s+(\d+)", low)
        return {"kind": "leaver", "person": name[1], "month": int(mm.group(1)) if mm else month}
    if t == "note":
        kind = rec.get("kind")
        rq = re.findall(r"RQ\d+", text)
        if rq and kind in ("manager", "memo", "checkin"):
            q = next((q for q in S["requests"] if q["rid"] == rq[0]), None)
            m2 = re.search(r"(?:needs?|requires?|takes?|calls? for|now)\D{0,12}(\d+)", low)
            cand = [x for x in nums if str(x) not in rq[0]]
            n = int(m2.group(1)) if m2 else (max(cand) if cand else None)
            if q and n and n != q["n"] and n < 20: return {"kind": "surge", "rid": rq[0], "n": n}
            return None
        if kind == "checkin": return None
        ent = re.search(r"\bentity\s+(E\d+)\b", text) or re.search(r"\bas\s+(E\d+)\b", text)
        if ent and re.search(r"join|merg|acqui|bring", low): return {"kind": "merger", "entity": ent.group(1)}
        sysid = re.search(r"\b(S\d+)\b", text)
        old = next((s["id"] for s in S["C"]["systems"] if s["name"].lower() in low and (not sysid or s["id"] != sysid.group(1))), None)
        if sysid and old: return {"kind": "system_off", "old": old, "new": sysid.group(1)}
        titles = sorted(((r["title"], r["id"]) for r in S["C"]["roles"]), key=lambda x: -len(x[0]))
        found = []
        for ti, rid in titles:
            i = text.find(ti)
            if i >= 0 and rid not in [f[1] for f in found] and not any(text.find(f[0]) <= i < text.find(f[0]) + len(f[0]) for f in found if f[0] != ti and ti in f[0]):
                found.append((ti, rid, i))
        found = [f for f in found if not any(f[0] != g[0] and f[0] in g[0] and g[2] <= f[2] < g[2] + len(g[0]) for g in found)]
        if len({f[1] for f in found}) >= 2 and re.search(r"fold|merg|absorb|combin|becom|now a|into", low):
            first = min(found, key=lambda f: f[2]); second = min((f for f in found if f[1] != first[1]), key=lambda f: f[2])
            return {"kind": "fold", "old": first[1], "new": second[1]}
        dept = next((d["id"] for d in sorted(S["C"]["depts"], key=lambda d: -len(d["name"])) if d["name"].lower() in low), None)
        if name and dept and "staff" in low:
            pri = next((k for k, ws in PRIORITY.items() if any(w in low for w in ws)), None)
            return {"kind": "approver", "dept": dept, "priority": pri, "person": name[1]}
    return None


def llm_event(S, rec, month):
    return False   # filled in by the model reader (stag2/llm.py) when an endpoint is configured


FILLER_AFTER = re.compile(r"^\s*(?:years?|yrs?|cases?|%|percent|times?|months?|weeks?|days?|am|pm|o'clock|people|minutes?)\b")
def _hour_numbers(text):
    out = []
    for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)(?!\d)(?!\.\d)", text):
        before, after = text[max(0, m.start() - 6):m.start()].lower(), text[m.end():m.end() + 12].lower()
        if FILLER_AFTER.match(after) or re.search(r"\bat\s*$", before) or re.search(r"RQ$|E$|S$|P$", text[max(0, m.start() - 2):m.start()]):
            continue
        out.append(float(m.group(1)))
    return out


def _true_hours(self, text, recorded):
    """A person's own check-in that corrects their recorded free hours: the hours figure that is not the recorded one."""
    nums = _hour_numbers(text)
    if recorded is None or len(nums) < 1: return None
    if recorded in nums:
        rest = [x for x in nums if x != recorded]
        if rest: return int(min(rest)) if all(x < recorded for x in rest) else int(rest[0])
        return None
    return None


def _rumour(self, low): return any(w in low for w in LEAVE_RUMOUR)

Reader.true_hours = _true_hours
Reader.rumour = _rumour


# ------------------------------------------------------------------ learning the company's own vocabulary
TEMPLATES = [re.compile(r"^to do:\s*(?P<a>.+?)\s+the\s+(?P<o>.+)$"), re.compile(r"^(?P<o>.+?)\s*\((?P<a>[^()]+)\)$"),
             re.compile(r"^(?P<o>[^:]+):\s*(?P<a>.+)$"), re.compile(r"^(?P<a>.+?)\s+each\s+(?P<o>.+)$")]


def split_name(name):
    """Step name -> (action phrase, object phrase) using the checklist templates, whatever the words."""
    t = re.sub(r"\s+", " ", name.strip().lower()).rstrip(".")
    for rx in TEMPLATES:
        m = rx.match(t)
        if m: return m.group("a").strip(), m.group("o").strip()
    return None


def gerund(phrase):
    w = phrase.split(" ", 1); v = w[0]; rest = (" " + w[1]) if len(w) > 1 else ""
    if v.endswith("ie"): g = v[:-2] + "ying"
    elif v.endswith("e") and not v.endswith(("ee", "ye", "oe")): g = v[:-1] + "ing"
    elif len(v) <= 4 and re.match(r".*[^aeiou][aeiou][^aeiouwxy]$", v): g = v + v[-1] + "ing"
    else: g = v + "ing"
    return g + rest


def learn_vocab(RD, S, rounds=4):
    """Learn this company's words for actions and objects from its approved groupings.
    Steps the approver put in one group are the same step, so their action phrases are synonyms, and so are
    their object phrases. Known words name the canonical action/object; the rest of the group inherits it."""
    groups = {}
    rows = list(S["ctx"].get("approved_job1", [])) + list(S["given"].get(1) or [])
    names = {s["src"]: s["name"] for s in S["chk"]}
    for r in rows:
        if r.get("src") in names: groups.setdefault((r.get("process"), str(r.get("group"))), []).append(names[r["src"]])
    learned_a, learned_o = {}, {}
    for _ in range(rounds):
        new = 0
        for key, members in groups.items():
            parts = [split_name(n) for n in members]; parts = [p for p in parts if p]
            if not parts: continue
            ca = [RD.act.get(a) for a, o in parts if a in RD.act]; co = [RD.obj.get(o) for a, o in parts if o in RD.obj]
            # members whose whole name parses with known words also tell us the canonical pair
            for n in members:
                a, o = RD.parse_known(n)
                if a: ca.append(a)
                if o: co.append(o)
            if ca:
                A = max(set(ca), key=ca.count)
                for a, o in parts:
                    if a not in RD.act: RD.act[a] = A; learned_a[a] = A; new += 1
                    g = gerund(a)
                    if g not in RD.act: RD.act[g] = A
            if co:
                O = max(set(co), key=co.count)
                for a, o in parts:
                    if o not in RD.obj: RD.obj[o] = O; learned_o[o] = O; new += 1
        RD._sort(); RD.cache = {}
        if not new: break
    RD.learned = (learned_a, learned_o)
    return learned_a, learned_o
