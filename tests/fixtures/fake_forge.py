"""A stand-in for the forge-* servers a documentary Short uses: every tool writes a real file where the real one would, and
answers the way the real one does, through the real manifests (so a tool that lost its capability fails here too).

``FakeRouter`` stands where ``MCPRouter`` stands in a ``StageContext``; ``refuse`` lists plate names whose every take the
take check refuses, ``flag`` plate names the picture check flags.
"""

from __future__ import annotations

import wave
from collections import defaultdict
from pathlib import Path
from typing import Any

from forge_gateway.manifest import load_manifests

MUSIC = {"id": "long_note_four", "file": "songs/long_note_four.mp3", "start": 20.0, "license": "CC-BY-4.0",
         "credit": "\"Long Note Four\" Kevin MacLeod (incompetech.com), licensed under Creative Commons: By Attribution 4.0"}


def _touch(path: str | Path, data: bytes = b"\x00" * 64) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


def _wav(path: str | Path, seconds: float = 0.5) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * int(8000 * seconds))
    return str(p)


class FakeForge:
    def __init__(self, refuse: set[str] | None = None, flag: set[str] | None = None, doubt: set[str] | None = None) -> None:
        self.refuse, self.flag, self.doubt = set(refuse or ()), set(flag or ()), set(doubt or ())
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.count: dict[str, int] = defaultdict(int)

    def tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, args))
        self.count[name] += 1
        fn = getattr(self, f"t_{name}", None)
        if fn is None:
            raise AssertionError(f"the fake forge has no tool {name}")
        return dict(fn(**args))

    def called(self, name: str) -> list[dict[str, Any]]:
        return [a for n, a in self.calls if n == name]

    # forge-audio
    def t_synthesize(self, text: str, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _wav(out_path, 0.3 * len(text.split()))}

    def t_align_words(self, wav_path: str, text: str) -> dict[str, Any]:
        words = [{"text": w, "start": round(0.3 * i, 3), "end": round(0.3 * i + 0.25, 3)} for i, w in enumerate(text.split())]
        return {"seconds": round(0.3 * len(words), 3), "words": words, "heard": 1.0}

    def t_pick_music(self, **_: Any) -> dict[str, Any]:
        return dict(MUSIC)

    def t_write_score(self, name: str, sections: list[dict[str, Any]], **_: Any) -> dict[str, Any]:
        return {"file": f"audio/songs/{name}_score.wav", "bars": len(sections)}

    def t_mix_shorts(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _wav(out_path)}

    def t_voice_over_music(self, **_: Any) -> dict[str, Any]:
        return {"difference_db": 20.0}

    # forge-comfy
    def t_paint_plates(self, plates: list[dict[str, Any]], folder: str, **_: Any) -> dict[str, Any]:
        for p in plates:
            _touch(Path(folder) / f"{p['name']}.png", f"{p['name']} {p['seed']}".encode())
        return {"painted": [p["name"] for p in plates], "kept": [], "metrics": {"seconds": 1.0},
                "models": [{"id": "z-image-turbo", "title": "Z-Image Turbo", "license_class": "permissive"}]}

    def t_animate_plate(self, out_path: str, seed: int, **_: Any) -> dict[str, Any]:
        _touch(out_path, f"take {seed}".encode())
        return {"frames": 49, "metrics": {"seconds": 1.0}}

    # forge-plates
    def t_depth_maps(self, images: list[str]) -> dict[str, Any]:
        return {"made": images}

    def t_check_plates(self, images: list[str]) -> dict[str, Any]:
        return {"plates": [{"name": Path(i).stem, "notes": ["too dark"] if Path(i).stem in self.flag else []} for i in images]}

    def t_plate_sheet(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path)}

    def t_check_take(self, clip: str, image: str) -> dict[str, Any]:
        if Path(image).stem in self.refuse:
            seed = int(Path(clip).read_bytes().split()[-1])
            return {"notes": ["the picture melted"], "badness": 1.0 + (seed % 7) / 10, "doubts": []}
        doubts = ["stripes: its rows ripple 3.2 times the picture's"] if Path(image).stem in self.doubt else []
        return {"notes": [], "badness": 0.1, "doubts": doubts}

    def t_look_for_people(self, clip: str) -> dict[str, Any]:
        return {"available": True, "people": False, "frames": []}

    def t_finish_clip(self, out_path: str, clip: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path, Path(clip).read_bytes())}

    def t_photo_plate(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path), "enlarged": 1.0}

    def t_film_clip(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path)}

    def t_render_plate(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path)}

    def t_lay_weather(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path)}

    def t_health(self) -> dict[str, Any]:
        return {"status": "healthy", "provider_version": "plates-test"}

    # forge-blender
    def t_render_doc_shot(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path)}

    # forge-assembly
    def t_assemble(self, out_path: str, shots: list[str], **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path, b"|".join(Path(s).read_bytes() for s in shots))}

    def t_mux(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path), "duration": 50.0}

    def t_grade(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path)}

    def t_burn_captions(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path)}

    def t_fit_for_upload(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path, b"the finished short")}

    def t_qc(self, **_: Any) -> dict[str, Any]:
        return {"status": "pass", "checks": [], "summary": []}

    def t_contact_sheet(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path)}

    def t_thumbnail(self, out_path: str, **_: Any) -> dict[str, Any]:
        return {"path": _touch(out_path)}


class _Provider:
    def __init__(self, manifest: Any, forge: FakeForge) -> None:
        self.manifest, self.name, self.forge = manifest, manifest.name, forge
        self.license = manifest.license

    async def health(self) -> dict[str, Any]:
        return self.forge.tool("health", {})


class _Registry:
    commercial_mode = True

    def __init__(self, forge: FakeForge) -> None:
        self.providers = {m.name: _Provider(m, forge) for m in load_manifests()}

    def get(self, name: str) -> Any:
        return self.providers.get(name)


class FakeRouter:
    def __init__(self, forge: FakeForge) -> None:
        self.forge = forge
        self.registry = _Registry(forge)

    async def invoke(self, capability: str, payload: dict[str, Any], *, project_id: str | None = None, only: Any = None,
                     exclude: Any = None, use_cache: bool = True) -> dict[str, Any]:
        for name, provider in self.registry.providers.items():
            if only is not None and name not in set(only):
                continue
            spec = provider.manifest.capabilities.get(capability)
            if spec is not None:
                return {**self.forge.tool(spec.tool, payload), "_provider": name}
        raise AssertionError(f"no fake server offers {capability} (only={only})")
