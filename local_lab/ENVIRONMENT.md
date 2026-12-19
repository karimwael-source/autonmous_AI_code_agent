# Local diagnostics

These commands reproduce the two learning exercises on this machine. Keep all logs in this folder. They do not measure repair quality.

## Installed components

The Docker image used for the exercises is `python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` with Python 3.12.16. Docker volume `sw403_lab_sdk_1731` holds an isolated virtual environment with OpenHands SDK 1.73.1, OpenHands Tools 1.73.1 and LiteLLM 1.108.33. The dependency check passed. The installed package list is in [sdk-packages.txt](sdk-packages.txt). The package list is a snapshot for Linux x86-64. It is separate from the host Python installation.

Ollama 0.40.23 runs in the existing Docker container named `ollama`, with its model volume on the Windows E drive. The model parameters were set through the [local create endpoint](https://docs.ollama.com/api/create) with context 16384, temperature 0 and seed 403. Both tags advertise tools. Ollama reports thinking enabled by default on both base models. The diagnostic uses the server default. Validate actual reasoning settings before any controlled run.

| Tag | Parent | Full digest from the local tags endpoint |
| --- | --- | --- |
| sw403-a:latest | qwen3:8b | `298c3608ca747fa1e0a1148c0ed6bcf080e8c604700e65765c8edc8af7db72a1` |
| sw403-b:latest | qwen3:4b | `08a0c757765d1cca77635efb5887e64ca485fd3b0e985e977c0981439f70ae3d` |

## Recheck from PowerShell

```powershell
docker exec ollama ollama list
docker exec ollama ollama show sw403-a
docker exec ollama ollama show sw403-b
(Invoke-RestMethod 'http://127.0.0.1:11434/api/tags').models | Select-Object name,digest | Format-List
docker run --rm --network none --mount type=volume,source=sw403_lab_sdk_1731,target=/opt/lab,readonly python:3.12-slim /opt/lab/venv/bin/python -m pip check
```

## Ticket reading lesson

The [SDK](https://docs.openhands.dev/sdk/getting-started) worker writes a random ticket in a disposable directory. The prompt asks the model to read it once and return its contents. Find the first terminal action, its observation and the final response. Compare their order with the ticket recorded locally. Count prompt and completion tokens only in the per-request `call` records.

The [networkless container](https://docs.docker.com/engine/network/drivers/none/) runs as UID 65534 with a read-only root filesystem. Its only mounts are the read-only worker and SDK environment. The terminal uses the subprocess backend. A loopback HTTP endpoint relays the JSON request over stdin and stdout to the host process. The host accepts up to four non-streaming requests for the selected local tag. Only request bodies pass through. The terminal has no route to the internet or access to the Docker socket. Use this diagnostic only with the built-in fixed prompt. A production evaluator should separate the agent process from untrusted repository code.

Run one at a time. Each command creates a new trial directory. CPU inference can take tens of minutes even for this short task. The server keeps an idle model in memory after the worker exits. Check `ollama ps` and let the first model expire before switching. During a switch with the previous model still in memory, the Docker VM exhausted its 2 GiB swap. Unloading the completed exercise's model freed memory. Avoid starting other memory-intensive workloads while testing.

```powershell
python -B probe\ticket.py sw403-b
docker exec ollama ollama ps
# Wait for the previous model to expire before starting the next line.
python -B probe\ticket.py sw403-a
```

### Observed 4B trials

- [Default SDK instructions](trials/ticket-sw403-b-e48a37/sdk.log) produced a request with 4,529 prompt tokens according to Ollama. The initial request timed out before a terminal action. OpenHands reported an API timeout at 580 seconds and the worker also hit a Python shutdown error. This is a failed connectivity exercise. The partial trace has no usage total.
- [Short ticket instructions](trials/ticket-sw403-b-600201/trace.jsonl) used a 1,000-second transport timeout, 1,020-second SDK timeout and 2,100-second process limit. The first call reached the output cap without a tool action. Lines 8 and 9 show the read and its observation. Lines 11 and 12 show the exact ticket returned and accepted. Three API calls used 3,893 prompt and 2,833 completion tokens, including cached tokens as reported by the endpoint. These runs changed several settings, so they cannot isolate the effect of changing the prompt.
- Check the clocks separately. The SDK worker measured 1,446.122 seconds with its monotonic timer. The first user event to the final observation spans 1,371.830 seconds by UTC timestamps. The host measured 1,370.812 seconds across the three HTTP requests. The source of the discrepancy has not been established. Use a single host monotonic clock around the full solve interval for future measurements and exclude grading.

The checker accepts a matching tool observation followed by the exact ticket. If a finish tool is used, it also requires a matching successful finish observation. Its exit status is nonzero for the initial timeout.

```powershell
python -B probe\check_ticket.py trials\ticket-sw403-b-600201\trace.jsonl
```

### Observed 8B trials

1. The [first run](trials/ticket-sw403-a-564361/sdk.log) used the same short instructions as the successful 4B exercise. The host reached its 1,000-second timeout before any tool call. The server was loading the larger model while the previous model was still resident. The worker reported an SDK timeout. There is no completed per-call token count.
2. The [second run](trials/ticket-sw403-a-6211ac/trace.jsonl) appended the [Qwen prompt hint](https://huggingface.co/Qwen/Qwen3-8B) `/no_think`. Two replies used the full 1,024 completion tokens each without issuing an action. The last HTTP response arrived after the 2,100-second worker limit. The host failed writing to the closed pipe, so that response is missing from the trace. The diagnostic now checks remaining time, saves usage before delivery, and checks for an exited worker. The original traces are unchanged.
3. The [last run](trials/ticket-sw403-a-2e1811/trace.jsonl) used the [OpenAI-compatible request option](https://github.com/ollama/ollama/blob/v0.40.23/openai/openai.go) `reasoning_effort=none` with a warm model. Both outgoing requests contained that setting. Lines 5 and 6 record a successful terminal read. Line 8 contains the correct ticket with extra prose and a Markdown code fence. Connectivity worked. The exact-output check fails. Two calls used 2,625 prompt tokens and 82 completion tokens. The host process measured 78.136 seconds including container startup. The worker recorded 68.736 seconds.

The 8B model reported 7.9 GB and the 4B model 5.1 GB in `ollama ps`, each on CPU at 16,384 context. The local `/api/show` endpoint listed both true and false for 8B and only true for 4B. The last 8B run cannot be compared with the successful 4B run as a controlled experiment. Warm caches, different thinking settings, runtime changes, random ticket text and the clock discrepancy all matter. None of these trials belongs in the scored baseline, failure taxonomy or ablation.

To reproduce the last setting after checking available memory, run the first command. The second command inspects the existing example with its recorded formatting error.

```powershell
python -B probe\ticket.py sw403-a --effort-none
python -B probe\check_ticket.py trials\ticket-sw403-a-2e1811\trace.jsonl
```

## Regression lesson

The test dependencies in the separate `sw403_lab_testing` volume are iniconfig 2.1.0, packaging 25.0, pluggy 1.6.0, pygments 2.19.2, hypothesis 6.148.7, attrs 25.4.0 and sortedcontainers 2.4.0. The comparison uses only the two hash-checked source archives under `practice_inputs`. Start in the directory containing this file.

```powershell
$src = (Resolve-Path -LiteralPath '.\practice_inputs').Path
docker run --rm --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,size=320m,mode=1777 --cap-drop ALL --user 65534:65534 --pids-limit 96 --memory 640m --cpus 2 --security-opt no-new-privileges --mount "type=bind,source=$src,target=/lesson,readonly" --mount type=volume,source=sw403_lab_testing,target=/libpractice,readonly --env PYTHONDONTWRITEBYTECODE=1 python:3.12-slim python /lesson/compare_tests.py
```

If the module does not import, the exercise is invalid. Check the data source, archive hashes and build metadata before interpreting failures.
