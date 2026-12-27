#!/usr/bin/env python3
"""The backend's RISC-V code, run by QEMU on a machine with no system under it.

    tools/riscv64.py <coil> [--count N] [--levels 0123] [--built DIR]

Everything is made on this machine, which no RISC-V code runs on, and linked with C from clang.
At every level:

  - operations: a function for each operation of CIR, against this machine's own code straight
    from CIR; and this machine's optimized code against that as well;
  - calls: random functions that C calls and that call C, against the convention as clang has it;
  - rounds: a loop come to from two places, whose ends small code shares (tests/endings.coil);
  - clients: the ABI, control, transfer, reference and thread tests of the module writer (tests/output-*);
  - assembly: functions with assembly of the machine's in them (tests/inline-asm.coil);
  - fuzz: COUNT random CIR functions against CIR's interpreter.

It needs clang and ld.lld that know RISC-V, and qemu-system-riscv64."""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
HERE = TESTS / "riscv64"
sys.path.insert(0, str(HERE))
import calls  # noqa: E402
import operations  # noqa: E402

TARGET = "riscv64-unknown-linux-gnu"
HOST = "arm64-apple-macosx11.0.0" if sys.platform == "darwin" else f"{platform.machine().lower()}-unknown-linux-gnu"
CHUNK = 250          # as many functions as output-fuzz-cross.c can name in an exit code
SIGNATURES = 400     # and in one program of the calls
CLIENTS = ("adapter/cir-cli.coil", "endings.coil", "output-fuzz.coil", "output.coil", "output-system.coil", "inline-asm.coil")


class Failed(Exception):
    pass


def run(*argv, cwd, timeout=300) -> str:
    argv = [str(a) for a in argv]
    try:
        done = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Failed(f"{' '.join(argv)} did not finish in {timeout} s") from None
    text = done.stdout.decode(errors="replace")
    if done.returncode != 0:
        raise Failed(f"{' '.join(argv)} exited {done.returncode}:\n{text[-3000:]}")
    return text


def clang() -> str:
    """A clang that has RISC-V, which Apple's does not."""
    for name in (os.environ.get("CLANG"), "/opt/homebrew/opt/llvm/bin/clang", "clang"):
        if name and shutil.which(name) and "riscv64" in subprocess.run([name, "--print-targets"], stdout=subprocess.PIPE,
                                                                       stderr=subprocess.DEVNULL, text=True).stdout:
            return name
    raise SystemExit("riscv64 FAIL  no clang that compiles for RISC-V: set CLANG to one")


