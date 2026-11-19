"""Contract tests for the shipped forge-* MCP servers (architecture §17), against real engines.

* ``tools/list`` matches the manifest, and matches the committed snapshot (drift detection);
* every tool rejects bad input with INVALID_INPUT and survives it;
* health works; outputs are reachable files with the right MIME; a second identical request is a cache hit.

Kokoro/Rhubarb-dependent tests skip themselves when those engines are not installed
(``python scripts/fetch_models.py`` installs them).
"""

from __future__ import annotations

import hashlib
import json
import wave
from pathlib import Path

import pytest

from core.errors import ErrorCode, ProviderInvocationError, SandboxViolationError
from core.modelstore import find_rhubarb
from forge_gateway.cache import ResultCache
from forge_gateway.circuit import BreakerBoard
from forge_gateway.manifest import ServerManifest, load_manifests
from forge_gateway.mcp_provider import ManifestProvider
from forge_gateway.registry import MCPRegistry
from forge_gateway.router import MCPRouter
from forge_servers.audio.kokoro_engine import KokoroEngine
from scripts.snapshot_tools import snapshot_path
from services.render.ffmpeg import ffmpeg_available, run_ffmpeg

pytestmark = pytest.mark.contract
needs_kokoro = pytest.mark.skipif(not KokoroEngine.status()["available"], reason="Kokoro not installed")
needs_rhubarb = pytest.mark.skipif(find_rhubarb() is None, reason="Rhubarb not installed")
needs_ffmpeg = pytest.mark.skipif(not ffmpeg_available(), reason="ffmpeg missing")


def manifests_for(data_dir: Path) -> dict[str, ServerManifest]:
    from forge_gateway.manifest import default_variables

    return {m.name: m for m in load_manifests(variables={**default_variables(), "DATA_DIR": str(data_dir)})}


@pytest.fixture
def work(tmp_path) -> Path:
    d = tmp_path / "data" / "projects" / "p1"
    d.mkdir(parents=True)
    return d


@pytest.fixture
async def audio(tmp_path, work):
    p = ManifestProvider(manifests_for(tmp_path / "data")["forge-audio"])
    yield p
    await p.aclose()


@pytest.fixture
async def assembly(tmp_path, work):
    p = ManifestProvider(manifests_for(tmp_path / "data")["forge-assembly"])
    yield p
    await p.aclose()


SERVERS = ["forge-audio", "forge-assembly", "forge-blender", "forge-comfy", "forge-motion", "forge-plates", "forge-previs"]


def ok_statuses(server) -> tuple[str, ...]:
    """forge-blender is honest about a missing engine: without Blender its health is 'unhealthy'."""
    from core.blender import find_blender

    if server.name == "forge-blender" and not find_blender().supported:
        return ("unhealthy",)
    from core.godot import find_godot

    if server.name == "forge-previs" and not find_godot().supported:
        return ("unhealthy",)
    if server.name == "forge-comfy":  # healthy / degraded (engine but no weights) / unhealthy (no engine): all honest
        return ("healthy", "degraded", "unhealthy")
    return ("healthy", "degraded")


@pytest.fixture(params=SERVERS)
async def server(request, tmp_path, work):
    p = ManifestProvider(manifests_for(tmp_path / "data")[request.param])
    yield p
    await p.aclose()


# ── tools/list vs manifest vs snapshot ──────────────────


async def test_every_manifest_capability_maps_to_a_real_tool_with_matching_arguments(server):
    snap = await server.snapshot()
    tools = {t["name"]: t for t in snap["tools"]}
    for capability, spec in server.manifest.capabilities.items():
        assert spec.tool in tools, f"{server.name}: capability {capability} -> missing tool {spec.tool}"
        props = set(tools[spec.tool]["input_schema"].get("properties", {}))
        for arg in [*spec.output_args, *spec.content_args]:
            assert arg in props, f"{capability}: '{arg}' is not an argument of {spec.tool}"
        for pattern in spec.path_args:
            assert pattern.split(".")[0] in props, f"{capability}: path arg '{pattern}' not in {spec.tool}"
    health = server.manifest.healthcheck.tool
    assert health in tools
    orphans = set(tools) - {s.tool for s in server.manifest.capabilities.values()} - {health, "list_voices"}
    assert not orphans, f"{server.name} exposes tools no capability uses: {orphans}"


async def test_live_tools_list_matches_the_committed_snapshot(server):
    path = snapshot_path(server.name)
    assert path.exists(), "no snapshot: run python scripts/snapshot_tools.py --update"
    live = json.loads(json.dumps(await server.snapshot(), sort_keys=True))
    assert live == json.loads(path.read_text(encoding="utf-8")), (
        f"{server.name}'s tool schemas drifted from {path.name}; if intended, run scripts/snapshot_tools.py --update")


