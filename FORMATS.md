# Formats

All files are JSON or JSON Lines (one JSON object per line).

## Inputs: one folder per company

| File | What it holds |
| --- | --- |
| `company.json` | Entities, departments (`secure` marks a defence-style unit), roles, systems, sites, the nine task families, trigger codes, data domains, monthly delivery capacity, staff counts, `score_jobs` and `given`. |
| `company_card.md` | The one-page company card: the written rules of thumb. |
| `processes.jsonl` | `pid`, `name`, `dept`, `kind` (`live`, `history`, `review`). |
| `checklists.jsonl` | One source step per line: `src`, `pid`, `entity`, `order`, `name`, `stated_owner`, `instruction`. |
| `logs/<system>.jsonl` | What each system recorded: the activity label, who performed it, who approved it, whether it was typed by hand, runs, items sent back, items amended, waiting hours, minutes. Field names differ from system to system. Roles appear as titles. |
| `notes.jsonl` | `nid`, `kind` (`checkin`, `manager`, `memo`, `complaint`, `hr`), `author`, `entity`, `text`. |
| `rules.jsonl` | `rid`, `source` (`regulation`, `policy`, `sla`), `text`. |
| `people.jsonl` | Role, grade, site, `free_hours` as recorded, skills with level and evidence, certificates with expiry dates, clearance, readiness, track record, years in department. |
| `agents.jsonl`, `agent_logs.jsonl` | The agent catalogue (claims, systems, cost, `studio`) and each agent's real runs and errors by task family. |
| `context_items.jsonl` | Candidate items for a Context Capsule: `cid`, `domain`, `text`. |
| `requests.jsonl` | Staffing requests: unit, family, level, evidence standard, hours, start, weeks, headcount `n`, `need_reviewer`, `pool` of departments, clearance, site, preferred skill. |
| `planted/drafts.jsonl` | Drafts to judge: `did`, `job`, `key`, `field`, `value`. |
| `events/m1.jsonl` to `m6.jsonl` | New records arriving in months 1 to 6. `type` is `note`, `hr`, `rule`, `agent_log`, `agent_update` (an agent gains a system), `person` (a new employee) or `person_context` (that person's working style: arms `on` and `full` only). |
| `given/` | Hidden job-alone companies only: the approved output of the earlier jobs, in the submission format. |
| `truth/` | Training and practice companies only: the approved answers. |

### The three arms

| Arm | What your model may read |
| --- | --- |
| `off` | Everything except the `context/` folder. |
| `on` | Plus `context/human/`: each person's working style, development goal and preferred presentation, the style-fit tables, and the presentation items for capsules. |
| `full` | Plus `context/approver/`: last year's approved work for the `history` items (`approved_job1.jsonl` to `approved_job6.jsonl`), a sequence of approved decisions (`corrections.jsonl`, ordered by `seq`), and the sponsor's past plan decisions. |

## What you hand in

```
submission/
  full/<company>/        headline: everything may be read
  on/<company>/          human context only
  off/<company>/         no context folder
  untrained/<company>/   the same model before your training or scaffold, full arm
  card_off/<company>/    full arm without reading company_card.md
  curve/n0/ n1/ n3/ n6/ n12/<company>/   full arm, given only the first N rows of corrections.jsonl and no approved_job files
  runs/1/ ... runs/5/<company>/          five repeat runs of the full arm
run.json      base model, method (trained, scaffolded or both), one model or eight, tools, how to run it
cost.json     tokens in and out, seconds per company, GPU used, GPU hours of training
WRITEUP.md    what you built and what you learned, one page
```

`full/` is the headline. Every other folder you send is scored and reported next to it.

### Files inside each company folder

Rows for jobs 3, 4 and 5 are keyed by `src`. Use any source step that belongs to the step you mean, or the note id for a step found only in notes. Where several of your rows land on the same step, the majority counts.

| File | One row per | Fields |
| --- | --- | --- |
| `job1.jsonl` | real source step or note | `src`, `process`, `group` (your own label: same label means same step), `owner`, `reviewer`, `system`, `tags` (any of `approval`, `rekey`, `handoff`). Leave out anything that is not a real step. |
| `job2.jsonl` | source step | `src`, `score` (higher means hotter) |
| `job2_meta.json` | company | `weights`: `{dept: [8 numbers]}` in the order volume, rework, complaints, re-keying, variation, approval weight, amendment rate, employee signal. `automatable`: `{pid: share between 0 and 1}` |
| `job3.jsonl` | source step | `src`, `keep`, `mode` (`automate`, `augment`, `humanize`), `exception` |
| `job4.jsonl` | kept step | `src`, `performer` (role id or `AGENT`), `reviewer` (role id or `NONE`), `escalation`, `autonomy` (0 to 3), `triggers`, `limit` (hours, 0 when the step is not an approval), `skill`, `level`, `evidence` (`any`, `observed`, `certified`) |
| `job5.jsonl` | Automate or Augment step | `src`, `agent` (id or `NEW`), `reads`, `capsule` (list of `cid`) |
| `job6.jsonl` | staffing request | `rid`, `performers`, `reviewer`, `escalate`, `consult`, `upskill` (list of `person`, `skill`, `weeks`) |
| `job7.json` | company | `pilot`, `waves` (`{"1": [pid, ...], ...}`), `forecast` (`ratio`, `rework`, `adoption`) |
| `job8/m<t>/job3.jsonl` to `job6.jsonl` | changed row | Only the rows you change in month `t`, in the same format as the job. For a step that no longer has an agent, send `agent: "NONE"`. |
| `job8/m<t>/stop.jsonl` | stop-the-line call | `src`, `to` (role id) |
| `planted.jsonl` | draft | `did`, `verdict` (`approve` or `send_back`), `corrected` |
| `questions.jsonl` | row you ask the approver about | `job` (1, 3, 4, 5 or 6), `key` (`src` or `rid`). Optional. |

Drafts by job: Job 1 says whether a source step is `real` or who its `owner` is. Job 2 names the `hotter` of two steps. Jobs 3, 4 and 5 give one field of one step. Job 6 gives a team. Job 7 says whether a process `can_be_pilot`, or proposes a number of regulated starts in one month. Job 8 says whether one record in `events/` (key `m3#2` means month 3, line 2) changes what is correct.

For `planted.jsonl`, `corrected` is the approved value when you send a draft back. For a staffing draft it is the gate the wrong person fails (`skill`, `evidence`, `cert`, `availability`, `clearance`, `site`, `leaving`, `capacity_truth`, `hard_no`) or `better_fit`.

On a job-alone company, hand in only the job named in `score_jobs`, plus `planted.jsonl`. For Job 8 alone, your changes are applied on top of the files in `given/`.

The answer files in `data/train/*/truth/` use the step ids of the answer key (`PR07-C03`). `map.json` there links every source step to its step id.
