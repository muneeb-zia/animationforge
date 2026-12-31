"""The real pictures, film and vehicles a documentary Short may show: licences, credits, safe names, and how they are framed."""

import hashlib
import json

import pytest
from PIL import Image

from scripts import fetch_archive, fetch_models3d
from services.render import archive


def test_every_archive_file_is_free_credited_and_checked():
    files = fetch_archive.load()
    assert len({f["name"] for f in files}) == len(files) >= 15
    for f in files:
        assert ("sha256" in f) != ("cut" in f)
        assert "NASA" in f["credit"]


@pytest.mark.parametrize("change, said", [({"license": "CC-BY-NC-4.0"}, "licence"), ({"credit": ""}, "credit"), ({"url": "http://x/y.jpg"}, "https"), ({"name": "../y.jpg"}, "outside"), ({"cut": [0, 5]}, "sha256")])
def test_the_archive_refuses_a_bad_entry(tmp_path, change, said):
    good = {"name": "archive/a/y.jpg", "title": "y", "url": "https://x/y.jpg", "sha256": "0" * 64, "size": 1, "license": "public domain (NASA)", "credit": "NASA"}
    path = tmp_path / "archive.json"
    path.write_text(json.dumps({"files": [{**good, **change}]}), encoding="utf-8")
    with pytest.raises(ValueError, match=said):
        fetch_archive.load(path)


class _Reply:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass


class _Http:
    def __init__(self, content):
        self.content, self.asked = content, []

    def get(self, url):
        self.asked.append(url)
        return _Reply(self.content)


def test_a_download_is_kept_only_when_it_is_the_checked_file(tmp_path):
    entry = {"name": "archive/a/y.jpg", "title": "y", "url": "https://x/y.jpg", "sha256": hashlib.sha256(b"moon").hexdigest(), "size": 4, "license": "public domain (NASA)", "credit": "NASA"}
    with pytest.raises(ValueError, match="not the one"):
        fetch_archive.install(entry, tmp_path, _Http(b"cheese"))
    assert not (tmp_path / entry["name"]).exists()
    http = _Http(b"moon")
    assert fetch_archive.install(entry, tmp_path, http) and (tmp_path / entry["name"]).read_bytes() == b"moon"
    assert not fetch_archive.install(entry, tmp_path, http) and len(http.asked) == 1  # already there: nothing fetched again


def test_a_piece_of_film_is_cut_without_re_encoding(tmp_path):
    entry = next(f for f in fetch_archive.load() if "cut" in f)
    command = fetch_archive.cut_command("ffmpeg", entry, tmp_path / "x.mp4")
    assert command[command.index("-c") + 1] == "copy" and command[command.index("-ss") + 1] == str(entry["cut"][0])


def test_every_vehicle_is_free_and_credited():
    models = fetch_models3d.load()
    assert {"porsche_930", "porsche_911_early", "lunar_rover", "apollo_lm"} <= {m["slug"] for m in models}
    for m in models:
        assert m["license"].startswith(fetch_models3d.FREE) and len(m["sha256"]) == 64 and m["url"].startswith("https://")


def test_a_vehicle_with_the_wrong_licence_is_refused(tmp_path):
    path = tmp_path / "m.json"
    path.write_text(json.dumps({"models": [{"slug": "x", "license": "CC-BY-NC-4.0", "credit": "someone"}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="licence"):
        fetch_models3d.load(path)


def test_crop_keeps_the_shape_and_stays_inside():
    box = archive.crop_box((4000, 3000), (1080, 1920), (0.98, 0.02), 1.5)
    x0, y0, x1, y1 = box
    assert x0 >= 0 and y0 >= 0 and x1 <= 4000 and y1 <= 3000
    assert (x1 - x0) / (y1 - y0) == pytest.approx(1080 / 1920, abs=0.002)
    with pytest.raises(ValueError):
        archive.crop_box((4000, 3000), (1080, 1920), zoom=0.5)


def test_a_photo_becomes_a_plate_and_says_how_far_it_was_enlarged(tmp_path):
    photo = tmp_path / "p.jpg"
    Image.new("RGB", (900, 1600), (200, 180, 160)).save(photo)
    done = archive.photo_plate(photo, tmp_path / "out" / "plate.png", (1080, 1920), zoom=1.0)
    assert Image.open(tmp_path / "out" / "plate.png").size == (1080, 1920)
    assert done["enlarged"] == pytest.approx(1.2, abs=0.01)


def test_nothing_outside_the_archive_can_be_named(tmp_path, monkeypatch):
    (tmp_path / "archive").mkdir()
    (tmp_path / "secret.jpg").write_bytes(b"x")
    monkeypatch.setattr(archive, "archive_root", lambda: tmp_path / "archive")
    for name in ("../secret.jpg", str(tmp_path / "secret.jpg"), "apollo/run.exe"):
        with pytest.raises(ValueError):
            archive.archive_file(name)
    with pytest.raises(FileNotFoundError):
        archive.archive_file("apollo/nothing.jpg")
