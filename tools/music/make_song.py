"""Sing a song with ACE-Step 1.5 (code and weights MIT) on a 4 GB card: the small model, weights in INT8, parts on the CPU
until they are needed. Run with this folder's own Python. The weights live outside OneDrive, so they are not synced.

    .venv\\Scripts\\python.exe make_song.py song.json out_dir --seeds 11,12,13

song.json: {"caption": "...", "lyrics": "...", "bpm": 76, "key": "C Major", "time": "3", "seconds": 50}
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE / "ace-step"
WEIGHTS = Path(os.environ["LOCALAPPDATA"]) / "animationforge" / "ace-step"
PARTS = ["acestep-v15-turbo/*", "vae/*", "Qwen3-Embedding-0.6B/*"]  # the language model is not needed and does not fit


def fetch() -> None:
    """The three parts of the model this needs, about 6 GB, skipping what is already there."""
    from huggingface_hub import snapshot_download

    WEIGHTS.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, 31):  # a 4.8 GB file over home broadband breaks now and then: it resumes where it stopped
        try:
            snapshot_download("ACE-Step/Ace-Step1.5", local_dir=str(WEIGHTS), allow_patterns=PARTS, max_workers=2)
            return
        except OSError as exc:  # requests' connection errors are OSErrors
            print(f"download attempt {attempt} broke: {str(exc)[:160]}", flush=True)
            time.sleep(10)
    raise SystemExit("the model did not download")


def sing(song: dict, out: Path, seeds: list[int], steps: int) -> None:
    os.environ["ACESTEP_CHECKPOINTS_DIR"] = str(WEIGHTS)
    sys.path.insert(0, str(REPO))
    from acestep.handler import AceStepHandler
    from acestep.inference import GenerationConfig, GenerationParams, generate_music
    from acestep.llm_inference import LLMHandler
    from acestep.model_downloader import DEFAULT_LM_MODEL, MAIN_MODEL_COMPONENTS

    if DEFAULT_LM_MODEL in MAIN_MODEL_COMPONENTS:  # otherwise start-up insists on fetching the language model, which this card cannot run
        MAIN_MODEL_COMPONENTS.remove(DEFAULT_LM_MODEL)
    dit = AceStepHandler()
    status, ok = dit.initialize_service(project_root=str(REPO), config_path="acestep-v15-turbo", device="cuda",
                                        offload_to_cpu=True, offload_dit_to_cpu=True, quantization=song.get("quantization", "int8_weight_only"),
                                        prefer_source="huggingface")
    print(status, flush=True)
    if not ok:
        raise SystemExit("the model did not load")
    out.mkdir(parents=True, exist_ok=True)
    for seed in seeds:
        started = time.time()
        params = GenerationParams(caption=song["caption"], lyrics=song["lyrics"], vocal_language=song.get("language", "en"),
                                  bpm=int(song["bpm"]), keyscale=song["key"], timesignature=str(song["time"]),
                                  duration=float(song["seconds"]), inference_steps=steps, seed=seed, thinking=False)
        config = GenerationConfig(batch_size=1, use_random_seed=False, seeds=[seed], audio_format="wav")
        result = generate_music(dit, LLMHandler(), params, config, save_dir=str(out))
        if not result.success:
            print(f"seed {seed} failed: {result.error}", flush=True)
            continue
        for audio in result.audios:
            final = out / f"take_{seed}.wav"
            Path(audio["path"]).replace(final)
            print(f"seed {seed}: {final} in {time.time() - started:.0f} s", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("song", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--seeds", default="11")
    ap.add_argument("--steps", type=int, default=8)
    ap.add_argument("--fetch-only", action="store_true")
    a = ap.parse_args()
    fetch()
    if a.fetch_only:
        return
    seeds = [int(s) for s in a.seeds.split(",")]
    if len(seeds) == 1:
        sing(json.loads(a.song.read_text(encoding="utf-8")), a.out, seeds, a.steps)
        return
    for seed in seeds:  # moving the INT8 model on and off the card segfaulted after about five takes: one process each
        code = subprocess.run([sys.executable, __file__, str(a.song), str(a.out), "--seeds", str(seed), "--steps", str(a.steps)]).returncode
        if code:
            print(f"seed {seed}: process ended with {code}", flush=True)


if __name__ == "__main__":
    main()
