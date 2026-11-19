"""Make a faceless documentary Short. Every step is a tool call to a forge-* MCP server; this file only decides the order.

    python scripts/make_faceless.py config/faceless/flannan.json --check     the story review, offline
    python scripts/make_faceless.py config/faceless/flannan.json --plates    paint the pictures and stop, to look at them first
    python scripts/make_faceless.py config/faceless/flannan.json --stills    one frame of every shot
    python scripts/make_faceless.py config/faceless/flannan.json             the whole film

forge-comfy paints, forge-plates gives depth and films each shot, forge-audio speaks, times the words, picks and mixes the music, forge-assembly
joins, grades, captions and checks. Every cut lands on a spoken word: a shot ends "until" a word of a line. Work already done is reused.
Output: ``episodes/faceless/<slug>.mp4``, a contact sheet, and the upload text. How to write a film: services/story/doc_short.py.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import shutil
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

FPS = 24
MAX_TAKES = 3  # of one moving shot, before the least bad is used and the director is told to look at it
TAIL = 0.6    # the picture holds a moment after the last line
UNDER_VOICE_DB = 20.0   # how far the music sits under the narrator (17 dB pumped between phrases: too much)


def norm(w: str) -> str:
    return re.sub(r"[^a-z0-9']", "", w.lower())


class Mcp:
    """One stdio session to each forge server, started from the project's own .mcp.json."""

    def __init__(self, names: Sequence[str]) -> None:
        self.names = list(names)
        self.sessions: dict[str, Any] = {}
        self._stack: list[Any] = []

    async def __aenter__(self) -> Mcp:
        from mcp import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        cfg = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
        for name in self.names:
            if name not in cfg:
                raise SystemExit(f"{name} is not in .mcp.json: run scripts/write_mcp_json.py")
            c = cfg[name]
            params = StdioServerParameters(command=c["command"], args=c.get("args", []), env={**c.get("env", {}), "PYTHONUTF8": "1", "SYSTEMROOT": "C:\\Windows"}, cwd=str(ROOT))
            pipe = stdio_client(params)
            read, write = await pipe.__aenter__()
            session = ClientSession(read, write)
            await session.__aenter__()
            await session.initialize()
            self._stack += [pipe, session]
            self.sessions[name] = session
        return self

    async def __aexit__(self, *exc: Any) -> None:
        for item in reversed(self._stack):
            await item.__aexit__(None, None, None)

    async def call(self, server: str, tool: str, **args: Any) -> dict[str, Any]:
        res = await self.sessions[server].call_tool(tool, args)
        if res.is_error:
            raise SystemExit(f"{server}.{tool}: " + " ".join(getattr(c, "text", "") for c in res.content)[:900])
        if isinstance(res.structured_content, dict):
            return dict(res.structured_content)
        return json.loads(res.content[0].text)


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
        raise SystemExit(f"no word {a['word']!r} in line {a['line']}: {ln['text']}")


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


async def voices(mcp: Mcp, cfg: dict[str, Any], folder: Path) -> list[dict[str, Any]]:
    v = cfg["voice"]
    out = []
    for i, ln in enumerate(cfg["lines"]):
        path = folder / f"line_{i:02d}_{hashlib.sha1((ln['text'] + json.dumps(v, sort_keys=True)).encode()).hexdigest()[:8]}.wav"
        if not path.is_file():
            await mcp.call("forge-audio", "synthesize", text=ln["text"], out_path=str(path), character=v["character"], exaggeration=v["exaggeration"],
                           cfg_weight=v["cfg_weight"], temperature=v["temperature"], post_speed=v["post_speed"], seed=11 + i)
        timing = await mcp.call("forge-audio", "align_words", wav_path=str(path), text=ln["text"])
        out.append({**ln, "path": str(path), "seconds": timing["seconds"], "words": timing["words"], "shown": display_words(ln, timing["words"])})
        warn = "  <-- the narrator may have fluffed this line" if timing["heard"] < 0.6 else ""
        print(f"line {i:2d}: {timing['seconds']:5.2f} s  heard {timing['heard']:.0%}  {ln['text'][:60]}{warn}", flush=True)
    return out


