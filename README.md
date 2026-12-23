# STAG — Round A entry

**Quick start:** `bash reproduce.sh` scores the practice companies (78.6/90). `bash reproduce.sh submit` builds all judge folders. See `REPORT.md` for the results and `WRITEUP.md` for the method.

---

# Cut the Rework 2: transform a company

Round A, the extension round. Sunday 20 to Wednesday 23 December 2026, online. Hosted by WORK-SELF.

You get a simulated company. Your model has to turn it into an agentic enterprise, end to end, and then keep it correct while the company changes. There are eight linked jobs. The score is whether the people who own the work approve your output first time.

Everything here is synthetic. No real company, client or person appears in the data.

## Start in five minutes

Python 3.10 or later. No packages to install.

```
git clone --depth 1 https://github.com/wolfmagdelinic-creator/cut-the-rework-kit.git
cd cut-the-rework-kit/round-a
python -c "import zipfile,glob; [zipfile.ZipFile(z).extractall() for z in glob.glob('*.zip')]"
```

The third line unpacks the code and the data, which are stored as zip files. No git? Download every zip in this folder and unzip them all into one folder.

```
python -m baselines.plain_code --company data/dev/D01 --out out/D01
python -m ctr2.score --company data/dev/D01 --sub out/D01 --explain
```

The first line runs the plain-code baseline on one practice company. The second scores it and writes `out/D01/review.jsonl`: what the approvers sent back, and the approved version.

Score a whole set:

```
python -m baselines.plain_code --set data/dev --out out
python -m ctr2.score --set data/dev --subs out
```

Check a submission folder before you send it:

```
python -m ctr2.validate --company data/round_a/R01 --sub my_submission/full/R01
```

## What is in the kit

| Folder | What it is |
| --- | --- |
| `data/train/` | 14 companies with the approved answers for all eight jobs (`truth/`). Train on these. |
| `data/dev/` | 4 practice companies with answers. Score yourself here as often as you like. |
| `data/round_a/` | 18 hidden companies, inputs only. We score these. |
| `ctr2/` | Two scorers (`score.py` graded, `score_b.py` strict), the plan simulator, the operating model, the validator and the stability check. |
| `baselines/` | A plain-code baseline with no model in it. Add `--llm` and a model does the reading while the same rules do the rest. |
| `BRIEF.md` | The eight jobs, in plain words. |
| `FORMATS.md` | Every input file and every file you hand in. |
| `JUDGING.md` | How entries are scored and compared. |

## Read this before you build

The hidden companies are harder than the practice ones in three stated ways.

1. **Wording you have not seen.** Hidden companies describe the same work in different words. A lookup table built from the training companies will miss about two thirds of the step names. Notes and rules come in ten phrasings per fact, and four of the six used in hidden companies never appear in training.
2. **Layouts you have not seen.** Some hidden systems use field names that appear in no training company.
3. **An industry you have not seen.** Logistics is held out of training and practice. It appears only in the hidden set.

The deciding facts are often in the text: check-ins, manager notes, memos, complaints and rules. Each company's approvers also have preferences nobody wrote down. You can only learn those from the corrections in `context/approver/`.

Plain code scored 52% on the practice companies and 31% on the hidden ones. See `JUDGING.md`.

## Rules in one paragraph

Open models only, and the final model must run on one L4-class GPU (24 GB). Train it, scaffold it, or both, with one model or eight. Declare your method in `run.json`. No calls to hosted models at inference time. Tools are allowed when they are generic and the model decides when to call them. Work solo or as a team.

## Hand in

Push a repository with your code, your `submission/` folder, `run.json` and a short `WRITEUP.md`, then post the link in #submissions by Wednesday 23 December, 15:00 UK time. Details are in `FORMATS.md`.

Questions go in #help. Found an input that makes the scorer or the simulator wrong? Post it in #help. Every verified break is credited and fixed before the next round.
