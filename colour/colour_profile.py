#!/usr/bin/env python3
"""Calculates colour profiles for the Astra 4700 flatbed from two scans of the Corel target.

    colour_profile.py ASTRA.png CANON.pnm

Both scans have to be 300 dpi, 8 bit. Where the patches are is set in ASTRA and CANON below
and has to be adapted to new scans. Writes astra4700-flatbed.icc for 8 bit scans and
astra4700-flatbed-16bit.icc for 16 bit scans, which SANE delivers without gamma. The result
matches the Canon, which is not an exact reference.

A profile consists of one curve per colour, which removes a small rest of stray light, and a
3x3 matrix. Neutral grey stays neutral, because the driver was balanced with a grey card.
Needs the system Python with numpy, and ImageMagick to read the scans.
"""
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
D50 = np.array([0.9642, 1.0, 0.8249])
# sRGB to XYZ, adapted to D50 as profiles require
SRGB = np.array([[0.4360747, 0.3850649, 0.1430804],
                 [0.2225045, 0.7168786, 0.0606169],
                 [0.0139322, 0.0971045, 0.7141733]])
# For each scan: pixels per unit, then in units the left edge and patch width of the grey row,
# its middle height, the left edge and width of the fields, their top edge and height
ASTRA = (2550 / 1091, 51, 25.93, 419, 78, 25.95, 60, 25.6)
CANON = (1763 / 1000, 81, 33.96, 560, 117, 33.95, 84, 33.85)


def patches(path, layout):
    w, h = map(int, subprocess.run(["magick", "identify", "-format", "%w %h", path], check=True,
                                   capture_output=True, text=True).stdout.split())
    raw = subprocess.run(["magick", path, "-depth", "8", "rgb:-"], check=True, capture_output=True).stdout
    image = np.frombuffer(raw, np.uint8).reshape(h, w, 3) / 255
    scale, gx, gw, gy, fx, fw, fy, fh = layout
    places = [(gx + gw * (i + .5), gy) for i in range(24)]
    places += [(fx + fw * (c + .5), fy + fh * (r + .5)) for r in range(12) for c in range(19)]
    out = []
    for x, y in places:
        x, y = round(x * scale), round(y * scale)
        out.append(np.median(image[y - 12:y + 12, x - 12:x + 12].reshape(-1, 3), axis=0))
    return np.array(out)


def srgb_to_linear(v):
    return np.where(v > 0.04045, ((v + 0.055) / 1.055) ** 2.4, v / 12.92)


def to_lab(xyz):
    t = np.maximum(xyz / D50, 0)
    f = np.where(t > 0.008856, np.cbrt(t), 7.787 * t + 16 / 116)
    return np.stack([116 * f[:, 1] - 16, 500 * (f[:, 0] - f[:, 1]), 200 * (f[:, 1] - f[:, 2])], -1)


def model(p, linear):
    offset = np.maximum(p[:3], 0)               # adding light would tint pure black
    m =np.empty((3, 3))
    m[:, 0], m[:, 1] = p[3:6], p[6:9]
    m[:, 2] = D50 - m[:, 0] - m[:, 1]           # equal red, green and blue give neutral grey
    return m, np.maximum((linear - offset) / (1 - offset), 0) @ m.T


def fit(linear, target):
    p = np.concatenate([[0.0, 0.0, 0.0], SRGB[:, 0], SRGB[:, 1]])
    damping = 1e-3

    def errors(q):
        # small pull towards zero offsets, so that they only do what the dark fields need
        return np.concatenate([(to_lab(model(q, linear)[1]) - target).ravel(), 50 * q[:3]])

    e = errors(p)
    for _ in range(200):
        weight = 1 / np.sqrt(1 + (e / 5) ** 2)          # odd fields count less
        jac = np.array([(errors(p + 1e-5 * np.eye(9)[i]) - e) / 1e-5 for i in range(9)]).T
        a = jac.T @ (jac * weight[:, None])
        step = np.linalg.solve(a + damping * np.diag(np.diag(a)), -jac.T @ (weight * e))
        new = errors(p + step)
        if np.log1p((new / 5) ** 2).sum() < np.log1p((e / 5) ** 2).sum():
            p, e, damping = p + step, new, damping / 3
            if np.abs(step).max() < 1e-7:
                break
        else:
            damping *= 4
            if damping > 1e9:
                break
    return p


