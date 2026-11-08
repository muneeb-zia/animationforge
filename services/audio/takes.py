"""Retakes: the acting voice sometimes adds words of its own ("So close. Chalk!"). Listen to each take; if it did, record again.

Speech recognition mishears pet noises and giggles, so a line with no real words is never sent back, and the best take is kept
even when none is perfect: a slightly wrong line beats no film.
"""

from __future__ import annotations

import difflib
import re
import subprocess
from pathlib import Path

MAX_TAKES = 3
GOOD = 0.8
NOISES = {"woof", "ha", "hee", "oof", "mmm", "um", "ah", "oh", "uh", "wah"}


def words(text: str) -> list[str]:
    return re.findall(r"[a-z']+", text.lower())


def judged(script: str) -> bool:
    """Is this line worth checking? A bark or a laugh is not something a speech model can score."""
    real = [w for w in words(script) if w not in NOISES]
    return len(real) >= 2


def score(script: str, heard: str) -> float:
    """1 = exactly the script. Missing words and added words both cost, and an added word costs more than a misheard one."""
    want, got = words(script), words(heard)
    if not want:
        return 1.0
    match = difflib.SequenceMatcher(None, want, got).find_longest_match(0, len(want), 0, len(got)).size
    extra = max(0, len(got) - len(want))
    return max(0.0, match / len(want) - 0.25 * extra)


def listen(wav: Path) -> str | None:
    """What whisper.cpp hears in a clip, or None when it is not installed (then every take is accepted)."""
    root = Path(__file__).resolve().parents[2] / "models" / "whisper"
    binary, model = root / "Release" / "whisper-cli.exe", root / "ggml-base.en.bin"
    if not binary.is_file() or not model.is_file():
        return None
    out = subprocess.run([str(binary), "-m", str(model), "-f", str(wav), "-nt", "-np", "-l", "en"], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=120).stdout
    return " ".join(out.split())


__all__ = ["GOOD", "MAX_TAKES", "judged", "listen", "score", "words"]
