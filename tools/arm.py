#!/usr/bin/env python3
"""Run what our own backend makes for ARM in QEMU: tools/arm.py COIL [COUNT FIRST] [--built DIR]

tests/arm-code.coil and tests/arm-fuzz.coil write the programs and what each of their cases is;
COUNT and FIRST are which random programs, 300 from 1 on if not given. With --built, the
PROGRAMS are in DIR already (tools/outputs.py compiles them at once, by build()). Needs clang and
ld.lld with ARM, and qemu-arm (Linux). tests/output.coil writes an object file, which
tests/arm-object.s calls, and tests/arm-calls.coil one of functions that C calls and that call C.
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1] / "tests"
# What is compiled, and how. The last two hold all the module writers, which take minutes to
# optimize and then write a few small files.
PROGRAMS = {"arm-code": ("--release",), "arm-fuzz": ("--release",),
            "arm-calls": ("--backend", "native", "-O0"), "output": ("--backend", "native", "-O0")}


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
    """Functions of our own and of clang's that call each other, with C's parameters of all sizes.
    Clang's are of ARM's instructions and of Thumb's, which a call to or from has to change to."""
    # What clang calls to multiply 64 bits in Thumb.
    start = """.globl _start, __aeabi_lmul
        _start: bl check
          mov r7, #1
          svc #0
        .type __aeabi_lmul, %function
        __aeabi_lmul: push {r4, lr}
          mul r4, r0, r3
          mla r4, r1, r2, r4
          mov r12, r0
          umull r0, r3, r12, r2
          add r1, r3, r4
          pop {r4, lr}
          bx lr
        """
    (work / "start.s").write_text(start)
    cc = ("clang", "-target", "armv4t-none-eabi", "-ffreestanding", "-w")
    run(*cc, "-c", work / "start.s", "-o", work / "start.o")
    for level in "01":
        made = work / f"calls{level}.o"
        (work / "calls.c").write_bytes(run(work / "arm-calls", level, made))
        for theirs in (("-O0", "-marm"), ("-O2", "-marm"), ("-O0", "-mthumb"), ("-O2", "-mthumb")):
            run(*cc, *theirs, "-fno-inline", "-c", work / "calls.c", "-o", work / "calls.o")
            run("ld.lld", "-static", "-o", work / "calls", work / "start.o", work / "calls.o", made)
            wrong = subprocess.run(["qemu-arm", "-cpu", "ti925t", work / "calls"], timeout=60).returncode
            if wrong:
                raise SystemExit(f"FAIL arm-calls (200: an address) at -O{level} with clang's {' '.join(theirs)}: "
                                 + (f"function {wrong - 1}" if wrong > 0 else f"signal {-wrong}"))
    print("160 functions for ARM and clang's call each other as C has it, clang's in ARM's instructions and in Thumb's")


def build(coil, where, name):
    run(coil, "build", f"{name}.coil", *PROGRAMS[name], "-o", where / name, cwd=TESTS)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("coil", type=Path)
    parser.add_argument("count", nargs="?", default="300")
    parser.add_argument("first", nargs="?", default="1")
    parser.add_argument("--built", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="arm-code.") as work:
        work = Path(work)
        for name in PROGRAMS:
            if args.built:
                (work / name).symlink_to((args.built / name).resolve(strict=True))
            else:
                build(args.coil.resolve(), work, name)
        linked(work)
        convention(work)
        names = tried(work, "arm-code")
        print(f"{len(names)} cases of ARM code agree with the interpreter")
        names = tried(work, "arm-fuzz", args.count, args.first)
        print(f"{len(names) - 1} runs of random programs on ARM agree with the interpreter: {names[-1]}")


if __name__ == "__main__":
    main()
