"""Validating what an MCP server claims it produced (architecture §9.3).

A server is a separate, less-trusted process: when it says "I wrote /x/line.wav" the gateway verifies that
the file really exists, lies inside the sandbox, is not empty or absurdly large, and records its sha256
and type. Those facts feed the asset table and cache, and catch a whole class of silent failures (an
engine that "succeeds" and writes nothing) at the boundary instead of three stages later.
"""

from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path
from typing import Any

from core.errors import ErrorCode, ProviderInvocationError
from core.sandbox import PathSandbox

MAX_ARTIFACT_BYTES = 4 * 1024**3
_EXTRA_TYPES = {".srt": "application/x-subrip", ".vtt": "text/vtt", ".json": "application/json",
                ".wav": "audio/wav", ".mp4": "video/mp4", ".png": "image/png", ".txt": "text/plain"}


def sniff_mime(path: Path) -> str:
    """Magic-number check first (a file named .wav that is not RIFF/WAVE is suspicious), then extension."""
    with path.open("rb") as f:
        head = f.read(16)
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/wav"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if head[4:8] == b"ftyp":
        return "video/mp4"
    if head[:6] == b"WEBVTT":
        return "text/vtt"
    ext = path.suffix.lower()
    return _EXTRA_TYPES.get(ext) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def describe_artifact(name: str, path: Path, sandbox: PathSandbox) -> dict[str, Any]:
    resolved = sandbox.check(path)  # raises SandboxViolationError if the server wrote somewhere it may not
    if not resolved.is_file():
        raise ProviderInvocationError(f"output '{name}' does not exist: {path}",
                                      details={"code": ErrorCode.ENGINE_ERROR.value})
    size = resolved.stat().st_size
    if size == 0:
        raise ProviderInvocationError(f"output '{name}' is empty (the engine reported success but wrote nothing)",
                                      details={"code": ErrorCode.ENGINE_ERROR.value})
    if size > MAX_ARTIFACT_BYTES:
        raise ProviderInvocationError(f"output '{name}' is {size} bytes, over the {MAX_ARTIFACT_BYTES} limit",
                                      details={"code": ErrorCode.ENGINE_ERROR.value})
    h = hashlib.sha256()
    with resolved.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return {"name": name, "path": str(resolved), "size": size, "sha256": h.hexdigest(), "mime": sniff_mime(resolved)}
