"""Small paired DeepSeek benchmark. Uses the installed clients and no third-party Python imports."""

import argparse
import difflib
import html
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TASKS = ("ranges", "versions", "ledger", "slug")
CLIENTS = ("OpenCode", "LFRX")
MODEL = "opencode/deepseek-v4.1-flash-free#max"
VERIFY = "python -m unittest -q"
LIMIT = 180
GRADE = """
import io, unittest, json, pathlib, sys
name, public, private = json.load(sys.stdin)
sys.path.insert(0,str(pathlib.Path.cwd()))
import solution
def evaluate(code, cls):
    scope = {"__name__":"suite"}
    exec(code, scope)
    tests = unittest.defaultTestLoader.loadTestsFromTestCase(scope[cls])
    out = unittest.TextTestRunner(stream=io.StringIO()).run(tests)
    return [out.testsRun - len(out.errors) - len(out.failures) - len(out.skipped),out.testsRun]
print(json.dumps([evaluate(public,"Public"),evaluate(private,name.title())]))
"""


def task(name):
    return ROOT / "tasks" / name


def grade(name, code):
    """Use a fresh directory containing only the generated solution and a trusted test driver."""
    with tempfile.TemporaryDirectory() as temp:
        (Path(temp) / "solution.py").write_bytes(code)
        args = [
            name,
            (task(name) / "test_public.py").read_text(encoding="utf-8"),
            (ROOT / "hidden.py").read_text(encoding="utf-8"),
        ]
        try:
            r = subprocess.run(
                [sys.executable, "-I", "-B", "-c", GRADE],
                cwd=temp,
                input=json.dumps(args),
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
                encoding="utf-8",
                errors="replace",
            )
            public, hidden = json.loads(r.stdout.strip().splitlines()[-1])
            if r.returncode or public[1] != 2 or hidden[1] != 8:
                raise ValueError
            return public[0], hidden[0]
        except (ValueError, IndexError, TypeError, subprocess.TimeoutExpired):
            return 0, 0


def find_clients(install):
    if install:
        install = install.resolve()
        lfrx = install / "LFRX.exe"
        oc = install / "runtime/opencode.exe"
        if not (oc.is_file() and lfrx.is_file()):
            raise SystemExit("Choose the extracted folder that contains LFRX.exe and runtime.")
        os.environ["PATH"] = str(oc.parent) + os.pathsep + os.environ.get("PATH", "")
    else:
        lfrx = shutil.which("lfrx")
        oc = shutil.which("opencode2") or shutil.which("opencode")
    if os.name == "nt" and not shutil.which("git"):
        for parent in [
            Path(os.environ.get("ProgramFiles", "C:/Program Files")),
            Path(os.environ.get("LOCALAPPDATA", ".")) / "Programs",
        ]:
            if (parent / "Git/cmd/git.exe").is_file():
                os.environ["PATH"] = str(parent / "Git/cmd") + os.pathsep + os.environ["PATH"]
                break
    if not lfrx or not oc or not shutil.which("git") or not shutil.which("python"):
        raise SystemExit("Needs LFRX, OpenCode v2, Git and Python. See README.md.")
    return {"LFRX": str(lfrx), "OpenCode": str(oc)}


def invoke(args, folder):
    start = time.monotonic()
    p = subprocess.Popen(
        args,
        cwd=folder,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=os.name != "nt",
    )
    try:
        output = p.communicate(timeout=LIMIT)[0]
        rc = p.returncode
    except (subprocess.TimeoutExpired, KeyboardInterrupt) as err:
        if os.name == "nt":
            kill = Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"
            subprocess.run([kill, "/PID", str(p.pid), "/T", "/F"], capture_output=True, check=False)
        else:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if p.poll() is None:
            p.kill()
        p.wait()
        if isinstance(err, KeyboardInterrupt):
            raise
        output, rc = err.output or b"", 124
    return rc, output.decode("utf-8", "replace"), round(time.monotonic() - start, 2)


