#!/usr/bin/env python3
"""Make the library of floating point and division in whole numbers: tools/soft.py COIL TARGET OBJECT

Its symbols are weak: what another library has of them comes first. Needs llvm-objcopy.
rt/soft_routines.coil is compiled to CIR by COIL for the machine here, and that CIR, which has only
whole numbers in it, to OBJECT for TARGET (armv4t-none-eabi) by adapter/cir-cli.coil.
"""
import itertools
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCES = Path(__file__).resolve().parents[1]
MODULE = "native-backend.rt.soft-routines."


def text(coil, work):
    """The library as SCIR, its routines by the names that C calls them by."""
    done = subprocess.run([coil, "build", "rt/soft_routines.coil", "--emit", "obj", "--release", "--quiet", "--backend", "native",
                           "-o", Path(work) / "here.o"], cwd=SOURCES, env={**os.environ, "DECLARATIVE_SHOW": "scir:*"},
                          capture_output=True, text=True)
    if done.returncode or "(fn @" not in done.stdout:
        raise SystemExit(f"FAIL the library's CIR: exit {done.returncode}\n{done.stdout[-1000:]}{done.stderr[-3000:]}")
    said = done.stdout.replace("@" + MODULE, "@")
    # The text does not say that a last call is only one if it fits, which one of six words does not on ARM.
    numbers = itertools.count()

    def returned(call):
        name = f"last{next(numbers)}"
        return f"(let {name} (call {call[1]} -> i64))\n    (ret {name})"
    said = re.sub(r"\(tailcall (.*) -> i64\)", returned, said)
    if next(numbers) == 0 or "tailcall" in said or re.search(r"\bf(32|64)\b", said):
        raise SystemExit("FAIL the library's CIR is not in whole numbers with last calls of one result")
    return said


def library(coil, cir, target, made, level=1):
    """OBJECT for TARGET, by CIR, the command built from adapter/cir-cli.coil."""
    with tempfile.TemporaryDirectory(prefix="soft.") as work:
        source = Path(work) / "soft.scir"
        source.write_text(text(coil, work))
        done = subprocess.run([cir, "--target", target, "--backend", "native", f"-O{level}", "-o", made, source],
                              capture_output=True, text=True)
        if done.returncode:
            raise SystemExit(f"FAIL the library for {target}: {done.stdout[-1000:]}{done.stderr[-3000:]}")
        subprocess.run(["llvm-objcopy", "--weaken", made], check=True)


if __name__ == "__main__":
    coil, target, made = Path(sys.argv[1]).resolve(), sys.argv[2], Path(sys.argv[3]).resolve()
    with tempfile.TemporaryDirectory(prefix="soft.") as work:
        cir = Path(work) / "cir"
        subprocess.run([coil, "build", "adapter/cir-cli.coil", "--release", "--quiet", "-o", cir], cwd=SOURCES, check=True)
        library(coil, cir, target, made)
