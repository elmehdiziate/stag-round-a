#!/usr/bin/env bash
# Build every folder the judges ask for, for the hidden Round A companies.
#   bash make_submission.sh [data/round_a] [submission] [arm ...]
# With no arm names it builds all of them. Each arm runs: python -m stag2.run --set DATA --out OUT ...
set -euo pipefail
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-1}   # one thread per process: avoids OpenMP spin-waiting when arms run side by side
DATA=${1:-data/round_a}
OUT=${2:-submission}
shift 2 2>/dev/null || true
ARMS=${*:-"full on off untrained card_off n0 n1 n3 n6 n12 r1 r2 r3 r4 r5"}
mkdir -p "$OUT"
for a in $ARMS; do
  start=$(date +%s)
  case $a in
    full)      python -m stag2.run --set "$DATA" --out "$OUT/full" ;;
    on|off)    python -m stag2.run --set "$DATA" --out "$OUT/$a" --arm "$a" ;;
    untrained) STAG_UNTRAINED=1 python -m stag2.run --set "$DATA" --out "$OUT/untrained" ;;
    card_off)  python -m stag2.run --set "$DATA" --out "$OUT/card_off" --no-card ;;
    n*)        python -m stag2.run --set "$DATA" --out "$OUT/curve/$a" --curve "${a#n}" ;;
    r*)        python -m stag2.run --set "$DATA" --out "$OUT/runs/${a#r}" ;;
  esac
  echo "$a done in $(( $(date +%s) - start ))s"
done
