"""AnimationForge Orchestrator — provider policy and gate definitions.

Provider *selection* is dynamic (scored registry + fallback chain in the router).
This table documents the intended primary/fallback per capability for the free
MVP, and is used by the UI/diagnostics; the registry scores decide at runtime.
"""

from __future__ import annotations

from typing import Any

# gate key -> (human label, stage that produced the artifact under review)
GATES: dict[str, dict[str, str]] = {
    "story": {"label": "Storyboard", "after": "STORY_DRAFTED"},
    "characters": {"label": "Characters", "after": "CHARACTERS_GENERATED"},
    "scenes": {"label": "Scenes", "after": "SCENES_GENERATED"},
    "takes": {"label": "Takes", "after": "SHOTS_PLANNED"},  # documentary: a shot with no take that passed its checks
    "preview": {"label": "Preview cut", "after": "PREVIEWS_RENDERED"},
}

# Where to rewind when a gate is rejected / regenerated. A line may name its own (services/orchestrator/lines.py).
REWIND_TO: dict[str, str] = {
    "story": "BRIEF_VALIDATED",
    "characters": "STORY_APPROVED",
    "scenes": "CHARACTERS_APPROVED",
    "takes": "SCENES_APPROVED",
    "preview": "SCENES_APPROVED",
}

CAPABILITY_POLICY: dict[str, dict[str, Any]] = {
    "story.generate": {"primary": "claude", "fallback": "ollama",
                       "reason": "Claude when opted in (CLAUDE_ENABLED, paid per story); else the free local Ollama "
                                 "model; the deterministic template if neither is available"},
    "character.concept_sheet": {"primary": "procedural2d", "fallback": "comfyui",
                                "reason": "Instant, perfectly consistent concepts"},
    "scene.concept": {"primary": "procedural2d", "fallback": "comfyui", "reason": "Fast iteration"},
    "render.timeline": {"primary": "procedural2d", "fallback": "blender",
                        "reason": "Works with zero install; Blender for 3D quality"},
    "voice.synthesize": {"primary": "local_audio", "fallback": None, "reason": "Free and local"},
    "music.generate": {"primary": "local_audio", "fallback": None, "reason": "Royalty-free, offline"},
    "video.mux": {"primary": "ffmpeg", "fallback": None, "reason": "Reliable, scriptable assembly"},
}


def get_policy(capability: str) -> dict[str, Any] | None:
    """Return the policy entry for *capability*, or ``None``."""
    return CAPABILITY_POLICY.get(capability)
