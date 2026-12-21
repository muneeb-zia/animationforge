"""Job handlers (bpy). One Blender process runs exactly one job and exits; a job is a JSON document.

Kinds: ``shot`` (render frames / a still / a playblast of one IR shot), ``concept_sheet`` (three character
options side by side), ``expressions`` (one head per emotion), ``environment`` (an empty set), ``character``
(turnaround views + .blend + .glb), ``ingest_motion`` (retarget an animation pack into library clips).

Protocol on stdout (everything else Blender prints is ignored by the server):
    FORGE_PROGRESS <done> <total>
    FORGE_RESULT <json>
"""

from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path
from typing import Any

import bpy

from forge_blender_runtime import RUNTIME_VERSION, contactshadow, footlock, kitdrive, motion, rig, styles
from forge_blender_runtime.animate import Baker, bake_character, pose_static
from forge_blender_runtime.build import PartMesh, new_collection, reset_scene, trs
from forge_blender_runtime.camera import build_camera
from forge_blender_runtime.cast import framing_marks, make_actor, marks_of, scales_of
from forge_blender_runtime.characters import build_character, yaw_matrix
from forge_blender_runtime.contactplan import touch_plan
from forge_blender_runtime.environments import (
    Kit,
    build_environment,
    build_held,
    build_held_model,
    holdable,
    set_layout,
)
from forge_blender_runtime.gags import stage_gags
from forge_blender_runtime.ingest import job_ingest_motion
from forge_blender_runtime.kit import build_kit_character
from forge_blender_runtime.kitplan import CLIPS as KIT_CLIPS
from forge_blender_runtime.kitplan import kit_installed, plan_kit
from forge_blender_runtime.propwords import classify, held_kind
from forge_blender_runtime.stagecraft import stage_objects
from forge_blender_runtime.toon import set_static_face


def emit(tag: str, payload) -> None:
    print(f"{tag} {payload if isinstance(payload, str) else json.dumps(payload)}", flush=True)


def _fresh(style: str) -> bpy.types.Scene:
    styles.reset_cache()
    return reset_scene()


