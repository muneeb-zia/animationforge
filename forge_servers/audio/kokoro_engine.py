"""Kokoro-82M (ONNX) wrapper: lazy load once, serialise inference, report availability honestly.

Loading takes ~1.5 s and ~400 MB, so it happens on the first synthesis, not at server start (a server that
is only asked to mix music should not pay for it). ``status()`` never loads anything — health checks must
be instant.

Everything that can be missing is reported as ``ENGINE_UNAVAILABLE`` with the exact command that fixes it,
because that error is what makes the gateway fall back to the OS voice instead of failing the film.
"""

from __future__ import annotations

import importlib.util
import threading
from pathlib import Path
from typing import Any

import numpy as np

from core.config import get_settings
from core.modelstore import path_of
from forge_servers.common.errors import unavailable

FIX = "python scripts/fetch_models.py"


class KokoroEngine:
    _lock = threading.Lock()
    _instance: Any = None
    _loaded_from: Path | None = None

    @classmethod
    def model_id(cls) -> str:
        return get_settings().kokoro_model

    @classmethod
    def files(cls) -> tuple[Path | None, Path | None]:
        return path_of(cls.model_id()), path_of("kokoro-voices-v1.0")

    @classmethod
    def status(cls) -> dict[str, Any]:
        """Availability without loading the model.

        Uses ``find_spec`` rather than importing: this runs at server start-up (to build the version tag),
        *before* the MCP SDK has claimed stdout, and a library that prints on import would corrupt the
        protocol stream. Heavy imports belong inside tool calls only.
        """
        if importlib.util.find_spec("kokoro_onnx") is None:
            return {"available": False, "model": cls.model_id(),
                    "detail": "package 'kokoro-onnx' is not installed (pip install -e \".[audio]\")"}
        model, voices = cls.files()
        if model is None or voices is None:
            return {"available": False, "model": cls.model_id(), "detail": f"model files missing: run {FIX}"}
        return {"available": True, "model": cls.model_id(), "loaded": cls._instance is not None}

    @classmethod
    def get(cls) -> Any:
        """The loaded engine (loading it on first use)."""
        with cls._lock:
            if cls._instance is not None:
                return cls._instance
            st = cls.status()
            if not st["available"]:
                raise unavailable(st["detail"])
            from kokoro_onnx import Kokoro

            model, voices = cls.files()
            try:
                cls._instance = Kokoro(str(model), str(voices))
            except Exception as exc:  # corrupt/incompatible model files
                raise unavailable(f"Kokoro failed to load ({type(exc).__name__}); re-run {FIX}") from exc
            cls._loaded_from = model
            return cls._instance

    @classmethod
    def voices(cls) -> set[str]:
        return set(cls.get().get_voices())

    @classmethod
    def synthesize(cls, text: str, voice_id: str, lang: str, speed: float) -> tuple[np.ndarray, int]:
        engine = cls.get()
        with cls._lock:  # onnxruntime sessions are not re-entrant across our worker threads
            samples, sr = engine.create(text, voice=voice_id, speed=speed, lang=lang)
        return np.asarray(samples, dtype=np.float32), int(sr)
