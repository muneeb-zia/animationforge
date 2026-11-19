"""The picture critic: Qwen3-VL (Apache 2.0) looks at a plate or a frame and lists what is wrong with it.

Runs in ComfyUI's own Python, which already has torch and a transformers that knows Qwen3-VL, so nothing new is
installed. One JSON job per stdin line, one JSON answer per stdout line; it exits after a short idle so the GPU is free
for the next render.

    {"image": "plates/formation.png", "prompt": "...", "max_new_tokens": 200}  ->  {"ok": true, "text": "...", "took": 4.1}
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time

IDLE_EXIT = float(os.environ.get("CRITIC_IDLE_EXIT", "20"))
MODEL = os.environ.get("CRITIC_MODEL", "")
GPU_GIB = os.environ.get("CRITIC_GPU_GIB", "3.2")


def main() -> None:
    protocol = sys.stdout
    sys.stdout = sys.stderr  # the protocol owns stdout
    import torch
    from PIL import Image
    from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

    if not MODEL or not os.path.isdir(MODEL):
        print(json.dumps({"ready": False, "error": f"CRITIC_MODEL is not a folder: {MODEL!r}"}), file=protocol, flush=True)
        return
    import importlib.util

    # split across GPU and RAM needs `accelerate`; without it the model runs on the CPU (the 2B model alone outgrows a 4 GB card)
    cuda = (torch.cuda.is_available() and os.environ.get("CRITIC_DEVICE") != "cpu"
            and importlib.util.find_spec("accelerate") is not None)
    if cuda:
        model = Qwen3VLForConditionalGeneration.from_pretrained(MODEL, dtype=torch.bfloat16, device_map="auto",
                                                                max_memory={0: f"{GPU_GIB}GiB", "cpu": "12GiB"})
    else:
        torch.set_num_threads(max(1, (os.cpu_count() or 4) - 1))
        model = Qwen3VLForConditionalGeneration.from_pretrained(MODEL, dtype=torch.bfloat16)
    processor = AutoProcessor.from_pretrained(MODEL)
    print(json.dumps({"ready": True, "device": "cuda" if cuda else "cpu"}), file=protocol, flush=True)
    last = [time.time()]

    def watchdog() -> None:
        while True:
            time.sleep(2)
            if time.time() - last[0] > IDLE_EXIT:
                os._exit(0)

    threading.Thread(target=watchdog, daemon=True).start()
    for line in sys.stdin:
        last[0] = float("inf")  # never idle while answering: on the CPU one picture can take minutes
        try:
            job = json.loads(line)
            t0 = time.time()
            image = Image.open(job["image"]).convert("RGB")
            side = int(job.get("side", 768))  # the long side the model sees: more is slower and rarely sees more
            image.thumbnail((side, side))
            messages = [{"role": "user", "content": [{"type": "image", "image": image}, {"type": "text", "text": job["prompt"]}]}]
            inputs = processor.apply_chat_template(messages, tokenize=True, add_generation_prompt=True, return_dict=True,
                                                   return_tensors="pt").to(model.device)
            with torch.inference_mode():
                out = model.generate(**inputs, max_new_tokens=int(job.get("max_new_tokens", 200)), do_sample=False)
            text = processor.batch_decode(out[:, inputs["input_ids"].shape[1]:], skip_special_tokens=True)[0]
            print(json.dumps({"ok": True, "text": text.strip(), "took": round(time.time() - t0, 2)}), file=protocol, flush=True)
        except Exception as exc:  # one bad job must not end the worker
            print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}), file=protocol, flush=True)
        last[0] = time.time()


if __name__ == "__main__":
    main()
