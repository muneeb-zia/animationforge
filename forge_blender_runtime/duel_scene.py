"""The chase in Blender: both cars on the pass, the lamps animated, each car's own smoke and tyre marks, and a camera per shot."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import bpy

from forge_blender_runtime import touge, vehicle_duel
from forge_blender_runtime.animate import Baker
from forge_blender_runtime.build import new_collection
from forge_blender_runtime.carimport import build_imported_car
from forge_blender_runtime.environments import _world
from forge_blender_runtime.vehicles import (
    AMBIENT,
    CarRig,
    _lift_ambient,
    bake_car,
    build_cameras,
    build_compositor,
    build_lights,
    build_mountain_road,
    build_skid_marks,
    build_smoke,
    render_settings,
)

DEEP_NIGHT = 0.56  # dark enough that switching the lights off really does hide a car
GRADE = ((0.985, 0.99, 1.0), (1.0, 1.0, 1.0), (1.12, 1.02, 0.94))  # warmer than the plain night grade: the road should be grey, not navy


def bake_lamps(rig: Any, plan: Any, baker: Baker) -> None:
    """The pop-ups rise and fold, the beams and bulbs go with them, and the tail lights go out too: a car running dark is dark from behind as well."""
    open_angle = math.radians(float(getattr(rig, "popup_open", 0.0)))
    for i, f in enumerate(plan.frames):
        frame = 1 + i
        pod, lit = plan.lights(f.tau)
        if rig.popup is not None:
            baker.add(rig.popup, "rotation_euler", 1, frame, open_angle * pod)
        for data, energy in rig.beams:
            baker.add(data, "energy", 0, frame, energy * lit)
        for nt, node, strength in rig.glows:
            baker.add(nt, f'nodes["{node}"].inputs["Emission Strength"].default_value', 0, frame, strength * lit)


def _shot_cameras(col: bpy.types.Collection) -> list[bpy.types.Object]:
    cams = [o for o in col.objects if o.type == "CAMERA"]
    return sorted(cams, key=lambda o: int(o.name.split("_")[1]))


def build_duel_scene(scene: bpy.types.Scene, spec: dict, style: str, hdri: str | None, fps: int, quality: str) -> tuple[Any, dict]:
    tod = "night"
    seed = spec.get("seed", 3)
    plan = vehicle_duel.plan_duel(spec["duration_s"], fps, seed)
    set_col, car_col, rival_col, fx_col, cam_col = (new_collection(n) for n in ("scenery", "car", "rival", "effects", "cameras"))
    _world(scene, tod, hdri, False, style)
    _lift_ambient(scene, AMBIENT[tod])
    info = build_mountain_road(set_col, style, plan, tod, seed, rails=(-1,), pines=0)
    info.update(touge.dress(set_col, plan, tod, seed))
    baker = Baker()
    hero = build_imported_car(car_col, {"car_model_path": spec["car_model_path"]}, 1.0, CarRig)
    rival = build_imported_car(rival_col, {"car_model_path": spec["rival_model_path"]}, 1.0, CarRig)
    bake_car(hero, plan.frames, baker)
    bake_car(rival, plan.rival_frames, baker)
    bake_lamps(hero, plan, baker)
    info["puffs"] = build_smoke(fx_col, style, plan, fps, baker, tod)
    other = SimpleNamespace(puffs=plan.rival_puffs, film_time=plan.film_time)
    info["puffs"] += build_smoke(fx_col, style, other, fps, baker, tod)
    info["skid_marks"] = build_skid_marks(fx_col, style, plan.marks, fps, tod) + build_skid_marks(fx_col, style, plan.rival_marks, fps, tod)
    between = [SimpleNamespace(pos=tuple((a.pos[k] + b.pos[k]) / 2 for k in range(3))) for a, b in zip(plan.frames, plan.rival_frames, strict=True)]
    build_lights(fx_col, scene, between, baker, tod, style)  # the soft light on the pair follows both of them
    touge.dusk(scene, deep=DEEP_NIGHT)
    info["cameras"] = build_cameras(cam_col, scene, plan, fps, baker, style, hero.root)
    for light in bpy.data.lights:  # the soft light on the pair should not print its own shape on a polished hood
        if light.name.startswith(("car_key", "car_rim")):
            light.specular_factor = 0.15
    for name, shot in zip(_shot_cameras(cam_col), info["cameras"], strict=False):
        data = name.data
        if data.dof.use_dof:
            kind = shot.split("#")[0]
            data.dof.aperture_fstop = {"popup": 4.0, "money": 5.6, "gap": 5.6, "wheel": 5.6}.get(kind, 11.0)
            if kind in ("orbit",):
                data.dof.focus_object = rival.root
    baker.write()
    frames = len(plan.frames)
    scene.frame_start, scene.frame_end = 1, frames
    render_settings(scene, quality, tod)
    info["film_look"] = build_compositor(scene, tod, quality, grade_values=GRADE, streaks=True)
    info.update(frames=frames, lights_off=round(plan.film_off, 2), lights_on=round(plan.film_on, 2), closest_m=round(plan.report.min_gap, 2),
                shots=len(set(plan.rigs)))
    return plan, info


__all__ = ["bake_lamps", "build_duel_scene"]
