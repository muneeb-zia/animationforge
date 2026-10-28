"""forge-motion MCP server (architecture §6.6, §10, Phase 4): the motion library, planning and foot QC.

Tools: health, search_clips, get_clip, plan_shot, analyze_shot, text_to_motion, video_to_motion.

* ``plan_shot`` attaches to every actor of a 3D shot spec the retargeted CC0 clips that perform the Director's
  action (``services.motion.planner``) and reports the foot-sliding QC of the result — evaluated on the exact
  motion track the renderer bakes (``forge_blender_runtime.footlock``).
* ``text_to_motion``: no generative text-to-motion model is licensed for commercial use (MoMask/MDM are trained
  on AMASS, whose licence forbids commercial use of models trained on it; HY-Motion's licence excludes the EU,
  UK and South Korea — see PROVIDER_VERIFICATION.md). The tool therefore answers from the library: the
  Director's vocabulary first, then the clip tags. The response always says which generator was used.
* ``video_to_motion``: MediaPipe pose tracking -> retargeted clip (optional extra; see ``video``).

NOTE: no ``from __future__ import annotations`` here — the MCP SDK inspects real annotations.
"""

import os
from typing import Any

import anyio

from core.hardware import worker_tier
from forge_blender_runtime import footqc, motion
from forge_servers.blender.schemas import ShotSpec
from forge_servers.common.errors import guard, invalid, unavailable
from forge_servers.common.runtime import envelope, make_server, safe_path
from services.motion import planner
from services.motion.library import get_library, library_dir
from services.motion.vocabulary import ACTIONS, match_action, procedural_for

SERVER_VERSION = "0.1.0"
GENERATIVE_T2M = None  # no commercially licensed text-to-motion model (PROVIDER_VERIFICATION.md, Phase 4)


def version() -> str:
    lib = get_library()
    return f"{SERVER_VERSION}+motionlib-{lib.index.get('fingerprint', 'none')}"


VERSION = version()
app = make_server("forge-motion", VERSION, "Motion library (CC0 clips retargeted to our skeleton), planning, foot QC.")


def _actors(spec: dict[str, Any]) -> list[motion.Actor]:
    """The animator's view of a shot's actors (the same construction the Blender job uses, minus speech)."""
    marks = {a["character"]: tuple(a.get("mark", (0.0, 0.0, 0.0))) for a in spec.get("actors", [])}
    out = []
    for a in spec.get("actors", []):
        facing = a.get("facing", "camera")
        other = marks.get(facing) if facing != "camera" else None
        ident = spec["characters"][a["character"]]
        proc = a.get("procedural") or procedural_for(a.get("action", "idle"))
        out.append(motion.Actor(
            id=a["character"], action=proc if proc in motion.ACTIONS else "idle", mark=marks[a["character"]],
            facing_yaw=motion.facing_yaw(marks[a["character"]], other), duration=float(spec["duration_s"]),
            kind=ident.get("kind", "human"), seed=int(ident.get("seed", 0)), motion=a.get("motion")))
    return out


