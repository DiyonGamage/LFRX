"""Reproducible control-flow comparison. No network, model sampling or SWE-bench claims."""

import argparse
import json
import tempfile
from pathlib import Path

from lfrx.common import SUBMIT, Stop
from lfrx.runner import Run
from lfrx.shell import Shell, find_bash

EDIT = "printf 'fixed' > result.txt"
VERIFY = "grep -qx fixed result.txt"
CASES = {
    "correct first attempt": [EDIT, SUBMIT],
    "early submission": [SUBMIT, EDIT, SUBMIT],
    "two early submissions": [SUBMIT, SUBMIT, EDIT, SUBMIT],
    "never repaired": [SUBMIT, SUBMIT, SUBMIT],
}


def replay(work, commands, mode):
    work.mkdir()
    (work / "result.txt").write_text("broken")
    sequence = iter(commands)

    def generate(prompt):
        cmd = next(sequence)
        return "```mswea_bash_command\n" + cmd + "\n```"

    if mode == "patchcast":
        from patchcast.session import Tape, play
        from patchcast.transport import Backend

        backend = Backend("controlled", "script", generate=generate)
        tape = Tape("repair result.txt", backend.label, backend.model, backend.protocol, False)
        play(tape, backend, work, limit=4, auto=True, verify=VERIFY)
        success, calls = tape.status == "Verified", tape.calls
    else:
        shell = Shell(work, find_bash(), auto=True, verify=VERIFY, repairs=0 if mode == "stop" else 2)
        run = Run("repair result.txt", shell, 4)
        try:
            run.solve(generate)
        except Stop as error:
            if "Repair budget exhausted" not in str(error):
                raise
        success, calls = run.status == "Verified", run.calls
    assert success == ((work / "result.txt").read_text() == "fixed")
    return {"verified": success, "calls": calls}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--with-patchcast", action="store_true", help="also run installed Patchcast 0.1.0"
    )
    args = parser.parse_args()
    modes = (["patchcast"] if args.with_patchcast else []) + ["stop", "repair"]
    results = {}
    with tempfile.TemporaryDirectory() as folder:
        for i, (name, sequence) in enumerate(CASES.items()):
            results[name] = {
                mode: replay(Path(folder) / f"{i}-{mode}", sequence, mode) for mode in modes
            }
    print(json.dumps(results, indent=2))
    for mode in modes:
        count = sum(pair[mode]["verified"] for pair in results.values())
        calls = sum(pair[mode]["calls"] for pair in results.values())
        print(f"{mode}  {count}/{len(CASES)} passed, {calls} controlled responses")
        assert count == (3 if mode == "repair" else 1)


if __name__ == "__main__":
    main()
