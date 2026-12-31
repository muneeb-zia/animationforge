"""The documentary line: a Short's document -> a finished faceless documentary Short, as one API job with review gates.

    review the script -> record the narration -> paint the pictures -> [scenes: picture review]
    -> film the shots (takes checked) -> [takes: only when a shot has no take that passed] -> cut, score, caption, check
    -> [preview: the finished cut] -> deliver (MP4, thumbnail, contact sheet, upload text, QC report, licences) -> done

The filming is services/story/doc_film.py, the same code the director's script runs; here every tool call goes through the
router (``RouterTools``), so each is logged, retried, cached and charged to the project like any other.

What a reviewer's note does at each gate (``feedback``):

* **scenes**: the plates it names ("door, ships") are painted again from new seeds; "all" repaints every plate; a note
  that names none repaints the plates the picture check flagged, or all of them if it flagged none.
* **takes**: the shots it names ("s03", "shot 3", or a plate's name) get three more takes; a note that names none gives
  more takes to every shot that had no clean one. Choosing a take instead: POST .../takes/{shot}/select, then approve.
* **preview**: the shots it names have their take refused and three more made; a note that names none cuts again.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Awaitable, Callable
from functools import wraps
from pathlib import Path
from typing import Any

from core.errors import PipelineError, ValidationError
from core.events import DomainEvent, publish
from core.logging import get_logger
from core.storage import mirror_to_object_store, sha256_file
from services.orchestrator import graph as g
from services.orchestrator.graph import StageContext, Step
from services.orchestrator.states import PipelineStage
from services.story import doc_film as film

logger = get_logger(__name__)

REPAINT_STEP = 7919  # a repainted plate's seed moves this far
PERMISSIVE_MUSIC = {"CC0-1.0", "CC-BY-3.0", "CC-BY-4.0", "original"}  # what the music catalogue admits (services/audio/score.py), and a score written here


class RouterTools:
    """doc_film's ``(server, tool)`` calls made through the router: each tool is the capability its server's manifest names."""

    def __init__(self, ctx: StageContext) -> None:
        self.ctx = ctx

    def _provider(self, server: str) -> Any:
        provider = self.ctx.router.registry.get(server)
        if provider is None or not hasattr(provider, "manifest"):
            raise PipelineError(f"A documentary Short needs {server}, which is not running on this server.")
        return provider

    def capability(self, server: str, tool: str) -> str:
        for name, spec in self._provider(server).manifest.capabilities.items():
            if spec.tool == tool:
                return str(name)
        raise PipelineError(f"{server} offers no capability for its tool '{tool}'.")

    async def call(self, server: str, tool: str, **args: Any) -> dict[str, Any]:
        if tool == "health":
            info = await self._provider(server).health()
            if info.get("status") == "unhealthy":
                raise RuntimeError(f"{server} is unhealthy: {info.get('error', '')}")
            return info
        return await self.ctx.invoke(self.capability(server, tool), args, only=[server])


def _say(ctx: StageContext) -> Callable[[str], None]:
    def say(line: str) -> None:
        logger.info("documentary.note", project_id=ctx.project_id, note=line)
        publish(DomainEvent(event_type="stage.note", payload={"project_id": ctx.project_id, "note": line}))
    return say


def _firm(handler: Callable[[StageContext], Awaitable[None]]) -> Callable[[StageContext], Awaitable[None]]:
    """A document that cannot be filmed as written fails for good: a retry would meet the same words."""
    @wraps(handler)
    async def run(ctx: StageContext) -> None:
        try:
            await handler(ctx)
        except film.ShortError as exc:
            raise ValidationError(str(exc)) from exc
    return run


def _folder(ctx: StageContext) -> Path:
    folder = ctx.dir / "short"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _cfg(ctx: StageContext) -> dict[str, Any]:
    path = _folder(ctx) / "short.json"
    if not path.is_file():
        raise ValidationError("This project has no Short document yet.")
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _save_cfg(ctx: StageContext, cfg: dict[str, Any]) -> Path:
    path = _folder(ctx) / "short.json"
    path.write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")
    return path


def _replace_warnings(ctx: StageContext, prefix: str, lines: list[str]) -> None:
    ctx.state.warnings = [w for w in ctx.state.warnings if not w.startswith(prefix)] + [f"{prefix}{x}" for x in lines]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_]+", text.lower()))


def named_plates(note: str, names: list[str]) -> list[str]:
    """The plates a note names, by their name with or without underscores."""
    low, words = note.lower(), _words(note)
    return [n for n in names if n.lower() in words or n.replace("_", " ").lower() in low]


def named_shots(note: str, rows: list[dict[str, Any]]) -> list[str]:
    """The shots a note names: "s03", "s3", "shot 3", or the name of the plate a shot films."""
    found = {int(n) for n in re.findall(r"\b(?:s|shot\s*)0*(\d+)\b", note.lower())}
    by_plate = set(named_plates(note, sorted({str(r.get("image")) for r in rows if r.get("image")})))
    return [r["id"] for r in rows if r["index"] in found or r.get("image") in by_plate]


# ── the steps ────────────────────────────────────────────


@_firm
async def validate_documentary(ctx: StageContext) -> None:
    """The document must pass the story review before a voice is recorded or a picture painted."""
    from services.story import doc_short

    raw = ctx.state.brief.get("documentary")
    if not isinstance(raw, dict):
        raise ValidationError("A documentary project needs the Short's document (its JSON) in the brief's 'documentary'.")
    try:
        cfg = doc_short.expand(json.loads(json.dumps(raw)))
        must, notes = doc_short.review(cfg)
    except (KeyError, ValueError, TypeError) as exc:
        raise ValidationError(f"The Short's document is not valid: {exc}") from exc
    if must:
        raise ValidationError("The story review found what must be fixed before filming: " + "; ".join(must))
    _save_cfg(ctx, cfg)
    ver = ctx.version("story", bump=True)
    source = ctx.dir / "story" / f"short_v{ver}.json"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8")
    ctx.state.artifacts["story"] = ctx.asset("story", source, "director", ver)
    spoken = sum(len(str(ln["text"]).split()) for ln in cfg["lines"]) / doc_short.WORDS_PER_SECOND
    b = dict(ctx.state.brief)
    b.update({"brief": str(cfg.get("description") or cfg["title"])[:4000], "duration_seconds": round(max(5.0, spoken), 1),
              "format": "9:16", "style": "documentary", "voice": True, "music": True})
    ctx.state.brief = b
    kept = {k: ctx.state.story[k] for k in ("plate_seeds", "extra_takes", "refused_takes") if ctx.state.story.get(k)}
    ctx.state.story = {"kind": "documentary", "title": cfg["title"], "slug": cfg["slug"], "logline": str(cfg.get("description", ""))[:300],
                       "lines": [{"index": i, "text": ln["text"], "caption": ln.get("caption", ln["text"])} for i, ln in enumerate(cfg["lines"])],
                       "plates": list(cfg.get("plates") or {}), "shot_count": len(cfg["shots"]), "review_notes": notes, **kept}
    _replace_warnings(ctx, "Story review: ", notes)


@_firm
async def record_narration(ctx: StageContext) -> None:
    """Every line spoken and timed; the shots then cut on the words they name."""
    from services.story import doc_short

    tools, cfg, folder, say = RouterTools(ctx), _cfg(ctx), _folder(ctx), _say(ctx)
    cfg["lines"] = await film.voices(tools, cfg, folder / "voice", say)
    clock = film.Clock(cfg["lines"])
    if (long := doc_short.too_long(clock.end)):
        raise ValidationError("The narration is too long: " + long)
    shots = film.plan_shots(cfg, clock)
    _save_cfg(ctx, cfg)
    ver = ctx.version("narration", bump=True)
    plan = folder / f"plan_v{ver}.json"
    plan.write_text(json.dumps({"end": clock.end, "shots": shots, "lines": cfg["lines"]}, indent=1), encoding="utf-8")
    ctx.state.artifacts["plan"] = ctx.asset("timeline", plan, "orchestrator", ver, duration=clock.end)
    for i, ln in enumerate(cfg["lines"]):
        ctx.asset("voice", ln["path"], ctx.current_provider or "forge-audio", ver, line=i)
    ctx.state.story["lines"] = [{"index": i, "text": ln["text"], "caption": ln.get("caption", ln["text"]), "at": ln["at"],
                                 "seconds": ln["seconds"], "heard": ln["heard"], "audio": ctx.rel(ln["path"])} for i, ln in enumerate(cfg["lines"])]
    ctx.state.story["seconds"] = clock.end
    ctx.state.story["plan"] = [{"id": f"s{s['index']:02d}", "index": s["index"], "image": s["doc"].get("image"), "kind": s["doc"]["kind"],
                                "start": round(s["start"], 3), "seconds": s["seconds"], "moving": film.needs_take(s)} for s in shots]
    ctx.state.audio = {"engine": "narrator", "voice": True, "music": True}
    fluffed = [f"line {i + 1} ({ln['heard']:.0%} of its words heard): {ln['text'][:60]}" for i, ln in enumerate(cfg["lines"]) if ln["heard"] < 0.6]
    _replace_warnings(ctx, "The narrator may have fluffed ", fluffed)
    _replace_warnings(ctx, "Pacing: ", doc_short.pacing(shots))


@_firm
async def paint_pictures(ctx: StageContext) -> None:
    """Paint what changed (and what the reviewer sent back), give it depth, measure it, lay it on one sheet."""
    tools, cfg, folder = RouterTools(ctx), _cfg(ctx), _folder(ctx)
    if not cfg.get("plates"):  # every shot is filmed in 3D: there are no pictures to paint or to review
        ctx.state.scenes, ctx.state.approvals["scenes"] = [], True
        ctx.state.feedback.pop("scenes", None)
        return
    seeds = {k: int(v) for k, v in (ctx.state.story.get("plate_seeds") or {}).items()}
    if "scenes" in ctx.state.feedback:
        note = ctx.state.feedback.pop("scenes").strip()
        names = list(cfg["plates"])
        flagged = [p["id"] for p in ctx.state.scenes if p.get("notes")]
        targets = names if "all" in _words(note) else named_plates(note, names) or flagged or names
        for n in targets:
            seeds[n] = seeds.get(n, int(cfg["plates"][n].get("seed", 7))) + REPAINT_STEP
        ctx.state.story["plate_seeds"] = seeds
    res = await film.prepare_plates(tools, cfg, folder, _say(ctx), seeds)
    ver = ctx.version("scenes", bump=True)
    ctx.state.scenes = [{"id": n, "name": n.replace("_", " "), "concept_image": ctx.asset("plate", p["file"], "forge-comfy", ver, seed=p["seed"]),
                         "description": p["prompt"][:240], "notes": p["notes"], "seed": p["seed"], "repainted": n in res["painted"]}
                        for n, p in res["plates"].items()]
    ctx.state.artifacts["plate_sheet"] = ctx.asset("plate_sheet", res["sheet"], "forge-plates", ver)
    for m in res["models"]:
        ctx.state.models_used[f"image:{m['id']}"] = {"model": m.get("title") or m["id"], "license": {"class": m["license_class"]}}
    _replace_warnings(ctx, "Look at the picture ", [f"'{p['id']}': {', '.join(p['notes'])}" for p in ctx.state.scenes if p["notes"]])


async def approve_pictures(ctx: StageContext) -> None:
    """Gate step: the reviewer's approval of the plates is the work."""


