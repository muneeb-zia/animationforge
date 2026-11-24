"""One voice engine, measured: load time, peak video memory, seconds per line and pitch movement, in the engine's own Python.

    tools/voice/.venv/Scripts/python.exe -I tools/voice/bench.py --engine turbo --jobs jobs.json --out DIR

``scripts/voice_bench.py`` writes the jobs, runs this once per engine and scores what whisper hears.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")


def pitch_stats(path: Path) -> dict[str, float]:
    """How much the voice moves: spread and range of the sung-out pitch, in semitones, over the voiced frames."""
    import librosa
    import numpy as np

    y, sr = librosa.load(str(path), sr=16000)
    f0, voiced, _ = librosa.pyin(y, fmin=70, fmax=900, sr=sr, frame_length=1024)
    f = f0[voiced & np.isfinite(f0)]
    if f.size < 5:
        return {"f0_median": 0.0, "st_spread": 0.0, "st_range": 0.0}
    st = 12 * np.log2(f / np.median(f))
    return {"f0_median": round(float(np.median(f)), 1), "st_spread": round(float(np.std(st)), 2),
            "st_range": round(float(np.percentile(st, 95) - np.percentile(st, 5)), 2)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=("standard", "turbo"), required=True)
    ap.add_argument("--jobs", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    import soundfile as sf
    import torch

    jobs = json.loads(a.jobs.read_text(encoding="utf-8"))
    a.out.mkdir(parents=True, exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    t0 = time.time()
    if a.engine == "turbo":
        from chatterbox.tts_turbo import ChatterboxTurboTTS
        model = ChatterboxTurboTTS.from_pretrained(device=device)
    else:
        from chatterbox.tts import ChatterboxTTS
        model = ChatterboxTTS.from_pretrained(device=device)
    load = time.time() - t0
    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()
    rows = []
    for job in jobs:
        torch.manual_seed(int(job.get("seed", 7)))
        t1 = time.time()
        if a.engine == "turbo":
            wav = model.generate(job["turbo_text"], audio_prompt_path=job["ref"], temperature=float(job["temperature"]))
        else:
            wav = model.generate(job["text"], audio_prompt_path=job["ref"], exaggeration=float(job["exaggeration"]),
                                 cfg_weight=float(job["cfg_weight"]), temperature=float(job["temperature"]))
        took = time.time() - t1
        x = wav.squeeze().cpu().numpy()
        out = a.out / f"{a.engine}_{job['id']}.wav"
        sf.write(str(out), x, model.sr)
        rows.append({"id": job["id"], "wav": str(out), "took": round(took, 2), "seconds": round(len(x) / model.sr, 2)})
        print(f"{a.engine} {job['id']}: {took:.1f} s for {len(x) / model.sr:.1f} s", file=sys.stderr, flush=True)
    peak = torch.cuda.max_memory_reserved() / 2**20 if device == "cuda" else 0.0
    import librosa
    import numpy as np

    encoder = model.ve

    def embed(path: str) -> np.ndarray:  # the engine's own speaker encoder: same voice -> close to 1
        y, _ = librosa.load(path, sr=16000)
        e = encoder.embeds_from_wavs([y], sample_rate=16000).mean(axis=0)
        return e / np.linalg.norm(e)

    refs = {j["ref"]: embed(j["ref"]) for j in jobs}
    for row, job in zip(rows, jobs, strict=True):
        row["voice_match"] = round(float(embed(row["wav"]) @ refs[job["ref"]]), 3)
    del model
    for row in rows:
        row.update(pitch_stats(Path(row["wav"])))
    report = {"engine": a.engine, "device": device, "load_s": round(load, 1), "peak_vram_mib": round(peak), "lines": rows}
    (a.out / f"result_{a.engine}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
