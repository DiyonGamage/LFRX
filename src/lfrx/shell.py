"""mini-SWE-agent Environment using Git Bash on Windows and Bash on POSIX."""

import os
import platform
import signal
import subprocess
import threading
import time
from pathlib import Path

from minisweagent.exceptions import Submitted

from .common import DIM, MINT, ORANGE, SUBMIT, Stop, console, printable, scrub
from .verification import Checks

KEEP_ENV = {
    "SYSTEMROOT",
    "COMSPEC",
    "WINDIR",
    "SYSTEMDRIVE",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "HOMEDRIVE",
    "HOMEPATH",
    "HOME",
    "TEMP",
    "TMP",
    "TMPDIR",
    "PATH",
    "PATHEXT",
    "USERNAME",
    "USER",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "PROGRAMDATA",
    "PROGRAMW6432",
    "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS",
    "LANG",
    "LC_ALL",
    "VIRTUAL_ENV",
    "JAVA_HOME",
    "CARGO_HOME",
    "GOPATH",
}


def find_bash():
    explicit = os.getenv("LFRX_BASH")
    if explicit:
        path = Path(explicit)
        if path.is_absolute() and path.is_file():
            return path
        raise Stop("Set LFRX_BASH to the absolute path of bash.exe.")
    if os.name == "nt":
        roots = [Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git"]
        if "LOCALAPPDATA" in os.environ:
            roots.append(Path(os.environ["LOCALAPPDATA"]) / "Programs/Git")
        for part in os.get_exec_path():
            if Path(part).is_absolute() and (Path(part) / "git.exe").is_file():
                roots.append(Path(part).parent)
        for root in roots:
            for name in ("usr/bin/bash.exe", "bin/bash.exe"):
                if (root / name).is_file():
                    return root / name
        raise Stop(
            "Install Git for Windows with winget install --id Git.Git -e and restart your terminal."
        )
    for path in [Path("/bin/bash"), Path("/usr/bin/bash")]:
        if path.is_file():
            return path
    raise Stop("Install Bash or set LFRX_BASH.")


def environment(bash):
    env = {k: v for k, v in os.environ.items() if k.upper() in KEEP_ENV}
    env.update(
        GIT_TERMINAL_PROMPT="0",
        GIT_PAGER="cat",
        PAGER="cat",
        TERM="dumb",
        NO_COLOR="1",
        PYTHONIOENCODING="utf-8",
    )
    if os.name == "nt":
        root = bash.parent.parent
        if root.name.lower() == "usr":
            root = root.parent
        env["PATH"] = os.pathsep.join(
            [str(root / "usr/bin"), str(root / "mingw64/bin"), env.get("PATH", "")]
        )
        env.update(MSYSTEM="MINGW64", CHERE_INVOKING="1", LANG="en_US.UTF-8")
    return env


def kill_tree(proc, job=None):
    if os.name == "nt":
        if job and job.stop():
            proc.wait()
            return
        exe = Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"
        try:
            subprocess.run([exe, "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if proc.poll() is None:
        proc.kill()
    proc.wait()


def run_command(bash, repo, cmd, timeout):
    """Continuously drain both streams while retaining at most 64 KiB."""
    if not cmd.strip() or "\x00" in cmd or (os.name == "nt" and len(cmd.encode("utf-16-le")) > 58000):
        return {
            "output": "Invalid or oversized command. Split it into smaller steps.",
            "returncode": 2,
        }
    proc = subprocess.Popen(
        [str(bash), "--noprofile", "--norc", "-c", cmd],
        cwd=repo,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=environment(bash),
        start_new_session=os.name != "nt",
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )
    job = None
    if os.name == "nt":
        from .winjob import Job

        job = Job(proc)
    head, tail = bytearray(), bytearray()
    total = 0

    def drain():
        nonlocal total
        with proc.stdout:
            while chunk := proc.stdout.read1(16384):
                total += len(chunk)
                count = min(32768 - len(head), len(chunk))
                head.extend(chunk[:count])
                tail.extend(chunk[count:])
                del tail[:-32768]

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    timed_out = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_tree(proc, job)
    except BaseException:
        kill_tree(proc, job)
        raise
    finally:
        if job:
            job.close()
    reader.join(timeout=1)
    if reader.is_alive():
        if os.name != "nt":
            kill_tree(proc)
        raise Stop("A subprocess kept its output open. Run foreground commands only.")
    sep = b"\n... output clipped ...\n" if total > 65536 else b""
    output = bytes(head + sep + tail).decode("utf-8", "replace").replace("\r\n", "\n")
    if timed_out:
        output += f"\nCommand timed out after {timeout} seconds."
    return {
        "output": scrub(output),
        "returncode": 124 if timed_out else proc.returncode,
    }


class Shell:
    config = {}

    def __init__(self, repo, bash, *, auto=False, verify=None, timeout=120, repairs=2):
        self.repo, self.bash = repo, bash
        self.auto, self.verify, self.timeout = auto, verify, timeout
        self.repairs = repairs
        self.failures = 0
        self.verified = False
        self.events = []
        self.focus = None
        self.checks = Checks()

    def commands(self):
        if not self.verify:
            return ()
        return (self.verify,) if isinstance(self.verify, str) else tuple(self.verify)

    def get_template_vars(self):
        return platform.uname()._asdict()

    def serialize(self):
        return {}

    def run(self, command, check=False):
        i = len(self.events) + 1
        console.print(
            f"  {i:02}   " + ("CHECK  " if check else "$  ") + printable(command),
            style="bold",
            soft_wrap=True,
        )
        if not self.auto:
            choice = (
                console.input("       Run on this computer? [y]es / [s]kip / [Enter] stop  ")
                .strip()
                .lower()
            )
            if choice in ("skip", "s") and not check:
                return {
                    "output": "User declined this command. Choose another approach.",
                    "returncode": 126,
                }
            if choice not in ("y", "yes"):
                raise Stop("Stopped before executing the command.")
        start = time.monotonic()
        result = run_command(self.bash, self.repo, command, self.timeout)
        elapsed = round(time.monotonic() - start, 3)
        self.events.append({"command": scrub(command), "check": check, "seconds": elapsed, **result})
        out = result["output"].strip()
        if out:
            if len(out) > 2050:
                out = out[:900] + "\n       …\n" + out[-1100:]
            console.print("       " + out.replace("\n", "\n       "), style=DIM)
        code = result["returncode"]
        console.print(
            f"       exit {code}   ·   {elapsed:.2f}s\n",
            style=MINT if code == 0 else ORANGE,
        )
        return result

    def execute(self, action, cwd=""):
        self.checks.guard(self.repo)
        if self.focus is not None:
            return self.focus.apply(self, action["replacement"])
        command = action["command"].strip()
        if command != SUBMIT:
            result = self.run(command)
            self.checks.guard(self.repo)
            if len(self.events) >= 2:
                current, previous = self.events[-1], self.events[-2]
                if all(current[k] == previous[k] for k in ("command", "returncode", "output", "check")):
                    return {
                        **result,
                        "output": "Same command and result as the previous step. Use the prior output and try a different action.",
                    }
            return result
        return self.submit()

    def submit(self):
        if self.verify:
            result = self.checks.run(self)
            if result["returncode"] != 0:
                self.failures += 1
                if self.failures + self.checks.rejections > self.repairs:
                    raise Stop("Verification failed. Repair budget exhausted.")
                result["output"] = (
                    "Submission declined. The required check failed. Fix the underlying issue, "
                    "preserve the tests and submit again.\n" + result["output"]
                )
                console.print(
                    "  Verification failed. Returning the failure to mini-SWE-agent.",
                    style=ORANGE,
                )
                return result
            revision = self.checks.critique(self)
            if revision:
                if self.failures + self.checks.rejections > self.repairs:
                    raise Stop("Review requested changes. Repair budget exhausted.")
                return revision
            self.verified = True
        raise Submitted(
            {
                "role": "exit",
                "content": "Submitted",
                "extra": {"exit_status": "Submitted", "submission": ""},
            }
        )
