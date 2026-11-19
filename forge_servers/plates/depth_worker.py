"""Depth maps with Depth Anything V2 Small, in the Python that has PyTorch. Started by forge_servers.plates.depth with ``-I``.

    python -I depth_worker.py <model folder> <image> [<image> ...]

Writes <name>_depth.png next to each picture, white for near. Only ever loads the local folder: no network.
"""

import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from transformers import AutoImageProcessor, AutoModelForDepthEstimation


def main() -> None:
    folder, images = sys.argv[1], [Path(p) for p in sys.argv[2:]]
    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = AutoImageProcessor.from_pretrained(folder, local_files_only=True)
    model = AutoModelForDepthEstimation.from_pretrained(folder, local_files_only=True).to(device).eval()
    for path in images:
        image = Image.open(path).convert("RGB")
        inputs = processor(images=image, return_tensors="pt").to(device)
        with torch.no_grad():
            depth = model(**inputs).predicted_depth
        depth = torch.nn.functional.interpolate(depth[None], size=image.size[::-1], mode="bicubic", align_corners=False)[0, 0].cpu().numpy()
        low, high = np.percentile(depth, 1), np.percentile(depth, 99)
        normal = np.clip((depth - low) / max(1e-6, high - low), 0.0, 1.0)
        Image.fromarray((normal * 255).astype(np.uint8)).save(path.with_name(path.stem + "_depth.png"))


if __name__ == "__main__":
    main()