def _render_still(scene: bpy.types.Scene, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


# Actions in which a character shows the story's own object rather than the set's default prop.
# (Not "interact": a chef stirring holds a spoon, never the story's pot.)
STORY_HELD_ACTIONS = {"pick_up", "throw"}
HELD_OFFSET = (0.0, 0.0, 0.0)     # bone-local metres from the hand bone's tail
HELD_ROTATION = (0.0, 0.0, 0.0)   # degrees


def _give_prop(spec: dict, a: dict, rig: Any, style: str, collection: bpy.types.Collection) -> str | None:
    """Put the prop the action calls for (a spoon to stir, a bowl to serve, a phone to call) in the character's hand:
    parented to the hand bone, so it follows every pose."""
    env = spec["environment"]
    kinds = [k for k in (classify(p) for p in env.get("props", [])) if k]
    action = str(a.get("action"))
    kind = held_kind(action, str(env.get("template", "generic")), kinds)
    obj = None
    if action in STORY_HELD_ACTIONS:  # what the story is about beats a generic box: the duck, the ukulele, the lantern
        models = env.get("model_paths") or {}
        name = next((p for p in env.get("props", []) if p in models and holdable(models[p])), None)
        if name is not None and kind not in kinds:  # a curated prop the story names (a bowl to serve) still wins
            obj = build_held_model(Kit(style, collection), name, models[name])
            kind = name if obj is not None else kind
    if obj is None:
        if not kind:
            return None
        obj = build_held(Kit(style, collection), kind)
    if obj is None:
        return None
    obj.parent = rig.armature
    obj.parent_type = "BONE"
    obj.parent_bone = "hand.R"
    off, rot = HELD_POSE.get(kind, (HELD_OFFSET, HELD_ROTATION))
    base = tuple(obj.location) if obj.type == "EMPTY" else (0.0, 0.0, 0.0)  # a library model is centred by its root
    obj.location = tuple(o + b for o, b in zip(off, base, strict=True))
    obj.rotation_euler = tuple(math.radians(d) for d in rot)
    return kind


# (offset, rotation) of each prop in the right hand's bone space (the bone points down the arm; its tail is the palm)
HELD_POSE: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {}


def _cast(spec: dict, scene: bpy.types.Scene, style: str, frames: int, fps: float, baker: Baker,
          ground: list | None = None) -> dict:
    """*ground*: the room's floor surfaces (``contactshadow.surfaces``): each foot gets a contact shadow on them."""
    col = new_collection("cast")
    marks = marks_of(spec)
    lines = spec.get("dialogue", [])
    info: dict[str, Any] = {"accessories_unmapped": {}, "heads": {}}  # heads: each character's rig, for the camera's focus
    poses, holds = {}, {}
    handled = {o["name"] for o in spec.get("objects", [])}
    toon_cast = rig.PROFILE == "toon"
    solved: dict[str, Any] = {}
    if toon_cast:  # everyone's motion first: hands reach for each other, and nobody can be finished alone
        solved, contact = contact_plan(spec, fps, frames)
        info["contact"] = {"cleared": contact.cleared_frames, "unreached": contact.unreached}
        for line in contact.unreached:
            print(f"[forge] {spec.get('id')}: {line}")
    for a in spec.get("actors", []):
        cid = a["character"]
        ident = spec["characters"][cid]
        kit_rig = None
        if _use_kit():
            r = build_character({**ident, "id": cid}, style, col, driver_only=True)
            kit_rig = _kit_body(ident, cid, r, col)
            if kit_rig.plan.unmapped:
                info["accessories_unmapped"][cid] = kit_rig.plan.unmapped
        else:
            r = build_character({**ident, "id": cid}, style, col)
        info["heads"][cid] = r.armature
        if r.accessories_unmapped and kit_rig is None:
            info["accessories_unmapped"][cid] = r.accessories_unmapped
        own = [ln for ln in lines if ln["character"] == cid]
        if not a.get("holds") and (a.get("business") or {}).get("object") not in handled:
            info.setdefault("held", {})[cid] = _give_prop(spec, a, r, style, col)
        actor = make_actor(spec, a, duration=frames / fps, kind=r.kind)
        poses[cid] = solved[cid] if cid in solved else footlock.track(actor, fps=fps, frames=frames)
        holds[cid] = a.get("holds", [])
        bake_character(baker, r, actor, frames=frames, fps=fps, lines=own, emotion=a.get("emotion", "neutral"),
                       poses=poses[cid])
        if kit_rig is not None:  # the kit body follows the very poses the QC measured and the objects follow
            kitdrive.bake(baker, kit_rig.driver, poses[cid])  # type: ignore[attr-defined]
            kitdrive.bake_face(baker, kit_rig, frames=frames, fps=fps, lines=own, emotion=a.get("emotion", "neutral"),
                               seed=actor.seed, duration=frames / fps)
        if a.get("seat"):  # sitting: a crate / step under the hips
            _seat(col, style, actor, float(a["seat"]))
        if ground is not None:
            contactshadow.stage(col, cid, contactshadow.track(poses[cid], actor.scale), ground, baker)
    if spec.get("objects"):
        info["objects"] = stage_objects(spec, poses=poses, scales=scales_of(spec), holds=holds, style=style,
                                        collection=col, baker=baker, fps=fps, frames=frames)
    if spec.get("gags") or spec.get("weather"):
        info["gags"] = stage_gags(spec, poses=poses, scales=scales_of(spec), style=style, collection=col, baker=baker,
                                  fps=fps, frames=frames)
    return {"marks": marks, **info}


def contact_plan(spec: dict, fps: float, frames: int) -> tuple[dict[str, Any], Any]:
    return touch_plan(spec, fps, frames)


def _library() -> Path:
    return Path(os.environ.get("ASSET_LIBRARY") or Path(__file__).resolve().parent.parent / "assets_library")


def _use_kit() -> bool:
    """MVP 2: the kit profile animates the Quaternius kit characters (``kit.py``), when the free kit is installed."""
    return rig.PROFILE == "kit" and kit_installed(_library())


_NATIVE: dict[str, bpy.types.Action] = {}


def _native_actions() -> dict[str, bpy.types.Action]:
    """The kit's own clips (UAL v3), imported once per Blender process: the fingers' poses come from them."""
    if not _NATIVE:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(_library() / KIT_CLIPS))
        for o in [o for o in bpy.data.objects if o not in before]:
            bpy.data.objects.remove(o, do_unlink=True)
        _NATIVE.update({a.name: a for a in bpy.data.actions})
    return _NATIVE


