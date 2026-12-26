#!/usr/bin/env python3
"""Build Stogir's Coil LLVM-C drop-in library and llvm-config SDK."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def find_llvm_includedir() -> str:
    for candidate in (
        os.environ.get("LLVM_INCLUDEDIR"),
        "/opt/homebrew/opt/llvm/include",
        "/usr/local/opt/llvm/include",
        "/usr/include/llvm-23",
        "/usr/include",
    ):
        if candidate and Path(candidate, "llvm-c", "Core.h").exists():
            return str(Path(candidate).resolve())
    llvm_cfg = shutil.which("llvm-config")
    if llvm_cfg:
        inc = subprocess.check_output([llvm_cfg, "--includedir"], text=True).strip()
        if Path(inc, "llvm-c", "Core.h").exists():
            return inc
    return "/opt/homebrew/opt/llvm/include"


def host_triple() -> str:
    mach = platform.machine().lower()
    sysname = platform.system().lower()
    if sysname == "darwin":
        arch = "arm64" if mach in ("arm64", "aarch64") else "x86_64"
        return f"{arch}-apple-macosx14.0.0"
    arch = "aarch64" if mach in ("arm64", "aarch64") else "x86_64"
    return f"{arch}-unknown-linux-gnu"


def write_llvm_config(dest: Path, includedir: str, libdir: Path, is_darwin: bool) -> None:
    bindir = dest / "bin"
    bindir.mkdir(parents=True, exist_ok=True)
    cfg = bindir / "llvm-config"
    triple = host_triple()
    lib_ext = "dylib" if is_darwin else "so"
    script = f"""#!/usr/bin/env python3
import sys
from pathlib import Path

PREFIX = {str(dest)!r}
INCLUDEDIR = {includedir!r}
LIBDIR = {str(libdir)!r}
BINDIR = {str(bindir)!r}
TRIPLE = {triple!r}
LIB_EXT = {lib_ext!r}

args = sys.argv[1:]
link_shared = "--link-shared" in args
out = []
i = 0
while i < len(args):
    a = args[i]
    if a == "--version":
        out.append("23.1.4")
    elif a == "--prefix":
        out.append(PREFIX)
    elif a == "--includedir":
        out.append(INCLUDEDIR)
    elif a == "--libdir":
        out.append(LIBDIR)
    elif a == "--bindir":
        out.append(BINDIR)
    elif a in ("--cflags", "--cppflags", "--cxxflags"):
        out.append(f"-I{{INCLUDEDIR}} -D__STDC_CONSTANT_MACROS -D__STDC_FORMAT_MACROS -D__STDC_LIMIT_MACROS")
    elif a == "--ldflags":
        out.append(f"-L{{LIBDIR}} -Wl,-rpath,{{LIBDIR}}")
    elif a == "--libs":
        if link_shared:
            out.append("-lLLVM")
        else:
            out.append(str(Path(LIBDIR) / "libLLVM.a"))
        # Consume following component names until next flag
        while i + 1 < len(args) and not args[i + 1].startswith("-"):
            i += 1
    elif a == "--libnames":
        out.append(f"libLLVM.{{LIB_EXT}}" if link_shared else "libLLVM.a")
        while i + 1 < len(args) and not args[i + 1].startswith("-"):
            i += 1
    elif a == "--libfiles":
        out.append(str(Path(LIBDIR) / (f"libLLVM.{{LIB_EXT}}" if link_shared else "libLLVM.a")))
        while i + 1 < len(args) and not args[i + 1].startswith("-"):
            i += 1
    elif a == "--system-libs":
        out.append("-lm -ldl" if LIB_EXT == "so" else "-lm")
    elif a == "--host-target":
        out.append(TRIPLE)
    elif a == "--targets-built":
        out.append("AArch64 ARM X86 RISCV WebAssembly")
    elif a == "--components":
        out.append("all all-targets analysis bitreader bitwriter codegen core executionengine irreader linker mc mcjit native nativecodegen object orcjit passes support target")
    elif a == "--shared-mode":
        out.append("shared" if link_shared else "static")
    elif a == "--has-rtti":
        out.append("NO")
    elif a == "--assertion-mode":
        out.append("OFF")
    elif a == "--build-mode":
        out.append("Release")
    elif a in ("--link-shared", "--link-static", "--ignore-libllvm"):
        pass
    i += 1

print(" ".join(out))
"""
    cfg.write_text(script)
    cfg.chmod(cfg.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def build(coil: str, dest: Path, opt: str, shared: bool) -> None:
    libdir = dest / "lib"
    libdir.mkdir(parents=True, exist_ok=True)
    is_darwin = platform.system() == "Darwin"
    flags = ["--release", f"-{opt}"] if opt != "O0" else ["-O0"]

    static_lib = libdir / "libLLVM.a"
    subprocess.run(
        [coil, "build", "llvmc/lib.coil", "--lib", *flags, "-o", str(static_lib)],
        cwd=ROOT,
        check=True,
    )
    # Also symlink libLLVM-C.a -> libLLVM.a for convenience
    alias_a = libdir / "libLLVM-C.a"
    if alias_a.exists() or alias_a.is_symlink():
        alias_a.unlink()
    alias_a.symlink_to("libLLVM.a")

    if shared:
        ext = "dylib" if is_darwin else "so"
        shared_lib = libdir / f"libLLVM.{ext}"
        subprocess.run(
            [coil, "build", "llvmc/lib.coil", "--shared", *flags, "-o", str(shared_lib)],
            cwd=ROOT,
            check=True,
        )
        if is_darwin:
            subprocess.run(
                ["install_name_tool", "-id", "@rpath/libLLVM.dylib", str(shared_lib)],
                check=True,
            )
        alias_s = libdir / f"libLLVM-C.{ext}"
        if alias_s.exists() or alias_s.is_symlink():
            alias_s.unlink()
        alias_s.symlink_to(f"libLLVM.{ext}")

    includedir = find_llvm_includedir()
    write_llvm_config(dest, includedir, libdir, is_darwin)
    print(f"Built Stogir LLVM-C SDK in {dest}")
    print(f"  llvm-config: {dest / 'bin' / 'llvm-config'}")
    print(f"  static lib:  {static_lib}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coil", default=os.environ.get("COIL", "coil"))
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "llvm-c-sdk")
    parser.add_argument("--opt", default="O1", choices=("O0", "O1", "O2"))
    parser.add_argument("--no-shared", action="store_true")
    opts = parser.parse_args()
    build(opts.coil, opts.out.resolve(), opts.opt, not opts.no_shared)