def write_profile(path, name, matrix, offset, gamma):
    def text(kind, s):
        s = s.encode("ascii") + b"\0"
        if kind == b"text":
            return b"text\0\0\0\0" + s
        return b"desc\0\0\0\0" + struct.pack(">I", len(s)) + s + b"\0" * (4 + 4 + 2 + 1 + 67)

    def xyz(v):
        return b"XYZ \0\0\0\0" + struct.pack(">3i", *(round(float(c) * 65536) for c in v))

    def curve(o):
        x = np.linspace(0, 1, 4096) ** gamma
        y = np.round(np.clip((x - o) / (1 - o), 0, 1) * 65535).astype(">u2")
        return b"curv\0\0\0\0" + struct.pack(">I", len(y)) + y.tobytes()

    tags = [(b"desc", text(b"desc", name)), (b"cprt", text(b"text", "No copyright, use freely")),
            (b"wtpt", xyz(D50))]
    for c, letter in enumerate((b"r", b"g", b"b")):
        tags += [(letter + b"XYZ", xyz(matrix[:, c])), (letter + b"TRC", curve(offset[c]))]
    table, body = b"", b""
    start = 128 + 4 + 12 * len(tags)
    for tag, data in tags:
        data += b"\0" * (-len(data) % 4)
        table += tag + struct.pack(">II", start + len(body), len(data))
        body += data
    size = start + len(body)
    header = struct.pack(">I4sI4s4s4s6H4s4sIIIIII3i4s", size, b"\0" * 4, 0x02400000, b"scnr", b"RGB ",
                         b"XYZ ", 2026, 12, 25, 0, 0, 0, b"acsp", b"\0" * 4, 0, 0, 0, 0, 0, 0,
                         *(round(c * 65536) for c in D50), b"\0" * 4)
    header += b"\0" * (128 - len(header))
    path.write_bytes(header + struct.pack(">I", len(tags)) + table + body)
    print("saved", path)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    linear = patches(sys.argv[1], ASTRA) ** 2.2
    target = to_lab(srgb_to_linear(patches(sys.argv[2], CANON)) @ SRGB.T)

    def report(name, lab, use=slice(None)):
        d = np.sqrt(((lab - target)[use] ** 2).sum(-1))
        print(f"{name:34} middle {np.median(d):4.1f}, worst tenth above {np.percentile(d, 90):4.1f}, "
              f"largest {d.max():4.1f}")

    print("Colour difference from the Canon scan (about 2 is just visible):")
    before = to_lab(linear @ SRGB.T)
    report("without a profile", before)
    p = fit(linear, target)
    p[:3] = np.maximum(p[:3], 0)
    matrix, xyz = model(p, linear)
    after = to_lab(xyz)
    report("with the profile", after)
    # fields the fit has not seen
    held = np.empty_like(after)
    for part in range(6):
        out = np.arange(len(linear)) % 6 == part
        held[out] = to_lab(model(fit(linear[~out], target[~out]), linear[out])[1])
    report("same, fields left out of the fit", held)
    report("grey steps without a profile", before, slice(0, 24))
    report("grey steps with the profile", after, slice(0, 24))
    strong = np.hypot(target[:, 1], target[:, 2]) > 25
    for name, lab in (("without", before), ("with", after)):
        ratio = np.hypot(lab[:, 1], lab[:, 2])[strong] / np.hypot(target[:, 1], target[:, 2])[strong]
        print(f"colourfulness of strong colours {name}: {np.median(ratio):.2f} of the Canon's")
    print("extra stray light removed, R G B in %:", (100 * p[:3]).round(2))
    print("matrix:\n", matrix.round(4))
    write_profile(HERE / "astra4700-flatbed.icc", "UMAX Astra 4700 flatbed, 8 bit", matrix, p[:3], 2.2)
    write_profile(HERE / "astra4700-flatbed-16bit.icc", "UMAX Astra 4700 flatbed, 16 bit linear",
                  matrix, p[:3], 1.0)


if __name__ == "__main__":
    main()
