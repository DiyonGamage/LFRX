# DeepSeek V4.1 Flash benchmark evidence

## Published results

[DeepSeek-AI’s original V4.1 Flash model card](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash/blob/314113f8a7dadb388215396ba5fbee2c610a04d6/README.md) compares eight harnesses with maximum reasoning effort. These measurements describe DeepSeek’s setup. **LFRX was not evaluated in that study.**

| Harness | DeepSWE v1.1 resolved | Terminal-Bench 2.1 pass@1 |
| --- | ---: | ---: |
| mini-SWE | **74.2%** | 90.3% |
| DeepSeek Harness Minimal | 72.6% | **90.6%** |
| DeepSeek Harness Standard | 70.5% | 85.8% |
| Claude Code | 69.8% | 88.0% |
| DeepSeek Harness PTC | 67.6% | 85.8% |
| Pi | 66.2% | 86.1% |
| Codex | 65.6% | 84.1% |
| OpenCode | 65.5% | 85.0% |

See [scores and differences](scores.csv), [evaluation settings](sources/scaffold-scores.md) and [source revisions](sources/citations.txt). Download [benchmark.html](benchmark.html) and open it locally to explore the results.

## LFRX vs OpenCode

The [live attempt](results.json) stopped at the first OpenCode request with HTTP 429. **No pair completed, so neither client has a score here.** The [model catalog](catalog.json) advertised the free variant and maximum reasoning. It did not confirm the deployed checkpoint. LFRX uses a custom adapter, a smaller context budget and different action limits.

The [paired runner](../paired/) compares clients on four small Python issues, with two public tests and eight hidden tests per issue. It requires both clients to run on the same provider. The local Qwen results distributed separately are a development diagnostic and cannot be used to estimate DeepSeek performance.
