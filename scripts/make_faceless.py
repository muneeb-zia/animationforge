"""Make a faceless documentary Short, speaking real MCP to forge-audio, forge-blender and forge-assembly.

    python scripts/make_faceless.py config/faceless/tunguska.json                 the whole film
    python scripts/make_faceless.py config/faceless/tunguska.json --stills        one frame of every shot, to look at first
    python scripts/make_faceless.py config/faceless/tunguska.json --stills --only 2,3 --at 0.6

The voice comes first, because every cut and explosion lands on a spoken word: a shot ends "until" a word of a line.
Shots already rendered are reused. Output: ``episodes/faceless/<slug>.mp4``, a contact sheet, and the upload text.
"""

from __future__ import annotations

import argparse
import asyncio
import difflib
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

FPS = 24
TAIL = 0.6    # the picture holds a moment after the last line
PLATE_ENGINE = 1  # bump when services/render/plates.py changes what it draws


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


def ffmpeg() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def seconds_of(path: Path) -> float:
    with __import__("wave").open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def word_times(spoken: str, wav: Path) -> list[dict[str, Any]]:
    """Every word of the script with when it is said, from what whisper heard, so spelling stays the script's."""
    import hear

    heard = hear.transcribe(wav)
    want = [w for w in spoken.split()]
    a, b = [norm(w) for w in want], [norm(h["text"]) for h in heard]
    times: list[tuple[float, float] | None] = [None] * len(want)
    for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(m.size):
            times[m.a + k] = (float(heard[m.b + k]["start"]), float(heard[m.b + k]["end"]))
    total = seconds_of(wav)
    known = [i for i, x in enumerate(times) if x is not None]
    if not known:
        step = total / max(1, len(want))
        return [{"text": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(want)]
    out = []
    for i, w in enumerate(want):
        if times[i] is not None:
            s, e = times[i]  # type: ignore[misc]
        else:  # not heard: between the neighbours that were
            before = max((k for k in known if k < i), default=None)
            after = min((k for k in known if k > i), default=None)
            lo = times[before][1] if before is not None else 0.0  # type: ignore[index]
            hi = times[after][0] if after is not None else total  # type: ignore[index]
            span_a, span_b = (before if before is not None else -1), (after if after is not None else len(want))
            s = lo + (hi - lo) * (i - span_a - 1) / max(1, span_b - span_a - 1)
            e = lo + (hi - lo) * (i - span_a) / max(1, span_b - span_a - 1)
        out.append({"text": w, "start": round(s, 3), "end": round(max(e, s + 0.08), 3)})
    return out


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
        d["shake"] =[[round(u * seconds, 3), a] for u, a in d["shake"]]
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
    reference = ROOT / "assets_library" / "voices" / f"{v['character']}.wav"
    if not reference.is_file():
        raw = folder / "reference.wav"
        await mcp.call("forge-audio", "synthesize", text="It was a cold and quiet morning at the edge of the world. Nobody knew what was coming. "
                       "For a few seconds, the whole sky burned. And then, silence. Even now, more than a century later, we are still asking why.",
                       out_path=str(raw), voice=v["kokoro"], speed=0.94)
        subprocess.run([ffmpeg(), "-loglevel", "error", "-y", "-i", str(raw), "-ar", "24000", "-ac", "1", str(reference)], check=True)
        print("made the narrator's reference voice", flush=True)
    out = []
    for i, ln in enumerate(cfg["lines"]):
        path = folder / f"line_{i:02d}_{hashlib.sha1((ln['text'] + json.dumps(v, sort_keys=True)).encode()).hexdigest()[:8]}.wav"
        if not path.is_file():
            await mcp.call("forge-audio", "synthesize", text=ln["text"], out_path=str(path), character=v["character"], exaggeration=v["exaggeration"],
                           cfg_weight=v["cfg_weight"], temperature=v["temperature"], post_speed=v["post_speed"], seed=11 + i)
        seconds = seconds_of(path)
        spoken = word_times(ln["text"], path)
        out.append({**ln, "path": str(path), "seconds": round(seconds, 3), "words": spoken, "shown": display_words(ln, spoken)})
        print(f"line {i:2d}: {seconds:5.2f} s  {ln['text'][:70]}", flush=True)
    return out


def plan_shots(cfg: dict[str, Any], clock: Clock) -> list[dict[str, Any]]:
    start, out = 0.0, []
    for i, s in enumerate(cfg["shots"]):
        end = frames_of(clock(s["until"]))
        if end <= start:
            raise SystemExit(f"shot {i} ends before it starts: {s['until']}")
        out.append({"index": i, "start": start, "seconds": round(end - start, 4), "doc": timed(s["doc"], end - start, start, clock)})
        start = end
    return out


def look_of(cfg: dict[str, Any], w: int, h: int) -> str:
    """The film's finish: glow around whatever is bright, its own colour cast, and a darker edge. Each film names its own, so they do not all look alike."""
    g = {"glow": 0.0, "gamma": 1.12, "contrast": 1.0, "saturation": 1.0, "shadows": [0.0, 0.0, 0.0], "lights": [0.0, 0.0, 0.0], "vignette": 0.0, **cfg.get("look", {})}  # the shots are already bloomed and vignetted once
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


def size_for_upload(final: Path, seconds: float) -> Path:
    """Grain and fine smoke make huge files; YouTube re-encodes anyway, so anything over about 18 Mbit/s only slows the upload."""
    if final.stat().st_size * 8 / max(seconds, 1.0) <= 20_000_000:
        return final
    out = final.with_name("final_sized.mp4")
    subprocess.run([ffmpeg(), "-loglevel", "error", "-y", "-i", str(final), "-c:v", "libx264", "-crf", "19", "-maxrate", "18M", "-bufsize", "36M", "-preset", "slow", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", "-movflags", "+faststart", str(out)], check=True)
    return out


def upload_text(cfg: dict[str, Any]) -> str:
    title = f"{cfg['title']} {cfg['tags'][-1]}"
    credit = "\n".join(cfg.get("credits", []))
    return (f"TITLE ({len(title)} of 100 characters)\n{title}\n\nDESCRIPTION\n{cfg['description']}\n\n{' '.join(cfg['tags'])}\n\nSources:\n" + "\n".join(cfg["sources"]) + "\n\n"
            + (credit + "\n" if credit else "") + cfg.get("made_with", "Computer animation. Narrated with a synthetic voice. Music generated with ACE-Step 1.5.") + "\n\n"
            "IN YOUTUBE STUDIO\n- Show this Short to viewers: Not made for kids.\n- Attributes, AI use: choose Yes (" + cfg.get("ai_note", "the voice and music are AI generated") + "). It does not reduce reach or earnings.\n"
            + (f"\nPINNED COMMENT\n{cfg['pinned']}\n" if cfg.get("pinned") else ""))


def plate_files(folder: Path, doc: dict[str, Any]) -> tuple[Path, Path]:
    image = folder / "plates" / f"{doc['image']}.png"
    if not image.is_file():
        raise SystemExit(f"plate {doc['image']} is not painted yet: run scripts/gen_plates.py")
    return image, image.with_name(image.stem + "_depth.png")


def contact_sheet(film: Path, sheet: Path) -> None:
    subprocess.run([ffmpeg(), "-loglevel", "error", "-y", "-i", str(film), "-vf", "fps=1/4,scale=216:-1,tile=8x2", "-frames:v", "1", str(sheet)], check=True)


async def main_async(a: argparse.Namespace) -> None:
    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    folder = ROOT / "data" / "projects" / f"faceless-{cfg['slug']}"
    (folder / "shots").mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    async with Mcp(["forge-audio", "forge-blender", "forge-assembly"]) as mcp:
        cfg["lines"] = await voices(mcp, cfg, folder)
        clock = Clock(cfg["lines"])
        shots = plan_shots(cfg, clock)
        print(f"film: {clock.end:.1f} s, {len(shots)} shots", flush=True)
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
                        from services.render.plates import plate_still

                        image, depth = plate_files(folder, s["doc"])
                        plate_still(image, depth, out, s["seconds"], FPS, tuple(size), s["doc"], a.at)
                    else:
                        await mcp.call("forge-blender", "render_doc_shot", doc=s["doc"], out_path=str(out), quality="preview" if a.quick else "final", resolution=size, still_at=a.at * s["seconds"])
                    print(f"still {s['index']:2d} {s['doc']['kind']:10s} {time.time() - t:5.1f} s", flush=True)
            return
        files = []
        for s in shots:
            plate = plate_files(folder, s["doc"]) if s["doc"]["kind"] == "plate" else None
            stamp = [plate[0].stat().st_mtime_ns, PLATE_ENGINE] if plate else []  # repainting a plate must re-render its shot
            key = hashlib.sha1(json.dumps([s["doc"], size, FPS, *stamp], sort_keys=True).encode()).hexdigest()[:12]
            out = folder / "shots" / f"s{s['index']:02d}_{key}.mp4"
            if not out.is_file():
                t = time.time()
                if plate:
                    from services.render.plates import render_plate

                    render_plate(plate[0], plate[1], out, s["seconds"], FPS, tuple(size), s["doc"], ffmpeg())
                else:
                    await mcp.call("forge-blender", "render_doc_shot", doc=s["doc"], out_path=str(out), resolution=size, fps=FPS)
                print(f"shot {s['index']:2d} {s['doc']['kind']:10s} {s['seconds']:5.2f} s in {time.time() - t:6.1f} s", flush=True)
            files.append(str(out))
        picture = folder / "picture.mp4"
        await mcp.call("forge-assembly", "assemble", shots=files, out_path=str(picture), transition="cut", crf=15, preset="medium")
        await finish(mcp, cfg, clock, shots, folder, picture, a.out, t0)


async def finish(mcp: Mcp, cfg: dict[str, Any], clock: Clock, shots: list[dict[str, Any]], folder: Path, picture: Path, out_dir: Path, t0: float) -> None:
    score = cfg["score"]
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
    await mcp.call("forge-audio", "mix_shorts", out_path=str(mix), duration=clock.end, voice_clips=[{"path": ln["path"], "start": ln["at"]} for ln in cfg["lines"]],
                   music_mood="tender", cues=cues, ambience=beds, music_plan=[{"t0": 0.0, "t1": clock.end, "mood": "tender", "level": 0.0}],
                   song={"file": score["file"], "level": score["level"], "pieces": pieces}, seed=3)
    muxed = folder / "muxed.mp4"
    await mcp.call("forge-assembly", "mux", video=str(picture), audio=str(mix), out_path=str(muxed))
    w, h = cfg["output"]
    big = folder / "big.mp4"
    subprocess.run([ffmpeg(), "-loglevel", "error", "-y", "-i", str(muxed), "-vf", look_of(cfg, w, h), "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                    "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(big)], check=True)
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
    final = folder / "final.mp4"
    await mcp.call("forge-assembly", "burn_captions", video=str(big), captions=[], words=words, overlays=overlays, font=cfg["font"], out_path=str(final), crf=20)
    final = size_for_upload(final, clock.end)
    report = await mcp.call("forge-assembly", "qc", video=str(final), expect_duration=clock.end)
    out_dir.mkdir(parents=True, exist_ok=True)
    film = out_dir / f"{cfg['slug']}.mp4"
    shutil.copyfile(final, film)
    contact_sheet(film, out_dir / f"{cfg['slug']}_contact_sheet.jpg")
    (out_dir / f"{cfg['slug']}_upload.txt").write_text(upload_text(cfg), encoding="utf-8")
    print(json.dumps({"film": str(film), "seconds": clock.end, "qc": report.get("status"), "minutes": round((time.time() - t0) / 60, 1),
                      "checks": [c for c in report.get("checks", []) if c.get("status") != "pass"]}, indent=1), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", type=Path)
    ap.add_argument("--stills", action="store_true")
    ap.add_argument("--quick", action="store_true", help="preview quality for the stills")
    ap.add_argument("--only", default="")
    ap.add_argument("--at", type=float, default=0.6, help="how far into each shot a still is, 0-1")
    ap.add_argument("--out", type=Path, default=ROOT.parent / "episodes" / "faceless")
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
