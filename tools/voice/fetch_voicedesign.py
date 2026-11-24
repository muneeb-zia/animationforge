"""Download Qwen3-TTS 1.7B VoiceDesign (Alibaba Qwen, Apache-2.0) into models/qwen3tts, pinned to one revision.

    tools/voice/.venv/Scripts/python.exe -I tools/voice/fetch_voicedesign.py

It writes a new voice from a description ("a bright, curious five-year-old girl"), which then becomes a character's reference
clip for the acting voice (scripts/make_voice_refs.py). Used once per character, never during a film.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
REVISION = "5ecdb67327fd37bb2e042aab12ff7391903235d3"  # 2026-11-24
DEST = ROOT / "models" / "qwen3tts" / "VoiceDesign-1.7B"
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

from huggingface_hub import snapshot_download  # noqa: E402

path = snapshot_download(repo_id=REPO, revision=REVISION, local_dir=str(DEST))
total = sum(f.stat().st_size for f in Path(path).rglob("*") if f.is_file() and ".cache" not in f.parts)
print(path, f"{total / 1e9:.2f} GB")
sys.exit(0)