@_firm
async def film_shots(ctx: StageContext) -> None:
    """Every shot filmed. A moving shot gets takes until one passes the take check and the people check; a shot with no
    clean take waits at the takes review with its candidates, the least bad chosen until the reviewer picks."""
    tools, cfg, folder, say = RouterTools(ctx), _cfg(ctx), _folder(ctx), _say(ctx)
    clock = film.Clock(cfg["lines"])
    shots = film.plan_shots(cfg, clock)
    story = ctx.state.story
    extra = {k: int(v) for k, v in (story.get("extra_takes") or {}).items()}
    refused = {k: list(v) for k, v in (story.get("refused_takes") or {}).items()}
    previous = {r["id"]: r for r in ctx.state.shots}
    unknown: list[str] = []
    if "takes" in ctx.state.feedback:  # the takes review asked for more
        note = ctx.state.feedback.pop("takes").strip()
        doubtful = [r for r in previous.values() if r.get("takes") and not r["clean"]]
        for sid in named_shots(note, doubtful) or [r["id"] for r in doubtful]:
            extra[sid] = extra.get(sid, 0) + 1
    if "preview" in ctx.state.feedback:  # the finished cut was sent back: the shots it names lose their take
        note = ctx.state.feedback.pop("preview").strip()
        for sid in named_shots(note, list(previous.values())):
            sent_back = previous[sid]
            if not sent_back.get("takes"):
                unknown.append(f"{sid} is a camera move on a still picture, with no take to replace; change its move in the document")
                continue
            refused.setdefault(sid, []).append(Path(sent_back["takes"][sent_back["chosen"]]["clip"]).name)
            extra[sid] = extra.get(sid, 0) + 1
    story["extra_takes"], story["refused_takes"] = extra, refused
    engine = await film.engine_version(tools, cfg)
    rows: list[dict[str, Any]] = []
    for s in shots:
        sid, doc = f"s{s['index']:02d}", s["doc"]
        row: dict[str, Any] = {"id": sid, "index": s["index"], "image": doc.get("image"), "kind": doc["kind"], "start": round(s["start"], 3),
                               "seconds": s["seconds"], "takes": [], "chosen": None, "clean": True}
        clip = None
        if film.needs_take(s):
            plate = film.plate_files(folder, doc)
            found = await film.takes_for(tools, plate, s, folder, people_ok=film.people_allowed(cfg, str(doc["image"])),
                                         count=film.MAX_TAKES * (1 + extra.get(sid, 0)), refused=set(refused.get(sid, [])), say=say)
            takes = [{**t, "clip": ctx.rel(t["clip"])} for t in found["takes"]]
            before = previous.get(sid) or {}
            if found["clean"]:
                chosen = len(takes) - 1
            elif before.get("chosen") is not None and before.get("takes") == takes:
                chosen = int(before["chosen"])  # the reviewer's choice stands while the candidates are the same
            else:
                chosen = film.least_bad(found["takes"])
            row.update(takes=takes, chosen=chosen, clean=bool(found["clean"]), doubts=list(takes[chosen].get("doubts") or []))
            clip = ctx.dir / takes[chosen]["clip"]
        row["file"] = ctx.rel(await film.render_shot(tools, s, folder, cfg["resolution"], engine, clip, say))
        rows.append(row)
    to_review = [r for r in rows if not r["clean"] or r.get("doubts")]  # no clean take, or a kept take the checks doubted
    unchanged = all(previous.get(r["id"], {}).get("takes") == r["takes"] for r in to_review)
    if not to_review or (ctx.state.approvals.get("takes") and unchanged):
        ctx.state.approvals["takes"] = True  # nothing new to look at: the takes review passes by itself
    else:
        ctx.state.approvals.pop("takes", None)
    ctx.state.shots = rows
    ctx.version("shots", bump=True)
    _replace_warnings(ctx, "No clean take: ", [f"{r['id']} ({r['image']}): {len(r['takes'])} takes, none passed the checks; "
                                                f"take {r['chosen'] + 1} is the least bad. Choose at the takes review, or ask for more."
                                                for r in rows if not r["clean"]])
    _replace_warnings(ctx, "Look at the take of ", [f"{r['id']} ({r['image']}): it passed the checks, but {'; '.join(r['doubts'])}"
                                                     for r in rows if r["clean"] and r.get("doubts")])
    _replace_warnings(ctx, "Cannot refilm: ", unknown)


