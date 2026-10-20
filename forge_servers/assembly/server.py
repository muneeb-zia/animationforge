"""forge-assembly MCP server (architecture §10): mux, thumbnails, captions, concat/transitions, QC.

Tools: health, mux, thumbnail, build_captions, assemble, qc.

NOTE: no ``from __future__ import annotations`` here — the MCP SDK inspects real annotations (see audio).
"""

import json
import os
import subprocess
import time
from functools import cache
from typing import Any

import anyio
from mcp.server.mcpserver import Context

from core.errors import ErrorCode
from core.hardware import worker_tier
from forge_servers.assembly import captions
from forge_servers.assembly import qc as qcmod
from forge_servers.common.errors import ForgeToolError, guard, invalid
from forge_servers.common.ffmpeg import capture, ffmpeg_exe, last_time, run_ffmpeg
from forge_servers.common.runtime import envelope, make_server, safe_path
from services.render.ffmpeg import probe_duration

SERVER_VERSION = "0.1.0"
MAX_CLIPS = 200
XFADE = {"dissolve": "fade", "fade": "fadeblack", "wipe": "wipeleft"}


@cache
def ffmpeg_version() -> str:
    try:
        out = subprocess.run([ffmpeg_exe(), "-version"], capture_output=True, text=True, timeout=10).stdout
        return out.split()[2] if out.startswith("ffmpeg version") else "unknown"
    except Exception:
        return "unavailable"


VERSION = f"{SERVER_VERSION}+ffmpeg-{ffmpeg_version()}"
app = make_server("forge-assembly", VERSION, "Mux, concat with transitions, captions and quality control.")


@app.tool()
@guard
async def health() -> dict[str, Any]:
    ver = ffmpeg_version()
    return {"status": "healthy" if ver != "unavailable" else "unhealthy", "pid": os.getpid(),
            "provider_version": VERSION, "tier": worker_tier().name, "engines": {"ffmpeg": {"version": ver}}}


@app.tool()
@guard
async def mux(video: str, audio: str, out_path: str) -> dict[str, Any]:
    """Combine a silent video with an audio track (video is stream-copied, audio becomes AAC)."""
    v = safe_path(video, must_exist=True, argument="video")
    a = safe_path(audio, must_exist=True, argument="audio")
    out = safe_path(out_path, argument="out_path")
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    def run() -> float:
        run_ffmpeg(["-i", str(v), "-i", str(a), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)])
        return probe_duration(str(out))

    duration = await anyio.to_thread.run_sync(run)
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 3)},
                    path=str(out), duration=duration)


@app.tool()
@guard
async def thumbnail(video: str, out_path: str, t: float = 1.0) -> dict[str, Any]:
    """One frame of *video* at *t* seconds as an image (PNG/JPG by extension)."""
    if t < 0:
        raise invalid("t must be >= 0")
    v = safe_path(video, must_exist=True, argument="video")
    out = safe_path(out_path, argument="out_path")
    out.parent.mkdir(parents=True, exist_ok=True)
    await anyio.to_thread.run_sync(
        lambda: run_ffmpeg(["-ss", str(t), "-i", str(v), "-frames:v", "1", str(out)]))
    if not out.exists():
        raise ForgeToolError(ErrorCode.INVALID_INPUT, f"no frame at t={t}s (video is shorter?)")
    return envelope({"path": str(out)}, VERSION, {}, path=str(out))


@app.tool()
@guard
async def build_captions(lines: list[dict[str, Any]], out_path: str, format: str = "srt") -> dict[str, Any]:
    """Write SRT or WebVTT from ``[{start, end, text, speaker?}]`` (absolute seconds)."""
    if format not in ("srt", "vtt"):
        raise invalid("format must be 'srt' or 'vtt'")
    if not lines or len(lines) > 5000:
        raise invalid("lines must contain between 1 and 5000 entries")
    out = safe_path(out_path, argument="out_path")
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        cues = captions.split_cues(lines)
        text = captions.build_srt(lines) if format == "srt" else captions.build_vtt(lines)
    except (ValueError, KeyError, TypeError) as exc:
        raise invalid(f"bad caption line: {exc}") from exc
    out.write_bytes(text.encode("utf-8"))  # bytes, not write_text: Windows would turn "\n" into "\r\n" and the same input would hash differently per OS
    return envelope({"path": str(out)}, VERSION, {"cues": len(cues)}, path=str(out), cues=len(cues), format=format)


