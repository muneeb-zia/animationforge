"""What was actually said, and when: whisper.cpp on the CPU, entirely offline."""

from __future__ import annotations

import difflib
import json
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
WHISPER = ROOT / "models" / "whisper" / "Release" / "whisper-cli.exe"
MODEL = ROOT / "models" / "whisper" / "ggml-base.en.bin"


def available() -> bool:
    return WHISPER.is_file() and MODEL.is_file()


def norm(word: str) -> str:
    return re.sub(r"[^a-z0-9']", "", word.lower())


def transcribe(media: Path, ffmpeg: str | None = None) -> list[dict[str, Any]]:
    """[{"start", "end", "text"}], one word each, for a film's or a clip's sound."""
    if ffmpeg is None:
        import imageio_ffmpeg

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(media), "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True)
        base = Path(tmp) / "out"
        subprocess.run([str(WHISPER), "-m", str(MODEL), "-f", str(wav), "-oj", "-of", str(base), "-np", "-l", "en", "-ml", "1", "-sow"], check=True, capture_output=True)  # one word per segment: exact timing
        doc = json.loads(base.with_suffix(".json").read_text(encoding="utf-8", errors="replace"))
    out = []
    for seg in doc.get("transcription", []):
        text = str(seg.get("text", "")).strip()
        if text and not re.fullmatch(r"[\[(].*[\])]", text):  # "[MUSIC]" is not speech
            out.append({"start": seg["offsets"]["from"] / 1000, "end": seg["offsets"]["to"] / 1000, "text": text})
    return out


def seconds_of(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as w:
        return w.getnframes() / w.getframerate()


def fit_words(spoken: str, heard: list[dict[str, Any]], total: float) -> tuple[list[dict[str, Any]], float]:
    """Every word of the script with when it is said, from what whisper heard, so the spelling stays the script's. Also how much of it was heard, 0-1."""
    want = spoken.split()
    a, b = [norm(w) for w in want], [norm(h["text"]) for h in heard]
    times: list[tuple[float, float] | None] = [None] * len(want)
    for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(m.size):
            times[m.a + k] = (float(heard[m.b + k]["start"]), float(heard[m.b + k]["end"]))
    known = [i for i, x in enumerate(times) if x is not None]
    share = len(known) / max(1, len(want))
    if not known:
        step = total / max(1, len(want))
        return [{"text": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(want)], 0.0
    out = []
    for i, w in enumerate(want):
        if times[i] is not None:
            s, e = times[i]  # type: ignore[misc]
        else:  # not heard: between the neighbours that were
            before = max((k for k in known if k < i), default=None)
            after = min((k for k in known if k > i), default=None)
            lo = times[before][1] if before is not None else 0.0  # type: ignore[index]
            hi = times[after][0] if after is not None else total  # type: ignore[index]
            span_a, span_b = (before if before is not None else -1), (after if after is not None else len(want))
            s = lo + (hi - lo) * (i - span_a - 1) / max(1, span_b - span_a - 1)
            e = lo + (hi - lo) * (i - span_a) / max(1, span_b - span_a - 1)
        out.append({"text": w, "start": round(s, 3), "end": round(max(e, s + 0.08), 3)})
    return out, round(share, 3)