@_firm
async def cut_film(ctx: StageContext) -> None:
    """The chosen takes finished and joined; the music under the narrator; graded, captioned, fit for upload, checked."""
    tools, cfg, folder, say = RouterTools(ctx), _cfg(ctx), _folder(ctx), _say(ctx)
    clock = film.Clock(cfg["lines"])
    shots = film.plan_shots(cfg, clock)
    rows = {r["id"]: r for r in ctx.state.shots}
    engine = await film.engine_version(tools, cfg)
    files = []
    for s in shots:
        row = rows[f"s{s['index']:02d}"]
        clip = ctx.dir / row["takes"][row["chosen"]]["clip"] if row.get("takes") else None
        out = await film.render_shot(tools, s, folder, cfg["resolution"], engine, clip, say)  # finished before: found at once
        row["file"] = ctx.rel(out)
        files.append(str(out))
    ctx.state.shots = list(rows.values())
    picture = folder / "picture.mp4"
    await tools.call("forge-assembly", "assemble", shots=files, out_path=str(picture), transition="cut", crf=15, preset="medium")
    done = await film.finish(tools, cfg, clock, shots, folder, picture, say)
    _save_cfg(ctx, cfg)  # the music's credit line joins the upload text
    ver = ctx.version("preview", bump=True)
    out_dir = ctx.dir / "preview"
    out_dir.mkdir(parents=True, exist_ok=True)
    cut, sheet, report = out_dir / f"cut_v{ver}.mp4", out_dir / f"cut_v{ver}_contact_sheet.jpg", out_dir / f"qc_v{ver}.json"
    shutil.copyfile(done["final"], cut)
    shutil.copyfile(done["sheet"], sheet)
    qc = done["qc"]
    report.write_text(json.dumps({k: qc.get(k) for k in ("status", "summary", "checks")}, indent=2), encoding="utf-8")
    ctx.state.artifacts.update({"preview": ctx.asset("preview_video", cut, "forge-assembly", ver, duration=clock.end),
                                "contact_sheet": ctx.asset("contact_sheet", sheet, "forge-assembly", ver),
                                "qc_report": ctx.asset("qc_report", report, "forge-assembly", ver),
                                "mix": ctx.asset("audio_mix", done["mix"], "forge-audio", ver)})
    score = done["score"]
    ctx.state.audio = {"engine": "narrator", "voice": True, "music": True, "track": score["id"], "credit": score["credit"], "voice_gap_db": done["voice_gap_db"]}
    spdx = str(score.get("license") or "")
    ctx.state.models_used[f"asset:music:{score['id']}"] = {"model": score["id"], "license": {
        "class": "permissive" if spdx in PERMISSIVE_MUSIC else "unknown", "spdx": spdx, "engine": score["credit"]}}
    ctx.state.render = {"engine": "plates", "kind": "documentary", "seconds": clock.end, "qc": qc.get("status")}
    status = qc.get("status")
    _replace_warnings(ctx, "Quality check ", [f"{status}: " + "; ".join((qc.get("summary") or [])[:3])] if status != "pass" else [])


