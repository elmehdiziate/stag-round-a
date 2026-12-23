"""python -m stag2.run --set data/dev --out out_stag [--arm full]"""
import argparse, os, sys
if os.environ.get("PYTHONHASHSEED") != "0":   # fixed string hashing -> identical output on every run
    os.environ["PYTHONHASHSEED"] = "0"
    os.execv(sys.executable, [sys.executable, "-m", "stag2.run"] + sys.argv[1:])
from .solver import run
ap = argparse.ArgumentParser(); ap.add_argument("--company"); ap.add_argument("--set"); ap.add_argument("--out", required=True)
ap.add_argument("--arm", default="full"); ap.add_argument("--no-card", action="store_true"); ap.add_argument("--curve", type=int)
a = ap.parse_args()
cos = [f"{a.set}/{c}" for c in sorted(os.listdir(a.set)) if os.path.isdir(f"{a.set}/{c}")] if a.set else [a.company]
for co in cos:
    run(co, f"{a.out}/{os.path.basename(co)}", a.arm, not a.no_card, a.curve)
