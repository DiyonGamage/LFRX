# ▰▰ LFRX

**Windows coding agent · offline Qwen or free OpenCode models · v1.2.2**

LFRX runs [mini-SWE-agent](https://github.com/SWE-agent/mini-swe-agent) on a real project. Choose **Local AI** to run Qwen2.5 Coder 1.5B on your CPU without an account or API key. **OpenCode Free** prefers DeepSeek V4.1 Flash Free and depends on the provider’s quota. Give LFRX an issue and a command that must pass. When the agent submits, LFRX runs your check. On failure, the agent sees the output and gets another chance within your budget.

**Windows x64** · **MIT** · **Git Bash** · **Portable** · **Per-command approval**

[Windows release](https://github.com/DiyonGamage/LFRX/releases/tag/v1.2.2) · [DeepSeek benchmark evidence](benchmarks/deepseek/) · [Run the paired comparison](benchmarks/paired/)

## Get started on Windows

1. Download the [LFRX Windows x64 ZIP](https://github.com/DiyonGamage/LFRX/releases/download/v1.2.2/LFRX-1.2.2-Windows-x64.zip) (about 1.3 GB including the local model) and extract the **entire folder** to a fresh directory. Keep `runtime` beside `LFRX.exe`. This build is unsigned.
2. Install [Git for Windows](https://git-scm.com/download/win) if needed. In PowerShell, run `winget install --id Git.Git --exact --source winget` and reopen your terminal.
3. Double-click **Start LFRX.cmd**. Press **3** to test local AI. When you see `READY`, press **1** for a local task. Press **2** for hosted AI.
4. Paste the folder of a trusted project, enter the check to run, then describe the change. Alternatively, open PowerShell in the extracted LFRX folder.

```powershell
.\LFRX.exe --local --check
.\LFRX.exe --local --interactive
.\LFRX.exe --doctor
.\LFRX.exe --catalog
.\LFRX.exe --check
.\LFRX.exe -C "C:\src\shop" "Fix the cart rounding bug" --verify "npm test" --report cart.html
```

**Check access before sharing code.** `--local --check` asks the bundled model for a live reply. `--check` does the same through OpenCode and uses free quota. Neither requires Git. `--catalog` checks free pricing and usable context without inference. `--doctor` checks Bash and OpenCode. Bring the tools required by your project, such as Node for `npm test`.

**Local AI** runs the included [Qwen2.5 Coder 1.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF) with llama.cpp on CPU. It starts a fresh process for each turn. Start with small single-file changes and a specific test. A 1.5B model can struggle with multi-step tasks. Results depend on your hardware and task. Give the model time to load.

**OpenCode Free** is the command-line default. It prefers DeepSeek with maximum reasoning. If that setting disappears, automatic selection uses the model default. If DeepSeek is unavailable, automatic selection can use another enabled zero-priced OpenCode chat model. The terminal and reports show the selected model. Pin a particular model with `--model ID` from `--catalog`. For example, `--model deepseek-v4.1-flash-free` also requires max reasoning. A rate limit stops the run. Use `--local` to start a new task without the service.

**Commands run as your Windows user.** Review every proposed command and any scripts it calls. Type `y` to run, `s` to skip an ordinary command, or press Enter to stop. Hosted inference sends the issue, selected source, verification commands and command output to OpenCode. Local inference runs on your machine. Approved commands can access the network in either mode. Read [SECURITY.md](SECURITY.md) before using private code.

## Fix one file with ECC review

```powershell
.\LFRX.exe -C "C:\src\shop" "Fix tax rounding at half cents" --focus src/tax.py --include tests/test_tax.py --verify "python -m pytest tests/test_tax.py -q" --verify "python -m pytest -q" --ecc --report tax.html
```

LFRX asks before sharing the selected files. The agent receives the issue and source, then proposes a replacement for the target. Inspect the diff before applying it. Python replacements receive a syntax check. Files are written atomically with their original BOM, line endings and final newline convention. LFRX rechecks the target before writing and after verification. An interrupted or unsuccessful run may leave a proposed edit in place.

**`--ecc`** adds a baseline check and a fresh review, inspired by [ECC](https://github.com/affaan-m/ECC). LFRX runs your checks in order. If one fails, it skips dependent checks and sends the failure back. After they all pass, a separate call to the same model looks for a concrete counterexample. A revision request returns to mini-SWE-agent and costs one repair. Every new submission starts at the first check. The reviewer can return feedback only. It shares the model-call budget. In general Bash mode it sees recent approved activity, which may cover only part of the diff. Check the actual diff yourself.

**When single-file mode starts** · Use `--focus` for an existing project-relative file, or specify one source path with explicit wording such as “change only src/tax.py” and supply `--verify`. Use `--no-focus` for repository-wide shell work. Direct editing accepts supported source files up to 24,000 bytes with consistent LF or CRLF and UTF-8 encoding. Hidden files, links and suspected secrets are rejected. A failed focused task never falls back to unrestricted shell actions. Tests can still run generated code with your permissions.

## Work on a separate checkout

```powershell
.\LFRX.exe -C "C:\src\app" --worktree "C:\src\app-fix" --task-file issue.md --verify "python -m pytest -q" --steps 24 --report run.json
git -C "C:\src\app-fix" status --short
git -C "C:\src\app-fix" diff
```

Use a new sibling directory. Git starts the worktree at committed HEAD with a detached checkout. Uncommitted files and installed dependencies stay in the original project. The new folder remains available for review even after a failed run. Use `git switch -c my-fix` inside the new folder if you want to keep working on a branch. Worktrees share Git metadata and provide no security isolation.

## Controls

| Option | Effect |
| --- | --- |
| `-C`, `--repo DIR` | Start each Bash command in this folder. Defaults to your current directory. |
| `--local` | Run Qwen locally. No hosted inference, free quota or API key needed. |
| `--model ID` | Use exactly this zero-priced OpenCode model. See `--catalog`. |
| `--interactive` | Prompt for the folder, check and task. |
| `--task-file FILE` | Read the problem description from UTF-8 text. |
| `--worktree DIR` | Create a separate checkout from the repository root. |
| `--focus PATH`, `--no-focus` | Limit model-generated edits to one source file, or force general Bash mode. |
| `--include PATH` | Share a source or test file and check that it stays unchanged. Repeat up to four times. |
| `--protect PATH` | Check a local file for changes without automatically including its contents in the prompt. |
| `--verify COMMAND` | Require exit zero. Repeat for ordered checks. Commands use Bash even from PowerShell. |
| `--baseline` | Check the starting state and include a bounded excerpt before the first model call. |
| `--ecc` | Add the baseline and fresh post-check review. Requires verification. |
| `--repairs N` | Share N further attempts across failed submissions and review findings. Defaults to 2. |
| `--steps N` | Cap calls per task, including format corrections, reviews and summaries. Defaults to 30. |
| `--timeout N` | Limit each shell command to N seconds. Defaults to 120. |
| `--report FILE` | Write a new HTML report or JSON log. Review for private data before sharing. |
| `--auto` | Automatically share selected files, apply edits and execute commands. Use only in trusted, isolated environments. |

A **Verified** run means the requested command exited successfully. A run without a check is labeled **Submitted without verification**. Review the changes and the tests either way. Exit codes are 0 for a completed submission or diagnostic, 1 for a stopped or failed run, 2 for invalid arguments, 3 for provider limits and 130 for an interruption.

## How the harness works

1. The upstream mini-SWE-agent 3.1.0 `DefaultAgent` owns iteration, message history, context management and action dispatch. LFRX supplies templates, a model adapter, file and shell actions, and verification.
2. In hosted mode LFRX starts OpenCode 2.6.7 in a temporary directory on authenticated loopback and verifies zero input, output and cache rates. Local mode invokes llama-completion with offline mode enabled and a temporary prompt file.
3. Hosted turns go through `/api/experimental/generate/text`. This endpoint accepts one prompt string. General mode serializes the messages in order and uses mini’s single command parser. Focused mode sends current source and the most recent diagnostic, dropping stale versions. A small, explicitly named standalone Python function may get a retry based on its original signature. No OpenCode coding session, repository tools or second agent loop is started.
4. Git Bash executes commands after approval. LFRX runs the verification command on submission and sends failures back into the same loop. A model call cap bounds repairs and summaries.

The endpoint is experimental. It exposes text, with no native tool calls or exact token accounting. Context usage is estimated. Provider limits, model availability and actual reasoning behavior depend on OpenCode. Performance can differ from native tool calling. LFRX makes no claim of a specific SWE-bench score.

## Common issues

* **429** means free usage is limited. Choose option 1 for local AI or wait for the provider’s reset. LFRX stops without switching to a paid model or another account.
* **Missing model, price or max variant** means the catalog did not satisfy the checks. Check availability in OpenCode. A free allowance per computer is never assumed.
* **Git Bash missing** means Git needs installing or discovery failed. Set `$env:LFRX_BASH = 'C:\Program Files\Git\usr\bin\bash.exe'` in PowerShell if needed.
* **Command unavailable** means the tool must be accessible from Git Bash. Open the project environment first, then run LFRX from that terminal. Shell profile scripts are disabled and each command starts fresh.
* **Report already exists** means a new name is needed. LFRX never overwrites a previous report.

## Compare against OpenCode

The [published harness comparison](benchmarks/deepseek/) covers the original DeepSeek V4.1 Flash release. The live LFRX comparison was quota-blocked before any pair finished. LFRX has no measured DeepSeek score yet.

In the Windows bundle, open `benchmark` and read its README. From a disposable VM you can run `Run benchmark.cmd` to compare the normal OpenCode client with LFRX on four small Python issues. Both clients execute generated code automatically. A live comparison uses free quota. The source equivalent is `benchmarks/paired/bench.py`. Use `--self-check` to grade starters offline or `--task ranges --ecc` to benchmark one reviewed issue. The separate score report includes hidden tests. A green project check can still fail hidden tests.

## Build and test from source

Use [uv](https://docs.astral.sh/uv/) and Python 3.11 or later. For local source runs, set `LFRX_LLAMA` and `LFRX_GGUF` to absolute paths to a trusted llama-completion executable (b13689) and the matching Qwen GGUF. The Windows bundle includes both. Hosted source runs require OpenCode v2 on PATH. For example, install the pinned CLI with `npm install -g @opencode/cli@2.6.7`.

```sh
uv sync --locked --python 3.12
uv run lfrx --doctor
uv run pytest -q
uv run python tests/loopback.py
uv run python tools/compare.py
uv build
```

The integration check uses an actual OpenCode process and a local controlled provider. The comparison uses fixed responses and real shell commands. Neither measures live model intelligence. See [the design and validation notes](docs/RELEASE-1.1.md).

To build the portable Windows x64 archive, put Zig 0.14.1 and uv on PATH and run `uv run python windows/build.py` from the source root. Use an empty output directory or pass `--out DIR`. The builder verifies CPython, OpenCode, llama.cpp, the Qwen weights and the pinned Windows wheels. It installs dependencies for the specific agent code path LFRX uses. The source installation includes mini's full declared dependencies.

## License

LFRX is MIT-licensed. Local inference uses llama.cpp (MIT), LLVM OpenMP and Qwen2.5 Coder (Apache 2.0). The distribution includes their licenses under `runtime/local`. The bundle preserves the upstream licenses for CPython, OpenCode, mini-SWE-agent and packaged dependencies. OpenCode's service terms apply separately. LFRX is an independent project.
