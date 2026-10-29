"""Rotation maths, forward kinematics and retargeting onto the canonical skeleton (forge_blender_runtime)."""

from __future__ import annotations

import math
import random

import pytest

from forge_blender_runtime import kinematics as k
from forge_blender_runtime import retarget as rt

pytestmark = pytest.mark.unit


def close(a, b, tol=1e-6):
    return all(abs(x - y) < tol for x, y in zip(a, b, strict=True))


def mclose(a, b, tol=1e-6):
    return all(close(r1, r2, tol) for r1, r2 in zip(a, b, strict=True))


# ── rotations ───────────────────────────────────────────


def test_euler_is_rz_ry_rx_like_mathutils():
    e = (30.0, 20.0, 10.0)
    rx = k.axis_angle((1, 0, 0), math.radians(30))
    ry = k.axis_angle((0, 1, 0), math.radians(20))
    rz = k.axis_angle((0, 0, 1), math.radians(10))
    assert mclose(k.euler_to_matrix(e), k.mul(rz, k.mul(ry, rx)))


def test_euler_round_trip_including_large_angles():
    rnd = random.Random(1)
    for _ in range(300):
        e = (rnd.uniform(-179, 179), rnd.uniform(-89, 89), rnd.uniform(-179, 179))
        assert mclose(k.euler_to_matrix(k.matrix_to_euler(k.euler_to_matrix(e))), k.euler_to_matrix(e), 1e-9)


def test_unwrapping_keeps_angles_continuous_across_the_180_degree_seam():
    m = k.euler_to_matrix((0.0, 0.0, 179.0))
    nxt = k.euler_to_matrix((0.0, 0.0, -179.0))  # the same turn continued by 2 degrees
    a = k.matrix_to_euler(m, near=(0.0, 0.0, 178.0))
    b = k.matrix_to_euler(nxt, near=a)
    assert abs(b[2] - 181.0) < 1e-6  # not -179: a baked curve must not swing back through 0


def test_rotation_between_maps_one_direction_onto_another_including_opposites():
    for a, b in [((0, 0, -1), (0, -1, 0)), ((1, 0, 0), (0, 1, 0)), ((0, 0, 1), (0, 0, -1)), ((1, 2, 3), (1, 2, 3))]:
        r = k.rotation_between(a, b)
        assert close(k.apply(r, k.unit(a)), k.unit(b))
        assert abs(k.dot(k.cross(r[0], r[1]), r[2]) - 1) < 1e-9  # a proper rotation, not a mirror


# ── forward kinematics ──────────────────────────────────


def test_the_rest_pose_puts_every_bone_where_the_skeleton_says():
    p = k.Posed({})
    for name, head in k.REST_HEAD.items():
        assert close(p.head[name], head)
    assert abs(p.lowest_contact()) < 1e-9  # soles on the floor


def test_negative_thigh_pitch_swings_the_leg_forward_and_lifts_the_foot():
    p = k.Posed({"thigh.L": (-90.0, 0.0, 0.0)})
    ankle = p.head["foot.L"]
    assert ankle[1] < -0.4 and abs(ankle[2] - k.REST_HEAD["thigh.L"][2]) < 1e-6  # straight out in front (-Y)


def test_hips_offset_moves_the_whole_body():
    p = k.Posed({}, hips_offset=(0.0, 0.0, -0.1))
    assert abs(p.head["head"][2] - (k.REST_HEAD["head"][2] - 0.1)) < 1e-9
    assert abs(p.lowest_contact() + 0.1) < 1e-9


def test_to_world_applies_scale_yaw_and_location():
    w = k.to_world((1.0, 0.0, 0.5), (2.0, 3.0, 0.0), 90.0, 2.0)
    assert close(w, (2.0, 5.0, 1.0))


# ── retargeting ─────────────────────────────────────────

