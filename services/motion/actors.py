"""The animator's view of a shot (pure Python): its actors, built exactly as the Blender job builds them.

Used by forge-motion (foot QC), the previs compiler and the collision analysis, so all of them measure the very
motion track the renderer bakes (``forge_blender_runtime.footlock.track``).
"""

from __future__ import annotations

from typing import Any

from forge_blender_runtime import motion
from forge_blender_runtime.cast import make_actor


def shot_actors(spec: dict[str, Any], *, duration: float | None = None) -> list[motion.Actor]:
    """One ``motion.Actor`` per actor of a 3D shot spec. *duration* defaults to the spec's length; pass
    ``frames / fps`` to match a render rounded to whole frames."""
    length = float(spec["duration_s"]) if duration is None else duration
    return [make_actor(spec, a, duration=length) for a in spec.get("actors", [])]
