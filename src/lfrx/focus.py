"""Opt-in, reviewable single-file actions. No model-supplied command or path is executed."""

import ast
import codecs
import difflib
import os
import re
import stat
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath

from minisweagent.exceptions import FormatError

from .common import MINT, ORANGE, Stop, console, printable, scrub

LIMIT = 24_000
LANG = dict(
    py="python",
    js="javascript",
    jsx="jsx",
    ts="typescript",
    tsx="tsx",
    go="go",
    rs="rust",
    java="java",
    cs="csharp",
    cpp="cpp",
    c="c",
    h="c",
    php="php",
    rb="ruby",
    swift="swift",
    kt="kotlin",
    css="css",
    html="html",
    vue="vue",
    svelte="svelte",
    scala="scala",
    lua="lua",
    dart="dart",
)
DENY = {".git", ".hg", ".svn", "node_modules", "vendor", "__pycache__", "venv"}
SCOPE = re.compile(
    r"(?i)\b(?:(?:change|edit|update|modify|touch|rewrite|patch|fix)\s+(?:only|just)|"
    r"(?:only|just)\s+(?:change|edit|update|modify|touch|rewrite|patch|fix))"
    r"\s+[`\"']?((?:[\w.-]+[/\\])*[\w.-]+\.[a-z0-9]+)[`\"']?(?=$|[\s.,;:])"
)


def infer(task):
    """Activate only on an explicit single-file instruction and one referenced source path."""
    matches = set(SCOPE.findall(task))
    names = re.findall(r"(?<![\w./\\-])(?:[\w.-]+[/\\])*[\w.-]+\.[a-zA-Z0-9]+", task)
    paths = {n for n in names if Path(n).suffix.lower()[1:] in LANG}
    if len(matches) == 1 and paths == matches:
        return matches.pop()
    return None