SELF_RIG = {  # our own skeleton described as a "source": retargeting it must change nothing
    "bones": {
        "hips": ("rot", "hips"), "spine": ("rot", "spine"), "neck": ("rot", "neck"), "head": ("rot", "head"),
        **{f"{b}.{s}": ("dir", f"{b}.{s}", f"{child}.{s}")
           for s in "LR" for b, child in (("upper_arm", "forearm"), ("forearm", "hand"), ("thigh", "shin"),
                                          ("shin", "foot"))},
        **{f"{b}.{s}": ("dir", f"{b}.{s}", f"{b}.{s}:tail") for s in "LR" for b in ("hand", "foot")},
    },
    "pelvis": "hips",
    "feet": {"L": ("foot.L", "toe.L", "foot.L:tail"), "R": ("foot.R", "toe.R", "foot.R:tail")},
}


def as_source(p: k.Posed) -> dict:
    out = {b: {"head": p.head[b], "tail": p.point(b, k.REST_TAIL[b]), "R": p.w[b]} for b in k.ORDER}
    for s in "LR":
        out[f"toe.{s}"] = {"head": out[f"foot.{s}"]["tail"], "tail": out[f"foot.{s}"]["tail"], "R": k.IDENTITY}
    return out


def random_pose(rnd: random.Random, twist: bool) -> dict:
    j = {}
    for b in rt.CLIP_JOINTS:
        j[b] = (rnd.uniform(-50, 50), rnd.uniform(-40, 40), rnd.uniform(-60, 60) if twist else 0.0)
    return j


@pytest.mark.parametrize("seed", range(8))
def test_retargeting_a_pose_onto_the_same_skeleton_puts_every_joint_in_the_same_place(seed):
    rnd = random.Random(seed)
    src = k.Posed(random_pose(rnd, twist=True), hips_offset=(0.02, -0.01, -0.05))
    rest = as_source(k.Posed({}))
    joints, _ = rt.retarget_pose(rest, as_source(src), SELF_RIG)
    got = k.Posed(joints, hips_offset=(0.02, -0.01, -0.05))
    for b in k.ORDER:
        assert close(got.head[b], src.head[b], 1e-6), b
        assert close(got.point(b, k.REST_TAIL[b]), src.point(b, k.REST_TAIL[b]), 1e-6), b


def test_a_t_pose_source_puts_our_hanging_arms_out_sideways():
    """Rest poses differ between rigs (Quaternius rests in a T-pose): limbs follow directions, not rotations."""
    rest = as_source(k.Posed({}))
    tpose = as_source(k.Posed({}))
    for s, sign in (("L", 1.0), ("R", -1.0)):
        sh = tpose[f"upper_arm.{s}"]["head"]
        tpose[f"forearm.{s}"]["head"] = k.add(sh, (sign * 0.23, 0.0, 0.0))
        tpose[f"hand.{s}"]["head"] = k.add(sh, (sign * 0.44, 0.0, 0.0))
        tpose[f"hand.{s}"]["tail"] = k.add(sh, (sign * 0.52, 0.0, 0.0))
    joints, _ = rt.retarget_pose(rest, tpose, SELF_RIG)
    p = k.Posed(joints)
    for s, sign in (("L", 1.0), ("R", -1.0)):
        d = k.unit(k.sub(p.head[f"forearm.{s}"], p.head[f"upper_arm.{s}"]))
        assert close(d, (sign, 0.0, 0.0), 1e-6)


def clip_from(poses, fps=24.0, loop=False, travel=False):
    rest = as_source(k.Posed({}))
    return rt.retarget_clip(rest, [as_source(p) for p in poses], SELF_RIG, fps=fps, loop=loop, travel=travel)


def stretched(src: dict, fz: float) -> dict:
    """The same animation on a character *fz* times taller but not wider: other proportions, other angles."""
    def s(v):
        return (v[0], v[1], v[2] * fz)
    return {b: {"head": s(v["head"]), "tail": s(v["tail"]), "R": v["R"]} for b, v in src.items()}


