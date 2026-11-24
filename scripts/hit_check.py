"""Music-hit QC: does every big hit (a take's accent, a landing, a ta-da) sound on its frame in the finished film, and
where did the music put its beat?

    python scripts/hit_check.py film.mp4 --timeline <project>/timeline_v1.json [--mix <project>/audio/mix_final_v1.wav]

The hit times are rebuilt from the timeline exactly as the mixer was given them (``shorts_audio.cues_for``). Each hit's
attack is timed on the mix's ``.orchestra.wav`` (the big hits alone, written by forge-audio's ``mix_shorts``) and moved
by how late the film's sound runs against its timeline (measured from where each voice line's own recording sits in
the film); its distance from the hit is printed in frames. Without that track, the strongest attack in the film's own
sound within ``WINDOW`` of the hit is used, which can be another sound starting there.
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


def film_offset(video: Path, timeline: dict[str, Any]) -> float | None:
    """How late the film's sound runs against its timeline (s): the median of where each voice line's own recording
    is found in the film (``hear.placed_at``), so the mixer's limiter and the encoder are all counted."""
    import imageio_ffmpeg

    from scripts.hear import FOUND, RATE, SEARCH, _pcm, placed_at

    ff, found = imageio_ffmpeg.get_ffmpeg_exe(), []
    for sh in timeline["shots"]:
        for ln in sh.get("lines") or []:
            own = Path(str(ln.get("audio", "")))
            if not own.is_file():
                continue
            start = float(sh["start"]) + float(ln["start"])
            a = max(0.0, start - SEARCH)
            at, score = placed_at(_pcm(ff, video, a, float(sh["start"]) + float(ln["end"]) + SEARCH), _pcm(ff, own))
            if score >= FOUND:
                found.append(a + at / RATE - start)
    return float(np.median(found)) if found else None


def check(video: Path, timeline: dict[str, Any], stem: Path | None = None) -> tuple[list[dict[str, Any]], str]:
    """Each hit's attack against its frame. With the mix's ``.orchestra.wav`` (the big hits alone) each attack is timed
    there, where nothing else sounds on top of it, and moved by the film's measured offset: in a full mix the strongest
    attack near a hit was often something else (a crash 160 ms before a take, a line of dialogue over a landing, in
    Episode 7). Without it, the strongest attack in the film's own sound is used."""
    fps = float(timeline.get("fps") or beatfit.FPS)
    offset = film_offset(video, timeline) if stem is not None and stem.is_file() else None
    if offset is not None and stem is not None:
        import wave

        with wave.open(str(stem), "rb") as w:
            env = beatfit.onset_envelope(np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768)
        how = f"timed on the mix's hits track, the film's sound measured {offset * 1000:+.1f} ms against its timeline"
    else:
        env, offset = beatfit.onset_envelope(film_sound(video)), 0.0
        how = "timed in the film's full sound (no hits track beside the mix): other sounds may be picked"
    rows = []
    for tag, t in hits_of(timeline):
        at = attack_near(env, t) + offset
        frames = (at - t) * fps
        rows.append({"tag": tag, "t": t, "heard_at": round(at, 3), "frames": round(frames, 2), "ok": abs(frames) <= 1.0})
    return rows, how


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video", type=Path)
    ap.add_argument("--timeline", type=Path, required=True)
    ap.add_argument("--mix", type=Path, help="the film's mix WAV; its .hits.json says where the music put its beats")
    a = ap.parse_args()
    timeline = json.loads(a.timeline.read_text(encoding="utf-8"))
    mix = a.mix or a.timeline.parent / "audio" / "mix_final_v1.wav"
    rows, how = check(a.video, timeline, mix.with_suffix(".orchestra.wav"))
    print(how)
    plan: dict[str, Any] = {}
    sidecar = mix.with_suffix(".hits.json")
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
