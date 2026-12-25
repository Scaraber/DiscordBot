"""The process that runs one piece of untrusted Python, started by sandbox.py.

    python -I sandbox_worker.py compile WASM COMPILED
    python -I sandbox_worker.py run COMPILED LIB MEMORY_MB SECONDS   (the code comes in on stdin)

The code runs in a Python that is itself a WebAssembly program. WebAssembly has no way
to reach the computer except through functions handed to it, and those offer a clock, random
numbers, output, and read-only access to Python's own library. There is no network, no
other file, no environment variable and no way to start a program.

This file imports nothing from the bot and must stay that way: this process holds no keys.
"""
from __future__ import annotations

import os
import sys
import threading
from contextlib import suppress

EXIT_OK, EXIT_CODE_FAILED, EXIT_CRASHED, EXIT_TIMEOUT, EXIT_UNUSABLE = 0, 10, 11, 12, 13


def make_engine():
    import wasmtime  # not at the top, so that sandbox.py can read the exit codes without it

    config = wasmtime.Config()
    config.wasm_threads = False
    return wasmtime.Engine(config)


def compile_runtime(wasm: str, compiled: str) -> None:
    import wasmtime

    data = wasmtime.Module.from_file(make_engine(), wasm).serialize()
    with open(compiled, "wb") as file:
        file.write(data)


def limit_process(seconds: int) -> None:
    """A second fence around WebAssembly, where the system has one."""
    try:
        import resource
    except ImportError:              # Windows
        return
    limits = {
        resource.RLIMIT_CORE: 0,
        resource.RLIMIT_FSIZE: 0,                 # cannot write to any file
        resource.RLIMIT_CPU: seconds + 5,
    }
    for limit, value in limits.items():
        with suppress(OSError, ValueError):       # the server's service rules forbid changing them
            resource.setrlimit(limit, (value, value))
    with suppress(OSError):
        os.nice(10)                               # the bot itself goes first


def run(compiled: str, lib: str, memory_mb: int, seconds: int) -> int:
    import wasmtime

    code = sys.stdin.buffer.read().decode("utf-8", errors="replace").replace("\0", "")
    limit_process(seconds)
    engine = make_engine()
    try:
        module = wasmtime.Module.deserialize_file(engine, compiled)
    except wasmtime.WasmtimeError as exc:         # made by another version or for another processor
        print(exc, file=sys.stderr)
        return EXIT_UNUSABLE

    # Ends this process whatever the code is doing, and also when the bot is gone.
    timer = threading.Timer(seconds, os._exit, (EXIT_TIMEOUT,))
    timer.daemon = True
    timer.start()

    store = wasmtime.Store(engine)
    store.set_limits(memory_size=memory_mb * 1024 * 1024, instances=1, memories=1)
    wasi = wasmtime.WasiConfig()
    wasi.argv = ["python", "-I", "-B", "-X", "utf8", "-u", "-c", code]
    wasi.env = [("PYTHONHOME", "/")]
    wasi.preopen_dir(lib, "/lib", False)          # False = read-only
    wasi.inherit_stdout()
    wasi.inherit_stderr()
    store.set_wasi(wasi)
    linker = wasmtime.Linker(engine)
    linker.define_wasi()
    try:
        linker.instantiate(store, module).exports(store)["_start"](store)
    except wasmtime.ExitTrap as stop:
        return EXIT_OK if stop.code == 0 else EXIT_CODE_FAILED
    except (wasmtime.Trap, wasmtime.WasmtimeError):
        return EXIT_CRASHED
    return EXIT_OK


def main() -> None:
    if sys.argv[1] == "compile":
        compile_runtime(*sys.argv[2:4])
        return
    compiled, lib, memory_mb, seconds = sys.argv[2:6]
    code = run(compiled, lib, int(memory_mb), int(seconds))
    sys.stdout.flush()
    os._exit(code)


if __name__ == "__main__":
    main()
