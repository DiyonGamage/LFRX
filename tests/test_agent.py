import json
import sys
from contextlib import nullcontext

import pytest
from minisweagent.exceptions import Submitted

from lfrx import cli, opencode, report
from lfrx.common import SUBMIT, Stop, console
from lfrx.runner import Run
from lfrx.shell import Shell, find_bash, run_command
from lfrx.transport import Transport


def action(cmd):
    return f"```mswea_bash_command\n{cmd}\n```"


def responder(*replies):
    sequence = iter(replies)
    prompts = []

    def generate(prompt):
        prompts.append(prompt)
        return next(sequence)

    return generate, prompts


@pytest.fixture
def shell(tmp_path):
    return Shell(tmp_path, find_bash(), auto=True, verify="test -f done")


def test_repairs_before_exit(shell):
    generate, prompts = responder(action(SUBMIT), action("printf fixed > done"), action(SUBMIT))
    run = Run("fix it", shell, 3)
    run.solve(generate)
    assert run.status == "Verified"
    assert (shell.repo / "done").read_text() == "fixed"
    assert run.calls == 3
    assert [event["returncode"] for event in shell.events] == [1, 0, 0]
    assert "Submission declined" in prompts[1]
    assert "printf fixed" in prompts[2]
    assert all(p.startswith("[SYSTEM]") and p.endswith("[ASSISTANT]\n") for p in prompts)


def test_no_check_no_verified_label(shell):
    shell.verify = None
    run = Run("fix it", shell, 1)
    run.solve(lambda p: action(SUBMIT))
    assert run.status == "Submitted without verification"
    assert not shell.verified and not shell.events


def test_failed_check_exhausted(shell):
    shell.repairs = 1
    run = Run("fix it", shell, 4)
    with pytest.raises(Stop, match="exhausted"):
        run.solve(lambda p: action(SUBMIT))
    assert run.calls == 2
    assert not shell.verified
    assert shell.failures == 2


def test_call_cap(shell):
    run = Run("fix it", shell, 2)
    with pytest.raises(Stop, match="LimitsExceeded"):
        run.solve(lambda p: action("true"))
    assert run.calls == 2
    assert len(shell.events) == 2


def test_compaction_consumes_budget(monkeypatch, shell):
    monkeypatch.setattr(Transport, "context_window", 1)
    run = Run("fix it", shell, 3)
    gen, prompts = responder(action("touch done"), "A short summary", action(SUBMIT))
    run.solve(gen)
    assert run.calls == 3 and run.status == "Verified"
    assert "A short summary" in prompts[2]


def test_compaction_cannot_exceed_limit(monkeypatch, shell):
    monkeypatch.setattr(Transport, "context_window", 1)
    run = Run("fix it", shell, 2)
    gen, prompts = responder(action("touch done"), "summary")
    with pytest.raises(Stop, match="limit"):
        run.solve(gen)
    assert len(prompts) == 2
    assert not shell.verified


def test_bad_actions_never_execute(shell):
    run = Run("fix it", shell, 4)
    with pytest.raises(Stop, match="RepeatedFormatError"):
        run.solve(lambda p: action("touch done") + "\n" + action(SUBMIT))
    assert not (shell.repo / "done").exists()
    assert run.calls == 3


def test_format_error_recovery_and_crlf(shell):
    generate, prompts = responder(
        "no command", action("touch done").replace("\n", "\r\n"), action(SUBMIT)
    )
    Run("fix it", shell, 3).solve(generate)
    assert "Format error" in prompts[1]
    assert shell.verified


def test_echo_is_not_submission(shell):
    shell.execute({"command": SUBMIT + " && touch done"})
    assert not shell.verified
    with pytest.raises(Submitted):
        shell.execute({"command": SUBMIT})
    assert shell.verified


@pytest.mark.parametrize("choice", ["", "n", "stop", "anything else"])
def test_default_deny(monkeypatch, shell, choice):
    shell.auto = False
    monkeypatch.setattr(console, "input", lambda _: choice)
    with pytest.raises(Stop):
        shell.execute({"command": "touch done"})
    assert not (shell.repo / "done").exists()


def test_skip(monkeypatch, shell):
    shell.auto = False
    monkeypatch.setattr(console, "input", lambda _: "s")
    assert shell.execute({"command": "touch done"})["returncode"] == 126
    with pytest.raises(Stop):
        shell.execute({"command": SUBMIT})
    assert not shell.verified


