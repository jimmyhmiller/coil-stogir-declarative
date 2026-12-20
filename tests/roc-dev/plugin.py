#!/usr/bin/env python3
"""Build the in-process procedure plugin from Roc's own Zig module graph."""
import argparse
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys


HERE = Path(__file__).resolve().parent
ROOTS = ("backend", "lir", "layout", "base", "builtins", "boxy_runtime")


def module_arguments(log):
    # Keep Roc's generated options, imported module aliases and source paths.
    # The plugin needs only the modules reachable from its own imports.
    command = next((s for s in log.read_text().splitlines()
                    if " build-exe " in s and " -Mbackend=" in s and " --name roc " in s), None)
    if not command:
        raise SystemExit("Missing verbose Roc CLI build command in " + str(log))
    modules = {}
    deps = []
    words = iter(shlex.split(command))
    for word in words:
        if word == "--dep":
            deps.append(next(words))
        elif word.startswith("-M"):
            name = word[2:].split("=", 1)[0]
            modules[name] = deps, word
            deps = []
    seen = set()
    result = []

    def visit(key):
        if key in seen:
            return
        seen.add(key)
        refs, path = modules[key]
        for ref in refs:
            result.extend(["--dep", ref])
        result.append(path)
        for ref in refs:
            visit(ref.split("=")[-1])

    for key in ROOTS:
        visit(key)
    return result


def declarations():
    # Numeric values belong to Stogir's DSL. Regenerate the Zig declarations
    # to keep them synchronized with the checked-out backend.
    source = (HERE.parents[1] / "cir/cir.ops").read_text()
    result = []
    for category, name, storage in (("op", "Op", "i64"), ("type", "Type", "u8")):
        entries = re.findall(r"^" + category + r" ([-_A-Za-z0-9]+) (?:= )?([0-9]+)\b", source, re.M)
        if not entries:
            raise ValueError(f"No CIR {category} declarations found")
        result.append(f"pub const {name} = enum({storage}) {{")
        result.extend(f"    {op.replace('-', '_')} = {n}," for op, n in entries)
        result.append("};")
    return "\n".join(result) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="directory containing roc-source, zig and logs")
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--inspect", action="store_true", help="build the optional LIR inventory observer")
    task.add_argument("--test-lir", action="store_true", help="execute synthetic LIR and ABI tests")
    task.add_argument("--check", action="store_true", help="type-check the plugin")
    args = parser.parse_args()
    work = args.work.resolve()
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(work / "zig-cache"))
    out = work / "roc-dev"
    out.mkdir(exist_ok=True)
    name = "inspect" if args.inspect else "test" if args.test_lir else "plugin"
    cmd = [work / "zig/zig"]
    if args.test_lir:
        cmd.extend(["test", "-lc", "-Ofast"])
    else:
        cmd.extend(["build-lib", "-dynamic", "-Ofast", "-lc", "--name", "roc_" + name, "-fPIC"])
    if not args.inspect:
        (out / "ops.zig").write_text(declarations())
        cmd.extend([out / "cir.a", HERE / "worker.c", "--dep", "cir_ops"])
    for root in ROOTS:
        cmd.extend(["--dep", root])
    cmd.append("-Mroot=" + str(HERE / (name + ".zig")))
    cmd.extend(module_arguments(work / "logs/roc-dev-build.log"))
    if not args.inspect:
        cmd.append("-Mcir_ops=" + str(out / "ops.zig"))
    if not args.test_lir:
        cmd.append("-fno-emit-bin" if args.check else "-femit-bin=" + str(out / (name + ".dylib")))
    return subprocess.run(cmd, env=env, cwd=work / "roc-source").returncode


if __name__ == "__main__":
    sys.exit(main())
