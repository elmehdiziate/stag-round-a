#!/usr/bin/env bash
# One command to reproduce STAG's Round A entry.
#
#   bash reproduce.sh            score the 4 practice companies with the shipped models (about 2 minutes)
#   bash reproduce.sh submit     build every folder the judges ask for, for the 18 hidden companies
#   bash reproduce.sh retrain    retrain all models from data/train first (about 25 CPU minutes), then score
#
# Needs: Python 3.10+, numpy, scikit-learn. No GPU, no language model, no internet.
# Every run is deterministic: stag2.run fixes PYTHONHASHSEED=0 and runs one thread per process.
set -euo pipefail
cd "$(dirname "$0")"
export OMP_NUM_THREADS=1 PYTHONHASHSEED=0
MODE=${1:-score}

if [ "$MODE" = retrain ]; then
  python -m stag2.learn4                          # job 4 field models
  python -m stag2.learn6                          # job 6 simple ranker (fallback)
  python -m stag2.learn6gb                        # job 6 pairwise staffing ranker
  STAG_TRAIN_REV=1 python -m stag2.learn6gb       # job 6 reviewer choice
  python -m stag2.learn7                          # job 7 process table
  MODE=score
fi

if [ "$MODE" = score ]; then
  rm -rf out_practice
  python -m stag2.run --set data/dev --out out_practice
  python -m ctr2.score --set data/dev --subs out_practice
elif [ "$MODE" = submit ]; then
  bash make_submission.sh data/round_a submission
  for c in $(ls data/round_a); do python -m ctr2.validate --company data/round_a/$c --sub submission/full/$c; done
else
  echo "usage: bash reproduce.sh [score|submit|retrain]"; exit 1
fi
