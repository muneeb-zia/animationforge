"""forge-audio MCP server (architecture §10).

Tools: health, list_voices, synthesize, lipsync, compose_music, mix.

NOTE: deliberately no ``from __future__ import annotations`` in this file. The MCP SDK builds each tool's
argument schema (and detects the injected ``Context``) by inspecting the real annotations.
"""

import json
import os
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

import anyio
import numpy as np
from mcp.server.mcpserver import Context

from core.errors import ErrorCode
from core.hardware import worker_tier
from core.modelstore import find_rhubarb, load_specs
from forge_servers.audio import loudness, rhubarb, voices
from forge_servers.audio.chatterbox_engine import VERSION as CHATTERBOX_VERSION
from forge_servers.audio.chatterbox_engine import ChatterboxEngine
from forge_servers.audio.kokoro_engine import KokoroEngine
from forge_servers.common.errors import ForgeToolError, guard, invalid, unavailable
from forge_servers.common.ffmpeg import ffmpeg_exe, run_ffmpeg
from forge_servers.common.runtime import envelope, make_server, safe_path
from services.audio import mixer, music
from services.render.ffmpeg import probe_duration

SERVER_VERSION = "0.3.0"
MAX_TEXT = 1000
MOODS = ("upbeat", "calm", "dramatic", "playful", "mysterious")
TRIM = ("silenceremove=start_periods=1:start_threshold=-45dB,areverse,"
        "silenceremove=start_periods=1:start_threshold=-45dB,areverse")  # same trimming as the MVP voice


def _rhubarb_version() -> str | None:
    for s in load_specs():
        if s.id.startswith("rhubarb-") and find_rhubarb() is not None:
            return s.id.split("-")[1]
    return None


def version_tag() -> str:
    """Identity of everything that shapes the output; the gateway keys its result cache on this."""
    parts = [SERVER_VERSION]
    if KokoroEngine.status()["available"]:
        parts.append(KokoroEngine.model_id())
    if ChatterboxEngine.status()["available"]:
        parts.append(CHATTERBOX_VERSION)
    if (rb := _rhubarb_version()):
        parts.append(f"rhubarb-{rb}")
    return "+".join(parts)


VERSION = version_tag()
app = make_server("forge-audio", VERSION, "Speech synthesis, lip-sync, music and loudness-normalised mixing.")


@app.tool()
@guard
async def health() -> dict[str, Any]:
    """Instant, side-effect-free status of every engine this server drives."""
    kokoro = KokoroEngine.status()
    actor = ChatterboxEngine.status()
    rb = find_rhubarb()
    try:
        ffmpeg_ok, ffmpeg_detail = bool(ffmpeg_exe()), None
    except Exception as exc:
        ffmpeg_ok, ffmpeg_detail = False, str(exc)
    status = "unhealthy" if not ffmpeg_ok else "healthy" if kokoro["available"] else "degraded"
    return {"status": status, "pid": os.getpid(), "provider_version": VERSION, "tier": worker_tier().name,
            "engines": {"kokoro": kokoro, "chatterbox": actor,
                        "rhubarb": {"available": rb is not None, "detail": None if rb else f"run {'python scripts/fetch_models.py'}"},
                        "ffmpeg": {"available": ffmpeg_ok, "detail": ffmpeg_detail}}}


@app.tool()
@guard
async def list_voices() -> dict[str, Any]:
    """Installed voices and which concrete voice each story voice class resolves to."""
    available = await anyio.to_thread.run_sync(KokoroEngine.voices)
    return {"voices": [{"id": v, "lang": voices.lang_of(v), "gender": "female" if v[1:2] == "f" else "male"}
                       for v in sorted(available)],
            "classes": {c: [v for v in pool if v in available] for c, pool in voices.POOLS.items()},
            "provider_version": VERSION}


def _reference_voice(character: str) -> Path | None:
    """A character's reference clip (``scripts/make_voice_refs.py``), if it has one."""
    if not character or not character.replace("_", "").replace("-", "").isalnum():
        return None
    path = Path(os.environ.get("ASSET_LIBRARY", "")) / "voices" / f"{character}.wav"
    return path if path.is_file() else None


LINE_RMS_DB = -20.0  # every take is brought here first, so "gentle" means gentle and not lost under the birds


