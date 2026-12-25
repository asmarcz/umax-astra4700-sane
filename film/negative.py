#!/usr/bin/env python3
"""Turns a linear 16 bit scan of a colour or black-and-white negative into a positive picture.

    negative.py SCAN.pnm OUTPUT.png X0 Y0 X1 Y1 [BASE_X0 BASE_Y0 BASE_X1 BASE_Y1] [mirror]

"mirror" is for film that lay with the wrong side down.

The first box is one frame. The second one is clear film between or beside the frames; it
gives the density (and colour) of the film base. Without it, the clearest part of the frame is used.
Needs the system Python with numpy, and ImageMagick to write the PNG.
"""
import subprocess
import sys

import numpy as np

FILM_CONTRAST = 0.6     # density added per tenfold exposure, usual for negatives


def load(path):
    data = open(path, "rb").read()
    pos, fields = 2, []
    while len(fields) < 3:
        end = data.index(b"\n", pos + 1)
        row = data[pos:end].strip()
        if row and not row.startswith(b"#"):
            fields += [int(v) for v in row.split()]
        pos = end
    w, h, peak = fields
    if peak != 65535:
        sys.exit("The scan has to be 16 bit.")
    channels = {b"P5": 1, b"P6": 3}[data[:2]]       # grey or colour
    return np.frombuffer(data, ">u2", w * h * channels, pos + 1).reshape(h, w, channels) / 65535.0


def main():
    mirror = "mirror" in sys.argv
    if mirror:
        sys.argv.remove("mirror")
    if len(sys.argv) not in (7, 11):
        sys.exit(__doc__)
    image = load(sys.argv[1])
    channels = image.shape[2]
    x0, y0, x1, y1 = map(int, sys.argv[3:7])
    frame = np.maximum(image[y0:y1, x0:x1], 1e-4)
    if len(sys.argv) == 11:
        a, b, c, d = map(int, sys.argv[7:11])
        base = np.median(image[b:d, a:c].reshape(-1, channels), axis=0)
    else:
        base = np.percentile(frame.reshape(-1, channels), 99.8, axis=0)
    print("film base (share of the light, R G B):", np.round(base, 3))

    density = np.log10(base / frame)
    print("density range 1 %..99 %:", np.round(np.percentile(density.reshape(-1, channels), [1, 99], axis=0), 2)
          .tolist())
    scene = 10 ** (density / FILM_CONTRAST)
    # Ignore the outer 5 % when looking for black and white: holder shadows, dust.
    h, w = scene.shape[:2]
    inner = scene[h // 20:-h // 20, w // 20:-w // 20].reshape(-1, channels)
    black, white = np.percentile(inner, [0.3, 99.5], axis=0)
    scene = np.clip((scene - black) / (white - black), 0, 1)
    # one brightness for all colours, so that the balance stays: put the median at middle grey
    middle = np.median(scene[h // 20:-h // 20, w // 20:-w // 20].mean(axis=2))
    power = float(np.clip(np.log(0.18) / np.log(max(middle, 1e-3)), 0.6, 1.6))
    out = np.clip(scene ** power, 0, 1) ** (1 / 2.2)
    print(f"median brightness {middle:.3f}, tone power {power:.2f}")
    if mirror:
        out = out[:, ::-1]
    raw = (out * 65535 + 0.5).astype(">u2").tobytes()
    subprocess.run(["magick", "-size", f"{w}x{h}", "-depth", "16", "-endian", "MSB",
                    "rgb:-" if channels == 3 else "gray:-",
                    "-depth", "8", "-colorspace", "sRGB" if channels == 3 else "Gray", "-density", "1200", sys.argv[2]],
                   input=raw, check=True)
    print("saved", sys.argv[2], f"{w} x {h}")


if __name__ == "__main__":
    main()
