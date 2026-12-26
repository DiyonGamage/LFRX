"""LFRX command line."""

import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests

from . import __version__, local, opencode, report, worktree
from .common import DIM, MINT, ORANGE, Stop, console, heading, scrub
from .runner import Run
from .shell import Shell, find_bash, run_command


def source_path(value):
    if not value.strip():
        raise argparse.ArgumentTypeError("supply a project-relative source path")
    return value


def parser():
    app = argparse.ArgumentParser(
        prog="lfrx",
        description="Run mini-SWE-agent on a repository with free OpenCode models or offline Qwen.",
    )
    provider = app.add_mutually_exclusive_group()
    provider.add_argument(
        "--local", action="store_true", help="use bundled Qwen on CPU without a cloud account"
    )
    provider.add_argument(
        "--model", type=source_path, metavar="ID", help="pin a free OpenCode model from --catalog"
    )
    app.add_argument("task", nargs="?", help="issue or change request")
    app.add_argument(
        "-C",
        "--repo",
        type=Path,
        default=Path.cwd(),
        help="working directory (default current folder)",
    )
    mode = app.add_mutually_exclusive_group()
    mode.add_argument(
        "--focus",
        type=source_path,
        metavar="PATH",
        help="edit just this source file and verify each patch",
    )
    mode.add_argument(
        "--no-focus",
        dest="focus",
        action="store_const",
        const="",
        help="use the general Bash agent even for single-file instructions",
    )
    app.add_argument(
        "--include",
        dest="references",
        action="append",
        default=[],
        metavar="PATH",
        help="share a related source or test file as context (up to four)",
    )
    app.add_argument(
        "--baseline",
        action="store_true",
        help="run --verify once before asking the model",
    )
    app.add_argument(
        "--ecc",
        action="store_true",
        help="run a baseline and request a fresh review after ordered checks pass",
    )
    app.add_argument(
        "--protect",
        action="append",
        default=[],
        metavar="PATH",
        help="stop if a selected source or test file changes",
    )
    group = app.add_mutually_exclusive_group()
    group.add_argument(
        "--interactive",
        action="store_true",
        help="prompt for a repository, check and task",
    )
    app.add_argument(
        "--worktree",
        type=Path,
        metavar="DIR",
        help="edit a separate Git checkout of HEAD",
    )
    group.add_argument("--task-file", type=Path, help="read a UTF-8 task from a file")
    group.add_argument(
        "--doctor",
        action="store_true",
        help="test local dependencies without model inference",
    )
    group.add_argument(
        "--catalog",
        action="store_true",
        help="inspect pricing, max reasoning and context without inference",
    )
    group.add_argument("--check", action="store_true", help="make one live request to the free model")
    app.add_argument(
        "--verify",
        action="append",
        metavar="COMMAND",
        help="require this Bash command to pass. Repeat for ordered checks",
    )
    app.add_argument(
        "--repairs",
        type=int,
        default=2,
        help="additional chances after verification fails (default 2)",
    )
    app.add_argument(
        "--steps",
        type=int,
        default=30,
        help="maximum model calls including summaries (default 30)",
    )
    app.add_argument(
        "--timeout",
        type=int,
        default=120,
        help="seconds per shell command (default 120)",
    )
    app.add_argument("--report", type=Path, help="write a new .html or .json report")
    app.add_argument(
        "--auto",
        action="store_true",
        help="approve source sharing, edits and commands automatically (trusted environments only)",
    )
    app.add_argument("-V", "--version", action="version", version=f"LFRX {__version__}")
    return app


def diagnose(bash, root):
    result = run_command(bash, root, 'printf "Bash %s" "$BASH_VERSION"', 15)
    if result["returncode"] or "Bash " not in result["output"] or result["output"].endswith("Bash "):
        raise Stop("Bash failed the local shell check. Check your Git for Windows installation.")
    console.print("  ✓  " + result["output"].splitlines()[-1], style=MINT)
    console.print("  ✓  " + opencode.check_version(opencode.find_opencode(), root), style=MINT)
    console.print("  ✓  mini-SWE-agent ready   ·   use --check to test free access", style=MINT)


def connect(args, root):
    if args.local:
        return local.server(root)
    if args.model:
        return opencode.server(root, args.model)
    return opencode.server(root)


