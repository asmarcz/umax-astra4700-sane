"""Reads the patches of the Corel (IT8 layout) target from a 300 dpi scan."""
import subprocess
import sys

import numpy as np

name = sys.argv[1]
w, h = map(int, subprocess.run(["magick", "identify", "-format", "%w %h", name], capture_output=True,
                               text=True, check=True).stdout.split())
raw = subprocess.run(["magick", name, "-depth", "8", "rgb:-"], capture_output=True, check=True).stdout
image = np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(float)
S = 2550 / 1091          # the positions were read from a smaller picture


def patch(cx, cy, r=14):
    x, y = round(cx * S), round(cy * S)
    p = image[y - r:y + r, x - r:x + r].reshape(-1, 3)
    return np.median(p, axis=0), p.std(axis=0), p


def lightness(rgb):
    y = float(((np.asarray(rgb) / 255) ** 2.2 * (0.2126, 0.7152, 0.0722)).sum())
    return 116 * y ** (1 / 3) - 16 if y > 0.008856 else 903.3 * y


print("grey scale:  step  R G B  R-G B-G  lightness  noise")
for i in range(24):
    m, s, _ = patch(51 + 25.93 * (i + 0.5), 419)
    print(f"  {i:2}  {m[0]:4.0f} {m[1]:4.0f} {m[2]:4.0f}   {m[0] - m[1]:+4.0f} {m[2] - m[1]:+4.0f}   "
          f"{lightness(m):5.1f}   {s.mean():.1f}")
print("colour fields (R G B):")
clipped = []
for r, letter in enumerate("ABCDEFGHIJKL"):
    row = []
    for c in range(19):
        m, _, p = patch(78 + 25.95 * (c + 0.5), 60 + 25.6 * (r + 0.5))
        row.append("%3.0f,%3.0f,%3.0f" % tuple(m))
        for k in range(3):
            if (p[:, k] >= 255).mean() > 0.05 or (p[:, k] <= 0).mean() > 0.05:
                clipped.append(f"{letter}{c + 1}:{'RGB'[k]}={m[k]:.0f}")
    print(" ", letter, " ".join(row))
print("cut off at 0 or 255:", " ".join(clipped) or "none")
for label, x, y in (("paper margin left", 18, 250), ("paper margin right", 715, 250), ("grey frame", 45, 430)):
    m = patch(x, y, 10)[0]
    print(label, m)
