#!/usr/bin/env python3
"""Writes calibration-sheet.pdf, an A4 page with known distances for checking the scanner.

All positions are in millimetres from the top left corner of the paper.
"""
from pathlib import Path

W, H = 210, 297
LEFT, RIGHT, TOP, BOTTOM = 15, 195, 15, 282      # the four corner crosses
out = []


def line(x1, y1, x2, y2, width=0.1):
    out.append(f"{width} w {x1:.4f} {y1:.4f} m {x2:.4f} {y2:.4f} l S")


def box(x, y, w, h, *rgb):
    color = " ".join(f"{c:.3f}" for c in rgb)
    out.append(f"{color} rg {x:.4f} {y:.4f} {w:.4f} {h:.4f} re f 0 g")


def text(x, y, size, s):
    s = s.replace("(", r"\(").replace(")", r"\)")
    out.append(f"BT /F {size} Tf 1 0 0 -1 {x:.3f} {y:.3f} Tm ({s}) Tj ET")


def tick_length(mm):
    return 5 if mm % 10 == 0 else 3.5 if mm % 5 == 0 else 2


def horizontal_ruler(y, down):
    line(LEFT, y, RIGHT, y)
    for mm in range(RIGHT - LEFT + 1):
        n = tick_length(mm)
        line(LEFT + mm, y, LEFT + mm, y + (n if down else -n))
        if mm % 10 == 0:
            text(LEFT + mm + 0.4, y + (7 if down else -5.3), 2.4, str(mm))


def vertical_ruler(x, right):
    line(x, TOP, x, BOTTOM)
    for mm in range(BOTTOM - TOP + 1):
        n = tick_length(mm)
        line(x, TOP + mm, x + (n if right else -n), TOP + mm)
        if mm % 10 == 0 and 10 <= mm <= BOTTOM - TOP - 10:
            text(x + (5.4 if right else -9.2), TOP + mm + 0.8, 2.4, str(mm))


horizontal_ruler(TOP, True)
horizontal_ruler(BOTTOM, False)
vertical_ruler(LEFT, True)
vertical_ruler(RIGHT, False)

for x in (LEFT, W / 2, RIGHT):
    for y in (TOP, H / 2, BOTTOM):
        line(x - 5, y, x + 5, y, 0.2)
        line(x, y - 5, x, y + 5, 0.2)

text(32, 36, 7, "TOP LEFT")
text(32, 43, 3.6, "UMAX Astra 4700 calibration sheet - print at 100 % (actual size), not 'fit to page'")
text(32, 49, 3.2, "Crosses: 180 mm apart across, 267 mm down. Paper edge to the first cross: 15 mm.")

line(55, 60, 155, 60, 0.3)
line(55, 57, 55, 63, 0.3)
line(155, 57, 155, 63, 0.3)
text(56, 66.5, 3.2, "Measure with a ruler: 100 mm across. I measured: __________ mm")
line(178, 65, 178, 265, 0.3)
line(175, 65, 181, 65, 0.3)
line(175, 265, 181, 265, 0.3)
text(110, 260, 3.2, "200 mm down. I measured: ________ mm")

# Slanted lines show colour fringes and an odd/even shift much better than straight ones.
text(32, 76, 3, "slanted lines")
for i in range(11):
    line(32 + 4 * i, 78, 34 + 4 * i, 108, 0.15)
    line(84, 78 + 3 * i - 0.5, 126, 80 + 3 * i - 0.5, 0.15)

text(32, 120, 3, "line pairs: line width in mm")
x = 32
for width in (0.5, 0.25, 0.17, 0.127, 0.085):
    text(x, 125, 2.6, f"{width:g}")
    for i in range(int(9 / width)):
        if i % 2 == 0:
            line(x + i * width + width / 2, 127, x + i * width + width / 2, 136, width)
            line(x + 11, 127 + i * width + width / 2, x + 20, 127 + i * width + width / 2, width)
    x += 26

text(32, 160, 3, "grey steps: percent black")
for i in range(11):
    box(32 + 12 * i, 162, 12, 14, *[1 - i / 10] * 3)
    text(33 + 12 * i, 180, 2.6, str(i * 10))

text(32, 190, 3, "colours")
for i, rgb in enumerate(((1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 1, 1), (1, 0, 1), (1, 1, 0),
                         (.85, .65, .5), (.45, .3, .2), (.35, .5, .25), (.35, .5, .7))):
    box(32 + 13 * i, 192, 12, 14, *rgb)

text(32, 217, 3, "solid black, for the darkest level")
box(32, 219, 60, 20, 0, 0, 0)
text(100, 217, 3, "blank paper, for the white level")

scale = 72 / 25.4
stream = f"{scale:.6f} 0 0 {-scale:.6f} 0 {H * scale:.4f} cm\n" + "\n".join(out)
objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W * scale:.4f} {H * scale:.4f}] "
    "/Contents 4 0 R /Resources << /Font << /F 5 0 R >> >> >>",
    f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
]
pdf = "%PDF-1.4\n"
offsets = []
for n, body in enumerate(objects, 1):
    offsets.append(len(pdf))
    pdf += f"{n} 0 obj\n{body}\nendobj\n"
xref = len(pdf)
pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
pdf += "".join(f"{o:010} 00000 n \n" for o in offsets)
pdf += f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"

path = Path(__file__).resolve().parent / "calibration-sheet.pdf"
path.write_bytes(pdf.encode("latin-1"))
print(path)
