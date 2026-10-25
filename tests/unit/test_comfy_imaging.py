"""forge-comfy image post-processing: palette extraction (drives the 3D colours), seamless tiling, review sheets."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from forge_servers.comfy import imaging

pytestmark = pytest.mark.unit


def hex_dist(a: str, b: str) -> float:
    ra, rb = imaging.hex_rgb(a), imaging.hex_rgb(b)
    return float(np.linalg.norm(np.array(ra) - np.array(rb)))


def figure(bg=(245, 242, 236), body="#F2A33A", legs="#26304A", accent="#FFE066", skin=None) -> Image.Image:
    """A crude 'character on a plain background' with known colours."""
    img = Image.new("RGB", (256, 256), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([90, 70, 166, 150], fill=body)       # torso: the biggest block
    d.rectangle([100, 150, 156, 230], fill=legs)     # legs
    d.ellipse([108, 25, 148, 65], fill=skin or accent)
    d.rectangle([90, 70, 166, 80], fill=accent)      # a trim stripe
    return img


# ── palette ─────────────────────────────────────────────


def test_palette_recovers_the_character_colours_and_ignores_the_background():
    p = imaging.extract_palette(figure(skin="#FFE066"))
    assert hex_dist(p["primary"], "#F2A33A") < 30
    assert hex_dist(p["secondary"], "#26304A") < 30
    assert hex_dist(p["accent"], "#FFE066") < 30
    assert all(len(p[k]) == 7 and p[k].startswith("#") for k in ("primary", "secondary", "accent"))


def test_the_background_is_found_from_the_border_not_assumed_white():
    p = imaging.extract_palette(figure(bg=(30, 120, 60)))  # a green studio backdrop must not become the palette
    assert hex_dist(p["primary"], "#1E783C") > 80 and hex_dist(p["secondary"], "#1E783C") > 50
    assert hex_dist(p["primary"], "#F2A33A") < 30


def test_large_skin_tones_do_not_become_the_shirt_colour():
    img = Image.new("RGB", (256, 256), (245, 242, 236))
    d = ImageDraw.Draw(img)
    d.ellipse([60, 10, 196, 150], fill="#E0A97C")        # a huge face/arms area of skin
    d.rectangle([80, 150, 176, 235], fill="#3A86FF")     # a smaller blue shirt
    p = imaging.extract_palette(img)
    assert hex_dist(p["primary"], "#3A86FF") < 40, p


def test_flat_or_tiny_foregrounds_still_yield_a_valid_three_colour_palette():
    flat = imaging.extract_palette(Image.new("RGB", (64, 64), (200, 200, 200)))
    assert set(flat) >= {"primary", "secondary", "accent"} and len({flat["primary"], flat["secondary"]}) == 2
    one = Image.new("RGB", (128, 128), (255, 255, 255))
    ImageDraw.Draw(one).rectangle([50, 50, 80, 90], fill="#D62828")
    p = imaging.extract_palette(one)
    assert hex_dist(p["primary"], "#D62828") < 30
    assert len({p["primary"], p["secondary"], p["accent"]}) == 3  # derived, but distinct


def test_the_palette_is_deterministic():
    assert imaging.extract_palette(figure()) == imaging.extract_palette(figure())


# ── seamless tiling ─────────────────────────────────────


def seam(img: Image.Image) -> float:
    """Mean absolute difference across the wrap-around edges (what a tiled floor shows as a visible line)."""
    a = np.asarray(img.convert("RGB"), dtype=float)
    return float((np.abs(a[:, 0] - a[:, -1]).mean() + np.abs(a[0] - a[-1]).mean()) / 2)


def gradient_noise(size=128, seed=3) -> Image.Image:
    rng = np.random.default_rng(seed)
    x = np.linspace(0, 255, size)
    base = np.stack([np.tile(x, (size, 1)), np.tile(x[:, None], (1, size)), np.full((size, size), 90.0)], -1)
    return Image.fromarray(np.clip(base + rng.normal(0, 12, base.shape), 0, 255).astype("uint8"))


def test_make_tileable_removes_the_seam():
    img = gradient_noise()
    assert seam(img) > 60  # a strong gradient: left and right edges are completely different
    tiled = imaging.make_tileable(img)
    assert tiled.size == img.size and seam(tiled) < 0.25 * seam(img)


def test_the_original_seam_does_not_reappear_in_the_middle_of_the_picture():
    """A one-pass 2-D blend moved the seam into the centre (a 29-level step); blending per axis must not."""
    tiled = np.asarray(imaging.make_tileable(gradient_noise()), dtype=float)
    mid = tiled.shape[1] // 2
    assert abs(tiled[:, mid - 1].mean() - tiled[:, mid].mean()) < 4  # the gradient itself steps ~2 per column


def test_make_tileable_keeps_the_centre_of_the_picture():
    img = gradient_noise()
    tiled = imaging.make_tileable(img)
    c = slice(48, 80)
    a, b = np.asarray(img, dtype=float)[c, c], np.asarray(tiled, dtype=float)[c, c]
    assert np.abs(a - b).mean() < 6  # the interior is the original image, not a smear


def test_tiling_a_tileable_result_again_does_not_damage_it():
    once = imaging.make_tileable(gradient_noise())
    assert seam(imaging.make_tileable(once)) <= seam(once) + 2


# ── sheets ──────────────────────────────────────────────


def test_option_sheet_has_a_label_bar_and_one_cell_per_image(tmp_path):
    palettes = [imaging.extract_palette(figure(body=c)) for c in ("#F2A33A", "#3A86FF", "#06D6A0")]
    sheet = imaging.option_sheet([figure(body=c) for c in ("#F2A33A", "#3A86FF", "#06D6A0")], palettes, cell=256)
    assert sheet.size == (256 * 3, 256 + imaging.BAR)
    # the bar is not blank: label text and swatches were drawn
    bar = np.asarray(sheet.crop((0, 0, 256 * 3, imaging.BAR)), dtype=float)
    assert bar.std() > 5


def test_stack_puts_images_above_each_other_at_a_common_width():
    a, b = Image.new("RGB", (300, 100), "red"), Image.new("RGB", (600, 200), "blue")
    s = imaging.stack([a, b])
    assert s.width == 600 and s.height == 200 + 200


def test_png_bytes_are_deterministic_and_carry_no_metadata():
    img = figure()
    assert imaging.png_bytes(img) == imaging.png_bytes(img)
    assert b"tEXt" not in imaging.png_bytes(img) and b"Software" not in imaging.png_bytes(img)