def _kit_body(ident: dict, cid: str, driver: Any, col: bpy.types.Collection) -> Any:
    """Dress the kit character, hang it under the (invisible) driver armature and prepare the bone driver."""
    plan = plan_kit({**ident, "id": cid})
    kr = build_kit_character({**ident, "id": cid}, _library(), col, plan)
    fingers = {}
    idle = _native_actions().get("Idle_Loop")
    if idle is not None:
        fingers = kitdrive.finger_pose_from(idle, 12, kr.armature)
    drv = kitdrive.prepare(kr.armature, fingers)
    kr.armature.parent = driver.armature
    kr.armature.matrix_parent_inverse.identity()
    kr.armature.location = (0.0, 0.0, 0.0)
    kr.armature.scale = (drv.ratio,) * 3  # hips at our hip height; the driver object carries the body scale
    kr.driver = drv  # type: ignore[attr-defined]
    return kr


def _seat(col: bpy.types.Collection, style: str, actor, height: float) -> None:
    """Something to sit on (an upturned crate) under a seated actor's hips, behind its mark."""
    import math as _m

    fx, fy = _m.sin(_m.radians(actor.facing_yaw)), -_m.cos(_m.radians(actor.facing_yaw))
    back = 0.17 * actor.scale  # the seated loop puts the hips this far behind the mark
    x, y = actor.mark[0] - fx * back, actor.mark[1] - fy * back
    kit = Kit(style, col)
    wood = kit.m("wood", "#8A6A48")
    kit.obj("seat", lambda pm: pm.box((0.5, 0.42, height), trs((x, y, height / 2), rot=(0, 0, actor.facing_yaw)),
                                      wood, bevel=0.02))


def build_shot(job: dict) -> tuple[bpy.types.Scene, int, dict]:
    spec = job["shot"]
    style = spec.get("style", "pixar_like")
    fps = float(job.get("fps", 24))
    width, height = job["resolution"]
    scene = _fresh(style)
    frames = max(1, int(round(float(spec["duration_s"]) * fps)))
    t0 = time.perf_counter()
    env = spec["environment"]
    handled = {o["name"] for o in spec.get("objects", [])}
    if handled:  # the story's objects are on stage with the cast (in hands, on a stand), not in the set dressing
        env = {**env, "props": [p for p in env.get("props", []) if p not in handled]}
    set_col = new_collection("set")
    env_info = build_environment(scene, env, style, set_col, job.get("hdri"))
    baker = Baker()
    ground = contactshadow.surfaces(set_col) if env_info.get("interior") and contactshadow.enabled() else None
    cast = _cast(spec, scene, style, frames, fps, baker, ground=ground)
    build_camera(scene, spec["camera"], framing_marks(spec), fps=fps, frames=frames, width=width, height=height,
                 collection=new_collection("camera"), baker=baker, style=style, seed=len(spec.get("id", "")),
                 scales=scales_of(spec), heads=cast.get("heads"))
    baker.write()
    from forge_blender_runtime.sightlines import clear_sightlines

    cleared = clear_sightlines(scene, set_col, frames)  # a lamp that crosses a face is moved out of shot, as on a film set
    scene.frame_start, scene.frame_end = 1, frames
    styles.configure_render(scene, style=style, quality=job.get("quality", "final"), width=width, height=height,
                            fps=fps)
    if style == "vinyl_toy":
        styles.toy_compositor(scene, night=env.get("time_of_day") == "night")
    info = {"frames": frames, "fps": fps, "width": width, "height": height, "style": style,
            "environment": env_info, "accessories_unmapped": cast["accessories_unmapped"],
            "build_seconds": round(time.perf_counter() - t0, 3)}
    if cast.get("objects"):
        info["objects"] = cast["objects"]
    if cleared:
        info["cleared_from_shot"] = cleared
    return scene, frames, info