def execute(args, root):
    repo = args.repo.resolve()
    if not repo.is_dir():
        raise Stop("Repository directory does not exist.")
    heading(
        f"v{__version__}     mini-SWE-agent",
        "Local Qwen2.5 Coder 1.5B   /   CPU   /   offline inference"
        if args.local
        else "OpenCode   /   free models only   /   " + scrub(args.model or "DeepSeek preferred"),
    )
    if args.doctor:
        diagnose(find_bash(), root)
        return 0
    if args.catalog:
        with opencode.private_server(root) as (http, base):
            for name, item in opencode.free_models(http, base, args.model).items():
                _, ref = opencode.select({name: item})
                variant = ref.get("variant", "default")
                console.print(
                    f"  {name}   ·   zero rates   ·   {variant}   ·   budget {opencode.budget(item):,}",
                    style=MINT,
                )
            console.print("  Inference skipped. Use --check to test access.", style=DIM)
        return 0
    if args.check:
        with connect(args, root) as generate:
            answer = generate("Reply with only the word READY.")
            if answer.strip().strip(".!").upper() != "READY":
                raise Stop("Model responded but did not return READY. Check failed.")
            console.print("  ✓  Live response received   ·   READY", style=MINT)
        return 0
    bash = find_bash()
    if args.interactive:
        if not sys.stdin.isatty():
            raise Stop("Interactive mode requires a terminal.")
        path = console.input("  Project folder (paste or drag here)  ").strip().strip('"')
        if not path:
            raise Stop("No project selected.")
        repo = Path(path).expanduser().resolve()
        if not repo.is_dir():
            raise Stop("Project folder does not exist.")
        if args.verify is None:
            value = console.input("  Verify with (Enter to skip)  ").strip()
            args.verify = [value] if value else None
        console.print()
    if args.report:
        report.validate(args.report)
    if args.worktree:
        console.print("  New checkout of HEAD    " + scrub(args.worktree.absolute()), style=ORANGE)
        console.print("  Local uncommitted changes will stay in the original folder.", style=DIM)
    console.print("  Folder    " + scrub(repo))
    for cmd in args.verify or ["None selected"]:
        console.print("  Check     " + scrub(cmd))
    console.print(
        "  Approval  " + ("AUTOMATIC" if args.auto else "Each action") + "\n",
        style=ORANGE if args.auto else DIM,
    )
    console.print(
        "  Inference runs locally. Approved commands can still access the network."
        if args.local
        else "  Commands run here. OpenCode receives the task, selected source and command output.",
        style=DIM,
    )
    if not args.auto and not sys.stdin.isatty():
        raise Stop("Command approval requires a terminal. Use --auto only in a trusted environment.")
    task = args.task_file.read_text(encoding="utf-8-sig") if args.task_file else args.task
    if task is None:
        if not sys.stdin.isatty():
            raise Stop("Supply a task or --task-file.")
        task = console.input("\n  What should LFRX change?  ")
    if not task.strip():
        raise Stop("Empty task.")
    shell = Shell(
        repo,
        bash,
        auto=args.auto,
        verify=args.verify,
        timeout=args.timeout,
        repairs=args.repairs,
    )
    run = Run(
        task.strip(),
        shell,
        args.steps,
        focus_path=args.focus,
        baseline=args.baseline,
        references=args.references,
        ecc=args.ecc,
        protect=args.protect,
    )
    try:
        with connect(args, root) as generate:
            if args.worktree:
                shell.repo = worktree.create(repo, args.worktree, bash)
                console.print("  Working in " + scrub(shell.repo), style=MINT)
            run.solve(generate)
    except BaseException as error:
        run.detail = "Interrupted" if isinstance(error, KeyboardInterrupt) else scrub(error)
        raise
    finally:
        run.seconds = time.monotonic() - run.started
        console.print(
            f"\n  {run.status}   ·   {run.calls} calls   ·   {run.seconds:.1f}s",
            style=MINT if shell.verified else ORANGE,
        )
        if shell.repo != repo:
            console.print("  Review changes in " + scrub(shell.repo))
        if args.report:
            report.write(args.report, run.record())
            console.print("  Report    " + scrub(args.report.absolute()), style=DIM)
    return 0


def main(argv=None):
    app = parser()
    args = app.parse_args(argv)
    if args.task is not None and (
        args.task_file or args.doctor or args.catalog or args.check or args.interactive
    ):
        app.error("choose a single task, --task-file, --doctor, --catalog or --check")
    if args.local and (args.catalog or args.doctor):
        app.error("use --local --check to test local inference")
    if len(args.references) > 4:
        app.error("use --include for up to four related source files")
    if args.interactive and args.auto:
        app.error("interactive mode requires command review")
    if (
        (args.focus or args.baseline or args.ecc or args.protect)
        and not args.verify
        and not args.interactive
    ):
        app.error("--focus, --baseline, --protect and --ecc require --verify")
    if args.steps < 1 or args.timeout < 1 or args.repairs < 0:
        app.error("--steps and --timeout must be positive and --repairs cannot be negative")
    if args.verify and any(not cmd.strip() for cmd in args.verify):
        app.error("--verify needs a command")
    try:
        with tempfile.TemporaryDirectory(prefix="lfrx-") as folder:
            return execute(args, Path(folder))
    except (KeyboardInterrupt, EOFError):
        console.print("\n  Interrupted. Inspect local changes before restarting.", style=ORANGE)
        return 130
    except opencode.Quota as exc:
        console.print("  " + scrub(exc), style=ORANGE)
        console.print(
            "  Run LFRX.exe --local or choose Local AI in Start LFRX.cmd to work offline.", style=MINT
        )
        return 3
    except (
        Stop,
        OSError,
        subprocess.SubprocessError,
        requests.RequestException,
        UnicodeError,
    ) as exc:
        console.print("  " + scrub(exc), style=ORANGE)
        return 1