def _qc(spec: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for actor, src in zip(_actors(spec), spec.get("actors", []), strict=True):
        report = footqc.analyze(actor)
        rows.append({"character": actor.id, "action": src.get("action", "idle"),
                     "source": "library" if actor.motion else "procedural", **report})
    return rows


@app.tool()
@guard
async def health() -> dict[str, Any]:
    lib = get_library()
    return {"status": "healthy" if lib.available else "degraded", "pid": os.getpid(), "provider_version": VERSION,
            "tier": worker_tier().name,
            "library": {"path": str(library_dir()), "clips": len(lib.rows),
                        "fingerprint": lib.index.get("fingerprint"),
                        "note": None if lib.available else "motion library not built: python scripts/fetch_assets.py"},
            "text_to_motion": {"generative": GENERATIVE_T2M, "fallback": "library-search"}}


@app.tool()
@guard
async def search_clips(query: str = "", tags: list[str] | None = None, limit: int = 10) -> dict[str, Any]:
    """Library clips for a free-text query and/or tags, best first (no animation data; see get_clip)."""
    if not 1 <= limit <= 50:
        raise invalid("limit must be between 1 and 50")
    if len(query) > 300:
        raise invalid("query must be at most 300 characters")
    rows = get_library().search(query, tags or [], limit)
    keep = ("id", "pack", "action", "loop", "travel", "tags", "duration", "travel_speed", "license", "score")
    return envelope({}, VERSION, {"results": len(rows)}, clips=[{k: r.get(k) for k in keep} for r in rows])


@app.tool()
@guard
async def get_clip(clip_id: str) -> dict[str, Any]:
    """One retargeted clip (``animationforge.clip/1``)."""
    clip = get_library().get(clip_id)
    if clip is None:
        raise invalid(f"no clip '{clip_id}' in the installed motion library")
    return envelope({}, VERSION, {"frames": clip["frames"]}, clip=clip)


@app.tool()
@guard
async def plan_shot(shot3d: ShotSpec) -> dict[str, Any]:
    """The shot spec with library motion attached to every actor, and the foot-sliding QC of the result."""
    lib = get_library()
    planned, rows = planner.plan_shot(shot3d.runtime(), lib)
    planned = ShotSpec.model_validate(planned).runtime()  # the planner's output obeys the renderer's schema
    qc = await anyio.to_thread.run_sync(_qc, planned)
    metrics = {"actors": len(rows), "library_actors": sum(r["source"] == "library" for r in rows),
               "qc_failed": [q["character"] for q in qc if not q["pass"]]}
    packs = {}  # bill of materials: the CC0 packs whose clips went into this shot
    for r in rows:
        for cid in r["clips"]:
            row = lib.rows.get(cid, {})
            if row.get("source"):
                packs[row["source"]["asset"]] = {"id": row["source"]["asset"], "license": row["license"]}
    return envelope({}, VERSION, metrics, shot3d=planned, actors=rows, qc=qc, library_clips=len(lib.rows),
                    assets_used=sorted(packs.values(), key=lambda a: a["id"]))


@app.tool()
@guard
async def analyze_shot(shot3d: ShotSpec) -> dict[str, Any]:
    """Foot-sliding QC of a shot exactly as it would render (procedural actors included)."""
    qc = await anyio.to_thread.run_sync(_qc, shot3d.runtime())
    return envelope({}, VERSION, {"qc_failed": [q["character"] for q in qc if not q["pass"]]}, qc=qc)


@app.tool()
@guard
async def text_to_motion(text: str, duration_s: float = 4.0, seed: int = 0) -> dict[str, Any]:
    """Motion for a free-text description. Answered from the library (no licensed generative model exists)."""
    if not text.strip() or len(text) > 300:
        raise invalid("text must be 1-300 characters")
    if not 0.5 <= duration_s <= 120:
        raise invalid("duration_s must be between 0.5 and 120")
    lib = get_library()
    if not lib.available:
        raise unavailable("motion library not built (python scripts/fetch_assets.py)")
    action = match_action(text)
    block = planner.plan_actor(action, duration=duration_s, library=lib, seed=seed) if action else None
    clip_id = None
    if block is None:
        hits = lib.search(text, [], 1)
        if not hits:
            raise invalid(f"no clip in the library matches '{text}'")
        clip_id = hits[0]["id"]
        clip = lib.get(clip_id)
        block = {"action": clip_id, "source": "library", "clips": {clip_id: clip}, "fade": 0.3, "travel": None,
                 "arms_busy": 1.0, "segments": [{"clip": clip_id, "start": 0.0, "end": duration_s + 1.0,
                                                  "offset": 0.0, "open_end": True}]}
    return envelope({}, VERSION, {"clips": sorted(block["clips"])}, motion=block, action=action,
                    clip=clip_id, generator="library-search",
                    procedural=procedural_for(action) if action in ACTIONS else "idle",
                    note="generative text-to-motion is not used: no commercially licensed model exists "
                         "(see PROVIDER_VERIFICATION.md, Phase 4)")


@app.tool()
@guard
async def video_to_motion(video_path: str, out_path: str, max_seconds: float = 20.0) -> dict[str, Any]:
    """Track one person in a video (MediaPipe Pose) and retarget the motion into a clip at *out_path*."""
    from forge_servers.motion import video

    src = safe_path(video_path, must_exist=True, argument="video_path")
    out = safe_path(out_path, argument="out_path")
    if not 0.5 <= max_seconds <= 60:
        raise invalid("max_seconds must be between 0.5 and 60")
    result = await anyio.to_thread.run_sync(lambda: video.video_to_clip(src, out, max_seconds=max_seconds))
    return envelope({"path": str(out)}, VERSION, result["metrics"], path=str(out), clip_id=result["id"])