def plan_shots(cfg: dict[str, Any], clock: Clock) -> list[dict[str, Any]]:
    start, out = 0.0, []
    for i, s in enumerate(cfg["shots"]):
        end = frames_of(clock(s["until"]))
        if end <= start:
            raise SystemExit(f"shot {i} ends before it starts: {s['until']}")
        out.append({"index": i, "start": start, "seconds": round(end - start, 4), "doc": timed(s["doc"], end - start, start, clock), **({"overlay": s["overlay"]} if s.get("overlay") else {})})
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
    return (f"TITLE ({len(title)} of 100 characters)\n{title}\n\nDESCRIPTION\n{cfg['description']}\n\n{' '.join(cfg['tags'])}\n\nSources:\n" + "\n".join(cfg["sources"]) + "\n\n"
            + (credit + "\n" if credit else "") + cfg.get("made_with", "Computer animation. Narrated with a synthetic voice. Music generated with ACE-Step 1.5.") + "\n\n"
            "IN YOUTUBE STUDIO\n- Show this Short to viewers: Not made for kids.\n- Attributes, AI use: choose Yes (" + cfg.get("ai_note", "the voice and music are AI generated") + "). It does not reduce reach or earnings.\n"
            + (f"\nPINNED COMMENT\n{cfg['pinned']}\n" if cfg.get("pinned") else ""))


def plate_files(folder: Path, doc: dict[str, Any]) -> Path:
    image = folder / "plates" / f"{doc['image']}.png"
    if not image.is_file():
        raise SystemExit(f"plate {doc['image']} is not painted")
    return image


async def prepare_plates(mcp: Mcp, cfg: dict[str, Any], folder: Path) -> None:
    """Paint what changed, give it depth, measure it, and lay it all on one sheet for the director."""
    root = folder / "plates"
    plates = [{"name": name, "prompt": p["prompt"], "seed": int(p.get("seed", 7)), **({"people": bool(p["people"])} if "people" in p else {}),
               **({"engine": str(p["engine"])} if p.get("engine") else {})} for name, p in cfg["plates"].items()]
    done = await mcp.call("forge-comfy", "paint_plates", plates=plates, folder=str(root), era=cfg.get("era", ""), people=bool(cfg.get("people")), upscale=bool(cfg.get("upscale", True)))
    print(f"plates: painted {len(done['painted'])}, kept {len(done['kept'])}, {done['metrics']['seconds']:.0f} s", flush=True)
    images = [str(root / f"{p['name']}.png") for p in plates]
    depth = await mcp.call("forge-plates", "depth_maps", images=images)
    measured = await mcp.call("forge-plates", "check_plates", images=images)
    for row in measured["plates"]:
        if row["notes"]:
            print(f"  look at {row['name']}: {', '.join(row['notes'])}", flush=True)
    sheet = await mcp.call("forge-plates", "plate_sheet", images=images, out_path=str(folder / "plates_sheet.jpg"))
    print(f"depth maps made: {len(depth['made'])}; sheet: {sheet['path']}", flush=True)


async def people_check(mcp: Mcp, clip: Path) -> bool:
    """Did a person walk in? Asked of the picture critic once per take and kept beside the clip (it costs about a minute)."""
    from services.review.critic import RULE

    side = clip.with_suffix(".people.json")
    if side.is_file():
        kept = json.loads(side.read_text(encoding="utf-8"))
        if kept.get("rule") == RULE:  # the one-word rule of 2026-11-15 missed the man in the empty ocean: ask again
            return bool(kept["people"])
    seen = await mcp.call("forge-plates", "look_for_people", clip=str(clip))
    if seen.get("available"):
        side.write_text(json.dumps({"people": bool(seen["people"]), "frames": seen["frames"], "rule": RULE}), encoding="utf-8")
    return bool(seen.get("people"))


