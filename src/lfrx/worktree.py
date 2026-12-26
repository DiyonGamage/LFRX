"""Optional Git worktree. Leave all files for the user to inspect even after an error."""

import os
import subprocess
from pathlib import Path

from .common import Stop, scrub
from .shell import environment


def git_binary(bash):
    if os.name == "nt":
        for root in bash.parents:
            git = root / "cmd/git.exe"
            if git.is_file() and root.name:
                return git
    name = "git.exe" if os.name == "nt" else "git"
    for entry in os.get_exec_path():
        candidate = Path(entry) / name
        if candidate.is_absolute() and candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    raise Stop("Git is required for --worktree.")


def create(repo, target, bash):
    if target.is_symlink() or target.exists():
        raise Stop("Choose a new directory for --worktree.")
    target = target.resolve()
    if not target.parent.is_dir():
        raise Stop("The parent of --worktree must already exist.")

    def git(*args):
        result = subprocess.run(
            [git_binary(bash), "-c", "core.hooksPath=/dev/null", *args],
            cwd=repo,
            env=environment(bash),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if result.returncode:
            raise Stop("Git could not prepare the worktree. " + scrub(result.stderr.strip())[:500])
        return result.stdout.strip()

    root = Path(git("rev-parse", "--show-toplevel")).resolve()
    if repo != root:
        raise Stop("Use the Git repository root with --worktree.")
    if target.is_relative_to(root):
        raise Stop("Choose a worktree outside the source repository.")
    git("worktree", "add", "--detach", "--", str(target), "HEAD")
    return target