def classify(client, rc, output):
    lines = []
    reported_error = False
    if client == "OpenCode":
        for line in output.splitlines():
            if not line.startswith("{"):
                if line.strip():
                    lines.append(line)
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") == "error":
                reported_error = True
                lines.append(json.dumps(event.get("error")))
    else:
        lines = output.splitlines()[-6:]
    message = " ".join(lines).lower()
    if (client == "LFRX" and rc == 3) or any(
        s in message
        for s in (
            "provider.free-limit",
            "freeusagelimiterror",
            "free usage limit reached",
            "rate_limit",
            '"status": 429',
            "http 429",
            "(429)",
        )
    ):
        return "Quota blocked"
    if rc == 124:
        return "Timed out"
    if client == "LFRX" and any(
        t in message
        for t in (
            "limitsexceeded",
            "repair budget exhausted",
            "repeatedformaterror",
            "reached the limit of",
        )
    ):
        return "Failed"
    if rc or reported_error:
        return "Client error"
    return "Finished"


def run_one(client, name, clients, out, ecc=False):
    with tempfile.TemporaryDirectory(prefix="paired-") as d:
        folder = Path(d)
        for file in ("solution.py", "test_public.py"):
            shutil.copyfile(task(name) / file, folder / file)
        for args in (
            ["init", "-q"],
            ["add", "."],
            [
                "-c",
                "user.name=Benchmark",
                "-c",
                "user.email=bench@example.org",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "-qm",
                "Starter",
            ],
        ):
            subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True)
        prompt = (task(name) / "task.txt").read_text(encoding="utf-8").strip()
        if client == "OpenCode":
            args = [
                clients[client],
                "run",
                "--standalone",
                "--auto",
                "--archived",
                "--format",
                "json",
                "--model",
                MODEL,
                prompt,
            ]
        else:
            args = [
                clients[client],
                prompt,
                "--auto",
                "--verify",
                VERIFY,
                "--model",
                "deepseek-v4.1-flash-free",
                "--steps",
                "30",
                "--repairs",
                "2",
            ]
            if ecc:
                args.append("--ecc")
        print(f"  {name:10} {client:9}  running", flush=True)
        rc, output, elapsed = invoke(args, folder)
        status = classify(client, rc, output)
        row = {
            "task": name,
            "client": client,
            "status": status,
            "seconds": elapsed,
            "public": None,
            "hidden": None,
            "exit_code": rc,
        }
        if status in ("Finished", "Timed out", "Failed"):
            target = folder / "solution.py"
            code = (
                target.read_bytes()
                if target.is_file() and not target.is_symlink() and target.stat().st_size < 1000000
                else b""
            )
            row["public"], row["hidden"] = grade(name, code)
            if status == "Finished":
                row["status"] = "Solved" if (row["public"], row["hidden"]) == (2, 8) else "Failed"
            before = (task(name) / "solution.py").read_text(encoding="utf-8").splitlines(True)
            diff = difflib.unified_diff(
                before,
                code.decode("utf-8", "replace").splitlines(True),
                fromfile="a/solution.py",
                tofile="b/solution.py",
            )
            (out / f"{name}-{client}.diff").write_text("".join(diff), encoding="utf-8")
        print(" " * 23 + row["status"] + f" in {elapsed:.1f}s", flush=True)
        return row


