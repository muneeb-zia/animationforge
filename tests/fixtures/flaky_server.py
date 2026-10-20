"""A deliberately misbehaving MCP server for gateway resilience tests (real subprocess, real stdio).

Tools: health, echo, slow, crash, write, bad_input, engine_error, env, counter.
No ``from __future__ import annotations`` (the MCP SDK inspects real annotations).
"""

import os
import sys
from pathlib import Path
from typing import Any

import anyio
from mcp.server.mcpserver import Context

from core.errors import ErrorCode
from forge_servers.common.errors import ForgeToolError, guard, invalid
from forge_servers.common.runtime import envelope, make_server, safe_path

app = make_server("flaky", "9.9.9+test", "test fixture")
_calls = {"n": 0}


@app.tool()
@guard
async def health() -> dict[str, Any]:
    return {"status": "healthy", "pid": os.getpid()}


@app.tool()
@guard
async def echo(text: str, number: int = 0) -> dict[str, Any]:
    _calls["n"] += 1
    return {"echo": text, "number": number, "pid": os.getpid(), "outputs": {}, "metrics": {}, "provider_version": "9.9.9+test"}


@app.tool()
@guard
async def slow(ctx: Context, seconds: float) -> dict[str, Any]:
    steps = max(1, int(seconds / 0.1))
    for i in range(steps):
        await ctx.report_progress(i + 1, steps, f"tick {i + 1}")
        await anyio.sleep(seconds / steps)
    return {"slept": seconds, "pid": os.getpid()}


@app.tool()
@guard
async def crash() -> dict[str, Any]:
    os._exit(3)  # the process vanishes mid-call, like an OOM kill


@app.tool()
@guard
async def write(out_path: str, content: str = "hello") -> dict[str, Any]:
    p = safe_path(out_path, argument="out_path")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return envelope({"path": str(p)}, "9.9.9+test", {}, path=str(p))


@app.tool()
@guard
async def bad_input() -> dict[str, Any]:
    raise invalid("that is not allowed")


@app.tool()
@guard
async def engine_error() -> dict[str, Any]:
    raise ForgeToolError(ErrorCode.ENGINE_ERROR, "the engine blew up")


@app.tool()
@guard
async def env() -> dict[str, Any]:
    return {"keys": sorted(os.environ), "allowed": os.environ.get("FORGE_ALLOWED_PATHS", ""), "cwd": str(Path.cwd())}


@app.tool()
@guard
async def secrets_visible() -> dict[str, Any]:
    from core.config import get_settings

    s = get_settings()  # would read the repo .env (and API_KEY from the environment) if isolation failed
    return {"api_key": s.api_key, "database_url": s.database_url}


@app.tool()
@guard
async def counter() -> dict[str, Any]:
    _calls["n"] += 1
    return {"n": _calls["n"], "pid": os.getpid()}


if __name__ == "__main__":
    print("stray stdout from a chatty library", flush=True)  # must not corrupt the protocol
    sys.stderr.write("fixture started\n")
    app.run()
