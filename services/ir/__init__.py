"""AnimationIR — models, canonical hashing, JSON-Patch and the MVP Storyboard bridge."""

from services.ir.hashing import canonical_json, ir_hash, shot_hash, shot_hashes
from services.ir.models import AnimationIR
from services.ir.patching import PatchError, apply_patch, dirty_shots, make_patch

__all__ = [
    "AnimationIR", "PatchError", "apply_patch", "canonical_json", "dirty_shots", "ir_hash", "make_patch",
    "shot_hash", "shot_hashes",
]
