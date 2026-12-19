# Execution notes

All run times and request identifiers are in the individual evidence directories.
Server wall times use UTC. The controller ran on Windows with the Cairo time zone.

- The first four B attempts ran as a live-only batch while the benchmark images downloaded. The study controller subsequently reused those attempts. Inference ran sequentially. Some data preparation and control tests overlapped the initial trials.
- The official containers ran Python 3.6.13 for the first two Django 3.0 instances and Python 3.9.20 for Sphinx and Django 4.1. The pytest runtime used 3.12.16. Preliminary dependency checks on Python 3.12 for Django were excluded. All scored benchmark attempts and controls use the pinned official images.
- During grading of baseline B on Sphinx 8273, the Docker call for the pre-test pip isolation check exceeded 15 seconds. The independent grader stopped before running tests. The outer startup allowance was raised to 120 seconds. The inner network timeout remained three seconds. The same recorded patch was then graded successfully. The solver time limit, tests and verdict logic stayed unchanged.
- The Sphinx captioned-code-block case fails on both controls. It is outside the frozen required sets. See the complete test logs under `controls/sphinx-doc__sphinx-8273`.
- The CLI model list, details and CPU readout are in `environment/`. Commands for regenerating them are in the project README.
- Intervention (model A, 2026-12-18/19 UTC): the first launch stopped before any attempt because `/api/tags` took longer than the 10-second check while Ollama was busy; no attempt folder was created. The second launch completed pytest-15605 and pytest-9582 with a warm model. On pytest-9924 the Ollama runner exited during request 1 (`llama-server completion error ... EOF`, HTTP 500 after 2.9 s, container memory fell to 17 MiB). No model output was produced. That folder is preserved unchanged under `infra/intervention/A/pytest-9924`. The remaining six attempts, including a new pytest-9924 attempt, each started after unloading the model, so their first request includes model loading, as in the first intervention attempt.
