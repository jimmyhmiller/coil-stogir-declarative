#!/usr/bin/env python3
"""Random scalar C functions by stogir-cc and by the system's compiler: do they agree?

    scalar-fuzz.py STOGIR_CC [--seed N] [--files N] [--functions N] [--jobs N] [--keep DIR]

Nested choices, conditions in chains, masks, shifts, differences and divisions
by constants, of mixed widths and signs: what the scalar rewrite rules and the
instruction selection match. Sums and products are made unsigned, so no input
is undefined. A function that differs is printed with its input.
"""
import argparse
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TYPES = {"int": 32, "unsigned": 32, "long": 64, "unsigned long": 64, "short": 16, "unsigned char": 8,
         "signed char": 8, "unsigned short": 16}
CONSTANTS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 16, 24, 31, 32, 40, 48, 57, 63, 64, 97, 100, 122, 127,
             128, 255, 256, 1000, 1023, 32767, 32768, 65535, 65536, 2147483647]


class Maker:
    def __init__(self, rng):
        self.r = rng
        self.shared = []

    def constant(self):
        k = self.r.choice(CONSTANTS)
        return str(-k if self.r.random() < .25 else k)

    def value(self, depth, wide):
        """An expression of type int or, if `wide`, long."""
        r, to, un = self.r, "long" if wide else "int", "unsigned long" if wide else "unsigned"
        if depth <= 0 or r.random() < .12:
            leaf = r.choice(["a", "b", "c", "d"]) if r.random() < .75 else self.constant()
            if self.shared and r.random() < .3:
                leaf = r.choice(self.shared)
            return f"({to}){leaf}"
        again = lambda: self.value(depth - 1, wide)
        kind = r.randrange(12)
        if kind < 3:
            return f"({to})(({un}){again()} {r.choice('+-+-*')} ({un}){again()})"
        if kind < 5:
            return f"({again()} {r.choice('&|^&')} {again()})"
        if kind == 5:
            most = 63 if wide else 31
            count = str(r.randint(0, most)) if r.random() < .7 else f"({self.value(depth - 1, r.random() < .5)} & {most})"
            return f"({to})(({un}){again()} << {count})" if r.random() < .5 else f"(({r.choice([to, un])}){again()} >> {count})"
        if kind == 6:
            sign = r.choice([to, un])
            return f"({to})(({sign}){again()} {r.choice('/%')} ({sign}){r.choice([1, 2, 3, 4, 5, 7, 8, 10, 16, 60, 100, 255, 1000, 4096])})"
        if kind < 10:
            x, y = again(), again()
            # The arms often have one value in them twice, as selection has rules for that.
            if r.random() < .5:
                z = again()
                x, y = (x, f"({self.test(depth - 1)} ? {x} : {z})") if r.random() < .5 else (f"({self.test(depth - 1)} ? {x} : {y})", y)
            return f"({self.test(depth - 1)} ? {x} : {y})"
        if kind == 10:
            return f"({to}){self.test(depth - 1)}"
        cut = r.choice(["signed char", "unsigned char", "short", "unsigned short", "int", "unsigned"])
        return f"({to})({cut}){self.value(depth - 1, r.random() < .5)}"

    def test(self, depth):
        r = self.r
        k = r.random()
        if depth > 0 and k < .4:
            return f"({self.test(depth - 1)} {r.choice(['&&', '||'])} {self.test(depth - 1)})"
        if k < .45:
            return f"(!{self.test(depth - 1)})"
        wide = r.random() < .35
        sign = r.choice(["long", "unsigned long"] if wide else ["int", "unsigned"])
        left = f"({sign}){self.value(depth - 1, wide)}"
        right = f"({sign}){self.constant() if r.random() < .6 else self.value(depth - 1, wide)}"
        return f"({left} {r.choice(['<', '<=', '>', '>=', '==', '!='])} {right})"

    def function(self, name):
        r = self.r
        self.shared = []
        kinds = [r.choice(list(TYPES)) if r.random() < .5 else "int" for _ in range(4)]
        lines = []
        for i in range(r.randrange(3)):
            wide = r.random() < .4
            lines.append(f"  {'long' if wide else 'int'} t{i} = {self.value(2, wide)};")
            self.shared.append(f"t{i}")
        wide = r.random() < .4
        if r.random() < .3:
            lines.append(f"  if ({self.test(2)}) return {self.value(2, wide)};")
        lines.append(f"  return {self.value(r.randint(2, 4), wide)};")
        back = "long" if wide else r.choice(["int", "unsigned", "unsigned char", "short"])
        head = ", ".join(f"{t} {n}" for t, n in zip(kinds, "abcd"))
        return f"{back} {name}({head}) {{\n" + "\n".join(lines) + "\n}\n", kinds, back


