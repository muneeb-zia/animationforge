"""Make a faceless documentary Short from the director's seat. Every step is a tool call to a forge-* MCP server.

    python scripts/make_faceless.py config/faceless/flannan.json --check     the story review, offline
    python scripts/make_faceless.py config/faceless/flannan.json --plates    paint the pictures and stop, to look at them first
    python scripts/make_faceless.py config/faceless/flannan.json --stills    one frame of every shot
    python scripts/make_faceless.py config/faceless/flannan.json             the whole film
    python scripts/make_faceless.py config/faceless/flannan.json --voices    record the narration and stop, to hear its length first
    python scripts/make_faceless.py config/faceless/flannan.json --api       the whole film as a job of the product's API
    python scripts/make_faceless.py one.json two.json three.json             several films, one after another

The filming itself is services/story/doc_film.py, the same code the product's API runs for a ``documentary`` job
(services/orchestrator/documentary_steps.py, with its review gates in the web app). This script holds its own stdio
session to each server, so it needs no app running. Work already done is reused.
Several films have all their narration recorded first, in one go: the voice model needs some 7 GB of memory, so it should be
loaded once, and never beside a render.
Output: ``episodes/faceless/<slug>.mp4``, a contact sheet, and the upload text.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from services.story import doc_film as film  # noqa: E402
from services.story.doc_film import (  # noqa: E402,F401  (the film's helpers, by their old names)
    FPS,
    Clock,
    ShortError,
    cards_of,
    display_words,
    plan_shots,
    plate_files,
    timed,
    upload_text,
)


class Mcp:
    """One stdio session to each forge server, started from the project's own .mcp.json."""

    def __init__(self, names: Sequence[str]) -> None:
        self.names = list(names)
        self.sessions: dict[str, Any] = {}
        self._stack: list[Any] = []

    async def __aenter__(self) -> Mcp:
        from mcp import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        cfg = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
        for name in self.names:
            if name not in cfg:
                raise SystemExit(f"{name} is not in .mcp.json: run scripts/write_mcp_json.py")
            c = cfg[name]
            params = StdioServerParameters(command=c["command"], args=c.get("args", []), env={**c.get("env", {}), "PYTHONUTF8": "1", "SYSTEMROOT": "C:\\Windows"}, cwd=str(ROOT))
            pipe = stdio_client(params)
            read, write = await pipe.__aenter__()
            session = ClientSession(read, write)
            await session.__aenter__()
            await session.initialize()
            self._stack += [pipe, session]
            self.sessions[name] = session
        return self

    async def __aexit__(self, *exc: Any) -> None:
        for item in reversed(self._stack):
            await item.__aexit__(None, None, None)

    async def call(self, server: str, tool: str, **args: Any) -> dict[str, Any]:
        res = await self.sessions[server].call_tool(tool, args)
        if res.is_error:
            raise SystemExit(f"{server}.{tool}: " + " ".join(getattr(c, "text", "") for c in res.content)[:900])
        if isinstance(res.structured_content, dict):
            return dict(res.structured_content)
        return json.loads(res.content[0].text)


async def record(paths: Sequence[Path]) -> None:
    """The narration of several films in one session of the voice engine. A line already spoken is kept."""
    from services.story import doc_short

    films = []
    for path in paths:
        cfg = doc_short.expand(json.loads(path.read_text(encoding="utf-8")))
        if must := doc_short.review(cfg)[0]:
            raise SystemExit(f"{path.name}: fix the story review first: " + "; ".join(must))
        films.append(cfg)
    async with Mcp(["forge-audio"]) as mcp:
        for cfg in films:
            print(f"== {cfg['slug']}", flush=True)
            seconds = film.Clock(await film.voices(mcp, cfg, ROOT / "data" / "projects" / f"faceless-{cfg['slug']}")).end
            print(f"{cfg['slug']}: {seconds:.1f} s spoken. {doc_short.too_long(seconds) or ''}", flush=True)


