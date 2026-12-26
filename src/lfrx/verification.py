"""Ordered project checks and a fresh, read-only critique inspired by ECC."""

from collections.abc import Callable
from dataclasses import dataclass, field

from .common import MINT, ORANGE, Stop, console, scrub
from .focus import load_source, normalize, safe_source


@dataclass
class Checks:
    """Keep failures, skipped stages and model review separate in the run report."""

    history: list[dict] = field(default_factory=list)
    protected: dict[str, bytes] = field(default_factory=dict, repr=False)
    reviewer: Callable | None = field(default=None, repr=False)
    rejections: int = 0

    def guard(self, repo):
        for name, original in self.protected.items():
            if load_source(safe_source(repo, name)) != original:
                raise Stop("Protected file changed. Inspect " + scrub(name) + " before continuing.")

    def run(self, shell, *, baseline=False):
        commands = shell.commands()
        if not commands:
            raise Stop("Supply --verify to run project checks.")
        stages = [{"command": scrub(c), "status": "pending"} for c in commands]
        batch = {"phase": "baseline" if baseline else "submission", "stages": stages}
        self.history.append(batch)
        try:
            for idx, (cmd, stage) in enumerate(zip(commands, stages), 1):
                self.guard(shell.repo)
                if shell.focus:
                    shell.focus.ensure_current()
                stage["status"] = "interrupted"
                result = shell.run(cmd, check=True)
                stage["returncode"] = result["returncode"]
                if shell.focus:
                    shell.focus.ensure_current()
                self.guard(shell.repo)
                stage["status"] = "failed" if result["returncode"] else "passed"
                if result["returncode"]:
                    if len(commands) > 1:
                        result = {
                            **result,
                            "output": f"Stage {idx}/{len(commands)} failed: {scrub(cmd)}\n"
                            + result["output"],
                        }
                    return result
            return result
        finally:
            for stage in stages:
                if stage["status"] == "pending":
                    stage["status"] = "skipped"

    def critique(self, shell):
        if self.reviewer is None:
            return None
        console.print("  REVIEW    Checking the result against the task", style=MINT)
        latest = self.history[-1]
        latest["review"] = "incomplete"
        evidence = "Passed checks\n" + "\n".join(s["command"] for s in latest["stages"])
        if shell.focus:
            file = shell.focus
            evidence += f"\nOriginal {file.name}\n{normalize(file.original)}\nProposed {file.name}\n{normalize(file.raw)}"
        else:
            # Use approved observations only. Never run a model-selected diff
            # command or automatically read a file to satisfy the reviewer.
            actions = [e for e in shell.events if not e["check"]]
            evidence += (
                "\nRecent commands and observations (partial)\n"
                + "\n".join(
                    f"$ {e['command']}\nexit {e['returncode']}\n{e['output'][-2500:]}"
                    for e in actions[-8:]
                )[-15000:]
            )
        reason = self.reviewer(evidence)
        self.guard(shell.repo)
        if shell.focus:
            shell.focus.ensure_current()
        if reason is None:
            latest["review"] = "accepted"
            console.print("  Review accepted", style=MINT)
            return None
        self.rejections += 1
        latest["review"] = "revision requested"
        latest["finding"] = scrub(reason)
        console.print("  Revision requested    " + latest["finding"], style=ORANGE)
        return {
            "returncode": 1,
            "output": "All checks passed. Review identified a possible issue. Check the finding against the task, repair the code and resubmit. Review data:\n"
            + latest["finding"],
        }
