#!/usr/bin/env python3
"""Reads the Astra 4700's status registers. Changes no register, moves nothing.

Uses the kernel's usbfs interface directly, so it needs no extra packages.
"""
import ctypes
import fcntl
import os
import sys
from pathlib import Path

VENDOR, PRODUCT = "0638", "0a20"

# The only registers the Windows driver ever reads. Reading others froze the
# scanner until it was power cycled. 0x45 is the bulk data port, so it is left out.
READABLE = (0x41, 0x42, 0x43, 0x44, 0x46, 0x47, 0x48, 0x49, 0x4A, 0x4B, 0x4C,
            0x4D, 0x4E, 0x4F, 0x70, 0x71)


class Ctrl(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_uint8), ("request", ctypes.c_uint8),
        ("value", ctypes.c_uint16), ("index", ctypes.c_uint16),
        ("length", ctypes.c_uint16), ("timeout", ctypes.c_uint32),
        ("data", ctypes.c_void_p),
    ]


# _IOWR('U', 0, struct usbdevfs_ctrltransfer)
USBDEVFS_CONTROL = (3 << 30) | (ctypes.sizeof(Ctrl) << 16) | (ord("U") << 8)


def find():
    for d in Path("/sys/bus/usb/devices").iterdir():
        try:
            if ((d / "idVendor").read_text().strip() == VENDOR
                    and (d / "idProduct").read_text().strip() == PRODUCT):
                bus = int((d / "busnum").read_text())
                dev = int((d / "devnum").read_text())
                return f"/dev/bus/usb/{bus:03}/{dev:03}"
        except (FileNotFoundError, NotADirectoryError):
            pass
    sys.exit(f"Scanner {VENDOR}:{PRODUCT} is not on USB.")


def control(fd, direction, value, buf, index=0):
    fcntl.ioctl(fd, USBDEVFS_CONTROL, Ctrl(
        direction, 0x0C, value, index, len(buf), 1000, ctypes.addressof(buf)))


def read_register(fd, address):
    control(fd, 0x40, 0x83, (ctypes.c_uint8 * 1)(address))
    out = (ctypes.c_uint8 * 1)()
    control(fd, 0xC0, 0x84, out)
    return out[0]


def main():
    node = find()
    print("device", node)
    fd = os.open(node, os.O_RDWR)
    try:
        status = read_register(fd, 0x41)
        print(f"status 0x41 = {status:02x}")
        for bit, name in ((0x01, "motor running"), (0x04, "lamp"),
                          (0x08, "at home"), (0x20, "feed finished"),
                          (0x40, "buffer empty"), (0x80, "initialised")):
            print(f"  {name:14} {'yes' if status & bit else 'no'}")
        for a in READABLE:
            print(f"{a:02x} = ", end="", flush=True)
            print(f"{read_register(fd, a):02x}", flush=True)
    finally:
        os.close(fd)


if __name__ == "__main__":
    main()
