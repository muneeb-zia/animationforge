"""Open-vocabulary story objects (services.assets.objects): search, choice, memory and verified install — offline,
against a small catalogue in the shape of Poly Haven's /assets listing and a fake HTTP transport."""

from __future__ import annotations

import hashlib
import json

import httpx
import pytest

from services.assets.objects import ObjectLibrary, choose, query_words, search, words

pytestmark = pytest.mark.unit


def meta(name, tags=(), cats=("props",), dims=(300, 300, 300), poly=20_000, desc="", downloads=1000):
    return {"type": 2, "name": name, "tags": list(tags), "categories": list(cats), "dimensions": list(dims),
            "polycount": poly, "description": desc, "download_count": downloads}


CATALOG = {
    "pot_enamel_01": meta("Enamel Pot 01", ["pot", "kitchen", "cooking"], ["dishes"]),
    "brass_pot_01": meta("Brass Pot 01", ["pot", "brass"], ["decorative"]),
    "can_rusted": meta("Rusted Can", ["can", "soup", "tin"], ["containers"]),
    "fire_hydrant": meta("Fire Hydrant", ["street", "valve"], ["industrial"], dims=(874, 317, 799)),
    "treasure_chest": meta("Treasure Chest", ["chest", "pirate", "gold"], ["containers"]),
    "metal_tool_chest": meta("Metal Tool Chest", ["chest", "tools"], ["tools"]),
    "Ukulele_01": meta("Ukulele 01", ["guitar", "instrument", "music"], ["instrument"]),
    "Sofa_01": meta("Sofa 01", ["couch", "seating"], ["furniture"], dims=(2000, 900, 800)),
    "mountainside": meta("Mountainside", ["mountain", "rock"], ["nature"], dims=(40000, 30000, 9000)),
    "heavy_statue": meta("Heavy Statue", ["statue"], ["decorative"], poly=2_000_000),
}


def test_words_split_ids_and_fold_plurals():
    assert words("CoffeeTable_01") == ["coffee", "table"]
    assert words("boxes of potatoes") == ["box", "of", "potatoe"]
    assert query_words("a big red ball") == ["ball"]


@pytest.mark.parametrize(("name", "best"), [
    ("soup pot", "pot"),                      # head noun "pot": a pot (enamel or brass), never the soup CAN
    ("fire hydrant", "fire_hydrant"),
    ("treasure chest", "treasure_chest"),
    ("Treasure Chests", "treasure_chest"),
    ("couch", "Sofa_01"),                     # a tag names it
])
def test_the_head_noun_decides_what_an_object_is(name, best):
    top = search(name, CATALOG)[0].id
    assert top == best or best in words(top)


def test_nothing_is_returned_for_an_object_the_library_does_not_have():
    assert search("dragon", CATALOG) == []
    assert search("soup", CATALOG) and search("soup", CATALOG)[0].id == "can_rusted"  # a soup is not a pot


def test_assets_over_the_size_or_polygon_budget_are_never_offered():
    assert search("mountain", CATALOG) == []
    assert search("statue", CATALOG) == []


def test_a_clear_exact_match_needs_no_model_and_an_ambiguous_one_asks():
    asked = []

    def ask(system, user):
        asked.append(user)
        return {"choice": 2}

    assert choose("fire hydrant", search("fire hydrant", CATALOG), ask).id == "fire_hydrant"
    assert asked == []
    pick = choose("chest", search("chest", CATALOG), ask)
    assert asked and pick is not None


def test_the_model_can_say_none_and_nothing_is_guessed():
    assert choose("guitar", search("guitar", CATALOG), lambda s, u: {"choice": "none"}) is None
    assert choose("guitar", search("guitar", CATALOG), lambda s, u: None) is None  # model down: no guess on a near match


# ── the library (fake HTTP) ─────────────────────────────────

GLTF = b'{"asset": {"version": "2.0"}}'
BIN = b"\x00" * 64


