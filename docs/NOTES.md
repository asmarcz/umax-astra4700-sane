# UMAX Astra 4700: technical findings

Read out of the Windows driver (`AS4700.dll` from `Astra4700v14.exe`) by static analysis,
then checked and extended by measurements on one scanner. Names like `FUN_1000a6af` are
the functions in that DLL as Ghidra names them. Neither the DLL nor code from it is part of
this repository.

The Windows driver of the Astra 4750 is for a different scanner (Plustek, GL842). None of
its values apply here.

## Identity

- USB `0638:0a20`, bcdDevice 3.01, chip Genesys GL646. SANE used to list it as unsupported,
  "GL646/GL660 based", a clone of the Avision iVina FB1800.
- Sensor 1200 dpi. The carriage can take steps of 1/2400 inch.
- Scan area 0x9f8 x 0xdb4 at 300 dpi: 8.49 x 11.69 in.

## USB protocol

The request values are those of SANE's `genesys` backend.

| Value | Use |
|---|---|
| 0x83 / 0x84 | select register / read it |
| 0x83 / 0x85 | select register / write it |
| 0x83, up to 64 bytes | write several (register, value) pairs |
| 0x82 + bulk | bulk transfer: port 0x3c writes RAM, port 0x45 reads |
| 0x87 | init, writes 0x04 |
| 0x8c, index 0x10 | cold start only, writes 0x84 |

The RAM address goes in 0x2a:0x2b, in units of 16 bytes. The RAM has 256 KiB. Reading RAM
gives two stale bytes first; reading image data does not.

## What freezes the scanner

After any of these it only answers again when it has been switched off and on. A USB reset
does not help.

- Reading registers other than 0x41-0x4f, 0x70 and 0x71. The Windows driver reads no others.
- Writing register 0x41 (status).
- Probably `mtp-probe`, hence `ENV{MTP_NO_PROBE}="1"` in the udev rule.

USB autosuspend by TLP makes the scanner drop off the bus: `USB_DENYLIST="0638:0a20"`.

## Status register 0x41

| Bit | Meaning |
|---|---|
| 0x01 | motor running |
| 0x04 | the scanner's own lamp is on |
| 0x08 | carriage at home |
| 0x20 | feed finished |
| 0x40 | image buffer empty |
| 0x80 | registers still initialised since power-on |

## Default registers (`FUN_1000a6af`)

    01: 22 38 17 03 48 10 00 0d 0f 11 13
    10: 00 00 00 00 00 00 33 05 30 2a 6a 8a 00 02 10 10
    20: 01 20 08 08 20 00 1b 58 01 ff
    2c: 02 58 88 78 00 10 15 0e 40 00 2a 30 2a f8
    3d: 00 00 00
    52: 13 17 03 07 0b 0f 23 00 c1 00 00 00 00
    60: 00 00 00 00 00 3f 21 00 a1 00 70 80 00 1f

## Sensor

Timing by horizontal resolution:

| Register | up to 600 dpi | 1200 dpi |
|---|---|---|
| 05 bits 7:6 | 0 | 1 |
| 08-0b | 01 03 05 07 | 0b 0d 0f 11 |
| 18 | 2c (2d if the line period is doubled) | 3c |
| 52-57 | 0f 13 17 03 07 0b | 03 07 0b 0f 13 17 |
| 58 | 83 | 2c |

- Shortest line period: 5500 up to 600 dpi, 11000 at 1200 dpi.
- Colour rows at 300 dpi: green sees a line 6 lines after red, blue 12 lines after red.
- 1200 dpi: odd columns see each line 4 lines later than even ones, in SANE stagger
  `{0, 4}`. With 2400 dpi vertically it is 8 lines.

## Analog front end

Wolfson type, written through 0x51 / 0x3a / 0x3b. Reset writes 0x80 to register 4. The
defaults are those of SANE's `WOLFSON_UMAX`:
00=00 01=03 02=05 03=11, 20-22=80, 24-26=00, 28-2a=02.

- Offset (0x20-0x22): higher is darker, about 160 levels of 65535 per step.
- Gain (0x28-0x2a): amplification 0.5 + 0.25 * gain.

## Motor

Base 1200 full steps per inch. Ramp (`FUN_10010f76`), N entries, i from 0:

    base = line_period * ydpi / 1200
    n0, v0 = (4, 0.25) if base > 1400 else (8, 0.125)
    t = max(0, i - n0 + 1) / (N - n0)
    entry[i] = base / ((1 - v0) * t^(5/7) + v0) / 2^step_type, capped at 65535

When the slow-scan flag is set and base >= 2000, the Windows driver skips the ramp and writes
a constant table. Tables go to RAM 0x8000 (up to 600 dpi) or 0x10000 (1200 dpi), 0x100 words
each.

Return home (`FUN_1001124f`): period 1600, 14000 steps, up to 128 ramp entries. Never below
period 350. Gives up after 30 s.

## Geometry

The glass starts 10.6 mm from the first usable sensor pixel and 10.8 mm after home. Measured
with `tools/calibration-sheet.pdf`. A white strip for calibration lies between home and the
glass.

