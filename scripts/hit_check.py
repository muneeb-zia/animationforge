"""Music-hit QC: does every big hit (a take's accent, a landing, a ta-da) sound on its frame in the finished film, and
where did the music put its beat?

    python scripts/hit_check.py film.mp4 --timeline <project>/timeline_v1.json [--mix <project>/audio/mix_final_v1.wav]

The hit times are rebuilt from the timeline exactly as the mixer was given them (``shorts_audio.cues_for``). For each,
the strongest attack in the film's sound within ``WINDOW`` of it is found (the orchestra's stab is the loudest new
sound there: the music has stepped back or stopped for it) and its distance from the hit is printed in frames.
With the mix's ``.hits.json`` beside it (written by forge-audio's ``mix_shorts``), it also prints which hits the music
was re-timed to land a beat on, at what tempo, and where it stopped for a take. Exits 1 if a hit is more than a frame
off.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from services.audio import beatfit, orchestra  # noqa: E402
from services.audio.shorts_audio import cues_for  # noqa: E402

WINDOW = 0.12   # s either side of a hit searched for its attack (a stab is never placed further off than this)


def hits_of(timeline: dict[str, Any]) -> list[tuple[str, float]]:
    """(tag, film time) of every cue the music makes room for, as the mixer was given them."""
    cues = cues_for(timeline["shots"], [], gentle=True)
    return sorted({(str(c["tag"]), round(float(c["start"]), 4)) for c in cues if c["tag"] in orchestra.HITS}, key=lambda c: c[1])


def attack_near(env: np.ndarray, t: float) -> float:
    """Film time of the strongest attack within ``WINDOW`` of *t* (``onset_envelope`` values are 10 ms apart)."""
    rate = beatfit.SR / beatfit.HOP
    a, b = max(0, int((t - WINDOW) * rate)), min(len(env), int((t + WINDOW) * rate) + 1)
    if b <= a:
        return float("nan")
    return (a + int(np.argmax(env[a:b]))) / rate + beatfit.ONSET_DELAY


def film_sound(video: Path) -> np.ndarray:
    import imageio_ffmpeg

    raw = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar",
                          str(beatfit.SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def check(video: Path, timeline: dict[str, Any]) -> list[dict[str, Any]]:
    fps = float(timeline.get("fps") or beatfit.FPS)
    env = beatfit.onset_envelope(film_sound(video))
    rows = []
    for tag, t in hits_of(timeline):
        at = attack_near(env, t)
        frames = (at - t) * fps
        rows.append({"tag": tag, "t": t, "heard_at": round(at, 3), "frames": round(frames, 2), "ok": abs(frames) <= 1.0})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video", type=Path)
    ap.add_argument("--timeline", type=Path, required=True)
    ap.add_argument("--mix", type=Path, help="the film's mix WAV; its .hits.json says where the music put its beats")
    a = ap.parse_args()
    timeline = json.loads(a.timeline.read_text(encoding="utf-8"))
    rows = check(a.video, timeline)
    plan: dict[str, Any] = {}
    sidecar = (a.mix or a.timeline.parent / "audio" / "mix_final_v1.wav").with_suffix(".hits.json")
    if sidecar.is_file():
        plan = json.loads(sidecar.read_text(encoding="utf-8"))
    beats = {round(h["t"], 3): (m, h) for m in plan.get("music") or [] for h in m.get("hits") or []}
    stops = {round(s, 3) for s, _ in plan.get("stops") or []}
    for r in rows:
        m, h = beats.get(round(r["t"], 3), (None, None))
        music = "music not re-timed" if h is None else (
            f"on a beat of {m['track']} at {m['bpm'] * h['rate']:.0f} BPM" if h["aligned"] else f"off the beat ({h.get('why')})")
        stop = ", music stopped" if round(r["t"], 3) in stops else ""
        print(f"{'ok ' if r['ok'] else 'BAD'} {r['t']:6.2f}s {r['tag']:11} heard {r['frames']:+5.2f} frames  {music}{stop}")
    for m in plan.get("music") or []:
        if not m.get("fitted"):
            print(f"    {m['track']}: not re-timed (beat steadiness {m['steady']}, {m['bpm']} BPM)")
    bad = sum(not r["ok"] for r in rows)
    print(f"{len(rows) - bad} of {len(rows)} hits within a frame")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