def _level_db(path: Path) -> float:
    """How far a take is from the line level, measured on its speaking part."""
    with wave.open(str(path), "rb") as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
    loud = x[np.abs(x) > 0.01]
    if loud.size == 0:
        return 0.0
    return LINE_RMS_DB - 20 * float(np.log10(float(np.sqrt(np.mean(loud * loud))) + 1e-9))


def _shape_chain(speed: float, pitch: float, gain_db: float) -> str:
    """The post-processing a voice director's note asks for: trim, then slower or faster, higher or lower, softer or louder."""
    chain = [TRIM, "aresample=44100"]  # the engines speak at 24 kHz: a pitch step that assumes 44.1 kHz plays them double speed
    ratio = 2 ** (pitch / 12)
    if abs(pitch) > 0.01:
        chain.append(f"asetrate=44100*{ratio:.5f},aresample=44100,atempo={1 / ratio:.5f}")
    if abs(speed - 1.0) > 0.005:
        chain.append(f"atempo={speed:.4f}")
    if abs(gain_db) > 0.01:
        chain.append(f"volume={gain_db:.2f}dB")
    return ",".join(chain)


@app.tool()
@guard
async def synthesize(
    ctx: Context, text: str, out_path: str, voice: str = "neutral", speaker: str = "",
    slot: int | None = None, rate: int = 0, speed: float | None = None, emotion: str = "", character: str = "",
    exaggeration: float = 0.5, cfg_weight: float = 0.5, temperature: float = 0.8, post_speed: float = 1.0, pitch: float = 0.0,
    gain_db: float = 0.0, seed: int = 7, model: str = "", tag: str = "",
) -> dict[str, Any]:
    """Speak *text* into a 44.1 kHz mono WAV at *out_path*.

    ``voice`` is male/female/neutral or a Kokoro voice id. ``slot``/``speaker`` make the choice stable per
    character. ``rate`` (-10..10) is the MVP's speed knob; ``speed`` overrides it directly.

    The acting voice: when ``character`` has a reference clip and Chatterbox is installed, the line is acted; otherwise
    Kokoro says it. ``model`` ``standard`` (the default) acts with ``exaggeration`` (0-2: how dramatic), ``cfg_weight``
    (lower = freer pacing) and ``temperature``; ``turbo`` (Chatterbox Turbo) acts with ``tag``, one of its feeling tags
    (``[whispering]``, ``[sigh]``, ``[surprised]``, ``[happy]``, ``[fear]``, ``[chuckle]`` ...) said in front of the line.
    Either way ``post_speed``, ``pitch`` (semitones) and ``gain_db`` shape it after.
    """
    from forge_servers.audio.chatterbox_engine import TAGS

    clean = " ".join(text.split())
    if not clean:
        raise invalid("text is empty")
    if model not in ("", "standard", "turbo"):
        raise invalid("model must be 'standard' or 'turbo'")
    if tag and tag not in TAGS:
        raise invalid(f"tag must be one of {', '.join(TAGS)}")
    if len(clean) > MAX_TEXT:
        raise invalid(f"text is {len(clean)} characters; the limit is {MAX_TEXT} per call")
    out = safe_path(out_path, argument="out_path")
    out.parent.mkdir(parents=True, exist_ok=True)
    reference = _reference_voice(character)

    if reference is not None and ChatterboxEngine.status()["available"]:
        await ctx.report_progress(0.1, 1.0, f"acting the line ({emotion or 'neutral'})")

        def act() -> tuple[dict[str, Any], float]:
            with tempfile.TemporaryDirectory() as tmp:
                raw = Path(tmp) / "raw.wav"
                reply = ChatterboxEngine.speak(clean, reference, raw, exaggeration=exaggeration, cfg_weight=cfg_weight,
                                               temperature=temperature, seed=seed, model=model, tag=tag)
                run_ffmpeg(["-i", str(raw), "-af", _shape_chain(post_speed, pitch, gain_db + _level_db(raw)), "-ar", "44100",
                            "-ac", "1", "-sample_fmt", "s16", str(out)])
            return reply, probe_duration(str(out))

        try:
            reply, duration = await anyio.to_thread.run_sync(act)
            return envelope({"path": str(out)}, VERSION,
                            {"synth_seconds": reply.get("took"), "audio_seconds": reply.get("seconds"),
                             "real_time_factor": round(float(reply.get("took", 0)) / max(0.01, float(reply.get("seconds", 1))), 3),
                             "characters": len(clean), "emotion": emotion, "model": reply.get("model"), "tag": tag},
                            path=str(out), duration=duration, engine="chatterbox", voice_id=character, sample_rate=44100)
        except ForgeToolError:  # fall through: Kokoro still gets the film made, and the line is still shaped
            pass

    await ctx.report_progress(0.05, 1.0, "loading voice model")
    available = await anyio.to_thread.run_sync(KokoroEngine.voices)
    chosen = voices.resolve(voice, available, speaker=speaker, slot=slot)
    spd = speed if speed is not None else voices.speed_from_rate(rate)
    if not 0.5 <= spd <= 2.0:
        raise invalid("speed must be between 0.5 and 2.0")

    await ctx.report_progress(0.3, 1.0, f"synthesising ({chosen.voice_id})")
    t0 = time.perf_counter()
    samples, sr = await anyio.to_thread.run_sync(KokoroEngine.synthesize, clean, chosen.voice_id, chosen.lang, spd)
    synth_s = time.perf_counter() - t0
    if samples.size == 0:
        raise ForgeToolError(ErrorCode.ENGINE_ERROR, "Kokoro produced no audio")

    await ctx.report_progress(0.85, 1.0, "encoding")

    def encode() -> float:
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw.wav"
            pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
            with wave.open(str(raw), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes(pcm.tobytes())
            run_ffmpeg(["-i", str(raw), "-af", _shape_chain(post_speed, pitch, gain_db), "-ar", "44100", "-ac", "1",
                        "-sample_fmt", "s16", str(out)])
        return probe_duration(str(out))

    duration = await anyio.to_thread.run_sync(encode)
    audio_s = samples.size / sr
    return envelope(
        {"path": str(out)}, VERSION,
        {"synth_seconds": round(synth_s, 3), "audio_seconds": round(audio_s, 3),
         "real_time_factor": round(synth_s / audio_s, 3) if audio_s else None, "characters": len(clean)},
        path=str(out), duration=duration, engine="kokoro", voice_id=chosen.voice_id, sample_rate=44100)


@app.tool()
@guard
async def lipsync(ctx: Context, wav_path: str, out_path: str, text: str = "",
                  recognizer: str = "pocketSphinx") -> dict[str, Any]:
    """Mouth shapes (visemes A-H, X) for a speech recording, as an ``animationforge.visemes/1`` JSON file."""
    if recognizer not in ("pocketSphinx", "phonetic"):
        raise invalid("recognizer must be 'pocketSphinx' (English) or 'phonetic'")
    wav = safe_path(wav_path, must_exist=True, argument="wav_path")
    out = safe_path(out_path, argument="out_path")
    binary = find_rhubarb()
    if binary is None:
        raise unavailable("Rhubarb is not installed: run python scripts/fetch_models.py")
    out.parent.mkdir(parents=True, exist_ok=True)

    async def progress(p: float) -> None:
        await ctx.report_progress(min(p, 0.99), 1.0, "analysing speech")

    t0 = time.perf_counter()
    raw = await rhubarb.run(binary, wav, text, recognizer, timeout=300, on_progress=progress)
    try:
        doc = rhubarb.to_viseme_document(raw, engine=f"rhubarb-{_rhubarb_version()}")
    except (ValueError, KeyError) as exc:
        raise ForgeToolError(ErrorCode.ENGINE_ERROR, f"unusable Rhubarb output: {exc}") from exc
    out.write_bytes(json.dumps(doc).encode("utf-8"))  # platform-independent bytes (see assembly/captions)
    return envelope({"path": str(out)}, VERSION,
                    {"analysis_seconds": round(time.perf_counter() - t0, 3), "cues": len(doc["cues"])},
                    path=str(out), cues=len(doc["cues"]), duration=doc["duration"])


@app.tool()
@guard
async def compose_music(out_path: str, duration: float, mood: str = "upbeat", tempo: int = 110,
                        seed: int = 1) -> dict[str, Any]:
    """Procedural, royalty-free background music (deterministic for a given seed)."""
    if mood not in MOODS:
        raise invalid(f"mood must be one of {', '.join(MOODS)}")
    if not 0.5 <= duration <= 600:
        raise invalid("duration must be between 0.5 and 600 seconds")
    if not 40 <= tempo <= 220:
        raise invalid("tempo must be between 40 and 220 BPM")
    out = safe_path(out_path, argument="out_path")
    out.parent.mkdir(parents=True, exist_ok=True)

    def build() -> None:
        music.write_wav(out, music.generate_music(float(duration), mood, int(tempo), int(seed)))

    await anyio.to_thread.run_sync(build)
    return envelope({"path": str(out)}, VERSION, {"duration": duration}, path=str(out), duration=duration)


def _asset_paths() -> tuple[Path, Path]:
    from core.config import get_settings

    return Path(get_settings().config_dir) / "assets.yaml", Path(os.environ.get("ASSET_LIBRARY") or get_settings().asset_library)


@app.tool()
@guard
async def write_score(piece: str, sections: list[dict[str, Any]], seconds: float, name: str, seed: int = 3) -> dict[str, Any]:
    """Write a film's own music, bar by bar to its cuts, played by recorded instruments (VSCO 2 CE, CC0).

    ``piece`` is ``snowflake`` (a storybook waltz), ``first_flight`` (a small bird with a large plan), ``moonlight`` (a lullaby that breaks and heals) or ``open_road`` (a driving piece); ``sections`` are
    ``[{"t0", "t1", "style", "rise"}]``, see services.audio.storyscore. ``file`` in the reply is under the asset library, ready
    for ``mix_shorts``'s ``song``."""
    import re

    from services.audio import orchestra, storyscore

    library = _asset_paths()[1]
    if not 1.0 <= seconds <= 600:
        raise invalid("seconds must be between 1 and 600")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name):
        raise invalid("name may hold letters, digits, - and _ only")
    try:
        storyscore.check(piece, sections)
    except (KeyError, TypeError, ValueError) as exc:
        raise invalid(f"the score cannot be written: {exc}") from exc
    if not orchestra.available(library):
        raise ForgeToolError(ErrorCode.ENGINE_ERROR, "the orchestra is not installed: run scripts/fetch_assets.py")
    out = library / "audio" / "songs" / f"{name}_score.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    await anyio.to_thread.run_sync(lambda: music.write_wav(out, storyscore.track(piece, sections, float(seconds), library, seed)))
    bars = sum(storyscore.bars_in(piece, s["style"], float(s["t1"]) - float(s["t0"])) for s in sections)
    return envelope({"path": str(out)}, VERSION, {"seconds": round(seconds, 2)}, file=out.relative_to(library).as_posix(), bars=bars)


