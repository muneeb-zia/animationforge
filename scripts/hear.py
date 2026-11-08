"""Voice QC: listen to a finished film with whisper.cpp and compare what was said with what the storyboard says.

    python scripts/hear.py film.mp4                         # what is said, and when
    python scripts/hear.py film.mp4 --timeline timeline.json  # plus: was every line said, and did it start on time?

The director cannot hear a film. This catches what a loudness meter never will: a mangled word, a line that went
missing, a voice that drifted away from the picture. Runs on the CPU, entirely offline.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
WHISPER = ROOT / "models" / "whisper" / "Release" / "whisper-cli.exe"
MODEL = ROOT / "models" / "whisper" / "ggml-base.en.bin"
PASS_RATIO = 0.6       # how alike a heard line and its script must be (speech models mishear names)
MAX_LATE = 0.45        # seconds a line may start away from where the picture expects it


def available() -> bool:
    return WHISPER.is_file() and MODEL.is_file()


def transcribe(video: Path) -> list[dict[str, Any]]:
    """[{"start", "end", "text"}] for a film's sound track."""
    import imageio_ffmpeg

    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1",
                        "-ar", "16000", str(wav)], check=True)
        base = Path(tmp) / "out"
        subprocess.run([str(WHISPER), "-m", str(MODEL), "-f", str(wav), "-oj", "-of", str(base), "-np", "-l", "en",
                        "-ml", "1", "-sow"], check=True, capture_output=True)  # one word per segment: exact timing
        doc = json.loads((base.with_suffix(".json")).read_text(encoding="utf-8", errors="replace"))
    out = []
    for seg in doc.get("transcription", []):
        text = str(seg.get("text", "")).strip()
        if text and not re.fullmatch(r"[\[(].*[\])]", text):  # "[MUSIC]" is not speech
            out.append({"start": seg["offsets"]["from"] / 1000, "end": seg["offsets"]["to"] / 1000, "text": text})
    return out


def _words(s: str) -> str:
    return " ".join(re.findall(r"[a-z']+", s.lower()))


def check_lines(heard: list[dict[str, Any]], shots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each scripted line against what was heard around its time: said? on time? ``ok`` = both."""
    rows = []
    for sh in shots:
        for ln in sh.get("lines") or []:
            start = float(sh["start"]) + float(ln["start"])
            end = float(sh["start"]) + float(ln["end"])
            near = [h for h in heard if h["end"] > start - 0.8 and h["start"] < end + 0.8]
            got = _words(" ".join(h["text"] for h in near))
            want = _words(ln["text"])
            ratio = difflib.SequenceMatcher(None, want, got).find_longest_match(0, len(want), 0, len(got)).size / max(1, len(want))
            first = want.split(" ")[0] if want else ""
            starts = [h["start"] for h in near if _words(h["text"]) == first] or [h["start"] for h in near]
            late = min((abs(s - start) for s in starts), default=None)
            rows.append({"t": round(start, 2), "who": ln.get("name", ""), "line": ln["text"], "heard": got[:90],
                         "match": round(ratio, 2), "offset_s": None if late is None else round(late, 2),
                         "ok": ratio >= PASS_RATIO and late is not None and late <= MAX_LATE})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video", type=Path)
    ap.add_argument("--timeline", type=Path)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]  # sung lines carry symbols
    if not available():
        raise SystemExit("whisper.cpp is not installed: python scripts/fetch_models.py --only whisper-cpp-b5127-windows; "
                         "python scripts/fetch_models.py --only whisper-base-en")
    heard = transcribe(a.video)
    if not a.timeline:
        for h in heard:
            print(f"{h['start']:6.1f}s  {h['text']}")
        print(f"[{len(heard)} spoken segments]")
        return
    timeline = json.loads(a.timeline.read_text(encoding="utf-8"))
    rows = check_lines(heard, timeline["shots"])
    for r in rows:
        print(f"{'ok ' if r['ok'] else 'BAD'} {r['t']:6.1f}s match {r['match']:.2f} off {r['offset_s']}  "
              f"{r['who']}: {r['line']}\n      heard: {r['heard']}")
    bad = sum(not r["ok"] for r in rows)
    print(f"{len(rows) - bad} of {len(rows)} lines OK")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
