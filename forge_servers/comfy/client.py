"""Async client for ComfyUI's native HTTP + WebSocket API (routes verified against ComfyUI's server.py, v0.39).

* **Completion is decided by polling ``/history/{id}``**, never by the WebSocket: a dropped socket must not be able
  to hang a job. The WebSocket only supplies step-by-step progress, per job (its own ``clientId``), best effort.
* **Every failure has an ``ErrorCode``** the gateway understands: engine down / model not visible -> ENGINE_UNAVAILABLE
  (fall back, count against the breaker); a bad graph or an error while sampling -> ENGINE_ERROR.
* **A job we give up on is interrupted** (timeout, caller cancelled): an abandoned SD job otherwise keeps the GPU busy
  for nobody and starves the next caller.
* Outputs are fetched through ``/view`` and decoded before being handed on: a truncated or non-image body is an
  error here, not a mystery three stages later.
"""

from __future__ import annotations

import asyncio
import io
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx
import websockets
from PIL import Image, UnidentifiedImageError

from core.errors import ErrorCode
from core.logging import get_logger

logger = get_logger(__name__)

MAX_IMAGE_BYTES = 64 * 1024 * 1024
POLL_MIN_S, POLL_MAX_S = 0.15, 1.0
ProgressFn = Callable[[float, str], Awaitable[None]]


class ComfyError(Exception):
    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class OutputImage:
    data: bytes
    filename: str
    node: str


def _describe_validation(body: dict[str, Any]) -> tuple[ErrorCode, str]:
    """ComfyUI's 400 body -> (code, one readable sentence naming node, class and the offending input)."""
    parts: list[str] = []
    code = ErrorCode.ENGINE_ERROR
    for node_id, info in (body.get("node_errors") or {}).items():
        for err in info.get("errors", []):
            parts.append(f"{info.get('class_type', '?')} (node {node_id}): {err.get('message', '')} "
                         f"{err.get('details', '')}".strip())
            input_name = (err.get("extra_info") or {}).get("input_name", "")
            if err.get("type") == "value_not_in_list" and (input_name.endswith("_name") or "_name:" in str(err.get("details"))):
                code = ErrorCode.ENGINE_UNAVAILABLE  # ComfyUI cannot see a model file we expected to be installed
    if not parts:
        e = body.get("error") or {}
        parts.append(f"{e.get('type', 'error')}: {e.get('message', 'rejected')} {e.get('details', '')}".strip())
    prefix = "ComfyUI cannot find a model file: " if code is ErrorCode.ENGINE_UNAVAILABLE else "ComfyUI rejected the workflow: "
    return code, prefix + "; ".join(parts)


def _describe_failure(entry: dict[str, Any]) -> str:
    for kind, data in entry.get("status", {}).get("messages", []):
        if kind == "execution_error":
            msg = str(data.get("exception_message", "")).strip()
            hint = " (out of GPU memory: lower the resolution)" if "out of memory" in msg.lower() else ""
            return f"ComfyUI failed in {data.get('node_type', '?')} (node {data.get('node_id', '?')}): {msg}{hint}"
        if kind == "execution_interrupted":
            return "the job was interrupted"
    return "ComfyUI reported an error without details"


