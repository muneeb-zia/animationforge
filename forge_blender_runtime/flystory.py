"""One Whole Second (bpy): the storybook cartoon where Pom learns to fly, for one second.

The same meadow as the end of ``snowstory``, in the afternoon and then at sunset, with a tree stump to jump off. The lengths
come from the voices, so every move is written as a fraction of the shot.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import bpy
import numpy as np
from mathutils import Vector

from forge_blender_runtime import carstage as cs
from forge_blender_runtime import fluff
from forge_blender_runtime.fluff import Pose, hop, keys
from forge_blender_runtime.snowstory import _set, _sparkle, earth

STUMP = (-0.62, 0.0)
OFF = 0.10  # how far in front of the stump's middle he stands


def _glade(scene: bpy.types.Scene, col: bpy.types.Collection, light: str = "spring") -> tuple[dict[str, Any], float]:
    """The meadow with the stump brought forward. Returns the set, and how high the stump is where he stands."""
    st = _set(scene, col, "spring", light, seed=6)
    if st.get("near_rock"):  # it stands between the camera and the stump
        st["near_rock"].location = (-2.3, 1.1, float(earth(-2.3, 1.1)))
    stump = st["stump"]
    stump.location = (STUMP[0], STUMP[1], float(earth(*STUMP)) - 0.02)
    bpy.context.view_layer.update()
    tops = []
    for o in (stump, *stump.children_recursive):
        if o.type != "MESH":
            continue
        co = np.empty(len(o.data.vertices) * 3, dtype=np.float32)
        o.data.vertices.foreach_get("co", co)
        m = np.array(o.matrix_world)
        world = co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        tops.append(world[np.hypot(world[:, 0] - STUMP[0] - OFF, world[:, 1] - STUMP[1]) < 0.06, 2])
    near = np.concatenate(tops)
    return st, float(np.quantile(near, 0.93)) if len(near) else 0.3


def _clearing(col: bpy.types.Collection, eye: Sequence[float], aim: Sequence[float], reach: float = 6.5, half: float = 15.0) -> None:
    """No single tree close behind whoever is in the middle of the picture: against the low sun it is a black cut-out."""
    way = Vector((aim[0] - eye[0], aim[1] - eye[1]))
    for o in list(col.objects):
        if o.name.startswith(("fir", "leafy")):
            to = Vector((o.location.x - eye[0], o.location.y - eye[1]))
            if to.length < reach and to.length > 0 and abs(math.degrees(way.angle(to))) < half:
                bpy.data.objects.remove(o)


def _seeds(col: bpy.types.Collection, fps: float, seconds: float, centre: Vector, count: int = 260, seed: int = 3, rise: float = 0.05, gold: bool = False) -> None:
    """Dandelion down adrift in the light. ``gold``: with the low sun in it."""
    rng = np.random.default_rng(seed)
    births = rng.uniform(-6.0, seconds * 0.6, count)
    starts = np.array(centre) + rng.uniform(-1, 1, (count, 3)) * np.array([1.0, 0.9, 0.35])
    speeds = np.stack([rng.normal(0.05, 0.03, count), rng.normal(0.02, 0.03, count), rng.normal(rise, 0.02, count)], axis=1)
    cs.thrown_dust(col, births, starts, speeds, 0.0016 + 0.0030 * rng.random(count) ** 2, fluff._plain("seed", (1.0, 0.50, 0.12) if gold else (1.0, 0.94, 0.80), 0.8, emit=1.3 if gold else 0.9), 0.0, fps, life=9.0, floor=-0.5, balls=True)


def _low_sun(col: bpy.types.Collection, frames: int, fps: float, at: Callable[[float], Vector], cam: Callable[[float], dict[str, Any]], size: float = 1.0) -> None:
    """The sun itself, low between the trees: a small bright heart and a wide golden bloom, always turned to the camera and added to what is behind it."""
    for name, radius, strength, rgb, power in (("bloom", 1.9, 1.10, (1.0, 0.40, 0.09), 2.1), ("heart", 0.36, 1.5, (1.0, 0.58, 0.20), 1.2)):
        mat = bpy.data.materials.new(f"sun_{name}")
        mat.use_nodes = True
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        nodes.clear()
        coord, ball = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeTexGradient")
        ball.gradient_type = "SPHERICAL"
        links.new(coord.outputs["Object"], ball.inputs["Vector"])
        curve, amount = nodes.new("ShaderNodeMath"), nodes.new("ShaderNodeMath")
        curve.operation, curve.inputs[1].default_value = "POWER", power
        amount.operation, amount.inputs[1].default_value = "MULTIPLY", strength
        links.new(ball.outputs["Fac"], curve.inputs[0])
        links.new(curve.outputs[0], amount.inputs[0])
        shine, clear, both, out = nodes.new("ShaderNodeEmission"), nodes.new("ShaderNodeBsdfTransparent"), nodes.new("ShaderNodeAddShader"), nodes.new("ShaderNodeOutputMaterial")
        shine.inputs["Color"].default_value = (*rgb, 1.0)
        links.new(amount.outputs[0], shine.inputs["Strength"])
        links.new(shine.outputs[0], both.inputs[0])
        links.new(clear.outputs[0], both.inputs[1])
        links.new(both.outputs[0], out.inputs["Surface"])
        mat.surface_render_method = "BLENDED"
        mesh = bpy.data.meshes.new(f"sun_{name}")
        mesh.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
        mesh.materials.append(mat)
        card = bpy.data.objects.new(f"sun_{name}", mesh)
        card.visible_shadow = False
        card.scale = (radius * size,) * 3
        col.objects.link(card)
        for f in range(1, frames + 1):
            t = (f - 1) / fps
            spot = at(t)
            toward = Vector(cam(t)["pos"]) - spot
            card.location = spot + toward.normalized() * (0.03 if name == "heart" else 0.0)
            card.rotation_euler = toward.to_track_quat("Z", "Y").to_euler()
            card.keyframe_insert("location", frame=f)
            card.keyframe_insert("rotation_euler", frame=f)


def _burst(col: bpy.types.Collection, fps: float, at: Vector, when: float, count: int = 90, seed: int = 4, power: float = 0.8) -> None:
    """Grass and petals thrown up where he lands."""
    rng = np.random.default_rng(seed)
    for k, rgb in enumerate(((0.20, 0.45, 0.05), (0.95, 0.95, 0.90), (1.0, 0.62, 0.02))):
        n = count // (1 + k)
        a, out = rng.uniform(0, 2 * math.pi, n), rng.uniform(0.15, 0.7, n) * power
        cs.thrown_dust(col, np.sort(rng.uniform(when, when + 0.06, n)), np.tile([[*at]], (n, 1)) + rng.normal(0, 0.03, (n, 3)) * [1, 1, 0.2],
                       np.stack([out * np.cos(a), out * np.sin(a), rng.uniform(0.6, 1.7, n) * power], axis=1), rng.uniform(0.0022, 0.0052, n), fluff._plain(f"bit{k}", rgb, 0.7), 4.2, fps, life=1.3, floor=-0.02, balls=True)


def _end(scene: bpy.types.Scene, frames: int, fps: float, cam: Callable[[float], dict[str, Any]], shake: float = 0.001) -> None:
    cs.fly(scene, frames, fps, cam, shake)


def _proud(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """On the stump, chest out, showing off two very small wings."""
    st, top = _glade(scene, col)
    pom = fluff.chick(col)
    x0 = STUMP[0] + OFF
    show = 0.40 * seconds

    def at(t: float) -> Pose:
        h, s = hop(t, 0.70 * seconds, 0.24, 0.05)
        flap = keys(((show, 0), (show + 0.22, 1.05), (0.68 * seconds, 1.0), (0.74 * seconds, 0.4)), t)
        return Pose(x0, 0, top + h, yaw=keys(((0, -34), (show, -30), (0.72 * seconds, -10)), t), lean=keys(((0, 0), (show, -9), (seconds, -5)), t), roll=3 * math.sin(2.2 * t), squash=s * (1 + 0.012 * math.sin(6 * t)),
                    look=(x0 + 1.0, keys(((0, -0.8), (show, -0.3), (show + 0.3, -1.1), (0.7 * seconds, -0.6)), t), top + 0.45), lift=0.9, smile=0.9, beak=keys(((show, 0.1), (show + 0.2, 0.5), (seconds, 0.3)), t),
                    wing_l=flap + 0.10 * math.sin(20 * t) * (flap > 0.6), wing_r=flap - 0.10 * math.sin(20 * t) * (flap > 0.6))

    pom.act(scene, frames, fps, at, blinks=(0.18 * seconds, 0.60 * seconds))
    _seeds(col, fps, seconds, Vector((-0.3, 0, 0.5)), 90)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((x0 + 1.55, -1.10, 0.10), (x0 + 1.02, -0.72, 0.16), u), "aim": cs.mix((x0, 0, top + 0.10), (x0, 0, top + 0.17), u), "lens": 36, "focus": (x0 + 0.1, -0.05, top + 0.2), "fstop": 2.8}

    _end(scene, frames, fps, cam)
    return st


def _leap(t: float, go: float, top: float, reach: float = 0.55, air: float = 0.42) -> tuple[float, float, float]:
    """Off the stump and down: ``(x, height of his feet, how far through the fall)``."""
    x0 = STUMP[0] + OFF
    u = max(0.0, min(1.0, (t - go) / air))
    ground = float(earth(x0 + reach, 0))
    return x0 + reach * u, top + (ground - top) * u + 4 * 0.13 * u * (1 - u), u


def _flop(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """One, two, three, jump: and straight down onto his face."""
    st, top = _glade(scene, col)
    pom = fluff.chick(col)
    words = fluff.SPEECH.get("pom") or []
    go = max(0.4, words[-1][0]) if words else 0.66 * seconds  # he jumps on his own last word
    x0 = STUMP[0] + OFF

    def at(t: float) -> Pose:
        x, z, u = _leap(t, go, top)
        count = max(0.0, math.sin(math.pi * 3 * t / (go * 0.94))) * (t < go) * 0.12  # a little dip for every number
        ready = keys(((go - 0.22, 0), (go - 0.05, 1), (go, 0)), t)
        landed = t - go - 0.42
        flat = max(0.0, 1 - 2.2 * landed) * 0.34 if landed > 0 else 0.0
        beat = 0.9 + 0.55 * math.sin(52 * t)
        air = 0 < u < 1
        return Pose(x, 0, z - (0.05 if landed > 0 else 0), yaw=0, lean=keys(((0, -4), (go, 12), (go + 0.42, 62)), t) + (18 * math.exp(-5 * landed) * math.sin(22 * landed) if landed > 0 else 0), squash=1 - count - 0.20 * ready + 0.10 * air - flat,
                    look=(x + 0.8, -0.25, z + (0.35 if u < 0.35 else -0.3)), lift=1.0, brow=keys(((go + 0.15, 0.1), (go + 0.3, -1.0)), t), smile=0.6 * (t < go), beak=0.2 + 0.7 * air, wing_l=beat if air else 0.35 + count * 3, wing_r=beat if air else 0.35 + count * 3)

    pom.act(scene, frames, fps, at, blinks=(0.30 * seconds,))
    _burst(col, fps, Vector((x0 + 0.62, 0, 0.02)), go + 0.40)

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth((t - 0.25 * go) / (0.75 * go))
        bump = 0.012 * math.exp(-9 * (t - go - 0.42)) * math.sin(60 * (t - go - 0.42)) if t > go + 0.42 else 0.0
        return {"pos": (x0 + 0.55 + 0.05 * u, -1.55 + 0.10 * u, 0.30 + bump), "aim": (x0 + 0.24 + 0.16 * u, 0, 0.27 + bump), "lens": 32, "focus": (x0 + 0.2 + 0.2 * u, 0, 0.25), "fstop": 4.0}

    _end(scene, frames, fps, cam)
    return st


def _upside(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """He stands on his head in the daisies, feet in the air, and thinks about it. Then he looks at us."""
    st, _top = _glade(scene, col)
    pom = fluff.chick(col)
    g = float(earth(0.05, 0))
    turn = 0.52 * seconds  # when he notices us

    def at(t: float) -> Pose:
        twitch = math.sin(24 * t) * (0.16 * seconds < t < 0.16 * seconds + 0.34 or 0.80 * seconds < t < 0.80 * seconds + 0.34)
        settle = math.exp(-3.4 * t) * math.sin(11 * t)
        seen = cs.smooth((t - turn) / 0.16)
        look = (0.9 - 0.35 * seen, -0.5 - 0.8 * seen, g + 0.75 - 0.57 * seen)
        return Pose(0.05, 0, g - 0.045, yaw=113 + 4 * settle, flip=180 + 9 * settle, roll=5 * settle, squash=0.94 + 0.05 * settle, look=look, lift=0.4 + 0.6 * seen, brow=-0.9 + 0.5 * seen, smile=0.0, beak=0.05,
                    wing_l=0.62 + 0.05 * twitch + 0.2 * settle, wing_r=0.56 - 0.05 * twitch, legs=0.040, kick=14 + 26 * twitch + 20 * settle)

    pom.act(scene, frames, fps, at, blinks=(turn - 0.10, turn + 0.42))
    _burst(col, fps, Vector((0.05, 0, 0.10)), -0.25, 60, seed=9, power=0.7)

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth(t / seconds)
        return {"pos": (0.50 - 0.05 * u, -1.16 + 0.14 * u, g + 0.24), "aim": (0.05, 0, g + 0.205), "lens": 40, "focus": (0.10, -0.14, g + 0.16), "fstop": 3.2}

    _end(scene, frames, fps, cam)
    return st


def _sitting(t: float, seconds: float, look: Any, *, lift: float = 0.8, beak: float = 0.2, lean: float = -6, yaw: float = 0.0, brow: float = -0.3) -> Pose:
    return Pose(0, 0, float(earth(0, 0)) - 0.022, yaw=yaw, lean=lean, roll=3 * math.sin(1.7 * t), squash=0.95 + 0.012 * math.sin(4.5 * t), look=look, lift=lift, brow=brow, beak=beak, feet=0.9)


def _bizz(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Somebody comes down into the picture: round, striped, and flying perfectly well."""
    st, _top = _glade(scene, col)
    pom, bee = fluff.chick(col), fluff.bee(col)
    g = float(earth(0, 0))
    here = 0.30 * seconds

    def spot(t: float) -> Vector:
        k = cs.smooth(t / here)
        return Vector((0.375 + 0.25 * (1 - k), -0.050 + 0.45 * (1 - k), g + 0.215 + 0.42 * (1 - k) ** 2 + 0.010 * math.sin(5.2 * t))) + Vector((0, 0.012 * math.sin(3.1 * t), 0))

    pom.act(scene, frames, fps, lambda t: _sitting(t, seconds, tuple(spot(t)), beak=keys(((here, 0.15), (here + 0.3, 0.55), (seconds, 0.35)), t), lean=keys(((0, -14), (here, -2)), t), yaw=-14), blinks=(here + 0.35, here + 0.55))
    bee.act(frames, fps, lambda t: {"pos": tuple(spot(t)), "yaw": keys(((0, -150), (here, -122), (0.62 * seconds, -112)), t) + 5 * math.sin(2.1 * t), "pitch": 8 * math.sin(3 * t), "roll": 6 * math.sin(2.6 * t),
                                    "look": (0.62, -0.75, g + 0.27) if t > 0.45 * seconds else (0.05, 0, g + 0.23)})

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.90, -0.92, g + 0.27), (0.78, -0.76, g + 0.25), u), "aim": cs.mix((0.14, 0, g + 0.24), (0.215, 0.0, g + 0.205), u), "lens": 38, "focus": (0.30, -0.06, g + 0.21), "fstop": 2.8}

    _end(scene, frames, fps, cam)
    return st


