# STAG — Round A write-up

**Team:** STAG (El Mehdi Ziate, Mohamed Fahmi). **Method:** scaffolded and trained, no language model called, about 11 seconds per company on CPU.

## What we built

One pipeline, `stag2/`, that treats a company as a set of **facts** (who does what, on which system, under which rule) and solves all eight jobs from those facts. Three ideas carry most of the score.

1. **Read the company in its own words.** Every company names the same work differently. We learn each company's vocabulary from its own approved history: step-name templates, synonyms spread across approved groups, and verb forms. Coverage of hidden step names goes from 35% to 99%. A stress test that hides most of the known wording drops the rule baseline to 25 and leaves us at 63.
2. **Learn the approver, not just the task.** The approver's habits are visible in the company's own history:
   - **Sponsor weights.** They are always one of four fixed weightings (cost, risk, people, client). We pick each department's weighting from last year's approved ranking.
   - **Plan appetite.** It comes from the sponsor's past plan decisions.
   - **Reviewer and trigger habits.** A contract model reads them from the approved contracts.
   - **Planted drafts.** We predict the verdict on every draft, for all eight jobs, by comparing the draft with what we would approve ourselves (95% agreement on the practice companies).
3. **Change the facts, re-solve, send the difference (job 8).** Each event updates the facts (leaver, failing agent, new rule, merger, system switch, role fold). Then we re-solve and send only rows that changed, only for live processes. Teams are repaired minimally, except after a merger or a new staffing approver, where we send just the members the event moved.

## Job by job (practice companies D01–D04, out of 100; baseline = the kit's `plain_code.py`)

| Job | Rule baseline (chain) | Ours chain | Ours alone | Main technique |
| --- | --- | --- | --- | --- |
| 1 Scan | 90 | 99 | – | vocabulary learning; a checklist line with no log rows is a decoy; company-wide roles mapped to their department twin |
| 2 Hotspots | 62 | 80 | 80 | criteria × sponsor weighting picked from history; true step volumes snapped to five buckets |
| 3 Sort | 63 | 94 | 94 | memo citing a rule = exception; measured control wording; lean approvers drop report/handover notices |
| 4 Contracts | 54 | 90 | 92 | gradient-boosted field models; escalation = head of the owner's department |
| 5 Agents | 80 | 95 | 95 | capsule = data guides + presentation notes of escalation and reviewer roles; data-strict approvers keep sensitive data from studio agents |
| 6 Staffing | 55 | 81 | 81 | pairwise gradient-boosted ranker per approver type; learned reviewer choice; HR-type approvers consult |
| 7 Plan | 56 | 87 | 92 | exact earliest-start and effort rules; simulator-verified search |
| 8 Events | 5 | 77 | 79 | change facts, re-solve, send the difference; fresh team solve under a new approver; reviewers re-picked for changed teams; prior-exposure stops |
| Approver | 48 | 92 | 97 | same-as-ours test across all eight jobs; staffing drafts judged by gates |
| **Total /90** | **47.0** | **78.6** | **71.2** | |

Scored with the organisers' corrected scorer (kit commit b668d37). Where one checklist step maps to several rows, we answer them all the same way, so the scorer's majority vote always has a clear winner.

## Built for unseen wording

The hidden companies use phrasings never seen in training. We simulate that by hiding most known wording from our reader and re-running the practice companies; the rule baseline falls to about 25, and we score 68.7. Two safeguards carry this:

- When a rule or memo's action word is unreadable but its object names exactly one step of the process, that step is the one meant.
- A log row whose step label cannot be read is attached by its object, and a checklist step is treated as a decoy only when every log row of its entity and process was read. On hidden company R02, 173 log rows have unreadable labels; without this, real steps there would be discarded.

## What we learned

- Most points were not in modelling but in **reading**: a regulation memo that cites a rule number is an exception (100% precision), six control wordings mark a control 99–100% of the time, and one missing row per hidden step was losing 5 points per control.
- **Verifiers beat guesses.** The simulator is public, so planning became search plus checking. Planning with a cautious effort estimate (95th percentile) passes all four sponsor checks more often than planning with the most likely effort.
- **Some signals are noise.** The "lean" approver drops some notification steps, but which ones looked random. We tested a learner and removed it rather than overfit.
- Exact rules hide in the truth: every capsule carries the presentation notes of its escalation and reviewer roles (9,062 of 9,062 training steps); escalation is always the head of the owner's department (21,976 of 21,976); only HR-type staffing approvers consult.
- Limits: job 6 teams are right first time about 70% of the time, and chain mode inherits those errors into job 8. The learning curve is flat because the gain comes from the approved history files, not from `corrections.jsonl`.

## Fair play

- Models are trained on `data/train` truth only. `data/dev` is used only to measure.
- No hidden company was labelled by hand.
- No hosted model calls, and nothing reads `truth/` at run time.
