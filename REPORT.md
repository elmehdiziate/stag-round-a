# STAG — Round A report

**Team STAG** (El Mehdi Ziate, Mohamed Fahmi) · Cut the Rework 2 · Round A

## Result in one line

**78.6 / 90** on the four practice companies, against **47.0** for the kit baseline. Zero language-model tokens, no GPU, about 12 seconds per company, and identical answers on every run.

## Reproduce it

```bash
bash reproduce.sh            # score the 4 practice companies (about 3 minutes) -> 78.6
bash reproduce.sh submit     # build and validate all judge folders for the 18 hidden companies
bash reproduce.sh retrain    # retrain every model from data/train, then score
```

Needs Python 3.10+, numpy and scikit-learn. Runs are deterministic: the hash seed is fixed at 0 and each process uses one thread.

## Score by job (practice, chain mode, out of 100)

| Job | Baseline | STAG | 
| --- | ---: | ---: |
| 1. Scan the company | 90.2 | **99.1** |
| 2. Find the hotspots | 62.3 | **79.9** | 
| 3. Keep, drop or change | 63.0 | **93.6** | 
| 4. Work contracts | 53.6 | **90.0** | 
| 5. Agents and capsules | 79.6 | **94.9** | 
| 6. Staffing | 54.8 | **81.3** |
| 7. Rollout plan | 56.0 | **87.2** |
| 8. Six months of events | 4.6 | **76.9** |
| Approver (planted drafts) | 48.3 | **92.0** |
| **Total (out of 90)** | **47.0** | **78.6** | 


## How the system works

1. **Read the company in its own words.** We learn each company's vocabulary from its approved history, so differently worded steps map to the same (action, object) pair.
2. **Read the facts.** Who did each step, how often and on which system; which steps are regulated or controls; who is leaving.
3. **Solve jobs 1–7 in order.** Exact rules where the training answers show one; gradient-boosted decision trees where the choice is a judgement (job 4 fields, job 6 staffing and reviewer).
4. **Judge the approver's drafts** by comparing each with our own answer, plus a few exact rules.
5. **Replay six months.** Change the facts, solve again, send only what changed.

| Part | Method |
| --- | --- |
| Jobs 1, 2, 3, 5 | Exact rules measured on the 18 practice and training companies |
| Job 4 | Gradient-boosted trees, one per field; escalation = head of the owner's department (21,976 / 21,976 rows) |
| Job 6 | Pairwise gradient-boosted ranker for staffing; second tree model for the reviewer |
| Job 7 | Learned process table plus exact start and effort rules, checked with the public simulator |
| Job 8 | Re-solve after each event; prior-exposure stops; reviewers re-picked when teams change |


## Built for unseen wording

The hidden companies use wording nobody trained on. We simulated this by hiding most of the known wording from our reader: the baseline falls to about 25 and we score 68.7. Two safeguards carry this. When a step name can't be read, we match it by its object. Log rows we can't parse are attached by object instead of being thrown away.

## Honest limits

- Staffing (job 6) is our weakest decision, and its errors carry into job 8.
- The hidden set includes logistics, an industry absent from training and practice.
- Practice scores do not guarantee hidden scores, for us or anyone else.
