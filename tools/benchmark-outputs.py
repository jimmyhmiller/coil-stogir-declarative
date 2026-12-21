#!/usr/bin/env python3
"""Time the public CIR object API on the same checked inputs for every backend.

The generator times resolution and compilation separately. Each invocation
starts with a new module. Generation, interpretation, writing the output,
linking and execution are outside both timers. External LLVM tool startup,
optimization, verification and code generation are inside the relevant timer.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import statistics
import tempfile

import outputs as gate


def positive(text):
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return n


def sample(exe, target, backend, level, args):
    report = gate.fuzz_object(exe, target, backend, level, args.first, args.count)
    times = {k: int(v) for k, v in re.findall(r"^(resolve|compile)-ns=(\d+)$", report, re.M)}
    gate.require(times.keys() == {"resolve", "compile"}, f"missing timings in {report}")
    return {"resolve_ns": times["resolve"], "compile_ns": times["compile"],
            "object_bytes": Path("fuzz.o").stat().st_size}


def measure(compiler, args):
    exe = gate.build(compiler, "output-fuzz", "-O2", "--no-debug")
    oracle = None
    rows = []
    print("target                    backend opt   resolve-ms  compile-ms   us/function   object-B")
    for target in (gate.HOST, "wasm32", "wasm64"):
        pair = ("native" if target == gate.HOST else "wasm", "llvm")
        for level in args.levels:
            samples = {backend: [] for backend in pair}
            for trial in range(args.trials):
                for backend in (pair if trial % 2 == 0 else reversed(pair)):
                    samples[backend].append(sample(exe, target, backend, level, args))
                    current = Path("fuzz.o.expected").read_bytes()
                    if oracle is None:
                        oracle = current
                    gate.require(current == oracle, f"interpreter mismatch for {target} {backend} O{level}")
            for backend, data in samples.items():
                resolve, compile_ns, size = (statistics.median(d[k] for d in data)
                                             for k in ("resolve_ns", "compile_ns", "object_bytes"))
                print(f"{target:25} {backend:7} O{level} {resolve / 1e6:12.4f} {compile_ns / 1e6:11.3f}"
                      f" {compile_ns / (1000 * args.count):13.2f} {size:10.0f}", flush=True)
                rows.append({"target": target, "backend": backend, "level": level, "samples": data})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path, help="Coil compiler to build the native CIR generator")
    parser.add_argument("--first", type=positive, default=1, help="first CIR seed")
    parser.add_argument("--count", type=positive, default=250, help="functions per module")
    parser.add_argument("--trials", type=positive, default=3)
    parser.add_argument("--levels", type=int, nargs="+", choices=range(4), default=[0, 2, 3])
    parser.add_argument("--json", type=Path, help="record tool versions and all timings")
    args = parser.parse_args()
    compiler = args.compiler.resolve(strict=True)
    versions = {"host": platform.platform(), "coil": gate.run(compiler, "--version").strip()}
    for tool in ("opt", "llc", "clang", "wasm-ld", "node", "wasm-tools"):
        versions[tool] = gate.run(tool, "--version").splitlines()[0].strip()
    print(versions, flush=True)
    here = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="stogir-benchmark-") as work:
        os.chdir(work)
        try:
            rows = measure(compiler, args)
        finally:
            os.chdir(here)
    if args.json:
        args.json.write_text(json.dumps({"versions": versions, "first": args.first,
                                         "functions": args.count, "measurements": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main()
