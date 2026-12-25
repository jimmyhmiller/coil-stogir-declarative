#!/usr/bin/env python3
"""Run what our own backend makes for ARM in QEMU: tools/arm.py COIL [COUNT FIRST] [--built DIR]

tests/arm-code.coil, tests/arm-soft.coil and tests/arm-fuzz.coil write the programs and what each of their cases is;
COUNT and FIRST are which random programs, 300 from 1 on if not given. With --built, the
PROGRAMS are in DIR already (tools/outputs.py compiles them at once, by build()). Needs clang and
ld.lld with ARM, and qemu-arm (Linux) and qemu-system-arm. tests/output.coil writes an object file, which
tests/arm-object.s calls, and tests/arm-calls.coil one of functions that C calls and that call C.
What does floating point is our own library (tools/soft.py), for clang's code too.
Two programs for the Game Boy Advance (tools/gba.py) are played in mGBA, for which there is to be a libretro core.
"""
import argparse
import glob
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import gba
import gba_glim
import gba_play
import soft

TESTS = Path(__file__).resolve().parents[1] / "tests"
# What is compiled, and how. The last three hold all the module writers, which take minutes to
# optimize and then write a few small files.
PROGRAMS = {"arm-code": ("arm-code.coil", "--release"), "arm-soft": ("arm-soft.coil", "--release"),
            "arm-fuzz": ("arm-fuzz.coil", "--release"),
            "arm-calls": ("arm-calls.coil", "--backend", "native", "-O0"),
            "output": ("output.coil", "--backend", "native", "-O0"),
            "cir": ("adapter/cir-cli.coil", "--debug-checks")}


def run(*command, **options):
    done = subprocess.run([str(c) for c in command], stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options)
    if done.returncode:
        raise SystemExit(f"FAIL {' '.join(str(c) for c in command[:3])}: exit {done.returncode}\n"
                         + (done.stdout[-2000:] + done.stderr[-4000:]).decode(errors="replace"))
    return done.stdout


# The code is ARM's, or Thumb's where that has rules for what a function does.
TARGETS = {"ARM": "armv4t-none-eabi", "Thumb": "thumbv4t-none-eabi"}


def tried(work, name, *arguments):
    """What NAME writes, as at -O0 and as at -O1, where numbers that fit have one register, and each of ARM's
    instructions and of Thumb's: run at the same time. How many functions Thumb has rules for, and the names of all."""
    ways = [(code, short) for code in TARGETS for short in (False, True)]
    with ThreadPoolExecutor(len(ways)) as pool:
        said = list(pool.map(lambda way: tried_as(work, *way, name, *arguments), ways))
    if any(names != said[0][0] for names, _ in said[:2]) or any(names != said[2][0] for names, _ in said[2:]):
        raise SystemExit(f"{name}: what is compiled at -O1 is not all that is at -O0")
    thumb = [count for _, count in said[2:]]
    if name != "arm-soft" and min(thumb) < 50:
        raise SystemExit(f"{name}: only {thumb} functions are of Thumb's instructions")
    return said[0][0], " and ".join(str(count) for count in thumb)


