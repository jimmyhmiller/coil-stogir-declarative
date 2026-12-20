"""Host C ABI check for the same operations as output-atomic.mjs."""
import ctypes as c
import random
import sys
from concurrent.futures import ThreadPoolExecutor


def test(path):
    lib = c.CDLL(path)
    rng = random.Random(42)
    for size in [1, 2, 4, 8]:
        bits = size * 8
        mask = (1 << bits) - 1
        sign = 1 << (bits - 1)
        for k in range(13):
            run = getattr(lib, f"op{size}_{k}")
            run.argtypes = [c.POINTER(c.c_uint64), c.c_uint64, c.c_uint64]
            run.restype = c.c_uint64
            for i in range(256):
                value = rng.getrandbits(64)
                old = value & mask
                arg = value if k == 10 and i & 1 else rng.getrandbits(64)
                x, y = arg & mask, rng.getrandbits(64)
                cell = c.c_uint64(value)
                new = [old + x, old - x, old & x, old | x, old ^ x, x,
                       old if old ^ sign > x ^ sign else x, old if old ^ sign < x ^ sign else x,
                       max(old, x), min(old, x), y if old == x else old, old, x][k]
                actual = run(c.byref(cell), arg, y)
                expected = x if k == 12 else old
                memory = (value & ~mask) | (new & mask)
                if actual != expected or cell.value != memory:
                    raise AssertionError((path, size, k, i, actual, expected, cell.value, memory))

    # ctypes releases the GIL for CDLL calls. Each result must be unique.
    counter = c.c_uint64()
    def add(_):
        return [lib.op8_0(c.byref(counter), 1, 0) for _ in range(10000)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        previous = sorted(n for private in pool.map(add, range(4)) for n in private)
    if previous != list(range(40000)) or counter.value != 40000:
        raise AssertionError("lost updates in concurrent atomic add")
    print(path, "13,312 atomic operations and 40,000 concurrent increments passed")


for path in sys.argv[1:]:
    test(path)
