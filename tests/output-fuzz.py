"""Check one shared library against the CIR interpreter in a fresh process."""
import ctypes as ct
from pathlib import Path
import struct
import sys

_, library, path, start, count = sys.argv
module = ct.CDLL(str(Path(library).resolve()))
memory = ct.create_string_buffer(512)
rows = Path(path).read_bytes()
assert len(rows) == 600 * 3 * int(count)
for program in range(int(count)):
    seed = int(start) + program
    function = getattr(module, f"seed{seed}")
    function.restype = ct.c_uint64
    function.argtypes = [ct.c_uint64] * 10
    for trial in range(3):
        i = (program * 3 + trial) * 600
        args = list(struct.unpack_from("<10Q", rows, i))
        args[4] = ct.addressof(memory)
        memory.raw = bytes((j * 37 + trial * 11) % 256 for j in range(512))
        result = function(*args)
        want, = struct.unpack_from("<Q", rows, i + 80)
        assert result == want, (seed, trial, "result", result, want)
        expected = rows[i+88:i+600]
        if memory.raw != expected:
            j = next(j for j in range(512) if memory.raw[j] != expected[j])
            raise AssertionError((seed, trial, "byte", j, memory.raw[j], expected[j]))
print(f"{count} CIR programs, {int(count)*3} returns and memory images passed")
