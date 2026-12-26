"""Shared validation, terminal safety and secret masking."""

import os
import re

from rich.console import Console
from rich.text import Text

console = Console(highlight=False, markup=False, emoji=False)
ORANGE = "#ff7746"
MINT = "#a6eead"
DIM = "#9e9da5"
SUBMIT = "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"


class Stop(RuntimeError):
    """Failure safe to show on the terminal."""


def printable(text):
    return "".join(c if c.isprintable() or c == "\n" else repr(c)[1:-1] for c in text)


def scrub(text):
    text = printable(str(text))
    for k, v in os.environ.items():
        if len(v) >= 8 and re.search("TOKEN|SECRET|PASSWORD|API_KEY|PRIVATE_KEY|CREDENTIAL", k, re.I):
            text = text.replace(v, "[hidden]")
    text = re.sub(
        r"(?i)(authorization\s*[:=]\s*(?:bearer|basic)?\s*|(?:\b[\w-]{0,80}(?:token|password|secret|api[_-]?key))\s*[:=]\s*)[^\s,;]+",
        r"\1[hidden]",
        text,
    )
    return re.sub(r"(?:sk-|oc_sk_|gh[pousr]_|github_pat_|AKIA)[A-Za-z0-9_-]{12,}", "[hidden]", text)


def heading(title, detail):
    bar = Text("  ▰▰  ", style=f"bold {ORANGE}")
    bar.append("LFRX", style="bold")
    bar.append("   /   ", style=DIM)
    bar.append(title, style=ORANGE)
    console.print()
    console.print(bar)
    console.print("  " + scrub(detail), style=DIM)
    console.print()
