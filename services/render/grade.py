"""The finish a film gets after its shots are joined."""

from __future__ import annotations

from typing import Any


def look_filter(look: dict[str, Any] | None, w: int, h: int) -> str:
    """Glow around whatever is bright, a colour cast and a darker edge, as an ffmpeg filter. Each film names its own, so they do not all look alike."""
    g = {"glow": 0.0, "gamma": 1.12, "contrast": 1.0, "saturation": 1.0, "shadows": [0.0, 0.0, 0.0], "lights": [0.0, 0.0, 0.0], "vignette": 0.0, **(look or {})}
    rs, gs, bs = g["shadows"]
    rh, gh, bh = g["lights"]
    parts = [f"scale={w}:{h}:flags=lanczos"]
    if g["glow"]:
        parts.append(f"format=gbrp,split[a][b];[b]curves=all='0/0 0.62/0 1/1',gblur=sigma={h / 58:.1f}[c];[a][c]blend=all_mode=screen:all_opacity={g['glow']}")
    parts.append(f"eq=gamma={g['gamma']}:contrast={g['contrast']}:saturation={g['saturation']}")
    if any(g["shadows"]) or any(g["lights"]):
        parts.append(f"colorbalance=rs={rs}:gs={gs}:bs={bs}:rh={rh}:gh={gh}:bh={bh}")
    if g["vignette"]:
        parts.append(f"vignette=angle={g['vignette']}")
    return ",".join([*parts, "unsharp=5:5:0.3", "format=yuv420p"])
