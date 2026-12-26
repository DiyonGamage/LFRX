"""Offline Qwen inference with llama.cpp. No listener or external service."""

import contextlib
import os
import subprocess
import sys
from pathlib import Path

from .common import ORANGE, Stop, console

MODEL = {"providerID": "local", "id": "Qwen2.5-Coder-1.5B-Instruct-Q4_K_M"}


def installation():
    bundle = Path(sys.executable).parent / "local"
    exe = "llama-completion.exe" if os.name == "nt" else "llama-completion"
    engine = Path(os.environ.get("LFRX_LLAMA", bundle / exe))
    weights = Path(os.environ.get("LFRX_GGUF", bundle / "qwen.gguf"))
    if not all(p.is_absolute() and p.is_file() for p in (engine, weights)):
        raise Stop("Local AI files missing. Extract the full Windows ZIP including runtime/local.")
    return engine, weights


@contextlib.contextmanager
def server(folder):
    engine, weights = installation()
    threads = str(min(8, max(1, (os.cpu_count() or 4) // 2)))
    source = folder / "prompt.txt"

    portable = engine.parent / "portable" / engine.name
    recovery = False

    def invoke(prompt):
        # Use the pinned Qwen ChatML template directly in the recovery process.
        if recovery:
            prompt = (
                "<|im_start|>system\nYou are a helpful assistant<|im_end|>\n"
                f"<|im_start|>user\n{prompt}<|im_end|>\n<|im_start|>assistant\n"
            )
        source.write_bytes(prompt.encode("utf-8"))
        binary = portable if recovery and portable.is_file() else engine
        return subprocess.run(
            [
                binary,
                "-m",
                weights.name if weights.parent == binary.parent else weights,
                "-f",
                source,
                "--offline",
                "--no-escape",
                "--no-display-prompt",
                *(["--no-conversation"] if recovery else ["--conversation", "--single-turn"]),
                "--simple-io",
                "--no-warmup",
                "--no-context-shift",
                "--color",
                "off",
                "--temp",
                "0",
                "-c",
                "16384",
                "-n",
                "4096",
                "-t",
                threads,
                "-tb",
                threads,
            ],
            cwd=binary.parent,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=900,
            env={k: v for k, v in os.environ.items() if not k.upper().startswith(("LLAMA_", "GGML_"))},
        )

    def generate(prompt):
        nonlocal threads, recovery
        # Pass the prompt as data, never on the command line or via a shell.
        try:
            result = invoke(prompt)
            if result.returncode in (0xC0000374, 0xC000001D, 0xC0000005) and not recovery:
                # Discard the crashed worker's entire output. No action has been parsed yet.
                recovery = True
                threads = "1"
                console.print(
                    "  Local engine stopped. Restarting once with one CPU thread.", style=ORANGE
                )
                result = invoke(prompt)
        finally:
            source.unlink(missing_ok=True)
        if result.returncode:
            raise Stop(
                f"Local AI exited with code {result.returncode}. Check available RAM and the extracted runtime/local folder."
            )
        text = result.stdout.decode("utf-8").strip().removesuffix("[end of text]").strip()
        if not text:
            raise Stop("Local AI returned no text. Try a smaller task.")
        return text

    generate.context_window = 11500
    generate.model = MODEL.copy()
    yield generate