class Tests:
    def __init__(self, coil: str, work: Path, built: Path):
        self.coil, self.work, self.built, self.clang = coil, work, built, clang()
        for tool in ("ld.lld", "qemu-system-riscv64", "cc"):
            if not shutil.which(tool):
                raise SystemExit(f"riscv64 FAIL  needs {tool}")

    def place(self, name: str) -> Path:
        path = self.work / name
        path.mkdir()
        return path

    def build(self, source: str) -> None:
        run(self.coil, "build", source, "-O0", "-o", self.built / Path(source).stem, timeout=900,
            cwd=ROOT if source.startswith("adapter/") else TESTS)

    def c(self, at: Path, source: Path, to: str) -> None:
        run(self.clang, "-target", TARGET, "-march=rv64gc", "-mabi=lp64d", "-mcmodel=medany", "-O2", "-std=c23",
            "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-I.", f"-I{TESTS}", "--embed-dir=.",
            "-c", source, "-o", to, cwd=at)

    def cir(self, at: Path, source: str, to: str, target: str, level) -> None:
        run(self.built / "cir-cli", "--target", target, "--backend", "native", f"-O{level}", "-o", to, source, cwd=at)

    def emulate(self, at: Path, program: str, *objects: str) -> None:
        run("ld.lld", "-static", "-T", HERE / "link.ld", "-o", program, self.work / "boot.o", *objects, cwd=at)
        run("qemu-system-riscv64", "-M", "virt", "-m", "256M", "-bios", "none", "-nographic", "-monitor", "none",
            "-serial", "stdio", "-kernel", program, cwd=at, timeout=120)

    # Each of these makes what every level needs, and gives a job for each.
    def operations(self, levels: str):
        at = self.place("operations")
        cir, header = operations.write()
        (at / "operations.cir").write_text(cir)
        (at / "operations.h").write_text(header)

        def host(level) -> str:
            self.cir(at, "operations.cir", f"host{level}.o", HOST, level)
            run("cc", "-DHOST", "-O1", "-I.", HERE / "operations.c", f"host{level}.o", "-o", f"host{level}", cwd=at)
            return run(f"./host{level}", cwd=at)

        want = host(0)
        (at / "want.h").write_text(want)
        self.c(at, HERE / "operations.c", "caller.o")
        self.c(at, HERE / "memory.c", "memory.o")
        self.c(at, HERE / "divide.c", "divide.o")

        def here(level):
            got, count = host(level).split(), len(want.split()) // len(operations.functions())
            for i, (name, _, _) in enumerate(operations.functions()):
                if got[i * count:(i + 1) * count] != want.split()[i * count:(i + 1) * count]:
                    raise Failed(f"{HOST}: {name} gives something else at -O{level} than at -O0")

        def there(level):
            self.cir(at, "operations.cir", f"rv{level}.o", TARGET, level)
            self.emulate(at, f"rv{level}", "caller.o", "memory.o", "divide.o", f"rv{level}.o")
        return ([(f"operations O{n}", lambda n=n: there(n)) for n in levels]
                + [(f"operations here O{n}", lambda n=n: here(n)) for n in levels if n != "0"])

    def calls(self, levels: str, seeds: int):
        def job(seed):
            at = self.place(f"calls{seed}")
            cir, c = calls.write(SIGNATURES, seed)
            (at / "calls.cir").write_text(cir)
            (at / "calls.c").write_text(c)
            self.c(at, at / "calls.c", "caller.o")
            for level in levels:
                self.cir(at, "calls.cir", f"calls{level}.o", TARGET, level)
                self.emulate(at, f"calls{level}", "caller.o", f"calls{level}.o")
        return [(f"calls, seed {seed}", lambda seed=seed: job(seed)) for seed in range(1, seeds + 1)]

    def rounds(self, levels: str):
        at = self.place("rounds")
        (at / "rounds.cir").write_text(run(self.built / "endings", "text", cwd=at))
        self.c(at, HERE / "rounds.c", "caller.o")

        def job(level):
            self.cir(at, "rounds.cir", f"rounds{level}.o", TARGET, level)
            self.emulate(at, f"rounds{level}", "caller.o", f"rounds{level}.o")
        return [(f"rounds O{level}", lambda level=level: job(level)) for level in [*levels, "s", "z"]]

    def clients(self, levels: str):
        def job(case):
            at = self.place(case)
            self.c(at, HERE / "thread.c" if case == "thread" else TESTS / f"output-{case}.c", "caller.o")
            self.c(at, HERE / "memory.c", "memory.o")
            tool = [self.built / "output"] if case == "main" else [self.built / "output-system", case]
            for level in levels:
                run(*tool, TARGET, "native", level, "object", f"{case}{level}.o", cwd=at)
                self.emulate(at, f"{case}{level}", "caller.o", "memory.o", f"{case}{level}.o")
        return [(f"client {case}", lambda case=case: job(case))
                for case in ("main", "abi", "control", "transfers", "thread")]

    def assembly(self, levels: str):
        at = self.place("assembly")
        lines = run(self.built / "inline-asm", "write", cwd=at).splitlines()
        (at / "cases.cir").write_text("\n".join(line for line in lines if not line.startswith(";;")) + "\n")
        (at / "cases.h").write_text("".join(line[2:] + "\n" for line in lines if line.startswith(";;")))
        self.c(at, HERE / "assembly.c", "caller.o")
        self.c(at, HERE / "memory.c", "memory.o")

        def job(level):
            self.cir(at, "cases.cir", f"cases{level}.o", TARGET, level)
            self.emulate(at, f"cases{level}", "caller.o", "memory.o", f"cases{level}.o")
        return [(f"assembly O{level}", lambda level=level: job(level)) for level in levels]

    def fuzz(self, levels: str, count: int):
        def job(level, size, first):
            n = min(CHUNK, count + 1 - first)
            at = self.place(f"fuzz{level}{size}-{first}")
            (at / "seeds.h").write_text("".join(f"SEED({s})\n" for s in range(first, first + n)))
            run(self.built / "output-fuzz", TARGET, "native", level, "fuzz.o", first, n, size, cwd=at)
            self.c(at, TESTS / "output-fuzz-cross.c", "caller.o")
            self.c(at, HERE / "divide.c", "divide.o")
            try:
                self.emulate(at, "fuzz", "caller.o", "divide.o", "fuzz.o")
            except Failed as failed:
                raise Failed(f"{failed}\n(an exit code of K up to {n} is seed {first - 1} + K)") from None
            shutil.rmtree(at)
        kinds = [(level, "object") for level in levels] + [("2", size) for size in ("small", "smallest") if "2" in levels]
        return [(f"fuzz O{level} {size}, seeds {first} on", lambda level=level, size=size, first=first: job(level, size, first))
                for first in range(1, count + 1, CHUNK) for level, size in kinds]


def check(coil: str, count: int, levels: str = "0123", built: Path | None = None) -> None:
    work = Path(tempfile.mkdtemp(prefix="stogir-riscv64."))
    tests = Tests(coil, work, built or work)
    run(tests.clang, "-target", TARGET, "-march=rv64gc", "-c", HERE / "boot.s", "-o", "boot.o", cwd=work)
    try:
        # A build takes some gigabytes.
        missing = [source for source in CLIENTS if not (tests.built / Path(source).stem).exists()]
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(tests.build, missing))
        jobs = (tests.operations(levels) + tests.calls(levels, max(1, count // 1000)) + tests.rounds(levels) + tests.clients(levels)
                + tests.assembly(levels) + tests.fuzz(levels, count))
    except Failed as failed:
        raise SystemExit(f"riscv64 FAIL  {failed}\n(in {work})") from None

    def go(job):
        try:
            job[1]()
        except Failed as failed:
            return f"{job[0]}: {failed}"
    with ThreadPoolExecutor(max(2, (os.cpu_count() or 4) // 2)) as pool:
        bad = [text for text in pool.map(go, jobs) if text]
    if bad:
        raise SystemExit("\n".join(f"riscv64 FAIL  {text}" for text in bad) + f"\n(in {work})")
    shutil.rmtree(work)
    print(f"ok   riscv64: operations, calls, rounds, clients, assembly and {count} CIR programs at -O{', -O'.join(levels)}"
          + (", and small and smallest" if "2" in levels else ""))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("compiler")
    parser.add_argument("--count", type=int, default=6000, help="CIR programs to run at each level (default 6000)")
    parser.add_argument("--levels", default="0123", help="which levels (default 0123)")
    parser.add_argument("--built", type=Path, help="a directory to keep the built tools in, and to use those there from")
    args = parser.parse_args()
    if args.built:
        args.built.mkdir(parents=True, exist_ok=True)
        args.built = args.built.resolve()
    check(str(Path(args.compiler).resolve()), args.count, args.levels, args.built)


if __name__ == "__main__":
    main()
