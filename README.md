# SW403 · Evaluating local software repair agents

The study gives a headless OpenHands agent eight Python issues. A separate
grader tests its changes on clean source snapshots. Each baseline model gets
one attempt per issue. A paired intervention uses the same eight inputs.
The experimental unit is a model, phase and issue. Controls and smoke checks
are excluded from performance estimates.

See [the recorded cases](manifests/live_repo_manifest.json), [benchmark inputs](manifests/assigned_instances.json),
[per-attempt metrics](analysis/metrics.csv), [failure evidence](analysis/failure_taxonomy.csv)
and [completion status](analysis/summary.json). Missing values mean unknown.
The public project selected for the live track is `pytest-dev/pytest`. Its
course registration is unverified. Selection does not establish exclusivity.

## Environment

Measured on 2026-12-18. Windows PowerShell launches the Python 3.13.12 controller. Docker
Desktop runs the local Ollama server in a container named `ollama`. The
endpoint `http://127.0.0.1:11434` responded from both Windows and Ubuntu.

### Hardware and operating system

| Component | Measured configuration |
| --- | --- |
| CPU | Intel Core i7-9850H @ 2.60 GHz, 6 cores, 12 logical processors |
| RAM | 16 GiB installed (1 × 16 GiB DDR4-2400), 15.79 GiB visible to Windows |
| Integrated GPU | Intel UHD Graphics 630, 128 MB dedicated and 8,082 MB shared (DxDiag), driver 31.0.101.2137 |
| Discrete GPU | NVIDIA Quadro P620, driver 32.0.15.8267. Windows reports device error 43 and no VRAM reading. |
| Host OS | Windows 11 Pro 26H2, x64, build 26300.10253 |
| Linux environment | Ubuntu 24.04.4 LTS on WSL2, kernel `6.6.87.2-microsoft-standard-WSL2`, Python 3.12.3 |
| Docker resources | 12 logical processors, 7.65 GiB RAM available to the Linux engine |
| Storage | Docker disk on `C:` (72.06 GiB free), model storage on `E:` (54.57 GiB free) at capture time |

Ollama used CPU inference. The pilot reported resident sizes of 7.9 GB for
8B and 5.1 GB for 4B at 16,384 context. Only one attempt runs at a time.
The [runtime captures](results/environment/) contain the server's model list,
model details and processor report. Dedicated VRAM for the P620 could not
be read reliably while Windows reported error 43.

### Software

| Component | Version or status |
| --- | --- |
| Docker Desktop | 4.54.0 (212467), Linux containers on WSL2 |
| Docker CLI / Engine | 29.1.2 / 29.1.2 |
| Docker Compose | v2.40.3-desktop.1 |
| OpenHands SDK and Tools | 1.73.1 in Linux Python 3.12.16 |
| LiteLLM | 1.108.33 |
| SWE-bench grader | 5.0.2, wheel hash locked in `harness/official.py` |
| Ollama | 0.40.23, CLI and server |

The current server uses image
`ollama/ollama@sha256:fd07cd63f1f4bd2243d7d85d1b1b0ab89404ce29f21ad87128bf5e75426c93d8`.
It mounts `E:\ollama-data` at `/root/.ollama` and publishes port 11434
on Windows loopback.

### Ollama model digests

The full SHA-256 values come from `GET /api/tags`. Each matches the
corresponding manifest blob and the short ID in `ollama list`.
Both base models advertise tool calling in `ollama show`.

| Base model | Parameters | Quantization | SHA-256 |
| --- | --- | --- | --- |
| `qwen3:8b` | 8.2B | Q4_K_M | `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41` |
| `qwen3:4b` | 4.0B | Q4_K_M | `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7` |

#### Derived models used by the runner

| Local tag | Context | Temperature | Seed | SHA-256 |
| --- | --- | --- | --- | --- |
| `sw403-a:latest` | 16384 | 0 | 403 | `298c3608ca747fa1e0a1148c0ed6bcf080e8c604700e65765c8edc8af7db72a1` |
| `sw403-b:latest` | 16384 | 0 | 403 | `08a0c757765d1cca77635efb5887e64ca485fd3b0e985e977c0981439f70ae3d` |

