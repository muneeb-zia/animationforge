"""How a documentary Short is filmed, step by step: the same code for the product's API jobs and for the director's script.

Every step is a tool call to a forge-* MCP server through ``Tools``: the script (scripts/make_faceless.py) holds its own stdio
sessions, the orchestrator (services/orchestrator/documentary_steps.py) goes through the router. This module only decides
the order, the timing and the checks.

forge-comfy paints, forge-plates gives depth and films each shot, forge-audio speaks, times the words, picks and mixes the
music, forge-assembly joins, grades, captions and checks. Every cut lands on a spoken word: a shot ends "until" a word of a
line. Work already done is reused. How to write a film: services/story/doc_short.py.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any, Protocol

from services.story.doc_short import _anchor

FPS = 24
MAX_TAKES = 3  # of one moving shot, before the least bad is used and the director is told to look at it
TAIL = 0.6    # the picture holds a moment after the last line
UNDER_VOICE_DB = 20.0   # how far the music sits under the narrator (17 dB pumped between phrases: too much)
TAKE_SEED_STEP = 101    # a new take of a shot starts this far from the last seed

Say = Callable[[str], None]


def _print(line: str) -> None:
    print(line, flush=True)


class ShortError(ValueError):
    """The Short's document cannot be filmed as written (a word that is not in its line, a shot that ends before it starts)."""


class Tools(Protocol):
    async def call(self, server: str, tool: str, **args: Any) -> dict[str, Any]: ...


def norm(w: str) -> str:
    return re.sub(r"[^a-z0-9']", "", w.lower())


