#!/usr/bin/env python3
"""Memory and lamp tests for the Astra 4700. Never starts the motor.

    hwtest.py memory   write a pattern to the scanner's RAM and read it back
    hwtest.py lamp     lamp off, on, off, checking the status bit each time
"""
import ctypes
import fcntl
import os
import sys
import time

from probe import USBDEVFS_CONTROL, Ctrl, control, find, read_register

RAM_SIZE = 0x40000
CHUNK = 0xF000          # a multiple of the 512-byte USB packet
EP_IN, EP_OUT = 0x81, 0x02


class Bulk(ctypes.Structure):
    _fields_ = [("ep", ctypes.c_uint), ("len", ctypes.c_uint),
                ("timeout", ctypes.c_uint), ("data", ctypes.c_void_p)]


USBDEVFS_BULK = (3 << 30) | (ctypes.sizeof(Bulk) << 16) | (ord("U") << 8) | 2
USBDEVFS_CLAIMINTERFACE = (2 << 30) | (4 << 16) | (ord("U") << 8) | 15
USBDEVFS_RELEASEINTERFACE = (2 << 30) | (4 << 16) | (ord("U") << 8) | 16


def bulk(fd, ep, buf):
    return fcntl.ioctl(fd, USBDEVFS_BULK,
                       Bulk(ep, len(buf), 5000, ctypes.addressof(buf)))


def write_register(fd, address, value):
    control(fd, 0x40, 0x83, (ctypes.c_uint8 * 1)(address))
    control(fd, 0x40, 0x85, (ctypes.c_uint8 * 1)(value))


def bulk_header(fd, writing, size):
    data = bytes([1 if writing else 0, 0, 0, 0]) + size.to_bytes(4, "little")
    buf = (ctypes.c_uint8 * 8)(*data)
    fcntl.ioctl(fd, USBDEVFS_CONTROL,
                Ctrl(0x40, 0x04, 0x82, 0, 8, 1000, ctypes.addressof(buf)))


def set_ram_address(fd, address):
    write_register(fd, 0x2B, (address >> 4) & 0xFF)
    write_register(fd, 0x2A, (address >> 12) & 0xFF)


def write_ram(fd, address, data):
    set_ram_address(fd, address)
    control(fd, 0x40, 0x83, (ctypes.c_uint8 * 1)(0x3C))
    for i in range(0, len(data), CHUNK):
        part = data[i:i + CHUNK]
        bulk_header(fd, True, len(part))
        n = bulk(fd, EP_OUT, (ctypes.c_uint8 * len(part)).from_buffer_copy(part))
        if n != len(part):
            sys.exit(f"Short write: {n} of {len(part)} bytes")


def read_ram(fd, address, size):
    # The chip sends two stale bytes first, so ask for two extra and drop them.
    size += 2
    set_ram_address(fd, address)
    control(fd, 0x40, 0x83, (ctypes.c_uint8 * 1)(0x45))
    bulk_header(fd, False, size)
    out = bytearray()
    while len(out) < size:
        want = min(CHUNK, size - len(out))
        buf = (ctypes.c_uint8 * (-(-want // 512) * 512))()
        n = bulk(fd, EP_IN, buf)
        if n == 0:
            sys.exit(f"Read stopped after {len(out)} of {size} bytes")
        out += bytes(buf[:n])
    return bytes(out[2:size])


def memory_test(fd):
    # Same order as the Windows driver's cold start.
    control(fd, 0x40, 0x8C, (ctypes.c_uint8 * 1)(0x84), index=0x10)
    try:
        write_register(fd, 0x38, 0x1E)
        write_register(fd, 0x39, 0xC3)
        got = read_register(fd, 0x4E), read_register(fd, 0x4F)
        print("register write check:", "OK" if got == (0x1E, 0xC3)
              else f"FAILED, read back {got[0]:02x} {got[1]:02x}")
        if got != (0x1E, 0xC3):
            return False
        pattern = bytes(i % 256 for i in range(RAM_SIZE))
        t = time.monotonic()
        write_ram(fd, 0, pattern)
        t1 = time.monotonic()
        back = read_ram(fd, 0, RAM_SIZE)
        t2 = time.monotonic()
    finally:
        # Power-on values, as read by probe.py.
        write_register(fd, 0x38, 0x15)
        write_register(fd, 0x39, 0x18)
    bad = [i for i in range(RAM_SIZE) if back[i] != pattern[i]]
    print(f"RAM test, 256 KiB: write {t1 - t:.2f} s, read {t2 - t1:.2f} s, "
          f"{len(bad)} wrong bytes")
    if bad:
        i = bad[0]
        print(f"first at {i:#x}: wrote {pattern[i:i + 8].hex(' ')}, "
              f"read {back[i:i + 8].hex(' ')}")
    return not bad


def lamp_test(fd):
    ok = True
    for name, value, expected in (("off", 0x07, 0), ("on", 0x17, 4),
                                  ("off", 0x07, 0)):
        write_register(fd, 0x03, value)
        time.sleep(3)
        status = read_register(fd, 0x41)
        match = (status & 4) == expected
        ok = ok and match
        print(f"lamp {name}: status {status:02x}, lamp bit "
              f"{'set' if status & 4 else 'clear'}{'' if match else '  <- unexpected'}")
    return ok


def main():
    tests = {"memory": memory_test, "lamp": lamp_test}
    if len(sys.argv) != 2 or sys.argv[1] not in tests:
        sys.exit(__doc__)
    fd = os.open(find(), os.O_RDWR)
    interface = ctypes.c_uint(0)
    fcntl.ioctl(fd, USBDEVFS_CLAIMINTERFACE, interface)
    try:
        status = read_register(fd, 0x41)
        if status & 1:
            sys.exit("Motor is running, not testing.")
        ok = tests[sys.argv[1]](fd)
        print(f"status after: {read_register(fd, 0x41):02x}")
    finally:
        fcntl.ioctl(fd, USBDEVFS_RELEASEINTERFACE, interface)
        os.close(fd)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
