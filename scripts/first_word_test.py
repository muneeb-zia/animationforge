"""Does Chatterbox Turbo swallow a line's first word, and what stops it? Same lines, same seeds, four ways of writing them.

    .venv/Scripts/python.exe scripts/first_word_test.py --out data/voicebench/firstword

Found on the v4 test reel (2026-11-24): "One block in!" was heard as "block in", "Biscuit is quick!" as "is quick", and in
the benchmark "Look!" was misheard and "Shh." lost. Each variant is scored by whether whisper hears the first word.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.audio import takes  # noqa: E402
from services.audio.align import transcribe  # noqa: E402

VOICE_PY = ROOT / "tools" / "voice" / ".venv" / "Scripts" / "python.exe"
BENCH = ROOT / "tools" / "voice" / "bench.py"
REFS = ROOT / "assets_library" / "voices"
LINES = [("narrator", "[happy]", "One block in!"), ("narrator", "[happy]", "Biscuit is quick!"),
         ("mimi", "[fear]", "It's okay. Don't be scared."), ("mimi", "[happy]", "Look! The kite is flying all by itself!"),
         ("mimi", "[whispering]", "Shh. The baby bird is sleeping."), ("leo", "[surprised]", "Whoa! It's a giant bubble!")]
VARIANTS = {"tag": lambda t, s: f"{t} {s}", "plain": lambda t, s: s, "tag_pause": lambda t, s: f"{t} ... {s}",
            "pause": lambda t, s: f"... {s}"}
SEEDS = (7, 18, 29)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    jobs: list[dict[str, Any]] = []
    for i, (who, tag, text) in enumerate(LINES, 1):
        for name, make in VARIANTS.items():
            for seed in SEEDS:
                jobs.append({"id": f"{i}_{name}_{seed}", "ref": str(REFS / f"{who}.wav"), "text": text, "turbo_text": make(tag, text),
                             "exaggeration": 0.5, "cfg_weight": 0.5, "temperature": 0.8, "seed": seed})
    (out / "jobs.json").write_text(json.dumps(jobs, indent=1), encoding="utf-8")
    env = {**os.environ, "HF_HOME": str(ROOT / "models" / "chatterbox"), "HF_HUB_OFFLINE": "1", "PYTHONUTF8": "1"}
    subprocess.run([str(VOICE_PY), "-I", str(BENCH), "--engine", "turbo", "--jobs", str(out / "jobs.json"), "--out", str(out)],
                   check=True, env=env, cwd=str(ROOT / "models"), stdin=subprocess.DEVNULL)
    rows = {r["id"]: r for r in json.loads((out / "result_turbo.json").read_text(encoding="utf-8"))["lines"]}
    tally: dict[str, list[int]] = {v: [0, 0, 0] for v in VARIANTS}  # first word heard, takes, takes graded GOOD
    report = []
    for job in jobs:
        name = next(v for v in sorted(VARIANTS, key=len, reverse=True) if f"_{v}_" in job["id"])
        heard = " ".join(w["text"] for w in transcribe(Path(rows[job["id"]]["wav"])))
        first = takes.words(job["text"])[0]
        got = takes.words(heard)
        ok_first = bool(got) and first in got[:2]
        good = takes.score(job["text"], heard) >= takes.GOOD
        tally[name][0] += ok_first
        tally[name][1] += 1
        tally[name][2] += good
        report.append({"id": job["id"], "said": job["turbo_text"], "heard": heard.strip(), "first_word": ok_first, "good": good,
                       "seconds": rows[job["id"]]["seconds"], "pitch_spread": rows[job["id"]]["st_spread"]})
    (out / "first_word.json").write_text(json.dumps({"tally": tally, "takes": report}, indent=1), encoding="utf-8")
    for r in report:
        print(f"{r['id']:22} {'ok ' if r['first_word'] else 'LOST'} {'good' if r['good'] else '    '}  {r['said'][:42]:42} -> {r['heard'][:60]}")
    for v, (f, n, g) in tally.items():
        print(f"{v:10} first word heard {f}/{n}, takes good enough {g}/{n}")


if __name__ == "__main__":
    main()
