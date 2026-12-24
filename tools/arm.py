#!/usr/bin/env python3
"""Run what our own backend makes for ARM in QEMU: tools/arm.py COIL [COUNT FIRST]

tests/arm-code.coil and tests/arm-fuzz.coil write the programs and what each of their cases is;
COUNT and FIRST are which random programs, 300 from 1 on if not given. Needs clang and
ld.lld with ARM, and qemu-arm (Linux). tests/output.coil writes an object file, which
tests/arm-object.s calls, and tests/arm-calls.coil one of functions that C calls and that call C.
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


def linked(work):
    """Link an object file of our own with a caller, and run that."""
    said = subprocess.run([work / "output", "armv4t-none-eabi", "native", "2", "object", work / "o2.o"], capture_output=True, text=True)
    if said.returncode == 0 or "no optimizer for armv4t" not in said.stdout:
        raise SystemExit(f"FAIL an object for ARM at -O2 is to be refused: {said.stdout}")
    run("clang", "-target", "armv4t-none-eabi", "-c", TESTS / "arm-object.s", "-o", work / "caller.o")
    for level in "01":
        made = work / f"made{level}.o"
        run(work / "output", "armv4t-none-eabi", "native", level, "object", made)
        run("ld.lld", "-static", "-o", work / "linked", work / "caller.o", made)
        wrong = subprocess.run(["qemu-arm", "-cpu", "ti925t", work / "linked"], timeout=60).returncode
        if wrong:
            raise SystemExit(f"FAIL arm-object at -O{level}: {f'number {wrong}' if wrong > 0 else f'signal {-wrong}'}")
    print("an object file for ARM links, and its functions, alias and pointers are right")


def convention(work):
    """Functions of our own and of clang's that call each other, with C's parameters of all sizes."""
    start = ".globl _start\n_start:\n bl check\n mov r7, #1\n svc #0\n"
    (work / "start.s").write_text(start)
    cc = ("clang", "-target", "armv4t-none-eabi", "-marm", "-ffreestanding", "-w")
    run(*cc, "-c", work / "start.s", "-o", work / "start.o")
    for level in "01":
        made = work / f"calls{level}.o"
        (work / "calls.c").write_bytes(run(work / "arm-calls", level, made))
        for theirs in ("-O0", "-O2"):
            run(*cc, theirs, "-fno-inline", "-c", work / "calls.c", "-o", work / "calls.o")
            run("ld.lld", "-static", "-o", work / "calls", work / "start.o", work / "calls.o", made)
            wrong = subprocess.run(["qemu-arm", "-cpu", "ti925t", work / "calls"], timeout=60).returncode
            if wrong:
                raise SystemExit(f"FAIL arm-calls (200: an address) at -O{level} with clang's {theirs}: {f'function {wrong - 1}' if wrong > 0 else f'signal {-wrong}'}")
    print("160 functions for ARM and clang's call each other as C has it")


def main(coil, count, first=1):
    with tempfile.TemporaryDirectory(prefix="arm-code.") as work:
        work = Path(work)
        for name in ("arm-code", "arm-fuzz", "arm-calls", "output"):
            run(coil, "build", f"{name}.coil", "--release", "-o", work / name, cwd=TESTS)
        linked(work)
        convention(work)
        names = tried(work, "arm-code")
        print(f"{len(names)} cases of ARM code agree with the interpreter")
        names = tried(work, "arm-fuzz", count, first)
        print(f"{len(names) - 1} runs of random programs on ARM agree with the interpreter: {names[-1]}")


main(Path(sys.argv[1]).resolve(), *(sys.argv[2:4] or (300, 1)))
