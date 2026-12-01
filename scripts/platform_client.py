"""Synchronous client for the service-platform MCP server (mcp_server/service_platform.py).

The agent is synchronous and runs in worker threads, while the MCP SDK is async. This module
starts the MCP server as a subprocess once per process, keeps one MCP session open on a
dedicated event-loop thread, and exposes a blocking call(tool, args) -> dict.

PLATFORM_MODE (in .env):
    mcp    (default) talk to the service platform over MCP
    local  call the same tool functions in-process (no subprocess; handy for tests)
If the MCP server cannot be started, the client falls back to local mode and says so in
status(), so a broken integration degrades instead of taking the assistant down.
"""
import asyncio
import json
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "mcp_server" / "service_platform.py"
CALL_TIMEOUT_S = 20
START_TIMEOUT_S = 30


class PlatformError(RuntimeError):
    pass


class _McpConnection:
    def __init__(self):
        self.loop = None
        self.client = None
        self.tools = []
        self._ready = threading.Event()
        self._error = None
        threading.Thread(target=self._thread, name="mcp-platform", daemon=True).start()
        if not self._ready.wait(START_TIMEOUT_S):
            raise PlatformError("MCP service platform did not start in time")
        if self._error:
            raise PlatformError(f"MCP service platform failed to start: {self._error}")

    def _thread(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._main())
        except Exception as e:  # noqa: BLE001
            self._error = self._error or repr(e)
            self._ready.set()

    async def _main(self):
        from mcp import Client
        from mcp.client.stdio import StdioServerParameters
        params = StdioServerParameters(command=sys.executable, args=[str(SERVER)], cwd=str(ROOT),
                                       env={"PYTHONIOENCODING": "utf-8"})
        async with Client(params, read_timeout_seconds=CALL_TIMEOUT_S) as client:
            self.client = client
            self.tools = [t.name for t in (await client.list_tools()).tools]
            self._ready.set()
            await asyncio.Event().wait()  # keep the session open for the life of the process

    def call(self, name, args):
        fut = asyncio.run_coroutine_threadsafe(self.client.call_tool(name, args), self.loop)
        res = fut.result(CALL_TIMEOUT_S)
        if res.is_error:
            msg = " ".join(getattr(c, "text", "") for c in res.content).strip()
            raise PlatformError(msg or f"{name} failed")
        if res.structured_content is not None:
            data = res.structured_content
            # tools returning a dict come back as-is; others are wrapped as {"result": ...}
            return data.get("result", data) if isinstance(data, dict) and set(data) == {"result"} else data
        return json.loads(res.content[0].text)


class _LocalConnection:
    tools = ["lookup_asset", "get_asset", "get_work_order_history", "check_parts", "create_work_order"]

    def __init__(self):
        sys.path.insert(0, str(SERVER.parent))
        import service_platform
        self.mod = service_platform

    def call(self, name, args):
        try:
            return getattr(self.mod, name)(**args)
        except Exception as e:  # ToolError and friends: same contract as the MCP path
            raise PlatformError(f"Error executing tool {name}: {e}") from e


_conn, _mode, _note, _lock = None, None, "", threading.Lock()


def _connect():
    global _conn, _mode, _note
    with _lock:
        if _conn is None:
            want = os.environ.get("PLATFORM_MODE", "mcp").lower()
            if want == "mcp":
                try:
                    _conn, _mode = _McpConnection(), "mcp"
                    _note = f"connected over MCP (stdio) · tools: {', '.join(_conn.tools)}"
                except Exception as e:  # noqa: BLE001
                    _conn, _mode = _LocalConnection(), "local-fallback"
                    _note = f"MCP unavailable ({e}); using the in-process backend"
            else:
                _conn, _mode, _note = _LocalConnection(), "local", "in-process backend (PLATFORM_MODE=local)"
    return _conn


def call(tool, **args):
    """Call a service-platform tool and return its JSON result. Raises PlatformError on failure."""
    return _connect().call(tool, {k: v for k, v in args.items() if v is not None})


def status():
    _connect()
    return {"mode": _mode, "detail": _note}
