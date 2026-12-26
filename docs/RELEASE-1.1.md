# LFRX 1.1 · Design and validation

## What is running

LFRX runs mini-SWE-agent 3.1.0 with a model adapter and an environment for shell commands or single-file edits. OpenCode 2.6.7 supplies generation. Inference runs through an authenticated local server outside the working tree. The client does not create an OpenCode coding session. Your task, selected source and relevant output leave your computer for inference.

| Source | Engineering decision |
| --- | --- |
| [OpenCode API](https://opencode.ai/docs/build/api) and the 2.6.7 local API schema | Send only `model` and `prompt` to `/api/experimental/generate/text`. Every new request carries the relevant context. Check the catalog before generating. |
| [DeepSeek thinking mode](https://api-docs.deepseek.com/guides/thinking_mode/) | Require the catalog's `max` variant to declare `reasoningEffort=max`. The OpenCode text response cannot attest to the actual reasoning used. |
| [DeepSeek context caching](https://api-docs.deepseek.com/guides/kv_cache/) | Keep the task and instructions stable at the beginning of focused requests. No cache hit or token saving is assumed. |
| [mini-SWE-agent control flow](https://mini-swe-agent.com/latest/advanced/control_flow/) | Keep `DefaultAgent` in charge of actions and observations. Count malformed replies, review and compaction against the overall request limit. |
| [ECC verification loop](https://github.com/affaan-m/ECC/tree/main/skills/verification-loop) and [test-driven workflow](https://github.com/affaan-m/ECC/tree/main/skills/tdd-workflow) | Baseline, ordered checks, stop on failure, repeat from the start after edits, explicit pass/fail/skip evidence and review. |
| [ECC evaluation harness](https://github.com/affaan-m/ECC/tree/main/skills/eval-harness) and [strategic compaction](https://github.com/affaan-m/ECC/tree/main/skills/strategic-compact) | Grade behavior using external tests, record regressions separately and avoid carrying obsolete source versions into focused prompts. |

The catalog inspected for this release listed `opencode/deepseek-v4.1-flash-free`, zero input, output and cache rates, a 200,000-token context and a 32,000-token output ceiling. With an additional margin, the adapter uses up to 160,000 estimated tokens. It derives the budget from the route at runtime. The single-string endpoint exposes neither native tools nor authoritative token counts. Request metrics are UTF-8 text bytes. These are distinct from provider billing or timing estimates.

## ECC-inspired workflow

The implementation is original Python inspired by [Affaan Mustafa's ECC](https://github.com/affaan-m/ECC), MIT licensed. Upstream revision observed during research was `88e768f5966094ce7ee163d205ce61c0a566ae31`. See [ECC's license](ECC-LICENSE.txt). There is no dependency on an ECC installation, hook runner, Node service or a separate agent. LFRX never executes commands from a downloaded skill file.

`--ecc` runs a baseline, then asks for a fresh review after every successful check chain. The reviewer uses the same model in a new prompt with selected evidence. It can accept or request a revision with a short finding. A malformed review or exhausted budget stops the run. Review has no execution channel. A reviewer can still be wrong or influenced by the supplied material. It should supplement external tests.

A focused edit shows a diff, checks that the file still matches the last read, uses a temporary file in the same directory and verifies the resulting bytes. An explicitly named, undecorated Python function under 2,001 bytes with no other top-level statements, comments or docstring can receive a retry from its original signature after a failed edit or repeated unchanged replies. Use `--no-focus` when full repository investigation is important. General mode can execute Bash and accepts a single unambiguous `mswea_bash_command`, `bash` or `sh` block.

## Validation and reproduction

The suite includes controlled checks of the review, retry budget, command isolation, order of verification, stale source detection, encoding, model selection and refusal of rate-limited requests. `tests/loopback.py` starts a real OpenCode process against a controlled local provider. It checks six one-message requests, no OpenCode tools, shell repair, focused repair, sequential checks and acceptance in a separate review call.

```sh
uv sync --locked --python 3.12
uv run pytest -q
uv run python tests/loopback.py
uv run python tools/compare.py
uv run python benchmarks/paired/bench.py --self-check
uv run lfrx --catalog
```

The four-issue comparison requires a completed client run and ten passing tests per issue. A baseline test can already pass on the starter. See `benchmarks/paired/README.md` in source or `benchmark/README.md` in the portable package. The live free endpoint returned HTTP 429 during the hosted comparison. Local model and fixture tests cannot establish a DeepSeek performance gain, a SWE-bench score or parity with another agent.

The portable build is unsigned. The included GitHub Actions workflow targets native Windows and Linux. A local Wine test is a compatibility check. Review and sign releases under your own distribution policy.
