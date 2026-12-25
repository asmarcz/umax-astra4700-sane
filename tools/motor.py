#!/usr/bin/env python3
"""First motor test for the Astra 4700. MOVES THE CARRIAGE.

    motor.py show      print what would be sent, touch nothing
    motor.py forward   from home, 300 steps (6.35 mm) out, slowly
    motor.py home      back to the home sensor, at most 1000 steps (21 mm)

Every value comes from the Windows driver (see NOTES.md), with two exceptions for
safety: the forward move runs at half the driver's speed, and the way home is
limited to 1000 steps instead of 14000.
"""
import ctypes
import fcntl
import os
import sys
import time

from hwtest import (USBDEVFS_CLAIMINTERFACE, USBDEVFS_RELEASEINTERFACE,
                    write_ram, write_register)
from probe import USBDEVFS_CONTROL, Ctrl, find, read_register

DEFAULTS = {}
for start, values in (
        (0x01, "22 38 17 03 48 10 00 0d 0f 11 13"),
        (0x10, "00 00 00 00 00 00 33 05 30 2a 6a 8a 00 02 10 10"),
        (0x20, "01 20 08 08 20 00 1b 58 01 ff"),
        (0x2C, "02 58 88 78 00 10 15 0e 40 00 2a 30 2a f8"),
        (0x3D, "00 00 00"),
        (0x52, "13 17 03 07 0b 0f 23 00 c1 00 00 00 00"),
        (0x60, "00 00 00 00 00 3f 21 00 a1 00 70 80 00 1f")):
    for i, v in enumerate(bytes.fromhex(values)):
        DEFAULTS[start + i] = v

RAMP_STEPS = 128
RAMP_ADDRESS = 0x10000      # ramp table 0 while register 05 is 0x48
MOTOR, HOME = 0x01, 0x08
HOME_LIMIT = 1000


def ramp(period, ydpi=1200):
    base = int(period * ydpi / 1200)
    n0, v0 = (4, 0.25) if base > 1400 else (8, 0.125)
    table = []
    for i in range(RAMP_STEPS):
        t = max(0, i - n0 + 1) / (RAMP_STEPS - n0)
        speed = (1 - v0) * t ** (5 / 7) + v0
        table.append(min(65535, int(period * ydpi / 1200 / speed)))
    return table


def feed_registers(steps):
    feed = steps - 2 * RAMP_STEPS
    return {0x21: RAMP_STEPS, 0x3D: feed >> 16 & 0xFF, 0x3E: feed >> 8 & 0xFF,
            0x3F: feed & 0xFF}


def forward_registers(steps=300):
    return DEFAULTS | feed_registers(steps) | {0x02: 0x30, 0x65: 0, 0x6C: 0}


def home_registers(period=1600, steps=14000):
    return DEFAULTS | feed_registers(steps) | {
        0x02: 0x34, 0x18: 0x10, 0x38: period >> 8, 0x39: period & 0xFF,
        0x62: 0, 0x63: 0, 0x66: 0, 0x6C: 0, 0x6D: 0x54}


def pack(registers):
    return bytes(x for a in sorted(registers) for x in (a, registers[a]))


def pack_ramp(table):
    return b"".join(v.to_bytes(2, "little") for v in table)


def write_pairs(fd, data):
    """Write (register, value) pairs in the given order, 32 pairs at a time."""
    for i in range(0, len(data), 64):
        part = data[i:i + 64]
        buf = (ctypes.c_uint8 * len(part))(*part)
        fcntl.ioctl(fd, USBDEVFS_CONTROL, Ctrl(
            0x40, 0x04, 0x83, 0, len(part), 1000, ctypes.addressof(buf)))


def write_registers(fd, registers):
    time.sleep(0.02)
    write_pairs(fd, pack(registers))
    time.sleep(0.02)


def stop(fd):
    write_register(fd, 0x0F, 0)
    write_register(fd, 0x02, DEFAULTS[0x02] & ~0x10)    # motor power off


def move(fd, name, registers, table, limit, finished):
    write_ram(fd, RAMP_ADDRESS, pack_ramp(table))
    time.sleep(0.01)
    write_registers(fd, registers)
    start = time.monotonic()
    done = False
    last = None
    try:
        write_register(fd, 0x0F, 1)
        time.sleep(0.05)
        while time.monotonic() - start < limit:
            status = read_register(fd, 0x41)
            if status != last:
                print(f"  {time.monotonic() - start:6.2f} s  status {status:02x}",
                      flush=True)
                last = status
            if finished(status):
                done = True
                break
            time.sleep(0.01)
    finally:
        if not done:
            stop(fd)
            print(f"{name}: STOPPED, not finished after "
                  f"{time.monotonic() - start:.1f} s")
    if done:
        print(f"{name}: finished in {time.monotonic() - start:.2f} s")
        write_registers(fd, DEFAULTS)
    return done


def forward(fd):
    if not read_register(fd, 0x41) & HOME:
        sys.exit("Carriage is not at home. Run 'motor.py home' first.")
    write_registers(fd, DEFAULTS)
    ok = move(fd, "forward", forward_registers(), ramp(2250), 6,
              lambda s: not s & MOTOR)
    away = not read_register(fd, 0x41) & HOME
    print("left the home sensor:", "yes" if away else "NO")
    return ok and away


def home(fd, steps=HOME_LIMIT, limit=6):
    if read_register(fd, 0x41) & HOME:
        print("Already at home.")
        return True
    return move(fd, "home", home_registers(steps=steps), ramp(1600), limit,
                lambda s: s & HOME and not s & MOTOR)


def show():
    for name, registers, table in (
            ("forward", forward_registers(), ramp(2250)),
            ("home", home_registers(steps=HOME_LIMIT), ramp(1600))):
        print(name, "registers changed from default:",
              {f"{a:02x}": f"{v:02x}" for a, v in registers.items()
               if v != DEFAULTS[a]})
        print(f"  ramp {table[0]} -> {table[-1]}")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("show", "forward", "home"):
        sys.exit(__doc__)
    if sys.argv[1] == "show":
        return show()
    fd = os.open(find(), os.O_RDWR)
    interface = ctypes.c_uint(0)
    fcntl.ioctl(fd, USBDEVFS_CLAIMINTERFACE, interface)
    try:
        if read_register(fd, 0x41) & MOTOR:
            sys.exit("Motor is already running.")
        ok = {"forward": forward, "home": home}[sys.argv[1]](fd)
    finally:
        fcntl.ioctl(fd, USBDEVFS_RELEASEINTERFACE, interface)
        os.close(fd)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
