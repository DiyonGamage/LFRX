"""OpenCode v2 is only a text transport. There is no agent or session endpoint here."""

import contextlib
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import requests

from .common import DIM, MINT, Stop, console, scrub

FREE = "deepseek-v4.1-flash-free"
MODEL = {"id": FREE, "providerID": "opencode", "variant": "max"}
TEXT_ROUTE = "/api/experimental/generate/text"


class Quota(Stop):
    """Provider declined a request because of rate or usage limits."""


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


def check_free(item, name=FREE, *, require_max=True):
    rates = item.get("cost")
    if (
        item.get("providerID") != MODEL["providerID"]
        or item.get("id") != name
        or item.get("modelID") != name
        or item.get("enabled") is not True
        or item.get("type", "chat") != "chat"
        or not isinstance(name, str)
        or not (name == "big-pickle" or re.fullmatch(r"[a-z0-9][a-z0-9.-]*-free", name))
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
    if require_max and (
        not isinstance(item.get("variants"), list)
        or not any(
            isinstance(v, dict)
            and v.get("id") == "max"
            and isinstance(v.get("settings"), dict)
            and v["settings"].get("reasoningEffort") == "max"
            for v in (item.get("variants") or [])
        )
    ):
        raise Stop("Max reasoning is unavailable for this model.")


def reply(response):
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        if response.status_code == 429:
            raise Quota("OpenCode usage limit reached (429). Try later.") from None
        raise Stop(f"Unexpected OpenCode response (HTTP {response.status_code}). Check OpenCode v2.")
    if response.status_code != 200 or data.get("_tag") or data.get("type") == "provider.free-limit":
        status = data.get("status", response.status_code)
        if (
            response.status_code == 429
            or str(status) == "429"
            or data.get("reason") == "rate_limit"
            or data.get("type") == "provider.free-limit"
        ):
            ms = data.get("retryAfterMs")
            hint = (
                f" Retry in about {max(1, round(ms / 60000))} min."
                if isinstance(ms, (int, float)) and ms > 0
                else " Try again later."
            )
            raise Quota("OpenCode free usage limit reached (429)." + hint + " No paid fallback.")
        raise Stop(f"OpenCode error {status} · " + scrub(data.get("message", "Request failed"))[:350])
    return data


def free_models(http, base, wanted=None):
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
        choices = {}
        for item in models:
            if not isinstance(item, dict) or item.get("providerID") != "opencode":
                continue
            name = item.get("id")
            try:
                check_free(item, name, require_max=False)
                budget(item)
            except Stop:
                continue
            choices[name] = item
        if choices:
            if wanted and wanted not in choices:
                raise Stop("Requested free model unavailable. See --catalog or use --local.")
            return choices
        if time.monotonic() >= deadline:
            raise Stop(
                "OpenCode did not load any usable free models in 90 seconds. Check your connection or use --local."
            )
        time.sleep(1)


def select(choices, name=None):
    if name:
        item = choices[name]
    else:
        item = choices.get(FREE) or next(iter(choices.values()))
    ref = {"providerID": "opencode", "id": item["id"]}
    if item["id"] == FREE:
        try:
            check_free(item)
        except Stop:
            if name:
                raise
        else:
            ref["variant"] = "max"
    return item, ref


def catalog(http, base):
    return select(free_models(http, base, FREE), FREE)[0]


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
def server(folder, name=None):
    with private_server(folder) as (http, base):
        console.print("  Loading free models from OpenCode…", style=DIM)
        item, ref = select(free_models(http, base, name), name)
        window = budget(item)
        console.print(
            f"  OpenCode / {ref['id']} / {ref.get('variant', 'default')} · zero rates", style=MINT
        )
        ready = False

        def generate(prompt):
            nonlocal ready
            # Approval prompts can outlive the startup window.
            until = 0 if ready else time.monotonic() + 45
            text = generate_text(http, base, ref, prompt, until)
            ready = True
            return text

        generate.model = ref
        generate.context_window = window
        yield generate
