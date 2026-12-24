#!/usr/bin/env python3
"""Run what our own backend makes for ARM in QEMU: tools/arm.py COIL [COUNT FIRST]

tests/arm-code.coil and tests/arm-fuzz.coil write the programs and what each of their cases is;
COUNT and FIRST are which random programs, 300 from 1 on if not given. Needs clang and
ld.lld with ARM, and qemu-arm (Linux).
"""
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1] / "tests"


def run(*command, **options):
    done = subprocess.run([str(c) for c in command], stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options)
    if done.returncode:
        raise SystemExit(f"FAIL {' '.join(str(c) for c in command[:3])}: exit {done.returncode}\n"
                         + (done.stdout[-2000:] + done.stderr[-4000:]).decode(errors="replace"))
    return done.stdout


def tried(work, name, *arguments):
    """Assemble what NAME writes, run it, and say which of its cases are wrong; else the names of all."""
    (work / f"{name}.s").write_bytes(run(work / name, *arguments))
    # The stack pointer is written into the code's own section.
    run("clang", "-target", "armv4t-unknown-linux-gnueabi", "-mcpu=arm7tdmi", "-c", work / f"{name}.s", "-o", work / f"{name}.o")
    run("ld.lld", "-static", "-N", "-o", work / f"{name}.elf", work / f"{name}.o")
    wrong = run("qemu-arm", "-cpu", "ti925t", work / f"{name}.elf", timeout=300)
    names = run(work / name, *arguments, "names").decode().splitlines()
    if wrong:
        numbers = [int.from_bytes(wrong[i:i + 4], "little") for i in range(0, len(wrong), 4)]
        for number in numbers[:40]:
            print("wrong:", names[number])
        raise SystemExit(f"{name}: {len(numbers)} of {len(names)} cases are wrong")
    return names


def main(coil, count, first):
    with tempfile.TemporaryDirectory(prefix="arm-code.") as work:
        work = Path(work)
        for name in ("arm-code", "arm-fuzz"):
            run(coil, "build", f"{name}.coil", "--release", "-o", work / name, cwd=TESTS)
        names = tried(work, "arm-code")
        refused = subprocess.run([work / "arm-code", "misplaced"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if refused.returncode == 0 or b"in-place" not in refused.stdout:
            raise SystemExit("FAIL a word in the frame that is not at a multiple of 4 was not refused:\n"
                             + refused.stdout[-2000:].decode(errors="replace"))
        print(f"{len(names)} cases of ARM code agree with the interpreter")
        names = tried(work, "arm-fuzz", count, first)
        print(f"{len(names) - 1} runs of random programs on ARM agree with the interpreter: {names[-1]}")


main(Path(sys.argv[1]).resolve(), *(sys.argv[2:4] if len(sys.argv) > 3 else (300, 1)))
