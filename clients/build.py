#!/usr/bin/env python3
"""Build a matched native library, C header and Rust bindings locally."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from generate import generate

ROOT = Path(__file__).resolve().parents[1]


def build(coil: str, dest: Path, *, targets: bool = False) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    if os.sep in coil:
        coil = str(Path(coil).resolve())
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work = Path(tmp)
        reader = work / "schema"
        abi = work / "abi.h"
        command = [coil, "build", "--release", "-O1"]
        subprocess.run([*command, "adapter/cir-schema.coil", "-o", reader], cwd=ROOT, check=True)
        schema = json.loads(subprocess.check_output([reader], cwd=ROOT))
        source = "adapter/cir-target-client.coil" if targets else "adapter/cir-ffi.coil"
        subprocess.run([*command, source, "--lib", "--emit-header", abi,
                        "-o", work / "libcir.a"], cwd=ROOT, check=True)
        generate(schema, abi.read_text(), work)
        (work / "cir.json").write_text(json.dumps(schema, indent=2) + "\n")
        for name in ("cir.h", "libcir.a", "cir.json", "ops.rs", "abi.rs"):
            (work / name).replace(dest / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coil", default=os.environ.get("COIL", "coil"))
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "cir-sdk")
    parser.add_argument("--targets", action="store_true",
                        help="include target selection, module compilation and the LLVM and Wasm writers")
    options = parser.parse_args()
    build(options.coil, options.out.resolve(), targets=options.targets)
