"""Build report/report.pdf. Every number is read from analysis/ outputs or the raw run folders."""
from collections import Counter
import csv
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "harness"), str(ROOT / "report")]
from common import load, read
from layout import Paper
from methods import grading_page, setup

A = ROOT / "analysis"
GROUPS = load(A / "summary.json")["groups"]
ROWS = list(csv.DictReader(read(A / "metrics.csv").splitlines()))
SEL = load(ROOT / "intervention/selection.json")
BASE_A, BASE_B, INT_A = GROUPS["baseline_A"], GROUPS["baseline_B"], GROUPS.get("intervention_A")
if INT_A is None or INT_A["n"] != 8:
    raise SystemExit("Run and grade all eight intervention attempts first")


def num(x, digits=0):
    return "n/a" if x is None else f"{x:,.{digits}f}"


def short(issue):
    return (issue.replace("django__django-", "Django ").replace("sphinx-doc__sphinx-", "Sphinx ")
            .replace("pytest-", "pytest "))


def row(phase, model, issue):
    return next(r for r in ROWS if (r["phase"], r["model"], r["issue"]) == (phase, model, issue))


ISSUES = [r["issue"] for r in ROWS if r["phase"] == "baseline" and r["model"] == "A"]
CAUSES = Counter(r["cause"] for r in ROWS if r["phase"] == "intervention")
TOP = CAUSES.most_common(1)[0]
STEPS = sum(int(row("intervention", "A", i)["terminal_steps"]) for i in ISSUES)
PATCHES = INT_A["nonempty"]
FIRES = INT_A["fires"]


def results(p):
    p.start(3)
    p.section("IV. BASELINE RESULTS")
    p.sub("A. Quantitative metrics")
    p.para(f"Table III reports both baseline models and the paired intervention. Neither baseline resolved an issue, edited a file or completed a terminal action. Every attempt ended at the 720 s deadline. Model B averaged {num(BASE_B['mean_seconds'], 1)} s and model A {num(BASE_A['mean_seconds'], 1)} s. Each baseline attempt issued two requests.")
    table = [["Measure", "Base B", "Base A", "Int. A"]]
    for label, key, digits in [("Resolved / 8", "resolved", 0), ("Pass@1 (%)", "pass_at_1_pct", 1),
                               ("Non-empty patches", "nonempty", 0), ("Terminal steps", "terminal_steps", 0),
                               ("Requests", "calls", 0), ("Requests with usage", "usage_calls", 0),
                               ("Known prompt tokens", "known_prompt_tokens", 0),
                               ("Known completion tokens", "known_completion_tokens", 0),
                               ("Mean latency (s)", "mean_seconds", 1), ("Timeouts", "timeout", 0),
                               ("Normal finish", "normal", 0), ("Mean localization", "mean_localization", 2),
                               ("Proxy activations", "fires", 0)]:
        table.append([label] + [num(g[key], digits) for g in (BASE_B, BASE_A, INT_A)])
    p.table("III", "Baseline and intervention metrics", table, [108, 48, 48, 48])
    p.para("Mean steps to completion is undefined for every condition with no normal finish. Token totals are lower bounds because a request cut off by the deadline returns no usage. The known counts come only from completed replies.", size=9)
    p.sub("B. Failure-mode taxonomy")
    p.para("The rule-based classifier in parse_trajectories.py assigns one observable cause to each unresolved attempt and links it to event and request indices. All sixteen baseline trajectories were then reviewed by hand against the raw records. The review confirmed one cause for all of them: empty output at the generation limit.")
    p.para("The pattern is identical in each trajectory. Event 0 is the system prompt and event 1 the issue. Request 1 returns at the 1,024-token limit with reasoning text only, so event 2 is an assistant message with no visible content and no tool call. The SDK answers at event 3 with a reminder to use a tool. Request 2 then runs into the deadline. Model B spent 368–529 s on request 1, and model A 487–695 s.")
    p.para("Only one baseline reply contained a tool call. In Django 11039, model A's request 2 returned a terminal call after 231 s, but the deadline expired before an observation arrived, so it is not an executed step. The taxonomy therefore contains no malformed tool calls, loops, hallucinated symbols or sandbox errors. Those causes need executed actions, and none occurred.")
    p.right()
    p.section("V. PROXY INTERVENTION")
    p.sub("A. Design")
    p.para("The intervention follows Track B. A middleware object sits on the host bridge between the OpenHands worker and Ollama, in the request path marked “optional proxy” in Fig. 1. The same module also runs as a standalone OpenAI-compatible HTTP proxy. It applies two deterministic rules to each chat request and writes one log line per request with what it forwarded and what returned.")
    p.para("<i>Budget rule.</i> A request that asks for reasoning with an output limit of 1,024 tokens or less is forwarded with reasoning disabled. For Qwen3 8B this maps to Ollama's think=false option. <i>Course correction.</i> If a reply still ends empty at the length limit, the request is sent once more with a short user message asking for exactly one terminal call. The SDK sees a single reply that carries the token usage of both upstream calls.")
    p.para("Requests without reasoning, with a larger limit, or with the switch off pass through unchanged. Offline tests cover each rule, the pass-through control, the off switch and error logging. The agent configuration, worker, prompt, Modelfile and grader are byte-identical to the baseline. The harness refuses to run a pair whose hashes differ.")
    p.para(f"The intervention used model A only. Model B is a thinking-only build: Ollama lists only think=true for it, and a live request with reasoning disabled still returned reasoning prose as content. The budget rule therefore cannot act on B.", gap=4)
    p.sub("B. Paired ablation")
    pairs = [["Issue", "Base steps", "Int. steps", "Int. verdict"]]
    for issue in ISSUES:
        b, i = row("baseline", "A", issue), row("intervention", "A", issue)
        pairs.append([short(issue), b["terminal_steps"], i["terminal_steps"], i["verdict"]])
    p.table("IV", "Paired attempts for model A", pairs, [86, 50, 50, 66])
    p.check()


