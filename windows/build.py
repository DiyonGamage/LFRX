"""Assemble the portable Windows x64 distribution using uv, Python 3.11+ and Zig 0.14.1."""

import argparse
import base64
import hashlib
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = ROOT / "windows"
PYTHON_URL = "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip"
PYTHON_SHA = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
OC_URL = "https://registry.npmjs.org/@opencode/cli-windows-x64/-/cli-windows-x64-2.6.7.tgz"
OC_SHA = "GcyU7j+4Q8SWX3unm+/15bhkp2e82zMCCzvdGmG5zKze8OoqFB4UDuElAtQDwLVEPezRTOd1kTsw5kGzkyQsFg=="


def download(file, url, expected, algorithm):
    file.parent.mkdir(parents=True, exist_ok=True)
    if not file.exists():
        partial = file.with_suffix(".part")
        with urllib.request.urlopen(url, timeout=120) as source, partial.open("wb") as target:
            shutil.copyfileobj(source, target)
        partial.replace(file)
    with file.open("rb") as data:
        digest = hashlib.file_digest(data, algorithm)
    actual = digest.hexdigest() if algorithm == "sha256" else base64.b64encode(digest.digest()).decode()
    if actual != expected:
        raise SystemExit(f"Integrity check failed for {file}. Remove the cached file and try again.")
    return file


def bundle_local(runtime, cache):
    engine = download(
        cache / "llama.zip",
        "https://github.com/ggml-org/llama.cpp/releases/download/b13689/llama-b13689-bin-win-cpu-x64.zip",
        "31a6fbf02585597785f319d1b2a2a28e23af658fb9e9bd67637d7ce36463ed03",
        "sha256",
    )
    weights = download(
        cache / "qwen.gguf",
        "https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/f86cb2c1fa58255f8052cc32aeede1b7482d4361/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf",
        "cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046",
        "sha256",
    )
    local = runtime / "local"
    local.mkdir()
    with zipfile.ZipFile(engine) as archive:
        shared = {
            "llama-completion.exe",
            "llama-completion-impl.dll",
            "llama.dll",
            "llama-common.dll",
            "ggml.dll",
            "ggml-base.dll",
            "ggml-cpu-x64.dll",
            "libomp.dll",
        }
        archive.extract("LICENSE-LLVM-OpenMP", local)
        for name in shared:
            archive.extract(name, local)
            archive.extract(name, local / "portable")
        for name in archive.namelist():
            if name.startswith("ggml-cpu-") and name.endswith(".dll") and name not in shared:
                archive.extract(name, local)
    for name in ("llama.cpp.LICENSE", "Qwen.LICENSE"):
        shutil.copyfile(WINDOWS / name, local / name)
    shutil.copyfile(weights, local / "qwen.gguf")


def build(dest, cache, zig):
    app = dest / "LFRX"
    if app.exists():
        raise SystemExit(f"Choose an empty build directory. Already exists: {app}")
    py = download(cache / "py314.zip", PYTHON_URL, PYTHON_SHA, "sha256")
    oc = download(cache / "opencode.tgz", OC_URL, OC_SHA, "sha512")
    runtime = app / "runtime"
    runtime.mkdir(parents=True)
    bundle_local(runtime, cache)
    with zipfile.ZipFile(py) as archive:
        archive.extractall(runtime)
    (runtime / "python314._pth").write_text("python314.zip\n.\nLib/site-packages\n", encoding="ascii")
    with tarfile.open(oc) as archive, (runtime / "opencode.exe").open("wb") as exe:
        shutil.copyfileobj(archive.extractfile("package/bin/opencode.exe"), exe)
    packages = runtime / "Lib/site-packages"
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--target",
            str(packages),
            "--python-platform",
            "x86_64-pc-windows-msvc",
            "--python-version",
            "3.14",
            "--no-deps",
            "--only-binary",
            ":all:",
            "--require-hashes",
            "-r",
            str(WINDOWS / "requirements.txt"),
        ],
        check=True,
    )
    for name in ("bin", "Scripts"):
        if (packages / name).is_dir():
            shutil.rmtree(packages / name)
    shutil.copytree(
        ROOT / "src/lfrx", packages / "lfrx", ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    for name in ("README.md", "LICENSE", "SECURITY.md"):
        shutil.copyfile(ROOT / name, app / name)
    shutil.copytree(
        ROOT / "benchmarks/paired",
        app / "benchmark",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "run-*"),
    )
    shutil.copytree(ROOT / "docs", app / "docs")
    for name in ("OpenCode.LICENSE", "START HERE.txt", "Start LFRX.cmd"):
        shutil.copyfile(WINDOWS / name, app / name)
    subprocess.run(
        [
            zig,
            "cc",
            "-target",
            "x86_64-windows-gnu",
            "-municode",
            "-Os",
            "-s",
            str(WINDOWS / "launcher.c"),
            "-o",
            str(app / "LFRX.exe"),
        ],
        check=True,
    )
    for obj in app.glob("*.pdb"):
        obj.unlink()
    path = dest / "LFRX-Windows-x64.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for file in sorted(app.rglob("*")):
            if file.is_file():
                archive.write(
                    file,
                    file.relative_to(dest),
                    compress_type=zipfile.ZIP_STORED
                    if file.suffix == ".gguf"
                    else zipfile.ZIP_DEFLATED,
                )
    with path.open("rb") as data:
        digest = hashlib.file_digest(data, "sha256").hexdigest()
    path.with_suffix(".zip.sha256").write_text(f"{digest}  {path.name}\n")
    print(path, digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "build")
    parser.add_argument("--cache", type=Path, default=ROOT / ".downloads")
    parser.add_argument("--zig", default="zig")
    args = parser.parse_args()
    build(args.out.resolve(), args.cache.resolve(), args.zig)
