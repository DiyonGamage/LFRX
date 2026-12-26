# Contributing to LFRX

Keep the model transport stateless and the upstream mini-SWE-agent loop intact. Make changes in a branch and add a regression test for the behavior being changed. Use `uv sync --locked --python 3.12` for local setup. See [validation](docs/VALIDATION.md) for the test commands.

Changes to the Windows runtime should include the matching version and wheel hashes in `windows/requirements.txt`. Rebuild into an empty directory with Zig 0.14.1, extract the ZIP and run `LFRX.exe --doctor` before testing a clean project. Include Windows version, Git version and relevant sanitized output in bug reports.

Do not commit user reports, prompts, model responses, private repositories or credentials. See [security guidance](SECURITY.md).