def tried_as(work, code, short, name, *arguments):
    """Assemble what NAME writes, run it, and say which of its cases are wrong; else the names of all."""
    env = {k: v for k, v in os.environ.items() if k not in ("ARM_SHORT", "ARM_THUMB")}
    env.update({"ARM_SHORT": "1"} if short else {}, **({"ARM_THUMB": "1"} if code == "Thumb" else {}))
    program, name = work / name, f"{name}-{code}-{'O1' if short else 'O0'}"
    source = run(program, *arguments, env=env)
    (work / f"{name}.s").write_bytes(source)
    # The stack pointer is written into the code's own section.
    run("clang", "-target", "armv4t-unknown-linux-gnueabi", "-mcpu=arm7tdmi", "-c", work / f"{name}.s", "-o", work / f"{name}.o")
    run("ld.lld", "-static", "-N", "-o", work / f"{name}.elf", work / f"{name}.o", work / "soft.o")
    names = run(program, *arguments, "names", env=env).decode().splitlines()

    def right(wrong, where):
        if wrong:
            numbers = [int.from_bytes(wrong[i:i + 4], "little") for i in range(0, len(wrong), 4)]
            for number in numbers[:40]:
                print("wrong:", names[number])
            raise SystemExit(f"{name}: {len(numbers)} of {len(names)} cases are wrong {where}")
    right(run("qemu-arm", "-cpu", "ti925t", work / f"{name}.elf", timeout=300), "as a program for Linux")
    # And where a word at no multiple of its size stops the program (tests/arm-strict.s).
    run("clang", "-target", "armv5te-none-eabi", "-c", TESTS / "arm-strict.s", "-o", work / f"{name}.strict.o")
    run("ld.lld", "-static", "-N", "-Ttext=0x10000", "-e", "strict", "-o", work / f"{name}.board",
        work / f"{name}.strict.o", work / f"{name}.o", work / "soft.o")
    run("qemu-system-arm", "-M", "versatilepb,audiodev=none0", "-audiodev", "none,id=none0", "-m", "128", "-nodefaults", "-display", "none",
        "-monitor", "none", "-serial", f"file:{work / name}.said", "-semihosting", "-kernel", work / f"{name}.board", timeout=300)
    right((work / f"{name}.said").read_bytes(), "where words have to be at a multiple of their size")
    counted = re.search(rb"^@ (\d+) functions of Thumb", source, re.M)
    return names, int(counted[1]) if counted else 0


def linked(work, code):
    """Link an object file of our own with a caller, and run that."""
    said = subprocess.run([work / "output", TARGETS[code], "native", "2", "object", work / "o2.o"], capture_output=True, text=True)
    if said.returncode == 0 or f"no optimizer for {TARGETS[code].split('-')[0]}" not in said.stdout:
        raise SystemExit(f"FAIL an object for {code} at -O2 is to be refused: {said.stdout}")
    run("clang", "-target", "armv4t-none-eabi", "-c", TESTS / "arm-object.s", "-o", work / "caller.o")
    for level in "01":
        made = work / f"made{level}.o"
        run(work / "output", TARGETS[code], "native", level, "object", made)
        run("ld.lld", "-static", "-o", work / "linked", work / "caller.o", made)
        wrong = subprocess.run(["qemu-arm", "-cpu", "ti925t", work / "linked"], timeout=60).returncode
        if wrong:
            raise SystemExit(f"FAIL arm-object for {code} at -O{level}: {f'number {wrong}' if wrong > 0 else f'signal {-wrong}'}")
    print(f"an object file for {code} links, and its functions, alias and pointers are right")


def floating(work, code):
    """Object files that call the library, from CIR's text, and a program that has a `floor` and a routine
    of its own: tests/arm-floating.cir, called by tests/arm-floating.c."""
    cc = ("clang", "-target", "armv4t-none-eabi", "-ffreestanding", "-O1")
    run(*cc, "-c", TESTS / "arm-floating.c", "-o", work / "floating.o")
    for level in "01":
        made = work / f"floats{level}.o"
        run(work / "cir", "--target", TARGETS[code], "--backend", "native", f"-O{level}", "-o", made, TESTS / "arm-floating.cir")
        run("ld.lld", "-static", "-o", work / "floats", work / "floating.o", made, work / "soft.o")
        wrong = subprocess.run(["qemu-arm", "-cpu", "ti925t", work / "floats"], timeout=60).returncode
        if wrong:
            raise SystemExit(f"FAIL arm-floating for {code} at -O{level}: {f'number {wrong}' if wrong > 0 else f'signal {-wrong}'}")
    print(f"object files for {code} that do floating point link with the library, and with a program that has routines of its own")