The strip has a V-shaped notch on its home side. The tip is about 21.4 mm from the first usable
sensor pixel and 1.4 mm after home, the notch gets wider towards home and away from the first
pixel. Estimated from a photo of the opened scanner, about ±0.5 mm.

## Flatbed calibration

- Shading RAM 0 holds, for each output pixel, pairs of (dark, 0x2000 * target /
  (white - dark)) for R, G, B. Target 0xfa00.
- **Balance:** the white strip is not neutral, and its light differs from that on the glass.
  The driver corrects the target by position and colour (`astra_4700_flatbed_correction`),
  measured with an 18% grey card. White office paper is no substitute: it contains
  brighteners and is slightly blue.
- **Place on the strip:** the driver skips the first 3.3 mm, then uses 3 mm. Without that, blue
  hits the notch from 600 dpi on, because its row is 1 mm closer to home than red and the
  carriage starts to read after 0.7 mm instead of 1.4 mm. Scans then have a blue line 10.6 mm
  from the left edge.
- **Stray light:** even black areas read 1.5% of the light on a mostly dark page and up to
  about 3% on a white one. The driver removes 1%. Removing 3% turned the darkest six of 24
  grey steps of an IT8 target into plain black.
- **Lamp:** it needs 20-40 s when cold, a few seconds when warm. For the first 18 s its
  brightness jumps by 10-20%, so two equal readings prove nothing. SANE's usual check once
  let a scan start at 57% brightness. The driver waits until six readings, one per second,
  are within 2.5%.
- **Colour:** the driver does not convert to sRGB. Strong colours come out about 20% weaker
  than from a Canon GX2041. The profiles in `colour/` lower the typical colour difference
  from that scanner from 5.8 to 3.6 (Lab), and the worst tenth from above 14 to above 6.
  `colour_profile.py` calculates them from scans of a Corel scanner target (1995, IT8.7/2
  layout) on both scanners. They have to be calculated again if balance or stray light
  settings change. Standard lightness values of the grey steps: Kodak TI-2045.

16 bit scans are linear, so they look dark. 8 bit scans use gamma 2.2.

## Transparency unit (UMAX TPU 4500)

- **Lamp:** bit 0x20 of register 0x03 selects the unit's lamp instead of the scanner's. 0x37
  switches it on, 0x07 off, and 0x77 is used while scanning. The output pins (0x66-0x69) do
  not have to be set first. The lamp bit of register 0x41 stays clear.
- **Detection:** not possible. Register 0x70 reads 31 with and without the unit. The Windows
  driver has a check for bit 0x20 of that register (`FUN_1000f13b`) but never calls it.
- **Calibration:** in a slot of the black film holder, which has to stay free. The carriage
  goes to 67 mm from home, measures the light in the slot, returns home and then scans.
- **White level:** 0xe000 instead of 0xfa00, because bare light over the film is up to 7%
  brighter than in the slot. It then reads 235-244 in 8 bit.

Openings of the holders in millimetres, x from the first usable sensor pixel, y from home:

| Opening | x | y |
|---|---|---|
| Calibration slot, all holders | 47.6-150.5 | 61.8-77.8 |
| First holder, 35 mm strip | 58.7-138.6 | 101.5-126.2 |
| First holder, 5x5 cm slide | 78.7-118.8 | 175.2-215.1 |
| 6x9 holder | 54.0-143.8 | 117.9-173.9 |
| 4x5 inch holder | 47.4-150.8 | 89.2-218.1 |

The driver's film area is x 48.2-149.8, y 88-219 mm. Coordinates in SANE start at its corner.

The Windows driver works differently in two ways: it first looks for the edges of the unit's
window (`FUN_1000a437`: 300 dpi grey, starting 0xd1c steps from home, 0x307 lines, gain 6,
offset 0x50), and it averages white over 30 lines for one film type and 100 for the other
(`FUN_1000ab46`).

## Known flaw: fine lines at 1200 dpi

Neighbouring columns differ by a fixed amount of 20-140 out of 65535, depending on the
colour. It is only visible in dark areas when strongly enlarged. The cause is only partly
known:

- Ruled out: lamp or motor running while black is measured, the narrower reading window of a
  scan, and the chip's arithmetic.
- Black does shift while the middle of the sensor is lit. Odd minus even columns change by
  about -7 (red), +11 (green) and +44 (blue). That explains the error in blue (about +30),
  but not in red (-50 to -140) or green (-20 to -50).

## Not done

- The buttons. They report 1, 2, 4 and 8 on the interrupt endpoint.
- Automatic frame detection for film.

## Tools

The scripts in `tools/` talk to the scanner directly, without SANE. **`motor.py` and
`scan.py` move the carriage.** They were written for the first experiments, with a slower
speed and shorter ways than the Windows driver.

| Script | Use |
|---|---|
| `probe.py` | reads the status registers, changes nothing |
| `hwtest.py` | tests the RAM and the lamp |
| `motor.py` | moves the carriage a short way out and back home |
| `scan.py` | a raw 300 dpi scan without calibration |
| `calibration_sheet.py` | makes a PDF page with known distances |