def _render_scene(job: dict, scene: bpy.types.Scene, frames: int, info: dict) -> dict:
    """Write the .blend if asked, then render one still (``still_path``) or the frame sequence (``frames_dir``)."""
    if job.get("blend_path"):
        os.makedirs(os.path.dirname(job["blend_path"]), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=job["blend_path"], copy=True)
    t0 = time.perf_counter()
    if job.get("still_times"):  # several moments of one shot from one build: seconds instead of minutes
        for t, path in job["still_times"]:
            scene.frame_set(min(frames, 1 + int(round(float(t) * info["fps"]))))
            _render_still(scene, path)
        info["still_paths"] = [p for _, p in job["still_times"]]
    elif job.get("still_path"):
        t = float(job.get("t", 0.0))
        scene.frame_set(min(frames, 1 + int(round(t * info["fps"]))))
        _render_still(scene, job["still_path"])
        info["still_path"] = job["still_path"]
    else:
        out_dir = job["frames_dir"]
        os.makedirs(out_dir, exist_ok=True)
        first, last = job.get("frame_range") or (1, frames)
        scene.frame_start, scene.frame_end = int(first), int(min(last, frames))
        total = scene.frame_end - scene.frame_start + 1
        done = {"n": 0}

        def on_write(*_args) -> None:
            done["n"] += 1
            emit("FORGE_PROGRESS", f"{done['n']} {total}")

        bpy.app.handlers.render_write.append(on_write)
        scene.render.filepath = os.path.join(out_dir, "f_")
        bpy.ops.render.render(animation=True)
        info.update(frames_dir=out_dir, frame_start=scene.frame_start, frame_end=scene.frame_end)
    info["render_seconds"] = round(time.perf_counter() - t0, 3)
    return info


def job_shot(job: dict) -> dict:
    scene, frames, info = build_shot(job)
    return _render_scene(job, scene, frames, info)


def job_vehicle(job: dict) -> dict:
    """A vehicle shot: procedural car on a generated mountain road, driven by ``vehicle_motion``'s plan."""
    from forge_blender_runtime.vehicles import build_vehicle_scene, render_settings

    spec = job["vehicle"]
    style = spec.get("style", "pixar_like")
    fps = float(job.get("fps", 24))
    width, height = job["resolution"]
    scene = _fresh(style)
    t0 = time.perf_counter()
    plan, vinfo = build_vehicle_scene(scene, spec, style, job.get("hdri"), int(fps), job.get("quality", "final"))
    styles.configure_render(scene, style=style, quality=job.get("quality", "final"), width=width, height=height,
                            fps=fps)
    render_settings(scene, job.get("quality", "final"), spec.get("time_of_day", "evening"))  # after configure_render
    frames = vinfo["frames"]
    info = {"frames": frames, "fps": fps, "width": width, "height": height, "style": style, "vehicle": vinfo,
            "road_m": round(plan.road.length, 1), "corners": len(plan.road.corners),
            "build_seconds": round(time.perf_counter() - t0, 3)}
    return _render_scene(job, scene, frames, info)


