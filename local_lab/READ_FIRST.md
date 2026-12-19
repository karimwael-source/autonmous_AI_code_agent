# SW403 local practice and verification

This directory is outside the submission project. Keep it out of the submission. These exercises were prepared with Codex for learning and troubleshooting. Write your implementation, analysis and paper yourself and disclose the AI tools you used. The course brief covers individual authorship and disclosure on pages 7–8.

See [local diagnostics and commands](ENVIRONMENT.md) for the isolated SDK and test environments.

## What to check first

1. Open the [assignment page](https://moodle.zewailcity.edu.eg/mod/assign/view.php?id=28726) and check the existing submission and course sheet. The deadline notice says 18 December 2026 at 23:59. A submission receipt does not identify the uploaded contents.
2. Check availability and make your own claim before freezing the live track. No reservation was made. The candidate links below are for screening only.
3. Decide which benchmark split you will use before looking at model outcomes. Verify the numeric student ID with your own university record. Keep that ID local.
4. Run one disposable exercise, inspect the data and explain why a tool response alone does not prove a correct patch.
5. Use the read-only check on your work. It checks the file layout and some consistency rules. It cannot decide whether a repair works.

## Screening a candidate project

[pytest-dev/pytest](https://github.com/pytest-dev/pytest) had 14,908 stars at the API check on 18 December 2026. The [local screening logs](screening/README.md) show reproducible regressions for these four candidates in the changed test modules. Claim availability and original issue edit history remain unverified. Check the six-month window again if you change the evaluation date. Keep these archives and logs away from any solver.

| Problem to inspect | Public change | Merged (UTC) | Test file to inspect |
| --- | --- | --- | --- |
| [Large integer comparisons](https://github.com/pytest-dev/pytest/issues/15605) | [15607](https://github.com/pytest-dev/pytest/pull/15607) | 2026-12-15 | `testing/python/approx.py` |
| [Assertions in enum bodies](https://github.com/pytest-dev/pytest/issues/9582) | [15476](https://github.com/pytest-dev/pytest/pull/15476) | 2026-11-29 | `testing/test_assertrewrite.py` |
| [Doctest flags](https://github.com/pytest-dev/pytest/issues/9924) | [15033](https://github.com/pytest-dev/pytest/pull/15033) | 2026-09-23 | `testing/test_doctest.py` |
| [Nested log filtering](https://github.com/pytest-dev/pytest/issues/14189) | [14284](https://github.com/pytest-dev/pytest/pull/14284) | 2026-08-26 | `testing/logging/test_fixture.py` |

For 15607 and 14284, the merge has two parents and includes the PR head. For 15476 and 15033 the recorded change has one parent. The source and test edits matched the PR edits for those two changes. Differences in AUTHORS are a good reason to compare files by purpose. A single parent alone cannot distinguish a squash from the last change of a rebase.

## Sampling exercise

The [SWE-bench Lite test split](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Lite/tree/6ec7bb89b9342f664a54a6e0a6ea6501d3437cc2/data) contained 300 unique IDs and 12 columns with no nulls. The downloaded test Parquet file hashed to `7a21f37b8bc179c7db5beeb14e88ac538ba283455c776e6b2535bbfb6e3551b4` (SHA-256). The upstream repositories have their own licenses.

For your own implementation, compare two independent samplings after sorting the unique identifiers. Check for differences between an integer seed and a string seed. A feasibility check with the numeric ID from the course correspondence produced the same four IDs twice in Python 3.13. The order was `django__django-10924`, `sphinx-doc__sphinx-8273`, `django__django-11039`, `django__django-15347`. The four Docker Hub tag lookups succeeded. No benchmark image or official evaluator was run. If you choose Verified, this check does not apply.

Only the identifier, repository, buggy revision and issue statement belong in a benchmark solver input. Review what happens if a mount exposes test names, expected patches, hints, the developer's answer or another attempt. See the [evaluation guide](https://www.swebench.com/SWE-bench/guides/evaluation/) for official scoring.

## Reading a regression test

The separate practice example [pytest PR 14910](https://github.com/pytest-dev/pytest/pull/14910) is deliberately outside the four candidates. The two archives under `practice_inputs/` came from the public codeload service at the revisions in their filenames. Leave the upstream license with each archive. The runner checks both archive hashes and copies the exact same fixed test file into each isolated source copy. It generates local version metadata using the release listed in the changelog and a revision suffix. This exercise only compares one test file.

- The first setup attempt failed before collection because the archives omit the generated version module. `exercise01.log` captured standard output only. This is an infrastructure failure.
- Inspect `exercise02.log` and locate each `REVISION` marker. Both parent runs show 35 passes, 3 failures, 2 skips and 3 teardown errors. Both fixed runs show 38 passes and 2 skips.
- Compare the three failing node IDs with the three teardown errors. Why would counting six bugs overstate the result? Why should a skipped test stay outside the passing set?
- Check that a process exit code of 1 alone would not distinguish the setup failure from the real failures.

## Check your own work

From PowerShell in this directory, use the following commands.

```powershell
python -B -m unittest -v test_review
python -B review.py '..\autonmous_AI_code_agent'
```

The checker supports lists or an object with an `instances` or `issues` array. It expects model / issue directories, `candidate.patch`, `eval.json`, `test.log` and a trajectory or events file in JSON or JSONL. Adjust the check if your own naming differs. A nonzero exit status lists items to review. An empty patch is valid evidence. This tool never imports project code, scores an attempt, records a claim, contacts a service or edits project files.

## Questions for your own experiments

Use these prompts as a lab notebook. Answer them from your actual runs, in your own words.

1. **Isolation.** Which files and network routes can the solver reach? Can a reproduction script recover any hidden answers? Where is the grader allowed to read them? Show a negative test for each boundary.
2. **Controls.** What happens to an empty patch and the developer fix for each issue? If a grader stops working, how can you grade the unchanged candidate again without giving the model another attempt?
3. **Counting.** Which events are executed tool actions? Match actions to observations by call ID. Can one response contain several actions? Is usage counted twice if it appears in two event types? Keep missing counts unknown. Record how you handle stalls, caps, errors and the denominator for each reported mean.
4. **Failure evidence.** Pick one failed run. Find the earliest observable departure from a viable repair. Write down the event index and the exact symptom. What competing explanation did you rule out? A timeout alone does not establish an edit loop.
5. **Intervention.** Tally reviewed causes before selecting one mitigation. Which recorded event should activate it? What negative control should pass through unchanged? Can you reproduce both behaviors with the same input and a single switch?
6. **Matched comparisons.** Pair all eight issues by model digest, prompt, base revision, grader and settings. Which pairs improved, regressed or stayed unchanged? How many times did the intervention actually fire? With eight complete pairs, one outcome changes the rate by 12.5 percentage points.
7. **Writing.** Draw the data flow from your actual system. Connect every number to a raw file. Explain what one attempt per issue, three Django tasks in a possible sample, model quantization, contamination and test coverage imply. State the scope of AI assistance and your own contributions. Follow the instructor's IEEE requirement and the four-to-six page limit.
