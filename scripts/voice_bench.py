"""Chatterbox standard vs Turbo on our own characters: speed, video memory, how much the voice moves, and what whisper hears.

    .venv/Scripts/python.exe scripts/voice_bench.py --out data/voicebench/v1 [--engines standard,turbo]

Each engine runs in its own process (``tools/voice/bench.py``), so its peak video memory is its own. The same lines, the
same seeds and the same reference clips go to both. Turbo has no ``exaggeration``; it takes a feeling as a tag instead.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.audio.align import available, norm, transcribe  # noqa: E402
from services.audio.delivery import TURBO_TAGS, delivery_for  # noqa: E402

VOICE_PY = ROOT / "tools" / "voice" / ".venv" / "Scripts" / "python.exe"
BENCH = ROOT / "tools" / "voice" / "bench.py"
REFS = ROOT / "assets_library" / "voices"

LINES = [
    ("mimi", "excited", "Look! The kite is flying all by itself!"),
    ("leo", "scared", "Wait. Did you hear that funny noise?"),
    ("mimi", "sad", "My tower fell down. I worked so hard on it."),
    ("papa", "gentle", "It's okay, little one. We can build it again together."),
    ("narrator", "story", "And so the two friends shared the very last cookie."),
    ("leo", "surprised", "Whoa! It's a giant bubble!"),
    ("mimi", "whisper", "Shh. The baby bird is sleeping."),
    ("tobi", "giggly", "Hee hee, that tickles!"),
]


def turbo_text(feeling: str, text: str) -> str:
    tag = TURBO_TAGS.get(feeling, "")
    return f"{tag} {text}" if tag else text


def wer(said: str, heard: str) -> float:
    """Word error rate: edits needed to turn what whisper heard into the line, per word of the line."""
    a = [w for w in (norm(x) for x in re.sub(r"\[[^\]]*\]", " ", said).split()) if w]
    b = [w for w in (norm(x) for x in heard.split()) if w]
    d = list(range(len(b) + 1))
    for i, wa in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, wb in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (wa != wb))
    return d[len(b)] / max(1, len(a))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--engines", default="standard,turbo")
    a = ap.parse_args()
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    jobs: list[dict[str, Any]] = []
    for i, (who, feeling, text) in enumerate(LINES, 1):
        d = delivery_for(feeling)
        jobs.append({"id": f"{i:02d}_{who}_{feeling}", "ref": str(REFS / f"{who}.wav"), "text": text,
                     "turbo_text": turbo_text(feeling, text), "exaggeration": d.exaggeration, "cfg_weight": d.cfg_weight,
                     "temperature": d.temperature, "seed": 7})
    (out / "jobs.json").write_text(json.dumps(jobs, indent=1), encoding="utf-8")
    env = {**os.environ, "HF_HOME": str(ROOT / "models" / "chatterbox"), "HF_HUB_OFFLINE": "1", "PYTHONUTF8": "1"}
    results = {}
    for engine in a.engines.split(","):
        subprocess.run([str(VOICE_PY), "-I", str(BENCH), "--engine", engine, "--jobs", str(out / "jobs.json"),
                        "--out", str(out)], check=True, env=env, cwd=str(ROOT / "models"), stdin=subprocess.DEVNULL)
        results[engine] = json.loads((out / f"result_{engine}.json").read_text(encoding="utf-8"))
    if not available():
        raise SystemExit("whisper.cpp is not installed (scripts/fetch_models.py --only whisper-cpp-b5127-windows)")
    by_id = {j["id"]: j for j in jobs}
    for rep in results.values():
        for row in rep["lines"]:
            heard = " ".join(w["text"] for w in transcribe(Path(row["wav"])))
            row["heard"] = heard.strip()
            row["wer"] = round(wer(by_id[row["id"]]["text"], heard), 3)
    (out / "bench.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    print(f"{'line':28} " + "  ".join(f"{e:>34}" for e in results))
    for job in jobs:
        cells = []
        for rep in results.values():
            row = next(r for r in rep["lines"] if r["id"] == job["id"])
            cells.append(f"{row['took']:5.1f}s/{row['seconds']:4.1f}s wer {row['wer']:.2f} st±{row['st_spread']:.1f} "
                         f"match {row['voice_match']:.2f}")
        print(f"{job['id']:28} " + "  ".join(f"{c:>34}" for c in cells))
    for engine, rep in results.items():
        lines = rep["lines"]
        speak = sum(r["seconds"] for r in lines)
        print(f"{engine}: load {rep['load_s']} s, peak {rep['peak_vram_mib']} MiB on {rep['device']}, "
              f"{sum(r['took'] for r in lines) / speak:.2f} s per spoken second, "
              f"mean WER {sum(r['wer'] for r in lines) / len(lines):.3f}, "
              f"mean pitch spread {sum(r['st_spread'] for r in lines) / len(lines):.2f} st, "
              f"mean voice match {sum(r['voice_match'] for r in lines) / len(lines):.3f}")


if __name__ == "__main__":
    main()
