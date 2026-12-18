"""Sequential execution. Skip completed attempts, refuse to replace partial runs."""
import argparse
import json
from urllib.request import Request, urlopen

from common import CONFIG, RESULTS, ROOT, cases, image, load, track
from run_agent import run
from sandbox import docker


def unload(alias):
    tag = CONFIG["models"][alias]["model"].split("/")[1]
    data = json.dumps({"model": tag, "keep_alive": 0, "stream": False}).encode()
    req = Request(CONFIG["base_url"].removesuffix("/v1") + "/api/generate", data,
                  headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=45) as response:
        json.load(response)


def batch(phase, alias, subset):
    if phase == "intervention":
        selection = load(ROOT / "intervention" / "selection.json")
        if alias != selection["model"]:
            raise ValueError("Model differs from the recorded intervention decision")
    for issue, entry in cases().items():
        if subset != "all" and track(entry) != subset:
            continue
        path = RESULTS / phase / alias / issue
        if path.exists():
            meta = load(path / "attempt.json")
            if meta["infra_failure"] or not (path / "candidate.patch").is_file():
                raise RuntimeError(f"Preserve and investigate incomplete attempt: {path}")
            print("Preserved", path, flush=True)
            continue
        docker("image", "inspect", image(entry))
        run(phase, alias, entry)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["baseline", "intervention"])
    parser.add_argument("model", choices=CONFIG["models"])
    parser.add_argument("--track", choices=["all", "live", "bench"], default="all")
    parser.add_argument("--unload", action="store_true", help="Release this model after the batch")
    args = parser.parse_args()
    batch(args.phase, args.model, args.track)
    if args.unload:
        unload(args.model)
