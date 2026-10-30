"""Open-vocabulary story objects: any object a story names -> a real CC0 3D model, found, verified and installed.

The product cannot ship a hand-written builder for every object a story might mention ("a ukulele", "a fire hydrant",
"a chess set"). Instead it searches an open CC0 library — Poly Haven's 3D models (free API, commercial use allowed,
every asset CC0; verified 2026-10-30, docs/PROVIDER_VERIFICATION.md) — and installs the best match into the local asset
library, where renders read it. Coverage grows by adding libraries, not code.

How an object name is resolved
1. Lexical search over the catalogue (id, name, tags, categories, description), with plural folding. The object's head
   noun ("pot" in "soup pot") must match the asset's name or tags, so "soup pot" never resolves to a soup can.
2. When several candidates are close, or none matches, the local LLM picks the one a viewer would recognise as the
   object, or says none (``choose``) — a 4B model cannot model geometry, but it judges names well.
3. The decision is remembered (``resolved.json``): every object is looked up once, and the library only grows.

Guarantees: files are checked against the publisher's md5 and size, then pinned by sha256 in ``index.json``; renders
never download (forge-blender reads ``index.json`` only); assets above a polygon or size budget are skipped (4 GB GPU).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from core.logging import get_logger

logger = get_logger(__name__)

API = "https://api.polyhaven.com"
USER_AGENT = "AnimationForge/0.6 (+asset-search; contact via polyhaven.com/a/<id> pages)"  # API terms §2.4: identify us
CATALOG_TTL_S = 7 * 24 * 3600
MAX_POLYCOUNT = 300_000  # Eevee on a 4 GB GPU: several props per set must still fit
MAX_SIDE_M = 4.0          # props, not cliffs or buildings
RESOLUTION = "1k"
LICENSE = {"class": "permissive", "spdx": "CC0-1.0", "engine": "Poly Haven 3D model", "weights_class": None,
           "weights_spdx": ""}

_WORD = re.compile(r"[a-z]+")
# Words that describe an object but never identify it ("a big red ball" is a ball).
_FILLER = {"a", "an", "the", "of", "and", "with", "for", "old", "new", "big", "small", "little", "large", "tiny", "red",
           "blue", "green", "yellow", "white", "black", "pink", "orange", "purple", "brown", "grey", "gray", "shiny",
           "broken", "burnt", "burned", "hot", "cold", "fresh", "dirty", "clean", "empty", "full", "wooden", "metal",
           "my", "his", "her", "their", "some", "two", "three", "pair", "set", "piece", "model", "free", "cc", "k"}


def _singular(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("ches", "shes", "sses", "xes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def words(text: str) -> list[str]:
    """Lower-case, plural-folded words of *text*; ids like ``pot_enamel_01`` and ``CoffeeTable_01`` split into words."""
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text or ""))
    return [_singular(w) for w in _WORD.findall(spaced.lower().replace("_", " "))]


def query_words(name: str) -> list[str]:
    return [w for w in words(name) if w not in _FILLER]


@dataclass(frozen=True)
class Candidate:
    id: str
    name: str
    score: float
    dims_m: tuple[float, float, float]
    category: str

    def label(self) -> str:
        w, d, h = self.dims_m
        return f"{self.id}: {self.name} ({self.category}; {w:.2f} x {d:.2f} x {h:.2f} m)"


def _usable(meta: dict[str, Any]) -> bool:
    if int(meta.get("type", 2)) != 2:  # 2 = model
        return False
    if int(meta.get("polycount") or 0) > MAX_POLYCOUNT:
        return False
    dims = meta.get("dimensions") or [0, 0, 0]
    return 0 < max(dims) / 1000.0 <= MAX_SIDE_M


def search(name: str, catalog: dict[str, dict[str, Any]], k: int = 6) -> list[Candidate]:
    """Catalogue entries for object *name*, best first. Empty when nothing names the object's head noun."""
    q = query_words(name)
    if not q:
        return []
    head = q[-1]  # English compounds end in the head noun: "soup pot", "coffee table", "fire hydrant"
    out = []
    for aid, meta in catalog.items():
        if not _usable(meta):
            continue
        title = set(words(aid)) | set(words(meta.get("name", "")))
        tags = {_singular(t) for tag in meta.get("tags") or [] for t in words(tag)}
        cats = {t for c in meta.get("categories") or [] for t in words(c)} | set(words(meta.get("category", "")))
        desc = set(words(meta.get("description", "")))
        if head not in title and head not in tags:
            continue
        score = 0.0
        for w in q:
            weight = 2.0 if w == head else 1.0
            score += weight * (3.0 if w in title else 1.6 if w in tags else 1.0 if w in cats else 0.4 if w in desc else 0)
        score -= 0.15 * len(title - set(q))  # "pot" prefers pot_enamel over brass_pot_with_lid_and_handles
        score += min(0.3, int(meta.get("download_count") or 0) / 1e6)  # tie-break towards the well-loved one
        dims = tuple(round(v / 1000.0, 3) for v in (meta.get("dimensions") or [0, 0, 0]))
        out.append(Candidate(aid, str(meta.get("name") or aid), round(score, 3), dims,  # type: ignore[arg-type]
                             str(meta.get("category") or "/".join(meta.get("categories") or []))))
    out.sort(key=lambda c: (-c.score, c.id))
    return out[:k]


