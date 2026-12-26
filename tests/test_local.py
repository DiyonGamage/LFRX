import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from lfrx import cli, local, report
from lfrx.common import Stop


def test_local_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("LFRX_GGUF", str(tmp_path / "missing.gguf"))
    with pytest.raises(Stop, match="missing"):
        local.installation()


@pytest.mark.parametrize(
    "body,code,expected",
    [(b"READY [end of text]\r\n", 0, 0), (b"", 0, 1), (b"no", 0, 1), (b"READY", 1, 1)],
)
def test_local_check(monkeypatch, tmp_path, body, code, expected):
    monkeypatch.setattr(cli, "find_bash", lambda: pytest.fail("diagnostics require no Git"))
    monkeypatch.setattr(cli.opencode, "server", lambda _: pytest.fail("network"))
    monkeypatch.setattr(local, "installation", lambda: (tmp_path / "engine", tmp_path / "weights"))
    files = []

    def run(args, **kwargs):
        assert "--offline" in args
        f = args[args.index("-f") + 1]
        files.append(f)
        assert f.read_text() == "Reply with only the word READY."
        return SimpleNamespace(returncode=code, stdout=body)

    monkeypatch.setattr(local.subprocess, "run", run)
    assert cli.main(["--local", "--check"]) == expected
    assert files and not files[0].exists()


def test_local_run_report(tmp_path, monkeypatch):
    import contextlib

    def generate(prompt):
        return "```python\nvalue = 7\n```"

    generate.model = local.MODEL
    monkeypatch.setattr(local, "server", lambda _: contextlib.nullcontext(generate))
    (tmp_path / "example.py").write_text("value = 0")
    path = tmp_path / "details.json"
    assert (
        cli.main(
            [
                "--local",
                "-C",
                str(tmp_path),
                "--auto",
                "--focus",
                "example.py",
                "--verify",
                "grep -q 7 example.py",
                "--report",
                str(path),
                "set value to 7",
            ]
        )
        == 0
    )
    record = json.loads(Path(path).read_text())
    assert record["model"] == local.MODEL
    assert "max requested" not in report.html(record)
