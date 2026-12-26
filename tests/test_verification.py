"""Exercise ECC-inspired checks through mini-SWE-agent, including failure paths."""

import json
from contextlib import nullcontext

import pytest

from lfrx import cli, opencode, report
from lfrx.common import SUBMIT, Stop
from lfrx.focus import Focus
from lfrx.runner import Run
from lfrx.shell import Shell, find_bash


def edit(value):
    return f"```python\nresult = {value}\n```"


def command(cmd):
    return f"```bash\n{cmd}\n```"


@pytest.fixture
def project(tmp_path):
    (tmp_path / "logic.py").write_bytes(b"result = 0\n")
    (tmp_path / "tests.py").write_bytes(b"original_suite = True\n")
    return Shell(
        tmp_path,
        find_bash(),
        auto=True,
        verify=["grep -q 'result = [12]' logic.py", "test -f tests.py"],
    )


def respond(*values):
    prompts = []
    sequence = iter(values)

    def generate(p):
        prompts.append(p)
        return next(sequence)

    return prompts, generate


def test_ordered_checks_and_review_repair(project):
    prompts, generate = respond(edit(1), "REVISE <example> expects 2 for two inputs", edit(2), "ACCEPT")
    run = Run("change only logic.py", project, 4, ecc=True, protect=["tests.py"])
    run.solve(generate)
    rec = run.record()
    assert "Baseline exit 1" in prompts[0] and "original_suite" not in str(prompts)
    assert (
        "Original logic.py" in prompts[1]
        and "result = 1" in prompts[1]
        and "[ASSISTANT]" not in prompts[1]
    )
    assert "expects 2" in prompts[2] and "Review feedback" in prompts[2]
    assert "result = 1" not in prompts[3] and "result = 2" in prompts[3]
    assert rec["status"] == "Verified" and rec["calls"] == 4 and rec["ecc"]
    assert [r["kind"] for r in rec["requests"]] == ["edit", "review", "edit", "review"]
    assert [r.get("review") for r in rec["verification"]] == [None, "revision requested", "accepted"]
    assert [s["status"] for s in rec["verification"][0]["stages"]] == ["failed", "skipped"]
    assert rec["failed_checks"] == 0 and rec["review_rejections"] == 1
    assert "skipped" in report.html(rec) and "<example>" not in report.html(rec)


def test_checks_restart_after_failure(project):
    project.verify = ["test -f logic.py", "grep -q 'result = 2' logic.py", "test -f tests.py"]
    prompts, generate = respond(edit(1), edit(2))
    run = Run("change only logic.py", project, 2)
    run.solve(generate)
    assert "Stage 2/3 failed" in prompts[1]
    assert [c["status"] for c in run.record()["verification"][0]["stages"]] == [
        "passed",
        "failed",
        "skipped",
    ]
    assert [e["returncode"] for e in project.events if e["check"]] == [0, 1, 0, 0, 0]


def test_shell_review_receives_observations(project):
    prompts, gen = respond(command("echo 'result = 2' > logic.py"), command(SUBMIT), "ACCEPT")
    Run("repair project", project, 3, ecc=True).solve(gen)
    assert "Recent commands" in prompts[2] and "result = 2" in prompts[2]
    assert project.verified


@pytest.mark.parametrize(
    "answer",
    ["ok", "ACCEPT\nREVISE", "REVISE", command("touch bad"), "REVISE ```bash", "REVISE " + "a" * 810],
)
def test_review_cannot_execute_commands_or_claim_success(project, answer):
    run = Run("change only logic.py", project, 2, ecc=True)
    with pytest.raises(Stop, match="Incomplete review"):
        run.solve(respond(edit(2), answer)[1])
    assert not project.verified and not (project.repo / "bad").exists()
    assert run.metrics[-1]["outcome"] == "invalid"


def test_review_costs_a_call(project):
    run = Run("change only logic.py", project, 1, ecc=True)
    with pytest.raises(Stop, match="limit"):
        run.solve(respond(edit(1))[1])
    assert run.calls == 1 and not project.verified
    assert project.checks.history[-1]["review"] == "incomplete"


def test_guard_changed_during_review(project):
    def generate(prompt):
        if "ACCEPT" in prompt:
            (project.repo / "tests.py").write_bytes(b"changed = True")
            return "ACCEPT"
        return edit(2)

    with pytest.raises(Stop, match="Protected file"):
        Run("Change only logic.py", project, 2, ecc=True, references=["tests.py"]).solve(generate)
    assert not project.verified


def test_ordinary_command_guard(project):
    with pytest.raises(Stop, match="Protected file"):
        Run("repair", project, 1, protect=["tests.py"]).solve(
            lambda p: command("echo changed > tests.py")
        )
    assert not project.verified


def test_one_budget_for_review_and_test_failures(project):
    project.repairs = 1
    project.verify = ["grep -q 'result = 2' logic.py"]
    run = Run("change only logic.py", project, 4, ecc=True)
    with pytest.raises(Stop, match="exhausted"):
        run.solve(respond(edit(1), edit(2), "REVISE a boundary issue")[1])
    assert project.failures == 1 and project.checks.rejections == 1 and not project.verified


def test_cli_mode(project, monkeypatch):
    dest = project.repo / "report.json"
    prompts, generate = respond(edit(2), "ACCEPT")
    monkeypatch.setattr(opencode, "server", lambda p: nullcontext(generate))
    assert (
        cli.main(
            [
                "fix",
                "--auto",
                "-C",
                str(project.repo),
                "--focus",
                "logic.py",
                "--ecc",
                "--protect",
                "tests.py",
                "--verify",
                project.verify[0],
                "--verify",
                project.verify[1],
                "--report",
                str(dest),
            ]
        )
        == 0
    )
    rec = json.loads(dest.read_text(encoding="utf-8"))
    assert len(prompts) == 2 and rec["verification"][-1]["review"] == "accepted"
    assert rec["protected"] == ["tests.py"]


@pytest.mark.parametrize(
    "args",
    [
        ["--ecc"],
        ["--protect", "file.py"],
        ["--focus", "", "--verify", "true"],
        ["--verify", "true", "--verify", " "],
    ],
)
def test_cli_fail_closed(args):
    with pytest.raises(SystemExit):
        cli.main(args)


def test_standalone_function_retry(project):
    (project.repo / "logic.py").write_bytes(b"def transform(n):\n    return n\n")
    project.verify = ["grep -q 'return 2' logic.py"]
    prompts, gen = respond(
        "```python\ndef transform(n):\n    return 1\n```",
        "```python\ndef transform(n):\n    return 2\n```",
    )
    Run("Fix transform(n). Change only logic.py", project, 2).solve(gen)
    assert "return n" in prompts[0] and "new algorithm" in prompts[1] and "return 1" not in prompts[1]


@pytest.mark.parametrize(
    "raw",
    [
        b"# important\ndef foo(x):\n    return x",
        b"def foo(x):\n    'doc'\n    return x",
        b"from sys import path\ndef foo(x):\n    return path",
        b"@cache\ndef foo(x):\n    return x",
    ],
)
def test_retain_nontrivial_context(project, raw):
    assert Focus(project.repo, "logic.py", raw, "python").interface("fix foo(x)") is None
