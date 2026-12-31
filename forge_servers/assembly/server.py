"""forge-assembly MCP server (architecture §10): mux, thumbnails, captions, concat/transitions, QC.

Tools: health, mux, thumbnail, build_captions, burn_captions, assemble, grade, fit_for_upload, contact_sheet, qc.

NOTE: no ``from __future__ import annotations`` here — the MCP SDK inspects real annotations (see audio).
"""

import json
import os
import subprocess
import tempfile
import time
from functools import cache
from pathlib import Path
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


FONT = "fonts/LuckiestGuy-Regular.ttf"  # Apache-2.0 (config/assets.yaml: font-luckiest-guy)


@app.tool()
@guard
async def burn_captions(video: str, captions: list[dict[str, Any]], out_path: str, crf: int = 18,
                        overlays: list[dict[str, Any]] | None = None, words: list[dict[str, Any]] | None = None,
                        font: str = "", words_y: float = 0.63) -> dict[str, Any]:
    """Burn kinetic captions into a film: big bold upper-case words in the top third that pop in (scale overshoot)
    and fade out with their beat — how a Short tells its story. ``captions``: ``[{"text", "start", "end"}]`` in
    seconds. ``overlays``: stickers, words and confetti (``services.render.stickers``). ``words``: ``[{"text", "start", "end"}]``, word-by-word
    captions a few at a time with the spoken word lit, in ``font`` (a file under the asset library), centred at ``words_y`` of the height; a word's own ``"y"`` moves its phrase. The audio is copied unchanged."""
    from services.render.kinetic_captions import burn

    v = safe_path(video, must_exist=True, argument="video")
    out = safe_path(out_path, argument="out_path")
    if len(captions) > 200 or (not captions and not overlays and not words):
        raise invalid("captions must contain at most 200 entries, and there must be something to burn")
    if overlays and len(overlays) > 200:
        raise invalid("overlays must contain at most 200 entries")
    if not all(0.1 <= float(y) <= 0.8 for y in (words_y, *(x["y"] for x in words or [] if "y" in x))):
        raise invalid("words_y, and any word's y, must be 0.1-0.8: lower down, the Shorts title covers the words")
    clean = []
    for i, c in enumerate(captions):
        try:
            start, end, text = float(c["start"]), float(c["end"]), str(c["text"])[:120]
        except (KeyError, TypeError, ValueError) as exc:
            raise invalid(f"captions[{i}] needs text, start and end") from exc
        if not 0 <= start < end:
            raise invalid(f"captions[{i}]: start must be >= 0 and before end")
        clean.append({"text": text, "start": start, "end": end})
    font = Path(os.environ.get("ASSET_LIBRARY", "")) / (font or FONT)
    if not font.is_file():
        raise ForgeToolError(ErrorCode.ENGINE_UNAVAILABLE,
                             "caption font missing: run python scripts/fetch_assets.py (font-luckiest-guy)")
    probe = capture(["-i", str(v)])[1]
    import re as _re

    m = _re.search(r"Video:.*?(\d{2,5})x(\d{2,5}).*?(\d+(?:\.\d+)?) fps", probe)
    if not m:
        raise invalid("could not read the video's size and frame rate")
    w, h, fps = int(m.group(1)), int(m.group(2)), float(m.group(3))
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    info = await anyio.to_thread.run_sync(
        lambda: burn(v, out, clean, font, ffmpeg=ffmpeg_exe(), width=w, height=h, fps=fps, crf=crf,
                     overlays=overlays or [], words=words or [], words_y=words_y))
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 3), **info},
                    path=str(out), duration=probe_duration(str(out)))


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


