"""Exact-width integer results shared by the native and Node test runners."""
from ctypes import CDLL, POINTER, c_uint64
from pathlib import Path
import random
import struct
import sys

MAX = 2**64 - 1


def signed(x, w=64):
    return (x ^ (1 << (w - 1))) - (1 << (w - 1))


def results(x, y, w):
    mask = 2**w - 1
    n = x & mask
    r = y % w
    bits = bin(n)[2:].zfill(w)
    yield signed(n, w)
    yield n
    yield w - n.bit_length()
    yield w if n == 0 else (n & -n).bit_length() - 1
    yield bits.count("1")
    yield int(bits[::-1], 2)
    yield (n << r | n >> (w - r)) & mask
    yield (n >> r | n << (w - r)) & mask
    # For widths below 64, cir.ops compares the sign- or zero-extended
    # result with the *wrapped* full-word operation on the original values.
    sx, sy = signed(x), signed(y)
    for u, s in zip((x + y, x - y, x * y), (sx + sy, sx - sy, sx * sy)):
        if w == 64:
            yield not 0 <= u <= MAX
            yield not -(2**63) <= s < 2**63
        else:
            yield u & mask != u & MAX
            yield signed(u & mask, w) & MAX != u & MAX
    yield int.from_bytes(n.to_bytes(w // 8, "big"), "little") if w % 8 == 0 else 0


def arithmetic(x, y):
    sx, sy = signed(x), signed(y)
    q = abs(sx) // abs(sy) if y else 0
    q *= -1 if (sx < 0) != (sy < 0) else 1
    words = [sx * sy >> 64, x * y >> 64, q, sx - sy * q, x // y if y else 0, x % y if y else x]
    for n in range(1, 9):
        storage = bytearray(struct.pack("<2Q", y, y))
        storage[3:3+n] = struct.pack("<Q", x)[:n]
        v = x & ((1 << (8*n)) - 1)
        words.extend((*struct.unpack("<2Q", storage), v, signed(v, 8*n)))
    return words


def write(file):
    rng = random.Random(1024)
    edge = [0, 1, 2, 3, 7, 8, 31, 32, 63, 64, 65, 127, 256, 2**32-1,
            2**63-1, 2**63, 2**63+1, MAX-1, MAX]
    pairs = [(x, y) for x in edge for y in edge]
    for w in range(1, 65):
        pairs.extend([(2**w-1, 1), (2**(w-1)-1, 1), (1 << (w-1), MAX)])
    pairs.extend((rng.getrandbits(64), rng.getrandbits(64)) for _ in range(1024))
    with file.open("wb") as out:
        for x, y in pairs:
            row = [x, y, *arithmetic(x, y)]
            for w in range(1, 65):
                row.extend(results(x, y, w))
            out.write(struct.pack("<1000Q", *(v & MAX for v in row)))


def compare(file, library):
    functions = []
    lib = CDLL(str(Path(library).resolve()))
    buf = (c_uint64 * 38)()
    for w in range(65):
        f = getattr(lib, f"width{w}" if w else "arithmetic")
        f.argtypes = [POINTER(c_uint64), c_uint64, c_uint64]
        f.restype = None
        functions.append(f)
    for x, y, *expected in struct.iter_unpack("<1000Q", file.read_bytes()):
        offset = 0
        for w, f in enumerate(functions):
            size = 38 if w == 0 else 14 if w % 8 else 15
            f(buf, x, y)
            if buf[:size] != expected[offset:offset+size]:
                i = next(j for j in range(size) if buf[j] != expected[offset+j])
                raise AssertionError((library, f.__name__, x, y, i, buf[i], expected[offset+i]))
            offset += 15 if w else 38
    print(f"{library} passed all integer widths")


if __name__ == "__main__":
    path = Path(sys.argv[1])
    if len(sys.argv) == 2:
        write(path)
    else:
        for library in sys.argv[2:]:
            compare(path, library)