class ComfyClient:
    def __init__(self, base_url: str) -> None:
        self._base = base_url.rstrip("/")
        self._http = httpx.AsyncClient(base_url=self._base, timeout=httpx.Timeout(60.0, connect=5.0))

    async def aclose(self) -> None:
        await self._http.aclose()

    # ── plumbing ──────────────────────────────────────

    async def _request(self, method: str, path: str, **kw: Any) -> httpx.Response:
        try:
            return await self._http.request(method, path, **kw)
        except httpx.HTTPError as exc:
            raise ComfyError(ErrorCode.ENGINE_UNAVAILABLE,
                             f"ComfyUI at {self._base} is not responding ({type(exc).__name__})") from exc

    async def system_stats(self) -> dict[str, Any]:
        r = await self._request("GET", "/system_stats")
        r.raise_for_status()
        return r.json()

    async def object_info(self, node_class: str | None = None) -> dict[str, Any]:
        r = await self._request("GET", f"/object_info/{node_class}" if node_class else "/object_info")
        r.raise_for_status()
        return r.json()

    async def queue(self) -> dict[str, Any]:
        r = await self._request("GET", "/queue")
        r.raise_for_status()
        return r.json()

    async def free(self, *, unload_models: bool = True, free_memory: bool = True) -> None:
        """Release VRAM: other servers (Blender) share the GPU."""
        await self._request("POST", "/free", json={"unload_models": unload_models, "free_memory": free_memory})

    async def interrupt(self, prompt_id: str | None = None) -> None:
        await self._request("POST", "/interrupt", json={"prompt_id": prompt_id} if prompt_id else {})

    async def upload_image(self, name: str, data: bytes) -> str:
        r = await self._request("POST", "/upload/image", files={"image": (name, data, "image/png")},
                                data={"type": "input", "overwrite": "true"})
        if r.status_code != 200:
            raise ComfyError(ErrorCode.ENGINE_ERROR, f"ComfyUI refused the upload ({r.status_code})")
        return str(r.json()["name"])

    async def wait_ready(self, timeout: float = 120.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        delay = 0.2
        while True:
            try:
                return await self.system_stats()
            except (ComfyError, httpx.HTTPError, ValueError):
                if time.monotonic() >= deadline:
                    raise ComfyError(ErrorCode.ENGINE_UNAVAILABLE,
                                     f"ComfyUI at {self._base} did not become ready within {timeout:.0f}s") from None
                await asyncio.sleep(delay)
                delay = min(1.0, delay * 1.5)

    # ── running a graph ───────────────────────────────

    async def run(self, graph: dict[str, Any], *, progress: ProgressFn | None = None,
                  timeout: float = 600.0) -> list[OutputImage]:
        client_id = uuid.uuid4().hex
        watcher = _ProgressWatcher(self._base, client_id, progress) if progress else None
        if watcher:
            await watcher.start()
        prompt_id: str | None = None
        try:
            prompt_id = await self._submit(graph, client_id)
            if watcher:
                watcher.bind(prompt_id)
            outputs = await asyncio.wait_for(self._wait_for(prompt_id), timeout)
            images = await self._fetch(outputs)
            if progress:
                await progress(1.0, "done")
            return images
        except TimeoutError:
            await self._interrupt_quietly(prompt_id)
            raise TimeoutError(f"ComfyUI job did not finish within {timeout:.0f}s (interrupted)") from None
        except asyncio.CancelledError:
            await asyncio.shield(self._interrupt_quietly(prompt_id))
            raise
        finally:
            if watcher:
                await watcher.stop()

    async def _interrupt_quietly(self, prompt_id: str | None) -> None:
        try:
            await self.interrupt(prompt_id)
        except Exception:  # noqa: BLE001 - best effort; the original error matters more
            logger.warning("comfy.interrupt_failed", prompt_id=prompt_id)

    async def _submit(self, graph: dict[str, Any], client_id: str) -> str:
        r = await self._request("POST", "/prompt", json={"prompt": graph, "client_id": client_id})
        if r.status_code == 400:
            try:
                code, message = _describe_validation(r.json())
            except ValueError:
                code, message = ErrorCode.ENGINE_ERROR, "ComfyUI rejected the workflow"
            raise ComfyError(code, message)
        if r.status_code != 200:
            raise ComfyError(ErrorCode.ENGINE_ERROR, f"ComfyUI answered /prompt with HTTP {r.status_code}")
        return str(r.json()["prompt_id"])

    async def _wait_for(self, prompt_id: str) -> dict[str, Any]:
        delay = POLL_MIN_S
        while True:
            r = await self._request("GET", f"/history/{prompt_id}")
            body = r.json() if r.status_code == 200 else {}
            entry = body.get(prompt_id)
            if entry:
                status = entry.get("status", {}).get("status_str")
                if status == "success":
                    return entry.get("outputs", {})
                if status == "error":
                    raise ComfyError(ErrorCode.ENGINE_ERROR, _describe_failure(entry))
            await asyncio.sleep(delay)
            delay = min(POLL_MAX_S, delay * 1.4)

    async def _fetch(self, outputs: dict[str, Any]) -> list[OutputImage]:
        images: list[OutputImage] = []
        for node_id, out in outputs.items():
            for ref in out.get("images", []):
                r = await self._request("GET", "/view", params={
                    "filename": ref["filename"], "subfolder": ref.get("subfolder", ""), "type": ref.get("type", "output")})
                if r.status_code != 200:
                    raise ComfyError(ErrorCode.ENGINE_ERROR, f"ComfyUI could not serve {ref['filename']} ({r.status_code})")
                data = r.content
                if len(data) > MAX_IMAGE_BYTES:
                    raise ComfyError(ErrorCode.ENGINE_ERROR, f"output {ref['filename']} is implausibly large")
                try:
                    Image.open(io.BytesIO(data)).verify()
                except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
                    raise ComfyError(ErrorCode.ENGINE_ERROR, f"ComfyUI returned {ref['filename']}, which is not a valid image") from exc
                images.append(OutputImage(data=data, filename=ref["filename"], node=str(node_id)))
        if not images:
            raise ComfyError(ErrorCode.ENGINE_ERROR, "ComfyUI finished but produced no images")
        return images


class _ProgressWatcher:
    """Per-job WebSocket listener turning ``progress`` messages into (fraction, text). Never raises."""

    def __init__(self, base_url: str, client_id: str, progress: ProgressFn) -> None:
        self._url = base_url.replace("http", "ws", 1) + f"/ws?clientId={client_id}"
        self._progress = progress
        self._ws: Any = None
        self._task: asyncio.Task[None] | None = None
        self._prompt_id: str | None = None
        self._last = 0.0

    async def start(self) -> None:
        try:
            self._ws = await asyncio.wait_for(websockets.connect(self._url, max_size=None), 3.0)
            self._task = asyncio.ensure_future(self._read())
        except Exception:  # noqa: BLE001 - no progress is better than no image
            self._ws = None

    def bind(self, prompt_id: str) -> None:
        self._prompt_id = prompt_id

    async def _read(self) -> None:
        try:
            async for message in self._ws:
                if not isinstance(message, str):
                    continue  # binary frames are live previews
                data = json.loads(message)
                if data.get("type") != "progress":
                    continue
                d = data.get("data", {})
                if self._prompt_id and d.get("prompt_id") not in (None, self._prompt_id):
                    continue
                value, total = int(d.get("value", 0)), max(1, int(d.get("max", 1)))
                fraction = max(self._last, min(0.95, 0.05 + 0.9 * value / total))
                self._last = fraction
                await self._progress(fraction, f"sampling {value}/{total}")
        except Exception:  # noqa: BLE001
            return

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        if self._ws is not None:
            try:
                await asyncio.wait_for(self._ws.close(), 1.0)
            except Exception:  # noqa: BLE001
                pass
