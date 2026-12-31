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


_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
         "nineteen").split()
_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")


def _under_100(n: int) -> list[str]:
    return [_ONES[n]] if n < 20 else [_TENS[n // 10]] + ([_ONES[n % 10]] if n % 10 else [])


def _cardinal(n: int) -> list[str]:
    if n < 100:
        return _under_100(n)
    if n < 1000:
        return [_ONES[n // 100], "hundred"] + (["and", *_under_100(n % 100)] if n % 100 else [])
    rest = n % 1000
    return [*_cardinal(n // 1000), "thousand"] + ((["and"] if rest < 100 else []) + _cardinal(rest) if rest else [])


def spelled(token: str) -> list[str]:
    """How a narrator says a number whisper wrote in digits: a year as people read it ("1845" is "eighteen forty five",
    "2014" is "twenty fourteen"), any other number as a cardinal. Anything that is not a plain number comes back as itself."""
    decimal = re.fullmatch(r"\W*(\d{1,6})\.(\d{1,4})\W*", token)
    if decimal:  # "11.2" is "eleven point two"
        return [*_cardinal(int(decimal[1])), "point", *(_ONES[int(d)] for d in decimal[2])]
    digits = norm(token)
    if not digits.isdigit() or len(digits) > 6:
        return [digits]
    n = int(digits)
    if len(digits) == 4 and (1100 <= n <= 1999 or 2010 <= n <= 2099):
        head, tail = divmod(n, 100)
        return _under_100(head) + (["hundred"] if tail == 0 else ["oh", _ONES[tail]] if tail < 10 else _under_100(tail))
    return _cardinal(n)


def readings(token: str) -> list[list[str]]:
    """Every way a narrator might say it: "911" is "nine hundred and eleven" or "nine eleven", "901" also "nine oh one", and "911's" ends in an s."""
    if owned := re.fullmatch(r"\W*(\d{1,6})(['\u2019]?)s\W*", token):  # "the 911's line", "the 1980s"
        return [[*said[:-1], norm(said[-1] + "'s") if owned[2] else said[-1][:-1] + "ies" if said[-1].endswith("y") else said[-1] + "s"] for said in readings(owned[1])]
    out, digits = [spelled(token)], norm(token)
    if len(digits) == 3 and digits.isdigit() and digits[1:] != "00":
        out.append([_ONES[int(digits[0])], *(["oh", _ONES[int(digits[2])]] if digits[1] == "0" else _under_100(int(digits[1:])))])
    return out


def fit_words(spoken: str, heard: list[dict[str, Any]], total: float) -> tuple[list[dict[str, Any]], float]:
    """Every word of the script with when it is said, from what whisper heard, so the spelling stays the script's. Also how much of it was heard, 0-1.

    Both sides are compared word by word after spelling out what whisper wrote in digits and splitting hyphens: the
    script says "eighteen forty-five", whisper writes "1845", and before this every line with a year read as fluffed."""
    want = spoken.split()
    a: list[str] = []
    a_of: list[int] = []
    for i, w in enumerate(want):
        for part in w.split("-"):
            if norm(part):
                a.append(norm(part))
                a_of.append(i)
    script = set(a)

    def as_said(token: str) -> list[str]:
        """Of the ways to say it, the one the script uses."""
        return max(readings(token), key=lambda said: sum(p in script for p in said) / max(1, len(said)))

    b: list[str] = []
    b_of: list[int] = []
    for j, h in enumerate(heard):
        for part in (p for w in str(h["text"]).split("-") for p in as_said(w)):
            if part:
                b.append(part)
                b_of.append(j)
    times: list[tuple[float, float] | None] = [None] * len(want)
    share_of = {j: b_of.count(j) for j in set(b_of)}  # one written number can be several spoken words: each gets its part of the time
    for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(m.size):
            i, src = a_of[m.a + k], b_of[m.b + k]
            h, nth = heard[src], (m.b + k) - b_of.index(src)
            t0, long = float(h["start"]), (float(h["end"]) - float(h["start"])) / share_of[src]
            s, e = t0 + nth * long, t0 + (nth + 1) * long
            got = times[i]
            times[i] = (min(s, got[0]), max(e, got[1])) if got else (s, e)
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