def job_doc(job: dict) -> dict:
    """A faceless documentary shot: places and events with nobody in them (``docshots``)."""
    from forge_blender_runtime.docshots import build_doc_shot

    spec = job["doc"]
    fps = float(job.get("fps", 24))
    width, height = job["resolution"]
    scene = _fresh("pixar_like")
    t0 = time.perf_counter()
    made = build_doc_shot(scene, spec, fps)
    styles.configure_render(scene, style="pixar_like", quality=job.get("quality", "final"), width=width, height=height, fps=fps)
    ee = scene.eevee
    final = job.get("quality", "final") == "final"
    ee.taa_render_samples = (int(made.get("samples") or 32) if final else 12)  # dithered leaves and dust need the samples; a world may need fewer
    if hasattr(ee, "use_raytracing"):
        ee.use_raytracing = bool(made.get("raytrace"))  # the sea's reflections want it; the forest does not
    if hasattr(ee, "use_fast_gi"):
        ee.use_fast_gi = False
    if "exposure" in made:
        scene.view_settings.exposure = float(made["exposure"])
    scene.render.use_motion_blur = bool(made.get("motion_blur"))  # off by default: the forest is rewritten every frame and has no motion vectors
    if made.get("volumes"):  # real smoke: finer cells, shadows inside it, and only as far as it reaches
        ee.volumetric_end = float(made["volumes"].get("end", 4000.0))
        ee.volumetric_start = float(made["volumes"].get("start", 40.0))
        ee.volumetric_tile_size = str(made["volumes"].get("tile", 4))
        ee.volumetric_samples = 128
        ee.volumetric_sample_distribution = 0.72
        ee.use_volumetric_shadows = True
        ee.volumetric_shadow_samples = 16
    frames = made["frames"]
    info = {"fps": fps, "width": width, "height": height, "doc": made, "frames": frames, "build_seconds": round(time.perf_counter() - t0, 3)}
    return _render_scene(job, scene, frames, info)


def _studio(scene, accent: str, style: str, camera: dict, width: int, height: int) -> None:
    env = {"template": "generic", "time_of_day": "day", "accent": accent}
    build_environment(scene, env, style, new_collection("set"), None)
    baker = Baker()
    build_camera(scene, camera, {}, fps=24, frames=1, width=width, height=height,
                 collection=new_collection("camera"), baker=baker, style=style)
    baker.write()
    scene.frame_set(1)
    styles.configure_render(scene, style=style, quality="still", width=width, height=height, fps=24)


def job_concept_sheet(job: dict) -> dict:
    style = job.get("style", "pixar_like")
    variants = job["variants"]
    scene = _fresh(style)
    col = new_collection("cast")
    n = len(variants)
    spacing = 1.25
    for i, ident in enumerate(variants):
        r = build_character({**ident, "id": f"{ident['id']}_v{i}"}, style, col)
        x = (i - (n - 1) / 2) * spacing
        actor = motion.Actor(id=r.id, mark=(x, 0.0, 0.0), facing_yaw=-14.0 * (1 if x > 0 else -1 if x < 0 else 0),
                             kind=r.kind, seed=int(ident.get("seed", 0)))
        pose_static(r, actor, 1.3, "happy")
    w, h = job.get("resolution", (1280, 720))
    _studio(scene, variants[0].get("accent", "#FFD166"), style,
            {"lens_mm": 42, "keys": [{"t": 0, "pos": (0.0, -5.4, 1.35), "look_at": "set.center"}]}, w, h)
    _render_still(scene, job["out_path"])
    return {"path": job["out_path"], "variants": n}


def job_expressions(job: dict) -> dict:
    style = job.get("style", "pixar_like")
    ident = job["identity"]
    scene = _fresh(style)
    r = build_character({**ident, "id": ident["id"]}, style, new_collection("cast"))
    w, h = job.get("resolution", (420, 420))
    _studio(scene, ident.get("accent", "#FFD166"), style,
            {"lens_mm": 60, "keys": [{"t": 0, "pos": (0.35, -2.2, 1.42), "look_at": f"{r.id}.head"}]}, w, h)
    scene.camera.data.dof.use_dof = False
    out = []
    actor = motion.Actor(id=r.id, kind=r.kind, seed=int(ident.get("seed", 0)),
                         gaze=(0.35, -2.2, 1.42))
    for emotion, path in zip(job["emotions"], job["out_paths"], strict=True):
        pose_static(r, actor, 0.0, emotion)
        _render_still(scene, path)
        out.append(path)
    return {"paths": out}