async def motion_clip(mcp: Mcp, plate: Path, shot: dict[str, Any], folder: Path, doubtful: list[str], people_ok: bool = False) -> Path:
    """Real motion for one shot, checked. A take that blew up or melted is made again from another seed; each take is kept, because it costs minutes and finishing costs seconds."""
    doc = shot["doc"]
    best: tuple[float, Path] | None = None
    for attempt in range(MAX_TAKES):
        seed = doc["motion_seed"] + attempt * 101
        key = hashlib.sha1(json.dumps([doc["motion"], seed, shot["seconds"], plate.stat().st_mtime_ns], sort_keys=True).encode()).hexdigest()[:12]
        clip = folder / "clips" / f"{doc['image']}_{key}.mp4"
        if not clip.is_file():
            done = await mcp.call("forge-comfy", "animate_plate", image_path=str(plate), motion=doc["motion"], out_path=str(clip), seconds=shot["seconds"], seed=seed, fps=FPS)
            print(f"  motion for {doc['image']}: {done['frames']} frames in {done['metrics']['seconds']:.0f} s", flush=True)
        take = await mcp.call("forge-plates", "check_take", clip=str(clip), image=str(plate))
        if not take["notes"] and not people_ok and await people_check(mcp, clip):
            take = {**take, "notes": ["a person walked into a shot that has nobody in it"], "badness": max(float(take["badness"]), 1.5)}
        if not take["notes"]:
            return clip
        print(f"  take {attempt + 1} of {doc['image']} refused: {'; '.join(take['notes'])}", flush=True)
        if best is None or take["badness"] < best[0]:
            best = (take["badness"], clip)
    assert best is not None
    doubtful.append(doc["image"])
    return best[1]


async def choose_score(mcp: Mcp, cfg: dict[str, Any], folder: Path, seconds: float) -> dict[str, Any]:
    """The film's one piece of music. The choice is kept, so a re-render keeps its music."""
    if cfg.get("score"):
        return dict(cfg["score"])
    kept = folder / "music.json"
    want = cfg["music"]
    saved = json.loads(kept.read_text(encoding="utf-8")) if kept.is_file() else {}
    # a choice saved before the steady rule began at the track's first strong second: Long Note Four's string burst
    if saved.get("mood") != want["mood"] or saved.get("start_rule") != "steady":
        picked = await mcp.call("forge-audio", "pick_music", mood=want["mood"], seconds=seconds, avoid=want.get("avoid", []))
        saved = {"mood": want["mood"], "id": picked["id"], "file": picked["file"], "start": picked["start"], "credit": picked["credit"],
                 "level": float(want.get("level", 2.2)), "start_rule": "steady"}
        kept.write_text(json.dumps(saved, indent=1), encoding="utf-8")
    cfg.setdefault("credits", [])
    if saved["credit"] not in cfg["credits"]:
        cfg["credits"].append(saved["credit"])
    print(f"music: {saved['id']} from {saved['start']:.1f} s", flush=True)
    return saved