@app.tool()
@guard
async def align_words(wav_path: str, text: str) -> dict[str, Any]:
    """When each word of ``text`` is said in a voice clip, heard by whisper; the spelling stays the script's. ``heard`` is the share of words actually recognised,
    ``transcript`` what it sounded like."""
    from services.audio import align

    wav = safe_path(wav_path, must_exist=True, argument="wav_path")
    if not align.available():
        raise unavailable("whisper.cpp is not installed under models/whisper")
    if not text.strip():
        raise invalid("text must not be empty")

    def run() -> tuple[list[dict[str, Any]], float, float, str]:
        total = align.seconds_of(wav)
        said = align.transcribe(wav, ffmpeg_exe())
        return *align.fit_words(text, said, total), total, " ".join(w["text"] for w in said)

    words, heard, total, transcript = await anyio.to_thread.run_sync(run)
    return envelope({}, VERSION, {"heard": heard}, words=words, heard=heard, seconds=round(total, 3), transcript=transcript)


@app.tool()
@guard
async def pick_music(mood: str, seconds: float, avoid: list[str] | None = None) -> dict[str, Any]:
    """Choose the one piece of music for a documentary Short: its file, where in it to start, and the credit line its licence requires."""
    from services.audio import score
    from services.audio.shorts_audio import decode

    config, library = _asset_paths()
    tracks = await anyio.to_thread.run_sync(lambda: score.catalogue(config, library))
    chosen = score.choose(tracks, mood, avoid or [])
    if chosen is None:
        moods = sorted({t for tr in tracks for t in tr["tags"]} - {"documentary"})
        raise invalid(f"no music tagged '{mood}'; available moods: {', '.join(moods)}")

    def start_of() -> tuple[float, float]:
        x = decode(library / chosen["file"], ffmpeg_exe()).mean(axis=1)
        return score.steady_start(x, 44100, seconds), len(x) / 44100  # a bed under a narrator: no sudden swell

    start, length = await anyio.to_thread.run_sync(start_of)
    if length < seconds:
        raise invalid(f"{chosen['id']} runs {length:.0f} s, shorter than the film's {seconds:.0f} s")
    return envelope({}, VERSION, {"seconds": round(length, 1)}, **chosen, start=round(start, 2))


