"""Exercise the packaged CPU fallback after simulating a failed first process."""

import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from lfrx import local


def check():
    original = subprocess.run
    calls = []

    def invoke(args, **kwargs):
        calls.append(args[0])
        if len(calls) == 1:
            return subprocess.CompletedProcess(args, 0xC0000374, b"invalid partial response")
        assert args[0].parent.name == "portable"
        assert "--no-conversation" in args
        return original(args, **kwargs)

    with (
        tempfile.TemporaryDirectory() as folder,
        local.server(Path(folder)) as generate,
        patch.object(subprocess, "run", invoke),
    ):
        assert generate("Reply with only the word READY.") == "READY"
        assert len(calls) == 2
    print("PASS · real portable CPU inference after a simulated worker failure")


if __name__ == "__main__":
    check()
