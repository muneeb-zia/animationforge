"""The acting voices: Chatterbox (MIT), run as a separate process in ``tools/voice`` so its pinned packages stay out of ours.

Availability is reported honestly and without loading anything; when it is missing, forge-audio falls back to Kokoro and
the film still gets made. The worker exits by itself when idle, so a render that follows has the video memory.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path
from typing import Any

from forge_servers.common.errors import unavailable

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / "tools" / "voice" / ".venv" / "Scripts" / "python.exe"
WORKER = ROOT / "tools" / "voice" / "worker.py"
MODELS = ROOT / "models" / "chatterbox"
VERSION = "chatterbox-1"
START_TIMEOUT = 300.0
LINE_TIMEOUT = 300.0


class ChatterboxEngine:
    _lock = threading.Lock()
    _proc: subprocess.Popen[str] | None = None

    @classmethod
    def status(cls) -> dict[str, Any]:
        if os.environ.get("VOICE_ENGINE") == "kokoro":
            return {"available": False, "model": VERSION, "detail": "VOICE_ENGINE=kokoro"}
        if not PYTHON.is_file():
            return {"available": False, "model": VERSION, "detail": "tools/voice/.venv is missing (see docs/GUIDE_KIDS_CARTOONS.md)"}
        if not any(MODELS.rglob("t3_cfg.safetensors")):
            return {"available": False, "model": VERSION, "detail": "the Chatterbox model is not downloaded yet"}
        return {"available": True, "model": VERSION, "running": cls._alive()}

    @classmethod
    def _alive(cls) -> bool:
        return cls._proc is not None and cls._proc.poll() is None

    @classmethod
    def _read(cls, timeout: float) -> dict[str, Any]:
        proc = cls._proc
        assert proc is not None and proc.stdout is not None
        box: list[str] = []
        reader = threading.Thread(target=lambda: box.append(proc.stdout.readline()), daemon=True)  # type: ignore[union-attr]
        reader.start()
        reader.join(timeout)
        if reader.is_alive():
            proc.kill()
            raise unavailable(f"the voice engine did not answer in {timeout:.0f} s")
        if not box or not box[0]:
            raise unavailable("the voice engine stopped")
        return json.loads(box[0])

    @classmethod
    def _start(cls) -> None:
        env = {**os.environ, "HF_HOME": str(MODELS), "HF_HUB_OFFLINE": "1", "PYTHONUTF8": "1"}
        cls._proc = subprocess.Popen([str(PYTHON), "-I", str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env=env, text=True, encoding="utf-8", cwd=str(MODELS))
        ready = cls._read(START_TIMEOUT)
        if not ready.get("ready"):
            raise unavailable("the voice engine failed to start")

    @classmethod
    def speak(cls, text: str, ref: Path, out: Path, *, exaggeration: float, cfg_weight: float, temperature: float,
              seed: int = 7) -> dict[str, Any]:
        """One line into *out*. Starts the engine if it has idled out; a line that kills it is retried once."""
        job = {"text": text, "ref": str(ref), "out": str(out), "exaggeration": exaggeration, "cfg_weight": cfg_weight,
               "temperature": temperature, "seed": seed}
        with cls._lock:
            for attempt in (1, 2):
                if not cls._alive():
                    cls._start()
                proc = cls._proc
                assert proc is not None and proc.stdin is not None
                try:
                    proc.stdin.write(json.dumps(job) + "\n")
                    proc.stdin.flush()
                    reply = cls._read(LINE_TIMEOUT)
                except (OSError, ValueError) as exc:
                    if attempt == 2:
                        raise unavailable(f"the voice engine stopped ({type(exc).__name__})") from exc
                    continue
                except Exception:
                    if attempt == 2:
                        raise
                    continue
                if not reply.get("ok"):
                    raise unavailable(f"the voice engine failed: {reply.get('error')}")
                return reply
        raise unavailable("the voice engine stopped")

    @classmethod
    def stop(cls) -> None:
        """Give the video memory back now (the render is next)."""
        with cls._lock:
            if cls._proc is not None and cls._proc.poll() is None:
                cls._proc.kill()
            cls._proc = None
