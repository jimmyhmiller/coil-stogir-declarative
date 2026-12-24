#!/usr/bin/env python3
"""Run what our own backend makes for ARM in QEMU: tools/arm.py COIL

tests/arm-code.coil writes the program and what each of its cases is. Needs clang and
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


def main(coil):
    with tempfile.TemporaryDirectory(prefix="arm-code.") as work:
        work = Path(work)
        run(coil, "build", "arm-code.coil", "--release", "-o", work / "arm-code", cwd=TESTS)
        (work / "code.s").write_bytes(run(work / "arm-code"))
        # The stack pointer is written into the code's own section.
        run("clang", "-target", "armv4t-unknown-linux-gnueabi", "-mcpu=arm7tdmi", "-c", work / "code.s", "-o", work / "code.o")
        run("ld.lld", "-static", "-N", "-o", work / "code", work / "code.o")
        wrong = run("qemu-arm", "-cpu", "ti925t", work / "code", timeout=300)
        refused = subprocess.run([work / "arm-code", "misplaced"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if refused.returncode == 0 or b"in-place" not in refused.stdout:
            raise SystemExit("FAIL a word in the frame that is not at a multiple of 4 was not refused:\n" + refused.stdout[-2000:].decode(errors="replace"))
        names = run(work / "arm-code", "names").decode().splitlines()
        if wrong:
            numbers = [int.from_bytes(wrong[i:i + 4], "little") for i in range(0, len(wrong), 4)]
            for number in numbers[:40]:
                print("wrong:", names[number])
            raise SystemExit(f"{len(numbers)} of {len(names)} cases are wrong")
        print(f"{len(names)} cases of ARM code agree with the interpreter")


main(Path(sys.argv[1]).resolve())
