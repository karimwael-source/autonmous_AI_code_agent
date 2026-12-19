"""Method sections shared by the interim and complete IEEE-style report."""
from common import cases, grading, load, track

TITLE = ["Where Local Repair Agents Spend Their Time", "A Paired Evaluation of OpenHands on CPU"]


def setup(p, abstract):
    p.start(1, TITLE)
    p.para("<i>Abstract</i>—" + abstract, bold=True, indent=False, size=9.5, gap=7)
    p.para("<b><i>Index Terms</i>—Automated program repair, local inference, software agents, reproducibility.</b>",
           indent=False, size=9.3, gap=7)
    p.section("I. INTRODUCTION")
    p.para("An issue can remain unresolved because a patch is wrong, because the agent never edited a file, or because the test runner failed. A single pass rate collapses all three events. On a laptop, even the first model response can consume most of the time allowed for a repair.")
    p.para("This study separates the stages. It records the local inference requests, links each tool action to its observation, captures the resulting diff and checks the diff in a separate environment. The design follows the issue-based evaluation used in SWE-bench [1] and uses OpenHands [2] as the agent under test.")
    p.para("Two questions guide the analysis. Under a fixed wall-clock budget, how far does each model get before it stops? When the dominant failure is targeted by one change in the request path, does progress transfer to passing the hidden tests?")
    p.section("II. EXPERIMENTAL DESIGN")
    p.sub("A. Unit of analysis")
    p.para("A trial pairs one issue with one model and one condition. Each baseline includes four sampled benchmark issues and four recent pytest issues. The intervention repeats the same eight inputs with one selected model. Each cell gets one attempt, including timeouts. A grading retry reuses the original patch.")
    p.para("The two models share a family and quantization scheme. This narrows the comparison to two practical configurations on this host. It does not isolate a causal effect of parameter count.")
    p.para("Unscored pilots verified that each model could read a random file through the terminal and return its contents. The 8B pilot disabled reasoning and the 4B pilot used the server default. Their timing and token counts are excluded from the analysis. Scored requests use the same reasoning option.")
    p.right()
    p.sub("B. System under test")
    p.architecture()
    p.para("The Windows host creates a fresh Linux task container and a separate OpenHands worker for every attempt. A local HTTP bridge forwards the worker’s OpenAI-compatible LiteLLM traffic to Ollama [3]. The model receives a fixed system instruction, the issue title and body, and two tools for terminal execution and completion.")
    p.para("The task process runs as an unprivileged user with a read-only root filesystem and a writable temporary source tree. It has no external network interface, Docker socket or access to grade files. A socket probe distinguishes lack of a network route from a missing command-line utility. The controller records both checks.")
    p.table("I", "Fixed execution conditions", [
        ["Setting", "Value"], ["Host processor", "Core i7-9850H, 6 cores"],
        ["RAM / Docker budget", "16 / 7.65 GiB"], ["Inference", "CPU, Q4_K_M"],
        ["A / B", "Qwen3 8B / Qwen3 4B"], ["Docker Engine / Compose", "29.1.2 / 2.40.3"],
        ["OpenHands SDK / LiteLLM", "1.73.1 / 1.108.33"], ["Ollama", "0.40.23"],
        ["Temperature / seed", "0 / 403"], ["Context / output limit", "16,384 / 1,024 tokens"],
        ["Time / iteration cap", "720 s / 8"], ["Command limit", "60 s"]], [124, 128])
    p.para("The NVIDIA Quadro P620 reported device error 43. Ollama’s processor readout confirmed CPU execution. The resident model sizes observed in the pilots were 7.9 and 5.1 GB. The harness therefore executes one attempt at a time. The README records the full model digests.")
    p.para("The clock starts after the worker is ready. It includes model loading on demand, inference, terminal work and orchestration. Container preparation, patch extraction and grading are outside that interval.")
    p.check()


