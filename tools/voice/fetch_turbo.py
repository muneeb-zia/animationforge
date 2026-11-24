"""Download Chatterbox Turbo's weights (Resemble AI, MIT) into models/chatterbox, the voice worker's own cache.

    tools/voice/.venv/Scripts/python.exe tools/voice/fetch_turbo.py

Turbo ships in the chatterbox-tts package we already run (0.1.7, ``chatterbox.tts_turbo``); only its weights are new.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ["HF_HOME"] = str(ROOT / "models" / "chatterbox")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

from huggingface_hub import snapshot_download  # noqa: E402

path = snapshot_download(repo_id="ResembleAI/chatterbox-turbo",
                         allow_patterns=["*.safetensors", "*.json", "*.txt", "*.pt", "*.model"])
total = sum(f.stat().st_size for f in Path(path).rglob("*") if f.is_file())
print(path, f"{total / 1e9:.2f} GB")
sys.exit(0)