def _parse_transition(spec: str) -> tuple[str, float]:
    if spec == "cut":
        return "cut", 0.0
    kind, _, dur = spec.partition(":")
    try:
        d = float(dur)
    except ValueError:
        d = -1.0
    if kind not in XFADE or not 0.05 <= d <= 5.0:
        raise invalid(f"transition must be 'cut' or one of {sorted(XFADE)} with a duration, e.g. 'dissolve:0.5'")
    return kind, d


@app.tool()
@guard
async def assemble(ctx: Context, shots: list[str], out_path: str, transition: str = "cut",
                   audio_path: str | None = None, crf: int = 20, preset: str = "veryfast") -> dict[str, Any]:
    """Join rendered shot videos into one film, optionally with a uniform transition and a replacement audio track.

    Clips are normalised to the first clip's size and frame rate, so shots from different renderers can be
    joined. Per-shot transitions arrive with the Phase 2 compositor; here one transition applies to every join.
    """
    if not 1 <= len(shots) <= MAX_CLIPS:
        raise invalid(f"shots must contain between 1 and {MAX_CLIPS} files")
    if not 0 <= crf <= 40 or preset not in ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium"):
        raise invalid("crf must be 0-40 and preset one of ultrafast..medium")
    kind, d = _parse_transition(transition)
    files = [safe_path(s, must_exist=True, argument=f"shots.{i}") for i, s in enumerate(shots)]
    audio = safe_path(audio_path, must_exist=True, argument="audio_path") if audio_path else None
    out = safe_path(out_path, argument="out_path")
    out.parent.mkdir(parents=True, exist_ok=True)

    def build() -> dict[str, Any]:
        infos = [qcmod.parse_media_info(capture(["-i", str(f)])[1]) for f in files]
        if any(i.video is None for i in infos):
            raise invalid("every shot must contain a video stream")
        durs = [i.container_duration or probe_duration(str(f)) for i, f in zip(infos, files, strict=True)]
        if kind != "cut" and any(x < 2 * d + 0.05 for x in durs):
            raise invalid(f"every shot must be longer than twice the transition ({2 * d:.2f}s)")
        base = infos[0].video
        assert base is not None  # guaranteed by the check above; narrows the type
        use_audio = audio is None and all(i.audio for i in infos)
        n = len(files)

        parts = [f"[{i}:v]scale={base.width}:{base.height}:force_original_aspect_ratio=decrease,"
                 f"pad={base.width}:{base.height}:(ow-iw)/2:(oh-ih)/2,fps={base.fps:g},format=yuv420p,setsar=1[v{i}]"
                 for i in range(n)]
        if use_audio:
            parts += [f"[{i}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=mono[a{i}]" for i in range(n)]
        if n == 1:
            vlabel, alabel = "v0", "a0"
        elif kind == "cut":
            inputs = "".join(f"[v{i}]" + (f"[a{i}]" if use_audio else "") for i in range(n))
            parts.append(f"{inputs}concat=n={n}:v=1:a={1 if use_audio else 0}[vout]" + ("[aout]" if use_audio else ""))
            vlabel, alabel = "vout", "aout"
        else:
            acc, prev_v, prev_a = durs[0], "v0", "a0"
            for i in range(1, n):
                parts.append(f"[{prev_v}][v{i}]xfade=transition={XFADE[kind]}:duration={d}:offset={acc - d:.3f}[vx{i}]")
                prev_v = f"vx{i}"
                if use_audio:
                    parts.append(f"[{prev_a}][a{i}]acrossfade=d={d}[ax{i}]")
                    prev_a = f"ax{i}"
                acc += durs[i] - d
            vlabel, alabel = prev_v, prev_a

        cmd: list[str] = []
        for f in files:
            cmd += ["-i", str(f)]
        if audio:
            cmd += ["-i", str(audio)]
        cmd += ["-filter_complex", ";".join(parts), "-map", f"[{vlabel}]"]
        if audio:
            cmd += ["-map", f"{n}:a:0", "-shortest"]
        elif use_audio:
            cmd += ["-map", f"[{alabel}]"]
        cmd += ["-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-pix_fmt", "yuv420p"]
        if audio or use_audio:
            cmd += ["-c:a", "aac", "-b:a", "192k"]
        cmd += ["-movflags", "+faststart", str(out)]
        run_ffmpeg(cmd, timeout=3600)
        return {"duration": probe_duration(str(out)), "expected": sum(durs) - d * (n - 1) * (kind != "cut"),
                "audio": bool(audio or use_audio), "clips": n}

    await ctx.report_progress(0.1, 1.0, f"joining {len(files)} shot(s)")
    info = await anyio.to_thread.run_sync(build)
    return envelope({"path": str(out)}, VERSION, info, path=str(out), duration=info["duration"])