def transport(bad_md5: bool = False) -> httpx.MockTransport:
    def md5(b: bytes) -> str:
        return hashlib.md5(b).hexdigest()  # noqa: S324

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        assert request.headers["user-agent"].startswith("AnimationForge/")  # Poly Haven API terms §2.4
        if url.startswith("https://api.polyhaven.com/assets"):
            return httpx.Response(200, json=CATALOG)
        if url == "https://api.polyhaven.com/files/fire_hydrant":
            return httpx.Response(200, json={"gltf": {"1k": {"gltf": {
                "url": "https://dl.example/fire_hydrant.gltf", "size": len(GLTF), "md5": md5(GLTF),
                "include": {"fire_hydrant.bin": {"url": "https://dl.example/fire_hydrant.bin", "size": len(BIN),
                                                 "md5": "0" * 32 if bad_md5 else md5(BIN)}}}}}})
        if url == "https://api.polyhaven.com/info/fire_hydrant":
            return httpx.Response(200, json=CATALOG["fire_hydrant"])
        if url.endswith(".gltf"):
            return httpx.Response(200, content=GLTF)
        if url.endswith(".bin"):
            return httpx.Response(200, content=BIN)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def lib(tmp_path, **kw) -> ObjectLibrary:
    return ObjectLibrary(tmp_path, http=httpx.Client(transport=transport(**kw),
                                                     headers={"User-Agent": "AnimationForge/test"}))


def test_provide_resolves_installs_and_remembers(tmp_path):
    library = lib(tmp_path)
    found, problems = library.provide(["fire hydrant", "dragon"])
    assert found == {"fire hydrant": "fire_hydrant"} and problems == []
    entry = json.loads((tmp_path / "objects" / "index.json").read_text())["fire_hydrant"]
    assert entry["license"]["spdx"] == "CC0-1.0" and entry["dims_m"] == [0.874, 0.317, 0.799]
    assert set(entry["files"]) == {"fire_hydrant.gltf", "fire_hydrant.bin"}
    assert entry["files"]["fire_hydrant.bin"] == hashlib.sha256(BIN).hexdigest()
    memo = json.loads((tmp_path / "objects" / "resolved.json").read_text())
    assert memo == {"fire hydrant": "fire_hydrant", "dragon": None}  # a "no" is remembered too


def test_a_file_that_does_not_match_the_publisher_md5_is_refused(tmp_path):
    found, problems = lib(tmp_path, bad_md5=True).provide(["fire hydrant"])
    assert found == {} and "md5" in problems[0]
    assert not (tmp_path / "objects" / "fire_hydrant" / "fire_hydrant.bin").exists()


def test_offline_without_a_cached_catalogue_nothing_is_remembered(tmp_path):
    def down(request):
        raise httpx.ConnectError("offline")

    library = ObjectLibrary(tmp_path, http=httpx.Client(transport=httpx.MockTransport(down)))
    assert library.provide(["fire hydrant"]) == ({}, [])
    assert not (tmp_path / "objects" / "resolved.json").exists()  # retried when the network is back


def test_server_maps_ids_to_files_only_through_the_index(tmp_path, monkeypatch):
    from forge_servers.blender import assets

    lib(tmp_path).provide(["fire hydrant"])
    monkeypatch.setenv("ASSET_LIBRARY", str(tmp_path))
    paths, used = assets.model_paths({"hydrant": "fire_hydrant", "x": "../../etc", "y": "not_installed"})
    assert list(paths) == ["hydrant"] and paths["hydrant"]["gltf"].endswith("fire_hydrant.gltf")
    assert used == [{"id": "polyhaven-model-fire_hydrant",
                     "license": json.loads((tmp_path / "objects" / "index.json").read_text())["fire_hydrant"]["license"]}]


def test_an_asset_without_a_gltf_download_falls_back_to_the_next_match(tmp_path):
    """A real run: the chosen book set ships no glTF; the next book in the catalogue is used and remembered."""
    catalog = {"book_set": meta("Book Set", ["book"]), "old_book": meta("Old Book", ["book"], downloads=10)}
    gltf = b'{"asset": {"version": "2.0"}}'

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.polyhaven.com/assets"):
            return httpx.Response(200, json=catalog)
        if url == "https://api.polyhaven.com/files/book_set":
            return httpx.Response(200, json={"blend": {}})  # no glTF at all
        if url == "https://api.polyhaven.com/files/old_book":
            return httpx.Response(200, json={"gltf": {"1k": {"gltf": {
                "url": "https://dl.example/old_book.gltf", "size": len(gltf),
                "md5": hashlib.md5(gltf).hexdigest(), "include": {}}}}})  # noqa: S324
        if url == "https://api.polyhaven.com/info/old_book":
            return httpx.Response(200, json=catalog["old_book"])
        if url.endswith(".gltf"):
            return httpx.Response(200, content=gltf)
        return httpx.Response(404)

    library = ObjectLibrary(tmp_path, http=httpx.Client(transport=httpx.MockTransport(handler)))
    found, problems = library.provide(["book"], ask=lambda s, u: {"choice": 1})
    assert found == {"book": "old_book"} and problems == []
    assert json.loads((tmp_path / "objects" / "resolved.json").read_text())["book"] == "old_book"
