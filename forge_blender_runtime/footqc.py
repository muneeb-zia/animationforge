"""Foot-sliding QC (architecture §15 Phase 4 acceptance): does a planted foot stay put on the floor?

Evaluates the *same* motion track the renderer bakes (``footlock.track``), frame by frame, and puts the heel and toe of both
shoes into world space. A foot is **planted** in a frame pair when heel *and* toe are within ``CONTACT_HEIGHT``
of the floor in both frames — the whole sole down. Its slide is the horizontal speed of the sole's midpoint,
weighted ``2 - 2^(h/H)`` by the higher of the two points (full weight on the floor, none at ``H``; the weighting
of the foot-skating metric in the motion-synthesis literature), so a foot just touching down does not count
fully while a foot sliding *on* the floor always does.

A foot touching with only its heel or only its toes is *pivoting* — rolling heel-to-toe in a walk, or the whole
stance of a run, which lands on the ball of the foot. Its "pivot slip" is the weighted speed of that edge. Much of
it is geometry, not skating: our shoe is one rigid piece while the source foot bends at the ball, so heel strike
and toe-off brush the floor (measured up to 1.6 m/s in correct walks, 2.5 m/s in correct runs). It therefore has
a loose limit — but it is the only signal that sees a *runner* skate (25 % too fast: 4.2 m/s).

Library motion is foot-locked before it renders (``footlock``), which repairs the drift of blends and of turns
(a body turning about its centre makes the planted foot orbit; the lock pins it — legitimate work, reported as
``lock_correction_p95``). What the lock *cannot* honestly repair is a body travelling faster than its legs step:
the planted foot falls behind until the leg cannot reach it. Those frames (``lock_unreached_frames``) are the
signal that the motion itself is wrong, even though the repaired feet look planted.

The shot passes when the 95th percentile of planted slides is below ``SLIDE_LIMIT``, of pivot slips below
``PIVOT_LIMIT``, no more than ``UNREACHED_MIN`` frames or ``UNREACHED_LIMIT`` of frames (whichever is more)
needed a leg longer than the character's, and no sole sinks deeper than ``PENETRATION_LIMIT``.

Calibration (``tests/integration/test_motion_library.py``, real retargeted clips, 2 marks x 3 shot lengths x 2
seeds): every correct walk-in and run-in passes; the same motion with the body 25 % or 100 % too fast fails, for
walks and runs alike; the Phase-2 procedural walk fails on every count.
"""

from __future__ import annotations

import math
from typing import Any

from forge_blender_runtime import footlock, motion
from forge_blender_runtime import kinematics as k
from forge_blender_runtime.rig import SCALE

CONTACT_HEIGHT = 0.02   # m (H): a sole point this close to the floor counts as touching it
SLIDE_LIMIT = 0.15      # m/s, p95 of planted-foot speed (a relaxed walk moves the body at ~0.8 m/s)
PIVOT_LIMIT = 3.0       # m/s, p95 of heel-only / toe-only contact speed (correct: <= 2.5; run 25 % too fast: 4.2)
PENETRATION_LIMIT = 0.03  # m below the floor
UNREACHED_LIMIT = 0.03    # share of frames whose planted foot was out of the leg's reach ...
UNREACHED_MIN = 3         # ... or this many frames, whichever is more (correct: <= 3; walk 25 % too fast: 13)


def world_contacts(pose: motion.Pose, scale: float = SCALE) -> dict[str, dict[str, k.Vec]]:
    posed = k.Posed(pose.joints, pose.hips_offset)
    return {foot: {name: k.to_world(p, pose.location, pose.yaw, scale) for name, p in pts.items()}
            for foot, pts in posed.contacts().items()}


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    i = min(len(s) - 1, max(0, math.ceil(q * len(s)) - 1))
    return s[i]


def analyze(actor: motion.Actor, *, fps: float = 24.0, duration: float | None = None) -> dict[str, Any]:
    duration = actor.duration if duration is None else duration
    n = max(2, int(round(duration * fps)))
    report: dict[str, Any] = {}  # filled by the foot lock
    track = [world_contacts(p, actor.scale) for p in footlock.track(actor, fps=fps, frames=n, report=report)]
    slides: list[float] = []
    pivots: list[float] = []
    lowest = math.inf
    for a, b in zip(track, track[1:], strict=False):
        for foot in a:
            ha, ta, hb, tb = a[foot]["heel"], a[foot]["toe"], b[foot]["heel"], b[foot]["toe"]
            lowest = min(lowest, ha[2], ta[2], hb[2], tb[2])
            down_a = ha[2] < CONTACT_HEIGHT and ta[2] < CONTACT_HEIGHT
            down_b = hb[2] < CONTACT_HEIGHT and tb[2] < CONTACT_HEIGHT
            if down_a and down_b:
                h = max(0.0, ha[2], ta[2], hb[2], tb[2])
                ma = ((ha[0] + ta[0]) / 2, (ha[1] + ta[1]) / 2)
                mb = ((hb[0] + tb[0]) / 2, (hb[1] + tb[1]) / 2)
                slides.append(math.hypot(mb[0] - ma[0], mb[1] - ma[1]) * fps * (2 - 2 ** (h / CONTACT_HEIGHT)))
                continue
            for pa, pb in ((ha, hb), (ta, tb)):  # rolling over one edge: a pivot, reported only
                if pa[2] < CONTACT_HEIGHT and pb[2] < CONTACT_HEIGHT:
                    h = max(0.0, pa[2], pb[2])
                    pivots.append(math.hypot(pb[0] - pa[0], pb[1] - pa[1]) * fps * (2 - 2 ** (h / CONTACT_HEIGHT)))
    p95 = _percentile(slides, 0.95)
    pivot_p95 = _percentile(pivots, 0.95)
    correction_p95 = _percentile(report.get("corrections", []), 0.95)
    unreached = int(report.get("unreached", 0))
    penetration = max(0.0, -lowest)
    return {
        "frames": n, "contact_samples": len(slides),
        "slide_mean": round(sum(slides) / len(slides), 4) if slides else 0.0,
        "slide_p95": round(p95, 4), "slide_max": round(max(slides), 4) if slides else 0.0,
        "penetration": round(penetration, 4),
        "pivot_samples": len(pivots), "pivot_slip_p95": round(pivot_p95, 4),
        "lock_correction_p95": round(correction_p95, 4), "lock_unreached_frames": unreached,
        "pass": (p95 < SLIDE_LIMIT and pivot_p95 < PIVOT_LIMIT and penetration < PENETRATION_LIMIT
                 and unreached <= max(UNREACHED_MIN, UNREACHED_LIMIT * n)),
        "limits": {"slide_p95": SLIDE_LIMIT, "pivot_slip_p95": PIVOT_LIMIT, "penetration": PENETRATION_LIMIT,
                   "lock_unreached_frames": max(UNREACHED_MIN, round(UNREACHED_LIMIT * n, 1))},
    }