async def main_async(a: argparse.Namespace) -> None:
    from services.story import doc_short

    cfg = doc_short.expand(json.loads(a.config.read_text(encoding="utf-8")))
    must, notes = doc_short.review(cfg)
    print("story review:", "ready to shoot" if not must and not notes else "")
    for n in must:
        print("  MUST FIX:", n)
    for n in notes:
        print("  -", n)
    if a.check:
        return
    if must:
        raise SystemExit("fix the story review first")
    folder = ROOT / "data" / "projects" / f"faceless-{cfg['slug']}"
    (folder / "shots").mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    kinds = {s["doc"]["kind"] for s in cfg["shots"]}
    moving = any(s["doc"].get("motion") for s in cfg["shots"])
    weathered = any(s.get("overlay") for s in cfg["shots"])
    servers = ["forge-audio", "forge-assembly", *(["forge-comfy"] if moving else []), *(["forge-plates"] if "plate" in kinds or weathered else []),
               *(["forge-blender"] if kinds - {"plate"} else [])]
    if "plate" in kinds:  # each GPU stage gets a session of its own: ending it is what gives the 4 GB card back
        async with Mcp(["forge-comfy", "forge-plates"]) as mcp:
            await prepare_plates(mcp, cfg, folder)
    if a.plates:
        return
    async with Mcp(["forge-audio"]) as mcp:
        cfg["lines"] = await voices(mcp, cfg, folder)
    async with Mcp(servers) as mcp:
        clock = Clock(cfg["lines"])
        shots = plan_shots(cfg, clock)
        print(f"film: {clock.end:.1f} s, {len(shots)} shots", flush=True)
        for n in doc_short.pacing(shots):
            print("  pacing:", n, flush=True)
        (folder / "plan.json").write_text(json.dumps({"end": clock.end, "shots": shots, "lines": cfg["lines"]}, indent=1), encoding="utf-8")
        only = {int(x) for x in a.only.split(",")} if a.only else None
        size = cfg["resolution"]
        if a.stills:
            for s in shots:
                if only is None or s["index"] in only:
                    out = folder / "stills" / f"s{s['index']:02d}.png"
                    out.parent.mkdir(exist_ok=True)
                    t = time.time()
                    if s["doc"]["kind"] == "plate":
                        await mcp.call("forge-plates", "plate_still", image=str(plate_files(folder, s["doc"])), out_path=str(out), seconds=s["seconds"], doc=s["doc"], at=a.at, fps=FPS, width=size[0], height=size[1])
                    else:
                        await mcp.call("forge-blender", "render_doc_shot", doc=s["doc"], out_path=str(out), quality="preview" if a.quick else "final", resolution=size, still_at=a.at * s["seconds"])
                    print(f"still {s['index']:2d} {s['doc']['kind']:10s} {time.time() - t:5.1f} s", flush=True)
            return
        files: list[str] = []
        doubtful: list[str] = []
        engine = (await mcp.call("forge-plates", "health"))["provider_version"] if "plate" in kinds else ""
        for s in shots:
            plate = plate_files(folder, s["doc"]) if s["doc"]["kind"] == "plate" else None
            stamp = [plate.stat().st_mtime_ns, engine] if plate else []  # repainting a plate, or a new engine, must re-film its shot
            key = hashlib.sha1(json.dumps([s["doc"], size, FPS, *stamp, *([s["overlay"]] if s.get("overlay") else [])], sort_keys=True).encode()).hexdigest()[:12]
            out = folder / "shots" / f"s{s['index']:02d}_{key}.mp4"
            if not out.is_file():
                t = time.time()
                if plate and s["doc"].get("motion"):
                    people_ok = bool(cfg["plates"].get(s["doc"]["image"], {}).get("people", cfg.get("people", False)))
                    clip = await motion_clip(mcp, plate, s, folder, doubtful, people_ok)
                    on_top = {k: s["doc"][k] for k in ("fx", "flash") if k in s["doc"]}
                    await mcp.call("forge-plates", "finish_clip", clip=str(clip), image=str(plate), out_path=str(out), seconds=s["seconds"], fps=FPS, width=size[0], height=size[1], doc=on_top)
                elif plate:
                    await mcp.call("forge-plates", "render_plate", image=str(plate), out_path=str(out), seconds=s["seconds"], doc=s["doc"], fps=FPS, width=size[0], height=size[1])
                else:
                    raw = out.with_name(f"{out.stem}_raw.mp4") if s.get("overlay") else out
                    await mcp.call("forge-blender", "render_doc_shot", doc=s["doc"], out_path=str(raw), resolution=size, fps=FPS)
                    if s.get("overlay"):  # rain and mist laid on the 3D shot, the same layer the painted shots get
                        await mcp.call("forge-plates", "lay_weather", clip=str(raw), out_path=str(out), doc=s["overlay"], fps=FPS)
                print(f"shot {s['index']:2d} {s['doc']['kind']:10s} {s['seconds']:5.2f} s in {time.time() - t:6.1f} s", flush=True)
            files.append(str(out))
        picture = folder / "picture.mp4"
        await mcp.call("forge-assembly", "assemble", shots=files, out_path=str(picture), transition="cut", crf=15, preset="medium")
        await finish(mcp, cfg, clock, shots, folder, picture, a.out, t0, doubtful)