def _per_join(parts: list[str], joins: list[tuple[str, float]], durs: list[float]) -> str:
    """Append a duration-preserving filter chain for per-join transitions; returns the output label.

    Every stream is put on one timebase (``settb=AVTB``): concat and xfade emit different ones, and xfade
    refuses inputs that disagree.
    """
    n = len(durs)
    lens = list(durs)
    for i in range(n):  # hold the outgoing shot's last frame through its dissolve
        hold = joins[i][1] if i < n - 1 and joins[i][0] != "cut" else 0.0
        pad = f"tpad=stop_mode=clone:stop_duration={hold:.3f}," if hold else ""
        parts.append(f"[v{i}]{pad}settb=AVTB[w{i}]")
        lens[i] += hold
    acc, acc_len = "w0", lens[0]
    for i, (jk, jd) in enumerate(joins):
        nxt, out = f"w{i + 1}", f"vj{i + 1}"
        if jk == "cut":
            parts.append(f"[{acc}][{nxt}]concat=n=2:v=1:a=0,settb=AVTB[{out}]")
            acc_len += lens[i + 1]
        else:
            parts.append(f"[{acc}][{nxt}]xfade=transition={XFADE[jk]}:duration={jd:.3f}:offset={acc_len - jd:.3f},"
                         f"settb=AVTB[{out}]")
            acc_len += lens[i + 1] - jd
        acc = out
    return acc