### Verify the local environment

Run these read-only checks in Ubuntu on WSL2 with the current container running.

```bash
docker version --format 'Client={{.Client.Version}} Server={{.Server.Version}}'
docker compose version
docker exec ollama ollama --version
docker exec ollama ollama list
docker exec ollama ollama show qwen3:8b
docker exec ollama ollama show qwen3:4b
curl -fsS http://127.0.0.1:11434/api/version
curl -fsS http://127.0.0.1:11434/api/tags | python3 -m json.tool
```

## Run locally

Use a fresh directory for an independent replication. The scripts refuse to
replace a scored attempt. Run the following from the project root in PowerShell
with Docker Desktop in Linux mode and Python 3.13 on PATH. The initial setup
needs Internet access for public packages, images and source archives. The
cache defaults to `~/.cache/sw403`. Set `SW403_CACHE` to use a different folder.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
$env:PYTHONUTF8 = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"
& $py -m pip install -r harness/requirements.txt
& $py harness/bootstrap.py --only dependencies
docker compose -f harness/docker-compose.yml --profile local-server config --quiet
& $py harness/bootstrap.py --only inputs
```

The controller checks the SHA-256 of every archive before extracting its
regular files. The grader downloads the pinned SWE-bench wheel and loads
its Python test parsers and grading functions unchanged. This avoids the
cloud, image builder and orchestration dependencies. It uses the official
`get_eval_report` decision. Container startup, patch application and test
execution are local harness code. Installations use the Linux [SDK lock](harness/sdk-packages.txt)
and read-only Docker volumes. Existing volumes are verified before reuse.

The recorded machine already has an Ollama server on loopback. On a new
machine with no server on that port, run this optional Compose profile.
The two model downloads may be large. If the available base tags have
changed, recover the recorded blobs before attempting a replication.

```powershell
docker compose -f harness/docker-compose.yml --profile local-server up -d ollama
docker compose -f harness/docker-compose.yml exec ollama ollama pull qwen3:8b
docker compose -f harness/docker-compose.yml exec ollama ollama pull qwen3:4b
docker compose -f harness/docker-compose.yml exec ollama ollama create sw403-a -f /config/Modelfile.A
docker compose -f harness/docker-compose.yml exec ollama ollama create sw403-b -f /config/Modelfile.B
```

### Validate before running

```powershell
& $py harness/bootstrap.py --only models
& $py -m pytest -q -p no:cacheprovider harness/tests
& $py harness/smoke_test.py --audit results/smoke/A/pilot
& $py harness/smoke_test.py --audit results/smoke/B/pilot
& $py harness/run_eval.py --controls all
```

For a new unscored test use `harness/smoke_test.py --model B` or `--model A`.
It checks the terminal action, observation, returned random ticket and token usage.
The archived 8B pilot used a warm model and disabled reasoning. It returned the
ticket inside extra text. The 4B pilot used default reasoning. Only connectivity
can be inferred from these pilots. Both scored models use the same thinking
setting and tool schema.

### Reproduce the inputs

The frozen sampling frame is the 300-row test split of
[SWE-bench Lite](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Lite/tree/6ec7bb89b9342f664a54a6e0a6ea6501d3437cc2).
The script checks the file hash, nulls and duplicate IDs, then samples four
sorted IDs without replacement using an integer university ID. Supply the
original seed privately. The experiment does not train a model. No issue
is used for parameter tuning. The live screen covers merges from 18 June
through 18 December 2026. Its [screening logs](manifests/grading/screening/)
retain two repetitions each of the parent tests, parent with new tests and
fixed tree with new tests. The live script also checks merge parents and
the link from each public PR to its issue. Public issue text may change.
The checked-in solver manifests define the frozen prompts.

```powershell
& $py manifests/sample_benchmark.py --student-id $env:STUDENT_ID --out "$env:TEMP/sw403-rebuild"
Copy-Item -Recurse manifests/grading/screening "$env:TEMP/sw403-screen"
& $py manifests/prepare_live.py --screening "$env:TEMP/sw403-screen" --fetch --out "$env:TEMP/sw403-rebuild"
```

### Run and grade

```powershell
& $py harness/run_batch.py baseline B --unload
& $py harness/run_batch.py baseline A --unload
& $py harness/run_eval.py --completed
& $py analysis/parse_trajectories.py
& $py analysis/verify_evidence.py --partial
```

For one new attempt use `harness/run_agent.py baseline B pytest-15605`.
Grade its patch with `harness/run_eval.py --attempt results/baseline/B/pytest-15605`.
An interrupted grader can read the preserved patch again. Existing verdicts are
reused after the patch hash check. Preserve any interrupted agent directory for
review. Never give the solver a second try to repair a grading issue.

### Intervention and report

The Track B proxy is [intervention/proxy.py](intervention/proxy.py). The selected model and target
cause are recorded in [intervention/selection.json](intervention/selection.json). The proxy disables
reasoning on requests that ask for it under the 1,024-token output limit, and retries an empty
length-stopped reply once with a course-correction message. It logs every request to
`proxy.jsonl` in the attempt folder. The paired runs refuse to start if any frozen input differs from
the baseline.

```powershell
& $py harness/study.py intervention
& $py analysis/parse_trajectories.py --require-complete
& $py analysis/verify_evidence.py
& $py report/build.py
```

The proxy can also run on its own in front of Ollama:
`& $py intervention/proxy.py --listen 127.0.0.1:11435 --upstream http://127.0.0.1:11434/v1`.
Infrastructure retries and grading repeats are listed in [results/operations.md](results/operations.md).
The before/after table is [analysis/ablation.csv](analysis/ablation.csv) and the paper is
[report/report.pdf](report/report.pdf).