@app.tool()
@guard
async def voice_over_music(mix: str, lines: list[list[float]]) -> dict[str, Any]:
    """How far the music sits under the voice in a finished mix. ``lines`` is ``[[start, end], ...]`` of the speech."""
    from services.audio import score
    from services.audio.shorts_audio import decode

    path = safe_path(mix, must_exist=True, argument="mix")
    if not lines:
        raise invalid("lines must not be empty")
    spans = [(float(a), float(b)) for a, b in lines]
    result = await anyio.to_thread.run_sync(lambda: score.under_voice_db(decode(path, ffmpeg_exe()).mean(axis=1), 44100, spans))
    return envelope({}, VERSION, result, **result)


@app.tool()
@guard
async def mix_shorts(ctx: Context, out_path: str, duration: float, voice_clips: list[dict[str, Any]] | None = None,
                     music_mood: str = "playful", cues: list[dict[str, Any]] | None = None, seed: int = 0,
                     target: str | float = "web", ambience: list[dict[str, Any]] | None = None,
                     music_plan: list[dict[str, Any]] | None = None, song: dict[str, Any] | None = None,
                     style: str = "kids") -> dict[str, Any]:
    """A kids' Short soundtrack in STEREO: a real music bed from the free library chosen by mood (looped to length,
    ducked under speech), sound effects on cue (``[{"tag", "start", "gain"}]``: pop, whoosh, boing, ding, cheer,
    footsteps, jingle, sparkle, slide_up/down, drumroll, splash, splat, crash, balloon_pop, sad_trombone, harp_up ...),
    voices in the middle; normalised to -14 LUFS.

    ``ambience`` (``[{"t0", "t1", "place", "night", "extra", "gain"}]``) lays each place's background sound under its shots.
    ``music_plan`` (``[{"t0", "t1", "mood", "level"}]``) changes the music with the story; a voice clip's ``room`` gives
    it that room's acoustic. ``song`` lays parts of a sung recording (``file`` under the asset library) into the music where
    nobody speaks, see services.audio.song. ``style``: ``kids`` (lively, music springs back between lines) or
    ``documentary`` (a steady bed a few dB under the narrator, breaths bridged, no saturation). Returns the asset ids used
    (their licences and credits go into the film's LICENSES.json)."""
    from services.audio import ambience as amb
    from services.audio import beatfit, orchestra
    from services.audio import shorts_audio as sa

    if not 0.5 <= duration <= 600:
        raise invalid("duration must be between 0.5 and 600 seconds")
    if style not in ("kids", "documentary"):
        raise invalid("style must be 'kids' or 'documentary'")
    lufs = loudness.resolve_target(target)
    out = safe_path(out_path, argument="out_path")
    out.parent.mkdir(parents=True, exist_ok=True)
    library = Path(os.environ.get("ASSET_LIBRARY", ""))
    voice_paths = []
    for i, c in enumerate(voice_clips or []):
        if "path" not in c or "start" not in c:
            raise invalid(f"voice_clips[{i}] needs 'path' and 'start'")
        voice_paths.append((safe_path(c["path"], must_exist=True, argument=f"voice_clips.{i}.path"), float(c["start"]),
                            str(c.get("room") or "")))
    cue_list = []
    for i, c in enumerate((cues or [])[:400]):
        try:
            cue_list.append((str(c["tag"]), float(c["start"]), float(c.get("gain", 0.7))))
        except (KeyError, TypeError, ValueError) as exc:
            raise invalid(f"cues[{i}] needs tag and start") from exc
    song_file = None
    if song:
        song_file = (library / str(song.get("file") or "")).resolve()
        if library.resolve() not in song_file.parents or not song_file.is_file():
            raise invalid(f"song file not found under the asset library: {song.get('file')}")
        if not song.get("pieces"):
            raise invalid("song needs pieces")
    await ctx.report_progress(0.1, 1.0, "mixing")
    ff = ffmpeg_exe()

    def build() -> dict[str, Any]:
        from services.audio import song as sung

        voice = [(sa.decode(p, ff).mean(axis=1), s) for p, s, _ in voice_paths]
        assets: list[str] = []
        # the gags' big accents, known before the music is laid, so the music can be re-timed to hit them (Tom and Jerry's
        # bar sheets: the beat falls on the gag) and stop dead before a take
        big = sorted({start for tag, start, _ in cue_list if tag in orchestra.HITS and orchestra.handles(tag)}) if orchestra.available(library) else []
        fit: list[dict[str, Any]] = []
        if music_plan:
            bed, assets = amb.music_track(duration, music_plan, library, ff, seed, hits=big, report=fit)
            picked = None
        else:
            picked = sa.pick_music(library, music_mood, seed)
            bed = sa.music_bed(picked[0], duration, ff, hits=big, report=fit) if picked else None
            assets = [picked[1]] if picked else []
        effects, used = [], set()
        for (data, start), (_, _, room) in zip(voice, voice_paths, strict=True):
            tail = amb.room_tail(data, room)
            if tail is not None:
                effects.append((tail, start, 1.0, 0.0))
        place_bed = None
        if ambience:
            place_bed, recordings = amb.bed(duration, ambience, library, ff, seed)
            assets += sorted(recordings)
        hits: list[float] = []
        stem = np.zeros(int(duration * sa.SR), dtype=np.float32)  # the big hits alone, for scripts/hit_check.py
        for i, (tag, start, gain) in enumerate(cue_list):
            played = orchestra.play(library, tag, bed, start, seed=i + seed, loud=gain >= 0.4) if orchestra.handles(tag) else None
            if played is not None:  # the orchestra plays it, in the music's own chord at that moment, from the middle
                data, lead = played
                effects.append((data, max(0.0, start - lead), gain, 0.0))
                used.add(f"{orchestra.ASSET_ID}:{tag}")
                if tag in orchestra.HITS:
                    hits.append(start)
                    s = int(round(max(0.0, start - lead) * sa.SR))
                    piece = (data.mean(axis=1) if data.ndim == 2 else data)[: max(0, len(stem) - s)] * gain
                    stem[s:s + len(piece)] += piece
                continue
            data, src = sa.sfx_audio(library, orchestra.FALLBACK.get(tag, tag), ff, seed=i + seed)
            effects.append((data, start, gain, sa.pan_for(i, start)))
            used.add(src or f"synth:{tag}")
        if any(u.startswith(orchestra.ASSET_ID) for u in used):
            assets.append(orchestra.ASSET_ID)
        if song_file is not None and bed is not None:
            bed, place_bed, effects = sung.splice(bed, place_bed, effects, sa.decode(song_file, ff), song or {})
        takes = [start for tag, start, _ in cue_list if tag in orchestra.STOPS and orchestra.handles(tag) and start in hits]
        stops = [(start, beatfit.beat_at(fit, start)) for start in orchestra.spaced(takes)]
        mixed = sa.mix_stereo(duration, voice=voice, music=bed, effects=effects, ambience=place_bed, style=style, hits=hits, stops=stops)
        pre = out.with_name(out.stem + ".premix.wav")
        try:
            sa.write_stereo(pre, mixed)
            info = loudness.normalise(pre, out, lufs, channels=2)
            loudness.limit(out, ff)
        finally:
            pre.unlink(missing_ok=True)
        info["after"] = loudness.measure(out)
        info["music"] = {"asset": picked[1], "file": picked[0].name} if picked else None
        info["assets"] = assets
        info["effects"] = len(effects)
        info["sources"] = sorted(used)
        info["music_hits"] = [{k: v for k, v in f.items() if k != "pieces"} for f in fit]
        info["stops"] = [round(s, 3) for s, _ in stops]
        # beside the mix, for scripts/hit_check.py: where the music was re-timed to put a beat, and where it stopped
        out.with_suffix(".hits.json").write_text(json.dumps({"music": fit, "stops": [[round(s, 3), round(b, 4)] for s, b in stops]},
                                                            indent=1), encoding="utf-8")
        if hits:  # and the hits alone, where each one's attack can be timed without the rest of the mix on top
            peak = float(np.abs(stem).max()) or 1.0
            with wave.open(str(out.with_suffix(".orchestra.wav")), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sa.SR)
                w.writeframes((stem / peak * 30000).astype("<i2").tobytes())
        return info

    info = await anyio.to_thread.run_sync(build)
    return envelope({"path": str(out), "music": info["music"], "assets": info["assets"]}, VERSION,
                    {"normalised": info["normalised"], "output": info["after"], "target_lufs": lufs,
                     "effects": info["effects"], "sources": info["sources"][:40], "music_hits": info["music_hits"],
                     "stops": info["stops"]}, path=str(out))