# ── choosing among candidates (LLM) ─────────────────────────

CHOOSE_PROMPT = """You pick 3D models for an animated film. The story needs the object below. From the numbered
candidates, choose the one a viewer would immediately recognise AS that object. If none of them is that object (only
related, a different object, or the wrong size), answer none. Reply with JSON: {"choice": <number or "none">}"""

SYNONYM_PROMPT = """A 3D model library has no model called the object below. Give up to 3 other common names for the
SAME physical object (e.g. "sofa" -> "couch"; "television" -> "tv"; "kettle" -> "teapot"), shortest first. If it has
no other names, return an empty list. Reply with JSON: {"names": ["..."]}"""

Chooser = Callable[[str, str], dict[str, Any] | None]  # (system prompt, user text) -> parsed JSON or None


def choose(name: str, candidates: list[Candidate], ask: Chooser | None) -> Candidate | None:
    """The candidate that IS the object. A clear lexical winner is taken without asking the model."""
    if not candidates:
        return None
    best = candidates[0]
    clear = len(candidates) == 1 or best.score - candidates[1].score >= 1.5
    exact = set(query_words(name)) <= set(words(best.id)) | set(words(best.name))
    if ask is None or (clear and exact):
        return best if exact or ask is None else None
    listing = "\n".join(f"{i + 1}. {c.label()}" for i, c in enumerate(candidates))
    reply = ask(CHOOSE_PROMPT, f"Object: {name}\nCandidates:\n{listing}")
    pick = (reply or {}).get("choice")
    try:
        i = int(pick) - 1
    except (TypeError, ValueError):
        return None
    return candidates[i] if 0 <= i < len(candidates) else None


