"""Depth maps for painted plates, with Depth Anything V2 Small (the Apache-2.0 checkpoint; Base, Large and Giant are non-commercial).

Runs in tools/music/.venv, which has torch and transformers:

    tools/music/.venv/Scripts/python.exe scripts/depth_maps.py data/projects/faceless-flannan/plates

Writes <name>_depth.png next to each picture, white for near. Pictures that already have one are skipped.
"""

import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from transformers import AutoImageProcessor, AutoModelForDepthEstimation

MODEL = "depth-anything/Depth-Anything-V2-Small-hf"

folder = Path(sys.argv[1])
todo = [p for p in sorted(folder.glob("*.png")) if not p.stem.endswith("_depth") and not p.with_name(p.stem + "_depth.png").is_file()]
if not todo:
    print("nothing to do")
    raise SystemExit
device = "cuda" if torch.cuda.is_available() else "cpu"
processor = AutoImageProcessor.from_pretrained(MODEL)
model = AutoModelForDepthEstimation.from_pretrained(MODEL).to(device).eval()
for path in todo:
    image = Image.open(path).convert("RGB")
    inputs = processor(images=image, return_tensors="pt").to(device)
    with torch.no_grad():
        depth = model(**inputs).predicted_depth
    depth = torch.nn.functional.interpolate(depth[None], size=image.size[::-1], mode="bicubic", align_corners=False)[0, 0].cpu().numpy()
    low, high = np.percentile(depth, 1), np.percentile(depth, 99)
    normal = np.clip((depth - low) / max(1e-6, high - low), 0.0, 1.0)
    Image.fromarray((normal * 255).astype(np.uint8)).save(path.with_name(path.stem + "_depth.png"))
    print(path.name, flush=True)