def _secret(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Very close to his ear. Pom's eyes grow and grow."""
    st, _top = _glade(scene, col)
    pom, bee = fluff.chick(col), fluff.bee(col)
    g = float(earth(0, 0))

    def spot(t: float) -> Vector:
        return Vector((0.150 + 0.008 * math.sin(2.3 * t), -0.205 + 0.006 * math.sin(3.7 * t), g + 0.285 + 0.008 * math.sin(5.0 * t)))

    pom.act(scene, frames, fps, lambda t: _sitting(t, seconds, tuple(spot(t)) if t < 0.62 * seconds else (1.3, -0.5, 0.55), lift=keys(((0, 0.3), (0.6 * seconds, 1.0)), t), beak=keys(((0.55 * seconds, 0.05), (0.72 * seconds, 0.6)), t), lean=4, yaw=-22), blinks=(0.30 * seconds, 0.66 * seconds))
    bee.act(frames, fps, lambda t: {"pos": tuple(spot(t)), "yaw": keys(((0, 34), (0.62 * seconds, 24), (0.78 * seconds, -58)), t), "pitch": 6 * math.sin(2 * t), "roll": 8 * math.sin(3 * t), "look": (0.05, 0, g + 0.25) if t < 0.66 * seconds else (0.8, -1.0, g + 0.3)}, blinks=(0.5 * seconds,))

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.78, -0.62, g + 0.25), (0.62, -0.50, g + 0.25), u), "aim": (0.055, -0.065, g + 0.225), "lens": 38, "focus": (0.13, -0.12, g + 0.24), "fstop": 3.5}

    _end(scene, frames, fps, cam)
    return st


