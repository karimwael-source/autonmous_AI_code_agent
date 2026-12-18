"""Run the two study stages serially. Reuse finished attempts and control verdicts."""
import argparse
import subprocess
import sys
import time

from common import ROOT, RESULTS, cases, image, load
from run_agent import run
from run_batch import unload
from run_eval import controls, evaluate
from sandbox import docker


def run_stage(phase, wait_minutes=0):
    aliases = ["B", "A"] if phase == "baseline" else [load(ROOT / "intervention/selection.json")["model"]]
    if phase == "intervention":
        for key in ("A", "B"):
            for issue in cases():
                if not (RESULTS / "baseline" / key / issue / "eval.json").exists():
                    raise ValueError("Baseline grading is incomplete")
    for alias in aliases:
        for issue, entry in cases().items():
            path = RESULTS / phase / alias / issue
            deadline = time.monotonic() + 60 * wait_minutes
            while docker("image", "inspect", image(entry), check=False).returncode:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Missing image for " + issue)
                time.sleep(30)
            controls(entry)
            if not path.exists():
                run(phase, alias, entry)
            evaluate(entry, path)
            subprocess.run([sys.executable, "-B", str(ROOT / "analysis/parse_trajectories.py")], check=True)
        unload(alias)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=["baseline", "intervention"])
    p.add_argument("--wait-minutes", type=int, default=0, help="Grace period per pending image download")
    args = p.parse_args()
    run_stage(args.phase, args.wait_minutes)
