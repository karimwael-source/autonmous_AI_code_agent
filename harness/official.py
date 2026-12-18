"""Use only the official grader and parsers. Skip cloud orchestration imports."""
from functools import lru_cache
import json
import sys
from urllib.request import urlopen
from zipfile import ZipFile

from common import CACHE, digest

SHA256 = "b7f0416a1e686eca22c2f749b5f816685a202835032f6683080e2b53545bbb62"
VERSION = "5.0.2"


@lru_cache
def load_grader():
    CACHE.mkdir(exist_ok=True, parents=True)
    wheel = CACHE / "swebench.whl"
    if not wheel.exists():
        with urlopen(f"https://pypi.org/pypi/swebench/{VERSION}/json", timeout=90) as response:
            items = json.load(response)["urls"]
        url = next(x["url"] for x in items if x["digests"]["sha256"] == SHA256)
        with urlopen(url, timeout=240) as response:
            data = response.read()
        if digest(data) != SHA256:
            raise ValueError("Unexpected wheel")
        wheel.write_bytes(data)
    if digest(wheel.read_bytes()) != SHA256:
        raise ValueError("SWE-bench wheel does not match the recorded SHA-256")
    target = CACHE / ("grader-" + VERSION)
    with ZipFile(wheel) as archive:
        # No edits to the scoring code. Leave harness as a namespace package.
        for name in archive.namelist():
            if name in {"swebench/__init__.py", "swebench/types.py", "swebench/utils.py",
                        "swebench/harness/grading.py",
                        "swebench/harness/infra_failure.py", "swebench/harness/constants/__init__.py"} or (
                    name.startswith("swebench/harness/log_parsers/") and name.endswith(".py")):
                archive.extract(name, target)
    sys.path.insert(0, str(target))
    from swebench.harness.grading import get_eval_report
    return get_eval_report
