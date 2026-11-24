"""Measure every designed voice (tools/voicedesign/design.py) and pick each character's best take, without anyone's ears.

    .venv/Scripts/python.exe scripts/pick_voices.py --designed data/voicedesign/v1 [--install]

A take is good when:
* its pitch suits who it is (a five-year-old is not at a man's pitch; ``BANDS``),
* whisper understands its reading of the passage (``wer``), with no word a child must not hear,
* and it survives the acting voice: Chatterbox Turbo, given the take as its reference, says two test lines that whisper
  understands and that still sound like the take (``match``, the engine's own speaker encoder).

``--install`` copies each winner to ``assets_library/voices/<id>.wav`` (24 kHz mono), after saving the old references in
``assets_library/voices/kokoro_v1/``. The report (``picked.json``, ``picked.md``) lists every take's numbers.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.audio import takes  # noqa: E402
from services.audio.align import available, transcribe  # noqa: E402

VOICE_PY = ROOT / "tools" / "voice" / ".venv" / "Scripts" / "python.exe"
BENCH = ROOT / "tools" / "voice" / "bench.py"
VOICES = ROOT / "assets_library" / "voices"
READING = ("Oh wow, look at that! Can you see it? It's so big, and so shiny! "
           "Come on, let's go and find out. Are you ready? One, two, three, go!")
TESTS = ("Look! The kite is flying all by itself!", "My tower fell down, but we can build it again.")
# median pitch (Hz) a voice should sit in, reading an excited passage (it lifts a child by 100 Hz or more): children
# 220-520, a cartoon puppy higher, women 160-270, men 85-165. The old pitched-up adult voices measured Mimi 245, Tobi 120,
# Leo 146 and Biscuit 156 Hz (librosa pyin agrees within 5 Hz); the first designed takes, Mimi 499 and Tobi 337.
BANDS = {"mimi": (260, 520), "tobi": (220, 440), "leo": (230, 460), "biscuit": (280, 650), "mama": (165, 270),
         "papa": (85, 165), "nana": (150, 260), "narrator": (160, 270)}


def wer(said: str, heard: str) -> float:
    a = [w for w in takes.words(said) if w not in takes.NOISES]
    b = [w for w in takes.words(heard) if w not in takes.NOISES]
    d = list(range(len(b) + 1))
    for i, wa in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, wb in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (wa != wb))
    return d[len(b)] / max(1, len(a))


def heard(path: Path) -> str:
    return " ".join(w["text"] for w in transcribe(path)).strip()


def score(row: dict[str, Any]) -> float:
    """Higher is better. A take outside its pitch band or with an unclean word cannot win; nearer the middle of the band
    is better (the top of a child's band is shrill for a whole film)."""
    if not row["in_band"] or not row["clean"]:
        return -1.0
    lo, hi = BANDS.get(row["id"], (60, 700))
    off_centre = abs(row["f0"] - (lo + hi) / 2) / ((hi - lo) / 2)
    return row["match"] - 0.6 * row["wer"] - 0.6 * row["clone_wer"] - 0.1 * off_centre


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--designed", type=Path, required=True)
    ap.add_argument("--install", action="store_true")
    a = ap.parse_args()
    if not available():
        raise SystemExit("whisper.cpp is not installed")
    src = a.designed.resolve()
    designed = json.loads((src / "designed.json").read_text(encoding="utf-8"))
    work = src / "clone"
    work.mkdir(exist_ok=True)
    jobs = []
    for d in designed:
        ref = work / f"{Path(d['file']).stem}_24k.wav"  # the acting voice's own rate, as the installed references are
        subprocess.run([_ffmpeg(), "-loglevel", "error", "-y", "-i", str(src / d["file"]), "-ar", "24000", "-ac", "1", str(ref)],
                       check=True)
        for i, line in enumerate(TESTS, 1):
            jobs.append({"id": f"{Path(d['file']).stem}__{i}", "ref": str(ref), "text": line, "turbo_text": line,
                         "exaggeration": 0.5, "cfg_weight": 0.5, "temperature": 0.8, "seed": 7})
    (work / "jobs.json").write_text(json.dumps(jobs, indent=1), encoding="utf-8")
    env = {**os.environ, "HF_HOME": str(ROOT / "models" / "chatterbox"), "HF_HUB_OFFLINE": "1", "PYTHONUTF8": "1"}
    subprocess.run([str(VOICE_PY), "-I", str(BENCH), "--engine", "turbo", "--jobs", str(work / "jobs.json"), "--out", str(work)],
                   check=True, env=env, cwd=str(ROOT / "models"), stdin=subprocess.DEVNULL)
    clones = {r["id"]: r for r in json.loads((work / "result_turbo.json").read_text(encoding="utf-8"))["lines"]}
    rows = []
    for d in designed:
        stem = Path(d["file"]).stem
        said = heard(src / d["file"])
        outs = [clones[f"{stem}__{i}"] for i in range(1, len(TESTS) + 1)]
        clone_heard = [heard(Path(o["wav"])) for o in outs]
        f0 = _median_f0(work / f"{stem}_24k.wav")
        lo, hi = BANDS.get(d["id"], (60, 700))
        row = {"id": d["id"], "take": d["take"], "file": d["file"], "seconds": d["seconds"], "f0": f0,
               "in_band": lo <= f0 <= hi, "wer": round(wer(READING, said), 3), "heard": said,
               "clone_wer": round(sum(wer(t, h) for t, h in zip(TESTS, clone_heard, strict=True)) / len(TESTS), 3),
               "clone_heard": clone_heard, "match": round(sum(o["voice_match"] for o in outs) / len(outs), 3),
               "clean": all(takes.clean(t, h) for t, h in zip((READING, *TESTS), (said, *clone_heard), strict=True))}
        row["score"] = round(score(row), 3)
        rows.append(row)
    picked = {}
    for cid in dict.fromkeys(r["id"] for r in rows):
        best = max((r for r in rows if r["id"] == cid), key=lambda r: r["score"])
        if best["score"] > -1:
            picked[cid] = best
    (src / "picked.json").write_text(json.dumps({"takes": rows, "picked": picked}, indent=1), encoding="utf-8")
    lines = ["| voice | take | pitch Hz | in band | reading WER | Turbo WER | Turbo match | score |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        mark = " **picked**" if picked.get(r["id"]) is r else ""
        lines.append(f"| {r['id']} | {r['take']}{mark} | {r['f0']:.0f} | {'yes' if r['in_band'] else 'no'} | {r['wer']:.2f} | "
                     f"{r['clone_wer']:.2f} | {r['match']:.3f} | {r['score']:.3f} |")
    (src / "picked.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    missing = [c for c in dict.fromkeys(r["id"] for r in rows) if c not in picked]
    if missing:
        print("no usable take for:", ", ".join(missing))
    if a.install:
        backup = VOICES / "kokoro_v1"
        backup.mkdir(parents=True, exist_ok=True)
        for cid, r in picked.items():
            old = VOICES / f"{cid}.wav"
            if old.is_file() and not (backup / old.name).is_file():
                shutil.copy2(old, backup / old.name)
            shutil.copy2(work / f"{Path(r['file']).stem}_24k.wav", old)
            print(f"installed {cid} <- {r['file']}")


def _ffmpeg() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _median_f0(path: Path) -> float:
    """Median pitch by autocorrelation over the voiced frames (numpy only)."""
    import wave

    import numpy as np

    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
    n, hop = int(0.04 * sr), int(0.01 * sr)
    lo, hi = int(sr / 700), int(sr / 70)
    level = float(np.sqrt(np.mean(x * x))) or 1e-9
    f0s = []
    for s in range(0, x.size - n, hop):
        f = x[s:s + n] - x[s:s + n].mean()
        if float(np.sqrt(np.mean(f * f))) < 0.5 * level:
            continue
        ac = np.correlate(f, f, mode="full")[n - 1:]
        if ac[0] <= 0:
            continue
        lag = lo + int(np.argmax(ac[lo:hi]))
        if ac[lag] / ac[0] > 0.45:
            f0s.append(sr / lag)
    return round(float(np.median(f0s)), 1) if f0s else 0.0


if __name__ == "__main__":
    main()
