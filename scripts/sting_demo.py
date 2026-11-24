"""Before/after of the cartoon orchestra: the same five moments over the same library music, mixed the way a film is.

    .venv/Scripts/python.exe scripts/sting_demo.py --out data/stings/demo [--music caketown]

``before.wav``: the effects alone (as films were mixed until 2026-11-24). ``after.wav``: the same effects with the orchestra
playing each action in the music's chord at that moment, and the music stepping back for each hit. ``chords.txt`` lists
what chord each sting was played in.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import imageio_ffmpeg  # noqa: E402

from forge_blender_runtime import acting  # noqa: E402
from services.audio import beatfit, orchestra  # noqa: E402
from services.audio import shorts_audio as sa  # noqa: E402

NAMES = "C C# D D# E F F# G G# A A# B".split()
# a dash, a wild take, a topple and its landing, a plan that fails, and a win
BEATS: list[dict[str, Any]] = [{"t": 1.5, "to": [1.0, 0.0]}, {"t": 4.0, "pose": "shock"}, {"t": 7.0, "tip": 86}]
EXTRA: list[dict[str, Any]] = [{"tag": "sad_trombone", "start": 10.2, "gain": 0.4}, {"tag": "tada", "start": 12.6, "gain": 0.45}]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--music", default="caketown")
    ap.add_argument("--seconds", type=float, default=15.0)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    library = ROOT / "assets_library"
    track = next((library / "audio" / "music").glob(a.music + ".*"))
    plain_bed = sa.music_bed(track, a.seconds, ff)
    cues = sa.acting_cues(BEATS, 0.0, "wood", gentle=True)
    big = sorted({float(c["start"]) for c in cues + EXTRA if c["tag"] in orchestra.HITS})
    fit: list[dict[str, Any]] = []
    fitted_bed = sa.music_bed(track, a.seconds, ff, hits=big, report=fit)
    lines = []
    for name, orchestral, on_beat in (("before", False, False), ("after", True, False), ("on_the_beat", True, True)):
        bed = fitted_bed if on_beat else plain_bed
        effects, hits = [], []
        for i, c in enumerate(cues + EXTRA):
            tag, start, gain = c["tag"], float(c["start"]), float(c["gain"])
            if tag == "sting_take" and not orchestral:
                tag, gain = "boing", 0.22 * 0.7  # what a take's accent was until now
            elif tag.startswith("sting_") and not orchestral:
                continue  # films before this change had no orchestra layer
            played = orchestra.play(library, tag, bed, start, seed=i, loud=gain >= 0.4) if orchestral and orchestra.handles(tag) else None
            if played is not None:
                data, lead = played
                effects.append((data, max(0.0, start - lead), gain, 0.0))
                if tag in orchestra.HITS:
                    hits.append(start)
                chord = orchestra.key_at(bed, start) if tag in orchestra.HOME else orchestra.chord_at(bed, start)
                lines.append(f"{name:11} {start:5.2f} s  {tag:13} in {NAMES[chord[0]]}{'' if chord[1] else 'm'}")
                continue
            data, _ = sa.sfx_audio(library, tag, ff, seed=i)
            effects.append((data, start, gain, sa.pan_for(i, start)))
        takes = [float(c["start"]) for c in cues if c["tag"] in orchestra.STOPS]
        stops = [(s, beatfit.beat_at(fit, s)) for s in orchestra.spaced(takes)] if on_beat else []
        mixed = sa.mix_stereo(a.seconds, voice=[], music=bed, effects=effects, hits=hits, stops=stops)
        sa.write_stereo(a.out / f"{name}.wav", mixed)
    for f in fit:
        lines.append(f"music {f['track']}: {f['bpm']} BPM, steadiness {f['steady']}, re-timed {f['fitted']}")
        lines += [f"   hit {h['t']:5.2f} s  " + (f"on a beat at {f['bpm'] * h['rate']:.1f} BPM" if h["aligned"] else f"off the beat: {h['why']}")
                  for h in f["hits"]]
    (a.out / "chords.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"take accent at {4.0 + acting.SPEEDS['take'][1]:.2f} s, landing at {7.0 + acting.TIP_DUR:.2f} s")


if __name__ == "__main__":
    main()