def convention(work, code):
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
        (work / "calls.c").write_bytes(run(work / "arm-calls", level, made, TARGETS[code]))
        for theirs in (("-O0", "-marm"), ("-O2", "-marm"), ("-O0", "-mthumb"), ("-O2", "-mthumb")):
            run(*cc, *theirs, "-fno-inline", "-c", work / "calls.c", "-o", work / "calls.o")
            run("ld.lld", "-static", "-o", work / "calls", work / "start.o", work / "calls.o", made)
            wrong = subprocess.run(["qemu-arm", "-cpu", "ti925t", work / "calls"], timeout=60).returncode
            if wrong:
                raise SystemExit(f"FAIL arm-calls (200: an address) for {code} at -O{level} with clang's {' '.join(theirs)}: "
                                 + (f"function {wrong - 1}" if wrong > 0 else f"signal {-wrong}"))
    print(f"160 functions for {code} and clang's call each other as C has it, clang's in ARM's instructions and in Thumb's")


def frames(work, code):
    """Functions with frames of many sizes. One of more than 8 KB is never Thumb (`largest-frame` in thumb.isa)."""
    cc = ("clang", "-target", "armv4t-none-eabi", "-ffreestanding", "-w", "-O1")
    (work / "enter.s").write_text(".globl _start\n_start: bl check\n mov r7, #1\n svc #0\n")
    run(*cc, "-c", work / "enter.s", "-o", work / "enter.o")
    for size in (904, 4000, 7992, 8096, 70000, 20000000):
        (work / "frame.cir").write_text(f"""fn @framed(%p: i64, %n: i64) -> i64 {{
b0:
    %a = alloca [size={size}, align=8]
    %b = alloca [size=64, align=8]
    store %a, %p [bytes=8]
    store %b, %n [offset=8, bytes=4]
    %e = addi %a [offset={size - 8}]
    store %e, %n [bytes=4]
    %r = call @use(%a, %b, %e) -> i64
    %x: i64 = load %e [bytes=4]
    %y: i64 = load %b [offset=8, bytes=4]
    %s = add %x, %y
    %t = add %s, %r
    ret %t
}}
""")
        (work / "frame.c").write_text(f"""long long framed(long long, long long);
long long use(char *a, long ah, char *b, long bh, char *e, long eh) {{ return (e - a) + ((unsigned)b & 7); }}
int check(void) {{ return framed(5, 7) != {size - 8} + 14; }}
""")
        run(*cc, "-c", work / "frame.c", "-o", work / "frame.o")
        for level in "01":
            made = work / "framed.o"
            run(work / "cir", "--target", TARGETS[code], "--backend", "native", f"-O{level}", "-o", made, work / "frame.cir")
            run("ld.lld", "-static", "-o", work / "framed", work / "enter.o", work / "frame.o", made)
            wrong = subprocess.run(["qemu-arm", "-s", "64000000", "-cpu", "ti925t", work / "framed"], timeout=60).returncode
            is_thumb = int(re.search(r"(\w+)\s+\d+ FUNC .* framed$", run("llvm-readelf", "-s", made).decode(), re.M)[1], 16) & 1
            if wrong or is_thumb != (code == "Thumb" and size < 8000):
                raise SystemExit(f"FAIL a frame of {size} bytes for {code} at -O{level}: exit {wrong}, {'Thumb' if is_thumb else 'ARM'}")
    print(f"frames for {code} of 904 bytes to 20 MB are opened, reached and closed")


def reached(work, code):
    """What takes more than one instruction to reach: tests/arm-reach.cir, called by tests/arm-reach.c."""
    run("clang", "-target", "armv4t-none-eabi", "-ffreestanding", "-O1", "-c", TESTS / "arm-reach.c", "-o", work / "reach.o")
    for level in "01":
        run(work / "cir", "--target", TARGETS[code], "--backend", "native", f"-O{level}", "-o", work / "reached.o", TESTS / "arm-reach.cir")
        run("ld.lld", "-static", "--section-start=.known=0x4000000", "-o", work / "reached", work / "enter.o", work / "reach.o", work / "reached.o")
        wrong = subprocess.run(["qemu-arm", "-cpu", "ti925t", work / "reached"], timeout=60).returncode
        if wrong:
            raise SystemExit(f"FAIL arm-reach for {code} at -O{level}: {f'number {wrong}' if wrong > 0 else f'signal {-wrong}'}")
    print(f"functions for {code} reach far memory, and what they call last by its address")