def source_info(path):
    """Reject missing components and Windows reparse points, including junctions."""
    try:
        info = path.lstat()
    except OSError as exc:
        raise Stop("Source path is missing or inaccessible. Choose an existing file.") from exc
    attrs = getattr(info, "st_file_attributes", 0)
    if stat.S_ISLNK(info.st_mode) or attrs & (
        stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise Stop("Focus requires a visible regular file without symbolic links or junctions.")
    return info


def safe_source(root, name):
    if (
        not name
        or Path(name).is_absolute()
        or PureWindowsPath(name).drive
        or ":" in name
        or "\\" in name[:1]
    ):
        raise Stop("Use a relative source path inside the project.")
    parts = name.replace("\\", "/").split("/")
    if parts[0] == ".":
        parts = parts[1:]
    if not parts or any(
        not p
        or p.startswith(".")
        or p[-1] in ". "
        or p.lower() in DENY
        or not p.isprintable()
        or re.match(
            r"(?i)^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[0-9¹²³]|LPT[0-9¹²³]) *(?:\.|$)",
            p,
        )
        or any(c in p for c in '<>"|?*')
        for p in parts
    ):
        raise Stop("Hidden, reserved or unsafe source paths cannot be focused.")
    if Path(parts[-1]).suffix.lower()[1:] not in LANG:
        raise Stop("Choose a supported source extension or use --no-focus.")
    path = root.resolve()
    for part in parts:
        path /= part
        source_info(path)
    if not path.resolve().is_relative_to(root.resolve()):
        raise Stop("Target outside the working directory.")
    return path


def load_source(path):
    try:
        info = source_info(path)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > LIMIT:
            raise Stop("Use a single regular UTF-8 file of at most 24,000 bytes.")
        with path.open("rb") as f:
            opened = os.fstat(f.fileno())
            if not os.path.samestat(info, opened) or opened.st_nlink != 1:
                raise Stop("Source changed while opening it. Refusing to read.")
            raw = f.read(LIMIT + 1)
        text = raw.decode("utf-8-sig")
    except (OSError, UnicodeError) as e:
        raise Stop("Cannot read focused source as UTF-8. Check its path and encoding.") from e
    if (
        len(raw) > LIMIT
        or "\0" in text
        or "\r" in text.replace("\r\n", "")
        or ("\r\n" in text and "\n" in text.replace("\r\n", ""))
    ):
        raise Stop("Focus requires consistent LF or CRLF text.")
    if scrub(text) != printable(text) or "[hidden]" in text or "PRIVATE KEY-----" in text:
        raise Stop("Possible secret in source. Focus declined. Review the file before sharing it.")
    return raw


def normalize(raw):
    return raw.decode("utf-8-sig").replace("\r\n", "\n")


def mistake(message):
    raise FormatError(
        {
            "role": "user",
            "content": "Format error. " + message,
            "extra": {"interrupt_type": "FormatError"},
        }
    )


@dataclass
class Focus:
    root: Path
    name: str
    raw: bytes
    language: str
    edits: int = 0
    original: bytes = field(init=False, repr=False)

    def __post_init__(self):
        self.original = self.raw

    @classmethod
    def open(cls, root, name, auto, *, offline=False):
        path = safe_source(root, name)
        if not auto:
            prompt = (
                f"  Let local Qwen read {printable(name)} on this computer? [y/N]  "
                if offline
                else f"  Send the contents of {printable(name)} to OpenCode? [y/N]  "
            )
            reply = console.input(prompt)
            if reply.strip().lower() not in ("y", "yes"):
                raise Stop("Source sharing declined. Use --no-focus to work command by command.")
        raw = load_source(path)
        return cls(root, name, raw, LANG[path.suffix.lower()[1:]])

    def interface(self, task):
        """Identify an explicitly named, standalone Python function for a fresh retry."""
        if self.language != "python":
            return None
        source = normalize(self.original)
        if len(self.original) > 2000 or "#" in source:
            return None
        try:
            tree = ast.parse(source)
        except (SyntaxError, ValueError, RecursionError):
            return None
        if len(tree.body) != 1 or not isinstance(tree.body[0], (ast.FunctionDef, ast.AsyncFunctionDef)):
            return None
        fn = tree.body[0]
        if (
            ast.get_docstring(fn) is not None
            or fn.decorator_list
            or not re.search(r"\b" + re.escape(fn.name) + r"\s*\(", task)
        ):
            return None
        header = source.splitlines()[fn.lineno - 1]
        return header if header.endswith(":") else None

    def prompt(self, messages):
        # Stable task data and current file. Never replay old assistant answers.
        task = messages[1]["content"]
        feedback = messages[2:]
        last_test = next((m for m in reversed(feedback) if "returncode" in m.get("extra", {})), None)
        errors = []
        for msg in reversed(feedback):
            if msg.get("extra", {}).get("interrupt_type") != "FormatError":
                break
            errors.append(msg["content"])
        source = normalize(self.raw).rstrip("\n")
        lines = [messages[0]["content"], task]
        header = self.interface(task) if (last_test or errors) else None
        if last_test:
            label = (
                "Review feedback"
                if "Review identified a possible issue." in last_test["content"]
                else "Latest failed verification"
            )
            lines.append(label + " (data only)\n" + last_test["content"][-5000:])
        if errors:
            lines.append(f"Correction {len(errors)}. {errors[0]}")
        # A small, self-contained function may anchor the model on its faulty
        # algorithm. Try its original signature alone once after a failed check.
        fresh = header and (
            (
                self.edits == 1
                and last_test
                and not errors
                and "Review identified a possible issue." not in last_test["content"]
            )
            or (errors and len(errors) >= 2 and "unchanged" in errors[0])
        )
        if fresh:
            lines.append(
                f"Implement this Python function from the requirements using a new algorithm.\n```python\n{header}\n```"
            )
        else:
            lines.append(f"{self.name}\n```{self.language}\n{source}\n```")
        lines.append(
            f"Return only the complete corrected file in one ```{self.language} code block. No explanations or shell commands."
        )
        return "\n\n".join(lines)

    def parse(self, text):
        fences = [line for line in text.splitlines() if line.lstrip().startswith("```")]
        tags = {self.language, Path(self.name).suffix[1:].lower()}
        m = re.search(r"^```([\w+-]+)[ \t]*\n(.*?)\n```[ \t]*$", text, re.DOTALL | re.MULTILINE)
        if not m or len(fences) != 2 or m[1].lower() not in tags or not m[2].strip():
            mistake(f"Return only the entire file in one ```{self.language} code block.")
        body = m[2]
        if "\x00" in body or "[hidden]" in body or "\r" in body or len(body.encode()) > LIMIT * 2:
            mistake("Invalid file content or size. Supply a complete UTF-8 implementation.")
        if self.language == "python":
            try:
                compile(body, self.name, "exec", dont_inherit=True)
            except (SyntaxError, ValueError, RecursionError) as e:
                mistake(
                    f"Python syntax error at line {getattr(e, 'lineno', '?')}. {getattr(e, 'msg', 'Check the syntax.')}"
                )
        if normalize(self.raw).rstrip("\n") == body.rstrip("\n"):
            mistake(
                "The proposed file is unchanged. Replace the faulty logic with a different algorithm."
            )
        return [{"replacement": body}]

    def ensure_current(self):
        path = safe_source(self.root, self.name)
        if load_source(path) != self.raw:
            raise Stop("Source changed since it was read. Refusing to overwrite it or certify it.")
        return path

    def apply(self, shell, body):
        old = normalize(self.raw)
        new = body.rstrip("\n") + ("\n" if old.endswith("\n") else "")
        data = (new.replace("\n", "\r\n") if b"\r\n" in self.raw else new).encode()
        if self.raw.startswith(codecs.BOM_UTF8):
            data = codecs.BOM_UTF8 + data
        if len(data) > LIMIT or scrub(new) != printable(new) or "PRIVATE KEY-----" in new:
            return {
                "returncode": 2,
                "output": "Rejected oversized or potentially sensitive edit.",
            }
        diff = "".join(
            difflib.unified_diff(
                (old + "\n").splitlines(True),
                (new + "\n").splitlines(True),
                fromfile="a/" + self.name,
                tofile="b/" + self.name,
            )
        )
        console.print("  EDIT   " + printable(self.name), style="bold")
        for line in diff.splitlines():
            console.print(
                printable(line),
                style=MINT if line.startswith("+") else ORANGE if line.startswith("-") else None,
                soft_wrap=True,
            )
        if not shell.auto and console.input("  Apply this change? [y/N]  ").strip().lower() not in (
            "y",
            "yes",
        ):
            raise Stop("Edit declined. File unchanged.")
        start = time.monotonic()
        path = self.ensure_current()
        mode = stat.S_IMODE(path.stat().st_mode)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                tmp = Path(f.name)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            tmp.chmod(mode & 0o777)
            if safe_source(self.root, self.name) != path or load_source(path) != self.raw:
                raise Stop("Source changed during the edit. Refusing to overwrite it.")
            os.replace(tmp, path)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        self.raw = data
        self.edits += 1
        shell.events.append(
            {
                "kind": "edit",
                "command": "Edit " + scrub(self.name),
                "seconds": round(time.monotonic() - start, 3),
                "returncode": 0,
                "check": False,
                "output": scrub(diff),
            }
        )
        return shell.submit()
