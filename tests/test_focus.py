import codecs
import json
import os

import pytest
from minisweagent.exceptions import FormatError

from lfrx import cli, opencode, report
from lfrx.common import Stop, console
from lfrx.focus import LIMIT, Focus, infer, load_source, safe_source
from lfrx.runner import Run
from lfrx.shell import Shell, find_bash
from lfrx.transport import shell_actions


def block(text, lang="python"):
    return f"```{lang}\n{text}\n```"


@pytest.fixture
def shell(tmp_path):
    (tmp_path / "lib.py").write_bytes(b"value = 0\n")
    return Shell(
        tmp_path,
        find_bash(),
        auto=True,
        # Read with a shell builtin so this UTF-8 fixture is independent of the
        # host grep implementation. The loopback test also exercises grep.
        verify="IFS= read -r first < lib.py || :; [[ $first == *'value = 2'* ]] || { echo TEST_FAILED; exit 1; }",
    )


@pytest.mark.parametrize(
    "task, expected",
    [
        ("Only edit `src/one.py`.", "src/one.py"),
        ("Fix one.py and change only one.py", "one.py"),
        ("change only a.py and b.py", None),
        ("change only a.py and edit only b.py", None),
        ("Inspect src/x.py", None),
        ("Only change .env", None),
        ("edit only 'hello world.js'", None),
        ("Update only src\\App.tsx", "src\\App.tsx"),
    ],
)
def test_scope(task, expected):
    assert infer(task) == expected


def test_repair_current_file_and_metrics(shell, tmp_path):
    prompts = []
    replies = iter([block("value = 1"), block("value = 1"), block("value = 2")])

    def generate(prompt):
        prompts.append(prompt)
        return next(replies)

    run = Run("Change only lib.py", shell, 3)
    run.solve(generate)
    assert run.status == "Verified"
    assert (tmp_path / "lib.py").read_bytes() == b"value = 2\n"
    assert "value = 0" in prompts[0] and "[ASSISTANT]" not in prompts[0]
    assert "value = 1" in prompts[1] and "value = 0" not in prompts[1]
    assert "TEST_FAILED" in prompts[1] and "TEST_FAILED" in prompts[2]
    assert "unchanged" in prompts[2]
    record = run.record()
    assert record["focus"] == "lib.py" and record["mode"] == "focus"
    assert record["input_bytes"] == sum(len(p.encode()) for p in prompts)
    assert record["edits"] == 2 and record["failed_checks"] == 1
    assert record["format_errors"] == 1
    assert [req["outcome"] for req in record["requests"]] == ["accepted", "invalid", "accepted"]
    assert [e["returncode"] for e in record["events"]] == [0, 1, 0, 0]
    assert "Requirements" not in json.dumps(record)
    html = report.html(record)
    assert "EDIT" in html and "Single file" in html and "CHECK" in html


def test_include_baseline(shell, tmp_path):
    (tmp_path / "test_case.py").write_text("assert expected()")
    run = Run("Repair", shell, 1, focus_path="lib.py", baseline=True, references=["test_case.py"])

    def generate(prompt):
        assert "assert expected()" in prompt and "Baseline exit 1" in prompt and "TEST_FAILED" in prompt
        return block("value = 2")

    run.solve(generate)
    assert shell.failures == 0 and shell.verified
    assert [e["returncode"] for e in shell.events] == [1, 0, 0]
    assert "assert expected()" not in json.dumps(run.record())


def test_reject_duplicate_reference(shell):
    with pytest.raises(Stop, match="distinct"):
        Run("repair", shell, 1, focus_path="lib.py", references=["./lib.py"]).solve(
            lambda p: pytest.fail()
        )


def test_syntax_correction_without_edit(shell):
    replies = iter([block("return 2"), block("value = 2")])
    prompts = []

    def generate(prompt):
        prompts.append(prompt)
        return next(replies)

    run = Run("repair", shell, 2, focus_path="lib.py")
    run.solve(generate)
    assert "syntax error" in prompts[1]
    assert run.record()["edits"] == 1


@pytest.mark.parametrize(
    "answer",
    [
        "echo hi",
        block("touch unsafe", "bash"),
        block("x = 1") + "\n" + block("y = 2"),
        block("value = 0"),
        block(" "),
        block("x = '[hidden]'"),
        "```python\nx = 2",
    ],
)
def test_refuses_ambiguous_edits(answer, shell):
    with pytest.raises(FormatError):
        Focus.open(shell.repo, "lib.py", True).parse(answer)
    assert not shell.events


def test_no_shell_fallback(shell):
    run = Run("change only lib.py", shell, 3)
    with pytest.raises(Stop, match="RepeatedFormatError"):
        run.solve(lambda _: block("touch unsafe", "bash"))
    assert not shell.events and not (shell.repo / "unsafe").exists()


def test_general_override(shell):
    shell.verify = "true"
    Run("change only lib.py", shell, 1, focus_path="").solve(
        lambda p: block("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT", "sh")
    )
    assert not shell.focus and shell.verified


@pytest.mark.parametrize(
    "args",
    [
        ["--focus", "lib.py"],
        ["--baseline"],
        ["--include", "a.py"] * 5,
        ["--focus", "lib.py", "--no-focus", "--verify", "true"],
    ],
)
def test_invalid_args(args):
    with pytest.raises(SystemExit):
        cli.main(args)


def test_failure_budget(shell):
    shell.repairs = 0
    run = Run("Change only lib.py", shell, 3)
    with pytest.raises(Stop, match="exhausted"):
        run.solve(lambda p: block("value = 1"))
    assert run.calls == 1 and not shell.verified