@app.tool()
@guard
async def master(in_path: str, out_path: str, target: str | float = "web") -> dict[str, Any]:
    """Set a finished stereo mix to its loudness target (-14 LUFS for the web), with a limiter so it never clips."""
    lufs = loudness.resolve_target(target)
    src = safe_path(in_path, must_exist=True, argument="in_path")
    out = safe_path(out_path, argument="out_path")
    out.parent.mkdir(parents=True, exist_ok=True)

    def build() -> dict[str, Any]:
        info = loudness.normalise(src, out, lufs, channels=2)
        loudness.limit(out, ffmpeg_exe())
        info["after"] = loudness.measure(out)
        return info

    info = await anyio.to_thread.run_sync(build)
    return envelope({"path": str(out)}, VERSION, {"normalised": info["normalised"], "output": info["after"], "target_lufs": lufs},
                    path=str(out))


@app.tool()
@guard
async def mix(ctx: Context, out_path: str, duration: float, voice_clips: list[dict[str, Any]] | None = None,
              music_path: str | None = None, target: str | float = "web", music_gain: float = 0.32,
              duck_gain: float = 0.12) -> dict[str, Any]:
    """Mix speech clips over music (music ducks under speech), then normalise to EBU R128.

    ``target``: ``web`` (-14 LUFS), ``broadcast`` (-23 LUFS) or a number of LUFS.
    """
    if not 0.5 <= duration <= 3600:
        raise invalid("duration must be between 0.5 and 3600 seconds")
    lufs = loudness.resolve_target(target)
    out = safe_path(out_path, argument="out_path")
    out.parent.mkdir(parents=True, exist_ok=True)
    clips = []
    for i, c in enumerate(voice_clips or []):
        if "path" not in c or "start" not in c:
            raise invalid(f"voice_clips[{i}] needs 'path' and 'start'")
        clips.append({"path": str(safe_path(c["path"], must_exist=True, argument=f"voice_clips.{i}.path")),
                      "start": float(c["start"])})
    music_audio = None
    if music_path:
        mp = safe_path(music_path, must_exist=True, argument="music_path")
        music_audio, _ = await anyio.to_thread.run_sync(music.read_wav, mp)

    await ctx.report_progress(0.2, 1.0, "mixing")
    pre = out.with_name(out.stem + ".premix.wav")

    def build() -> dict[str, Any]:
        try:
            mixer.mix_audio(pre, float(duration), music=music_audio, voice_clips=clips,
                            music_gain=music_gain, duck_gain=duck_gain)
            info = loudness.normalise(pre, out, lufs)
            info["after"] = loudness.measure(out)
            return info
        finally:
            pre.unlink(missing_ok=True)

    await ctx.report_progress(0.5, 1.0, "normalising loudness")
    info = await anyio.to_thread.run_sync(build)
    return envelope({"path": str(out)}, VERSION,
                    {"normalised": info["normalised"], "input_lufs": info.get("input_lufs"),
                     "output": info["after"], "target_lufs": lufs, "clips": len(clips)},
                    path=str(out))