def test_environment_no_key(monkeypatch, shell):
    monkeypatch.setenv("API_KEY", "supersecretvalue")
    monkeypatch.setenv("BASH_ENV", "evilexample")
    result = shell.execute({"command": 'test -z "$API_KEY$BASH_ENV" && echo supersecretvalue'})
    assert "supersecretvalue" not in result["output"]
    assert result["returncode"] == 0


def test_timeout(shell):
    result = run_command(shell.bash, shell.repo, "while :; do :; done", 0.5)
    assert result["returncode"] == 124 and "timed out" in result["output"]


def test_bounded_output(shell):
    result = run_command(shell.bash, shell.repo, "printf '%090000dend' 1", 15)
    assert result["returncode"] == 0 and "clipped" in result["output"]
    assert len(result["output"]) < 66000 and result["output"].endswith("end")


def test_no_overwrite_and_html_escape(shell):
    run = Run("</p><script>alert(1)</script>", shell, 2)
    run.solve(responder(action("touch done"), action(SUBMIT))[0])
    dest = shell.repo / "new.html"
    report.write(dest, run.record())
    assert "<script>" not in dest.read_text(encoding="utf-8")
    with pytest.raises(Stop):
        report.validate(dest)
    with pytest.raises(FileExistsError):
        report.write(dest, run.record())


def test_cli_task_file(tmp_path, monkeypatch):
    task = tmp_path / "work.txt"
    task.write_text("repair 你好", encoding="utf-8-sig")
    dest = tmp_path / "run.json"
    generate, prompts = responder(action("touch done"), action(SUBMIT))
    monkeypatch.setattr(opencode, "server", lambda _: nullcontext(generate))
    assert (
        cli.main(
            [
                "--task-file",
                str(task),
                "-C",
                str(tmp_path),
                "--auto",
                "--report",
                str(dest),
                "--verify",
                "test -f done",
            ]
        )
        == 0
    )
    assert "repair 你好" in prompts[0]
    assert json.loads(dest.read_text(encoding="utf-8"))["status"] == "Verified"


def test_cli_quota_preserves_report(tmp_path, monkeypatch):
    dest = tmp_path / "run.json"

    def fail(_):
        raise opencode.Quota("429")

    monkeypatch.setattr(opencode, "server", lambda _: nullcontext(fail))
    assert cli.main(["do work", "-C", str(tmp_path), "--auto", "--report", str(dest)]) == 3
    record = json.loads(dest.read_text(encoding="utf-8"))
    assert record["status"] == "Stopped" and record["calls"] == 1


def test_refuse_piped_approval(monkeypatch, tmp_path):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert cli.main(["work", "-C", str(tmp_path)]) == 1


@pytest.mark.parametrize(
    "argv",
    [
        ["--steps", "0"],
        ["--repairs", "-1"],
        ["--timeout", "0"],
        ["--task-file", "abc", "task"],
        ["--verify", "  "],
    ],
)
def test_invalid_args(argv):
    with pytest.raises(SystemExit) as error:
        cli.main(argv)
    assert error.value.code == 2


def test_worktree(tmp_path, monkeypatch):
    import subprocess

    from lfrx.worktree import create

    repo = tmp_path / "project"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo / "state.txt").write_text("base")
    subprocess.run(["git", "add", "state.txt"], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "init"],
        cwd=repo,
        check=True,
    )
    (repo / "state.txt").write_text("original uncommitted change")
    target = tmp_path / "new checkout"
    with pytest.raises(Stop):
        create(repo, repo / "nested", find_bash())
    generate, prompts = responder(action("printf 'fixed' > state.txt"), action(SUBMIT))
    monkeypatch.setattr(opencode, "server", lambda _: nullcontext(generate))
    assert (
        cli.main(
            [
                "fix it",
                "--repo",
                str(repo),
                "--auto",
                "--worktree",
                str(target),
                "--verify",
                "grep fixed state.txt",
            ]
        )
        == 0
    )
    assert (repo / "state.txt").read_text() == "original uncommitted change"
    assert (target / "state.txt").read_text() == "fixed"
    with pytest.raises(Stop):
        create(repo, target, find_bash())


def test_wizard(monkeypatch, tmp_path):
    answers = iter([str(tmp_path), "test -f done", "make file", "yes", "yes"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(console, "input", lambda _: next(answers))
    generate, _ = responder(action("touch done"), action(SUBMIT))
    monkeypatch.setattr(opencode, "server", lambda _: nullcontext(generate))
    assert cli.main(["--interactive"]) == 0
    assert (tmp_path / "done").is_file()