@pytest.mark.parametrize(
    "name",
    [
        "../lib.py",
        "/lib.py",
        "Z:lib.py",
        r"\\host\x.py",
        "bad:lib.py",
        r"src\..\x.py",
        "NUL.py",
        "sub./lib.py",
        ".secrets/key.py",
        "node_modules/a.js",
        "data.json",
        "src/a?.py",
    ],
)
def test_reject_unsafe_targets(tmp_path, name):
    with pytest.raises(Stop):
        safe_source(tmp_path, name)


@pytest.mark.parametrize(
    "data",
    [
        b"hi" * LIMIT,
        b"\x00",
        b"a\r\nb\n",
        b"\xff",
        b"secret='1234567890'",
        b"-----BEGIN PRIVATE KEY-----",
    ],
)
def test_bad_file(tmp_path, data):
    f = tmp_path / "data.py"
    f.write_bytes(data)
    with pytest.raises(Stop):
        load_source(f)


def test_symlink(tmp_path, shell):
    source = shell.repo / "lib.py"
    link = tmp_path / "link.py"
    try:
        link.symlink_to(source)
    except OSError:
        pytest.skip("Requires symlink privileges")
    if not link.is_symlink() and not link.exists():
        pytest.skip("This runtime acknowledged the link but created no directory entry")
    with pytest.raises(Stop):
        safe_source(tmp_path, "link.py")


def test_missing_path(tmp_path):
    with pytest.raises(Stop, match="missing"):
        safe_source(tmp_path, "absent.py")


def test_reparse_flag(tmp_path, monkeypatch):
    import stat
    from types import SimpleNamespace

    from lfrx.focus import source_info

    path = tmp_path / "any.py"
    mock = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
    monkeypatch.setattr(type(path), "lstat", lambda p: mock)
    with pytest.raises(Stop, match="junctions"):
        source_info(path)


def test_hardlink(tmp_path, shell):
    source = shell.repo / "lib.py"
    link = tmp_path / "hard.py"
    os.link(source, link)
    with pytest.raises(Stop):
        load_source(link)


@pytest.mark.parametrize("raw", [codecs.BOM_UTF8 + b"value = 0\r\n", b"value = 0", b"value = 0\n"])
def test_encoding_and_mode(shell, raw):
    f = shell.repo / "lib.py"
    f.write_bytes(raw)
    f.chmod(0o755)
    mode = f.stat().st_mode
    Run("fix", shell, 1, focus_path="lib.py").solve(
        lambda p: "Here's a fix\n" + block("value = 2").replace("\n", "\r\n")
    )
    assert f.read_bytes() == raw.replace(b"0", b"2") and f.stat().st_mode == mode


def test_prevent_stale_edit(shell):
    def reply(prompt):
        (shell.repo / "lib.py").write_bytes(b"separate_change = True")
        return block("value = 2")

    with pytest.raises(Stop, match="Source changed"):
        Run("change only lib.py", shell, 1).solve(reply)
    assert (shell.repo / "lib.py").read_bytes() == b"separate_change = True"
    assert not shell.events


def test_prevent_stale_verification(shell):
    shell.verify = "echo mutated > lib.py"
    with pytest.raises(Stop, match="Source changed"):
        Run("change only lib.py", shell, 1).solve(lambda p: block("value = 2"))
    assert not shell.verified


def test_approval_before_share_and_edit(shell, monkeypatch):
    shell.auto = False
    monkeypatch.setattr(console, "input", lambda p: "")
    with pytest.raises(Stop, match="sharing declined"):
        Run("change only lib.py", shell, 1).solve(lambda p: pytest.fail())
    answers = iter(["y", "n"])
    monkeypatch.setattr(console, "input", lambda p: next(answers))
    with pytest.raises(Stop, match="Edit declined"):
        Run("change only lib.py", shell, 1).solve(lambda p: block("value = 2"))
    assert (shell.repo / "lib.py").read_bytes() == b"value = 0\n"


@pytest.mark.parametrize(
    "text",
    [
        block("echo hello", "sh") + "\n" + block("cat x", "bash"),
        block(" # comment", "sh"),
        block("echo test", "python"),
        block("echo hello", "bash") + "\n" + block("x=2"),
    ],
)
def test_shell_safety(text):
    with pytest.raises(FormatError):
        shell_actions(text)


def test_repeat_result_reduced(shell):
    out = shell.execute({"command": "echo hello"})
    assert "hello" in out["output"]
    assert "Same command" in shell.execute({"command": "echo hello"})["output"]


def test_failed_request_metrics(shell):
    def generate(prompt):
        raise opencode.Quota("429")

    run = Run("work", shell, 2)
    with pytest.raises(opencode.Quota):
        run.solve(generate)
    assert run.metrics[0]["outcome"] == "error" and run.calls == 1


def test_local_consent_identifies_both_files(shell, monkeypatch):
    from lfrx.local import MODEL

    (shell.repo / "ref.py").write_text("note = 1")
    shell.auto = False
    prompts = []

    def answer(prompt):
        prompts.append(prompt)
        return "y" if len(prompts) == 1 else "n"

    def generate(prompt):
        pytest.fail("reference sharing declined")

    generate.model = MODEL
    monkeypatch.setattr(console, "input", answer)
    with pytest.raises(Stop, match="sharing declined"):
        Run("change only lib.py", shell, 1, references=["ref.py"]).solve(generate)
    assert len(prompts) == 2
    assert all("local Qwen" in p and "OpenCode" not in p for p in prompts)