def ollama_chooser(base_url: str, model: str, timeout: float = 60.0) -> Chooser:
    def ask(system: str, user: str) -> dict[str, Any] | None:
        try:
            r = httpx.post(f"{base_url.rstrip('/')}/api/chat", timeout=timeout, json={
                "model": model, "stream": False, "format": "json", "think": False, "keep_alive": "10m",
                "options": {"temperature": 0.0, "num_ctx": 2048, "num_predict": 80},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
            r.raise_for_status()
            return json.loads(r.json()["message"]["content"])
        except Exception as exc:  # no model: lexical rules alone decide
            logger.info("objects.llm_unavailable", error=str(exc)[:120])
            return None
    return ask


# ── the library ─────────────────────────────────────────────


def _md5(path: Path) -> str:
    h = hashlib.md5()  # noqa: S324 - integrity check against the publisher's published md5, not security
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class NoGltf(ValueError):
    """The library lists the asset but offers no glTF at our resolution."""


class ObjectLibrary:
    """``<asset_library>/objects``: ``catalog.json`` (cached API listing), ``resolved.json`` (name -> id or null),
    ``index.json`` (installed id -> files with sha256, dims, licence) and one folder per model."""

    def __init__(self, root: Path, *, http: httpx.Client | None = None) -> None:
        self.root = Path(root) / "objects"
        self._http = http

    # files
    def _load(self, name: str) -> dict[str, Any]:
        p = self.root / name
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        except ValueError:
            return {}

    def _save(self, name: str, doc: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / f"{name}.tmp"
        tmp.write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
        tmp.replace(self.root / name)

    def _client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=60, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
        return self._http

    # catalogue
    def catalog(self) -> dict[str, dict[str, Any]]:
        """The Poly Haven model listing, refreshed weekly; the cached copy is used offline."""
        doc = self._load("catalog.json")
        if doc and time.time() - float(doc.get("fetched", 0)) < CATALOG_TTL_S:
            return doc["assets"]
        try:
            r = self._client().get(f"{API}/assets", params={"t": "models"})
            r.raise_for_status()
            assets = r.json()
            self._save("catalog.json", {"fetched": time.time(), "assets": assets})
            return assets
        except Exception as exc:
            logger.info("objects.catalog_offline", error=str(exc)[:120])
            return doc.get("assets", {})

    # resolution
    def resolve(self, name: str, ask: Chooser | None = None) -> str | None:
        """Asset id for object *name*, or None. Remembered per name (lower-case)."""
        key = " ".join(query_words(name))
        if not key:
            return None
        memo = self._load("resolved.json")
        if key in memo:
            return memo[key]
        catalog = self.catalog()
        if not catalog:
            return None  # offline with no cached catalogue: do not remember a "no"
        pick = choose(name, search(name, catalog), ask)
        if pick is None and ask is not None:
            for alt in (ask(SYNONYM_PROMPT, f"Object: {name}") or {}).get("names", [])[:3]:
                if isinstance(alt, str) and alt.strip() and alt.lower() != name.lower():
                    pick = choose(alt, search(alt, catalog), ask)
                    if pick:
                        break
        memo[key] = pick.id if pick else None
        self._save("resolved.json", memo)
        logger.info("objects.resolved", name=name, asset=memo[key])
        return memo[key]

    # install
    def installed(self, asset_id: str) -> dict[str, Any] | None:
        entry = self._load("index.json").get(asset_id)
        if not entry:
            return None
        base = self.root / asset_id
        return entry if all((base / f).is_file() for f in entry["files"]) else None

    def install(self, asset_id: str) -> dict[str, Any]:
        """Download the glTF (1k textures) of *asset_id*, verify every file, record it in ``index.json``."""
        have = self.installed(asset_id)
        if have:
            return have
        if not re.fullmatch(r"[A-Za-z0-9_\-]{1,80}", asset_id):
            raise ValueError(f"bad asset id {asset_id!r}")
        client = self._client()
        files = client.get(f"{API}/files/{asset_id}")
        files.raise_for_status()
        listing = files.json()
        try:
            gltf = listing["gltf"][RESOLUTION]["gltf"]
        except (KeyError, TypeError):
            raise NoGltf(f"{asset_id} has no {RESOLUTION} glTF download") from None
        info = client.get(f"{API}/info/{asset_id}")
        info.raise_for_status()
        meta = info.json()
        base = self.root / asset_id
        wanted = {f"{asset_id}.gltf": gltf, **gltf.get("include", {})}
        record = {}
        for rel, spec in wanted.items():
            if ".." in Path(rel).parts or Path(rel).is_absolute():
                raise ValueError(f"unsafe path in listing: {rel}")
            dest = base / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not (dest.is_file() and dest.stat().st_size == spec["size"] and _md5(dest) == spec["md5"]):
                with client.stream("GET", spec["url"]) as r:
                    r.raise_for_status()
                    with dest.open("wb") as out:
                        for chunk in r.iter_bytes(1 << 20):
                            out.write(chunk)
                if dest.stat().st_size != spec["size"] or _md5(dest) != spec["md5"]:
                    dest.unlink(missing_ok=True)
                    raise ValueError(f"{asset_id}/{rel}: size or md5 does not match the publisher's listing")
            record[rel] = _sha256(dest)
        dims = [round(v / 1000.0, 4) for v in meta.get("dimensions") or [0, 0, 0]]
        entry = {"id": asset_id, "name": meta.get("name", asset_id), "gltf": f"{asset_id}.gltf", "files": record,
                 "dims_m": dims, "polycount": meta.get("polycount"), "files_hash": meta.get("files_hash"),
                 "source": f"https://polyhaven.com/a/{asset_id}",
                 "license": {**LICENSE, "engine": f"Poly Haven 3D model '{meta.get('name', asset_id)}' (polyhaven.com)"}}
        index = self._load("index.json")
        index[asset_id] = entry
        self._save("index.json", index)
        logger.info("objects.installed", asset=asset_id, files=len(record))
        return entry

    def provide(self, names: Iterable[str], ask: Chooser | None = None) -> tuple[dict[str, str], list[str]]:
        """{name: installed asset id} for every name that resolves and installs; plus human-readable problems.

        When the chosen asset has no glTF download (some library entries ship only .blend/.fbx), the next lexical
        candidate for the same object is tried, and the memory is corrected."""
        found, problems = {}, []
        for name in dict.fromkeys(n for n in names if n and n.strip()):
            try:
                aid = self.resolve(name, ask)
                if not aid:
                    continue
                try:
                    self.install(aid)
                except NoGltf:
                    aid = self._next_installable(name, exclude={aid})
                    if not aid:
                        continue
                found[name] = aid
            except Exception as exc:  # never fatal: the set falls back to the built-in props
                problems.append(f"{name}: {str(exc)[:120]}")
        return found, problems

    def _next_installable(self, name: str, exclude: set[str]) -> str | None:
        key = " ".join(query_words(name))
        pick = None
        for cand in search(name, self.catalog()):
            if cand.id in exclude:
                continue
            try:
                self.install(cand.id)
                pick = cand.id
                break
            except NoGltf:
                continue
        memo = self._load("resolved.json")
        memo[key] = pick
        self._save("resolved.json", memo)
        return pick
