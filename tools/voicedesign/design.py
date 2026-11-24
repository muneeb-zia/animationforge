"""Write each character a voice of their own from a description, with Qwen3-TTS VoiceDesign (Apache-2.0), on the CPU.

    tools/voicedesign/.venv/Scripts/python.exe -I tools/voicedesign/design.py --out data/voicedesign/v1 [--only mimi,leo] [--takes 3]

Until now the children's voices were adult Kokoro voices pitched up three semitones, and Biscuit a man's voice pitched up
seven: "a grown-up doing a child", the thing that sounded non-human. A designed voice is described, not copied from
anyone: nobody's real voice, no licence question. Each candidate reads the same lively passage; ``scripts/pick_voices.py``
measures them and the chosen one becomes the character's reference clip for the acting voice (Chatterbox Turbo).

Its own Python, because it pins transformers 4.57 and the acting voice needs 5.x.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "models" / "qwen3tts" / "VoiceDesign-1.7B"
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

# the same passage scripts/make_voice_refs.py reads: lively on purpose, the acting voice copies how the reference speaks
READING = ("Oh wow, look at that! Can you see it? It's so big, and so shiny! "
           "Come on, let's go and find out. Are you ready? One, two, three, go!")
NATURAL = " A real child speaking naturally, not an adult imitating a child."
CAST = {
    "mimi": "A bright, curious five-year-old girl. A high, clear little girl's voice, lively and full of wonder, quick to "
            "giggle, warm and expressive." + NATURAL,
    "tobi": "A thoughtful seven-year-old boy. A clear young boy's voice, earnest and careful, friendly, a little proud of "
            "what he knows." + NATURAL,
    "leo": "A shy six-year-old boy. A soft, sweet young boy's voice, a little hesitant at first, then brightening with "
           "excitement." + NATURAL,
    "biscuit": "A tiny talking cartoon puppy. A very high, squeaky, bouncy voice, breathless with excitement, playful and "
               "cute, full of energy, like a small animated pet in a children's show.",
    "mama": "A warm, kind mother in her thirties. A soft, smooth, caring woman's voice with a smile in it, gentle and "
            "reassuring, playful with her children.",
    "papa": "A tall, funny father in his late thirties. A warm, rich, deep man's voice, jolly and expressive, a little silly, "
            "always ready to laugh.",
    "nana": "A gentle grandmother in her seventies. A soft, slightly airy older woman's voice, unhurried, kind and cosy.",
    "narrator": "A warm British woman telling a story to small children. A clear, gentle, melodic voice, inviting and "
                "expressive, like reading a favourite picture book aloud.",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--takes", type=int, default=3)
    a = ap.parse_args()
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    torch.set_num_threads(max(1, (os.cpu_count() or 4) - 2))
    a.out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    model = Qwen3TTSModel.from_pretrained(str(MODEL), device_map="cpu", dtype=torch.bfloat16)
    print(f"loaded in {time.time() - t0:.0f} s", file=sys.stderr, flush=True)
    who = [w for w in a.only.split(",") if w] or list(CAST)
    log_path = a.out / "designed.json"
    log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.is_file() else []
    for cid in who:
        for k in range(a.takes):
            seed = 101 + 17 * k
            out = a.out / f"{cid}_{k + 1}.wav"
            if any(r["file"] == out.name for r in log) and out.is_file():
                continue  # a take is about 10 minutes on the CPU: never make the same one twice
            torch.manual_seed(seed)
            t1 = time.time()
            wavs, sr = model.generate_voice_design(text=READING, instruct=CAST[cid], language="English")
            sf.write(str(out), wavs[0], sr)
            row = {"id": cid, "take": k + 1, "seed": seed, "file": out.name, "seconds": round(len(wavs[0]) / sr, 2),
                   "took": round(time.time() - t1, 1), "instruct": CAST[cid]}
            log.append(row)
            print(json.dumps(row), file=sys.stderr, flush=True)
            (a.out / "designed.json").write_text(json.dumps(log, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
