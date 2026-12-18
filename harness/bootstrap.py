"""Build dependencies once outside the scored network. Preserve existing volumes."""
import argparse
import subprocess

from common import H, CONFIG, archive, cases, image
from official import load_grader
from run_agent import verify_model
from sandbox import docker

TESTING = "iniconfig==2.1.0 packaging==25.0 pluggy==1.6.0 pygments==2.19.2 hypothesis==6.148.7 attrs==25.4.0 sortedcontainers==2.4.0"
EXTRA = "numpy==2.3.5 setuptools==80.9.0 mock==5.2.0"


def fetch(ref):
    if docker("image", "inspect", ref, check=False).returncode:
        subprocess.run(["docker", "image", "pull", ref], check=True)


def install(volume, script):
    if not docker("volume", "inspect", volume, check=False).returncode:
        print("Using existing volume", volume)
        return
    docker("volume", "create", volume)
    subprocess.run(["docker", "run", "--rm", "-v", volume + ":/opt/lab",
                    "--mount", f"type=bind,source={H / 'sdk-packages.txt'},target=/pins,readonly",
                    CONFIG["python_image"], "sh", "-ec", script], check=True)


def dependencies():
    fetch(CONFIG["python_image"])
    install("sw403_lab_sdk_1731", "python -m venv /opt/lab/venv && "
            "/opt/lab/venv/bin/python -m pip install --no-cache-dir -r /pins")
    for name, pins in [("sw403_lab_testing", TESTING), ("sw403_screen_math", EXTRA)]:
        install(name, "python -m pip install --no-deps --no-cache-dir --target=/opt/lab " + pins)
    check = docker("run", "--rm", "--network", "none", "-v", "sw403_lab_sdk_1731:/opt/lab:ro",
                   CONFIG["python_image"], "/opt/lab/venv/bin/python", "-m", "pip", "freeze")
    pins = set((H / "sdk-packages.txt").read_text().splitlines())
    different = pins.symmetric_difference(check.stdout.decode().splitlines())
    if different:
        raise RuntimeError("SDK volume differs from lock: " + str(sorted(different)))
    for volume, expected in [("sw403_lab_testing", TESTING), ("sw403_screen_math", EXTRA)]:
        cmd = ["python", "-m", "pip", "freeze", "--path", "/opt/lab", "--all"]
        result = docker("run", "--rm", "--network", "none", "-v", volume + ":/opt/lab:ro",
                        CONFIG["python_image"], *cmd)
        actual = set(result.stdout.decode().lower().splitlines())
        if not set(expected.split()) <= actual:
            raise RuntimeError(f"Dependency drift in {volume}: {actual}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=["dependencies", "inputs", "models", "all"], default="all")
    args = parser.parse_args()
    if args.only in ("all", "dependencies"):
        dependencies()
        load_grader()
    if args.only in ("all", "inputs"):
        for entry in cases().values():
            print(archive(entry))
            fetch(image(entry))
    if args.only in ("all", "models"):
        for alias in CONFIG["models"]:
            print(verify_model(alias), "verified")