def test_ground_lock_keeps_planted_feet_on_the_floor_and_airborne_feet_in_the_air():
    bent = {f"{b}.{s}": e for s in "LR" for b, e in (("thigh", (-40, 0, 0)), ("shin", (80, 0, 0)),
                                                       ("foot", (-40, 0, 0)))}
    crouch = k.Posed(bent, hips_offset=(0, 0, -k.Posed(bent).lowest_contact()))  # crouching, soles on the floor
    jump = k.Posed({}, hips_offset=(0, 0, 0.3))
    assert abs(crouch.lowest_contact()) < 1e-9
    tall = 1.3  # a lankier source: its knees bend at other angles, so its hips drop by a different amount
    rest = stretched(as_source(k.Posed({})), tall)
    clip = rt.retarget_clip(rest, [stretched(as_source(p), tall) for p in (crouch, jump)], SELF_RIG, fps=24.0,
                            loop=False)
    assert abs(k.Posed(*rt.clip_pose(clip, 0)).lowest_contact()) < 2e-3          # planted: on the floor
    assert abs(k.Posed(*rt.clip_pose(clip, 1)).lowest_contact() - 0.3) < 2e-3    # airborne: same height, rescaled
    joints, _ = rt.clip_pose(clip, 0)
    # without the lock: the source's hip drop rescaled by the hip-height ratio (which undoes the stretch)
    naive = k.Posed(joints, (0.0, 0.0, crouch.head["hips"][2] - k.REST_HEAD["hips"][2]))
    assert abs(naive.lowest_contact()) > 0.01  # only scaling the hips would leave the feet off the floor


def test_a_loop_is_sampled_over_its_true_length_without_the_duplicated_end_key():
    jog = rt.sample_frames(0.0, 22.4, loop=True)  # Quaternius' jog loop is 22.4 frames long
    assert len(jog) == 22 and jog[0] == 0.0 and abs(jog[1] - 22.4 / 22) < 1e-12 and jog[-1] < 22.4
    one_shot = rt.sample_frames(0.0, 20.0, loop=False)
    assert len(one_shot) == 21 and one_shot[-1] == 20.0  # a one-shot keeps its final pose
    assert rt.sample_frames(5.0, 5.0, loop=True) == [5.0]


def test_a_slow_loop_keeps_every_frame():
    """Regression: an idle loop's last frame differs from its first by under half a degree and is still real."""
    poses = [k.Posed({"head": (0, 0, 0.1 * i)}) for i in range(5)]
    assert clip_from(poses, loop=True)["frames"] == 5


def test_clip_rows_follow_the_declared_joint_order():
    clip = clip_from([k.Posed({"neck": (5.0, 0.0, 0.0)})])
    joints, hips = rt.clip_pose(clip, 0)
    assert set(joints) == set(rt.CLIP_JOINTS) and abs(joints["neck"][0] - 5.0) < 0.01
    assert clip["format"] == "animationforge.clip/1" and len(hips) == 3


def test_travel_speed_is_the_backwards_speed_of_a_planted_foot():
    fps = 24.0
    track = []
    for i in range(24):  # left foot planted and sliding back at 0.8 m/s; right foot in the air
        y = -0.3 + 0.8 * i / fps
        track.append({"foot.L": {"heel": (0.1, y + 0.24, 0.0), "toe": (0.1, y, 0.0)},
                      "foot.R": {"heel": (-0.1, 0.0, 0.2), "toe": (-0.1, -0.2, 0.2)}})
    assert abs(rt.travel_speed_of(track, fps, loop=False) - 0.8) < 1e-9
    assert rt.travel_speed_of([{f: {"heel": (0, 0, 0.3), "toe": (0, 0, 0.3)} for f in ("foot.L", "foot.R")}] * 5,
                              fps, loop=False) == 0.0  # never planted: no speed


def test_the_quaternius_mappings_name_every_clip_joint_and_only_real_bones():
    for rig in (rt.QUATERNIUS_UAL1, rt.QUATERNIUS_UAL2):
        assert set(rig["bones"]) == set(rt.CLIP_JOINTS)
        assert rig["pelvis"] in rt.source_bones(rig)
    assert "DEF-thigh.L" in rt.source_bones(rt.QUATERNIUS_UAL1) and "calf_r" in rt.source_bones(rt.QUATERNIUS_UAL2)
    # our rigid foot follows the source's toe *tip*, not its ball (see the module docstring)
    assert rt.QUATERNIUS_UAL1["bones"]["foot.L"] == ("dir", "DEF-foot.L", "DEF-toe.L:tail")
    assert rt.QUATERNIUS_UAL2["bones"]["foot.R"] == ("dir", "foot_r", "ball_leaf_r:tail")
    assert "ball_leaf_l" in rt.source_bones(rt.QUATERNIUS_UAL2)


