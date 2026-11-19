"""AnimationIR + real timings -> self-contained 3D shot specs for ``forge-blender`` (architecture §7-§8).

``build_ir`` produces the project's IR with the *measured* timings (shot lengths stretched to the recorded
voice, dialogue placed where the audio actually starts) instead of estimates. ``shot_spec`` compiles one IR
shot into the document the Blender runtime renders.

A shot spec deliberately contains **everything that affects its pixels and nothing else**: no file paths
(lip-sync cues are inlined), no timeline position, no other shots. The gateway's result cache hashes the
spec, so this property is exactly what makes "edit one line of dialogue -> re-render one shot" true.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from forge_blender_runtime.business import liquid_of, two_handed
from forge_blender_runtime.rig import body_scale
from services.ir.from_storyboard import storyboard_to_ir

SEAT_HEIGHT = 0.27  # armature units: the seated loop's thighs rest this high (hips 0.35, minus the thigh's thickness)
from services.ir.models import AnimationIR, Transform  # noqa: E402
from services.motion.vocabulary import ACTION_OF_CLIP, procedural_for  # noqa: E402
from services.story.schemas import Storyboard  # noqa: E402

STYLES_3D = ("pixar_like", "toon", "clay", "vinyl_toy")
IDENTITY_KEYS = ("kind", "primary", "secondary", "accent", "skin", "hair", "hair_style", "accessories", "seed",
                 "name", "age", "build", "gender", "design")


def build_ir(story: Mapping[str, Any], timeline: Mapping[str, Any], *, project_id: str,
             brief: Mapping[str, Any] | None = None) -> AnimationIR:
    """IR with shot durations and dialogue starts taken from the voice-timed *timeline*."""
    sb = Storyboard.model_validate(story)
    durations = {s["id"]: s["duration"] for s in timeline["shots"]}
    sb = sb.model_copy(update={"shots": [s.model_copy(update={"duration": durations.get(s.id, s.duration)})
                                         for s in sb.shots]})
    ir = storyboard_to_ir(sb, project_id=project_id, brief=brief)
    doc = ir.to_json_dict()
    for ir_shot, tl_shot in zip(doc["shots"], timeline["shots"], strict=True):
        for line, tl_line in zip(ir_shot["dialogue"], tl_shot["lines"], strict=True):
            line["t"] = tl_line["start"]
    return AnimationIR.model_validate(doc)


DEFAULT_OBSTACLE = (0.8, 0.8, 1.0)  # metres, times the transform's scale


def _is_placed(prop: Any) -> bool:
    """A prop the director put at an exact spot: it has a tag and a transform other than the default."""
    return bool(prop.tag) and prop.transform != Transform()


def _obstacle(prop: Any) -> dict[str, Any]:
    s = prop.transform.scale
    slug = re.sub(r"[^a-z0-9]+", "_", prop.tag.lower()).strip("_")[:40] or "prop"
    return {"name": slug, "loc": [round(v, 4) for v in prop.transform.loc],
            "size": [round(v * s, 4) for v in DEFAULT_OBSTACLE]}


def _camera_doc(shot: Any) -> dict[str, Any]:
    """The shot camera for the render spec; ``frame`` only when the framing names who to fit (classic shots keep the
    spec they always had, so their render-cache keys do not change)."""
    doc = shot.camera.model_dump(mode="json")
    if doc.get("frame") is None:
        doc.pop("frame", None)
    doc.pop("cuts", None)  # bookkeeping for QC and sound cues; the renderer only needs the keys
    doc["keys"] = [{k: v for k, v in key.items() if v is not None} for key in doc["keys"]]
    return doc


def uses_3d(ir: AnimationIR) -> bool:
    return ir.project.style_preset in STYLES_3D


def load_cues(path: Path | None) -> list[list[Any]] | None:
    """Rhubarb viseme document (``animationforge.visemes/1``) -> ``[[start_s, shape], ...]``."""
    if path is None or not path.is_file():
        return None
    doc = json.loads(path.read_text(encoding="utf-8"))
    return [[round(float(c["start"]), 3), c["shape"]] for c in doc.get("cues", [])]


def shot_spec(ir: AnimationIR, shot_index: int, timeline: Mapping[str, Any],
              identities: Mapping[str, Mapping[str, Any]], *, project_dir: Path | None = None) -> dict[str, Any]:
    shot = ir.shots[shot_index]
    tl_shot = timeline["shots"][shot_index]
    env = next(e for e in ir.environments if e.id == shot.environment)
    scene = timeline.get("scenes", {}).get(tl_shot["scene_id"], {})
    cast = sorted({a.character for a in shot.actors} | {d.character for d in shot.dialogue})

    actors = []
    objects: dict[str, dict[str, Any]] = {}
    givers_to = {t.to for a in shot.actors for t in a.tracks if t.type == "prop" and t.do == "give" and t.to}
    for a in shot.actors:
        clip = next((t for t in a.tracks if t.type == "clip"), None)
        emotion = next((t for t in a.tracks if t.type == "emotion"), None)
        gaze = next((t for t in a.tracks if t.type == "gaze"), None)
        props = [t for t in a.tracks if t.type == "prop"]
        performance = next((t for t in a.tracks if t.type == "acting"), None)
        name = clip.clip.rsplit("/", 1)[-1] if clip else "idle"
        action = ACTION_OF_CLIP.get(name, "idle")
        doc: dict[str, Any] = {
            "character": a.character, "mark": list(a.mark), "facing": a.facing,
            "action": action, "procedural": procedural_for(action),
            "emotion": emotion.value if emotion else "neutral",
            "gaze": gaze.target if gaze else "camera",
        }
        if a.start is not None and action != "sit":
            doc["start"] = list(a.start)
        if action == "sit":  # something to sit on, at the height of the seated clip's thighs for this body
            doc["seat"] = round(SEAT_HEIGHT * body_scale(identities.get(a.character)), 3)
        main = next((t for t in props if t.do != "hold"), props[0] if props else None)
        if main is not None:
            doc["business"] = {"do": main.do, "object": main.object, **({"to": main.to} if main.to else {})}
            if main.do == "give" and main.to:
                doc["face"] = "full"
        if a.character in givers_to:
            doc["face"] = "full"
        if performance is not None and performance.beats:
            doc["acting"] = performance.beats
        for t in props:
            o = objects.setdefault(t.object, {"name": t.object, "holder": None,
                                              "two_hands": two_handed(t.object), "liquid": liquid_of(t.object)})
            if t.holding or t.do == "hold":
                o["holder"] = a.character
        actors.append(doc)

    dialogue = []
    for line, tl_line in zip(shot.dialogue, tl_shot["lines"], strict=True):
        cues = None
        if project_dir is not None and tl_line.get("visemes"):
            cues = load_cues(project_dir / tl_line["visemes"])
        if line.character not in identities:  # the narrator speaks over the film; nobody on screen says it
            continue
        dialogue.append({"character": line.character, "start": round(tl_line["start"], 3),
                         "end": round(tl_line["end"], 3), "text": line.text, "mouth": cues})

    obstacles = [_obstacle(p) for p in env.props if _is_placed(p)]
    env_spec = {"id": env.id, "template": env.template, "time_of_day": env.time_of_day,
                "props": [p.tag for p in env.props if p.tag and not _is_placed(p)],
                "accent": scene.get("accent", "#FFD166")}
    if obstacles:
        env_spec["obstacles"] = obstacles
    if env.set:
        env_spec["set"] = env.set
    spec = {
        "id": shot.id,
        "duration_s": shot.duration_s,
        "style": ir.project.style_preset if uses_3d(ir) else "pixar_like",
        "environment": env_spec,
        "characters": {cid: {k: identities[cid][k] for k in IDENTITY_KEYS if k in identities[cid]}
                       for cid in cast if cid in identities},
        "camera": _camera_doc(shot),
        "actors": actors,
        "dialogue": dialogue,
    }
    if shot.gags:  # absent when there are none: those shots keep their cache keys
        spec["gags"] = shot.gags
    if shot.weather:
        spec["weather"] = shot.weather
    if objects:  # absent when nobody handles anything: those shots keep their cache keys
        spec["objects"] = [{k: v for k, v in o.items() if v is not None} for o in objects.values()]
    return spec


def shot_specs(ir: AnimationIR, timeline: Mapping[str, Any], identities: Mapping[str, Mapping[str, Any]], *,
               project_dir: Path | None = None) -> list[dict[str, Any]]:
    return [shot_spec(ir, i, timeline, identities, project_dir=project_dir) for i in range(len(ir.shots))]