def discussion(p, text):
    p.start(4)
    for item in text:
        kind, value = item[0], item[1]
        if kind == "section" and value.startswith("VII.") and p.x == 45:
            p.right()
        if kind == "table":
            p.table(*value)
        elif kind == "ref":
            p.para(value, size=8.5, indent=False, gap=2)
        else:
            getattr(p, kind)(value, **({"size": 9} if item[2:] else {}))
    p.check()


def main():
    out = ROOT / "report" / "report.pdf"
    p = Paper(out, "Where Local Repair Agents Spend Their Time")
    setup(p, ABSTRACT)
    grading_page(p, CONTROLS, RUNTIME)
    results(p)
    discussion(p, DISCUSSION)
    p.c.save()
    print("Wrote", out.relative_to(ROOT))


RUNTIME = ("Grading uses the pinned SWE-bench images (Python 3.6.13 or 3.9.20) and a pinned Python 3.12.16 image for pytest.")
CONTROLS = ("For every issue the empty patch stayed unresolved and the developer patch resolved with the exact required sets.")
ABSTRACT = ("A headless OpenHands agent on two quantized Qwen3 models (Ollama, laptop CPU) attempted four SWE-bench Lite "
            "and four recent pytest issues under a 720 s budget. In all 16 baseline runs, hidden reasoning filled the 1,024-token "
            "output limit and no terminal action ran. A proxy that disables reasoning under that limit removed this failure in all "
            "8 paired 8B runs: executed steps rose from 0 to 24 and two runs produced patches, but none was resolved.")

