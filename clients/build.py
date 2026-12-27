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
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
from generate import generate

ROOT = Path(__file__).resolve().parents[1]


def build(coil: str, dest: Path, *, targets: bool = False, level: int = 1) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    if os.sep in coil:
        coil = str(Path(coil).resolve())
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work = Path(tmp)
        abi = work / "abi.h"
        source = "adapter/cir-target-client.coil" if targets else "adapter/cir-client.coil"
        command = [coil, "build", "--release", f"-O{level}"]

        def compile(*args: str | Path) -> None:
            subprocess.run([*command, *args], cwd=ROOT, check=True)

        def describe(name: str) -> dict:
            compile(f"adapter/{name}.coil", "-o", work / name)
            return json.loads(subprocess.check_output([work / name], cwd=ROOT))

        # The library is by far the longest, so what describes it is made beside it.
        with ThreadPoolExecutor() as pool:
            library = pool.submit(compile, source, "--lib", "--emit-header", abi, "-o", work / "libcir.a")
            schema = pool.submit(describe, "cir-schema")
            interfaces = pool.submit(describe, "client-schema")
            library.result()
        builder, module = interfaces.result()
        generate(schema.result(), abi.read_text(), work, builder, module if targets else None)
        (work / "cir.json").write_text(json.dumps(schema.result(), indent=2) + "\n")
        for name in ("cir.h", "libcir.a", "cir.json", "ops.rs", "abi.rs", *(["module.rs"] if targets else [])):
            (work / name).replace(dest / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coil", default=os.environ.get("COIL", "coil"))
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "cir-sdk")
    parser.add_argument("--targets", action="store_true",
                        help="include target selection, module compilation and the LLVM and Wasm writers")
    parser.add_argument("--level", type=int, choices=range(4), default=1,
                        help="how well the library itself is optimized: 0 builds soonest and compiles slowest")
    options = parser.parse_args()
    build(options.coil, options.out.resolve(), targets=options.targets, level=options.level)
