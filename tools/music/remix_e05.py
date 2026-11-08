"""Rebuild E5's final mix exactly as mix_shorts made it, optionally splicing sung pieces into the music bed.

    python remix_e05.py out.wav [song_plan.json]

song_plan.json: {"song": "take.wav", "level": 1.0, "pieces": [{"src": [a, b], "at": t, "fade_in": .5, "fade_out": .8}]}
In each piece the film's own music fades out and the song (src seconds a..b) plays at film time t.
"""
import json, os, sys
from pathlib import Path
import numpy as np

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))
from core.config import get_settings  # noqa: E402
from services.audio import ambience as amb  # noqa: E402
from services.audio import shorts_audio as sa  # noqa: E402
from forge_servers.audio import loudness  # noqa: E402
from services.audio.shorts_audio import cues_for  # noqa: E402
from services.orchestrator.graph import _caption_beats  # noqa: E402
import imageio_ffmpeg  # noqa: E402

P = ROOT / "data/toon/projects/c1e4e1f4-67d5-42c6-9379-647a134936e5"
tl = json.loads((P / "timeline_v1.json").read_text(encoding="utf-8"))
story = json.loads((P / "story/story_v2.json").read_text(encoding="utf-8"))
out = Path(sys.argv[1])
plan = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")) if len(sys.argv) > 2 else None
ff = imageio_ffmpeg.get_ffmpeg_exe()
library = Path(get_settings().asset_library)
SR = sa.SR

# the payload graph._mix sends
scenes = story.get("scenes") or []
places = {str(s.get("id")): amb.place_of(s) for s in scenes}
offscreen = {c["id"] for c in story.get("characters") or [] if c.get("offscreen")}
clips = [(Path(ln["audio"]), sh["start"] + ln["start"], "" if ln.get("character_id") in offscreen else places.get(str(sh.get("scene_id")), ""))
         for sh in tl["shots"] for ln in sh["lines"] if ln.get("audio")]
mood = (tl.get("music") or {}).get("mood", "playful")
cues = cues_for(tl["shots"], _caption_beats(tl), gentle=(story.get("style_guide") or {}).get("pace") == "gentle",
                surfaces={k: amb.surface_of(v) for k, v in places.items()})
ambience = amb.segments_for(tl["shots"], scenes)
music_plan = amb.music_segments(tl["shots"], mood)
seed = len(tl["shots"])
duration = tl["duration"]
extend = float(plan.get("extend", 0.0)) if plan else 0.0
if extend:  # the song rings on over black after the picture's fade: the night's air goes on with it
    duration = round(duration + extend, 3)
    ambience[-1] = {**ambience[-1], "t1": duration}

# the body of mix_shorts.build()
voice = [(sa.decode(p, ff).mean(axis=1), s) for p, s, _ in clips]
bed, assets = amb.music_track(duration, music_plan, library, ff, seed)
effects = []
for (data, start), (_, _, room) in zip(voice, clips, strict=True):
    tail = amb.room_tail(data, room)
    if tail is not None:
        effects.append((tail, start, 1.0, 0.0))
place_bed, recordings = amb.bed(duration, ambience, library, ff, seed)
for i, c in enumerate(cues[:400]):
    data, src = sa.sfx_audio(library, str(c["tag"]), ff, seed=i + seed)
    effects.append((data, float(c["start"]), float(c.get("gain", 0.7)), sa.pan_for(i, float(c["start"]))))

report = {"duration": duration, "lullaby_rms_132_137": float(np.sqrt((bed[int(132.5 * sa.SR): int(137 * sa.SR)] ** 2).mean()))}
if plan:
    song = sa.decode(Path(plan["song"]), ff)  # stereo at the mix's rate
    lvl = float(plan.get("level", 1.0))
    total = len(bed)
    keep = np.ones(total, dtype=np.float32)
    add = np.zeros_like(bed)
    for pc in plan["pieces"]:
        a, b = pc["src"]; t = pc["at"]
        part = song[int(a * SR): int(b * SR)].copy()
        fi, fo = int(pc.get("fade_in", 0.5) * SR), int(pc.get("fade_out", 0.8) * SR)
        part[:fi] *= np.sin(np.linspace(0, np.pi / 2, fi))[:, None] ** 2
        part[-fo:] *= np.cos(np.linspace(0, np.pi / 2, fo))[:, None] ** 2
        s = int(t * SR); e = min(total, s + len(part))
        add[s:e] += part[: e - s] * lvl * float(pc.get("gain", 1.0))
        # the film's own music makes way: down across the fade in, back up across the fade out
        dip = float(pc.get("music_left", 0.0))
        env = np.full(e - s, dip, dtype=np.float32)
        r_in = min(fi, e - s); r_out = min(fo, e - s)
        env[:r_in] = np.linspace(1, dip, r_in); env[-r_out:] = np.linspace(dip, 1, r_out) if pc.get("music_back", True) else dip
        keep[s:e] = np.minimum(keep[s:e], env)
        if not pc.get("music_back", True):
            keep[e:] = dip
        seg = bed[s:e]
        report.setdefault("pieces", []).append({"at": t, "film_music_rms": float(np.sqrt((seg ** 2).mean())),
                                                "song_rms": float(np.sqrt(((part * lvl) ** 2).mean()))})
    bed = bed * keep[:, None] + add
    # a singer gets the room a speaker gets: the place's air sinks under her and the effects soften
    air_left, fx_left = float(plan.get("air_left", 1.0)), float(plan.get("fx_left", 1.0))
    sung = np.zeros(total, dtype=np.float32)
    for pc in plan["pieces"]:
        if pc.get("sung", True):
            n_part = int((pc["src"][1] - pc["src"][0]) * SR); s = int(pc["at"] * SR); e = min(total, s + n_part)
            ramp = min(int(0.5 * SR), (e - s) // 2)
            env = np.ones(e - s, dtype=np.float32); env[:ramp] = np.linspace(0, 1, ramp); env[-ramp:] = np.linspace(1, 0, ramp)
            sung[s:e] = np.maximum(sung[s:e], env)
    place_bed = place_bed[:total].copy()
    place_bed *= (1.0 - (1.0 - air_left) * sung[: len(place_bed)])[:, None]
    effects = [(d, st, g * (1.0 - (1.0 - fx_left) * float(sung[min(total - 1, int(st * SR))])), pan) for d, st, g, pan in effects]

mixed = sa.mix_stereo(duration, voice=voice, music=bed, effects=effects, ambience=place_bed)
pre = out.with_name(out.stem + ".premix.wav")
sa.write_stereo(pre, mixed)
info = loudness.normalise(pre, out, loudness.resolve_target("web"), channels=2)
loudness.limit(out, ff)
pre.unlink(missing_ok=True)
report["loudness"] = loudness.measure(out)
print(json.dumps(report, indent=1, default=str)[:3000])