@app.tool()
@guard
async def qc(video: str, expect_duration: float | None = None, expect_audio: bool = True,
             target_lufs: float = -14.0, out_path: str | None = None) -> dict[str, Any]:
    """Quality-control a video: decodable, duration, A/V sync, black/frozen picture, silence, loudness, clipping.

    Returns ``status`` (pass/warn/fail) plus every check with its measured value. Writes the full report
    as JSON when ``out_path`` is given.
    """
    v = safe_path(video, must_exist=True, argument="video")
    out = safe_path(out_path, argument="out_path") if out_path else None

    def run() -> dict[str, Any]:
        _, banner = capture(["-i", str(v)])
        info = qcmod.parse_media_info(banner)
        if info.video is None and info.audio is None:
            return qcmod.evaluate(info=info, video_seconds=None, audio_seconds=None, black=[], silence=[], freeze=[],
                                  loudness={}, expected_duration=expect_duration, expect_audio=expect_audio,
                                  target_lufs=target_lufs, decodable=False)
        vf = ["-vf", "blackdetect=d=0.4:pix_th=0.10,freezedetect=n=-60dB:d=2"] if info.video else []
        af = ["-af", "silencedetect=n=-50dB:d=0.5,ebur128=peak=true:framelog=quiet"] if info.audio else []
        rc, err = capture(["-nostats", "-i", str(v), *vf, *af, "-f", "null", "-"])
        # Decode (not `-c copy`): copy-mode stamps stop at the last packet's start and under-report a video
        # stream by up to a frame or two, which is enough to fake an A/V drift on a healthy file.
        video_s = last_time(capture(["-i", str(v), "-map", "0:v:0", "-f", "null", "-"])[1]) \
            if info.video else None
        audio_s = last_time(capture(["-i", str(v), "-map", "0:a:0", "-f", "null", "-"])[1]) \
            if info.audio else None
        total = video_s or info.container_duration or 0.0
        return qcmod.evaluate(
            info=info, video_seconds=video_s, audio_seconds=audio_s, black=qcmod.parse_black(err),
            silence=qcmod.parse_silence(err, total), freeze=qcmod.parse_freeze(err, total),
            loudness=qcmod.parse_loudness(err), expected_duration=expect_duration, expect_audio=expect_audio,
            target_lufs=target_lufs, decodable=rc == 0)

    report = await anyio.to_thread.run_sync(run)
    outputs: dict[str, str] = {}
    legacy: dict[str, Any] = {"status": report["status"], "checks": report["checks"], "summary": report["summary"]}
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(json.dumps(report, indent=2).encode("utf-8"))
        outputs["path"], legacy["path"] = str(out), str(out)
    return envelope(outputs, VERSION, report["metrics"], **legacy)
