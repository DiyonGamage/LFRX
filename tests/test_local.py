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


def test_local_crash_discards_output_and_restarts_once(tmp_path, monkeypatch):
    monkeypatch.setattr(local, "installation", lambda: (tmp_path / "engine", tmp_path / "weights"))
    monkeypatch.setattr(local.os, "cpu_count", lambda: 4)
    binary = tmp_path / "portable" / "engine"
    binary.parent.mkdir()
    binary.touch()
    seen = []

    def run(args, **kwargs):
        seen.append(args[args.index("-t") + 1])
        if len(seen) >= 2:
            assert args[0] == binary
            assert "--no-conversation" in args
            assert "<|im_start|>user" in (tmp_path / "prompt.txt").read_text()
        if len(seen) != 2:
            return SimpleNamespace(returncode=0xC0000374, stdout=b"untrusted partial result")
        return SimpleNamespace(returncode=0, stdout=b"clean answer")

    monkeypatch.setattr(local.subprocess, "run", run)
    with local.server(tmp_path) as generate:
        assert generate("hello") == "clean answer"
        with pytest.raises(Stop, match="exited"):
            generate("second call")
    assert seen == ["2", "1", "1"]
    assert not (tmp_path / "prompt.txt").exists()
