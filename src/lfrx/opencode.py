"""OpenCode v2 is only a text transport. There is no agent or session endpoint here."""

import contextlib
import math
import os
import secrets
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

from .common import DIM, MINT, ORANGE, Stop, console, scrub

FREE = "deepseek-v4.1-flash-free"
MODEL = {"id": FREE, "providerID": "opencode", "variant": "max"}
TEXT_ROUTE = "/api/experimental/generate/text"


class Quota(Stop):
    """Provider declined a request because of rate or usage limits."""

    def __init__(self, message, seconds=None):
        self.seconds = seconds
        super().__init__(message)


def cooldown(data, response):
    """Honor both v2 provider metadata and standard Retry-After. Never guess a reset."""
    delays = []
    ms = data.get("retryAfterMs")
    if type(ms) in (int, float) and 0 < ms < 10**15:
        delays.append(math.ceil(ms / 1000))
    header = response.headers.get("Retry-After")
    if isinstance(header, str):
        try:
            if header.strip().isascii() and header.strip().isdecimal():
                seconds = int(header)
            else:
                seconds = math.ceil(parsedate_to_datetime(header).timestamp() - time.time())
            if seconds > 0:
                delays.append(seconds)
        except (ValueError, TypeError, OverflowError, OSError):
            pass
    return max(delays, default=None)


def quota_error(data, response):
    seconds = cooldown(data, response)
    message = "OpenCode denied free usage (429)."
    if seconds and seconds <= 365 * 86400:
        retry = datetime.fromtimestamp(time.time() + seconds, timezone.utc).astimezone()
        message += f" Retry after {retry:%Y-%m-%d %H:%M:%S %Z} (about {math.ceil(seconds / 60)} min)."
    else:
        message += " No usable retry time supplied."
    return Quota(message, seconds)


def find_opencode():
    if sys.platform == "win32":
        bundled = Path(sys.executable).with_name("opencode.exe")
        if bundled.is_file():
            return bundled
        names = (
            "opencode.exe",
            "node_modules/@opencode/cli/bin/opencode.exe",
            "node_modules/@opencode/cli-windows-x64/bin/opencode.exe",
        )
    else:
        names = ("opencode2", "opencode")
    for part in os.get_exec_path():
        if not Path(part).is_absolute():
            continue
        for name in names:
            candidate = Path(part) / name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return candidate
    raise Stop("OpenCode v2 is missing. Use the Windows bundle or install @opencode/cli@2.6.7.")


def zero(value):
    return type(value) in (int, float) and value == 0


def check_free(item):
    rates = item.get("cost")
    if (
        item.get("providerID") != MODEL["providerID"]
        or item.get("id") != FREE
        or item.get("modelID") != FREE
        or item.get("enabled") is not True
        or item.get("type", "chat") != "chat"
        or not isinstance(rates, list)
        or not rates
        or any(
            not isinstance(rate, dict)
            or not zero(rate.get("input"))
            or not zero(rate.get("output"))
            or not isinstance(rate.get("cache", {}), dict)
            or any(not zero(value) for value in rate.get("cache", {}).values())
            for rate in rates
        )
    ):
        raise Stop("Model disabled or free pricing could not be verified.")
    if not isinstance(item.get("variants"), list) or not any(
        isinstance(v, dict)
        and v.get("id") == "max"
        and isinstance(v.get("settings"), dict)
        and v["settings"].get("reasoningEffort") == "max"
        for v in (item.get("variants") or [])
    ):
        raise Stop("Max reasoning is unavailable for this model.")


def reply(response):
    try:
        data = response.json()
    except ValueError:
        data = None
    info = data if isinstance(data, dict) else {}
    status = info.get("status", response.status_code)
    if response.status_code == 403 or str(status) == "403":
        raise Stop("OpenCode refused access (403). Free chat is restricted to OpenCode. No retry.")
    if (
        response.status_code == 429
        or str(status) == "429"
        or info.get("reason") == "rate_limit"
        or info.get("type") == "provider.free-limit"
    ):
        raise quota_error(info, response)
    if not isinstance(data, dict):
        raise Stop(f"Unexpected OpenCode response (HTTP {response.status_code}). Check OpenCode v2.")
    if response.status_code != 200 or data.get("_tag"):
        raise Stop(f"OpenCode error {status} · " + scrub(data.get("message", "Request failed"))[:350])
    return data


def catalog(http, base):
    """Wait for OpenCode to hydrate the catalog. Never retry a quota response."""
    deadline = time.monotonic() + 90
    while True:
        try:
            remaining = max(1, deadline - time.monotonic())
            response = http.get(base + "/api/model", timeout=min(45, remaining), allow_redirects=False)
            if response.status_code == 503:
                models = []
            else:
                models = reply(response).get("data")
        except requests.Timeout:
            models = []
        if not isinstance(models, list):
            raise Stop("Invalid OpenCode catalog.")
        for item in models:
            if (
                isinstance(item, dict)
                and item.get("providerID") == "opencode"
                and item.get("id") == FREE
            ):
                check_free(item)
                budget(item)
                return item
        if time.monotonic() >= deadline:
            raise Stop("DeepSeek V4.1 Flash Free is unavailable after 90 seconds. No fallback.")
        time.sleep(1)


