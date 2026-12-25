"""Runs Python written in a chat, away from this computer.

Anyone who can write to the bot can make it run code, so the code is treated as hostile:

  1. It runs in a Python compiled to WebAssembly, which can only compute and print
     (see sandbox_worker.py). Nothing has to be installed for this, on Windows or Linux.
  2. That runs in a process of its own, without the bot's keys, and never twice in the same one.
  3. Time, memory, output and the number of runs at once are limited.

The WebAssembly Python is downloaded once (15 MB), checked against the hash below, and
compiled for this computer. Both stay in data/runtime/sandbox.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from importlib import metadata, util
from pathlib import Path

from .sandbox_worker import EXIT_CODE_FAILED, EXIT_CRASHED, EXIT_OK, EXIT_TIMEOUT, EXIT_UNUSABLE
from .settings import RUNTIME_DIR

log = logging.getLogger(__name__)

PYTHON = "3.15.3"
# CPython's WASI builds, made by the core developer who maintains Python's WASI support
URL = f"https://github.com/brettcannon/cpython-wasi-build/releases/download/v{PYTHON}/python-{PYTHON}-wasi_sdk-33.zip"
SHA256 = "5c16423350e8ea3fc91d197ba17a3bff79e3ff17e4378c8e47f8f69be277ae09"

WORKER = Path(__file__).with_name("sandbox_worker.py")
SANDBOX_DIR = RUNTIME_DIR / "sandbox"
MAX_CODE_CHARS = 20_000
MAX_OUTPUT_BYTES = 1_000_000        # a program that prints more is stopped


class SandboxError(Exception):
    """The sandbox itself doesn't work; says why in words for the chat."""


@dataclass(frozen=True)
class Result:
    status: str          # "ok" | "error" | "crashed" | "timeout" | "too much output"
    output: str


class Sandbox:
    def __init__(self, cfg, folder: Path = SANDBOX_DIR) -> None:
        self.cfg = cfg                        # config.SandboxConfig
        self._folder = folder / PYTHON
        self._slots = asyncio.Semaphore(max(1, cfg.max_parallel))
        self._preparing = asyncio.Lock()
        self._ready = False

    # ------------------------------------------------------------ getting ready
    @property
    def _compiled(self) -> Path:
        return self._folder / f"python-{metadata.version('wasmtime')}.cwasm"

    async def prepare(self) -> None:
        """Download and compile what is missing. Tried again on the next use if it fails."""
        async with self._preparing:
            if self._ready:
                return
            if util.find_spec("wasmtime") is None:
                raise SandboxError("the wasmtime library is not installed (uv sync, or pip install -r requirements.txt)")
            try:
                await asyncio.to_thread(self._prepare)
            except (OSError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
                log.warning("the code sandbox could not be set up: %s", exc)
                raise SandboxError("the sandbox could not be set up; details are in the bot's log") from exc
            self._ready = True
            log.info("code sandbox ready (Python %s)", PYTHON)

    def _prepare(self) -> None:
        if not (self._folder / "python.wasm").is_file():
            log.info("downloading Python for the code sandbox (15 MB, once)")
            self._folder.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with tempfile.TemporaryDirectory(dir=self._folder.parent) as tmp:
                archive, unpacked = Path(tmp) / "python.zip", Path(tmp) / "python"
                with urllib.request.urlopen(URL, timeout=60) as response, archive.open("wb") as file:
                    shutil.copyfileobj(response, file)
                verify(archive)
                with zipfile.ZipFile(archive) as contents:
                    contents.extractall(unpacked)
                shutil.rmtree(self._folder, ignore_errors=True)
                unpacked.rename(self._folder)
        if not self._compiled.is_file():
            partial = self._compiled.with_suffix(".partial")
            subprocess.run([sys.executable, "-I", str(WORKER), "compile", str(self._folder / "python.wasm"), str(partial)],
                           env=worker_env(), check=True, timeout=300, stdin=subprocess.DEVNULL, **window_flags())
            partial.replace(self._compiled)

    # ------------------------------------------------------------------ running
    async def run(self, code: str) -> Result:
        await self.prepare()
        async with self._slots:
            code_exit, output, flooded = await self._run_once(code)
            if code_exit == EXIT_UNUSABLE:         # e.g. the data folder moved to another computer
                log.info("compiling the sandbox again for this computer")
                self._compiled.unlink(missing_ok=True)
                self._ready = False
                await self.prepare()
                code_exit, output, flooded = await self._run_once(code)
        if flooded:
            return Result("too much output", output)
        status = {EXIT_OK: "ok", EXIT_CODE_FAILED: "error", EXIT_TIMEOUT: "timeout", EXIT_CRASHED: "crashed"}.get(code_exit)
        if status is None and code_exit is not None and code_exit < 0:
            status = "crashed"                     # stopped by a signal
        if status is None:
            log.error("the sandbox process failed (exit %s): %s", code_exit, output[-500:])
            raise SandboxError("the sandbox process failed; details are in the bot's log")
        return Result(status, output)

    async def _run_once(self, code: str) -> tuple[int | None, str, bool]:
        seconds = int(self.cfg.timeout_seconds)
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-I", str(WORKER), "run", str(self._compiled), str(self._folder / "lib"),
            str(int(self.cfg.memory_mb)), str(seconds),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=worker_env(), cwd=self._folder, **window_flags())
        output = Output(int(self.cfg.max_output_chars))
        try:
            # The process ends itself on time; this is for when it can't.
            async with asyncio.timeout(seconds + 10):
                try:
                    process.stdin.write(code.encode("utf-8", errors="replace"))
                    await process.stdin.drain()
                    process.stdin.close()
                except (BrokenPipeError, ConnectionResetError):
                    pass                           # it ended early; the exit code says why
                while chunk := await process.stdout.read(65536):
                    output.add(chunk)
                    if output.total > MAX_OUTPUT_BYTES:
                        return None, output.text(), True
                return await process.wait(), output.text(), False
        except TimeoutError:
            return EXIT_TIMEOUT, output.text(), False
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()


class Output:
    """Keeps the start and the end of what was printed, never all of it."""

    def __init__(self, limit: int) -> None:
        self._half = max(1, limit // 2)
        self._head = b""
        self._tail = b""
        self.total = 0

    def add(self, chunk: bytes) -> None:
        self.total += len(chunk)
        room = self._half - len(self._head)
        self._head += chunk[:room]
        self._tail = (self._tail + chunk[room:])[-self._half:]

    def text(self) -> str:
        left_out = self.total - len(self._head) - len(self._tail)
        gap = f"\n[... {left_out} bytes left out ...]\n".encode() if left_out else b""
        return (self._head + gap + self._tail).decode("utf-8", errors="replace").replace("\r\n", "\n")


def verify(archive: Path) -> None:
    with archive.open("rb") as file:
        found = hashlib.file_digest(file, "sha256").hexdigest()
    if found != SHA256:
        raise OSError(f"the downloaded sandbox is not the expected file (sha256 {found})")


def worker_env() -> dict[str, str]:
    """Nothing of the bot's environment, which holds the keys. Windows can't start Python without these."""
    return {name: os.environ[name] for name in ("SYSTEMROOT", "WINDIR") if name in os.environ}


def window_flags() -> dict:
    if sys.platform != "win32":
        return {}
    return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS}
