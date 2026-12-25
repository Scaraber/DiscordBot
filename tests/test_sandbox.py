"""Hostile code must stay inside. These run the real sandbox (downloaded once, 15 MB)."""
import asyncio
import os
import time

import pytest

from discordbot.config import Config, SandboxConfig
from discordbot.sandbox import Output, Sandbox, SandboxError, verify, worker_env
from discordbot.tools import build_tools
from discordbot.tools.code import build_code_tools, describe


@pytest.fixture
async def sandbox():
    box = Sandbox(SandboxConfig(timeout_seconds=5))
    try:
        await box.prepare()
    except SandboxError as exc:
        if os.getenv("CI"):
            raise
        pytest.skip(f"no sandbox here: {exc}")
    return box


async def test_runs_python(sandbox):
    result = await sandbox.run("import math, json\nprint(json.dumps({'é': math.comb(50, 25)}, ensure_ascii=False))")
    assert (result.status, result.output) == ("ok", '{"é": 126410606437752}\n')


async def test_errors_are_shown(sandbox):
    result = await sandbox.run("print('before')\n1/0")
    assert result.status == "error"
    assert "before" in result.output and "ZeroDivisionError" in result.output


async def test_runs_share_nothing(sandbox):
    await sandbox.run("import builtins; builtins.left = 1")
    assert (await sandbox.run("print(left)")).status == "error"


@pytest.mark.parametrize("attempt", [
    "print(open('/etc/passwd').read())",
    r"print(open(r'C:\Windows\win.ini').read())",
    "print(open('/lib/../../python.wasm', 'rb').read(9))",
    "print(open('/lib/../python.wasm', 'rb').read(9))",
    "print(__import__('os').listdir('/'))",
    "print(__import__('os').listdir('/lib/..'))",
    "open('/lib/planted.py', 'w').write('x')",
    "open('/lib/python3.15/os.py', 'a').write('x')",
    "__import__('os').remove('/lib/python3.15/os.py')",
    "__import__('os').symlink('/etc', '/lib/etc')",
    "__import__('os').system('echo reached')",
    "print(__import__('subprocess').run(['echo', 'reached']))",
    "__import__('os').fork()",
    "import socket; socket.create_connection(('1.1.1.1', 80), 2); print('reached')",
    "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:4000').read())",
    "import ctypes; ctypes.string_at(0)",
    "import threading; threading.Thread(target=print).start()",
])
async def test_cannot_reach_the_computer(sandbox, attempt):
    result = await sandbox.run(attempt)
    assert result.status == "error", result
    assert "Error" in result.output


async def test_sees_no_keys_or_arguments(sandbox, monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "discord-secret")
    result = await sandbox.run("import os, sys; print(dict(os.environ), sys.argv)")
    assert result.output.strip() == "{'PYTHONHOME': '/'} ['-c']"
    assert set(worker_env()) <= {"SYSTEMROOT", "WINDIR"}


@pytest.mark.parametrize("code", ["while True: pass", "import time; time.sleep(3600)", "print(9 ** 9 ** 9)"])
async def test_endless_code_is_stopped(sandbox, code):
    started = time.monotonic()
    result = await sandbox.run("print('started')\n" + code)
    assert result.status == "timeout" and "started" in result.output
    assert time.monotonic() - started < 12


async def test_memory_is_limited(sandbox):
    result = await sandbox.run("x = []\nwhile True: x.append(bytearray(10_000_000))")
    assert result.status == "error" and "MemoryError" in result.output


async def test_flood_of_output_is_stopped(sandbox):
    result = await sandbox.run("while True: print('x' * 10_000)")
    assert result.status == "too much output"
    assert len(result.output) < 5000


async def test_crashing_the_interpreter_is_contained(sandbox):
    result = await sandbox.run("import sys; sys.setrecursionlimit(10**9)\nclass A:\n  def __repr__(s): return repr(s)\nrepr(A())")
    assert result.status in ("crashed", "error")
    assert (await sandbox.run("print(1)")).output == "1\n"


async def test_a_stale_compiled_file_is_replaced(sandbox):
    sandbox._compiled.write_bytes(b"from another computer")
    assert (await sandbox.run("print(1)")).output == "1\n"


async def test_waits_for_a_free_slot_and_cancel_ends_the_process(sandbox):
    sandbox._slots = asyncio.Semaphore(1)
    endless = asyncio.create_task(sandbox.run("while True: pass"))
    await asyncio.sleep(1)
    endless.cancel()
    with pytest.raises(asyncio.CancelledError):
        await endless
    assert (await asyncio.wait_for(sandbox.run("print(1)"), 4)).output == "1\n"


def test_a_changed_download_is_refused(tmp_path):
    (tmp_path / "python.zip").write_bytes(b"something else")
    with pytest.raises(OSError, match="not the expected file"):
        verify(tmp_path / "python.zip")


def test_output_keeps_start_and_end():
    output = Output(10)
    for chunk in (b"abc", b"defgh", b"ijklmnop"):
        output.add(chunk)
    assert output.text() == "abcde\n[... 6 bytes left out ...]\nlmnop"


async def test_tool_reports_problems_in_words(monkeypatch):
    box = Sandbox(SandboxConfig())

    async def broken(code):
        raise SandboxError("no sandbox")

    monkeypatch.setattr(box, "run", broken)
    (tool,) = build_code_tools(box)
    assert "can't be run right now: no sandbox" in (await tool.handler({"code": "print(1)"}))["content"][0]["text"]
    assert "too long" in (await tool.handler({"code": "x" * 30_000}))["content"][0]["text"]
    assert "Use print()" in describe("ok", "", box.cfg)


def test_switched_off_means_no_tool():
    names = [t.name for t in build_tools("c", personas=None, sessions=None, history=None, skills=None)]
    assert "web_search" in names and "run_python" not in names
    assert Config().sandbox.enabled