@app.tool()
@guard
async def assemble(ctx: Context, shots: list[str], out_path: str, transition: str = "cut",
                   audio_path: str | None = None, crf: int = 20, preset: str = "veryfast",
                   transitions: list[str] | None = None) -> dict[str, Any]:
    """Join rendered shot videos into one film, optionally with transitions and a replacement audio track.

    Clips are normalised to the first clip's size and frame rate, so shots from different renderers can be
    joined. ``transition`` applies one transition to every join (clips overlap, the film gets shorter).
    ``transitions`` gives one entry per join and **keeps the total duration** equal to the sum of the clips:
    the outgoing shot's last frame is held for the length of the dissolve, so every incoming shot starts
    exactly where the timeline (and therefore the separately mixed soundtrack) expects it. Clip audio is
    dropped on that path; pass ``audio_path``.
    """
    if not 1 <= len(shots) <= MAX_CLIPS:
        raise invalid(f"shots must contain between 1 and {MAX_CLIPS} files")
    if not 0 <= crf <= 40 or preset not in ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium"):
        raise invalid("crf must be 0-40 and preset one of ultrafast..medium")
    kind, d = _parse_transition(transition)
    joins = [_parse_transition(t) for t in transitions] if transitions is not None else None
    if joins is not None and len(joins) != len(shots) - 1:
        raise invalid("transitions must have exactly one entry per join (len(shots) - 1)")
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
        use_audio = audio is None and all(i.audio for i in infos) and joins is None
        n = len(files)
        all_cuts = all(k == "cut" for k, _ in joins) if joins is not None else (kind == "cut" and not use_audio)
        same = all(i.video is not None and (i.video.codec, i.video.width, i.video.height, i.video.fps)
                   == (base.codec, base.width, base.height, base.fps) for i in infos)
        if n > 1 and all_cuts and same:  # every frame kept: re-encoding through concat dropped one per join (seen as
            with tempfile.TemporaryDirectory() as tmp:  # captions and voices drifting 0.3 s off the picture by the end)
                listing = Path(tmp) / "shots.txt"
                listing.write_text("".join("file '" + f.as_posix().replace("'", "'\\''") + "'\n" for f in files),
                                   encoding="utf-8")
                cmd: list[str] = ["-f", "concat", "-safe", "0", "-i", str(listing)]
                if audio:
                    cmd += ["-i", str(audio), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-shortest"]
                cmd += ["-c:v", "copy", "-movflags", "+faststart", str(out)]
                run_ffmpeg(cmd, timeout=3600)
            return {"duration": probe_duration(str(out)), "expected": sum(durs), "audio": bool(audio), "clips": n}
        if joins is not None:
            for i, (jk, jd) in enumerate(joins):
                if jk != "cut" and min(durs[i], durs[i + 1]) < jd + 0.05:
                    raise invalid(f"shots {i} and {i + 1} must be longer than their transition ({jd:.2f}s)")

        parts = [f"[{i}:v]scale={base.width}:{base.height}:force_original_aspect_ratio=decrease,"
                 f"pad={base.width}:{base.height}:(ow-iw)/2:(oh-ih)/2,fps={base.fps:g},format=yuv420p,setsar=1[v{i}]"
                 for i in range(n)]
        if use_audio:
            parts += [f"[{i}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=mono[a{i}]" for i in range(n)]
        if n == 1:
            vlabel, alabel = "v0", "a0"
        elif joins is not None:
            vlabel, alabel = _per_join(parts, joins, durs), "a0"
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

        cmd = []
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
        overlap = 0.0 if joins is not None else d * (n - 1) * (kind != "cut")
        return {"duration": probe_duration(str(out)), "expected": sum(durs) - overlap,
                "audio": bool(audio or use_audio), "clips": n}

    await ctx.report_progress(0.1, 1.0, f"joining {len(files)} shot(s)")
    info = await anyio.to_thread.run_sync(build)
    return envelope({"path": str(out)}, VERSION, info, path=str(out), duration=info["duration"])


@app.tool()
@guard
async def grade(video: str, out_path: str, width: int = 1080, height: int = 1920, look: dict[str, Any] | None = None, crf: int = 16) -> dict[str, Any]:
    """Give a joined film its finish and final size: glow, colour cast, vignette (``services.render.grade``). The audio is copied unchanged."""
    from services.render.grade import look_filter

    v = safe_path(video, must_exist=True, argument="video")
    out = safe_path(out_path, argument="out_path")
    if not (64 <= width <= 3840 and 64 <= height <= 3840) or width % 2 or height % 2:
        raise invalid("width and height must be even, up to 3840")
    if not 0 <= crf <= 40:
        raise invalid("crf must be 0-40")
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    await anyio.to_thread.run_sync(lambda: run_ffmpeg(["-i", str(v), "-vf", look_filter(look, width, height), "-c:v", "libx264", "-crf", str(crf), "-preset", "medium", "-pix_fmt", "yuv420p",
                                                       "-c:a", "copy", "-movflags", "+faststart", str(out)], timeout=3600))
    return envelope({"path": str(out)}, VERSION, {"seconds": round(time.perf_counter() - t0, 2)}, path=str(out), duration=probe_duration(str(out)))


@app.tool()
@guard
async def fit_for_upload(video: str, out_path: str, max_mbps: float = 18.0) -> dict[str, Any]:
    """Keep a film at a sensible upload size: grain and fine rain make huge files, and YouTube re-encodes anyway. A film already small enough is copied as it is."""
    v = safe_path(video, must_exist=True, argument="video")
    out = safe_path(out_path, argument="out_path")
    if not 2 <= max_mbps <= 100:
        raise invalid("max_mbps must be 2-100")
    out.parent.mkdir(parents=True, exist_ok=True)
    seconds = probe_duration(str(v))
    mbps = v.stat().st_size * 8 / max(seconds, 1.0) / 1_000_000
    if mbps <= max_mbps + 2.0:
        await anyio.to_thread.run_sync(lambda: out.write_bytes(v.read_bytes()))
        return envelope({"path": str(out)}, VERSION, {"mbps": round(mbps, 1)}, path=str(out), reencoded=False)
    rate = f"{max_mbps:g}M"
    buffer = f"{2 * max_mbps:g}M"
    await anyio.to_thread.run_sync(lambda: run_ffmpeg(["-i", str(v), "-c:v", "libx264", "-crf", "19", "-maxrate", rate, "-bufsize", buffer, "-preset", "slow", "-pix_fmt", "yuv420p", "-c:a", "copy",
                                                       "-movflags", "+faststart", str(out)], timeout=3600))
    return envelope({"path": str(out)}, VERSION, {"mbps": round(out.stat().st_size * 8 / max(seconds, 1.0) / 1_000_000, 1)}, path=str(out), reencoded=True)


@app.tool()
@guard
async def contact_sheet(video: str, out_path: str, every: float = 4.0, cols: int = 8, width: int = 216) -> dict[str, Any]:
    """One frame every ``every`` seconds on one sheet, to look over a whole film."""
    v = safe_path(video, must_exist=True, argument="video")
    out = safe_path(out_path, argument="out_path")
    if every <= 0 or not 1 <= cols <= 16 or not 64 <= width <= 960:
        raise invalid("every must be above 0, cols 1-16 and width 64-960")
    rows = int(probe_duration(str(v)) / every / cols) + 1
    out.parent.mkdir(parents=True, exist_ok=True)
    await anyio.to_thread.run_sync(lambda: run_ffmpeg(["-i", str(v), "-vf", f"fps=1/{every:g},scale={width}:-1,tile={cols}x{rows}", "-frames:v", "1", str(out)]))
    return envelope({"path": str(out)}, VERSION, {}, path=str(out))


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
