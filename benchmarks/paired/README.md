# OpenCode vs LFRX

A small, paired coding benchmark for OpenCode 2.6.7 and LFRX 1.2.3 on DeepSeek V4.1 Flash Free. Each client requests maximum reasoning. Availability and effective reasoning depend on OpenCode.

## Windows

1. Extract the complete LFRX Windows ZIP. Install Git for Windows.
2. Open the benchmark folder next to LFRX.exe. Double-click **Run benchmark.cmd**. If prompted, paste the path of the extracted folder that contains LFRX.exe.
3. Type **RUN** in a disposable, trusted environment. Both clients have automatic approval to execute generated commands as your user. Temporary Git directories keep the tasks separate. They do not sandbox commands.
4. Open **results.html** in the new run folder. Keep **results.json** for comparison. The folder also contains diffs from finished tasks.

The runner uses the bundled Python and OpenCode. No API key or paid model is selected by the runner. It uses the regular OpenCode configuration and its free allowance. If the provider blocks a request, the run stops. Wait for the quota to reset before retrying. Expect up to eight agent runs with multiple model calls each.

## Command line

With Python 3.11+, git, lfrx and OpenCode v2 on PATH, run the following from this directory.

```sh
python bench.py --self-check
python bench.py --quick
python bench.py
```

The first command only checks the buggy starters. Expected counts for (public, hidden) are (1, 1), (0, 2) (1, 2) and (1, 2). The second runs one live pair. The third attempts all four. Use `--task slug` for a single URL task. Use `--lfrx-dir "C:\path\to\LFRX"` to select a Windows bundle. Add `--ecc` to exercise baseline checks and a review on the LFRX arm. The JSON and HTML identify the mode. The `--yes` option skips interactive confirmation.

## Method

| Issue | Behavior under test |
| --- | --- |
| Calendar intervals | Merging, containment, ordering, invalid input and generators |
| Version ordering | Numeric components, prereleases, identifiers and build metadata |
| Inventory events | Duplicate delivery, collision handling, validation and immutability |
| URL slug | Character filtering, normalization, separator handling and Unicode boundaries |

Each run gets a new Git project with identical starter code and two public tests. The issue text and visible test command are the same. OpenCode uses its usual coding agent with `--model opencode/deepseek-v4.1-flash-free#max`. LFRX uses the mini-SWE-agent loop in single-file mode, the same OpenCode model and its normal verification mechanism, with up to 30 model calls and two repairs. OpenCode uses its own internal defaults. Wall time is capped equally at 180 seconds per run. This compares the complete clients under a common time limit. Token and call counts may differ.

The order alternates by task. The grader copies only solution.py to a fresh directory, runs the original public tests and eight additional checks held outside the task project, and requires all ten to pass. The tests check behavior and do not prove asymptotic complexity. A timeout counts as a failure. Diagnostic scores include the last file after a timeout or exhausted repairs. Quota blocks and infrastructure errors exclude the pair. Only paired tasks count toward the headline scores. Elapsed time includes startup and excludes grading.

One run per issue is noisy. Compare the individual patches and repeat before making broad claims about coding performance. The benchmark does not estimate SWE-bench scores.
