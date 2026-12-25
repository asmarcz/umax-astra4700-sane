#!/usr/bin/env python3
"""Turns a linear 16 bit scan of a slide into a normal 8 bit picture.

    slide.py SCAN.pnm OUTPUT.png X0 Y0 X1 Y1 [levels] [mirror]

The box is the picture without the clear film around it. Without "levels", the picture is
as bright as the slide itself. With it, the brightest part becomes white and the darkest
black, all colours by the same amount, so the colour balance of the film stays.
Needs the system Python with numpy, and ImageMagick to write the PNG.
"""
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from negative import load  # noqa: E402

# What the driver aims at without any film
FULL_LIGHT = 0xE000 / 0xFFFF


def main():
    options = {a for a in sys.argv[3:] if a in ("levels", "mirror")}
    args = [a for a in sys.argv[1:] if a not in options]
    if len(args) != 6:
        sys.exit(__doc__)
    x0, y0, x1, y1 = map(int, args[2:])
    out = load(args[0])[y0:y1, x0:x1] / FULL_LIGHT
    h, w = out.shape[:2]
    inner = out[h // 20:-h // 20, w // 20:-w // 20].reshape(-1, 3)
    for p in (0.5, 50, 99.5):
        print(f"{p:4} % of the pixels are darker than (share of the light, R G B):",
              np.round(np.percentile(inner, p, axis=0), 3).tolist())
    if "levels" in options:
        black = np.percentile(inner.min(axis=1), 0.2)
        white = np.percentile(inner.max(axis=1), 99.7)
        print(f"levels: {black:.4f} becomes black, {white:.3f} becomes white")
        out = (out - black) / (white - black)
    out = np.clip(out, 0, 1) ** (1 / 2.2)
    if "mirror" in options:
        out = out[:, ::-1]
    subprocess.run(["magick", "-size", f"{w}x{h}", "-depth", "16", "-endian", "MSB", "rgb:-",
                    "-depth", "8", "-colorspace", "sRGB", "-density", "1200", args[1]],
                   input=(out * 65535 + 0.5).astype(">u2").tobytes(), check=True)
    print("saved", args[1], f"{w} x {h}")


if __name__ == "__main__":
    main()
