# LFRX 1.0.0 validation

## Scope

The release targets Windows x64 with Git for Windows. The test host was Linux. Wine ran the Windows CPython interpreter, the x64 launcher, the Windows OpenCode executable and the Bash shell distributed with MinGit. Wine produced a Cygwin FAST_CWD compatibility warning during Bash startup. The shell executed the requested commands. A native Windows CI job is included in `.github/workflows/ci.yml`. This report does not include a native Windows runner result.

| Check | Result | What the check covers |
| --- | --- | --- |
| Linux unit and integration suite | 57 passed | Approval, command execution, output bounds, timeout, context compaction, budget, price checks, rate limits, worktrees and reports |
| Windows runtime suite under Wine | 57 passed | Same tests against the Windows interpreter and Git shell |
| Local inference through real OpenCode 2.6.7 | Passed on both platforms | The only inference backend was a controlled local HTTP server |
| OpenCode catalog | Passed on Linux | Enabled DeepSeek V4.1 Flash Free, zero input/output/cache rates and `max` mapped to maximum effort |
| Live free inference | Blocked by HTTP 429 | The provider reported a free usage limit. No live DeepSeek coding score is available. |

The loopback test starts a real OpenCode process, supplies a temporary local inference provider and checks the messages it receives. There are three requests. Each carries one serialized mini-SWE-agent prompt and no OpenCode tools. The first submission fails a real file-content check, a shell command changes the file and the next submission passes. The test substitutes the provider and bypasses the live catalog restriction inside the test process. Separate tests cover the actual free-model reference, price checks and `max` request.

## What changed compared with the earlier client

The earlier client ran a check after submission and ended. LFRX can return a failing check to mini-SWE-agent for another attempt. Four deterministic cases exercise this difference. They share the same starting file, test command and ordered responses. A client that stops early never consumes the remaining responses. Each run permits up to four responses.

| Scripted case | Patchcast 0.1.0 | LFRX with 0 repairs | LFRX with 2 repairs |
| --- | --- | --- | --- |
| Correct first attempt | Pass | Pass | Pass |
| One early submission | Fail | Fail | Pass |
| Two early submissions | Fail | Fail | Pass |
| No corrective edit | Fail | Fail | Fail |
| **Checks passed** | **1/4** | **1/4** | **3/4** |
| **Responses consumed** | **5** | **5** | **12** |

These cases deliberately exercise early submission. Two sequences supply a corrective edit once the agent is allowed to continue. The results demonstrate recovery behavior and the extra calls it costs. They cannot estimate how often DeepSeek would choose the right edit, infer a pass-rate advantage on arbitrary projects, or establish 99% parity with another harness.

## Reproduce

From a source checkout with uv and OpenCode v2 on PATH, run the following commands.

```sh
uv sync --locked --python 3.12
uv run pytest -q
uv run python tests/loopback.py
uv run python tools/compare.py
uv run ruff check src tests tools windows
uv run ruff format --check src tests tools windows
```

The comparison reproduces both LFRX modes by default. If Patchcast 0.1.0 is also installed in the environment, add `--with-patchcast` to exercise that client directly. The Windows CI job builds a fresh ZIP, extracts it to a folder with spaces, runs the launcher and executes the loopback test with the bundled interpreter.

## Measuring coding performance

For a live comparison, preselect real issues and hidden acceptance tests. Start each harness from identical clean commits, match model revision, provider, requested reasoning, time and call budgets, alternate run order and repeat each task. Evaluate patches against the same untouched external tests. Report pass rate, quota interruptions, median time, calls and uncertainty separately. A verification command inside a mutable repository alone cannot establish correctness.