HELD = [()] * 150 + [("right", "up")] * 20 + [("left",)] * 60 + [("down",)] * 30 + [()] * 140


def balls(first):
    """Where examples/gba/ball.coil has its ball in each picture, if what is HELD at `first` is what it sees first."""
    x, y, across, down = 20, 30, 2, 1
    for picture in range(len(HELD)):
        yield x, y
        held = HELD[picture + first] if picture + first < len(HELD) else ()
        across = min(across + 1, 4) if "right" in held else max(across - 1, -4) if "left" in held else across
        down = min(down + 1, 4) if "down" in held else max(down - 1, -4) if "up" in held else down
        across = across if 0 <= x + across <= 224 else -across
        down = down if 0 <= y + down <= 144 else -down
        x, y = x + across, y + down


def ball_picture(x, y):
    """The whole screen with the ball at (x, y), each pixel as the console has it: red, green and blue of 0 to 31."""
    ground, *colours = (2, 4, 10), (20, 5, 3), (29, 11, 5), (31, 28, 20)
    rows = [[ground] * 240 for _ in range(160)]
    for v in range(16):
        for u in range(16):
            far, light = (2 * u - 15) ** 2 + (2 * v - 15) ** 2, (2 * u - 10) ** 2 + (2 * v - 9) ** 2
            if far <= 250:
                rows[y + v][x + u] = colours[2 if light < 20 else 1 if far < 150 else 0]
    return rows


def of_console(rows):
    """What the emulator shows, which has six bits of green, as the console's five of each colour."""
    return [[(round(r * 31 / 255), round(g * 63 / 255) >> 1, round(b * 31 / 255)) for r, g, b in row] for row in rows]


def emulator():
    core = os.environ.get("MGBA_CORE") or next(iter(sorted(glob.glob("/usr/lib/*/libretro/mgba_libretro.so"))), None)
    if core is None or not Path(core).is_file():
        raise SystemExit(f"FAIL no emulator at {core}: mgba_libretro.so is in the package libretro-mgba, and MGBA_CORE may say where")
    return core


def variables(work):
    """A cartridge's variables are what they are to be when it starts, also when memory was not zeros."""
    run("clang", "-target", "armv4t-none-eabi", "-mcpu=arm7tdmi", "-c", TESTS / "gba-variables.s", "-o", work / "variables.o")
    gba.linked(work, work / "variables.gba", work / "variables.o")
    rows = gba_play.Player(emulator(), work / "variables.gba").play(10, ())
    if of_console(rows)[0][0] != (0, 31, 0):
        raise SystemExit(f"FAIL gba-variables: the screen is {rows[0][0]}, not green")
    print("a cartridge's variables are set when it starts")
    (work / "absent.s").write_text(".globl main\nmain: bl malloc\n bl pthread_create\n bl fprintf\n bl lantern\n")
    run("clang", "-target", "armv4t-none-eabi", "-mcpu=arm7tdmi", "-c", work / "absent.s", "-o", work / "absent.o")
    try:
        gba.linked(work, work / "absent.gba", work / "absent.o")
        said = "a cartridge"
    except SystemExit as refused:
        said = str(refused)
    for name, why in {"malloc": "heap", "pthread_create": "threads", "fprintf": "files", "lantern": "nothing on the cartridge"}.items():
        if not any(line.startswith(f"  {name}: ") and why in line for line in said.splitlines()):
            raise SystemExit(f"FAIL gba: want a refusal of {name} that says {why!r}, got:\n{said}")
    print("what a console has not got is said by name")
    # A section that the program uses and cartridge.ld gives no place is refused: it would be neither on the
    # cartridge nor set. (One that nothing uses is left out by the linker.)
    (work / "odd.s").write_text('.globl main\nmain: ldr r0, =odd\n ldr r0, [r0]\n bx lr\n.section .odd,"aw"\nodd: .word 1\n')
    run("clang", "-target", "armv4t-none-eabi", "-mcpu=arm7tdmi", "-g", "-c", work / "odd.s", "-o", work / "odd.o")
    try:
        gba.linked(work, work / "odd.gba", work / "odd.o")
        raise SystemExit("FAIL gba: a section that has no place made a cartridge")
    except SystemExit as refused:
        if "(.odd)" not in str(refused) or ".debug" in str(refused):
            raise SystemExit(f"FAIL gba: want a refusal of the section .odd alone, got:\n{refused}")