## What is measured

- The SDK worker uses LiteLLM's OpenAI-compatible interface and an internal
  HTTP endpoint. The host bridges inference to Ollama over loopback. Only the
  controller talks to the Docker engine. The disposable task has no network
  route, mounted history, grader data or Docker socket. Shell commands start
  in `/testbed` as UID 65534. Input consists of a fixed system message and the
  original issue. The agent has terminal and finish tools.
- The timed interval starts at SDK readiness. Limits are 720 seconds, eight
  iterations, 1,024 generated tokens per request and 60 seconds per command.
  The controller snapshots files even on timeout. Unified diffs include new
  and removed text files. Binary changes, symbolic links and mode-only changes
  are outside the patch format. Public archives replace history-based checkouts.
- Grading applies the diff in memory, restores every target of the hidden test
  patch, installs those tests and starts a clean sandbox. A zero-byte patch is
  a valid no-op and always unresolved. Interpret `applies` with `nonempty`.
  The live grader requires every failing and stable test to pass. For Django
  the raw log remains in `test.log`. Where needed, `test.ids.log` maps repeated
  method names and two-line descriptions back to the benchmark identifiers
  without changing outcomes. The optional development-version probe is disabled.
- `events.jsonl` uses zero-based event indices. `calls.jsonl` uses one-based
  requests with an `after_event` pointer. Only a matched action and observation
  count as an executed tool, including finish. Terminal steps are also shown
  separately. Reproduction is a command-pattern estimate before the first
  detected edit. Localization is recall over the reference source files.
  Pass@1 is published only for eight valid cases. Tokens from missing replies
  stay unknown. The known subtotals and call coverage are separate columns.
- `analysis/failure_taxonomy.csv` links each issue to the original events.
  Rule labels are hypotheses. A separate `analysis/reviews.csv` can override
  them with evidence and review status without changing the raw traces.
  Empty output at a generation limit does not establish context exhaustion.
  The logs distinguish a missing action, a deadline and a grader failure.