def generate_text(http, base, ref, prompt, deadline):
    while True:
        response = http.post(
            base + TEXT_ROUTE,
            json={"model": ref, "prompt": prompt},
            allow_redirects=False,
            timeout=(5, 300),
        )
        # v2 can publish the model in the catalog before the generator is ready.
        if response.status_code == 404 and time.monotonic() < deadline:
            try:
                error = response.json()
            except ValueError:
                error = None
            if isinstance(error, dict) and str(error.get("message", "")).lower().startswith(
                "model not found"
            ):
                time.sleep(1)
                continue
        data = reply(response).get("data")
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("text"), str)
            or not data["text"].strip()
        ):
            raise Stop("OpenCode returned no model text.")
        return data["text"]


def check_version(binary, folder):
    version = subprocess.check_output([binary, "--version"], cwd=folder, text=True, timeout=20).strip()
    if not version or not version.split()[-1].lstrip("v").startswith("2."):
        raise Stop("Requires OpenCode v2. Install npm package @opencode/cli@2.6.7.")
    return version


@contextlib.contextmanager
def private_server(folder):
    """Start outside the repo, reject redirects and connect only to our child's PID."""
    binary = find_opencode()
    check_version(binary, folder)
    env = dict(os.environ, PWD=str(folder))
    for key in ("OPENCODE_CONSOLE_KEY", "DEEPSEEK_API_KEY"):
        env.pop(key, None)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env.update(OPENCODE_SERVER_USERNAME="opencode", OPENCODE_SERVER_PASSWORD=secrets.token_hex(24))
    with requests.Session() as http:
        http.trust_env = False
        http.auth = ("opencode", env["OPENCODE_SERVER_PASSWORD"])
        proc = subprocess.Popen(
            [binary, "serve", "--hostname", "127.0.0.1", "--port", str(port)],
            cwd=folder,
            env=env,
            stdout=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise Stop("OpenCode exited during startup.")
                try:
                    ready = http.get(base + "/api/info", timeout=3, allow_redirects=False)
                    if ready.status_code == 503:
                        time.sleep(0.5)
                        continue
                    info = reply(ready)
                    if info.get("pid") != proc.pid or not str(info.get("version", "")).startswith("2."):
                        raise Stop("Incompatible OpenCode server.")
                    break
                except (requests.ConnectionError, requests.Timeout):
                    time.sleep(0.25)
            else:
                raise Stop("OpenCode v2 did not start in 45 seconds.")
            yield http, base
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(6)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def budget(item):
    """Bound mini's compaction window by the live OpenCode route, not the direct API."""
    limits = item.get("limit", {})
    if not isinstance(limits, dict):
        raise Stop("Invalid OpenCode model limits.")
    context, output = limits.get("context"), limits.get("output")
    if type(context) is not int or type(output) is not int or not 0 < output < context:
        raise Stop("Cannot verify the model context and output limits.")
    input_limit = limits.get("input", context)
    if type(input_limit) is not int or input_limit < 1:
        raise Stop("Invalid OpenCode input limit.")
    available = min(input_limit, context - output)
    return min(160_000, max(1, available - min(8_000, available // 10)))


@contextlib.contextmanager
def server(folder, *, wait=False):
    with private_server(folder) as (http, base):
        console.print("  Loading DeepSeek from OpenCode…", style=DIM)
        window = budget(catalog(http, base))
        console.print("  OpenCode / " + FREE + " / max · zero rates", style=MINT)
        ready = False
        retried = False
        attempts = []

        def generate(prompt):
            nonlocal ready, retried
            while True:
                deadline = 0 if ready else time.monotonic() + 45
                try:
                    text = generate_text(http, base, MODEL, prompt, deadline)
                except Quota as exc:
                    attempts.append({"status": 429, "retry_after_seconds": exc.seconds})
                    if not wait or retried or not exc.seconds or exc.seconds > 7200:
                        raise
                    retried = True
                    console.print("  " + str(exc), style=ORANGE)
                    console.print(
                        "  Waiting for one retry. Ctrl+C cancels. No model switch.", style=DIM
                    )
                    time.sleep(exc.seconds + 1)
                    # Availability and price can change while this process is asleep.
                    if budget(catalog(http, base)) < window:
                        raise Stop(
                            "DeepSeek context shrank during the wait. Restart with a smaller task."
                        )
                    ready = False
                    continue
                ready = True
                attempts.append({"status": 200})
                return text

        generate.model = MODEL.copy()
        generate.attempts = attempts
        generate.context_window = window
        yield generate