async def finish(mcp: Mcp, cfg: dict[str, Any], clock: Clock, shots: list[dict[str, Any]], folder: Path, picture: Path, out_dir: Path, t0: float, doubtful: list[str]) -> None:
    score = await choose_score(mcp, cfg, folder, clock.end)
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
        beds.append({"t0": start, "t1": end, "place": amb["place"], "night": False, "extra": []})
        start = end
    mix = folder / "mix.wav"
    spans = [[ln["at"], ln["end_at"]] for ln in cfg["lines"]]
    target, level = float(score.get("under_voice", UNDER_VOICE_DB)), float(score["level"])
    for attempt in range(4):
        await mcp.call("forge-audio", "mix_shorts", out_path=str(mix), duration=clock.end, voice_clips=[{"path": ln["path"], "start": ln["at"]} for ln in cfg["lines"]],
                       music_mood="tender", cues=cues, ambience=beds, music_plan=[{"t0": 0.0, "t1": clock.end, "mood": "tender", "level": 0.0}],
                       song={"file": score["file"], "level": level, "pieces": pieces}, seed=3, style="documentary")
        heard = await mcp.call("forge-audio", "voice_over_music", mix=str(mix), lines=spans)
        print(f"mix {attempt + 1}: music level {level:.2f}, {heard['difference_db']:.1f} dB under the voice", flush=True)
        if abs(heard["difference_db"] - target) <= 1.0:
            break
        level = float(min(8.0, max(0.1, level * 10 ** ((heard["difference_db"] - target) / 20))))
    muxed = folder / "muxed.mp4"
    await mcp.call("forge-assembly", "mux", video=str(picture), audio=str(mix), out_path=str(muxed))
    w, h = cfg["output"]
    big = folder / "big.mp4"
    await mcp.call("forge-assembly", "grade", video=str(muxed), out_path=str(big), width=w, height=h, look=cfg.get("look", {}))
    words = [{**w2, "start": round(ln["at"] + w2["start"], 3), "end": round(ln["at"] + w2["end"], 3)} for ln in cfg["lines"] for w2 in ln["shown"]]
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
    await mcp.call("forge-assembly", "burn_captions", video=str(big), captions=[], words=words, overlays=overlays, font=cfg["font"], out_path=str(burned), crf=20)
    final = folder / "final.mp4"
    await mcp.call("forge-assembly", "fit_for_upload", video=str(burned), out_path=str(final))
    report = await mcp.call("forge-assembly", "qc", video=str(final), expect_duration=clock.end)
    sheet = folder / "contact_sheet.jpg"
    await mcp.call("forge-assembly", "contact_sheet", video=str(final), out_path=str(sheet))
    out_dir.mkdir(parents=True, exist_ok=True)
    film = out_dir / f"{cfg['slug']}.mp4"
    shutil.copyfile(final, film)
    shutil.copyfile(sheet, out_dir / f"{cfg['slug']}_contact_sheet.jpg")
    (out_dir / f"{cfg['slug']}_upload.txt").write_text(upload_text(cfg), encoding="utf-8")
    print(json.dumps({"film": str(film), "seconds": clock.end, "qc": report.get("status"), "minutes": round((time.time() - t0) / 60, 1),
                      "checks": [c for c in report.get("checks", []) if c.get("status") != "pass"], "no_clean_take": doubtful}, indent=1), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", type=Path)
    ap.add_argument("--check", action="store_true", help="the story review only")
    ap.add_argument("--plates", action="store_true", help="paint and measure the pictures, then stop")
    ap.add_argument("--stills", action="store_true")
    ap.add_argument("--quick", action="store_true", help="preview quality for the stills")
    ap.add_argument("--only", default="")
    ap.add_argument("--at", type=float, default=0.6, help="how far into each shot a still is, 0-1")
    ap.add_argument("--out", type=Path, default=ROOT.parent / "episodes" / "faceless")
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
