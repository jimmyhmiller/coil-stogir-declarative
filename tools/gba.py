#!/usr/bin/env python3
"""Make a Game Boy Advance cartridge of a Coil program: tools/gba.py COIL PROGRAM.coil CARTRIDGE [LEVEL]

The program is compiled to CIR by COIL for the machine here, and that CIR for Thumb by adapter/cir-cli.coil
and our own floating point (tools/soft.py). examples/gba/start.s runs its `main!`. Needs clang with ARM
for that file, ld.lld and llvm-objcopy. tools/gba_play.py plays a cartridge.

A program may have no data of its own yet, neither variables nor constant tables: what it has is said as CIR,
and that says functions. The linker stops at one, with the name that is not there.

A console starts only a cartridge with a picture that is Nintendo's; ours has none, and is for emulators.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import soft

SOURCES = Path(__file__).resolve().parents[1]
HERE = SOURCES / "examples/gba"
# A cartridge gives 16 bits at a time: Thumb's instructions come in one go, ARM's in two.
TARGET = "thumbv4t-none-eabi"


def run(*command, **more):
    done = subprocess.run([str(c) for c in command], capture_output=True, text=True, **more)
    if done.returncode:
        raise SystemExit(f"FAIL {' '.join(str(c) for c in command)}: exit {done.returncode}\n{done.stdout[-1000:]}{done.stderr[-3000:]}")
    return done.stdout


def cartridge(coil, cir, program, made, level=1, target=TARGET):
    """CARTRIDGE of PROGRAM, by CIR, the command built from adapter/cir-cli.coil."""
    program = Path(program).resolve()
    with tempfile.TemporaryDirectory(prefix="gba.") as work:
        work = Path(work)
        said = run(coil, "build", program.name, "--emit", "obj", "--release", "--quiet", "--backend", "native", "-o", work / "here.o",
                   cwd=program.parent, env={**os.environ, "DECLARATIVE_SHOW": "scir:*"})
        if "(fn @" not in said:
            raise SystemExit(f"FAIL {program.name}: no CIR of it\n{said[-1000:]}")
        (work / "program.scir").write_text(said)
        run(cir, "--target", target, "--backend", "native", f"-O{level}", "-o", work / "program.o", work / "program.scir")
        soft.library(coil, cir, target, work / "soft.o", level)
        return linked(work, made, f'--defsym=main="{program.stem}.main!"', work / "program.o", "--start-lib", work / "soft.o", "--end-lib")


def linked(work, made, *objects):
    """CARTRIDGE of OBJECTS, one of which has `main`."""
    run("clang", "-target", TARGET, "-mcpu=arm7tdmi", "-c", HERE / "start.s", "-o", work / "start.o")
    run("ld.lld", "-T", HERE / "cartridge.ld", "-o", work / "program.elf", work / "start.o", *objects)
    run("llvm-objcopy", "-O", "binary", work / "program.elf", work / "program.gba")
    data = bytearray((work / "program.gba").read_bytes())
    data[0xBD] = -(sum(data[0xA0:0xBD]) + 0x19) & 0xFF
    data += bytes(-len(data) % 512)
    Path(made).write_bytes(data)
    return len(data)


if __name__ == "__main__":
    if len(sys.argv) not in (4, 5):
        raise SystemExit(__doc__)
    coil = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="gba.") as work:
        cir = Path(work) / "cir"
        run(coil, "build", "adapter/cir-cli.coil", "--release", "--quiet", "-o", cir, cwd=SOURCES)
        size = cartridge(coil, cir, sys.argv[2], Path(sys.argv[3]).resolve(), *(int(level) for level in sys.argv[4:]))
        print(f"{sys.argv[3]}: {size} bytes")
