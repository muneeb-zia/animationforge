"""Gateway <-> real MCP server subprocess: sessions, error mapping, timeouts, crashes, sandbox, isolation.

Every test talks to tests/fixtures/flaky_server.py over real stdio — no mocks — because the failure modes
being tested (a process that dies mid-call, a library that prints to stdout, an engine that hangs) are
exactly the ones mocks cannot reproduce.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

import pytest

from core.errors import ErrorCode, ProviderInvocationError, SandboxViolationError
from forge_gateway.manifest import ServerManifest
from forge_gateway.mcp_provider import ManifestProvider, server_environment
from forge_gateway.sessions import pid_alive

pytestmark = pytest.mark.contract
ROOT = Path(__file__).resolve().parents[2]


def manifest(tmp_path: Path, **over) -> ServerManifest:
    base = {
        "name": "flaky", "version": "1.0.0", "transport": "stdio",
        "command": [sys.executable, "-m", "tests.fixtures.flaky_server"],
        "license": {"class": "permissive", "spdx": "MIT"},
        "capabilities": {
            "t.echo": {"tool": "echo", "timeout_s": 30},
            "t.slow": {"tool": "slow", "timeout_s": 0.7, "progress": True},
            "t.slow_ok": {"tool": "slow", "timeout_s": 30, "progress": True},
            "t.crash": {"tool": "crash", "timeout_s": 30},
            "t.write": {"tool": "write", "timeout_s": 30, "path_args": ["out_path"], "output_args": ["out_path"]},
            "t.bad": {"tool": "bad_input"}, "t.engine": {"tool": "engine_error"},
            "t.env": {"tool": "env"}, "t.counter": {"tool": "counter"}, "t.missing": {"tool": "no_such_tool"},
            "t.secrets": {"tool": "secrets_visible"},
        },
        "sandbox": {"allowed_paths": [str(tmp_path / "jobs")]},
        "max_concurrency": 1,
    }
    base.update(over)
    (tmp_path / "jobs").mkdir(exist_ok=True)
    return ServerManifest.model_validate(base)


@pytest.fixture
async def provider(tmp_path):
    p = ManifestProvider(manifest(tmp_path), cwd=ROOT)
    yield p
    await p.aclose()


async def test_lazy_start_discovers_tools_version_and_pid(provider):
    assert provider.session.pid is None  # nothing is spawned until first use
    out = await provider.invoke("t.echo", {"text": "hi", "number": 7})
    assert out["echo"] == "hi" and out["number"] == 7
    assert provider.session.pid and pid_alive(provider.session.pid)
    assert provider.session.server_version == "9.9.9+test"
    assert "echo" in provider.session.tools


async def test_chatty_server_stdout_does_not_corrupt_the_protocol(provider):
    # the fixture prints to stdout at startup; if that reached the wire, initialize() would have failed
    assert (await provider.invoke("t.echo", {"text": "still works"}))["echo"] == "still works"


async def test_calls_from_different_tasks_share_one_process(provider):
    results = await asyncio.gather(*(provider.invoke("t.echo", {"text": str(i)}) for i in range(5)))
    assert len({r["pid"] for r in results}) == 1


async def test_unknown_payload_keys_are_dropped_not_fatal(provider):
    out = await provider.invoke("t.echo", {"text": "x", "speaker": "pip", "slot": 1})  # echo knows neither
    assert out["echo"] == "x"


async def test_error_codes_round_trip(provider):
    with pytest.raises(ProviderInvocationError) as e:
        await provider.invoke("t.bad", {})
    assert e.value.details["code"] == ErrorCode.INVALID_INPUT.value and "not allowed" in str(e.value)
    with pytest.raises(ProviderInvocationError) as e:
        await provider.invoke("t.engine", {})
    assert e.value.details["code"] == ErrorCode.ENGINE_ERROR.value
    with pytest.raises(ProviderInvocationError) as e:  # wrong argument type -> schema validation text
        await provider.invoke("t.echo", {"text": "x", "number": "not-a-number"})
    assert e.value.details["code"] == ErrorCode.INVALID_INPUT.value
    with pytest.raises(ProviderInvocationError) as e:  # tool the server does not have
        await provider.invoke("t.missing", {})
    assert e.value.details["code"] in (ErrorCode.INVALID_INPUT.value, ErrorCode.ENGINE_ERROR.value)
    assert (await provider.invoke("t.echo", {"text": "alive"}))["echo"] == "alive"  # errors don't kill the session


async def test_progress_events_reach_the_callback(provider):
    seen = []
    from forge_gateway import context

    # Start the server WITHOUT a sink first. The SDK delivers progress from a task whose context was copied
    # at session start, so a naive ContextVar lookup would never see a sink set by a *later* call.
    await provider.invoke("t.echo", {"text": "warm up, no sink yet"})
    token = context.progress_sink.set(lambda p, t, m: seen.append((p, t, m)))
    try:
        await provider.invoke("t.slow_ok", {"seconds": 0.5})  # 5 ticks of 0.1 s
    finally:
        context.progress_sink.reset(token)
    assert len(seen) >= 3 and seen[-1][0] == seen[-1][1] and seen[0][2].startswith("tick")


async def test_progress_is_published_as_project_scoped_events_for_the_job_that_asked(provider):
    from core.events import hub
    from forge_gateway import context

    await provider.invoke("t.echo", {"text": "warm"})        # session already running with no job context
    sub = hub.subscribe("proj-42")
    token = context.job_context.set({"project_id": "proj-42", "capability": "t.slow_ok", "provider": "flaky"})
    try:
        await provider.invoke("t.slow_ok", {"seconds": 0.3})
    finally:
        context.job_context.reset(token)
    got = []
    while not sub.empty():
        got.append(await sub.get())
    sub.close()
    assert got and all(e.event_type == "job.progress" and e.payload["project_id"] == "proj-42" for e in got)
    assert got[-1].payload["capability"] == "t.slow_ok" and got[-1].payload["provider"] == "flaky"


async def test_timeout_raises_timeout_and_the_next_call_gets_a_fresh_process(provider):
    await provider.invoke("t.echo", {"text": "warm"})
    first_pid = provider.session.pid
    t0 = time.perf_counter()
    with pytest.raises(ProviderInvocationError) as e:
        await provider.invoke("t.slow", {"seconds": 5})
    assert e.value.details["code"] == ErrorCode.TIMEOUT.value
    assert time.perf_counter() - t0 < 4, "the timeout was not honoured"
    out = await provider.invoke("t.echo", {"text": "after"})
    assert out["pid"] != first_pid and not pid_alive(first_pid)  # the hung process was killed, not leaked


async def test_server_dying_mid_call_is_reported_as_unavailable_and_recovers(provider):
    await provider.invoke("t.echo", {"text": "warm"})
    first = provider.session.pid
    with pytest.raises(ProviderInvocationError) as e:
        await provider.invoke("t.crash", {})
    assert e.value.details["code"] == ErrorCode.ENGINE_UNAVAILABLE.value
    out = await provider.invoke("t.echo", {"text": "reborn"})
    assert out["echo"] == "reborn" and out["pid"] != first


async def test_a_server_that_cannot_start_fails_fast_and_does_not_respawn_storm(tmp_path):
    m = manifest(tmp_path, command=[sys.executable, "-c", "import sys; sys.exit(7)"])
    p = ManifestProvider(m, cwd=ROOT)
    try:
        with pytest.raises(ProviderInvocationError) as e:
            await p.invoke("t.echo", {"text": "x"})
        assert e.value.details["code"] == ErrorCode.ENGINE_UNAVAILABLE.value
        starts = p.session.starts
        t0 = time.perf_counter()
        with pytest.raises(ProviderInvocationError):
            await p.invoke("t.echo", {"text": "x"})
        assert time.perf_counter() - t0 < 0.5 and p.session.starts == starts  # backoff: no new spawn
    finally:
        await p.aclose()


async def test_sandbox_blocks_paths_outside_the_manifest_before_anything_is_spawned(tmp_path):
    p = ManifestProvider(manifest(tmp_path), cwd=ROOT)
    try:
        with pytest.raises(SandboxViolationError):
            await p.invoke("t.write", {"out_path": str(tmp_path / "elsewhere" / "x.txt")})
        assert p.session.pid is None
        ok = await p.invoke("t.write", {"out_path": str(tmp_path / "jobs" / "a" / "x.txt"), "content": "data"})
        assert Path(ok["path"]).read_text() == "data"
    finally:
        await p.aclose()


async def test_outputs_are_described_with_hash_size_and_mime(provider, tmp_path):
    out = await provider.invoke("t.write", {"out_path": str(tmp_path / "jobs" / "note.txt"), "content": "abc"})
    (art,) = out["_artifacts"]
    assert art["name"] == "path" and art["size"] == 3 and art["mime"] == "text/plain"
    import hashlib

    assert art["sha256"] == hashlib.sha256(b"abc").hexdigest()


async def test_empty_output_files_are_rejected(provider, tmp_path):
    with pytest.raises(ProviderInvocationError) as e:
        await provider.invoke("t.write", {"out_path": str(tmp_path / "jobs" / "empty.txt"), "content": ""})
    assert "empty" in str(e.value).lower()


async def test_server_environment_is_scrubbed_of_secrets_but_gets_its_sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("API_KEY", "super-secret")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@host/db")
    monkeypatch.setenv("MINIO_SECRET_KEY", "minio-secret")
    p = ManifestProvider(manifest(tmp_path), cwd=ROOT)
    try:
        out = await p.invoke("t.env", {})
        assert not {"API_KEY", "DATABASE_URL", "MINIO_SECRET_KEY"} & set(out["keys"])
        assert str((tmp_path / "jobs").resolve()).lower() in out["allowed"].lower()
        assert "PATH" in out["keys"] or "Path" in out["keys"]  # the basics still work
    finally:
        await p.aclose()


def test_servers_are_told_the_tier_the_gateway_resolved_not_auto(tmp_path, monkeypatch):
    """A server in a scrubbed environment cannot probe the GPU itself (found on real hardware: it fell back to T0 and
    refused every GPU workflow on a T1 laptop), so the gateway passes down the tier it resolved."""
    from core import config, hardware

    monkeypatch.setenv("WORKER_TIER", "auto")
    monkeypatch.setattr(hardware, "detect_vram_mb", lambda: 4096)
    config.get_settings.cache_clear()
    hardware.worker_tier.cache_clear()
    try:
        p = ManifestProvider(manifest(tmp_path), cwd=ROOT)
        assert server_environment(p.manifest, p.sandbox)["WORKER_TIER"] == "T1"
    finally:
        config.get_settings.cache_clear()
        hardware.worker_tier.cache_clear()


async def test_server_cannot_read_the_dotenv_secrets_through_its_own_settings(tmp_path, monkeypatch):
    """Scrubbing os.environ is not enough if the server's Settings re-reads the repo's .env file."""
    monkeypatch.setenv("API_KEY", "super-secret")
    from core import config

    config.get_settings.cache_clear()
    p = ManifestProvider(manifest(tmp_path), cwd=ROOT)
    try:
        out = await p.invoke("t.secrets", {})
        assert out["api_key"] == "" and out["database_url"] == ""
    finally:
        await p.aclose()
        config.get_settings.cache_clear()


async def test_max_concurrency_one_serialises_calls(provider):
    t0 = time.perf_counter()
    await asyncio.gather(provider.invoke("t.slow_ok", {"seconds": 0.5}), provider.invoke("t.slow_ok", {"seconds": 0.5}))
    assert time.perf_counter() - t0 >= 0.95  # ran back to back, not overlapped


async def test_aclose_terminates_the_server_process(tmp_path):
    p = ManifestProvider(manifest(tmp_path), cwd=ROOT)
    await p.invoke("t.echo", {"text": "x"})
    pid = p.session.pid
    assert pid_alive(pid)
    await p.aclose()
    for _ in range(40):
        if not pid_alive(pid):
            break
        await asyncio.sleep(0.1)
    assert not pid_alive(pid)


def test_a_provider_survives_being_used_from_a_new_event_loop(tmp_path):
    """Test runners and scripts create a fresh loop per call; state bound to a dead loop must be abandoned."""
    p = ManifestProvider(manifest(tmp_path), cwd=ROOT)

    async def once(text):
        return await p.invoke("t.echo", {"text": text})

    first = asyncio.run(once("one"))
    second = asyncio.run(once("two"))
    assert first["echo"] == "one" and second["echo"] == "two"
    asyncio.run(p.aclose())


async def test_health_never_raises_and_reports_pid(provider, tmp_path):
    h = await provider.health()
    assert h["status"] == "healthy" and h["pid"] == provider.session.pid
    dead = ManifestProvider(manifest(tmp_path, command=[sys.executable, "-c", "raise SystemExit(1)"]), cwd=ROOT)
    h = await dead.health()
    assert h["status"] == "unhealthy" and "error" in h
    await dead.aclose()
