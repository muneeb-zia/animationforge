"""JSON-Patch (RFC 6902) editing of AnimationIR, plus dirty-shot planning.

Edits are all-or-nothing: the patch is applied to a *copy*, the result must still be a valid
``AnimationIR``, and only then is it returned. A bad patch from the Director LLM or the UI therefore
can never leave a half-edited document behind.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import jsonpatch
from pydantic import ValidationError as PydanticValidationError

from core.errors import AnimationForgeError
from services.ir.hashing import shot_hashes
from services.ir.models import AnimationIR


class PatchError(AnimationForgeError):
    """The patch is malformed, does not apply, or would produce an invalid AnimationIR."""


# The schema version is not editable content: changing it would silently re-interpret every field.
_PROTECTED = ("/ir_version",)


def _touches_protected(ops: Sequence[Mapping[str, Any]]) -> bool:
    return any(
        str(op.get(key, "")).rstrip("/") in _PROTECTED
        for op in ops for key in ("path", "from")
    )


def apply_patch(ir: AnimationIR, ops: Sequence[Mapping[str, Any]]) -> AnimationIR:
    """Return a new validated IR with *ops* applied; *ir* itself is never modified."""
    ops = [dict(op) for op in ops]
    if _touches_protected(ops):
        raise PatchError("ir_version cannot be changed by a patch")
    try:
        patched = jsonpatch.JsonPatch(ops).apply(ir.to_json_dict())  # copies by default
    except (jsonpatch.JsonPatchException, jsonpatch.JsonPointerException, KeyError, IndexError,
            TypeError) as exc:
        raise PatchError(f"patch does not apply: {exc}") from exc
    try:
        return AnimationIR.model_validate(patched)
    except PydanticValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5])
        raise PatchError(f"patch produces an invalid AnimationIR ({problems})") from exc


def make_patch(old: AnimationIR, new: AnimationIR) -> list[dict[str, Any]]:
    """RFC 6902 diff such that ``apply_patch(old, make_patch(old, new)) == new`` (stored in ir_versions)."""
    return list(jsonpatch.make_patch(old.to_json_dict(), new.to_json_dict()))


def dirty_shots(
    old: AnimationIR,
    new: AnimationIR,
    *,
    asset_hashes: Mapping[str, str] | None = None,
    provider_versions: Mapping[str, str] | None = None,
) -> list[str]:
    """Shots of *new* that must be re-rendered: new ids, or whose render hash changed. Timeline order."""
    before = shot_hashes(old, asset_hashes=asset_hashes, provider_versions=provider_versions)
    after = shot_hashes(new, asset_hashes=asset_hashes, provider_versions=provider_versions)
    return [sid for sid, h in after.items() if before.get(sid) != h]