def played(coil, work, code):
    """A program for the Game Boy Advance, in an emulator with no window: each picture is as it should be."""
    core = emulator()
    for level in (0, 1):
        size = gba.cartridge(coil, work / "cir", gba.HERE / "ball.coil", work / "ball.gba", level, TARGETS[code])
        player, seen, known = gba_play.Player(core, work / "ball.gba"), [], {}
        for held in HELD:
            rows = player.play(1, held)
            inside = [(x, y) for y, row in enumerate(rows or []) for x, pixel in enumerate(row) if pixel != rows[0][0]]
            at = (min(x for x, _ in inside), min(y for _, y in inside)) if inside else None
            if at and at[0] <= 224 and at[1] <= 144 and of_console(rows) != known.setdefault(at, ball_picture(*at)):
                at = (at, "another picture")
            seen.append(at)
        # The first pictures are of a console that starts. Buttons are seen in the next picture or the one after.
        begun = next((i for i in range(1, len(seen)) if seen[i - 1] == (20, 30) != seen[i]), len(HELD))
        if begun > 10 or not any(seen[begun:] == list(balls(first))[1:len(seen) - begun + 1] for first in range(max(begun - 3, 0), begun + 1)):
            raise SystemExit(f"FAIL ball.coil for {code} at -O{level}: the ball goes {seen}")
    print(f"a program for the Game Boy Advance in {code}, of {size} bytes, draws {len(HELD)} pictures as it should, with buttons held")
    for level in (0, 1):
        size = gba.cartridge(coil, work / "cir", gba.HERE / "glim.coil", work / "glim.gba", level, TARGETS[code])
        took = gba_glim.played(core, work / "glim.gba")
        print(f"Glim in {code} at -O{level}, of {size} bytes, is lost once and then won: {len(took)} cellars in {sum(took)} pictures")


def build(coil, where, name):
    # tests/ is a project of its own.
    run(coil, "build", *PROGRAMS[name], "-o", where / name, cwd=TESTS.parent if name == "cir" else TESTS)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("coil", type=Path)
    parser.add_argument("count", nargs="?", default="300")
    parser.add_argument("first", nargs="?", default="1")
    parser.add_argument("--built", type=Path)
    args = parser.parse_args()
    coil = args.coil.resolve()
    with tempfile.TemporaryDirectory(prefix="arm-code.") as work:
        work = Path(work)
        for name in PROGRAMS:
            if args.built:
                (work / name).symlink_to((args.built / name).resolve(strict=True))
            else:
                build(coil, work, name)
        variables(work)
        for code, target in TARGETS.items():
            soft.library(coil, work / "cir", target, work / "soft.o")
            linked(work, code)
            floating(work, code)
            convention(work, code)
            frames(work, code)
            reached(work, code)
            played(coil, work, code)
        names, thumb = tried(work, "arm-code")
        print(f"{len(names)} cases of ARM code agree with the interpreter, and with {thumb} functions in Thumb")
        names, _ = tried(work, "arm-soft")
        print(f"{len(names)} cases of floating point in whole numbers on ARM agree with the interpreter")
        names, runs = tried(work, "arm-fuzz", args.count, args.first)
        print(f"{len(names) - 1} runs of random programs on ARM agree with the interpreter, and with {runs} functions in Thumb: {names[-1]}")


if __name__ == "__main__":
    main()