def _flap(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Faster. FASTER. Grass and petals fly. Pom does not."""
    st, _top = _glade(scene, col)
    pom = fluff.chick(col)
    g = float(earth(0, 0))
    stop = 0.80 * seconds

    def at(t: float) -> Pose:
        hard = cs.smooth(t / (0.55 * seconds)) * (t < stop)
        tired = cs.smooth((t - stop) / 0.22)
        return Pose(0.008 * math.sin(61 * t) * hard, 0.008 * math.sin(47 * t) * hard, g + 0.010 * abs(math.sin(40 * t)) * hard, yaw=-24 + 4 * math.sin(9 * t) * hard, lean=-4 + 14 * tired, roll=5 * math.sin(33 * t) * hard, squash=1 + 0.10 * hard - 0.26 * tired,
                    look=(1.2, -0.7, 1.0 if t < stop else 0.05), lift=1.0 - 0.8 * tired, lid=0.45 * tired, brow=keys(((0, 0.2), (0.5 * seconds, 0.75), (stop, -0.8)), t), smile=0.2, beak=keys(((0, 0), (0.5 * seconds, 0.05), (stop, 0.2), (stop + 0.2, 0.75)), t),
                    wing_l=0.70 + 0.62 * hard * math.sin(2 * math.pi * 7.3 * t) - 0.55 * tired, wing_r=0.70 + 0.62 * hard * math.sin(2 * math.pi * 7.3 * t + 0.5) - 0.55 * tired)

    pom.act(scene, frames, fps, at, blinks=(stop + 0.3,))
    rng = np.random.default_rng(2)
    n = 420
    births = np.sort(rng.uniform(0.15 * seconds, stop, n))
    a = rng.uniform(0, 2 * math.pi, n)
    for k, rgb in enumerate(((0.20, 0.45, 0.05), (0.95, 0.95, 0.90))):
        pick = slice(k, None, 2)
        cs.thrown_dust(col, births[pick], np.stack([0.16 * np.cos(a), 0.16 * np.sin(a), np.full(n, g + 0.02)], axis=1)[pick], np.stack([0.8 * np.cos(a), 0.8 * np.sin(a), rng.uniform(0.3, 1.2, n)], axis=1)[pick],
                       rng.uniform(0.0018, 0.0046, n)[pick], fluff._plain(f"bit{k}", rgb, 0.7), 2.4, fps, drag=1.0, life=1.2, floor=-0.02, balls=True)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(min(1.0, t / stop))
        return {"pos": cs.mix((0.92, -0.62, g + 0.16), (0.74, -0.50, g + 0.17), u), "aim": (0.0, 0, g + 0.19), "lens": 35, "focus": (0.12, -0.06, g + 0.2), "fstop": 3.2}

    _end(scene, frames, fps, cam, 0.002)
    return st


def _run(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """A run-up, straight at us, a jump, and a long slide on his tummy."""
    st, _top = _glade(scene, col)
    st["stump"].location = (-0.80, 0.86, float(earth(-0.80, 0.86)) - 0.02)  # out of his way
    pom = fluff.chick(col)
    go, down = 0.52 * seconds, 0.52 * seconds + 0.34
    x1, x2, x3 = 0.05, 0.42, 0.70

    def at(t: float) -> Pose:
        if t < go:
            x = -1.35 + (x1 + 1.35) * (t / go) ** 1.1
            stride = 2 * math.pi * 5.2 * t
            return Pose(x, 0.02 * math.sin(stride / 2), float(earth(x, 0)) + 0.030 * abs(math.sin(stride / 2)), yaw=6 * math.sin(stride / 2), lean=15, roll=13 * math.sin(stride / 2), squash=1 + 0.05 * math.sin(stride), look=(x + 2, -0.1, 0.5), lift=0.5, brow=0.55, beak=0.15,
                        wing_l=0.55 + 0.4 * math.sin(stride), wing_r=0.55 + 0.4 * math.sin(stride))
        if t < down:
            u = (t - go) / (down - go)
            return Pose(x1 + (x2 - x1) * u, 0, float(earth(0.2, 0)) + 4 * 0.13 * u * (1 - u), lean=15 + 50 * u, squash=1.1, look=(2.0, -0.1, 0.4), lift=1.0, beak=0.9, brow=-0.4, wing_l=1.15, wing_r=1.15)
        u = min(1.0, (t - down) / (0.72 * (seconds - down)))
        x = x2 + (x3 - x2) * (1 - (1 - u) ** 2.4)
        return Pose(x, 0, float(earth(0.5, 0)) - 0.055, lean=66 + 8 * math.exp(-6 * (t - down)) * math.sin(24 * (t - down)), squash=0.92, look=(x + 1.0, -0.12, 0.13), lift=0.8, brow=-0.7, lid=0.12, beak=0.1, wing_l=1.0 - 0.1 * u, wing_r=1.0 - 0.2 * u, feet=0.7)

    pom.act(scene, frames, fps, at, blinks=(down + 0.62, down + 0.80))
    _burst(col, fps, Vector((x2 + 0.12, 0, 0.02)), down, 200, power=0.9)
    _burst(col, fps, Vector((x2 + 0.26, 0, 0.02)), down + 0.14, 110, seed=8, power=0.7)

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth((t - go) / (0.5 * seconds))
        return {"pos": cs.mix((1.62, -0.24, 0.17), (1.58, -0.20, 0.135), u), "aim": cs.mix((0.0, 0.0, 0.20), (0.75, 0.0, 0.135), u), "lens": 35, "focus": (at(t).x + 0.14, 0, 0.18), "fstop": 3.2}

    _end(scene, frames, fps, cam)
    return st


def _leaf_mesh(col: bpy.types.Collection, long: float = 0.34, wide: float = 0.27) -> bpy.types.Object:
    mat = fluff._plain("big_leaf", (0.16, 0.46, 0.05), 0.5, 0.2, emit=0.06)
    rib = fluff._plain("leaf_rib", (0.42, 0.68, 0.16), 0.6)
    n, m = 26, 12
    v, f, index = [], [], []
    for i in range(n + 1):
        u = i / n
        half = wide / 2 * math.sin(math.pi * u ** 0.80) ** 0.75 * (1.06 if u < 0.9 else 1.0)
        for j in range(m + 1):
            s = 2 * j / m - 1
            v.append((long * (u - 0.45), half * s, 0.055 - 0.16 * (u - 0.45) ** 2 - 0.42 * (half * s) ** 2 / 0.13 + 0.004 * math.cos(9 * math.pi * (u - 0.25 * abs(s)))))
    for i in range(n):
        for j in range(m):
            f.append((i * (m + 1) + j, (i + 1) * (m + 1) + j, (i + 1) * (m + 1) + j + 1, i * (m + 1) + j + 1))
            index.append(1 if j in (m // 2 - 1, m // 2) and i % 1 == 0 and abs(2 * (j + 0.5) / m - 1) < 0.10 else 0)
    mesh = bpy.data.meshes.new("big_leaf")
    mesh.from_pydata(v, [], f)
    mesh.materials.append(mat)
    mesh.materials.append(rib)
    mesh.polygons.foreach_set("material_index", index)
    mesh.polygons.foreach_set("use_smooth", [True] * len(f))
    o = bpy.data.objects.new("big_leaf", mesh)
    thick = o.modifiers.new("thick", "SOLIDIFY")
    thick.thickness = 0.0022
    col.objects.link(o)
    return o


def _leaf(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Under a big leaf, like a parachute. He drops like a stone; the leaf comes down much later, on his head."""
    st, top = _glade(scene, col)
    pom, leaf = fluff.chick(col), _leaf_mesh(col)
    go = 0.24 * seconds
    x0 = STUMP[0] + OFF
    land = go + 0.42
    rest = 0.84 * seconds

    def at(t: float) -> Pose:
        x, z, u = _leap(t, go, top, reach=0.42)
        landed = t - land
        return Pose(x, 0, z - (0.02 if landed > 0 else 0), yaw=-18, lean=keys(((0, -5), (go, 4), (land, -8)), t), squash=(1.12 if 0 < u < 1 else 1.0) - (0.42 * math.exp(-6 * landed) * math.cos(16 * landed) if landed > 0 else 0) - (0.10 * math.exp(-7 * (t - rest)) if t > rest else 0),
                    look=tuple(fall(t)) if t > land + 0.25 else (x + 1, -0.4, z + 0.5), lift=0.9 - (0.5 if t > rest else 0), brow=keys(((0, 0.0), (go, -0.3), (land, -0.9), (rest, -0.2)), t), beak=0.8 if 0 < u < 1 else 0.15, smile=0.5 * (t < go), lid=0.35 * (t > rest + 0.06),
                    wing_l=keys(((0, 1.25), (go + 0.1, 1.3), (land, 0.2)), t), wing_r=keys(((0, 1.25), (go + 0.1, 1.3), (land, 0.2)), t), feet=1.0 if landed < 0 else 0.7)

    def fall(t: float) -> Vector:
        if t < go + 0.05:
            return Vector((x0 + 0.02, 0, top + 0.375 + 0.004 * math.sin(6 * t)))
        x, z, _u = _leap(land, go, top, reach=0.42)
        a = Vector((x0 + 0.05, 0, top + 0.385))
        head = Vector((x + 0.012, 0, z + 0.340))
        k = cs.sine_ease(min(1.0, (t - go - 0.05) / (rest - go - 0.05)))
        p = a + (head - a) * k + Vector((0, 0.17 * math.sin(3 * 2 * math.pi * k) * (1 - k), 0.06 * math.sin(math.pi * k)))
        return p

    pom.act(scene, frames, fps, at, blinks=(land + 0.30, land + 0.55))
    for fr in range(1, frames + 1):
        t = (fr - 1) / fps
        k = min(1.0, max(0.0, (t - go - 0.05) / (rest - go - 0.05)))
        leaf.location = fall(t)
        leaf.rotation_euler = (math.radians(-34 * math.cos(3 * 2 * math.pi * k) * (1 - k) * (0 < k < 1)), math.radians(6 * math.sin(5 * t)), math.radians(-18 + 50 * k * (1 - k)))
        leaf.keyframe_insert("location", frame=fr)
        leaf.keyframe_insert("rotation_euler", frame=fr)
    _burst(col, fps, Vector((x0 + 0.42, 0, 0.02)), land, 70)

    def cam(t: float) -> dict[str, Any]:
        u = cs.smooth((t - go) / (0.9 * (seconds - go)))
        return {"pos": cs.mix((x0 + 1.15, -1.40, 0.36), (x0 + 1.10, -1.05, 0.30), u), "aim": cs.mix((x0 + 0.13, 0, 0.36), (x0 + 0.38, 0, 0.24), u), "lens": 33, "focus": (x0 + 0.35, 0, 0.25), "fstop": 3.5}

    _end(scene, frames, fps, cam)
    return st


def _again(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The sun goes down. He jumps, and falls, and climbs back up, four times over, each time a different way."""
    st, top = _glade(scene, col, "sunset")
    pom, bee = fluff.chick(col), fluff.bee(col, 16000)
    tries = 4
    each = seconds / tries
    x0 = STUMP[0] + OFF
    _clearing(col, (x0 + 0.62, -1.50), (x0 + 0.40, 0))
    sun = st["sun"]
    styles = ((62, 0.0, 1.2), (12, 0.0, 0.15), (30, 360.0, 0.9), (-46, 0.0, 1.3))  # face first; feet first; a somersault; on his back

    def at(t: float) -> Pose:
        i = min(tries - 1, int(t / each))
        k = t - i * each
        lean, turn, wings = styles[i]
        go = 0.16 * each
        x, z, u = _leap(k, go, top, reach=0.40 + 0.03 * i, air=0.36)
        landed = k - go - 0.36
        return Pose(x, 0.02 * (i % 2), z - (0.045 if landed > 0 and abs(lean) > 40 else 0), yaw=-6 + 6 * i, lean=lean * u, flip=turn * cs.smooth(u), squash=(1.10 if 0 < u < 1 else 1 - 0.22 * (u == 0) * cs.smooth(k / go)) - (0.36 * math.exp(-8 * landed) * math.cos(18 * landed) if landed > 0 else 0),
                    look=(x + 1.0, -0.5, 0.4), lift=1.0, brow=keys(((0, 0.5), (go, 0.4), (go + 0.3, -0.8)), k), beak=0.75 if 0 < u < 1 else 0.2, wing_l=wings + 0.3 * math.sin(50 * k) if 0 < u < 1 else 0.3, wing_r=wings - 0.3 * math.sin(50 * k) if 0 < u < 1 else 0.3)

    pom.act(scene, frames, fps, at, blinks=(99.0,))
    bee.act(frames, fps, lambda t: {"pos": (x0 + 0.60 + 0.04 * math.sin(1.3 * t), 0.30, top + 0.40 + 0.02 * math.sin(4 * t)), "yaw": -122, "look": (at(t).x, 0, at(t).z + 0.2)})
    for i in range(tries):
        _burst(col, fps, Vector((x0 + 0.42 + 0.03 * i, 0, 0.02)), i * each + 0.16 * each + 0.35, 60, seed=20 + i, power=0.7)
    for f in range(1, frames + 1):
        u = (f - 1) / frames
        a, h = math.radians(112 + 30 * u), math.radians(24 - 13 * u)
        toward = Vector((math.cos(a) * math.cos(h), math.sin(a) * math.cos(h), math.sin(h)))
        sun.rotation_euler = toward.to_track_quat("Z", "Y").to_euler()
        sun.keyframe_insert("rotation_euler", frame=f)

    def cam(t: float) -> dict[str, Any]:
        u = t / seconds
        return {"pos": (x0 + 0.62, -1.50 + 0.14 * u, 0.25), "aim": (x0 + 0.29, 0, 0.29), "lens": 27, "focus": (x0 + 0.2, 0, 0.3), "fstop": 4.0}

    _low_sun(col, frames, fps, lambda t: Vector((x0 + 0.95, 2.6, 1.50 - 0.75 * t / seconds)), cam, 1.25)
    _end(scene, frames, fps, cam)
    return st


def _once(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """And then he does not come down. Time stands still, the light comes through his wings, and he forgets to fall."""
    st, top = _glade(scene, col, "sunset")
    pom, bee = fluff.chick(col), fluff.bee(col)
    x0 = STUMP[0] + OFF
    lift = 0.20 * seconds

    def spot(t: float) -> Vector:
        k = max(0.0, t - lift)
        rise = cs.smooth(k / (0.45 * seconds))
        return Vector((x0 + 0.30 * k / seconds * 2.2 + (0.10 if k else 0.0) * rise, 0.0, top + 0.34 * rise + 0.012 * math.sin(2.6 * k) * rise))

    def at(t: float) -> Pose:
        p = spot(t)
        k = cs.smooth((t - lift) / 0.35)
        gather = keys(((lift - 0.35, 0), (lift - 0.08, 1), (lift + 0.02, 0)), t)
        wave = math.sin(2 * math.pi * 1.15 * (t - lift))
        return Pose(p.x, p.y, p.z, yaw=-16, lean=16 * k - 6, roll=4 * math.sin(1.6 * t) * k, squash=1 - 0.20 * gather + 0.05 * k, look=(p.x + 1.1, -0.35, p.z + keys(((lift, 0.4), (lift + 0.5, -0.45), (0.62 * seconds, -0.2), (0.75 * seconds, 0.55)), t)), lift=1.0, brow=-0.15 - 0.3 * k,
                    smile=keys(((0.55 * seconds, 0.0), (0.78 * seconds, 1.0)), t), beak=keys(((lift, 0.1), (lift + 0.5, 0.55), (0.6 * seconds, 0.45), (0.8 * seconds, 0.8)), t), wing_l=0.3 + (0.78 + 0.26 * wave) * k, wing_r=0.3 + (0.78 + 0.26 * wave) * k)

    pom.act(scene, frames, fps, at, blinks=(0.52 * seconds,))

    def turn(t: float) -> float:
        """The way from him to the camera, which swings round to his face as he flies."""
        return -74 + 46 * cs.sine_ease(t / seconds)

    def beside(t: float) -> Vector:
        """Bizz comes in from the right once he is up, and stays by his shoulder as the camera sees it."""
        a, near = math.radians(turn(t)), cs.smooth((t - 0.30 * seconds) / (0.28 * seconds))
        side, away = Vector((-math.sin(a), math.cos(a), 0)), Vector((-math.cos(a), -math.sin(a), 0))
        return spot(t) + side * (0.80 - 0.525 * near + 0.02 * math.sin(1.7 * t)) + away * 0.06 + Vector((0, 0, 0.36 + 0.03 * math.sin(2.1 * t)))

    bee.act(frames, fps, lambda t: {"pos": tuple(beside(t)), "yaw": turn(t) - 35, "pitch": 6 * math.sin(3 * t), "roll": 10 * math.sin(2.2 * t), "look": tuple(spot(t) + Vector((0.1, 0, 0.2)))})
    _seeds(col, fps, seconds, Vector((x0 + 0.35, -0.05, 0.55)), 420, rise=0.07, gold=True)
    _sparkle(col, fps, seconds, lambda t: spot(t) + Vector((-0.10, 0.12 * math.sin(9 * t), 0.02)) if t > lift else Vector((0, 0, -5)), 60, spread=0.05, life=1.4, rgb=(1.0, 0.45, 0.09))

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        a = math.radians(turn(t))
        p = spot(t)
        d = 1.18 - 0.10 * u
        return {"pos": (p.x + d * math.cos(a), d * math.sin(a), 0.16 + 0.20 * u), "aim": (p.x + 0.02, 0, p.z + 0.185), "lens": 34, "focus": (p.x + 0.08, -0.06, p.z + 0.2), "fstop": 2.4}

    for k in range(5):  # the camera swings: clear the whole way it looks, or bits of a tree hang in the light
        now = cam(seconds * k / 4)
        _clearing(col, now["pos"], now["aim"], reach=9.0, half=24.0)

    def low(t: float) -> Vector:
        """Straight behind him, so that his edges burn; it comes out from behind his shoulder as he rises."""
        eye, p = Vector(cam(t)["pos"]), spot(t) + Vector((0, 0, 0.20))
        away = (p - eye).normalized()
        side = away.cross(Vector((0, 0, 1))).normalized()
        return p + away * 1.7 + side * 0.42 + Vector((0, 0, 0.34))

    _low_sun(col, frames, fps, low, cam)
    _end(scene, frames, fps, cam)
    return st


def _second(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """Tipped over backwards in the flowers with his feet in the air, laughing. Bizz comes down onto his head."""
    st, _top = _glade(scene, col, "sunset")
    pom, bee = fluff.chick(col), fluff.bee(col)
    g = float(earth(0, 0))
    down = 0.34 * seconds

    def at(t: float) -> Pose:
        laugh = abs(math.sin(2 * math.pi * 2.6 * t)) * (0.55 + 0.45 * math.sin(1.3 * t))
        return Pose(0.0, 0, g - 0.050 + 0.006 * laugh, yaw=-72, flip=-40 - 4 * laugh, roll=5 * math.sin(3 * t), squash=0.97 + 0.035 * laugh, look=(0.40, -1.0, g + 0.62), lift=0.8, smile=1.0, lid=0.22 + 0.35 * laugh, legs=0.028, kick=20 * math.sin(2 * math.pi * 2.6 * t), beak=0.45 + 0.4 * laugh, wing_l=0.75 + 0.2 * laugh, wing_r=0.80 + 0.2 * laugh)

    pom.act(scene, frames, fps, at, blinks=(99.0,))

    def spot(t: float) -> Vector:
        k = cs.smooth(t / down)
        shake = 0.008 * abs(math.sin(2 * math.pi * 2.6 * t)) * k
        return Vector((0.0 + 0.20 * (1 - k), 0.035 - 0.06 * (1 - k), g + 0.392 + 0.30 * (1 - k) + shake + 0.004 * math.sin(5 * t)))

    bee.act(frames, fps, lambda t: {"pos": tuple(spot(t)), "yaw": keys(((0, -100), (down, -62)), t), "pitch": -4, "roll": 7 * math.sin(4 * t), "look": (0.45, -0.95, g + 0.42) if t > 0.6 * seconds else (0, 0, g + 0.2)})
    _burst(col, fps, Vector((0, 0, 0.03)), -0.12, 80, seed=31, power=0.9)
    _seeds(col, fps, seconds, Vector((0, 0, 0.4)), 140, gold=True)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.42, -1.02, g + 0.50), (0.32, -0.80, g + 0.46), u), "aim": (0.0, -0.02, g + 0.235), "lens": 36, "focus": (0.02, -0.12, g + 0.22), "fstop": 4.0}

    _end(scene, frames, fps, cam)
    return st


def _tomorrow(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """He sits up, grass on his head, and looks at us: he has a plan."""
    st, _top = _glade(scene, col, "sunset")
    pom = fluff.chick(col)
    g = float(earth(0, 0))
    say = 0.48 * seconds
    pom.act(scene, frames, fps, lambda t: Pose(0, 0, g + hop(t, say, 0.20, 0.035)[0], yaw=-26, lean=keys(((0, 8), (say, 2), (say + 0.3, -7)), t), roll=3 * math.sin(2 * t), squash=hop(t, say, 0.20, 0.035)[1], look=(1.1, -0.72, g + 0.26), lift=1.0, brow=keys(((0, -0.2), (say, 0.45)), t), smile=0.8, beak=0.3,
                                               wing_l=keys(((say - 0.1, 0), (say + 0.15, 1.0), (seconds, 0.8)), t), wing_r=keys(((say - 0.1, 0), (say + 0.15, 1.0), (seconds, 0.8)), t)), blinks=(0.30 * seconds,))
    _seeds(col, fps, seconds, Vector((0.1, 0, 0.35)), 120, gold=True)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((0.80, -0.50, g + 0.22), (0.62, -0.38, g + 0.22), u), "aim": (0.02, 0, g + 0.205), "lens": 38, "focus": (0.13, -0.07, g + 0.21), "fstop": 2.8}

    _end(scene, frames, fps, cam)
    return st


def _last(scene: bpy.types.Scene, col: bpy.types.Collection, seconds: float, fps: float, frames: int) -> dict[str, Any]:
    """The two of them on the stump, from behind, and the last of the sun."""
    st, top = _glade(scene, col, "sunset")
    pom, bee = fluff.chick(col), fluff.bee(col)
    x0 = STUMP[0] + 0.04
    lean = 0.42 * seconds
    pom.act(scene, frames, fps, lambda t: Pose(x0, 0.03, top - 0.022, yaw=142, lean=2, roll=keys(((lean, 0), (lean + 0.7, -9)), t) + 1.2 * math.sin(1.6 * t), squash=0.96 + 0.014 * math.sin(3 * t), look=(-3, 2.6, 1.1), feet=0.8, wing_r=keys(((lean, 0.0), (lean + 0.6, 0.0)), t)))
    bee.act(frames, fps, lambda t: {"pos": (x0 + 0.105, 0.185 - 0.022 * cs.smooth((t - lean) / 0.7), top + 0.045), "yaw": 140, "roll": 4 * math.sin(1.5 * t), "look": (-3, 2.6, 0.9), "rest": True})
    _seeds(col, fps, seconds, Vector((-0.9, 0.5, 0.6)), 260, gold=True)

    def cam(t: float) -> dict[str, Any]:
        u = cs.sine_ease(t / seconds)
        return {"pos": cs.mix((x0 + 0.86, -0.62, top + 0.20), (x0 + 1.30, -0.92, top + 0.36), u), "aim": cs.mix((x0, 0.08, top + 0.17), (x0 - 0.1, 0.12, top + 0.24), u), "lens": 34, "focus": (x0 + 0.05, 0, top + 0.15), "fstop": 2.8}

    _low_sun(col, frames, fps, lambda t: Vector((x0 - 2.35, 2.35, top + 0.95 - 0.22 * t / seconds)), cam, 1.35)
    _end(scene, frames, fps, cam)
    return st


VIEWS: dict[str, Callable[..., dict[str, Any]]] = {
    "proud": _proud, "flop": _flop, "upside": _upside, "bizz": _bizz, "secret": _secret, "flap": _flap, "run": _run, "leaf": _leaf, "again": _again, "once": _once, "second": _second, "tomorrow": _tomorrow, "last": _last,
}


def _build(scene: bpy.types.Scene, spec: dict[str, Any], fps: float, frames: int) -> dict[str, Any]:
    view = str(spec["view"])
    if view not in VIEWS:
        raise ValueError(f"unknown flying story view {view!r}: {sorted(VIEWS)}")
    fluff.SPEECH.clear()
    fluff.SPEECH.update(spec.get("speech") or {})
    out = VIEWS[view](scene, cs.collection(scene, "flystory"), frames / fps, fps, frames)
    scene.view_settings.view_transform, scene.view_settings.look = "Khronos PBR Neutral", "None"
    return {"samples": 24, "own_camera": True, "raytrace": False, "exposure": out["exposure"]}


BUILDERS = {"flystory": _build}


def views() -> list[str]:
    return sorted(VIEWS)
