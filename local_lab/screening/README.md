# Candidate checks for pytest

These are local, unscored checks of four public changes on 18 December 2026. They do not establish a course reservation, a passing agent patch or a benchmark result. The project has not been claimed. Keep these copies of the developer fixes and tests out of any agent sandbox.

## How to read the evidence

Each linked directory contains both repetitions for the specified test module. In the main check, `before-N.txt` uses the parent source with the developer's updated test file. `after-N.txt` uses the merged source with that same test file. In the original-test check the parent source retains its original test file. Inspect the first lines of each log for the snapshot ID and test file hash. Compare node IDs with their status, including parameters, across runs.

| Public change | Original tests | Updated tests on both revisions | New failures that became passes | Existing tests that stayed green | Other cases |
| --- | --- | --- | ---: | ---: | --- |
| [15607](https://github.com/pytest-dev/pytest/pull/15607) | [Original](15607/original_tests/) | [Comparison](15607/with_deps/) | 5 | 200 | None |
| [15476](https://github.com/pytest-dev/pytest/pull/15476) | [Original](15476/original_tests/) | [Comparison](15476/with_deps/) | 2 | 124 | None |
| [15033](https://github.com/pytest-dev/pytest/pull/15033) | [Original](15033/original_tests/) | [Comparison](15033/with_deps/) | 10 | 144 | 6 new passes on both revisions and 1 existing expected failure |
| [14284](https://github.com/pytest-dev/pytest/pull/14284) | [Original](14284/original_tests/) | [Comparison](14284/with_deps/) | 2 | 28 | None |

All 522 node IDs in the four updated modules had the same outcome across repetitions for each revision. Counting the two repetitions as separate tasks would double the sample size. There were 19 new regressions detected and 496 pre-existing passing tests. The remaining seven cases belong to [the doctest module](15033/with_deps/before-1.txt). Look at the names in [the original module](15033/original_tests/before-1.txt) to see why six of the passes cannot count as existing coverage. The expected failure was also present before the change.

## Scope and limits

- The public archives came from `https://codeload.github.com/pytest-dev/pytest/tar.gz/<revision>`. Each retains its upstream license. The first parent of each recorded merge was used for the earlier version. For the two single-parent changes, the source and test blobs matched the PR's final files. In each pair, the comparison under `src/` and `testing/` identified one changed source file and one changed test file.
- Tests ran with Python 3.12.16 in fresh networkless Linux containers with a read-only root filesystem, uid 65534, two CPU cores, 768 MiB of memory and a writable temporary directory. The archives were read-only. No Docker socket or submission directory was mounted.
- The Python dependency versions and base image are in [the environment notes](../ENVIRONMENT.md). The initial `runs/` folders preserve the checks before adding optional packages. The final checks used NumPy 2.3.5, setuptools 80.9.0 for pkg_resources, and mock 5.2.0 from the separate `sw403_screen_math` volume. The corrected runs had no missing-dependency skips.
- Each archive was unpacked into a temporary directory. Local version metadata was generated from the changelog and revision suffix as in [the separate practice example](../practice_inputs/compare_tests.py). The source tree's `src` directory had import priority. Third-party pytest plugin autoloading was disabled. The test command was `python -m pytest -v -ra --tb=short --color=no <changed-test-module>`.
- These checks compare upstream trees directly. They cover the four changed test files only. They do not prove that a separate patch grader works, that an entire repository is free of regressions or that the class registration requirement is satisfied. Two repetitions can miss intermittent failures. The two groups of checks overlapped in time, so their test times should not be used for inference latency.
