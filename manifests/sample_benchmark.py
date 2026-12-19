"""Recreate the four SWE-bench Lite cases without exporting the student ID."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import random
import urllib.request

import pyarrow.parquet as parquet

ROOT = Path(__file__).resolve().parent
REPO = "princeton-nlp/SWE-bench_Lite"
REVISION = "6ec7bb89b9342f664a54a6e0a6ea6501d3437cc2"
URL = f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/data/test-00000-of-00001.parquet"
CHECKSUM = "7a21f37b8bc179c7db5beeb14e88ac538ba283455c776e6b2535bbfb6e3551b4"
VISIBLE = ("instance_id", "repo", "base_commit", "problem_statement")


def sample(rows, seed):
    indexed = {row["instance_id"]: row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError("Duplicate instance IDs in pinned split")
    return [indexed[key] for key in random.Random(seed).sample(sorted(indexed), 4)]


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode())


def generate(seed, output, data):
    if hashlib.sha256(data).hexdigest() != CHECKSUM:
        raise ValueError("Unexpected Parquet checksum")
    table = parquet.read_table(io.BytesIO(data))
    if len(table) != 300 or any(c.null_count for c in table.columns):
        raise ValueError("Unexpected schema, split size or nulls")
    cases = sample(table.to_pylist(), seed)
    write_json(output / "assigned_instances.json", [{k: row[k] for k in VISIBLE} for row in cases])
    grading = output / "grading/bench"
    write_json(grading / "dataset.json", dict(dataset=REPO, revision=REVISION, split="test",
               sha256=CHECKSUM, size=len(table), sampling="sorted IDs, random.Random(int(student_id)).sample(ids, 4)"))
    for row in cases:
        folder = grading / row["instance_id"]
        folder.mkdir(parents=True, exist_ok=True)
        info = {"version": row["version"]}
        for k in ("FAIL_TO_PASS", "PASS_TO_PASS"):
            info[k] = json.loads(row[k]) if isinstance(row[k], str) else row[k]
        for k, name in (("patch", "gold.patch"), ("test_patch", "tests.patch")):
            (folder / name).write_bytes(row[k].encode())
        info["gold_files"] = [line[6:] for line in row["patch"].splitlines() if line.startswith("+++ b/")]
        write_json(folder / "grading.json", info)
        print(row["instance_id"], len(info["FAIL_TO_PASS"]), len(info["PASS_TO_PASS"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--student-id", type=int, required=True)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--parquet", type=Path, help="Already downloaded copy of the pinned file")
    args = p.parse_args()
    if args.parquet:
        payload = args.parquet.read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=120) as response:
            payload = response.read()
    generate(args.student_id, args.out, payload)
