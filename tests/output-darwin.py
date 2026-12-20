"""Run the freestanding Apple ABI tests on Linux with qemu-aarch64.

QEMU user mode takes ELF. Give it program headers for the original Mach-O
segments at their preferred addresses, with the original LC_MAIN entry.
There is no slide, so the linker's pointer values already point at the
right objects. Copy the complete file verbatim after the program headers.
Only the exit syscall in the test's _start uses the Linux ABI. Reject files
that need dyld bindings or chained fixups. This tests the linked machine
code and Apple ABI, and leaves hosted tests to the macOS job.
"""
import struct
import sys
from pathlib import Path


def program_headers(image):
    magic, cpu, _, kind, commands = struct.unpack_from("<5I", image)
    if (magic, cpu, kind) != (0xFEEDFACF, 0x0100000C, 2):
        raise ValueError("expected a linked arm64 Mach-O executable")
    offset = 32
    page = 0x4000
    segments = []
    start = base = None
    for _ in range(commands):
        cmd, size = struct.unpack_from("<II", image, offset)
        if cmd == 0x19:  # LC_SEGMENT_64
            name, addr, length, pos, count, _, prot = struct.unpack_from("<16s4Q2I", image, offset + 8)
            name = name.rstrip(b"\0")
            if name == b"__TEXT":
                base = addr - pos
            if name not in (b"__PAGEZERO", b"__LINKEDIT"):
                flags = (prot & 1) << 2 | (prot & 2) | (prot & 4) >> 2
                if name == b"__DATA_CONST":
                    flags &= ~2  # dyld has finished relocating these
                segments.append(struct.pack("<II6Q", 1, flags, page + pos, addr, addr, count, length, page))
        elif cmd == 0x80000028:  # LC_MAIN
            start, = struct.unpack_from("<Q", image, offset + 8)
        elif cmd in (0x22, 0x80000022):  # LC_DYLD_INFO, LC_DYLD_INFO_ONLY
            if any(struct.unpack_from("<10I", image, offset + 8)[3:8:2]):
                raise ValueError("unexpected dynamic import")
        elif cmd == 0x80000034:  # LC_DYLD_CHAINED_FIXUPS
            raise ValueError("expected ordinary link-time pointer values")
        offset += size
    if base is None or start is None or 64 + 56 * len(segments) > page:
        raise ValueError("invalid static image")
    header = struct.pack("<16sHHI3QI6H", b"\x7fELF\x02\x01\x01", 2, 183, 1,
                         base + start, 64, 0, 0, 64, 56, len(segments), 0, 0, 0)
    return (header + b"".join(segments)).ljust(page, b"\0")


if __name__ == "__main__":
    source, dest = map(Path, sys.argv[1:])
    data = source.read_bytes()
    dest.write_bytes(program_headers(data) + data)
    dest.chmod(0o700)
