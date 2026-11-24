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
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from services.audio.align import available, transcribe  # noqa: E402,F401
from services.audio.takes import judged  # noqa: E402  # a bark or a laugh: only its timing can be checked

PASS_RATIO = 0.6       # how alike a heard line and its script must be (speech models mishear names)
MAX_LATE = 0.45        # seconds a line may start away from where the picture expects it


PAD = 0.4             # seconds kept either side of a line when it is cut out of the film to be heard alone
RATE = 16000
SEARCH = 1.5          # seconds either side of where the line should be, searched for its own recording
FOUND = 0.3           # correlation above which that recording was found in the film's sound


def _words(s: str) -> str:
    return " ".join(re.findall(r"[a-z']+", s.lower()))


def _ratio(want: str, got: str) -> float:
    return difflib.SequenceMatcher(None, want, got).find_longest_match(0, len(want), 0, len(got)).size / max(1, len(want))


def check_lines(heard: list[dict[str, Any]], shots: list[dict[str, Any]], alone: dict[str, str] | None = None,
                placed: dict[str, float] | None = None) -> list[dict[str, Any]]:
    """Each scripted line against what was heard around its time: said? on time? ``ok`` = both.

    Whisper's timestamps over a whole film are coarse: in reel v5 (2026-11-24) "Biscuit hid." came back as "hid", its
    first word stamped two seconds early, and two lines read as 0.8 and 1.2 s late, although each line cut out of the
    film by itself was heard in full. So ``alone`` (what was heard in each line, by key, cut out by itself) also counts
    as said, and ``placed`` (where the line's own recording was found in the film's sound, seconds from its planned
    start) is the exact timing, used instead of whisper's whenever it was measured."""
    rows = []
    for sh in shots:
        for ln in sh.get("lines") or []:
            start = float(sh["start"]) + float(ln["start"])
            end = float(sh["start"]) + float(ln["end"])
            near = [h for h in heard if h["end"] > start - 0.8 and h["start"] < end + 0.8]
            got = _words(" ".join(h["text"] for h in near))
            want = _words(ln["text"])
            ratio = _ratio(want, got)
            solo = _words((alone or {}).get(str(ln.get("key", "")), ""))
            if solo and _ratio(want, solo) > ratio:
                got, ratio = solo, _ratio(want, solo)
            first = want.split(" ")[0] if want else ""
            starts = [h["start"] for h in near if _words(h["text"]) == first] or [h["start"] for h in near]
            late = min((abs(s - start) for s in starts), default=None)
            if str(ln.get("key", "")) in (placed or {}):
                late = abs((placed or {})[str(ln["key"])])
            rows.append({"t": round(start, 2), "who": ln.get("name", ""), "line": ln["text"], "heard": got[:90],
                         "match": round(ratio, 2), "offset_s": None if late is None else round(late, 2),
                         "ok": (ratio >= PASS_RATIO or not judged(ln["text"])) and late is not None and late <= MAX_LATE})
    return rows


def _pcm(ff: str, src: Path, a: float | None = None, b: float | None = None) -> Any:
    import subprocess

    import numpy as np

    cut = ["-ss", f"{a:.3f}", "-to", f"{b:.3f}"] if a is not None and b is not None else []
    raw = subprocess.run([ff, "-v", "error", *cut, "-i", str(src), "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def placed_at(film: Any, clip: Any) -> tuple[int, float]:
    """Where a line's own recording sits in a stretch of the film's sound: (sample offset, normalised correlation)."""
    import numpy as np

    if len(clip) == 0 or len(film) < len(clip):
        return 0, 0.0
    n = 1 << int(np.ceil(np.log2(len(film) + len(clip))))
    corr = np.fft.irfft(np.fft.rfft(film, n) * np.conj(np.fft.rfft(clip, n)), n)[: len(film) - len(clip) + 1]
    energy = np.sqrt(np.convolve(film.astype(np.float64) ** 2, np.ones(len(clip)), "valid")) * np.linalg.norm(clip)
    score = corr / np.maximum(energy, 1e-9)
    best = int(np.argmax(score))
    return best, float(score[best])



def hear_alone(video: Path, shots: list[dict[str, Any]]) -> tuple[dict[str, str], dict[str, float]]:
    """Each line cut out of the film (with the music and effects under it, as a viewer hears it) and heard by itself;
    and, where the line's own recording is on disk, exactly how far from its planned time it sits in the film."""
    import subprocess
    import tempfile

    import imageio_ffmpeg

    from services.audio import takes

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    heard: dict[str, str] = {}
    offset: dict[str, float] = {}
    with tempfile.TemporaryDirectory() as tmp:
        for sh in shots:
            for ln in sh.get("lines") or []:
                if "key" not in ln:
                    continue
                key, start = str(ln["key"]), float(sh["start"]) + float(ln["start"])
                end = float(sh["start"]) + float(ln["end"])
                wav = Path(tmp) / f"{key}.wav"
                subprocess.run([ff, "-v", "error", "-y", "-ss", f"{max(0.0, start - PAD):.3f}", "-to", f"{end + PAD:.3f}",
                                "-i", str(video), "-vn", "-ac", "1", "-ar", str(RATE), str(wav)], check=True)
                heard[key] = takes.listen(wav) or ""
                own = Path(str(ln.get("audio", "")))
                if own.is_file():
                    a = max(0.0, start - SEARCH)
                    at, score = placed_at(_pcm(ff, video, a, end + SEARCH), _pcm(ff, own))
                    if score >= FOUND:
                        offset[key] = a + at / RATE - start
    return heard, offset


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
    rows = check_lines(heard, timeline["shots"], *hear_alone(a.video, timeline["shots"]))
    for r in rows:
        print(f"{'ok ' if r['ok'] else 'BAD'} {r['t']:6.1f}s match {r['match']:.2f} off {r['offset_s']}  "
              f"{r['who']}: {r['line']}\n      heard: {r['heard']}")
    bad = sum(not r["ok"] for r in rows)
    print(f"{len(rows) - bad} of {len(rows)} lines OK")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