def grading_page(p, control_text, runtime):
    p.start(2)
    p.sub("C. Case selection and masking")
    p.para("The benchmark sampler verifies the SHA-256 of a frozen SWE-bench Lite test file, checks all 300 records for missing fields and duplicate identifiers, sorts the identifiers and draws four without replacement. Its integer seed is the university identifier, supplied separately. The solver sees only the issue, repository, identifier and base revision.")
    p.para("The live track uses pytest changes merged between June 18 and December 18, 2026. Each selected change links to a reported defect and includes new regression tests. The manifest records the original issue and first merge parent. The selection favors localized changes with tests that fit the host. A live-track registration was not independently verified.")
    p.para("For each live issue the screen runs three configurations twice. The unmodified parent establishes which existing tests pass. Applying the new tests to that parent reveals the regression. Running the new tests on the merged tree establishes whether the fix removes it. Only stable outcomes enter the required sets.")
    rows = [["Issue", "Track", "F2P", "P2P"]]
    for issue, entry in cases().items():
        info = load(grading(entry) / "grading.json")
        short = issue.replace("django__django-", "Django ").replace("sphinx-doc__sphinx-", "Sphinx ").replace("pytest-", "pytest ")
        rows.append([short, "Live" if track(entry) == "live" else "Lite",
                     len(info["FAIL_TO_PASS"]), len(info["PASS_TO_PASS"])])
    p.table("II", "Required regression and preservation tests", rows, [90, 62, 50, 50])
    p.para("F2P denotes a test that must change from failing to passing. P2P denotes a previously passing test that must stay green. The four live selections contribute 19 and 496 tests respectively. The doctest screen excludes six newly introduced passes and one expected failure. The benchmark sets come directly from the pinned dataset.")
    p.sub("D. Source isolation")
    p.para("The runner verifies each revision archive before unpacking regular files into an empty working directory. No history is available. The pytest version module is derived from the changelog and the base revision. Optional history probes in benchmark packages are disabled. Test patches remain on the controller until the agent has stopped.")
    p.sub("E. A control that clarifies the endpoint")
    p.para("In Sphinx 8273, the captioned code block test failed on both the base and the published repair. That test is outside the four specified checks. The repair passed the new section-directory test and preserved all three required passes. Its official verdict was resolved although the test process still returned a nonzero exit code. Both control logs are retained. This distinction matters for any claim about regression safety.")
    p.right()
    p.section("III. EVALUATION AND MEASURES")
    p.sub("A. Independent grading")
    p.para("The controller compares file contents against the initial snapshot and writes a unified text diff. Capturing the snapshot in the cleanup path retains edits even when the agent reaches its deadline. A strict patch reader checks paths, preimages, hunk positions and line counts. Unsupported binary and mode-only differences are outside its scope.")
    p.para("A fresh sandbox receives the candidate applied to the base. Files touched by the hidden tests are first restored to their parent contents. The grader then installs the regression patch. This prevents a candidate from replacing a target test with an unconditional pass. Other code can still influence test execution.")
    p.para(runtime)
    p.para("The benchmark verdict uses the official SWE-bench 5.0.2 grading function and log parsers [4]. The controller adapts differing unittest identifier formats by retaining the method or docstring named in the benchmark and copying the associated status. The original log is preserved alongside any converted log. The live grader requires every listed test to pass.")
    p.para(control_text)
    p.sub("B. Metric definitions")
    p.para("Pass@1 is the number of resolved issues divided by eight for a complete condition. A timeout with a passing patch still counts as resolved. Infrastructure failures are flagged separately. A zero-byte diff applies as a no-op but cannot resolve a case. Mean steps to completion uses normally finished attempts only.")
    p.para("An executed step requires an action and observation with the same tool-call identifier. The analysis also counts terminal actions separately from finish. It estimates reproduction by searching for a test or script invocation before the first detected edit. File localization is the fraction of reference source files touched by the candidate.")
    p.para("The controller assigns a unique request index before inference. It records the response and token counts once. If a request times out, the server may have generated tokens without returning usage. The reported known sums therefore form lower bounds. Missing counts are never converted to zeros.")
    p.sub("C. Diagnostic evidence")
    p.para("Event indices start at zero. Request numbers start at one. A request points to the last event available at dispatch. This convention permits a precise reference even when a deadline prevents the next agent event from appearing.")
    p.check()