async def test_health_reports_status_pid_tier_and_a_version(server):
    h = await server.health()
    assert h["status"] in ok_statuses(server) and isinstance(h["pid"], int)
    assert h["tier"] in ("T0", "T1", "T2", "T3") and h["provider_version"]
    assert server.session.server_version == h["provider_version"]


async def test_every_capability_rejects_empty_and_ill_typed_input_with_invalid_input(server):
    for capability, spec in server.manifest.capabilities.items():
        required = [t for t in (await server.snapshot())["tools"] if t["name"] == spec.tool][0]["input_schema"].get("required", [])
        if not required:
            continue
        with pytest.raises(ProviderInvocationError) as e:  # missing required arguments
            await server.invoke(capability, {})
        assert e.value.details["code"] == ErrorCode.INVALID_INPUT.value, capability
    # the server is still healthy after being fed garbage
    assert (await server.health())["status"] in ok_statuses(server)


async def test_paths_outside_the_sandbox_are_refused_before_they_reach_the_server(server, tmp_path):
    outside = str(tmp_path / "not-allowed" / "x.wav")
    for capability, spec in server.manifest.capabilities.items():
        if spec.output_args:
            with pytest.raises(SandboxViolationError):
                await server.invoke(capability, {spec.output_args[0]: outside})
            break


# ── forge-audio, real engines ───────────────────────────


def wav_info(path: str) -> tuple[int, int, float]:
    with wave.open(path, "rb") as w:
        return w.getnchannels(), w.getframerate(), w.getnframes() / w.getframerate()


@needs_kokoro
@needs_ffmpeg
async def test_synthesize_writes_a_44k_mono_wav_with_correct_metadata(audio, work):
    out = await audio.invoke("voice.synthesize", {
        "text": "Hello from the contract test.", "voice": "female", "slot": 0, "out_path": str(work / "a.wav")})
    ch, rate, secs = wav_info(out["path"])
    assert (ch, rate) == (1, 44100) and 0.8 < secs < 6 and abs(secs - out["duration"]) < 0.05
    assert out["engine"] == "kokoro" and out["voice_id"] == "af_heart"
    (art,) = out["_artifacts"]
    assert art["mime"] == "audio/wav" and art["size"] > 10_000
    assert art["sha256"] == hashlib.sha256(Path(out["path"]).read_bytes()).hexdigest()
    assert out["provider_version"].startswith("0.3.0+kokoro")


@needs_kokoro
@needs_ffmpeg
async def test_different_slots_give_different_voices_and_the_same_slot_is_repeatable(audio, work):
    async def say(slot, name):
        r = await audio.invoke("voice.synthesize", {"text": "Same words.", "voice": "male", "slot": slot,
                                                    "out_path": str(work / name)})
        return r["voice_id"], Path(r["path"]).read_bytes()

    v0, b0 = await say(0, "s0.wav")
    v1, b1 = await say(1, "s1.wav")
    v0b, b0b = await say(0, "s0b.wav")
    assert v0 != v1 and v0 == v0b
    assert b0 != b1, "two characters must not sound the same"
    # ONNX inference is not bit-reproducible (thread scheduling changes float summation order), so the
    # guarantee is "same voice, same length to within a few ms"; byte-stable repeats come from the result
    # cache (see test_identical_synthesis_is_served_from_the_cache_...).
    assert abs(len(b0) - len(b0b)) < 0.05 * 44100 * 2


@needs_kokoro
async def test_unknown_voice_and_oversized_text_are_invalid_input(audio, work):
    with pytest.raises(ProviderInvocationError) as e:
        await audio.invoke("voice.synthesize", {"text": "hi", "voice": "nobody", "out_path": str(work / "x.wav")})
    assert e.value.details["code"] == "INVALID_INPUT"
    with pytest.raises(ProviderInvocationError) as e:
        await audio.invoke("voice.synthesize", {"text": "word " * 400, "out_path": str(work / "y.wav")})
    assert e.value.details["code"] == "INVALID_INPUT" and "limit" in str(e.value)


@needs_kokoro
@needs_ffmpeg
async def test_identical_synthesis_is_served_from_the_cache_with_the_file_restored(tmp_path, work):
    """Editing one dialogue line should cost one synthesis, not twelve."""
    manifest = manifests_for(tmp_path / "data")["forge-audio"]
    provider = ManifestProvider(manifest)
    reg = MCPRegistry(commercial_mode=True)
    reg.register(provider)
    router = MCPRouter(reg, breakers=BreakerBoard(), cache=ResultCache(tmp_path / "cache"))
    try:
        payload = {"text": "Cache me if you can.", "voice": "male", "slot": 0}
        first = await router.invoke("voice.synthesize", {**payload, "out_path": str(work / "one.wav")})
        second = await router.invoke("voice.synthesize", {**payload, "out_path": str(work / "two.wav")})
        assert first.get("_cache") != "hit" and second["_cache"] == "hit"
        assert Path(second["path"]) == work / "two.wav" and (work / "two.wav").read_bytes() == (work / "one.wav").read_bytes()
        assert router.stats()["forge-audio"]["calls"] == 1 and router.stats()["forge-audio"]["cache_hits"] == 1
    finally:
        await provider.aclose()


