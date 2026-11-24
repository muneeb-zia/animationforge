"""The acting voice engine's process: Chatterbox (MIT) in its own Python, because it pins torch and old numpy.

forge-audio (Python 3.13, no torch) starts this on the first emotional line and talks to it over stdin/stdout, one JSON
line each way. It exits by itself after a short idle, because the render that follows needs the video memory back.

    {"text": "...", "ref": "voices/mimi.wav", "out": "x.wav", "exaggeration": 0.9, "cfg_weight": 0.3, "temperature": 0.8,
     "seed": 7, "tag": "[surprised]"}  ->  {"ok": true, "seconds": 1.8, "took": 4.2, "sr": 24000}

``VOICE_MODEL`` picks the model: ``standard`` (Chatterbox, acted with ``exaggeration`` and ``cfg_weight``) or ``turbo``
(Chatterbox Turbo: twice as fast in less video memory, measured 2026-11-24, and acted with a feeling tag such as
``[whispering]`` or ``[sigh]`` in front of the line instead; it ignores exaggeration and cfg_weight).
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
IDLE_EXIT = float(os.environ.get("VOICE_IDLE_EXIT", "6"))


def main() -> None:
    # the protocol owns stdout: everything a library prints goes to stderr instead
    protocol = sys.stdout
    sys.stdout = sys.stderr
    import soundfile as sf
    import torch

    device = "cuda" if torch.cuda.is_available() and os.environ.get("VOICE_DEVICE") != "cpu" else "cpu"
    turbo = os.environ.get("VOICE_MODEL") == "turbo"
    if turbo:
        from chatterbox.tts_turbo import ChatterboxTurboTTS
        model = ChatterboxTurboTTS.from_pretrained(device=device)
    else:
        from chatterbox.tts import ChatterboxTTS
        model = ChatterboxTTS.from_pretrained(device=device)
    print(json.dumps({"ready": True, "device": device, "sr": model.sr, "model": "turbo" if turbo else "standard"}),
          file=protocol, flush=True)
    last = [time.time()]

    def watchdog() -> None:
        while True:
            time.sleep(2)
            if time.time() - last[0] > IDLE_EXIT:
                os._exit(0)

    threading.Thread(target=watchdog, daemon=True).start()
    for raw in sys.stdin:
        last[0] = time.time() + 3600  # no idling out in the middle of a line
        try:
            job = json.loads(raw)
            torch.manual_seed(int(job.get("seed", 7)))
            t0 = time.time()
            if turbo:
                tag = str(job.get("tag") or "")
                wav = model.generate(f"{tag} {job['text']}" if tag else str(job["text"]), audio_prompt_path=str(job["ref"]),
                                     temperature=float(job.get("temperature", 0.8)))
            else:
                wav = model.generate(str(job["text"]), audio_prompt_path=str(job["ref"]),
                                     exaggeration=float(job.get("exaggeration", 0.5)), cfg_weight=float(job.get("cfg_weight", 0.5)),
                                     temperature=float(job.get("temperature", 0.8)))
            x = wav.squeeze().cpu().numpy()
            sf.write(str(job["out"]), x, model.sr)
            reply = {"ok": True, "seconds": round(len(x) / model.sr, 3), "took": round(time.time() - t0, 2), "sr": model.sr}
        except Exception as exc:  # one bad line must not take the engine down
            reply = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:400]}
        print(json.dumps(reply), file=protocol, flush=True)
        last[0] = time.time()


if __name__ == "__main__":
    main()
