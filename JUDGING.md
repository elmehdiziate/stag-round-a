# Judging

Everything is scored by code in this kit. You can read exactly how each number is made.

## The score, out of 100

| Part | Points | What it measures |
| --- | --- | --- |
| Job 1 Scan | 9 | Real steps found and dead ones rejected, steps matched across entities, owner, reviewer, system, tags |
| Job 2 Find hotspots | 9 | Agreement with the sponsor's ranking, the top tenth, the sponsor's weights, the automation forecast |
| Job 3 Unify and sort | 9 | The reset, the sort, legal exceptions. Each control lost costs 5 points on this job |
| Job 4 Work Contract | 9 | Half for the fields, half for contracts signed first time (every field right) |
| Job 5 Agent slots and Context Capsule | 9 | Agent choice, data read, capsule contents, no leaks |
| Job 6 Staff and upskill | 9 | Teams right first time, overlap, gates respected, flags, upskilling plan |
| Job 7 Transformation plan | 9 | Value delivered in the simulator against the best known plan, the sponsor's checks, forecast accuracy |
| Job 8 Continuous context manager | 17 | Still correct after each event, stop-the-line calls, no unnecessary changes, noticed in the same month |
| Predicting the approver | 10 | Agreement with the approver above chance, and the right correction, on drafts from all eight jobs |
| Cost | 10 | Tokens and seconds per company on our L4 GPU, and GPU hours of training |

Each job score is the average of two numbers: your score on the chain companies, where each job runs on your own earlier output, and your score on the job-alone companies, where the earlier jobs are given.

The headline uses your `full/` folder. The top entries are rerun on our L4 before results are announced.

## Two scorers

- `ctr2/score.py` is the graded scorer. It gives part credit and makes the points above.
- `ctr2/score_b.py` is the strict scorer. It counts only what the approver would sign with no change at all.

An entry is reported as ahead of another on a job only where both scorers agree. `python -m ctr2.score_b --set data/dev --subs mine --against theirs` shows the verdict per job.

## Asking the approver

A row listed in `questions.jsonl` is filled with the approved answer and earns half credit. The number of questions asked is reported per job.

## What we report next to the headline

These do not change your rank. They are the evidence the round exists to produce, and every entry's numbers are published.

- **Gain from your work:** `full/` against `untrained/`.
- **Gain from context:** `off/`, `on/` and `full/` side by side.
- **Learning curve:** `curve/n0` to `n12`, then `full/`.
- **Unwritten rules:** `full/` against `card_off/`.
- **Reliability:** how often the five repeat runs agree (`python -m ctr2.stability`).
- **In operation:** runs sent back, rules followed and tokens per run under your contracts and capsules (`ctr2/operate.py`).
- **One model or eight, trained or scaffolded:** as declared in `run.json`.
- **Defence-style units:** scores on secure units, shown separately.
- **Held-out industry:** scores on the logistics companies, shown separately.

## Comparisons we have run on the same companies

Points are out of 90, because cost is not measured for these.

| Entry | Practice | Hidden Set A |
| --- | --- | --- |
| The answer key, submitted as an entry | 90.0 | 90.0 |
| An empty entry | | 0.8 |
| Plain code, no model (`baselines/plain_code.py`) | 47.0 | 27.6 |
| The same plain rules, with a 7B open model doing the reading | | 27.5 |
| The same plain rules with perfect reading | 47.1 | 44.8 |
| The answer key without any context folder | 59.9 | 63.5 |
| The answer key with human context only | | 66.2 |

How to read the last three rows. "Perfect reading" swaps the plain-code reader for a stand-in that knows every wording. It is not a model. It shows that reading alone takes plain code from 27.6 to 44.8 on the hidden companies. The two answer-key rows show a solver that reads perfectly and follows every written rule, but has no approver context: it reaches 63.5 of 90, and 66.2 with human context. They do not attempt approver prediction, which is worth 10. The rest of the gap to 90 is what the approvers never wrote down.

Plain code by job on hidden Set A, graded: Scan 49, Hotspots 22, Unify and sort 17, Work Contract 34, Agent slots 55, Staff 53, Plan 39, Context manager 1, Predicting the approver 32. On the strict scorer: 1, 0, 43, 5, 0, 29, 0, 1, 55.

In operation on the hidden chain companies (synthetic model): with no contract and no capsule, 45 runs in 100 are sent back and 6% follow the rules. With every context item dumped into the agent, 39 are sent back at about 32,000 tokens a run, and private data leaks on every run. Under the approved contracts and capsules, 8 are sent back, every run follows the rules, and a run costs about 530 tokens.

The general-model row is Qwen2.5-7B-Instruct on our L4, reading every step name, log label, note and rule with one instruction and no examples (`--llm` on the baseline). Untrained, it did no better than the lookup table. We did not check its individual readings.

Not yet run: a trained reference entry.

## How the data is made

Every company is generated. The text comes from templates: ten phrasings per fact, with random lead-ins and sign-offs. Training companies use six of the phrasings and hidden companies use six, with two in common.

## Break it

If you find an input that makes a scorer or a simulator give a wrong result, post it in #help with the company, the file and what you expected. Verified breaks are credited by name and fixed before the next round.

## Fair play

- Open models only. The final model must run on one L4-class GPU.
- No hosted model calls at inference time.
- Do not hand-label the hidden companies.
- Declare every tool. A tool must be generic, and the model must decide when to call it.
