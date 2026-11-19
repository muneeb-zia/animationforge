"""A protocol-faithful fake ComfyUI for tests (HTTP + WebSocket on one port, like the real server).

It exists so the client, the server and the failure paths can be tested without a 2 GB engine and a GPU. It speaks the
routes verified in ComfyUI's server.py (/prompt, /history/{id}, /view, /ws, /interrupt, /free, /upload/image,
/system_stats, /object_info, /queue) and ComfyUI's message shapes, including the validation-error body and the
``execution_error`` WebSocket message. It is NOT evidence that the real engine works: the integration tests, which
skip when ComfyUI is absent, are.

Pixels are derived from the submitted graph (seed, prompt, size), so a test can prove that a parameter reached the
node it was meant for, and that equal graphs give equal images.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import uvicorn
from PIL import Image, ImageDraw
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

KNOWN_NODES = {"CheckpointLoaderSimple", "CLIPTextEncode", "EmptyLatentImage", "KSampler", "VAEDecode",
               "PreviewImage", "SaveImage", "LoadImage", "VAEEncode", "ControlNetLoader", "Canny",
               "ControlNetApplyAdvanced", "UNETLoader", "DualCLIPLoader", "VAELoader", "FluxGuidance",
               "EmptySD3LatentImage", "CLIPLoader", "ModelSamplingAuraFlow", "ConditioningZeroOut", "UpscaleModelLoader",
               "ImageUpscaleWithModel", "ImageScale", "ModelSamplingSD3", "Wan22ImageToVideoLatent", "VAEDecodeTiled"}


def fake_image(graph: dict[str, Any]) -> Image.Image:
    """Deterministic picture of a graph: colour from (seed, prompt), size from the latent node."""
    w = h = 512
    seed, text = 0, ""
    for node in graph.values():
        ins = node["inputs"]
        if node["class_type"] in ("EmptyLatentImage", "EmptySD3LatentImage"):
            w, h = int(ins["width"]), int(ins["height"])
        if node["class_type"] == "KSampler":
            seed = int(ins["seed"])
        if node["class_type"] == "CLIPTextEncode" and isinstance(ins["text"], str) and not text:
            text = ins["text"]
    digest = hashlib.sha256(f"{seed}|{text}".encode()).digest()
    img = Image.new("RGB", (w, h), (245, 242, 236))
    d = ImageDraw.Draw(img)
    d.rectangle([w // 4, h // 6, 3 * w // 4, 3 * h // 5], fill=tuple(digest[0:3]))
    d.rectangle([w // 3, 3 * h // 5, 2 * w // 3, 5 * h // 6], fill=tuple(digest[3:6]))
    d.ellipse([w // 2 - w // 10, h // 16, w // 2 + w // 10, h // 16 + w // 5], fill=tuple(digest[6:9]))
    return img


@dataclass
class FakeComfy:
    checkpoints: list[str] = field(default_factory=lambda: ["v1-5-pruned-emaonly.safetensors"])
    step_delay: float = 0.01
    fail_next: str | None = None      # "execution_error" -> the next job fails while running
    hang: bool = False                # the next job never finishes (until interrupted)
    corrupt_output: bool = False      # /view returns bytes that are not an image
    submitted: list[dict[str, Any]] = field(default_factory=list)
    interrupts: list[Any] = field(default_factory=list)
    frees: list[dict[str, Any]] = field(default_factory=list)
    uploads: list[str] = field(default_factory=list)
    url: str = ""

    def __post_init__(self) -> None:
        self._history: dict[str, dict[str, Any]] = {}
        self._images: dict[str, bytes] = {}
        self._clients: dict[str, WebSocket] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    # ── routes ────────────────────────────────────────

    async def system_stats(self, _: Request) -> Response:
        return JSONResponse({"system": {"os": "nt", "comfyui_version": "0.0.0-fake", "python_version": "3.13.6"},
                             "devices": [{"name": "cuda:0 FakeGPU", "type": "cuda", "vram_total": 4294967296,
                                          "vram_free": 3221225472}]})

    async def object_info(self, _: Request) -> Response:
        info = {name: {"input": {"required": {}}, "output": [], "name": name} for name in KNOWN_NODES}
        info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"] = [self.checkpoints]
        return JSONResponse(info)

    async def queue(self, _: Request) -> Response:
        running = [[0, pid] for pid, t in self._tasks.items() if not t.done()]
        return JSONResponse({"queue_running": running, "queue_pending": []})

    def _validate(self, graph: dict[str, Any]) -> dict[str, Any]:
        errors: dict[str, Any] = {}
        for nid, node in graph.items():
            if node.get("class_type") not in KNOWN_NODES:
                errors[nid] = {"errors": [{"type": "missing_node_type", "message": "Node does not exist",
                                           "details": node.get("class_type"), "extra_info": {}}],
                               "dependent_outputs": [], "class_type": node.get("class_type")}
            elif node["class_type"] == "CheckpointLoaderSimple" and node["inputs"]["ckpt_name"] not in self.checkpoints:
                errors[nid] = {"errors": [{"type": "value_not_in_list", "message": "Value not in list",
                                           "details": f"ckpt_name: '{node['inputs']['ckpt_name']}' not in {self.checkpoints}",
                                           "extra_info": {"input_name": "ckpt_name"}}],
                               "dependent_outputs": [], "class_type": "CheckpointLoaderSimple"}
        return errors

    async def post_prompt(self, request: Request) -> Response:
        body = await request.json()
        if "prompt" not in body:
            return JSONResponse({"error": {"type": "no_prompt", "message": "No prompt provided",
                                           "details": "No prompt provided", "extra_info": {}}, "node_errors": {}},
                                status_code=400)
        graph = body["prompt"]
        errors = self._validate(graph)
        if errors:
            return JSONResponse({"error": {"type": "prompt_outputs_failed_validation",
                                           "message": "Prompt outputs failed validation", "details": "",
                                           "extra_info": {}}, "node_errors": errors}, status_code=400)
        pid = body.get("prompt_id") or str(uuid.uuid4())
        self.submitted.append(graph)
        client_id = body.get("client_id")
        self._tasks[pid] = asyncio.create_task(self._execute(pid, graph, client_id))
        return JSONResponse({"prompt_id": pid, "number": len(self.submitted), "node_errors": {}})

    async def _send(self, client_id: str | None, message: dict[str, Any]) -> None:
        ws = self._clients.get(client_id or "")
        if ws is not None:
            try:
                await ws.send_text(json.dumps(message))
            except Exception:
                self._clients.pop(client_id or "", None)

    async def _execute(self, pid: str, graph: dict[str, Any], client_id: str | None) -> None:
        sampler = next((n for n, node in graph.items() if node["class_type"] == "KSampler"), None)
        steps = int(graph[sampler]["inputs"]["steps"]) if sampler else 1
        await self._send(client_id, {"type": "execution_start", "data": {"prompt_id": pid}})
        try:
            if self.fail_next == "execution_error":
                self.fail_next = None
                await asyncio.sleep(self.step_delay)
                raise RuntimeError("CUDA out of memory (simulated)")
            hang, self.hang = self.hang, False
            for step in range(1, steps + 1):
                await asyncio.sleep(self.step_delay)
                await self._send(client_id, {"type": "progress", "data": {
                    "value": step, "max": steps, "prompt_id": pid, "node": sampler}})
                while hang:
                    await asyncio.sleep(0.02)  # only an interrupt (task cancellation) gets out of here
            png = io.BytesIO()
            fake_image(graph).save(png, format="PNG")
            name = f"fake_{len(self._images):05d}_.png"
            self._images[name] = png.getvalue()
            out_node = next(n for n, node in graph.items() if node["class_type"] in ("PreviewImage", "SaveImage"))
            self._history[pid] = {"prompt": [0, pid, graph, {}, [out_node]],
                                  "outputs": {out_node: {"images": [{"filename": name, "subfolder": "", "type": "temp"}]}},
                                  "status": {"status_str": "success", "completed": True, "messages": [
                                      ["execution_start", {"prompt_id": pid}], ["execution_success", {"prompt_id": pid}]]}}
            await self._send(client_id, {"type": "execution_success", "data": {"prompt_id": pid}})
        except asyncio.CancelledError:
            self._history[pid] = {"outputs": {}, "status": {"status_str": "error", "completed": False, "messages": [
                ["execution_interrupted", {"prompt_id": pid}]]}}
            await self._send(client_id, {"type": "execution_interrupted", "data": {"prompt_id": pid}})
        except Exception as exc:
            self._history[pid] = {"outputs": {}, "status": {"status_str": "error", "completed": False, "messages": [
                ["execution_error", {"prompt_id": pid, "node_id": sampler or "1", "node_type": "KSampler",
                                     "exception_message": str(exc), "exception_type": type(exc).__name__}]]}}
            await self._send(client_id, {"type": "execution_error", "data": {
                "prompt_id": pid, "exception_message": str(exc), "node_id": sampler or "1"}})

    async def history(self, request: Request) -> Response:
        pid = request.path_params["pid"]
        return JSONResponse({pid: self._history[pid]} if pid in self._history else {})

    async def view(self, request: Request) -> Response:
        name = request.query_params.get("filename", "")
        if ".." in name or name.startswith("/") or name not in self._images:
            return Response(status_code=404)
        if self.corrupt_output:
            return Response(b"this is not an image", media_type="image/png")
        return Response(self._images[name], media_type="image/png")

    async def interrupt(self, request: Request) -> Response:
        try:
            body = await request.json()
        except ValueError:
            body = {}
        self.interrupts.append(body.get("prompt_id") if isinstance(body, dict) else None)
        for task in self._tasks.values():
            if not task.done():
                task.cancel()
        return Response(status_code=200)

    async def free(self, request: Request) -> Response:
        self.frees.append(await request.json())
        return Response(status_code=200)

    async def upload(self, request: Request) -> Response:
        form = await request.form()
        f = form["image"]
        self.uploads.append(f.filename)
        return JSONResponse({"name": f.filename, "subfolder": "", "type": "input"})

    async def ws(self, websocket: WebSocket) -> None:
        await websocket.accept()
        client_id = websocket.query_params.get("clientId", "")
        self._clients[client_id] = websocket
        await websocket.send_text(json.dumps({"type": "status", "data": {"status": {"exec_info": {"queue_remaining": 0}}}}))
        try:
            while True:
                await websocket.receive_text()
        except (WebSocketDisconnect, RuntimeError):
            self._clients.pop(client_id, None)

    # ── lifecycle ─────────────────────────────────────

    def app(self) -> Starlette:
        return Starlette(routes=[
            Route("/system_stats", self.system_stats), Route("/object_info", self.object_info),
            Route("/queue", self.queue), Route("/prompt", self.post_prompt, methods=["POST"]),
            Route("/history/{pid}", self.history), Route("/view", self.view),
            Route("/interrupt", self.interrupt, methods=["POST"]), Route("/free", self.free, methods=["POST"]),
            Route("/upload/image", self.upload, methods=["POST"]), WebSocketRoute("/ws", self.ws)])

    def start(self) -> FakeComfy:
        config = uvicorn.Config(self.app(), host="127.0.0.1", port=0, log_level="error", ws="auto")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        deadline = time.time() + 15
        while time.time() < deadline:
            if self._server.started and self._server.servers:
                port = self._server.servers[0].sockets[0].getsockname()[1]
                self.url = f"http://127.0.0.1:{port}"
                return self
            time.sleep(0.02)
        raise RuntimeError("fake ComfyUI did not start")

    def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
        if self._thread:
            self._thread.join(timeout=10)