DRIVER = """
#include <stdio.h>
static const long at[] = {0, 1, -1, 2, 3, 4, 7, 8, 9, 10, 31, 32, 48, 57, 63, 64, 97, 100, 122, 127, 128, 255, 256, -2, -4, -8, -128, -129,
  999, 1000, 1001, 4095, 4096, 32767, 32768, 65535, 65536, -32768, -32769, 2147483647L, 2147483648L, -2147483648L, -2147483649L,
  4294967295L, 4294967296L, 0x7fffffffffffffffL, (long)0x8000000000000000UL};
#define N (sizeof at / sizeof *at)
static unsigned long state = 0x9E3779B97F4A7C15UL;
static unsigned long next(void) { state ^= state << 13; state ^= state >> 7; state ^= state << 17; return state; }
static long pick(long before) {
  unsigned long k = next() % 8;
  return k < 4 ? at[next() % N] : k == 4 ? before : k == 5 ? before + (long)(next() % 3) - 1 : k == 6 ? (long)next() >> (next() % 64) : (long)(next() % 128);
}
"""


def program(seed, functions):
    maker = Maker(random.Random(seed))
    made = [maker.function(f"f{i}") for i in range(functions)]
    unit = "".join(m[0] for m in made)
    main = DRIVER + "".join(f"{back} f{i}({', '.join(kinds)}); {back} g{i}({', '.join(kinds)});\n"
                            for i, (_, kinds, back) in enumerate(made))
    main += "int main(void) { int bad = 0; long a = 0, b = 0, c = 0, d = 0;\n"
    for i, (_, kinds, _) in enumerate(made):
        args = ", ".join(f"({t}){n}" for t, n in zip(kinds, "abcd"))
        main += (f"  for (int i = 0; i < 1500; i++) {{ a = pick(d); b = pick(a); c = pick(b); d = pick(c);\n"
                 f"    long x = f{i}({args}), y = g{i}({args});\n"
                 f'    if (x != y) {{ printf("f{i}(%ld, %ld, %ld, %ld) is %ld, not %ld\\n", a, b, c, d, x, y); bad++; break; }} }}\n')
    return unit, main + "  return bad != 0; }\n", [m[0] for m in made]


def check(job):
    compiler, seed, functions, keep = job
    unit, main, texts = program(seed, functions)
    with tempfile.TemporaryDirectory(prefix="scalar-fuzz-") as work:
        work = Path(work)
        (work / "f.c").write_text(unit)
        (work / "g.c").write_text("".join(t.replace(f" f{i}(", f" g{i}(", 1) for i, t in enumerate(texts)))
        (work / "main.c").write_text(main)
        for cmd in ([compiler, "-O2", "-w", "-c", "f.c", "-o", "f.o"], ["cc", "-O1", "-w", "-fwrapv", "-c", "g.c", "-o", "g.o"],
                    ["cc", "-O0", "-w", "-c", "main.c", "-o", "main.o"], ["cc", "f.o", "g.o", "main.o", "-o", "t"]):
            done = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=120)
            if done.returncode:
                return seed, f"{' '.join(map(str, cmd))} failed:\n{(done.stdout + done.stderr)[-1500:]}"
        try:
            done = subprocess.run([work / "t"], capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            return seed, "the compiled functions do not end"
        if done.returncode == 0:
            return seed, ""
        lines = done.stdout.splitlines() or [f"exit {done.returncode}"]
        found = "\n".join(lines[:3])
        if lines[0].startswith("f"):
            found += "\n" + texts[int(lines[0][1:lines[0].index("(")])]
        if keep:
            keep.mkdir(parents=True, exist_ok=True)
            (keep / f"{seed}.c").write_text(unit)
        return seed, f"{len(lines)} functions differ\n{found}"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("compiler", type=lambda s: Path(s).resolve(strict=True))
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--files", type=int, default=40)
    p.add_argument("--functions", type=int, default=100)
    p.add_argument("--jobs", type=int, default=6)
    p.add_argument("--keep", type=Path)
    args = p.parse_args()
    jobs = [(args.compiler, args.seed + i, args.functions, args.keep) for i in range(args.files)]
    bad = 0
    with ThreadPoolExecutor(args.jobs) as pool:
        for seed, wrong in pool.map(check, jobs):
            if wrong:
                bad += 1
                print(f"seed {seed}: {wrong}\n", flush=True)
    print(f"scalar-fuzz: {args.files * args.functions} functions in {args.files} files, {bad} files wrong")
    sys.exit(bad != 0)


main()
