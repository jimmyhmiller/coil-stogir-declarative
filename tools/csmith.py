#!/usr/bin/env python3
"""Random C programs of csmith's, compiled by a C compiler that has this backend.

    tools/csmith.py STOGIR-CC [--csmith FILE] [--runtime DIR] [--compared N] [--first SEED]
        [--jobs N] [--levels=-O0,-O2] [--flags=-g] [--floats] [--keep DIR] [--look]

Each program is compiled at every level and has to print what it prints compiled by the
reference compiler (clang -O0). Seeds are taken from SEED on until N programs were compared: one
that csmith gives up, that the reference refuses, or whose reference does not end in 5 seconds is
passed over and counted. A compiler that fails, and a program that does not end, are differences.

Where they differ the program is built with sanitizers as well. If those find undefined behaviour
the program has no right answer and is counted, but is no failure. A sanitizer that cannot be
built or does not end says nothing, and the difference stands.

Programs that differ are kept, each with what was seen, and the run ends with status 1. csmith
is not part of this repository: https://github.com/csmith-project/csmith. It is looked for on
PATH, or named by --csmith; --runtime is the folder of csmith.h, looked for beside csmith.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

LEVELS = ["-O0", "-O1", "-O2", "-O3", "-Os", "-Oz"]
# What csmith is asked for, by turns: each shape of program reaches other parts of a compiler.
FLOATS = [
    ["--float"],
    ["--float", "--no-pointers", "--max-funcs", "4"],
    ["--float", "--max-expr-complexity", "15"],
    ["--float", "--packed-struct", "--max-struct-fields", "14"],
    ["--float", "--inline-function"],
]
SHAPES = [
    [],
    ["--no-volatiles"],
    ["--packed-struct", "--max-struct-fields", "14"],
    ["--max-funcs", "20", "--max-block-depth", "2"],
    ["--no-pointers"],
    ["--inline-function", "--max-expr-complexity", "15"],
    ["--max-array-dim", "3", "--max-array-len-per-dim", "20"],
    ["--no-jumps", "--no-unions"],
    ["--no-math64"],
    ["--concise", "--max-struct-fields", "14", "--max-union-fields", "8"],
    *FLOATS[:2],
    ["--no-arrays", "--max-funcs", "14"],
    ["--no-bitfields", "--packed-struct"],
    ["--max-funcs", "3", "--max-block-size", "8", "--max-block-depth", "6"],
    ["--no-structs", "--no-unions", "--max-expr-complexity", "20"],
    ["--no-divs", "--inline-function", "--inline-function-prob", "90"],
    ["--max-pointer-depth", "5", "--max-array-dim", "2"],
]
ENDLESS = "did not end"


def run(command: list[str], seconds: float) -> tuple[int | str, str, str]:
    try:
        p = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=seconds)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return ENDLESS, "", ""


def find_runtime(csmith: Path) -> Path | None:
    """csmith.h where it is built or installed: csmith_version.h, which a build makes, may be elsewhere."""
    for up in list(csmith.resolve().parents)[:3]:
        for sub in ("runtime", "include", f"include/{csmith.name}"):
            if (up / sub / "csmith.h").is_file():
                return up / sub
    return None


class Run:
    def __init__(self, options: argparse.Namespace) -> None:
        self.o = options
        self.common = ["-w", "-ffp-contract=off", f"-I{options.runtime}"]
        # Newer clangs refuse what csmith writes with floats by default.
        self.reference = [options.reference, "-Wno-incompatible-pointer-types", *self.common]
        self.shapes = FLOATS if options.floats else SHAPES
        self.count: Counter[str] = Counter()
        self.next = options.first
        self.lock = threading.Lock()

    def program(self, seed: int, d: Path) -> tuple[str, str]:
        c = d / "program.c"
        if run([str(self.o.csmith), "-s", str(seed), *self.shapes[seed % len(self.shapes)], "-o", str(c)], 30)[0] != 0:
            return "csmith gave up", ""
        built = run([*self.reference, "-O0", str(c), "-lm", "-o", str(d / "reference")], 120)
        if built[0] != 0:
            return "reference refuses", built[2].strip()[:300]
        want = run([str(d / "reference")], 5)[:2]
        if want[0] == ENDLESS:
            return "reference does not end", ""
        wrong = []
        for level in self.o.levels:
            built = run([str(self.o.compiler), level, *self.o.flags, *self.common, str(c), "-lm", "-o", str(d / "ours")], 120)
            if built[0] != 0:
                # A panic says what is wrong first, and then where it was called from.
                wrong.append(f"{level}: the compiler: {built[0]} {built[2].strip()[:200]}")
                continue
            got = run([str(d / "ours")], 30)[:2]
            if got != want:
                wrong.append(f"{level}: {got[0]} {got[1].strip()[-80:]!r}, not {want[0]} {want[1].strip()[-80:]!r}")
        if not wrong:
            return "same", ""
        kind = "differs"
        said = "a compiler that fails needs no sanitizer"
        if not any(": the compiler: " in w for w in wrong):
            built = run([self.o.sanitizer, *self.common, "-O1", "-fsanitize=undefined,address",
                         "-fno-sanitize-recover=all", str(c), "-lm", "-o", str(d / "sanitized")], 180)
            if built[0] != 0:
                said = "not built with sanitizers: " + built[2].strip()[:300]
            else:
                seen = run([str(d / "sanitized")], 60)
                said = f"with sanitizers: {seen[0]} {seen[2].strip()[:300]}"
                if "runtime error" in seen[2] or "AddressSanitizer" in seen[2]:
                    kind = "undefined"
        self.o.keep.mkdir(parents=True, exist_ok=True)
        shutil.copy(c, self.o.keep / f"{seed}.c")
        text = "\n".join([*wrong, said])
        (self.o.keep / f"{seed}.txt").write_text(text + "\n")
        return kind, text

    def compared(self) -> int:
        return self.count["same"] + self.count["differs"]

    def work(self) -> None:
        while True:
            with self.lock:
                passed = sum(self.count.values()) - self.compared()
                # Where nearly nothing can be compared something else is wrong, and it would go on for ever.
                if self.compared() >= self.o.compared or passed > 50 + 3 * self.o.compared:
                    return
                seed = self.next
                self.next += 1
            with tempfile.TemporaryDirectory(prefix="csmith.") as d:
                kind, text = self.program(seed, Path(d))
            with self.lock:
                self.count[kind] += 1
                if kind in ("differs", "undefined"):
                    print(f"seed {seed} {kind}:\n  " + text.replace("\n", "\n  "), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("compiler", type=Path, help="a stogir-cc built with this backend")
    parser.add_argument("--csmith", default="csmith")
    parser.add_argument("--runtime", type=Path, help="the folder of csmith.h")
    parser.add_argument("--reference", default="clang", help="the compiler whose -O0 is right (default clang)")
    # clang on Linux often comes without the sanitizers' library, which gcc has.
    parser.add_argument("--sanitizer", default="gcc" if sys.platform == "linux" else "clang")
    parser.add_argument("--compared", type=int, default=300, help="how many programs to compare (default 300)")
    parser.add_argument("--first", type=int, default=1, help="the first seed (default 1)")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--levels", default=",".join(LEVELS), help="separated by commas (default all six)")
    parser.add_argument("--flags", default="", help="more for the compiler tested, such as '-g' or '-fPIC'")
    parser.add_argument("--floats", action="store_true", help="only programs that compute with floats")
    parser.add_argument("--look", action="store_true", help="only see that all it needs is there")
    parser.add_argument("--keep", type=Path, help="where programs that differ go (default a new temporary folder)")
    o = parser.parse_args()
    if o.compared < 1 or o.jobs < 1:
        parser.error("--compared and --jobs are at least 1")
    if not os.access(o.compiler, os.X_OK) or not o.compiler.is_file():
        parser.error(f"{o.compiler} is no program")
    o.compiler = o.compiler.resolve()
    found = shutil.which(o.csmith)
    if found is None:
        parser.error(f"there is no {o.csmith}: build csmith and name it by --csmith")
    o.csmith = Path(found)
    o.runtime = o.runtime or find_runtime(o.csmith)
    if o.runtime is None or not (o.runtime / "csmith.h").is_file():
        parser.error("csmith.h is not found: name its folder by --runtime")
    for tool in (o.reference, o.sanitizer):
        if shutil.which(tool) is None:
            parser.error(f"there is no {tool}")
    if o.look:
        return 0
    o.levels = o.levels.split(",")
    o.flags = o.flags.split()
    o.keep = o.keep or Path(tempfile.mkdtemp(prefix="csmith-differs."))

    r = Run(o)
    with ThreadPoolExecutor(o.jobs) as pool:
        for f in [pool.submit(r.work) for _ in range(o.jobs)]:
            f.result()
    others = ", ".join(f"{n} {k}" for k, n in sorted(r.count.items()) if k not in ("same", "differs"))
    print(f"csmith: seeds {o.first} to {r.next - 1}, {r.compared()} programs compared at {' '.join(o.levels)}, "
          f"{r.count['differs']} differ" + (f"; {others}" if others else ""))
    if r.count["differs"] or r.count["undefined"]:
        print(f"  kept in {o.keep}")
    if r.compared() < o.compared:
        print(f"csmith: only {r.compared()} of {o.compared} programs could be compared")
        return 1
    return 1 if r.count["differs"] else 0


if __name__ == "__main__":
    sys.exit(main())
