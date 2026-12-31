"""The finish of a picture: what a Blender shot gets as it is encoded, and what a film gets after its shots are joined.

Saturation is never left to ffmpeg's ``eq``: it rounds both colour channels down, and after two passes every film was a little green."""

from __future__ import annotations

from typing import Any


def saturate(amount: float) -> str:
    """More or less colour, as a matrix on red, green and blue: a grey stays exactly grey."""
    r, g, b = 0.2126, 0.7152, 0.0722
    k = 1.0 - amount
    rows = {"r": (r * k + amount, g * k, b * k), "g": (r * k, g * k + amount, b * k), "b": (r * k, g * k, b * k + amount)}
    return "format=gbrp,colorchannelmixer=" + ":".join(f"{out}{src}={v:.4f}" for out, row in rows.items() for src, v in zip("rgb", row, strict=True))


def _bloom(above: float, radius: float, amount: float) -> str:
    return f"format=gbrp,split[a][b];[b]curves=all='0/0 {above}/0 1/1',gblur=sigma={radius}[g];[a][g]blend=all_mode=screen:all_opacity={amount}"


# what a documentary scene from Blender is encoded with; a film picks one with "grade"
GRADES: dict[str, str] = {
    "documentary": f"{_bloom(0.6, 22, 0.6)},{saturate(1.08)},eq=contrast=1.07,vignette=PI/4.6,noise=alls=4:allf=t,format=yuv420p",  # heavy dark corners and grain
    "soft": f"{_bloom(0.7, 18, 0.35)},{saturate(1.06)},vignette=PI/9,noise=alls=2:allf=t,format=yuv420p",  # bright to the edges: stories, sunny days
}
# the film's last colour step: the standard every phone and YouTube expects of HD, written into the file so nobody has to guess
HD = "scale=out_color_matrix=bt709:out_range=tv:flags=bicubic+accurate_rnd+full_chroma_int,format=yuv420p,setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"


def look_filter(look: dict[str, Any] | None, w: int, h: int) -> str:
    """Glow around whatever is bright, a colour cast and a darker edge, as an ffmpeg filter. Each film names its own, so they do not all look alike.

    ``edges``: the angle of a vignette to take away again, for a film whose shots came out too dark in the corners."""
    g = {"glow": 0.0, "gamma": 1.12, "contrast": 1.0, "saturation": 1.0, "shadows": [0.0, 0.0, 0.0], "lights": [0.0, 0.0, 0.0], "vignette": 0.0, "edges": 0.0, **(look or {})}
    rs, gs, bs = g["shadows"]
    rh, gh, bh = g["lights"]
    parts = [f"scale={w}:{h}:flags=lanczos+accurate_rnd+full_chroma_int,format=gbrp"]
    if g["edges"]:
        parts.append(f"vignette=angle={g['edges']}:mode=backward")
    if g["glow"]:
        parts.append(f"format=gbrp,split[a][b];[b]curves=all='0/0 0.62/0 1/1',gblur=sigma={h / 58:.1f}[c];[a][c]blend=all_mode=screen:all_opacity={g['glow']}")
    parts.append(f"eq=gamma={g['gamma']}:contrast={g['contrast']}")
    if g["saturation"] != 1.0:
        parts.append(saturate(float(g["saturation"])))
    if any(g["shadows"]) or any(g["lights"]):
        parts.append(f"colorbalance=rs={rs}:gs={gs}:bs={bs}:rh={rh}:gh={gh}:bh={bh}")
    if g["vignette"]:
        parts.append(f"vignette=angle={g['vignette']}")
    return ",".join([*parts, HD, "unsharp=5:5:0.3"])
