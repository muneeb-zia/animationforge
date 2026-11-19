"""Prompt composition for Stable Diffusion 1.5.

SD 1.5 responds to tag-like prompts and ignores long sentences, and it draws better full-body characters when the
framing is spelled out. The pipeline passes a plain *subject* ("a friendly robot barista wearing an apron"); this
module adds framing, the style words for the chosen look, and the negative prompt, so every caller gets the same
quality floor and the wording lives in one tested place.
"""

from __future__ import annotations

from typing import Literal

from forge_servers.common.errors import invalid

Kind = Literal["character", "texture", "background", "turnaround"]

STYLES = {
    "pixar_like": "3D animated movie character, Pixar style, soft studio lighting, smooth shading, expressive face",
    "toon": "cel-shaded cartoon character, bold clean outlines, flat colors, anime style",
    "clay": "claymation character, plasticine, handmade, soft studio lighting",
    "storybook2d": "flat 2D storybook illustration, soft watercolor, simple shapes, gentle colors",
}
DEFAULT_STYLE = "pixar_like"
MAX_SUBJECT = 600

_FRAMING = {
    "character": ("(solo:1.3), (single character:1.2), character concept art, full body, standing, front view, centered, "
                  "plain light grey background"),
    "turnaround": "character sheet, turnaround, front view, side view, back view, full body, white background",
    "texture": "seamless tileable texture, flat top-down view, even lighting, highly detailed, no perspective",
    "background": "wide establishing shot, matte painting, detailed environment, no people",
}
_NEGATIVE_BASE = "blurry, low quality, deformed, bad anatomy, extra limbs, text, watermark, signature"
_NEGATIVE = {
    "character": ("(two people:1.4), (multiple characters:1.4), group, duo, crowd, cropped, cut off, background scenery, "
                  "colorful background, gradient background, frame"),
    "turnaround": "cropped, cut off, scenery",
    "texture": "border, frame, vignette, object, character, perspective, shadow",
    "background": "people, characters, person, face, text, frame",
}


PLATE_MAX = 1200
_PLATE_LOOK = ("Cinematic 35mm film still, photorealistic, moody natural light, deep shadows, rich texture and fine detail, shallow haze, anamorphic look, ")


def plate(subject: str, era: str = "", people: bool = False) -> str:
    """A documentary plate's whole prompt. Z-Image Turbo takes sentences and has no negative prompt, so what must stay out is said here."""
    subject = " ".join(subject.split())
    if not subject:
        raise invalid("prompt must not be empty")
    if len(subject) > PLATE_MAX:
        raise invalid(f"prompt is {len(subject)} characters; the limit is {PLATE_MAX}")
    period = f"{era} period accurate, nothing modern, " if era else ""
    crowd = "" if people else "no people, "
    return f"{_PLATE_LOOK}{period}{crowd}no text, no watermark. {subject}"


def compose(kind: Kind, subject: str, style: str = DEFAULT_STYLE) -> tuple[str, str]:
    """(positive prompt, negative prompt) for *subject* in *style*."""
    subject = " ".join(subject.split())
    if not subject:
        raise invalid("prompt must not be empty")
    if len(subject) > MAX_SUBJECT:
        raise invalid(f"prompt is {len(subject)} characters; the limit is {MAX_SUBJECT} (SD 1.5 ignores the rest anyway)")
    look = STYLES.get(style, STYLES[DEFAULT_STYLE]) if kind != "texture" else ""
    positive = ", ".join(p for p in (subject, _FRAMING[kind], look) if p)
    return positive, f"{_NEGATIVE_BASE}, {_NEGATIVE[kind]}"
