"""Kit characters, the plan (pure Python): a locked identity -> which CC0 kit parts to load and how to dress them.

MVP 2 replaces the toy humanoid (primitives on a 16-joint skeleton) with Quaternius' free kit: the Universal Base
Characters (two bodies, six hairstyles, beard, brows, eyes), the Modular Character Outfits - Fantasy (peasant and
ranger) and the Universal Animation Library, all CC0 and all on one 65-bone UE-style skeleton with fingers.

Only the free Standard tiers are used, so variety comes from what we control: which outfit and hair, colour (outfit
tinted towards the character's primary colour, hair and skin tone), accessories we add (chef hat, apron, glasses ...),
and the body plan (stature, a child's larger head, a heavier or slimmer torso). ``kit.build_kit_character`` executes
the plan inside Blender; this module decides it, so the choices are testable without Blender.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

UBC = Path("quaternius") / "universal-base-characters" / "Universal Base Characters[Standard]"
OUTFITS = Path("quaternius") / "modular-outfits-fantasy" / "Modular Character Outfits - Fantasy[Standard]" / "Exports" \
    / "glTF (Godot-Unreal)" / "Outfits"
BODIES = {"male": UBC / "Base Characters" / "Godot - UE" / "Superhero_Male_FullBody.gltf",
          "female": UBC / "Base Characters" / "Godot - UE" / "Superhero_Female_FullBody.gltf"}
HAIR_DIR = UBC / "Hairstyles" / "Rigged to Head Bone" / "glTF (Godot -Unreal)"
CLIPS = Path("quaternius") / "universal-animation-library-v3" / "Universal Animation Library[Standard]" \
    / "Unreal-Godot" / "UAL1_Standard.glb"

HAIR = {  # (gender, age) -> hairstyles in order of preference; identity.hair_style picks among them
    ("male", "child"): ["Hair_SimpleParted", "Hair_Buzzed"],
    ("male", "teen"): ["Hair_SimpleParted", "Hair_Buzzed"],
    ("male", "adult"): ["Hair_SimpleParted", "Hair_Buzzed"],
    ("male", "elder"): ["Hair_Buzzed", "Hair_SimpleParted"],
    ("female", "child"): ["Hair_Long", "Hair_Buns"],
    ("female", "teen"): ["Hair_Long", "Hair_BuzzedFemale", "Hair_Buns"],
    ("female", "adult"): ["Hair_Long", "Hair_Buns", "Hair_BuzzedFemale"],
    ("female", "elder"): ["Hair_Buns"],  # a grandmother's bun reads at once; short hair read as a young woman
}
BROWS = {"male": "Eyebrows_Regular", "female": "Eyebrows_Female"}

# Overall height relative to the kit body (1.83 m superhero): an average adult man ~1.76 m.
STATURE = {"child": 0.62, "teen": 0.86, "adult": 0.96, "elder": 0.93}
FEMALE = 0.95
HEAD_GAIN = {"child": 1.28, "teen": 1.08, "adult": 1.0, "elder": 1.0}  # a child reads as a child by head size
BUILD_TORSO = {"slim": 0.92, "average": 1.0, "heavy": 1.18}  # torso girth (pose-bone scale on pelvis / spine)

OUTFIT_WORDS = {"ranger": ("hood", "cloak", "ranger", "hunter", "adventurer", "archer", "explorer", "traveller")}
OUTFIT_TINT = 0.55   # how far the outfit texture is pulled towards the character's primary colour
SKIN_REF = (0.80, 0.58, 0.47)  # mid skin of the kit textures (sRGB); a character's skin tone is applied as a ratio

# Accessories we build ourselves (the kit has none of these); everything else is ignored with a warning.
OWN_ACCESSORIES = ("chef hat", "apron", "glasses", "hat", "cap", "scarf", "crown", "headphones", "backpack", "badge",
                   "tie", "bow")


@dataclass
class KitPlan:
    body: Path
    outfit: Path | None
    hair: list[Path]
    gender: str
    hair_color: str
    skin: str
    primary: str
    secondary: str
    scale: float
    head_gain: float
    torso: float
    hide: list[str] = field(default_factory=list)       # outfit meshes left out (a ranger without the hood)
    accessories: list[str] = field(default_factory=list)  # ours, to build on the kit skeleton
    unmapped: list[str] = field(default_factory=list)


def _wants(acc: list[str], words: tuple[str, ...]) -> bool:
    return any(w in a for a in acc for w in words)


def plan_kit(ident: dict[str, Any], description: str = "") -> KitPlan:
    """Decide the kit parts for a locked identity (``services.render.characters.Identity`` as a dict)."""
    gender = ident.get("gender") if ident.get("gender") in ("male", "female") else "male"
    age = ident.get("age") if ident.get("age") in STATURE else "adult"
    acc = [str(a).lower() for a in ident.get("accessories", [])]
    styles = HAIR[(gender, age)]
    hair = [HAIR_DIR / f"{styles[int(ident.get('hair_style', 0)) % len(styles)]}.gltf",
            HAIR_DIR / f"{BROWS[gender]}.gltf"]
    if gender == "male" and _wants(acc, ("beard", "moustache", "mustache")):
        hair.append(HAIR_DIR / "Hair_Beard.gltf")
    text = " ".join(acc) + " " + description.lower()
    ranger = any(w in text for w in OUTFIT_WORDS["ranger"])
    outfit = OUTFITS / f"{gender.capitalize()}_{'Ranger' if ranger else 'Peasant'}.gltf"
    hide = [] if ranger and "hood" in text else ["Head_Hood", "Pauldron"]  # a hood only when the story asks for one
    own = [a for a in acc if any(w in a for w in OWN_ACCESSORIES)]
    unmapped = [a for a in acc if a not in own and not any(w in a for w in ("beard", "moustache", "mustache", "coat",
                                                                           "hood", "cloak"))]
    scale = STATURE[age] * (FEMALE if gender == "female" and age != "child" else 1.0)
    return KitPlan(body=BODIES[gender], outfit=outfit, hair=hair, gender=gender,
                   hair_color=str(ident.get("hair") or "#3B2A20"), skin=str(ident.get("skin") or "#E0AC8A"),
                   primary=str(ident.get("primary") or "#888888"), secondary=str(ident.get("secondary") or "#444444"),
                   scale=round(scale, 3), head_gain=HEAD_GAIN[age],
                   torso=BUILD_TORSO.get(str(ident.get("build", "average")), 1.0), hide=hide, accessories=own,
                   unmapped=unmapped)


def kit_installed(library: Path) -> bool:
    """All the free parts are present (``scripts/fetch_assets.py`` installs them from assets/inbox)."""
    need = [*BODIES.values(), OUTFITS / "Male_Peasant.gltf", HAIR_DIR / "Hair_Long.gltf", CLIPS]
    return all((library / p).is_file() for p in need)


def srgb_to_linear(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)  # type: ignore[return-value]


def skin_ratio(skin_hex: str) -> tuple[float, float, float]:
    """Multiply the kit's skin texture by this to reach the identity's skin tone (linear space, clamped)."""
    want = srgb_to_linear(skin_hex)
    ref = srgb_to_linear("#{:02X}{:02X}{:02X}".format(*(round(c * 255) for c in SKIN_REF)))
    return tuple(min(1.6, max(0.25, w / r)) for w, r in zip(want, ref, strict=True))  # type: ignore[return-value]


__all__ = ["KitPlan", "kit_installed", "plan_kit", "skin_ratio", "srgb_to_linear"]
