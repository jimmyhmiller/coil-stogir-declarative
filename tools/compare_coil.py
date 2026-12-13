#!/usr/bin/env python3
"""Compare native and LLVM at -O2 on an identical Coil compiler checkout.

Use a compiler built from the tree under test, with the backend installed in
src/native-backend. See tools/README.md for the build and run commands.
"""
import argparse
import filecmp
import json
import os
from pathlib import Path
import re
import resource
import shlex
import statistics
import subprocess
import tempfile
import time

ENTRY = "src/compiler/dsls/entry.coil"
MODES = ("native", "llvm")


def measured(argv, counters=False):
    if counters:
        argv = ["perf", "stat", "--no-big-num", "-x,", "-e",
                "cycles:u,instructions:u,branches:u,branch-misses:u", "--", *argv]
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.monotonic()
    proc = subprocess.run(argv, text=True, capture_output=True)
    elapsed = time.monotonic() - start
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    if proc.returncode:
        raise SystemExit(f"{shlex.join(map(str, argv))} exited {proc.returncode}\n"
                         + proc.stdout + proc.stderr)
    metrics = {"wall_s": elapsed, "cpu_s": after.ru_utime - before.ru_utime
               + after.ru_stime - before.ru_stime}
    if counters:
        for key in ("cycles", "instructions", "branches", "branch-misses"):
            value = re.search(rf"^([0-9]+),[^,]*,{key}:u,", proc.stderr, re.M)
            if not value:
                raise SystemExit(f"Missing perf count for {key}\n" + proc.stderr)
            metrics[key] = int(value[1])
    return metrics, proc.stdout + proc.stderr


def compile_one(compiler, mode, obj, timings=True):
    flags = ["--timings"] if timings else []
    data, log = measured([compiler, "emit-obj", ENTRY, "--backend", mode,
                          "--meta-opt=2", "-O2", "--no-debug", "-o", obj, *flags])
    if timings:
        match = re.search(r"^\s*([\d.]+)\s+\d+%\s+\d+\s+backend.codegen\s*$", log, re.M)
        if not match:
            raise SystemExit("Missing backend.codegen timing\n" + log)
        data["codegen_s"] = float(match[1]) / 1000
    data["object_bytes"] = obj.stat().st_size
    return data


def run(args, work):
    llvm_flags = shlex.split(subprocess.check_output(
        [args.llvm_config, "--ldflags", "--libs", "--system-libs"], text=True))
    results = {"compile": {m: [] for m in MODES}, "check": {m: [] for m in MODES}}
    objects = {m: work / f"{m}.o" for m in MODES}
    for trial in range(args.builds):
        for m in MODES[::(-1)**trial]:
            sample = compile_one(args.compiler, m, objects[m])
            print(f"build {trial+1} {m} {sample}", flush=True)
            results["compile"][m].append(sample)

    for m in MODES:
        subprocess.run([args.cc, "-o", work / m, objects[m], *llvm_flags,
                        "-pthread", "-ldl", "-lm"], check=True)
    # Force a real second generation and compare bytes, including relocations.
    regenerated = work / "gen2.o"
    compile_one(work / "native", "native", regenerated, timings=False)
    if not filecmp.cmp(objects["native"], regenerated, shallow=False):
        raise SystemExit("Self-hosted native object differs from the host-produced one")
    print("Native compiler reproduced its object", flush=True)
    for trial in range(args.repeat + 1):
        for m in MODES[::(-1)**trial]:
            sample, _ = measured([work / m, "check", ENTRY, "--meta-opt=2"], args.perf)
            if trial:
                results["check"][m].append(sample)
                print(f"check {trial} {m} {sample}", flush=True)
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path, help="Coil source checkout")
    p.add_argument("compiler", type=Path, help="Coil executable with both backends")
    p.add_argument("--cc", default="cc")
    p.add_argument("--llvm-config", default=os.getenv("LLVM_CONFIG", "llvm-config"))
    p.add_argument("--builds", type=int, default=1)
    p.add_argument("--repeat", type=int, default=4)
    p.add_argument("--perf", action="store_true", help="count user-mode events with Linux perf")
    p.add_argument("--json", type=Path)
    p.add_argument("--keep", type=Path,
                   help="keep objects and executables in a new directory for profiling")
    args = p.parse_args()
    if min(args.repeat, args.builds) < 1:
        p.error("repeat and builds must be positive")
    args.compiler = args.compiler.resolve()
    output = args.json.resolve() if args.json else None
    keep = args.keep.resolve() if args.keep else None
    if keep and keep.exists():
        p.error("--keep needs a new directory")
    os.chdir(args.root)
    if not Path(ENTRY).is_file() or not args.compiler.is_file():
        p.error("provide the Coil source root and a compiler built from it")
    os.environ.update(COIL_STDLIB=str(Path("src/stdlib").resolve()), LC_ALL="C",
                      COIL_LLVM_LINK="dynamic", DECLARATIVE_THREADS="1")
    if keep:
        keep.mkdir(parents=True)
        results = run(args, keep)
    else:
        with tempfile.TemporaryDirectory() as td:
            results = run(args, Path(td).resolve())
    for phase, modes in results.items():
        for metric in modes["native"][0]:
            native, llvm = [statistics.median(x[metric] for x in modes[m]) for m in MODES]
            ratio = f"{native/llvm:.4f}" if llvm else "n/a"
            print(f"{phase} {metric} native {native:.3f} LLVM {llvm:.3f} "
                  f"native/LLVM {ratio}")
    if output:
        output.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