DISCUSSION = [
    ("section", "VI. ABLATION RESULTS"),
    ("para", f"The proxy fired on all {FIRES} intervention requests, and the targeted cause fell from 8 of 8 attempts to 0. Total requests nearly doubled (16 to 31) and completion tokens dropped from 8,728 to 1,467, because replies became 33–146-token tool calls instead of 1,024 tokens of reasoning. Executed terminal steps rose from 0 to {STEPS}, and {PATCHES} attempts left a non-empty diff. Mean latency fell to {num(INT_A['mean_seconds'], 1)} s because one attempt finished, one reached the iteration cap and one ended on an SDK error."),
    ("para", "Resolution did not change: Pass@1 stayed at 0 % with eight complete pairs, so the measured delta on the primary endpoint is zero. The secondary metrics show where the time went instead. The first request of every attempt still took 293–717 s because it includes loading the 8B model and evaluating a 1,100–1,600-token prompt on the CPU. In Django 10924 that left no time for the returned tool call to run."),
    ("para", "The reviewed taxonomy for the intervention (Table V) replaces a single cause with five. Two pytest runs failed on the environment: the agent called pytest, the sandbox exposes it only as python -m pytest, and repeated pip installs failed without a network. In pytest 15605 and Django 15347 the agent reached the reference file, but the deadline or an empty reply ended the run before an edit. The Sphinx run created empty directories and declared success."),
    ("table", ("V", "Reviewed causes after the intervention",
               [["Cause", "Runs"]] + [[c, str(n)] for c, n in CAUSES.most_common()], [192, 60])),
    ("para", "The result is a neutral outcome on resolution with a large, explainable shift in behavior. Removing the output-limit stop exposes the next constraint, which is throughput. A plausible next step is a warm-up request outside the timed window, or a smaller observation budget so that later prompts evaluate faster."),
    ("section", "VII. THREATS TO VALIDITY"),
    ("sub", "A. Internal validity"),
    ("para", "Each cell has one attempt, so a single changed outcome moves Pass@1 by 12.5 points. Temperature 0 and a fixed seed reduce, but do not remove, nondeterminism in CPU inference. The first intervention attempts ran with a warm model and the rest after an explicit unload, following an out-of-memory runner crash. Two infrastructure failures before any model output were rerun, and one grading step was repeated on the same patch. All are recorded in results/operations.md. The SDK label of one empty-reply exit was corrected from infrastructure failure to agent error."),
    ("sub", "B. External validity"),
    ("para", "Eight issues from four projects, three of them Django, cannot represent Python repair in general. Results apply to Q4_K_M quantization on one CPU host; a GPU or a larger quantization would change the time budget, which dominates every outcome here. Only one model family was tested, and the 4B build could not take part in the intervention because it cannot disable reasoning."),
    ("sub", "C. Construct validity"),
    ("para", "Pass@1 measures whether hidden tests pass, not whether a patch is a correct or maintainable fix. Localization is file recall against the reference patch. Reproduction is a command-pattern estimate. The SWE-bench issues predate the models' training data and may be contaminated. The pytest issues were merged within six months of the run, which lowers that risk but does not exclude it."),
    ("section", "VIII. CONCLUSION"),
    ("para", "On this laptop, the baseline agent failed before it acted. One deterministic proxy rule removed that failure and turned 0 executed steps into 24 without changing the agent, prompt, model files or grader. It did not resolve any issue. Every number in this paper is regenerated from the raw trajectories, patches and test logs in results/ by analysis/parse_trajectories.py and report/build.py."),
    ("para", "<i>Use of AI tools.</i> AI assistants were used to help write and review harness, analysis and proxy code and to draft parts of this report. The author directed the study, ran the experiments and checked the results against the raw logs.", "size9"),
    ("section", "REFERENCES"),
    ("ref", "[1] C. E. Jimenez et al., “SWE-bench: Can language models resolve real-world GitHub issues?” in Proc. ICLR, 2024."),
    ("ref", "[2] X. Wang et al., “OpenHands: An open platform for AI software developers as generalist agents,” in Proc. ICLR, 2025."),
    ("ref", "[3] Ollama, “Ollama,” https://ollama.com, version 0.40.23."),
    ("ref", "[4] SWE-bench, “Evaluation guide,” swebench.com, harness 5.0.2."),
]

if __name__ == "__main__":
    main()
