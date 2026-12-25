#!/usr/bin/env python3
"""First raw scan for the Astra 4700. MOVES THE CARRIAGE.

    scan.py [LINES] [OUTPUT]    300 dpi colour, full width, from the home position

No calibration and no colour alignment: the raw lines are saved as they arrive.
LINES defaults to 600 (2 inches). The carriage goes back home afterwards.
Every value comes from the Windows driver (see NOTES.md).
"""
import ctypes
import fcntl
import os
import sys
import time

import motor
from hwtest import (CHUNK, EP_IN, USBDEVFS_CLAIMINTERFACE,
                    USBDEVFS_RELEASEINTERFACE, bulk, bulk_header, write_ram,
                    write_register)
from probe import control, find, read_register

WIDTH = 2552
BYTES_PER_LINE = WIDTH * 3
COLOUR_LINES = 12           # extra lines, so that all three colours are complete
MAX_LINES = 900             # 3 inches, far from the end of the glass

BUFFER_EMPTY, FEED_DONE = 0x40, 0x20

# What the Windows driver changes from its defaults for 300 dpi colour.
SCAN_REGISTERS = {
    0x01: 0x02, 0x02: 0x11, 0x03: 0x57, 0x04: 0x13, 0x05: 0x08, 0x08: 0x01,
    0x09: 0x03, 0x0A: 0x05, 0x0B: 0x07, 0x17: 0x05, 0x18: 0x2C, 0x1A: 0x00,
    0x1B: 0x00, 0x21: 0x80, 0x22: 0x20, 0x23: 0x20, 0x24: 0x80, 0x2C: 0x01,
    0x2D: 0x2C, 0x31: 0x0A, 0x32: 0x13, 0x33: 0xFA, 0x34: 0x20, 0x35: 0x00,
    0x36: 0x1D, 0x37: 0xEA, 0x38: 0x2A, 0x39: 0xF8, 0x3D: 0x00, 0x3E: 0x00,
    0x3F: 0x01, 0x52: 0x0F, 0x53: 0x13, 0x54: 0x17, 0x55: 0x03, 0x56: 0x07,
    0x57: 0x0B, 0x58: 0x83, 0x60: 0x00, 0x61: 0x00, 0x62: 0x05, 0x63: 0x5F,
    0x64: 0x00, 0x65: 0x02, 0x66: 0x01, 0x6A: 0x40, 0x6B: 0xFF}

# Register, value pairs for the analog front end, in the driver's order.
FRONT_END = ((0x04, 0x80), (0x02, 0x05), (0x28, 0x02), (0x20, 0x80),
             (0x29, 0x02), (0x21, 0x80), (0x2A, 0x02), (0x22, 0x80))

SCAN_TABLE, FEED_TABLE = 0x8000, 0x8100     # RAM addresses, in words
GAMMA_TABLES = (0x9000, 0xA000, 0xB000)


def scan_registers(lines):
    total = lines + COLOUR_LINES
    return motor.DEFAULTS | SCAN_REGISTERS | {
        0x25: total >> 16 & 0xFF, 0x26: total >> 8 & 0xFF, 0x27: total & 0xFF}


def write_front_end(fd, address, value):
    motor.write_pairs(fd, bytes((0x51, address, 0x3A, 0, 0x3B, value)))


def feed_ramp():
    # Not used while the feed distance is 1, but the driver always writes it.
    # Feeds run in half steps, so the times are half of the full-step ones.
    base = 420
    return [int(base / ((1 - 0.125) * (max(0, i - 7) / 247) ** (5 / 7) + 0.125) / 2)
            for i in range(255)]


def prepare(fd, lines):
    for address, value in FRONT_END:
        write_front_end(fd, address, value)
    write_ram(fd, FEED_TABLE, motor.pack_ramp(feed_ramp()))
    write_ram(fd, SCAN_TABLE, motor.pack_ramp([1375] * 128))
    for address in GAMMA_TABLES:
        write_ram(fd, address, motor.pack_ramp(range(4096)))
    motor.write_registers(fd, scan_registers(lines))


def start(fd):
    motor.write_pairs(fd, bytes((0x03, 0x57, 0x01, 0x03, 0x0F, 0x00)))


def stop(fd):
    motor.write_pairs(fd, bytes((0x01, 0x02, 0x03, 0x57)))


def read_lines(fd, size, limit=5):
    deadline = time.monotonic() + limit
    while read_register(fd, 0x41) & BUFFER_EMPTY:
        if time.monotonic() > deadline:
            raise TimeoutError("no image data arrived")
        time.sleep(0.01)
    out = bytearray()
    while len(out) < size:
        want = min(CHUNK, size - len(out))
        control(fd, 0x40, 0x83, (ctypes.c_uint8 * 1)(0x45))
        bulk_header(fd, False, want)
        got = 0
        while got < want:
            buf = (ctypes.c_uint8 * (-(-(want - got) // 512) * 512))()
            n = bulk(fd, EP_IN, buf)
            if n == 0:
                raise TimeoutError(f"data stopped after {len(out)} of {size} bytes")
            out += bytes(buf[:n])
            got += n
    return bytes(out[:size])


def wait_stopped(fd, limit=5):
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        status = read_register(fd, 0x41)
        if not status & motor.MOTOR and status & FEED_DONE:
            return True
        time.sleep(0.01)
    return False


def scan(fd, lines):
    if not read_register(fd, 0x41) & motor.HOME:
        sys.exit("Carriage is not at home. Run 'motor.py home' first.")
    size = (lines + COLOUR_LINES) * BYTES_PER_LINE
    data = b""
    prepare(fd, lines)
    begin = time.monotonic()
    try:
        start(fd)
        data = read_lines(fd, size)
        print(f"{len(data)} bytes in {time.monotonic() - begin:.1f} s", flush=True)
    finally:
        # Always runs, so an error or Ctrl-C cannot leave the motor going.
        stop(fd)
        if not wait_stopped(fd):
            motor.stop(fd)
            print("motor did not report idle, power removed")
        distance = (lines + COLOUR_LINES) * 4 + 64
        motor.home(fd, steps=distance + 1000, limit=12)
    return data


def main():
    lines = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    output = sys.argv[2] if len(sys.argv) > 2 else "scan.ppm"
    if not 1 <= lines <= MAX_LINES:
        sys.exit(f"LINES must be 1 to {MAX_LINES}")
    fd = os.open(find(), os.O_RDWR)
    interface = ctypes.c_uint(0)
    fcntl.ioctl(fd, USBDEVFS_CLAIMINTERFACE, interface)
    try:
        if read_register(fd, 0x41) & motor.MOTOR:
            sys.exit("Motor is already running.")
        data = scan(fd, lines)
        print(f"status after: {read_register(fd, 0x41):02x}")
    finally:
        fcntl.ioctl(fd, USBDEVFS_RELEASEINTERFACE, interface)
        os.close(fd)
    with open(output, "wb") as f:
        f.write(b"P6 %d %d 255\n" % (WIDTH, len(data) // BYTES_PER_LINE) + data)
    print("saved", output)


if __name__ == "__main__":
    main()
