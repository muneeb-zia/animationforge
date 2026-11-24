"""Before and after on the same frames: one image per reel clip (top row before, bottom row after), and optionally one
side-by-side video per clip for the dev log.

    python scripts/reel_compare.py data/testreel/v0_baseline data/testreel/v1_hands --clip r5_letgo --at 9,10.4,11 --out x.jpg
    python scripts/reel_compare.py BEFORE AFTER --videos OUTDIR        side-by-side MP4s, 1080x960, labelled
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

import cv2
import numpy as np


def frame_at(video: Path, t: float) -> np.ndarray:
    cap = cv2.VideoCapture(str(video))
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
    ok, img = cap.read()
    cap.release()
    if not ok:
        raise SystemExit(f"no frame at {t}s in {video}")
    return img


def compare(before: Path, after: Path, times: list[float], height: int, crop: tuple[float, float, float, float] | None) -> np.ndarray:
    rows = []
    for label, video in (("BEFORE", before), ("AFTER", after)):
        cells = []
        for t in times:
            img = frame_at(video, t)
            if crop:
                h, w = img.shape[:2]
                x0, y0, x1, y1 = crop
                img = img[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
            img = cv2.resize(img, (int(img.shape[1] * height / img.shape[0]), height), interpolation=cv2.INTER_AREA)
            cv2.putText(img, f"{label} {t:.1f}s", (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 0, 0), 4)
            cv2.putText(img, f"{label} {t:.1f}s", (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2)
            cells.append(img)
        rows.append(np.hstack(cells))
    return np.vstack(rows)


def side_by_side(before: Path, after: Path, out: Path, ffmpeg: str) -> None:
    """Before | after, each 540x960, with labels, the after clip's sound (the music of both is the same film)."""
    vf = ("[0:v]scale=540:960,drawbox=x=0:y=0:w=540:h=56:color=black@0.55:t=fill,"
          "drawtext=text='BEFORE':x=18:y=14:fontsize=30:fontcolor=white[a];"
          "[1:v]scale=540:960,drawbox=x=0:y=0:w=540:h=56:color=black@0.55:t=fill,"
          "drawtext=text='AFTER':x=18:y=14:fontsize=30:fontcolor=white[b];[a][b]hstack=inputs=2[v]")
    subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(before), "-i", str(after), "-filter_complex", vf,
                    "-map", "[v]", "-map", "1:a?", "-c:v", "libx264", "-preset", "medium", "-crf", "26", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out)], check=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("before", type=Path)
    ap.add_argument("after", type=Path)
    ap.add_argument("--clip", default="")
    ap.add_argument("--at", default="")
    ap.add_argument("--crop", default="", help="x0,y0,x1,y1 as fractions of the frame")
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--videos", type=Path)
    a = ap.parse_args()
    if a.videos:
        import imageio_ffmpeg

        a.videos.mkdir(parents=True, exist_ok=True)
        for before in sorted(a.before.glob("r*.mp4")):
            after = a.after / before.name
            if after.is_file():
                out = a.videos / f"{before.stem}_before_after.mp4"
                side_by_side(before, after, out, imageio_ffmpeg.get_ffmpeg_exe())
                print(out, f"{out.stat().st_size / 1e6:.1f} MB")
        return
    times = [float(x) for x in a.at.split(",") if x]
    crop = tuple(float(x) for x in a.crop.split(",")) if a.crop else None
    img = compare(a.before / f"{a.clip}.mp4", a.after / f"{a.clip}.mp4", times, a.height, crop)  # type: ignore[arg-type]
    cv2.imwrite(str(a.out), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(a.out)


if __name__ == "__main__":
    main()