def test_planted_grounding_puts_the_lowest_foot_on_the_floor_every_frame():
    """Video tracking has no floor: ``ground="plant"`` keeps the motion in place with a foot always down."""
    jump = k.Posed({}, hips_offset=(0, 0, 0.3))
    rest = as_source(k.Posed({}))
    clip = rt.retarget_clip(rest, [as_source(jump)], SELF_RIG, fps=24.0, loop=False, ground="plant")
    assert abs(k.Posed(*rt.clip_pose(clip, 0)).lowest_contact()) < 1e-6


# ── quaternions and the Godot coordinate system (Phase 5 previs) ──


def quat_apply(q, v):
    """Rotate *v* by the unit quaternion (x, y, z, w) — independent of the code under test."""
    x, y, z, w = q
    t = k.scale(k.cross((x, y, z), v), 2.0)
    return k.add(k.add(v, k.scale(t, w)), k.cross((x, y, z), t))


def test_matrix_to_quaternion_rotates_vectors_like_the_matrix():
    rnd = random.Random(5)
    for _ in range(200):
        m = k.euler_to_matrix((rnd.uniform(-179, 179), rnd.uniform(-89, 89), rnd.uniform(-179, 179)))
        q = k.matrix_to_quaternion(m)
        assert abs(sum(c * c for c in q) - 1) < 1e-9
        v = (rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-1, 1))
        assert close(quat_apply(q, v), k.apply(m, v), 1e-9)


def test_matrix_to_quaternion_handles_the_half_turn_branches():
    for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
        q = k.matrix_to_quaternion(k.axis_angle(axis, math.pi))
        assert close(quat_apply(q, (1.0, 2.0, 3.0)), k.apply(k.axis_angle(axis, math.pi), (1.0, 2.0, 3.0)), 1e-9)
    assert k.matrix_to_quaternion(k.IDENTITY) == (0.0, 0.0, 0.0, 1.0)


def test_godot_axes_are_a_proper_rotation_and_put_the_camera_side_where_godot_looks():
    det = (k.GODOT_FROM_OURS[0][0] * (k.GODOT_FROM_OURS[1][1] * k.GODOT_FROM_OURS[2][2]
                                      - k.GODOT_FROM_OURS[1][2] * k.GODOT_FROM_OURS[2][1])
           - k.GODOT_FROM_OURS[0][1] * (k.GODOT_FROM_OURS[1][0] * k.GODOT_FROM_OURS[2][2]
                                        - k.GODOT_FROM_OURS[1][2] * k.GODOT_FROM_OURS[2][0])
           + k.GODOT_FROM_OURS[0][2] * (k.GODOT_FROM_OURS[1][0] * k.GODOT_FROM_OURS[2][1]
                                        - k.GODOT_FROM_OURS[1][1] * k.GODOT_FROM_OURS[2][0]))
    assert det == 1  # not a mirror: characters keep their handedness (a mirrored previs would swap L and R)
    assert k.to_godot((0.0, 0.0, 1.0)) == (0.0, 1.0, 0.0)    # up stays up
    assert k.to_godot((0.0, -1.0, 0.0)) == (0.0, 0.0, 1.0)   # our character faces -Y: towards Godot's +Z
    assert k.to_godot((1.0, 0.0, 0.0)) == (1.0, 0.0, 0.0)    # a character's left (+X) stays +X


def test_a_rotation_converted_to_godot_rotates_converted_vectors_the_same_way():
    rnd = random.Random(9)
    for _ in range(100):
        m = k.euler_to_matrix((rnd.uniform(-179, 179), rnd.uniform(-89, 89), rnd.uniform(-179, 179)))
        v = (rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-1, 1))
        assert close(quat_apply(k.to_godot_quaternion(m), k.to_godot(v)), k.to_godot(k.apply(m, v)), 1e-9)