def display_words(line: dict[str, Any], words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The caption's words on the spoken words' clock: "June 30, 1908" over "June thirtieth, nineteen oh eight". A word written *like this* stays red."""
    raw = str(line.get("caption") or line["text"]).split()
    stress = [w.strip('.,?!:;"').startswith("*") and w.strip('.,?!:;"').endswith("*") for w in raw]
    shown = [w.replace("*", "") for w in raw]
    if len(shown) == len(words):
        return [{**w, "text": s, "stress": e} for s, e, w in zip(shown, stress, words, strict=True)]
    out = []
    for i, s in enumerate(shown):
        a = words[int(i * len(words) / len(shown))]
        b = words[min(len(words) - 1, int((i + 1) * len(words) / len(shown)) - 1)]
        out.append({"text": s, "start": a["start"], "end": max(b["end"], a["start"] + 0.08), "stress": stress[i]})
    return out


class Clock:
    """Where the lines fall in the film, and how to name a moment by a spoken word."""

    def __init__(self, lines: list[dict[str, Any]]) -> None:
        self.lines = lines
        cursor = 0.0
        for ln in lines:
            cursor += float(ln.get("lead", 0.0))
            ln["at"] = round(cursor, 3)
            ln["end_at"] = round(cursor + ln["seconds"], 3)
            cursor = ln["end_at"] + float(ln.get("gap", 0.16))
        self.end = round(cursor + TAIL, 3)

    def __call__(self, a: dict[str, Any]) -> float:
        if a.get("line") is None:
            return self.end
        ln = self.lines[a["line"]]
        if a.get("end"):
            return ln["end_at"] + float(ln.get("gap", 0.16))
        if a.get("start"):
            return ln["at"]
        for w in ln["words"]:
            if norm(w["text"]) == norm(a["word"]):
                return ln["at"] + float(w["start"]) + float(a.get("off", 0.0))
        raise ShortError(f"no word {a['word']!r} in line {a['line']}: {ln['text']}")


def frames_of(t: float) -> float:
    return round(t * FPS) / FPS


def timed(doc: dict[str, Any], seconds: float, start: float, clock: Clock) -> dict[str, Any]:
    d = json.loads(json.dumps(doc))
    d["seconds"] = round(seconds, 4)
    if d.get("camera"):  # a painted plate has no 3D camera
        d["camera"] = [{**{k: v for k, v in c.items() if k != "u"}, "t": round(c["u"] * seconds, 3)} for c in d["camera"]]
    if isinstance(d.get("shake"), list):  # on a plate, shake is one number of pixels
        d["shake"] = [[round(u * seconds, 3), a] for u, a in d["shake"]]
    if "blast_u" in d:
        d["blast_at"] = round(d.pop("blast_u") * seconds, 3)
    if d.get("fireball"):
        fb = d["fireball"]
        fb["t0"], fb["t1"] = round(fb.pop("u0") * seconds, 3), round(fb.pop("u1") * seconds, 3)
    for key in ("hit", "burst", "blast", "flare"):
        if f"{key}_word" in d:
            line, word = d.pop(f"{key}_word")
            d[f"{key}_at"] = round(clock({"line": line, "word": word}) - start, 3)
    if d.get("cues"):  # the same for a world's own actions, each by its name
        d["cues"] = {k: round(clock(at) - start, 3) for k, at in d["cues"].items()}
    _resolve_u(d, seconds)
    return d


def _resolve_u(node: Any, seconds: float) -> None:
    """Anything named ``x_u`` is a fraction of the shot: a number, or a list of ``[fraction, ...]`` rows. It becomes ``x`` in seconds."""
    if isinstance(node, list):
        for item in node:
            _resolve_u(item, seconds)
    if not isinstance(node, dict):
        return
    for key in [k for k in node if k.endswith("_u")]:
        value = node.pop(key)
        if isinstance(value, list):
            node[key[:-2]] = [round(row[0] * seconds, 3) if len(row) == 1 else [round(row[0] * seconds, 3), *row[1:]] for row in value]
        else:
            node[key[:-2]] = round(value * seconds, 3)
    for value in node.values():
        _resolve_u(value, seconds)


# ── the narration ────────────────────────────────────────


async def voices(tools: Tools, cfg: dict[str, Any], folder: Path, say: Say = _print) -> list[dict[str, Any]]:
    """Every line spoken and its words timed. A line already spoken in the same voice is kept."""
    out = []
    folder.mkdir(parents=True, exist_ok=True)
    for i, ln in enumerate(cfg["lines"]):
        v = {**cfg["voice"], **ln.get("voice", {})}  # a character in a story speaks in a voice of its own
        path = folder / f"line_{i:02d}_{hashlib.sha1((ln['text'] + json.dumps(v, sort_keys=True)).encode()).hexdigest()[:8]}.wav"
        if not path.is_file():
            await tools.call("forge-audio", "synthesize", text=ln["text"], out_path=str(path), character=v["character"], exaggeration=v["exaggeration"],
                             cfg_weight=v["cfg_weight"], temperature=v["temperature"], post_speed=v["post_speed"], seed=int(v.get("seed", 11 + i)), **({"pitch": float(v["pitch"])} if v.get("pitch") else {}))
        timing = await tools.call("forge-audio", "align_words", wav_path=str(path), text=ln["text"])
        out.append({**ln, "path": str(path), "seconds": timing["seconds"], "words": timing["words"], "heard": timing["heard"],
                    "shown": display_words(ln, timing["words"])})
        warn = f"  <-- the narrator may have fluffed this line: it sounds like \"{timing.get('transcript', '')}\"" if timing["heard"] < 0.6 else ""
        say(f"line {i:2d}: {timing['seconds']:5.2f} s  heard {timing['heard']:.0%}  {ln['text'][:60]}{warn}")
    return out


def speech_in(lines: list[dict[str, Any]], start: float, end: float) -> dict[str, list[list[float]]]:
    """Who speaks in a shot, word by word in the shot's own seconds: a character's mouth follows its line."""
    out: dict[str, list[list[float]]] = {}
    for ln in lines:
        if ln.get("who"):
            spans = [[round(ln["at"] + w["start"] - start, 3), round(ln["at"] + w["end"] - start, 3)] for w in ln["words"]]
            if inside := [s for s in spans if s[1] > 0 and s[0] < end - start]:
                out.setdefault(str(ln["who"]), []).extend(inside)
    return out


def plan_shots(cfg: dict[str, Any], clock: Clock) -> list[dict[str, Any]]:
    start, out = 0.0, []
    for i, s in enumerate(cfg["shots"]):
        end = frames_of(clock(s["until"]))
        if end <= start:
            raise ShortError(f"shot {i} ends before it starts: {s['until']}")
        doc = timed(s["doc"], end - start, start, clock)
        if (said := speech_in(clock.lines, start, end)):
            doc["speech"] = said
        if cfg.get("grade") and doc["kind"] not in ("plate", "film"):
            doc["grade"] = str(cfg["grade"])
        out.append({"index": i, "start": start, "seconds": round(end - start, 4), "doc": doc, **({"overlay": s["overlay"]} if s.get("overlay") else {})})
        start = end
    return out


def cards_of(cfg: dict[str, Any], clock: Clock) -> list[dict[str, Any]]:
    """Numbers on the screen: ``{"text", "from", "to", "y"}`` pops one in; add ``"count": [0, 12262]`` and it runs up to its total, ``"{}"`` in the text standing for the number."""
    out: list[dict[str, Any]] = []
    for c in cfg.get("cards", []):
        a, b = clock(c["from"]), clock(c["to"])
        place = {"track": [[0.0, float(c.get("x", 0.5)), float(c.get("y", 0.3))]], "scale": float(c.get("scale", 1.5))}
        if not c.get("count"):
            out.append({"kind": str(c.get("style", "counter")), "text": c["text"], "t0": round(a, 3), "t1": round(b, 3), **place})
            continue
        first, last = c["count"]
        rise = float(c.get("rise", 1.2))
        n = max(2, int(rise * FPS))
        for k in range(n):
            u = (k + 1) / n
            shown = int(round(first + (last - first) * (1 - (1 - u) ** 2.4)))
            t0 = a + rise * k / n
            t1 = t0 + rise / n if k < n - 1 else b
            out.append({"kind": "year", "text": c["text"].format(f"{shown:,}"), "t0": round(t0, 3), "t1": round(t1, 3), **place})
    return out


def upload_text(cfg: dict[str, Any]) -> str:
    title = f"{cfg['title']} {cfg['tags'][-1]}"
    credit = "\n".join(cfg.get("credits", []))
    return (f"TITLE ({len(title)} of 100 characters)\n{title}\n\nDESCRIPTION\n{cfg['description']}\n\n{' '.join(cfg['tags'])}\n\n" + ("Sources:\n" + "\n".join(cfg["sources"]) + "\n\n" if cfg.get("sources") else "")
            + (credit + "\n" if credit else "") + cfg.get("made_with", "Computer animation. Narrated with a synthetic voice. Music generated with ACE-Step 1.5.") + "\n\n"
            f"IN YOUTUBE STUDIO\n- Show this Short to viewers: {'Made for kids' if cfg.get('style') == 'story' else 'Not made for kids'}.\n- Attributes, AI use: choose Yes (" + cfg.get("ai_note", "the voice and music are AI generated") + "). It does not reduce reach or earnings.\n"
            + (f"\nPINNED COMMENT\n{cfg['pinned']}\n" if cfg.get("pinned") else ""))


# ── the pictures ─────────────────────────────────────────


def plate_files(folder: Path, doc: dict[str, Any]) -> Path:
    image = folder / "plates" / f"{doc['image']}.png"
    if not image.is_file():
        raise ShortError(f"plate {doc['image']} is not painted")
    return image


def plate_specs(cfg: dict[str, Any], seeds: dict[str, int] | None = None) -> list[dict[str, Any]]:
    """What forge-comfy paints. ``seeds`` overrides a plate's seed: a reviewer asked for it to be painted again."""
    seeds = seeds or {}
    return [{"name": name, "prompt": p["prompt"], "seed": int(seeds.get(name, p.get("seed", 7))), **({"people": bool(p["people"])} if "people" in p else {}),
             **({"engine": str(p["engine"])} if p.get("engine") else {})} for name, p in cfg["plates"].items() if p.get("prompt")]


async def photo_plates(tools: Tools, cfg: dict[str, Any], folder: Path, say: Say = _print) -> list[str]:
    """The real photographs, cropped into plates. One that has not changed is kept."""
    made = []
    for name, p in cfg["plates"].items():
        if not p.get("photo"):
            continue
        out, note = folder / "plates" / f"{name}.png", folder / "plates" / f"{name}.photo.json"
        want: dict[str, Any] = {"photo": str(p["photo"]), "centre": list(p.get("centre", (0.5, 0.5))), "zoom": float(p.get("zoom", 1.0)), "size": list(cfg["resolution"])}
        if not (out.is_file() and note.is_file() and json.loads(note.read_text(encoding="utf-8")) == want):
            done = await tools.call("forge-plates", "photo_plate", photo=want["photo"], out_path=str(out), centre=want["centre"], zoom=want["zoom"], width=want["size"][0], height=want["size"][1])
            note.write_text(json.dumps(want), encoding="utf-8")
            say(f"photo {name}: enlarged {done['enlarged']} times")
        made.append(name)
    return made


async def prepare_plates(tools: Tools, cfg: dict[str, Any], folder: Path, say: Say = _print, seeds: dict[str, int] | None = None) -> dict[str, Any]:
    """Paint what changed, give it depth, measure it, and lay it all on one sheet for the director."""
    root = folder / "plates"
    plates = plate_specs(cfg, seeds)
    photos = await photo_plates(tools, cfg, folder, say)
    done: dict[str, Any] = {"painted": [], "kept": [], "metrics": {"seconds": 0.0}}
    if plates:
        done = await tools.call("forge-comfy", "paint_plates", plates=plates, folder=str(root), era=cfg.get("era", ""), people=bool(cfg.get("people")),
                                upscale=bool(cfg.get("upscale", True)))
        say(f"plates: painted {len(done['painted'])}, kept {len(done['kept'])}, {done['metrics']['seconds']:.0f} s")
    plates += [{"name": n, "seed": 0, "prompt": f"photograph: {cfg['plates'][n]['photo']}"} for n in photos]
    images = [str(root / f"{p['name']}.png") for p in plates]
    depth = await tools.call("forge-plates", "depth_maps", images=images)
    measured = await tools.call("forge-plates", "check_plates", images=images)
    notes = {row["name"]: list(row["notes"]) for row in measured["plates"]}
    for name, found in notes.items():
        if found:
            say(f"  look at {name}: {', '.join(found)}")
    sheet = await tools.call("forge-plates", "plate_sheet", images=images, out_path=str(folder / "plates_sheet.jpg"))
    say(f"depth maps made: {len(depth['made'])}; sheet: {sheet['path']}")
    return {"plates": {p["name"]: {"file": str(root / f"{p['name']}.png"), "seed": p["seed"], "prompt": p["prompt"], "notes": notes.get(p["name"], [])}
                       for p in plates},
            "sheet": str(sheet["path"]), "painted": list(done["painted"]), "kept": list(done["kept"]), "models": list(done.get("models") or [])}


# ── the takes ────────────────────────────────────────────


async def people_check(tools: Tools, clip: Path) -> bool:
    """Did a person walk in? Asked of the picture critic once per take and kept beside the clip (it costs about a minute)."""
    from services.review.critic import RULE

    side = clip.with_suffix(".people.json")
    if side.is_file():
        kept = json.loads(side.read_text(encoding="utf-8"))
        if kept.get("rule") == RULE:  # the one-word rule of 2026-11-15 missed the man in the empty ocean: ask again
            return bool(kept["people"])
    seen = await tools.call("forge-plates", "look_for_people", clip=str(clip))
    if seen.get("available"):
        side.write_text(json.dumps({"people": bool(seen["people"]), "frames": seen["frames"], "rule": RULE}), encoding="utf-8")
    return bool(seen.get("people"))


def take_seed(doc: dict[str, Any], attempt: int) -> int:
    return int(doc["motion_seed"]) + attempt * TAKE_SEED_STEP


REFUSED = "a reviewer refused this take"
REFUSED_BADNESS = 9.0  # never the least bad while a take the checks merely doubted is there


async def takes_for(tools: Tools, plate: Path, shot: dict[str, Any], folder: Path, *, people_ok: bool = False, first: int = 0,
                    count: int = MAX_TAKES, refused: Collection[str] = (), say: Say = _print) -> dict[str, Any]:
    """Real motion for one shot, checked: takes ``first`` .. ``first + count - 1`` until one passes.

    A take that blew up, melted, went soft or grew a person is refused and the next seed tried; so is one whose file name
    is in ``refused`` (a reviewer saw it). Every take is kept on disk, because it costs minutes and checking it again
    costs seconds. Returns ``{"clean": clip or None, "takes": [...]}``, each take ``{"attempt", "seed", "clip", "notes",
    "badness"}``, so a reviewer can choose among them when none passed."""
    doc = shot["doc"]
    takes: list[dict[str, Any]] = []
    for attempt in range(first, first + count):
        seed = take_seed(doc, attempt)
        key = hashlib.sha1(json.dumps([doc["motion"], seed, shot["seconds"], plate.stat().st_mtime_ns], sort_keys=True).encode()).hexdigest()[:12]
        clip = folder / "clips" / f"{doc['image']}_{key}.mp4"
        if clip.name in refused:
            takes.append({"attempt": attempt, "seed": seed, "clip": str(clip), "notes": [REFUSED], "badness": REFUSED_BADNESS})
            continue
        if not clip.is_file():
            done = await tools.call("forge-comfy", "animate_plate", image_path=str(plate), motion=doc["motion"], out_path=str(clip), seconds=shot["seconds"], seed=seed, fps=FPS)
            say(f"  motion for {doc['image']}: {done['frames']} frames in {done['metrics']['seconds']:.0f} s")
        take = await tools.call("forge-plates", "check_take", clip=str(clip), image=str(plate))
        notes, badness, doubts = list(take["notes"]), float(take["badness"]), list(take.get("doubts") or [])
        if not notes and not people_ok and await people_check(tools, clip):
            notes, badness = ["a person walked into a shot that has nobody in it"], max(badness, 1.5)
        takes.append({"attempt": attempt, "seed": seed, "clip": str(clip), "notes": notes, "badness": round(badness, 4),
                      "doubts": [] if notes else doubts})
        if not notes:  # kept, doubts and all: a person looks at a doubted take before the film is cut
            if doubts:
                say(f"  take {attempt + 1} of {doc['image']} kept, but look at it: {'; '.join(doubts)}")
            return {"clean": str(clip), "takes": takes}
        say(f"  take {attempt + 1} of {doc['image']} refused: {'; '.join(notes)}")
    return {"clean": None, "takes": takes}


def least_bad(takes: list[dict[str, Any]]) -> int:
    """The index of the take to use when none passed: the one the checks liked least badly."""
    return min(range(len(takes)), key=lambda i: takes[i]["badness"])


async def motion_clip(tools: Tools, plate: Path, shot: dict[str, Any], folder: Path, doubtful: list[str], people_ok: bool = False, say: Say = _print) -> Path:
    """The script's rule: the clean take, or else the least bad one; the director is told to look at that, and at a clean
    take the checks doubted."""
    found = await takes_for(tools, plate, shot, folder, people_ok=people_ok, say=say)
    if found["clean"]:
        if found["takes"][-1]["doubts"]:
            doubtful.append(shot["doc"]["image"])
        return Path(found["clean"])
    doubtful.append(shot["doc"]["image"])
    return Path(found["takes"][least_bad(found["takes"])]["clip"])


def people_allowed(cfg: dict[str, Any], image: str) -> bool:
    return bool(cfg["plates"].get(image, {}).get("people", cfg.get("people", False)))


def needs_take(shot: dict[str, Any]) -> bool:
    return shot["doc"]["kind"] == "plate" and bool(shot["doc"].get("motion"))


async def engine_version(tools: Tools, cfg: dict[str, Any]) -> str:
    """forge-plates' version: a new engine must film the painted shots again."""
    kinds = {s["doc"]["kind"] for s in cfg["shots"]}
    return str((await tools.call("forge-plates", "health"))["provider_version"]) if "plate" in kinds else ""


def shot_file(folder: Path, shot: dict[str, Any], size: list[int], engine: str, clip: Path | None = None) -> Path:
    """Where a finished shot lives. Its name changes with anything that changes its picture: the plate, the engine, the take."""
    plate = folder / "plates" / f"{shot['doc']['image']}.png" if shot["doc"]["kind"] == "plate" else None
    stamp: list[Any] = [plate.stat().st_mtime_ns, engine] if plate is not None and plate.is_file() else []
    if clip is not None:
        stamp.append(clip.name)
    key = hashlib.sha1(json.dumps([shot["doc"], size, FPS, *stamp, *([shot["overlay"]] if shot.get("overlay") else [])], sort_keys=True).encode()).hexdigest()[:12]
    return folder / "shots" / f"s{shot['index']:02d}_{key}.mp4"


async def render_shot(tools: Tools, shot: dict[str, Any], folder: Path, size: list[int], engine: str, clip: Path | None = None, say: Say = _print) -> Path:
    """One finished shot: a take finished on its plate, a plate filmed on its depth, or a Blender shot with its weather."""
    out = shot_file(folder, shot, size, engine, clip)
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    t = time.time()
    doc = shot["doc"]
    if doc["kind"] == "plate":
        plate = plate_files(folder, doc)
        if clip is not None:
            on_top = {k: doc[k] for k in ("fx", "flash") if k in doc}
            await tools.call("forge-plates", "finish_clip", clip=str(clip), image=str(plate), out_path=str(out), seconds=shot["seconds"], fps=FPS,
                             width=size[0], height=size[1], doc=on_top)
        else:
            await tools.call("forge-plates", "render_plate", image=str(plate), out_path=str(out), seconds=shot["seconds"], doc=doc, fps=FPS, width=size[0], height=size[1])
    elif doc["kind"] == "film":
        await tools.call("forge-plates", "film_clip", film=doc["film"], out_path=str(out), start=float(doc["from"]), seconds=shot["seconds"], frame=doc.get("frame"),
                         speed=float(doc.get("speed", 1.0)), fps=FPS, width=size[0], height=size[1])
    else:
        raw = out.with_name(f"{out.stem}_raw.mp4") if shot.get("overlay") else out
        await tools.call("forge-blender", "render_doc_shot", doc=doc, out_path=str(raw), resolution=size, fps=FPS)
        if shot.get("overlay"):  # rain and mist laid on the 3D shot, the same layer the painted shots get
            await tools.call("forge-plates", "lay_weather", clip=str(raw), out_path=str(out), doc=shot["overlay"], fps=FPS)
    say(f"shot {shot['index']:2d} {doc['kind']:10s} {shot['seconds']:5.2f} s in {time.time() - t:6.1f} s")
    return out


# ── sound and finish ─────────────────────────────────────


def sections_of(rows: list[dict[str, Any]], clock: Clock) -> list[dict[str, Any]]:
    """An original score's sections, ``{"style", "until": [line, word], "rise"}``, on the film's clock: the music turns where the picture does."""
    out, start = [], 0.0
    for row in rows:
        end = frames_of(clock(_anchor(row.get("until"))))
        if end <= start:
            raise ShortError(f"score section {row['style']!r} ends before it starts: {row.get('until')}")
        out.append({"style": row["style"], "t0": round(start, 4), "t1": round(end, 4), **({"rise": True} if row.get("rise") else {}), **({"from_the_top": True} if row.get("from_the_top") else {})})
        start = end
    return out


async def choose_score(tools: Tools, cfg: dict[str, Any], folder: Path, clock: Clock, say: Say = _print) -> dict[str, Any]:
    """The film's one piece of music. The choice is kept, so a re-render keeps its music."""
    seconds = clock.end
    if (cfg.get("score") or {}).get("piece"):  # written for this film, to its own cuts
        want = cfg["score"]
        made = await tools.call("forge-audio", "write_score", piece=want["piece"], sections=sections_of(want["sections"], clock), seconds=clock.end + 0.5,
                                name=str(cfg.get("slug") or folder.name), seed=int(want.get("seed", 3)))
        say(f"music: written for this film ({want['piece']}, {made['bars']} bars)")
        return {"id": f"score-{want['piece']}", "file": made["file"], "start": 0.0, "level": float(want.get("level", 1.6)), "credit": "", "license": "original",
                **({"under_voice": float(want["under_voice"])} if want.get("under_voice") else {})}
    if cfg.get("score"):
        return dict(cfg["score"])
    kept = folder / "music.json"
    want = cfg["music"]
    saved = json.loads(kept.read_text(encoding="utf-8")) if kept.is_file() else {}
    # a choice saved before the steady rule began at the track's first strong second: Long Note Four's string burst
    if saved.get("mood") != want["mood"] or saved.get("start_rule") != "steady":
        picked = await tools.call("forge-audio", "pick_music", mood=want["mood"], seconds=seconds, avoid=want.get("avoid", []))
        saved = {"mood": want["mood"], "id": picked["id"], "file": picked["file"], "start": picked["start"], "credit": picked["credit"],
                 "license": picked.get("license", ""), "level": float(want.get("level", 2.2)), "start_rule": "steady"}
        kept.write_text(json.dumps(saved, indent=1), encoding="utf-8")
    cfg.setdefault("credits", [])
    if saved["credit"] not in cfg["credits"]:
        cfg["credits"].append(saved["credit"])
    say(f"music: {saved['id']} from {saved['start']:.1f} s")
    return saved


async def finish(tools: Tools, cfg: dict[str, Any], clock: Clock, shots: list[dict[str, Any]], folder: Path, picture: Path,
                 say: Say = _print) -> dict[str, Any]:
    """The picture becomes the film: music under the narrator, graded, captioned, fit for upload, checked and laid on a sheet."""
    score = await choose_score(tools, cfg, folder, clock, say)
    pieces = []
    cursor = 0.0
    offset = float(score.get("start", 0.0))  # where in the recording the film starts
    for gap in sorted(cfg.get("dropouts", []), key=lambda g: clock(g["from"])):
        a, b = clock(gap["from"]), clock(gap["to"])
        pieces.append({"src": [offset + cursor, offset + a], "at": cursor, "fade_in": 0.02, "fade_out": 0.12, "sung": False})
        cursor = b
    pieces.append({"src": [offset + cursor, offset + clock.end], "at": cursor, "fade_in": 0.5, "fade_out": 1.6, "sung": False})
    cues = [{"tag": c["tag"], "start": clock(c) + 0.0, "gain": float(c.get("gain", 0.7))} for c in cfg.get("sfx", [])]
    if cfg.get("cut_whoosh"):  # every cut moves the air a little
        cues += [{"tag": "whoosh_cut", "start": max(0.0, s["start"] - 0.2), "gain": float(cfg["cut_whoosh"])} for s in shots[1:] if not cfg["shots"][s["index"]].get("no_whoosh")]
    start, beds = 0.0, []
    for amb in cfg.get("ambience", []):
        end = clock(amb["until"])
        beds.append({"t0": start, "t1": end, "place": amb["place"], "night": bool(amb.get("night")), "extra": [], "gain": float(amb.get("level", 1.0))})
        start = end
    mix = folder / "mix.wav"
    spans = [[ln["at"], ln["end_at"]] for ln in cfg["lines"]]
    target, level = float(score.get("under_voice", UNDER_VOICE_DB)), float(score["level"])
    heard: dict[str, Any] = {}
    for attempt in range(4):
        await tools.call("forge-audio", "mix_shorts", out_path=str(mix), duration=clock.end, voice_clips=[{"path": ln["path"], "start": ln["at"]} for ln in cfg["lines"]],
                         music_mood="tender", cues=cues, ambience=beds, music_plan=[{"t0": 0.0, "t1": clock.end, "mood": "tender", "level": 0.0}],
                         song={"file": score["file"], "level": level, "pieces": pieces}, seed=3, style="documentary")
        heard = await tools.call("forge-audio", "voice_over_music", mix=str(mix), lines=spans)
        say(f"mix {attempt + 1}: music level {level:.2f}, {heard['difference_db']:.1f} dB under the voice")
        if abs(heard["difference_db"] - target) <= 1.0:
            break
        level = float(min(8.0, max(0.1, level * 10 ** ((heard["difference_db"] - target) / 20))))
    muxed = folder / "muxed.mp4"
    await tools.call("forge-assembly", "mux", video=str(picture), audio=str(mix), out_path=str(muxed))
    w, h = cfg["output"]
    big = folder / "big.mp4"
    await tools.call("forge-assembly", "grade", video=str(muxed), out_path=str(big), width=w, height=h, look=cfg.get("look", {}))
    words = [{**w2, "start": round(ln["at"] + w2["start"], 3), "end": round(ln["at"] + w2["end"], 3), "y": float(ln.get("captions_y", cfg["captions_y"]))}
             for ln in cfg["lines"] for w2 in ln["shown"]]
    overlays = []
    for c in cfg.get("counters", []):
        a, b = clock(c["from"]), clock(c["to"])
        first, last = c["years"]
        n = last - first + 1
        for k in range(n):
            hold = float(c.get("hold", 0.9)) if k == n - 1 else 0.0  # stop on the last number long enough to read it
            overlays.append({"kind": "year", "text": str(first + k), "t0": round(a + (b - a) * k / n, 3), "t1": round(a + (b - a) * (k + 1) / n + hold, 3),
                             "track": [[0.0, 0.5, c["y"]]], "scale": 1.4})
    overlays += cards_of(cfg, clock)
    burned = folder / "burned.mp4"
    await tools.call("forge-assembly", "burn_captions", video=str(big), captions=[], words=words, overlays=overlays, font=cfg["font"], out_path=str(burned), crf=20, words_y=float(cfg["captions_y"]))
    final = folder / "final.mp4"
    await tools.call("forge-assembly", "fit_for_upload", video=str(burned), out_path=str(final))
    report = await tools.call("forge-assembly", "qc", video=str(final), expect_duration=clock.end)
    sheet = folder / "contact_sheet.jpg"
    await tools.call("forge-assembly", "contact_sheet", video=str(final), out_path=str(sheet))
    return {"final": str(final), "mix": str(mix), "sheet": str(sheet), "qc": report, "score": score,
            "voice_gap_db": round(float(heard.get("difference_db", 0.0)), 1), "seconds": clock.end}