def job_casting(job: dict) -> dict:
    """The series' casting sheet material: a line-up, then front / three-quarter / side views and close-ups of each
    character's expressions. Stills go to ``out_dir``; ``scripts/casting.py`` lays them out."""
    style = job.get("style", "vinyl_toy")
    idents = job["identities"]
    scene = _fresh(style)
    col = new_collection("cast")
    spacing = float(job.get("spacing", 1.45))
    rigs = []
    for i, ident in enumerate(idents):
        r = build_character(dict(ident), style, col)
        x = (i - (len(idents) - 1) / 2) * spacing
        actor = motion.Actor(id=r.id, mark=(x, 0.0, 0.0), kind=r.kind, seed=int(ident.get("seed", 0)),
                             scale=rig.body_scale(ident))
        pose_static(r, actor, 1.0, "happy")
        rigs.append((r, x, ident))
    _studio(scene, job.get("backdrop", "#FFD166"), style,
            {"lens_mm": 42, "keys": [{"t": 0, "pos": (0.0, -8.0, 1.3), "look_at": "set.center"}]}, 1600, 800)
    cam, target = scene.camera, bpy.data.objects["cam_target"]
    for o in list(new_collection("backdrop_probe").objects):
        bpy.data.objects.remove(o)
    for coll in bpy.data.collections:
        if coll.name.startswith("set"):
            for o in coll.objects:
                if o.type == "MESH":
                    o.hide_render = True
    world = bpy.data.worlds.new("casting")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.5, 0.82, 1.0, 1.0)
    world.node_tree.nodes["Background"].inputs[1].default_value = 1.7
    scene.world = world
    floor = PartMesh()
    floor.box((80.0, 80.0, 0.02), trs((0, 0, -0.01)), styles.material(style, "stone", "#FFD86B"))
    floor.to_object("casting_floor", col)
    cam.animation_data_clear()
    cam.data.animation_data_clear()
    target.animation_data_clear()
    cam.data.dof.use_dof = False
    out = Path(job["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    if job.get("poses"):  # the pose library on one character: hide the others, one still per pose
        r, x, ident = rigs[0]
        for other, _, _ in rigs[1:]:
            other.body.hide_render = True
        h = rig.HEIGHT * rig.body_scale(ident)
        scene.render.resolution_x, scene.render.resolution_y = 300, 400
        cam.data.lens = 50
        cam.location = (x + 0.45, -max(2.4, h * 2.8), h * 0.62)
        target.location = (x, 0.0, h * 0.55)
        target.delta_location = (0.0, 0.0, 0.0)
        scene.frame_set(1)
        out = Path(job["out_dir"])
        out.mkdir(parents=True, exist_ok=True)
        files = {}
        for name in job["poses"]:
            actor = motion.Actor(id=r.id, mark=(x, 0.0, 0.0), kind=r.kind, seed=int(ident.get("seed", 0)),
                                 scale=rig.body_scale(ident), acting=[{"t": 0.0, "pose": name, "speed": "snappy"}])
            pose_static(r, actor, 1.5, "happy")
            scene.frame_set(1)
            files[name] = str(out / f"pose_{name}.png")
            _render_still(scene, files[name])
        return {"files": files}
    width = (len(idents) * spacing + 1.0)
    cam.location = (0.0, -width * 1.45, 1.05)
    target.location = (0.0, 0.0, 0.82)
    target.delta_location = (0.0, 0.0, 0.0)
    scene.frame_set(1)
    _render_still(scene, str(out / "lineup.png"))
    files = {"lineup": str(out / "lineup.png")}
    for r, x, ident in rigs:
        h = rig.HEIGHT * rig.body_scale(ident)
        scene.render.resolution_x, scene.render.resolution_y = 480, 640
        for view, yaw in (("front", 0.0), ("three_quarter", 38.0), ("side", 90.0), ("back", 180.0)):
            r.armature.rotation_euler = yaw_matrix(yaw).to_euler()
            cam.data.lens = 50
            cam.location = (x, -max(2.2, h * 2.55), h * 0.56)
            target.location = (x, 0.0, h * 0.52)
            scene.frame_set(1)
            files[f"{r.id}_{view}"] = str(out / f"{r.id}_{view}.png")
            _render_still(scene, files[f"{r.id}_{view}"])
        r.armature.rotation_euler = yaw_matrix(0.0).to_euler()
        close = bool(job.get("close"))  # face close-ups, big enough to judge eyes, lids and brows
        scene.render.resolution_x = scene.render.resolution_y = 720 if close else 360
        for emotion in job.get("expressions", []):
            set_static_face(r, emotion)
            cam.data.lens = 105 if close else 62
            cam.location = (x, -max(1.2, h * 1.35), h * 0.84)
            target.location = (x, 0.0, h * 0.8)
            scene.frame_set(1)
            files[f"{r.id}_{emotion}"] = str(out / f"{r.id}_{emotion}.png")
            _render_still(scene, files[f"{r.id}_{emotion}"])
        set_static_face(r, "happy")
    return {"files": files}


def job_environment_layout(job: dict) -> dict:
    _fresh("pixar_like")
    return set_layout(job["environment"], new_collection("set"))


def job_environment(job: dict) -> dict:
    style = job.get("style", "pixar_like")
    scene = _fresh(style)
    info = build_environment(scene, job["environment"], style, new_collection("set"), job.get("hdri"))
    w, h = job.get("resolution", (960, 540))
    baker = Baker()
    build_camera(scene, {"lens_mm": 30, "keys": [{"t": 0, "pos": (0.0, -6.8, 1.7), "look_at": "set.center"}]},
                 {}, fps=24, frames=1, width=w, height=h, collection=new_collection("camera"), baker=baker,
                 style=style)
    baker.write()
    styles.configure_render(scene, style=style, quality="still", width=w, height=h, fps=24)
    if job.get("blend_path"):
        bpy.ops.wm.save_as_mainfile(filepath=job["blend_path"], copy=True)
    _render_still(scene, job["out_path"])
    return {"path": job["out_path"], **info}


def job_character(job: dict) -> dict:
    style = job.get("style", "pixar_like")
    ident = job["identity"]
    scene = _fresh(style)
    r = build_character(ident, style, new_collection("cast"))
    actor = motion.Actor(id=r.id, kind=r.kind, seed=int(ident.get("seed", 0)))
    pose_static(r, actor, 1.0, "happy")
    w, h = job.get("resolution", (512, 640))
    _studio(scene, ident.get("accent", "#FFD166"), style,
            {"lens_mm": 50, "keys": [{"t": 0, "pos": (0.0, -4.6, 1.05), "look_at": f"{r.id}.body"}]}, w, h)
    views = []
    for yaw, path in zip((0.0, 35.0, 90.0, 180.0), job.get("view_paths", []), strict=False):
        r.armature.rotation_euler = yaw_matrix(yaw).to_euler()
        _render_still(scene, path)
        views.append(path)
    r.armature.rotation_euler = (0.0, 0.0, 0.0)
    result = {"views": views, "bones": [b.name for b in r.armature.data.bones], "kind": r.kind,
              "accessories_unmapped": r.accessories_unmapped}
    if job.get("blend_path"):
        bpy.ops.wm.save_as_mainfile(filepath=job["blend_path"], copy=True)
        result["blend_path"] = job["blend_path"]
    if job.get("glb_path"):
        for o in bpy.context.view_layer.objects:
            if o is not None:
                o.select_set(o in (r.armature, r.body, r.mouth))
        bpy.ops.export_scene.gltf(filepath=job["glb_path"], export_format="GLB", use_selection=True,
                                  export_animations=False)
        result["glb_path"] = job["glb_path"]
    return result


HANDLERS = {"shot": job_shot, "concept_sheet": job_concept_sheet, "expressions": job_expressions,
            "doc": job_doc, "environment": job_environment, "environment_layout": job_environment_layout, "vehicle": job_vehicle,
            "character": job_character, "casting": job_casting, "ingest_motion": job_ingest_motion}


def run(job: dict) -> dict:
    kind = job.get("kind")
    if kind not in HANDLERS:
        raise ValueError(f"unknown job kind {kind!r}")
    t0 = time.perf_counter()
    result = HANDLERS[kind](job)
    result["seconds"] = round(time.perf_counter() - t0, 3)
    result["runtime_version"] = RUNTIME_VERSION
    result["blender"] = bpy.app.version_string
    return result
