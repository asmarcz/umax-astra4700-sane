# SANE driver for the UMAX Astra 4700

Linux driver for the UMAX Astra 4700 flatbed scanner (USB ID `0638:0a20`) and its transparency
unit, the UMAX TPU 4500. It works with XSane, `scanimage` and other SANE programs.

- Flatbed: colour and grey, 100 to 2400 dpi, 8 and 16 bit
- Film: strips, slides and sheets up to 4x5 inch
- The buttons on the scanner are not supported

The driver is made of patches for the `genesys` driver of
[SANE](https://gitlab.com/sane-project/backends). It is installed under its own name,
`astra4700`, next to the drivers your system already has. No existing file is replaced, and
updates of the SANE package do not remove it.

## Install from source

**1. Install SANE and the build tools.**

Arch Linux, Manjaro:

    sudo pacman -S --needed git base-devel autoconf-archive libusb libtiff libxml2 python sane

Debian, Ubuntu:

    sudo apt install git build-essential pkg-config autoconf automake libtool autopoint gettext \
        autoconf-archive libusb-1.0-0-dev libtiff-dev libxml2-dev python3 sane-utils libsane1

**2. Download and build.** This takes a few minutes and needs an internet connection, because
it downloads the matching version of the SANE source.

    git clone https://github.com/asmarcz/umax-astra4700-sane.git
    cd umax-astra4700-sane
    make

**3. Install the driver** and the rule that lets normal users access the scanner:

    sudo make install

Then switch the scanner off, wait about 10 seconds and switch it on again.

Only if the computer uses the power saving tool TLP, which would put the scanner to sleep:

    sudo make install-tlp

**4. Check it.** Close all other scanning programs first, because only one can use the scanner
at a time.

    scanimage -L

The list should contain a line like this (the numbers differ):

    device `astra4700:libusb:003:016' is a UMAX Astra 4700 flatbed scanner

A first scan of the whole glass, which takes one to two minutes:

    scanimage -d "$(scanimage -f '%d%n' | grep astra4700)" --mode Color --resolution 300 \
        --format=png > test.png

In XSane, choose "UMAX Astra 4700" when it asks for the device.

**If the carriage makes a grinding noise or does not stop, switch the scanner off.**

To remove everything again: `sudo make uninstall`

## Scanning

- **Resolution:** the sensor has 1200 dpi. At 2400 dpi only the carriage takes finer steps, so
  files get four times as big for little gain.
- **8 or 16 bit:** 16 bit scans are saved without brightness correction and look very dark.
  That is intended. They are meant for further processing, for example of film.
- **Waiting time:** the lamp has to warm up, for up to about 40 seconds when it is cold.

### Film

1. Lay one of the black film holders on the glass and the transparency unit on top.
2. **Keep the wide slot next to the film opening free.** The driver measures the light there
   before every scan.
3. Lay film with its **shiny side down**, on the glass. Edge text then reads normally when you
   look at the side that goes down. Otherwise the picture comes out mirrored.
4. Choose "Transparency Adapter" as the source. The driver cannot detect whether the unit is
   connected.

Scan areas for the holders, in millimetres:

| Film | Options for `scanimage` |
|---|---|
| Whole film area, 4x5 inch holder | `-l 0 -t 0 -x 101.6 -y 131` |
| 6x9 holder | `-l 4.5 -t 29.5 -x 92.5 -y 59` |
| 35 mm strip | `-l 8.5 -t 12.5 -x 84 -y 29` |
| 5x5 cm slide in the first holder (calculated, not tried) | `-l 29.5 -t 86 -x 42 -y 42.5` |

For example, a colour negative strip in the best quality:

    scanimage -d "$(scanimage -f '%d%n' | grep astra4700)" --source "Transparency Adapter" \
        --mode Color --depth 16 --resolution 1200 -l 8.5 -t 12.5 -x 84 -y 29 > strip.pnm

Two scripts turn such 16 bit scans into finished pictures. They need Python with numpy, and
ImageMagick. The numbers are the left, top, right and bottom edge of the picture in pixels.

    python3 film/negative.py strip.pnm picture.png 200 170 1880 1280
    python3 film/slide.py slide.pnm picture.png 100 100 2600 2600 levels

- `negative.py` turns colour and black-and-white negatives into positives. Four more numbers
  can give an area of clear film between the frames, which makes the colours more accurate.
- `slide.py` with `levels` brightens the picture. Without it, the picture is as dark as the
  slide itself.
- Add `mirror` to either one if the film lay with the wrong side down.

### Advanced options

XSane shows these in its "Advanced options" window. For normal scanning, leave them as they are.
The names in brackets are for `scanimage`.

| Setting | What it does on this scanner |
|---|---|
| Geometry (`-l`, `-t`, `-x`, `-y`) | The scan area, the same as the frame in the preview. |
| Use custom gamma table (`--custom-gamma`) | Replaces the driver's brightness curve with your own. |
| Brightness, Contrast (`--brightness`, `--contrast`) | Only change 8 bit scans. |
| Lamp off time (`--lamp-off-time`) | Minutes until the scanner switches its lamp off, 0 for never. This timer was not tested. The lamp also goes off when the scanning program is closed. |
| Lamp off during scan (`--lamp-off-scan`) | Scans without light, so the picture is practically black. |
| Calibration file (`--calibration-file`) | Where the light measurements are saved. Every scan goes back to the standard file, so there is no point in changing it. |
| Calibration cache expiration time (`--expiration-time`) | Minutes until a saved measurement is too old: 0 measures before every scan, -1 never expires. Only for the flatbed, film measurements never expire. |
| Clear calibration (`--clear-calibration`) | Deletes the saved measurements. The next scan measures again. |
| Force calibration (`--force-calibration`) | Ignores the saved measurements until the program is closed, and does not save the new ones. |
| Ignore internal offsets (`--ignore-internal-offsets`) | Does nothing on this scanner. |

Film measurements are used again for every scan with the same resolution, colour mode, left edge
and width. Before important film scans, use "Clear calibration".

### Colour profile for the flatbed (optional)

Without a profile, strong colours come out about 20% weaker than they should. This command
corrects a finished 8 bit colour scan:

    magick scan.png -strip -profile colour/astra4700-flatbed.icc -intent relative \
        -profile /usr/share/color/icc/colord/sRGB.icc result.png

Use `astra4700-flatbed-16bit.icc` for 16 bit scans. The path of `sRGB.icc` belongs to the
package `colord` and may differ on your system. The profiles do not suit film.

## If something does not work

| Problem | What to do |
|---|---|
| `make install` puts the driver in the wrong folder | Find the right one with `find /usr -name "libsane-genesys.so*"` and run `sudo make install SANE_DIR=/that/folder`. |
| The scanner is not in the list | Close other scanning programs. Check that `lsusb` shows `0638:0a20`. |
| It is only listed with `sudo` | Switch the scanner off and on after installing. |
| It was listed before a system update, but not after it | `make clean`, `make`, `sudo make install` |
| The scanner no longer answers | Switch it off, wait 10 seconds, switch it on. |
| Film scans are black, fail or look striped | Check that the unit is connected and the slot is free. |
| Brightness or colours are suddenly wrong | Use "Clear calibration", or delete `~/.sane/umax-astra-4700.cal`. The next scan measures again. |

To see what the driver is doing: `SANE_DEBUG_ASTRA4700=5 scanimage -L`

## What was tested

One scanner, on Manjaro with SANE 1.4.0. Flatbed in colour at all resolutions and in grey at
300 and 1200 dpi. Film in colour at 300, 1200 and 2400 dpi and in grey at 300 and 1200 dpi,
with all three holders. Other combinations were not tried. On Debian 13, building, installing
and loading the driver was tested, but not scanning.

Known flaw: at 1200 dpi, very dark areas show a faint pattern of fine lines when strongly
enlarged.

## In this repository

| Path | Contents |
|---|---|
| `sane-astra4700.patch` | adds the scanner to SANE's `genesys` driver, for SANE commit `cc4baa3` |
| `separate-backend.patch` | renames the driver, so that it can be installed next to the original |
| `driver/` | configuration files and the access rule |
| `film/`, `colour/` | scripts and profiles described above |
| [`docs/NOTES.md`](docs/NOTES.md) | technical findings: registers, motor, sensor, calibration, geometry |
| `tools/` | scripts that talk to the scanner directly, for experiments |

## Licence

GNU General Public License, version 2 or later, like the SANE driver it is based on. There is
no warranty. UMAX has nothing to do with this project.
