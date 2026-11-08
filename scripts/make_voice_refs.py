"""Make each character's reference voice: a few seconds of their Kokoro voice (Apache-2.0), pitched for their age.

    python scripts/make_voice_refs.py [--series mimi_and_biscuit]

Chatterbox learns a voice from a short clip. Using our own Kokoro voices keeps every character's voice free of anyone's
real voice and of any licence question, and keeps them recognisably themselves if a film ever falls back to Kokoro.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

OUT = ROOT / "assets_library" / "voices"
# Lively on purpose: the engine copies how the reference speaks as well as how it sounds.
READING = ("Oh wow, look at that! Can you see it? It's so big, and so shiny! "
           "Come on, let's go and find out. Are you ready? One, two, three, go!")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--series", default="mimi_and_biscuit")
    a = ap.parse_args()
    import imageio_ffmpeg

    from forge_servers.audio.kokoro_engine import KokoroEngine
    from forge_servers.audio.voices import lang_of

    bible = json.loads((ROOT / "config" / "series" / f"{a.series}.json").read_text(encoding="utf-8"))
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    OUT.mkdir(parents=True, exist_ok=True)
    cast = [bible["narrator"], *bible["characters"]]
    for c in cast:
        design = c.get("design") or {}
        voice = design.get("voice_id")
        if not voice:
            continue
        samples, sr = KokoroEngine.synthesize(READING, voice, lang_of(voice), 1.0)
        raw = OUT / f"{c['id']}.raw.wav"
        with wave.open(str(raw), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        pitch = float(design.get("pitch") or 0.0)
        ratio = 2 ** (pitch / 12)
        chain = f"asetrate=24000*{ratio:.5f},aresample=24000,atempo={1 / ratio:.5f}" if pitch else "anull"
        dest = OUT / f"{c['id']}.wav"
        subprocess.run([ff, "-loglevel", "error", "-y", "-i", str(raw), "-af", chain, "-ar", "24000", "-ac", "1", str(dest)], check=True)
        raw.unlink()
        print(f"{c['id']:10s} {voice:12s} pitch {pitch:+.1f} -> {dest.name}")


if __name__ == "__main__":
    main()