async def main_async(a: argparse.Namespace) -> None:
    from services.story import doc_short

    cfg = doc_short.expand(json.loads(a.config.read_text(encoding="utf-8")))
    must, notes = doc_short.review(cfg)
    print("story review:", "ready to shoot" if not must and not notes else "")
    for n in must:
        print("  MUST FIX:", n)
    for n in notes:
        print("  -", n)
    if a.check:
        return
    if must:
        raise SystemExit("fix the story review first")
    folder = ROOT / "data" / "projects" / f"faceless-{cfg['slug']}"
    (folder / "shots").mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    kinds = {s["doc"]["kind"] for s in cfg["shots"]}
    moving = any(s["doc"].get("motion") for s in cfg["shots"])
    weathered = any(s.get("overlay") for s in cfg["shots"])
    servers = ["forge-audio", "forge-assembly", *(["forge-comfy"] if moving else []), *(["forge-plates"] if kinds & {"plate", "film"} or weathered else []),
               *(["forge-blender"] if kinds - {"plate", "film"} else [])]
    if "plate" in kinds:  # each GPU stage gets a session of its own: ending it is what gives the 4 GB card back
        painted = any(p.get("prompt") for p in cfg["plates"].values())
        async with Mcp([*(["forge-comfy"] if painted else []), "forge-plates"]) as mcp:
            await film.prepare_plates(mcp, cfg, folder)
    if a.plates:
        return
    async with Mcp(["forge-audio"]) as mcp:
        cfg["lines"] = await film.voices(mcp, cfg, folder)
    async with Mcp(servers) as mcp:
        clock = film.Clock(cfg["lines"])
        shots = film.plan_shots(cfg, clock)
        print(f"film: {clock.end:.1f} s, {len(shots)} shots", flush=True)
        if (long := doc_short.too_long(clock.end)) and not a.stills:
            raise SystemExit(long)
        for n in doc_short.pacing(shots):
            print("  pacing:", n, flush=True)
        (folder / "plan.json").write_text(json.dumps({"end": clock.end, "shots": shots, "lines": cfg["lines"]}, indent=1), encoding="utf-8")
        only = {int(x) for x in a.only.split(",")} if a.only else None
        size = cfg["resolution"]
        if a.stills:
            for s in shots:
                if only is None or s["index"] in only:
                    out = folder / "stills" / f"s{s['index']:02d}.png"
                    out.parent.mkdir(exist_ok=True)
                    t = time.time()
                    if s["doc"]["kind"] == "film":
                        continue
                    if s["doc"]["kind"] == "plate":
                        await mcp.call("forge-plates", "plate_still", image=str(plate_files(folder, s["doc"])), out_path=str(out), seconds=s["seconds"], doc=s["doc"], at=a.at, fps=FPS, width=size[0], height=size[1])
                    else:
                        await mcp.call("forge-blender", "render_doc_shot", doc=s["doc"], out_path=str(out), quality="preview" if a.quick else "final", resolution=size, still_at=a.at * s["seconds"])
                    print(f"still {s['index']:2d} {s['doc']['kind']:10s} {time.time() - t:5.1f} s", flush=True)
            return
        doubtful: list[str] = []
        engine = await film.engine_version(mcp, cfg)
        files: list[str] = []
        for s in shots:
            clip = None
            if film.needs_take(s):
                image = s["doc"]["image"]
                clip = await film.motion_clip(mcp, plate_files(folder, s["doc"]), s, folder, doubtful, film.people_allowed(cfg, image))
            files.append(str(await film.render_shot(mcp, s, folder, size, engine, clip)))
        picture = folder / "picture.mp4"
        await mcp.call("forge-assembly", "assemble", shots=files, out_path=str(picture), transition="cut", crf=15, preset="medium")
        done = await film.finish(mcp, cfg, clock, shots, folder, picture)
    a.out.mkdir(parents=True, exist_ok=True)
    out = a.out / f"{cfg['slug']}.mp4"
    shutil.copyfile(done["final"], out)
    shutil.copyfile(done["sheet"], a.out / f"{cfg['slug']}_contact_sheet.jpg")
    (a.out / f"{cfg['slug']}_upload.txt").write_text(film.upload_text(cfg), encoding="utf-8")
    report = done["qc"]
    print(json.dumps({"film": str(out), "seconds": clock.end, "qc": report.get("status"), "minutes": round((time.time() - t0) / 60, 1),
                      "checks": [c for c in report.get("checks", []) if c.get("status") != "pass"], "look_at_takes": doubtful}, indent=1), flush=True)


def via_api(a: argparse.Namespace) -> None:
    """The Short as a ``documentary`` job: an app on --port (started if none is there, never the usual one) films it and
    every gate is approved as it comes. To review the gates yourself, use the web app: Type "Documentary Short"."""
    from scripts.director import Api, files_dir
    from scripts.make_episode import ensure_app, run_job

    raw = json.loads(a.config.read_text(encoding="utf-8"))
    started = ensure_app(a.port)
    t0 = time.time()
    try:
        api = Api(f"http://127.0.0.1:{a.port}")
        pid, status = run_job(api, {"name": str(raw.get("title") or a.config.stem), "kind": "documentary", "documentary": raw},
                              ("scenes", "takes", "preview"))
    finally:
        if started is not None:
            started.terminate()
    root, made, slug = files_dir(pid), status["final_output"], str(raw.get("slug") or a.config.stem)
    a.out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / made["video"], a.out / f"{slug}.mp4")
    shutil.copyfile(root / made["contact_sheet"], a.out / f"{slug}_contact_sheet.jpg")
    shutil.copyfile(root / made["upload_text"], a.out / f"{slug}_upload.txt")
    doubtful = [r["id"] for r in status.get("shots") or [] if r.get("takes") and (not r.get("clean") or r.get("doubts"))]
    print(json.dumps({"project": pid, "film": str(a.out / f"{slug}.mp4"), "seconds": made.get("duration"), "qc": (made.get("qc") or {}).get("status"),
                      "minutes": round((time.time() - t0) / 60, 1), "look_at_takes": doubtful, "warnings": status.get("warnings") or []}, indent=1), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", type=Path, nargs="+")
    ap.add_argument("--api", action="store_true", help="make it as a job of the product's API (an app on --port)")
    ap.add_argument("--port", type=int, default=8010)
    ap.add_argument("--check", action="store_true", help="the story review only")
    ap.add_argument("--voices", action="store_true", help="record the narration, then stop")
    ap.add_argument("--plates", action="store_true", help="paint and measure the pictures, then stop")
    ap.add_argument("--stills", action="store_true")
    ap.add_argument("--quick", action="store_true", help="preview quality for the stills")
    ap.add_argument("--only", default="")
    ap.add_argument("--at", type=float, default=0.6, help="how far into each shot a still is, 0-1")
    ap.add_argument("--out", type=Path, default=ROOT.parent / "episodes" / "faceless")
    a = ap.parse_args()
    films = [argparse.Namespace(**{**vars(a), "config": path}) for path in a.config]
    try:
        if a.voices or (len(films) > 1 and not (a.api or a.check or a.plates)):
            asyncio.run(record(a.config))
        for one in films if not a.voices else ():
            if a.api:
                via_api(one)
            else:
                asyncio.run(main_async(one))
    except ShortError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