def write_report(out, rows, note="", ecc=False):
    comparable = {
        name
        for name in TASKS
        if {
            r["client"]
            for r in rows
            if r["task"] == name and r["status"] in ("Solved", "Failed", "Timed out")
        }
        == set(CLIENTS)
    }
    results = {
        "model": MODEL,
        "lfrx_ecc": ecc,
        "seconds_per_run": LIMIT,
        "comparable_tasks": sorted(comparable),
        "note": note,
        "runs": rows,
    }
    (out / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    summary = []
    for client in CLIENTS:
        subset = [r for r in rows if r["client"] == client and r["task"] in comparable]
        solved = sum(r["status"] == "Solved" for r in subset)
        checks = sum(r["hidden"] or 0 for r in subset)
        score = f"{solved}/{len(subset)}" if subset else "Unscored"
        detail = f"{checks}/{8 * len(subset)} hidden checks" if subset else "No completed pair"
        summary.append(f"<section>{client}<strong>{score}</strong>{detail}</section>")
        print(f"{client}  {score}   {detail}")

    def fmt(n, total):
        return "—" if n is None else f"{n}/{total}"

    table = ""
    for r in rows:
        duration = "—" if r["seconds"] is None else f"{r['seconds']:.1f}s"
        table += (
            "<tr>"
            + "".join(
                f"<td>{html.escape(str(v))}</td>"
                for v in [
                    r["task"],
                    r["client"],
                    r["status"],
                    fmt(r["public"], 2),
                    fmt(r["hidden"], 8),
                    duration,
                ]
            )
            + "</tr>"
        )
    doc = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>DeepSeek Flash · Harness comparison</title>
<style>body{background:#111419;color:#eef2f7;max-width:900px;margin:6vh auto;padding:0 4%;font:16px/1.55 system-ui}
b{color:#ff895c}h1{font-size:clamp(28px,5vw,48px);letter-spacing:-.05em;margin:12px 0}p,small{color:#bbc6d2}
main{display:flex;flex-wrap:wrap;gap:16px;margin:28px 0}section{flex:1;background:#1e242d;padding:24px;border-radius:12px}
strong{display:block;font-size:30px;color:#b3f1d3}div{overflow-x:auto}table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:12px 8px;border-bottom:1px solid #343d48;white-space:nowrap}th{color:#a8b5c5}
footer{margin-top:32px}</style><body><b>DEEPSEEK V4.1 FLASH FREE &nbsp; / &nbsp; MAX</b>
<h1>OpenCode vs LFRX</h1>"""
    doc += "<p>LFRX with ECC review</p>" if ecc else "<p>LFRX default</p>"
    doc += f"<p>{html.escape(note)}</p><main>{''.join(summary)}</main>"
    doc += (
        "<div><table><tr><th>Task</th><th>Client</th><th>Status</th><th>Public</th><th>Hidden</th><th>Elapsed</th></tr>"
        + table
        + "</table></div>"
    )
    doc += """<footer><small>Only matched tasks count. Solved requires two public tests and eight hidden checks.
    A 180-second timeout counts as a failure. Provider blocks and client errors exclude that pair.
    A small sample can identify differences on these tasks only.</small></footer></body></html>"""
    (out / "results.html").write_text(doc, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lfrx-dir", type=Path, help="Extracted LFRX Windows folder")
    parser.add_argument(
        "--self-check",
        action="store_true",
        help="Run the grader on starters without inference",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Allow automatic commands in disposable folders",
    )
    parser.add_argument(
        "--ecc", action="store_true", help="enable LFRX baseline and review for this comparison"
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--task", choices=TASKS, help="run one named pair")
    selection.add_argument("--quick", action="store_true", help="Only compare the first task")
    args = parser.parse_args()
    if args.self_check:
        for name in TASKS:
            print(name, grade(name, (task(name) / "solution.py").read_bytes()))
        return
    clients = find_clients(args.lfrx_dir)
    print("OpenCode vs LFRX  /  DeepSeek V4.1 Flash Free  /  max")
    print("Both clients automatically execute generated commands as your user in temporary projects.")
    print("Use a disposable environment. The free model uses your OpenCode allowance.")
    if not args.yes and input("Type RUN to start or press Enter to cancel  ").strip() != "RUN":
        return
    out = ROOT / ("run-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir()
    rows = []
    note = "One attempt per client per issue. Check the individual results before drawing conclusions."
    try:
        for i, name in enumerate(TASKS):
            if (args.quick and i > 0) or (args.task and args.task != name):
                continue
            for client in CLIENTS[:: 1 if i % 2 == 0 else -1]:
                row = run_one(client, name, clients, out, args.ecc)
                rows.append(row)
                if row["status"] in ("Quota blocked", "Client error"):
                    note = "Stopped early. " + row["status"] + ". Incomplete pairs are excluded."
                    return
    finally:
        write_report(out, rows, note, args.ecc)
        print("Report", out / "results.html")


if __name__ == "__main__":
    main()