@needs_kokoro
@needs_rhubarb
@needs_ffmpeg
async def test_lipsync_returns_a_versioned_contiguous_viseme_document(audio, work):
    line = await audio.invoke("voice.synthesize", {"text": "The quick brown fox jumps.", "voice": "male",
                                                   "out_path": str(work / "l.wav")})
    out = await audio.invoke("lipsync.visemes", {"wav_path": line["path"], "out_path": str(work / "l.json"),
                                                 "text": "The quick brown fox jumps."})
    doc = json.loads(Path(out["path"]).read_text(encoding="utf-8"))
    assert doc["schema"] == "animationforge.visemes/1" and doc["engine"].startswith("rhubarb-")
    cues = doc["cues"]
    assert cues and cues[0]["start"] == 0 and {c["shape"] for c in cues} <= set("ABCDEFGHX")
    assert all(abs(a["end"] - b["start"]) < 1e-3 for a, b in zip(cues, cues[1:], strict=False))
    assert abs(doc["duration"] - line["duration"]) < 0.2
    assert out["_artifacts"][0]["mime"] == "application/json"


@needs_ffmpeg
async def test_mix_normalises_to_the_loudness_target(audio, work):
    from services.audio import music

    music.write_wav(work / "m.wav", music.generate_music(6.0, "calm", 100, 1))
    out = await audio.invoke("audio.mix", {"out_path": str(work / "mix.wav"), "duration": 6.0,
                                           "music_path": str(work / "m.wav"), "voice_clips": [], "target": "web"})
    after = out["metrics"]["output"]
    assert out["metrics"]["normalised"] is True and abs(after["integrated_lufs"] - (-14.0)) < 1.0
    assert after["true_peak_dbtp"] <= -1.0
    broadcast = await audio.invoke("audio.mix", {"out_path": str(work / "mix2.wav"), "duration": 6.0,
                                                 "music_path": str(work / "m.wav"), "voice_clips": [], "target": "broadcast"})
    assert abs(broadcast["metrics"]["output"]["integrated_lufs"] - (-23.0)) < 1.0


@needs_ffmpeg
async def test_mixing_digital_silence_is_not_an_error_but_is_flagged(audio, work):
    out = await audio.invoke("audio.mix", {"out_path": str(work / "silent.wav"), "duration": 3.0})
    assert out["metrics"]["normalised"] is False and Path(out["path"]).stat().st_size > 1000


@needs_ffmpeg
async def test_music_is_deterministic_for_a_seed(audio, work):
    # 'calm' is a low-density mood, the only kind where the MVP generator actually consumes its seed. For
    # denser moods the seed has no effect (known MVP limitation: see docs/PRODUCT_ROADMAP.md, music variety).
    args = {"duration": 6.0, "mood": "calm", "tempo": 100}
    a = await audio.invoke("music.generate", {**args, "out_path": str(work / "a.wav"), "seed": 7})
    b = await audio.invoke("music.generate", {**args, "out_path": str(work / "b.wav"), "seed": 7})
    c = await audio.invoke("music.generate", {**args, "out_path": str(work / "c.wav"), "seed": 8})
    assert Path(a["path"]).read_bytes() == Path(b["path"]).read_bytes() != Path(c["path"]).read_bytes()


# ── forge-assembly, real ffmpeg ─────────────────────────


def make_clip(path: Path, seconds: float = 2.0, tone: int | None = 440, size: str = "320x180") -> None:
    args = ["-f", "lavfi", "-i", f"testsrc=s={size}:r=15:d={seconds}"]
    if tone is not None:
        args += ["-f", "lavfi", "-i", f"sine=f={tone}:d={seconds}"]
    else:
        args += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono"]
    run_ffmpeg([*args, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)])