@_firm
async def deliver(ctx: StageContext) -> None:
    """The approved cut, with everything that goes out with it: thumbnail, contact sheet, upload text, QC report, licences."""
    cfg = _cfg(ctx)
    ver = ctx.version("final", bump=True)
    slug = str(cfg["slug"])
    out_dir = ctx.dir / "final"
    out_dir.mkdir(parents=True, exist_ok=True)
    video = out_dir / f"{slug}_v{ver}.mp4"
    shutil.copyfile(ctx.dir / ctx.state.artifacts["preview"], video)
    thumb = out_dir / f"{slug}_v{ver}.png"
    thumb_res = await ctx.invoke("video.thumbnail", {"video": str(video), "out_path": str(thumb), "t": 1.5})
    sheet = out_dir / f"{slug}_v{ver}_contact_sheet.jpg"
    shutil.copyfile(ctx.dir / ctx.state.artifacts["contact_sheet"], sheet)
    report = out_dir / f"qc_report_v{ver}.json"
    shutil.copyfile(ctx.dir / ctx.state.artifacts["qc_report"], report)
    upload = out_dir / f"{slug}_v{ver}_upload.txt"
    upload.write_text(film.upload_text(cfg), encoding="utf-8")
    qc = json.loads(report.read_text(encoding="utf-8"))
    seconds = float(ctx.state.story.get("seconds") or ctx.state.render.get("seconds") or 0.0)
    final = {"video": ctx.rel(video), "thumbnail": ctx.rel(thumb), "duration": seconds, "contact_sheet": ctx.rel(sheet),
             "upload_text": ctx.rel(upload), "qc": {"status": qc.get("status"), "summary": qc.get("summary") or [], "report": ctx.rel(report)}}
    manifest = {"project_id": ctx.project_id, "title": cfg["title"], "kind": "documentary", "checksum": sha256_file(video), **final,
                "versions": ctx.state.versions, "providers": ctx.state.providers_used, "music": ctx.state.audio.get("track"),
                "shots": [{k: r.get(k) for k in ("id", "image", "kind", "seconds", "clean", "chosen")} for r in ctx.state.shots],
                "warnings": ctx.state.warnings}
    man = out_dir / f"manifest_v{ver}.json"
    man.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    lic = out_dir / "LICENSES.json"
    lic.write_text(json.dumps(g._licenses_report(ctx), indent=2), encoding="utf-8")
    ctx.asset("final_video", video, "forge-assembly", ver, duration=seconds)
    ctx.asset("thumbnail", thumb, thumb_res["_provider"], ver)
    ctx.asset("contact_sheet", sheet, "forge-assembly", ver)
    ctx.asset("upload_text", upload, "orchestrator", ver)
    ctx.asset("qc_report", report, "forge-assembly", ver)
    ctx.asset("manifest", man, "orchestrator", ver)
    ctx.asset("licenses", lic, "orchestrator", ver)
    mirror_to_object_store(ctx.project_id, video)
    ctx.state.final_output = {**final, "manifest": ctx.rel(man), "licenses": ctx.rel(lic)}


DOC_STEPS: list[Step] = [
    Step(PipelineStage.BRIEF_VALIDATED, validate_documentary, label="Reviewing the script"),
    Step(PipelineStage.STORY_DRAFTED, record_narration, label="Recording the narration"),
    Step(PipelineStage.SCENES_GENERATED, paint_pictures, label="Painting the pictures"),
    Step(PipelineStage.SCENES_APPROVED, approve_pictures, gate="scenes", label="Picture review"),
    Step(PipelineStage.SHOTS_PLANNED, film_shots, label="Filming the shots"),
    Step(PipelineStage.PREVIEWS_RENDERED, cut_film, gate="takes", label="Cutting, scoring and captioning"),
    Step(PipelineStage.EXPORTED, deliver, gate="preview", label="Delivering"),
    Step(PipelineStage.COMPLETED, g.complete, label="Completing"),
]
DOC_INDEX = {s.stage: i for i, s in enumerate(DOC_STEPS)}
DOC_REWIND: dict[str, str] = {"scenes": "STORY_DRAFTED", "takes": "SCENES_APPROVED", "preview": "SCENES_APPROVED"}
