"""Caption files (SRT / WebVTT) from dialogue timing.

Accessibility and platform requirements (and plain good taste) decide the rules: at most two rows of 42
characters per cue, no overlapping cues, no control characters, and never the ``-->`` token inside text,
which would corrupt the file's own syntax.
"""

from __future__ import annotations

import re
from typing import Any

ROW = 42
ROWS = 2
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean(text: str) -> str:
    text = _CONTROL.sub("", str(text)).replace("-->", "->")
    return re.sub(r"\s+", " ", text).strip()


def wrap(text: str, width: int = ROW) -> list[str]:
    """Greedy word wrap; a single over-long word is left whole rather than broken."""
    rows: list[str] = []
    current = ""
    for word in text.split(" "):
        if current and len(current) + 1 + len(word) > width:
            rows.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        rows.append(current)
    return rows


def _chunks(text: str) -> list[str]:
    """Split text into pieces that each wrap to at most ROWS rows.

    Counting characters is not enough: greedy wrapping wastes space at row ends, so 80 characters can need
    three 42-character rows. The wrap itself is the measure.
    """
    out: list[str] = []
    current = ""
    for word in text.split(" "):
        candidate = f"{current} {word}".strip()
        if current and len(wrap(candidate)) > ROWS:
            out.append(current)
            current = word
        else:
            current = candidate
    if current:
        out.append(current)
    return out


def split_cues(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate, clean, split over-long lines in proportion to their length, and remove overlaps."""
    cues: list[dict[str, Any]] = []
    for line in lines:
        start, end = float(line["start"]), float(line["end"])
        if start < 0 or end <= start:
            raise ValueError(f"invalid caption timing: start={start} end={end}")
        text = clean(line.get("text", ""))
        if not text:
            continue
        if line.get("speaker"):
            text = f"{clean(line['speaker'])}: {text}"
        pieces = _chunks(text)
        total = sum(len(p) for p in pieces)
        t = start
        for i, piece in enumerate(pieces):
            t_end = end if i == len(pieces) - 1 else t + (end - start) * len(piece) / total
            cues.append({"start": t, "end": t_end, "text": piece})
            t = t_end
    cues.sort(key=lambda c: c["start"])
    for a, b in zip(cues, cues[1:], strict=False):
        if a["end"] > b["start"]:
            a["end"] = max(a["start"] + 0.05, b["start"] - 0.001)
    return cues


def _timecode(seconds: float, sep: str) -> str:
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def _block(i: int, cue: dict[str, Any], sep: str, numbered: bool) -> str:
    head = f"{i}\n" if numbered else ""
    return f"{head}{_timecode(cue['start'], sep)} --> {_timecode(cue['end'], sep)}\n" + "\n".join(wrap(cue["text"])) + "\n"


def build_srt(lines: list[dict[str, Any]]) -> str:
    return "\n".join(_block(i, c, ",", True) for i, c in enumerate(split_cues(lines), 1))


def build_vtt(lines: list[dict[str, Any]]) -> str:
    return "WEBVTT\n\n" + "\n".join(_block(i, c, ".", False) for i, c in enumerate(split_cues(lines), 1))