@needs_ffmpeg
async def test_assemble_cut_and_dissolve_have_the_expected_durations_and_mime(assembly, work):
    clips = []
    for i, tone in enumerate((440, 550, 660)):
        make_clip(work / f"c{i}.mp4", 2.5, tone)
        clips.append(str(work / f"c{i}.mp4"))
    cut = await assembly.invoke("assemble.film", {"shots": clips, "out_path": str(work / "cut.mp4")})
    assert abs(cut["duration"] - 7.5) < 0.2 and cut["_artifacts"][0]["mime"] == "video/mp4"
    dis = await assembly.invoke("assemble.film", {"shots": clips, "out_path": str(work / "dis.mp4"),
                                                  "transition": "dissolve:0.5"})
    assert abs(dis["duration"] - 6.5) < 0.2  # each 0.5 s dissolve overlaps neighbouring shots
    qc = await assembly.invoke("qc.check", {"video": dis["path"], "expect_duration": 6.5})
    assert qc["status"] in ("pass", "warn")  # synthetic tones are quiet: loudness may warn, nothing may fail


@needs_ffmpeg
async def test_per_join_transitions_keep_the_film_in_sync_with_its_soundtrack(assembly, work):
    """Phase 2: cut + dissolve mixed per join, and the total length stays the sum of the shots."""
    clips = []
    for i, tone in enumerate((440, 550, 660)):
        make_clip(work / f"j{i}.mp4", 2.0, tone)
        clips.append(str(work / f"j{i}.mp4"))
    out = await assembly.invoke("assemble.film", {"shots": clips, "out_path": str(work / "joins.mp4"),
                                                  "transitions": ["cut", "dissolve:0.4"]})
    assert abs(out["duration"] - 6.0) < 0.15  # no overlap shortening: shot starts match the timeline
    with pytest.raises(Exception, match="one entry per join"):
        await assembly.invoke("assemble.film", {"shots": clips, "out_path": str(work / "bad.mp4"),
                                                "transitions": ["cut"]})


@needs_ffmpeg
async def test_assemble_normalises_clips_of_different_sizes(assembly, work):
    make_clip(work / "big.mp4", 2.0, 440, "640x360")
    make_clip(work / "small.mp4", 2.0, 440, "320x180")
    out = await assembly.invoke("assemble.film", {"shots": [str(work / "big.mp4"), str(work / "small.mp4")],
                                                  "out_path": str(work / "mixed_sizes.mp4")})
    qc = await assembly.invoke("qc.check", {"video": out["path"]})
    assert qc["status"] != "fail" and "640x360" in next(c for c in qc["checks"] if c["name"] == "video_stream")["detail"]


@needs_ffmpeg
async def test_qc_flags_an_intentionally_silent_file(assembly, work):
    make_clip(work / "silent.mp4", 3.0, tone=None)
    qc = await assembly.invoke("qc.check", {"video": str(work / "silent.mp4")})
    assert qc["status"] == "fail"
    bad = next(c for c in qc["checks"] if c["name"] == "audio_silence")
    assert bad["status"] == "fail" and "silent" in bad["detail"].lower()
    # ...and is happy when the film legitimately has no audio
    assert next(c for c in (await assembly.invoke("qc.check", {"video": str(work / "silent.mp4"), "expect_audio": False}))["checks"]
                if c["name"] == "audio_silence")["status"] == "pass"


@needs_ffmpeg
async def test_qc_fails_a_corrupt_file_and_writes_the_report_when_asked(assembly, work):
    (work / "bad.mp4").write_bytes(b"not a video" * 100)
    out = await assembly.invoke("qc.check", {"video": str(work / "bad.mp4"), "out_path": str(work / "r.json")})
    assert out["status"] == "fail"
    assert json.loads((work / "r.json").read_text())["status"] == "fail"


@needs_ffmpeg
async def test_mux_thumbnail_and_captions_outputs_are_valid(assembly, work):
    make_clip(work / "v.mp4", 3.0, tone=None)
    run_ffmpeg(["-f", "lavfi", "-i", "sine=f=300:d=3", str(work / "a.wav")])
    mux = await assembly.invoke("video.mux", {"video": str(work / "v.mp4"), "audio": str(work / "a.wav"),
                                              "out_path": str(work / "muxed.mp4")})
    assert abs(mux["duration"] - 3.0) < 0.3 and mux["_artifacts"][0]["mime"] == "video/mp4"
    thumb = await assembly.invoke("video.thumbnail", {"video": mux["path"], "out_path": str(work / "t.png"), "t": 1.0})
    assert thumb["_artifacts"][0]["mime"] == "image/png"
    cap = await assembly.invoke("captions.generate", {"lines": [{"start": 0, "end": 2, "text": "Hi"}],
                                                      "out_path": str(work / "c.srt"), "format": "srt"})
    assert cap["_artifacts"][0]["mime"] == "application/x-subrip" and cap["cues"] == 1
    with pytest.raises(ProviderInvocationError) as e:  # bad timing is a caller error
        await assembly.invoke("captions.generate", {"lines": [{"start": 5, "end": 1, "text": "x"}],
                                                    "out_path": str(work / "bad.srt")})
    assert e.value.details["code"] == "INVALID_INPUT"
