#!/usr/bin/env python3
"""Exercise the public output APIs on Linux x86-64 or Apple silicon.

Run directly or with tools/check.py --outputs. Compile the clients from
source. All other files live in a fresh temporary directory. Missing tools,
translates that time out, invalid binaries and wrong results fail the run.

The checks are pieces (pieces()), each in a process and a directory of its own;
--jobs N runs N of them at once. A piece begins once what it needs has passed.
When one fails, that is said at once, those that run are finished, no other
begins, and the failures are said again at the end.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path
from typing import Callable, NamedTuple

sys.dont_write_bytecode = True
import arm  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
LEVELS = (0, 2)
DARWIN = sys.platform == "darwin"
HOST = "arm64-apple-macosx11.0.0" if DARWIN else "x86_64-unknown-linux-gnu"
APPLE = "arm64-apple-macosx11.0.0"
WIN64 = "x86_64-pc-windows-msvc"
ARCHES = ("aarch64", "aarch64_be", "riscv32", "riscv64")
CLIENTS = ("output", "output-fuzz", "output-system", "output-errors", "llvm-tools", "wasm-only", "wasm-instructions", "output-numeric")
# Forbid both discovery and direct lookup of LLVM executables while emitting.
ISOLATED = {"PATH": "/nonexistent", "LLVM_CONFIG": "/nonexistent/llvm-config"}


def require(test, reason):
    if not test:
        raise SystemExit(f"outputs FAIL  {reason}")


said = time.monotonic()


def ok(message):
    """Say what was checked, and the seconds since the last thing said."""
    global said
    before, said = said, time.monotonic()
    print(f"ok   {message} [{said - before:.1f} s]", flush=True)


def run(*args, cwd=None, env=None, timeout=180, out=None):
    command = list(map(str, args))
    try:
        finished = subprocess.run(command, cwd=cwd, timeout=timeout, stdin=subprocess.DEVNULL,
                                  stdout=out or subprocess.PIPE, stderr=subprocess.PIPE,
                                  env={**os.environ, **(env or {})})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(f"outputs FAIL  {shlex.join(command)}\n{exc}") from exc
    stdout = (finished.stdout or b"").decode(errors="replace")
    if finished.returncode != 0:
        stderr = finished.stderr.decode(errors="replace")
        raise SystemExit(f"outputs FAIL  {shlex.join(command)} exited {finished.returncode}\n"
                         f"{stdout[-3000:]}\n{stderr[-3000:]}")
    return stdout


WORK = Path()  # Where the pieces have their directories, in each of their processes.


def set_work(work):
    global WORK
    WORK = work


def built(name):
    """A program that a piece of its own compiled."""
    return WORK / "built" / name


def tools(own):
    have = (sys.platform, platform.machine().lower())
    require(have in {("linux", "x86_64"), ("darwin", "arm64")}, f"no host C caller setup for {have}")
    cmds = ["cc", "cargo", "opt", "llc", "clang", "llvm-readobj", "llvm-dwarfdump", "node", "wasm-tools", "wasm-ld"]
    if DARWIN:
        cmds.append("otool")
    else:
        cmds += ["ldd", "ld.lld", "ld64.lld", "lld-link", "qemu-arm", *[f"qemu-{arch}" for arch in ARCHES]]
    wasm = ("node", "wasm-tools", "wasm-ld")
    cmds = [name for name in cmds if not (own and name in wasm)]
    missing = [name for name in cmds if not shutil.which(name)]
    require(not missing, f"need {', '.join(missing)} on PATH")
    require(own or int(run("node", "-p", "process.versions.node.split('.')[0]")) >= 24,
            "use Node 24 or later for memory64 and table64")
    for tool in ("opt", "llc", "clang", *(() if own else wasm)):
        print(run(tool, "--version").strip().splitlines()[0], flush=True)


def build(compiler, name, *options):
    exe = Path.cwd() / name
    run(compiler, "build", f"{name}.coil", "--backend", "native", *(options or ("-O0",)),
        "-o", exe, cwd=TESTS, timeout=600)
    deps = run("otool", "-L", exe) if DARWIN else run("ldd", exe)
    require("libllvm" not in deps.lower() and "libclang" not in deps.lower(),
            f"{name} unexpectedly links LLVM\n{deps}")
    return exe


def client(case, target, backend, level, kind, path, features="", cpu=""):
    args = [built("output")] if case == "main" else [built("output-system"), case]
    actual = backend
    if backend == "auto":
        actual = ("llvm" if kind == "llvm-ir" else "wasm" if target.startswith("wasm")
                  else "native" if target == HOST or target.startswith(("arm64-apple-macos", "arm64-apple-darwin"))
                  else "llvm")
    options = [features]
    if cpu:
        options.extend([cpu] if case == "main" else ["default", cpu])
    out = run(*args, target, backend, level, kind, path, *options, env=None if actual == "llvm" else ISOLATED)
    if case == "main":
        size = (2 if target.startswith(("avr-", "msp430-")) else
                4 if target.startswith(("wasm32", "riscv32")) else 8)
        require(f"backend={actual} " in out and f"pointer={size} layout=" in out, f"{target} selected {out}")
        if target.startswith("aarch64_be"):
            require("layout=E-" in out, "expected big endian data layout")
    if kind == "llvm-ir":
        verify_ir(path, target)
    elif target.startswith("wasm"):
        validate(path)


def verify_ir(path, target):
    run("opt", "-passes=verify", "-disable-output", path)
    ir = Path(path).read_text()
    expected = f'target triple = "{target}"'
    if expected not in ir:
        # opt may insert an implicit vendor/OS field for a short triple.
        lines = run("opt", f"-mtriple={target}", "-S", "-o", "-", os.devnull).splitlines()
        expected = next(line for line in lines if line.startswith("target triple = "))
    require(expected in ir and 'target datalayout = "' in ir, f"wrong target in {path}, expected {expected}")


def narrow_abi(target, cpu=""):
    # Use the same widths even when a C int is smaller than a CIR word.
    types = ("_Bool", "__INT8_TYPE__", "__UINT8_TYPE__", "__INT16_TYPE__", "__UINT16_TYPE__",
             "__INT32_TYPE__", "__UINT32_TYPE__", "__INT64_TYPE__", "__UINT64_TYPE__")
    Path("boundary.c").write_text("".join(
        f"{ty} boundary_{i}({ty if i else '__INT64_TYPE__'} x) {{ return x; }}\n" for i, ty in enumerate(types)))
    c = run("clang", "-target", target, *([f"-mmcu={cpu}"] if cpu else []),
            "-ffreestanding", "-S", "-emit-llvm", "boundary.c", "-o", "-")
    client("boundary", target, "llvm", 0, "llvm-ir", "boundary.ll", cpu=cpu)
    ir = Path("boundary.ll").read_text()

    def attrs(text):
        return [(name, re.findall(r"\b(?:i\d+|signext|zeroext)\b", ret),
                 re.findall(r"\b(?:i\d+|signext|zeroext)\b", arg))
                for ret, name, arg in re.findall(r"^define (.*) @(boundary_\d+)\(([^)]*)\)", text, re.M)]

    actual, expected = attrs(ir), attrs(c)
    require(len(expected) == len(types) and actual == expected,
            f"{target} narrow C ABI mismatch\nStogir {actual}\nClang  {expected}")


def validate(path, *flags):
    run("wasm-tools", "validate", *flags, path)


def wasm_instructions():
    """Each instruction in wasm.isa, by its name, has the number and the types that wasm-tools knows it by."""
    names = run(built("wasm-instructions"), "instructions.wasm", env=ISOLATED).split()
    validate("instructions.wasm")
    text = run("wasm-tools", "print", "instructions.wasm")
    found = [[line.split()[0] for line in body.splitlines()[1:] if line.strip() not in ("", ")")]
             for body in re.split(r"(?m)^  \(func ", text)[1:]]
    found = [re.sub("[._]", "-", next(op for op in ops if op != "local.get")) for ops in found]
    require(len(names) > 200 and found == names,
            f"instructions by another name: {len(names)} and {len(found)}, {[pair for pair in zip(names, found) if pair[0] != pair[1]]}")
    ok(f"{len(names)} WebAssembly instructions, each with the name and the types it has elsewhere")


def node(name, *args):
    return run("node", TESTS / f"output-{name}.mjs", *args)


def text_targets():
    """Drive the text reader through the same target and module API."""
    exe = built("cir")
    src = TESTS / "cir-text/dispatch.cir"
    flat = src.read_bytes()
    sexpr = run(exe, "--to", "scir", src).encode()
    require(run(exe, "--check", src) == "", "the compiler's text check printed output")

    def invoke(*args, data=flat, status=0, message=b"", isolated=True):
        result = subprocess.run([exe, *args], input=data, capture_output=True, timeout=120,
                                env={**os.environ, **(ISOLATED if isolated else {})})
        require(result.returncode == status and message in result.stderr,
                f"cir {args} returned {result.returncode}: {result.stderr[-1000:]!r}")
        return result.stdout

    require(invoke("--to", "cir", "-", data=sexpr) == flat, "the compiler changed a text round trip")
    # Exercise the private copies used by compilation with narrow operations
    # and memory access facts. Different domains can still alias at runtime.
    access = TESTS / "cir-text/access.cir"
    scir = Path("access.scir")
    require(not invoke("--to", "scir", access, "-o", scir), "text file output also printed on stdout")
    require(invoke("--to", "cir", scir, "-o", "-") == access.read_bytes(), "lost memory access facts")
    for arch in ("wasm32", "wasm64"):
        triple = f"{arch}-unknown-unknown"
        module = f"text-{arch}.wasm"
        args = ["--target", triple, "--to", "wasm", "-O2", "--print-backend"]
        binary = invoke(*args, "--from", "scir", "-o", "-", data=sexpr, message=b"backend=wasm ")
        require(not invoke(*args, "-o", module, src, message=b"backend=wasm "),
                "writing a named artifact must leave stdout empty")
        require(binary == Path(module).read_bytes(), "file and stdin disagreed on Wasm bytes")
        validate(module)
        node("clients", module)
        invoke(*args, "--wasm-strip", "-o", "stripped-text.wasm", src)
        validate("stripped-text.wasm")
        node("clients", "--stripped", "stripped-text.wasm")
        invoke("--target", triple, "--wasm-strip", "-o", "bad-strip.o", src,
               status=1, message=b"stripping requires")
        invoke(*args, "-o", "access.wasm", scir)
        node("access", "access.wasm")
    for requested, name in (("auto", "native"), ("llvm", "llvm")):
        invoke("--backend", requested, "--target", HOST, "-o", "text.o", "--print-backend", "-O0",
               message=f"backend={name} ".encode(), isolated=name == "native")
        flags = [] if DARWIN else ["-no-pie"]
        run("clang", *flags, TESTS / "output-clients.c", "text.o", "-o", "text-caller")
        run("./text-caller")
        invoke("--backend", requested, "--target", HOST, "-O2", "-o", "access.o", scir,
               isolated=name == "native")
        run("clang", *flags, TESTS / "output-access.c", "access.o", "-o", "access-caller")
        run("./access-caller")
        for level in (*LEVELS, "s", "z"):
            invoke("--backend", requested, "--target", HOST, f"-O{level}", "-o", "packed.o",
                   TESTS / "cir-text/packed.cir", isolated=name == "native")
            run("clang", *flags, TESTS / "output-packed.c", "packed.o", "-o", "packed-caller")
            run("./packed-caller")
            invoke("--backend", requested, "--target", HOST, f"-O{level}", "-o", "unwritten.o",
                   TESTS / "output-unwritten.cir", isolated=name == "native")
            run("clang", *flags, TESTS / "output-unwritten.c", "unwritten.o", "-o", "unwritten-caller")
            run("./unwritten-caller")
    llvm = Path(shutil.which("opt")).parent
    invoke("--target", HOST, "--to", "llvm-ir", "--llvm-bin", llvm, "-O1", "-o", "text.ll")
    verify_ir("text.ll", HOST)
    # A divisor that may be unwritten is compared and divided by as one number.
    invoke("--target", HOST, "--backend", "llvm", "--to", "llvm-ir", "--llvm-bin", llvm, "-O0", "-o", "unwritten.ll",
           TESTS / "output-unwritten.cir", isolated=False)
    text = Path("unwritten.ll").read_text()
    divisors = re.findall(r"= select i1 \S+, i64 1, i64 (%\S+)\n\s+\S+ = [us](?:div|rem) ", text)
    require(len(divisors) == 6 and all(f"{d} = freeze i64 " in text for d in divisors),
            f"a divisor is read twice without a freeze: {divisors}")
    profile_weights(invoke, flat)
    invoke("--target", "riscv32-unknown-none-elf", "--features", "+m", "--print-backend",
           "-O3", "-o", "text-cross.o", message=b"backend=llvm ", isolated=False)
    require("Arch: riscv32" in run("llvm-readobj", "--file-header", "text-cross.o"), "wrong cross object")
    armv4t(invoke)
    for arch, cpu, align, space in (("avr", ["--cpu", "atmega328p"], 1, 1), ("msp430", [], 2, 0)):
        triple = f"{arch}-unknown-unknown"
        details = f"align={align} program-space={space}".encode()
        ir = f"text-{arch}.ll"
        invoke("--target", triple, *cpu, "--print-backend", "--to", "llvm-ir", "-O0", "-o", ir,
               message=details, isolated=False)
        verify_ir(ir, triple)
        for level in LEVELS:
            obj = f"text-{arch}-O{level}.o"
            invoke("--target", triple, *cpu, "--print-backend", f"-O{level}", "-o", obj,
                   message=b"pointer=2 ", isolated=False)
            require(f"Arch: {arch}" in run("llvm-readobj", "--file-header", obj), f"wrong target in {obj}")
    ok("16-bit AVR and MSP430 data layout, function address spaces and objects from text CIR")

    # Usage, input, target resolution and module errors must leave files intact.
    dest = Path("existing.cir")
    dest.write_bytes(flat)
    opts = ["--target", "wasm32", "--to", "wasm", "-o", dest]
    invoke("--to", "scir", dest.resolve(), "-o", dest, status=2, message=b"same file")
    invoke("--check", "-o", dest, status=2, message=b"usage")
    invoke("--to", "cir", "-o", "", status=2, message=b"empty output path")
    invalid = access.read_bytes().replace(b"access=(1, 1, 1, 2, 2)", b"access=(1, 1, 1, 8, 2)")
    invoke("--to", "cir", "-o", dest, data=invalid, status=1, message=b"invalid memory access")
    invoke("--to", "wasm", "-o", dest, status=2, message=b"--target")
    invoke(*opts, "--check", status=2, message=b"usage")
    invoke(*opts, dest.resolve(), status=2, message=b"same file")
    invoke(*opts, data=b"fn @bad() { entry: ret %missing }", status=1, message=b"undefined value")
    invoke(*opts, "--backend", "native", status=1, message=b"target:")
    invoke(*opts, data=flat.replace(b"call @helper(%x)", b"call @helper()"),
           status=1, message=b"compile:")
    require(dest.read_bytes() == flat, "an unsuccessful compilation changed the destination")
    ok("textual CIR and SCIR to native, LLVM and Wasm, file and pipe I/O and failure handling")


def profile_weights(invoke, flat):
    """The two arms pass different arguments to the same destination."""
    branch = b"condbr %larger, done(%a), done(%b)"
    require(flat.count(branch) == 1, "missing profiled dispatch branch")
    for yes, no, expected in (
        (970, 30, (970, 30)),
        (0, 105, (0, 105)),
        (1, 2**64 - 1, (1, 2**31 - 1)),
        (2**64 - 1, 2**63, (2**31 - 1, 2**30)),
        (0, 0, None),  # Miss samples only.
    ):
        annotation = f" [profile=(42, {yes:#x}, {no:#x}, 71, 1000)]".encode()
        data = flat.replace(branch, branch + annotation)
        ir = invoke("--target", HOST, "--to", "llvm-ir", "-O0", "-o", "-",
                    data=data, isolated=False).decode()
        lines = [line for line in ir.splitlines() if line.strip().startswith("br i1 ")]
        require(len(lines) == 1, "missing conditional branch in unoptimized LLVM IR")
        if expected is None:
            require("!prof" not in ir, "inferred edge counts from a branch miss rate")
            continue
        ref = re.search(r"!prof !(\d+)", lines[0])
        require(ref is not None, "lost the profile on a branch with parallel edges")
        weights = f'!{ref[1]} = !{{!"branch_weights", i32 {expected[0]}, i32 {expected[1]}}}'
        require(weights in ir.splitlines(), f"wrong branch weights for counts {yes}, {no}")
    ok("LLVM branch weights, parallel edges, missing frequencies and 64-bit counts")


def armv4t(invoke):
    """Use one ARM caller for ARM and Thumb functions, including interworking."""
    if not DARWIN:
        run("clang", "-target", "armv4t-unknown-linux-gnueabi", "-mcpu=arm7tdmi", "-marm",
            "-O2", "-ffreestanding", "-fno-stack-protector", "-c", TESTS / "output-clients.c",
            "-o", "arm-caller.o")
    for arch, marker in (("armv4t", "$a"), ("thumbv4t", "$t")):
        for level in LEVELS:
            obj = f"{arch}-O{level}.o"
            invoke("--target", f"{arch}-none-eabi", "--cpu", "arm7tdmi", "--print-backend",
                   f"-O{level}", "-o", obj, message=b"backend=llvm ", isolated=False)
            info = run("llvm-readobj", "--symbols", "--arch-specific", obj)
            for expected in ("Arch: arm", "Value: arm7tdmi", "Description: ARM v4T", f"Name: {marker}"):
                require(expected in info, f"missing {expected} in {obj}")
            if not DARWIN:
                run("ld.lld", "-static", "-o", "arm-program", "arm-caller.o", obj)
                run("qemu-arm", "-cpu", "ti925t", "./arm-program")
    ok("ARM7TDMI ARM and Thumb O0/O2 objects" + ("" if DARWIN else " executed via QEMU"))


def client_targets(compiler):
    """Exercise both public bindings, their tool selection and the emitted code."""
    work = Path.cwd()
    # The crate has clients/build.py make the library, the header and the bindings of both
    # languages. It is by far the longest compile here, so C is given those same files.
    said = run("cargo", "test", "--offline", "--features", "targets", "--manifest-path",
               ROOT / "clients/rust/Cargo.toml", "--message-format", "json-render-diagnostics",
               "--test", "targets", "--test", "module", "--", "--include-ignored",
               env={"CIR_TEST_OUTPUT": str(work), "CARGO_TARGET_DIR": str(work / "cargo"),
                    "COIL": str(compiler), "PYTHON": sys.executable}, timeout=1200)
    made = [json.loads(line) for line in said.splitlines() if line.startswith("{")]
    made = [Path(message["out_dir"]) for message in made if message["reason"] == "build-script-executed"]
    require(len(made) == 1, f"cargo ran {len(made)} build scripts, not the crate's one")
    sdk = made[0]
    run("cc", "-std=c11", "-pedantic", "-Wall", "-Wextra", "-Werror", "-O2", "-I", sdk,
        TESTS / "cir-targets.c", sdk / "libcir.a", "-lm", "-o", "cir-targets")
    run("cc", "-std=c11", "-pedantic", "-Wall", "-Wextra", "-Werror", "-O2", "-I", sdk,
        TESTS / "cir-module.c", sdk / "libcir.a", "-lm", "-o", "cir-module")
    run("cc", "-O2", "-c", TESTS / "cir-module-host.c", "-o", "module-host.o")
    for level in LEVELS:
        for threads in (1, 4):
            run("./cir-module", HOST, level, threads, f"module-c-{level}-{threads}.o", env=ISOLATED)
        one, four = (Path(f"module-c-{level}-{threads}.o") for threads in (1, 4))
        require(one.read_bytes() == four.read_bytes(), f"O{level} module differs by its number of threads")
        for made in [one, *Path().glob(f"module-rust-{level}.o")]:
            run("cc", "module-host.o", made, "-o", "module")
            run("./module")

    def emit(triple, backend, kind, level, *paths, expect):
        text = run("./cir-targets", triple, backend, kind, level, *paths,
                   env=None if expect == "llvm" else ISOLATED)
        arch = triple.partition("-")[0].replace("arm64", "aarch64")
        size = {"avr": 2, "msp430": 2, "wasm32": 4, "riscv32": 4}.get(arch, 8)
        require(text.split() == [expect, arch, str(size)],
                f"C target resolution for {triple} returned {text}")

    emit(HOST, "auto", "llvm-ir", 2, "c.ll", expect="llvm")
    for language in ("c", "rust"):
        verify_ir(f"{language}.ll", HOST)
    emit("riscv32-unknown-none-elf", "auto", "object", 2, "c-rv32.o", expect="llvm")
    require("Arch: riscv32" in run("llvm-readobj", "--file-header", "c-rv32.o"), "wrong C object target")
    for arch in ("avr", "msp430"):
        emit(f"{arch}-unknown-unknown", "auto", "object", 2, f"c-{arch}.o", expect="llvm")
        for language in ("c", "rust"):
            obj = f"{language}-{arch}.o"
            require(f"Arch: {arch}" in run("llvm-readobj", "--file-header", obj), f"wrong target in {obj}")

    def execute(*objects):
        flags = [] if DARWIN else ["-no-pie"]
        run("clang", "-O2", *flags, TESTS / "output-clients.c", *objects, "-o", "clients-caller")
        run("./clients-caller")
    for backend in ("native", "llvm"):
        execute(f"rust-{backend}.o")
        choice = "auto" if backend == "native" else backend
        emit(HOST, choice, "object", 0, "c.o", expect=backend)
        execute("c.o")
        # Compile each function independently and let the system linker
        # resolve the call using its inferred external declaration.
        emit(HOST, choice, "object", 2, "dispatch.o", "helper.o", expect=backend)
        execute("dispatch.o", "helper.o")
    for arch in ("wasm32", "wasm64"):
        triple = f"{arch}-unknown-unknown"
        emit(triple, "auto", "wasm", 0, "c.wasm", expect="wasm")
        emit(triple, "auto", "wasm", 2, "c-stripped.wasm", "--wasm-strip", expect="wasm")
        stripped = ["c-stripped.wasm", f"rust-{arch}-stripped.wasm"]
        for module in stripped:
            validate(module)
        node("clients", "--stripped", *stripped)
        modules = ["c.wasm", f"rust-{arch}.wasm"]
        for module in modules:
            validate(module)
        for backend in ("wasm", "llvm"):
            emit(triple, backend, "object", 2, "c.o", expect=backend)
            modules.append(linked(arch, "c.o", f"c-{backend}.wasm", "--export=dispatch", "--export=helper"))
        node("clients", *modules)
    ok("C and Rust target selection, module symbols, native and LLVM objects, LLVM IR and Wasm32/64")


def host():
    for level in LEVELS:
        client("main", HOST, "auto", level, "llvm-ir", "sample.ll")
        require("client.cir" in Path("sample.ll").read_text(), "missing source metadata in sample.ll")
        for backend in ("auto", "llvm"):
            for case in ("main", "abi", "control"):
                client(case, HOST, backend, level, "object", "host.o")
                if backend == "auto" and case == "main":
                    object_info = run("llvm-readobj", "--sections", "--symbols", "host.o")
                    for section in (["__const", "__DATA_CONST"] if DARWIN else [".rodata", ".data.rel.ro"]):
                        require(section in object_info, f"missing native section {section}")
                if backend == "llvm" and case == "main":
                    run("llvm-dwarfdump", "--verify", "host.o")
                    require("client.cir" in run("llvm-dwarfdump", "--debug-info", "host.o"),
                            "missing source metadata in host.o")
                flags = [] if DARWIN else ["-no-pie"]
                # Ours turns every tail call that may be one into a jump, at -O0 too.
                deep = ["-DDEEP"] if backend == "auto" else []
                run("clang", "-O2", *flags, *deep, TESTS / f"output-{case}.c", "host.o", "-o", "caller")
                run("./caller")
            client("thread", HOST, backend, level, "object", "thread.o")
            for flags in ([[]] if DARWIN else [["-no-pie"], ["-pie"]]):
                run("clang", "-pthread", "-O2", *flags, TESTS / "output-thread.c", "thread.o", "-o", "caller")
                run("./caller")
            if not DARWIN:
                desc = run("llvm-readobj", "--relocations", "--symbols", "thread.o")
                for expected in ("R_X86_64_GOTTPOFF host_local", "R_X86_64_64 thread_text 0x3", "Type: TLS"):
                    require(expected in desc, f"missing {expected} in thread.o")
            client("shared", HOST, backend, level, "object", "atomics.o")
            run("clang", "-shared", "atomics.o", "-o", "atomics.so")
            run(sys.executable, TESTS / "output-atomic.py", "./atomics.so")
            ok(f"{HOST} {backend} O{level} C data and function pointers, ABI, control, stack, threads and atomics")


def cross():
    # On Linux the other ELF tests are full freestanding executables.
    # Their only operating system dependency is the exit syscall.
    for arch in ARCHES:
        target = f"{arch}-unknown-linux-gnu"
        flags, features = [], ""
        if arch.startswith("riscv"):
            flags = [f"-march=rv{arch[-2:]}im", "-mabi=ilp32" if arch.endswith("32") else "-mabi=lp64"]
            features = "+m"
        for case in ("main", "abi", "control"):
            run("clang", "-target", target, *flags, "-O2", "-ffreestanding", "-fno-builtin",
                "-fno-stack-protector", "-c", TESTS / f"output-{case}.c", "-o", "caller.o")
            for level in LEVELS:
                client(case, target, "auto", level, "object", "cross.o", features)
                run("ld.lld", "-static", "-o", "program", "caller.o", "cross.o")
                run(f"qemu-{arch}", "./program")
        # Supply the exit syscall from the C side only. Compile the CIR
        # side for bare metal and resolve every memory libcall from it.
        run("clang", "-target", target, *flags, "-O2", "-ffreestanding", "-fno-builtin",
            "-fno-stack-protector", "-c", TESTS / "output-transfers.c", "-o", "caller.o")
        for level in LEVELS:
            client("transfers", f"{arch}-unknown-none-elf", "auto", level, "object", "cross.o", features)
            run("ld.lld", "-static", "-o", "program", "caller.o", "cross.o")
            run(f"qemu-{arch}", "./program")
        ok(f"{target} automatic LLVM and freestanding memory O0/O2 executed via QEMU")
    for level in LEVELS:
        client("main", "arm64-apple-macosx11.0.0", "native", level, "object", "apple.o")
        run("ld64.lld", "-arch", "arm64", "-platform_version", "macos", "11.0", "11.0",
            "-dylib", "apple.o", "-o", "arm64.dylib")
        require("Mach-O arm64" in run("llvm-readobj", "--file-headers", "arm64.dylib"), "bad Darwin dylib")
        client("main", "x86_64-pc-windows-msvc", "auto", level, "object", "windows.obj")
        run("lld-link", "/dll", "/noentry", "/out:windows.dll", "windows.obj",
            "/export:sum", "/export:sum_alias", "/export:refs")
        exports = run("llvm-readobj", "--coff-exports", "windows.dll")
        for symbol in ("sum", "sum_alias", "refs"):
            require(f"Name: {symbol}\n" in exports, f"missing COFF export {symbol}")
    ok("arm64 Mach-O and x86-64 COFF O0/O2 linked libraries")
    apple()


# Triple, QEMU user CPU, data pointer width, byte order. All of these
# run the same independently compiled C tests. A return-code mismatch or
# failure to execute is an error, including on optional architectures.
PORTS = (
    ("i386-unknown-linux-gnu", "i386", 4, "e"),
    ("i686-linux-musl", "i386", 4, "e"),
    ("armv7-unknown-linux-gnueabihf", "arm", 4, "e"),
    ("thumbv7-linux-gnueabi", "arm", 4, "e"),
    ("armebv7-linux-gnueabi", "armeb", 4, "E"),
    ("powerpc-unknown-linux-gnu", "ppc", 4, "E"),
    ("powerpc64-unknown-linux-gnu", "ppc64", 8, "E"),
    ("powerpc64le-unknown-linux-gnu", "ppc64le", 8, "e"),
    ("s390x-unknown-linux-gnu", "s390x", 8, "E"),
    ("sparc-linux-gnu", "sparc", 4, "E"),
    ("sparcv9-linux-gnu", "sparc64", 8, "E"),
    ("mips-linux-gnu", "mips", 4, "E"),
    ("mipsel-linux-gnu", "mipsel", 4, "e"),
    ("mips64-linux-gnuabi64", "mips64", 8, "E"),
    ("mips64el-linux-gnuabin32", "mipsn32el", 4, "e"),
    ("loongarch64-linux-gnu", "loongarch64", 8, "e"),
    ("m68k-linux-gnu", "m68k", 4, "E"),
    ("hexagon-unknown-linux-musl", "hexagon", 4, "e"),
)


def ports():
    # LLVM 21 writes a draft-ABI advisory to stderr. A successful compile
    # must still honor the floating-point ABI chosen by the feature list.
    for features, expected in (("", 1), ("+f", 2), ("+d", 3)):
        for level in LEVELS:
            run(built("output"), "loongarch32-linux-gnu", "auto", level, "object", "loong.o", features)
            elf = Path("loong.o").read_bytes()
            require(elf[:6] == b"\x7fELF\x01\x01" and elf[36] & 7 == expected,
                    f"incorrect LoongArch32 ELF ABI for {features!r}")
    ok("LoongArch32 soft, single and double float ABI object flags")
    for triple, cpu, size, endian in PORTS:
        narrow_abi(triple)
        flags = ["-ffreestanding", "-fno-builtin", "-fomit-frame-pointer", "-fno-pic", "-fno-stack-protector"]
        linker = ["ld.lld"]
        libraries = []
        if cpu == "ppc64":
            # Big-endian Linux uses ELFv1 function descriptors.
            linker = ["powerpc64-linux-gnu-ld"]
        elif cpu == "sparc":
            linker = ["sparc64-linux-gnu-ld", "-m", "elf32_sparc"]
            flags.append("-mcpu=v8")
        elif cpu == "mips64":
            # There is no dynamic loader to initialize t9 at _start.
            flags.append("-mno-abicalls")
        elif cpu == "hexagon":
            # LLD cannot resolve the default GP-relative small-data relocations.
            flags.append("-G0")
        elif cpu == "m68k":
            linker = ["m68k-linux-gnu-ld"]
            gcc = shlex.split(os.environ.get("M68K_CC", "m68k-linux-gnu-gcc"))
            runtime = Path(run(*gcc, "-print-libgcc-file-name").strip())
            require(runtime.is_file(), "m68k libgcc.a is required for __muldi3")
            libraries.append(runtime)
        for case in ("main", "packed", "abi"):
            extra = []
            opt = "-O2"
            if cpu == "m68k" and case == "abi":
                # Clang's m68k va_arg aligns a double differently from a
                # caller, even for C -> C. Use GCC for that reader. Clang
                # may also reuse a live outgoing slot across __muldi3 at O2.
                run(*gcc, *flags, "-O2", "-c", TESTS / "output-varargs.c", "-o", "varargs.o")
                extra.append("varargs.o")
                opt = "-O0"
                flags.append("-DSTOGIR_EXTERNAL_VARARGS")
            # Musl searches /usr/include before Clang's own stdint.h. The
            # freestanding peer must not read the host's libc or require
            # a target sysroot. Keep Clang's resource headers for its ABI.
            # Optimized Clang 21 m68k miscompiles the byte comparisons
            # even with a pure C callee. Use GCC for this integer-only peer.
            cc = gcc if cpu == "m68k" and case == "packed" else ["clang", "-target", triple, "-nostdlibinc"]
            run(*cc, *flags, opt, "-c", TESTS / f"output-{case}.c", "-o", "peer.o")
            for level in LEVELS:
                if case == "main":
                    header = run(built("output"), triple, "auto", level, "object", "cross.o")
                    require("backend=llvm " in header and f"pointer={size} layout={endian}-" in header,
                            f"incorrect data model for {triple}: {header}")
                elif case == "packed":
                    run(built("cir"), "--target", triple, f"-O{level}", "-o", "cross.o", TESTS / "cir-text/packed.cir")
                else:
                    reloc = "pic" if cpu == "hexagon" else "default"
                    run(built("output-system"), case, triple, "auto", level, "object", "cross.o", "", reloc)
                run(*linker, "-static", "-e", "_start", "-o", "application", "peer.o", *extra, "cross.o", *libraries)
                run(f"qemu-{cpu}", "./application", timeout=30)
        ok(f"{triple} O0/O2 C ABI, packed fields, varargs, calls, data and aliases via QEMU")


def run_avr(image):
    # No operating system. The C peer writes one result to the UART,
    # then idles forever. Stop QEMU as soon as we receive the result.
    command = ["qemu-system-avr", "-machine", "uno", "-bios", image,
               "-display", "none", "-monitor", "none", "-serial", "stdio"]
    with tempfile.TemporaryFile() as errors, subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                                            stdout=subprocess.PIPE, stderr=errors) as qemu:
        try:
            ready, _, _ = select.select([qemu.stdout], [], [], 15)
            result = qemu.stdout.read(1) if ready else None
        finally:
            qemu.terminate()
            try:
                qemu.wait(timeout=5)
            except subprocess.TimeoutExpired:
                qemu.kill()
                qemu.wait()
        if result != b"A":
            errors.seek(0)
            msg = errors.read().decode(errors="replace")
            require(False, f"{image} UART reported {result!r}, expected b'A'\n{msg[-1024:]}")


def embedded():
    needed = ("avr-gcc", "qemu-system-avr", "msp430-as", "msp430-ld", "mspdebug")
    missing = [name for name in needed if not shutil.which(name)]
    require(not missing, f"need {', '.join(missing)} on PATH")
    cpu = "atmega328p"
    peers = {"gcc": ["avr-gcc", f"-mmcu={cpu}"], "clang": ["clang", "-target", "avr", f"-mmcu={cpu}"],
             "msp430": ["clang", "-target", "msp430"]}
    for name, cc in peers.items():
        run(*cc, "-std=gnu11", "-Os", "-ffreestanding", "-c", TESTS / "output-embedded.c", "-o", f"{name}.o")
    run("msp430-as", "-mcpu=430", "-o", "mul.o", TESTS / "output-msp430.s")
    for arch in ("avr", "msp430"):
        narrow_abi(f"{arch}-unknown-none", cpu if arch == "avr" else "")
        # Exercise all four artifacts generated by text_targets and client_targets.
        text, clients = WORK / "text-targets", WORK / "client-targets"
        drivers = (text / f"text-{arch}-O0.o", clients / f"c-{arch}.o",
                   text / f"text-{arch}-O2.o", clients / f"rust-{arch}.o")
        for level, driver in enumerate(drivers):
            for case in ("main", "callbacks"):
                for kind in ("llvm-ir", "object"):
                    client(case, f"{arch}-unknown-none", "auto", level, kind,
                           f"{case}.ll" if kind == "llvm-ir" else f"{case}.o", cpu=cpu if arch == "avr" else "")
            if arch == "avr":
                for cc in ("gcc", "clang"):
                    image = f"avr-{cc}-O{level}.elf"
                    run(*peers["gcc"], "-o", image, f"{cc}.o", "main.o", "callbacks.o", driver)
                    run_avr(image)
            else:
                image = f"msp430-O{level}.elf"
                run("msp430-ld", "-e", "main", "-o", image, "msp430.o", "main.o", "callbacks.o", driver, "mul.o")
                out = run("mspdebug", "-n", "-q", "sim", f"prog {image}", "set SP 0x3800",
                          "set PC main", "setbreak finished", "run", "md verdict 2", timeout=15)
                require("finished:" in out and re.search(r"^\s*[0-9a-fA-F]+:\s+00 51\s+", out, re.M),
                        f"{image} wrong MSP430 verdict\n{out[-1024:]}")
        ok(f"{arch} O0-O3 16-bit C ABI, data, aliases, callbacks and 2048 text or SDK calls per image")


def target_models():
    for target in ("x86_64-unknown-linux-gnu", WIN64, APPLE, "aarch64-pc-windows-msvc",
                   "aarch64-unknown-linux-gnu", "riscv32-unknown-elf", "riscv64-unknown-elf"):
        narrow_abi(target)
    ok("narrow C parameter and result attributes match Clang")
    # Ask the real target machines for their layouts. Check that the ABI
    # chosen before lowering agrees with the resulting object's format.
    for triple, abi, size, fmt in (
        ("x86_64-pc-windows-linux", "win64", 8, "COFF-x86-64"),
        ("x86_64-pc-cygwin", "win64", 8, "COFF-x86-64"),
        ("amd64-pc-win32", "win64", 8, "COFF-x86-64"),
        ("aarch64-w64-mingw32", "winarm64", 8, "COFF-ARM64"),
        ("aarch64-unknown-darwin", "darwinpcs", 8, "Mach-O arm64"),
        ("aarch64-apple-linux-gnu", "aapcs64", 8, "elf64-littleaarch64"),
        ("x86_64-unknown-linux-gnux32", "x32", 4, "elf32-x86-64"),
        ("x86_64-unknown-linux-gnux32-elf", "x32", 4, "elf32-x86-64"),
        ("x86_64-linux-muslx32-elf", "x32", 4, "elf32-x86-64"),
        ("x86_64-windows-msvc-coff", "win64", 8, "COFF-x86-64"),
        ("aarch64-windows-gnu-coff", "winarm64", 8, "COFF-ARM64"),
        ("arm64_32-apple-watchos7", "darwinpcs", 4, "Mach-O arm64 (ILP32)"),
        ("arm64e-apple-ios16", "darwinpcs", 8, "Mach-O arm64"),
    ):
        out = run(built("output"), triple, "auto", 0, "object", "model.o")
        require(f"backend=llvm abi={abi} pointer={size} " in out, f"{triple} selected {out}")
        header = run("llvm-readobj", "--file-headers", "model.o")
        require(f"Format: {fmt}\n" in header and f"AddressSize: {size * 8}bit\n" in header,
                f"wrong object model for {triple}\n{header}")
    ok("LLVM target aliases, vendor and OS fields, x32 and object formats")


def many():
    """More sections than 16 bits number, and a link that drops all that nothing reaches."""
    Path("many.c").write_text("long long many_first(long long);\nint main(void) { return many_first(5) != 52; }\n")
    for level in LEVELS:
        client("many", HOST, "native", level, "object", "many.o")
        run("clang", "-fuse-ld=lld", "-no-pie", "-Wl,--gc-sections", "many.c", "many.o", "-o", "many")
        run("./many")
        left = sorted(set(re.findall(r"\bmany_\w+", run("llvm-readobj", "--symbols", "many"))))
        # Optimized, the two functions called once each are part of the first, and nothing reaches their own code.
        want = ["many_first", "many_word"] if level else ["many_65998", "many_65999", "many_first", "many_word"]
        require(left == want, f"a link that drops what nothing reaches left {left[:9]}")
        run("clang", "-no-pie", "-Wl,--gc-sections", "many.c", "many.o", "-o", "many")
        run("./many")
    ok("an ELF object of 66000 functions, each a section of its own, by two linkers that drop what nothing reaches")


def deployment_targets():
    for suffix, version in (("macosx", "11.0"), ("macosx10.15", "11.0"), ("macosx14.2.1", "14.2.1"),
                            ("macos15.1", "15.1"), ("darwin23.4", "14.0"), ("darwin25", "26.0"),
                            ("darwin27.2", "27.2")):
        client("main", f"arm64-apple-{suffix}", "auto", 0, "object", "version.o")
        header = run("llvm-readobj", "--macho-version-min", "version.o")
        require(f"Version: {version}\n" in header, f"wrong deployment target for {suffix}\n{header}")
    ok("native Mach-O deployment targets")


def apple_entry():
    Path("exit.s").write_text(".global _start\n_start:\n bl _main\n mov x8, #93\n svc #0\n")
    run("clang", "-target", APPLE, "-c", "exit.s", "-o", "exit.o")


def apple_program(obj):
    run("ld64.lld", "-arch", "arm64", "-platform_version", "macos", "11.0", "11.0", "-e", "_start",
        "-no_fixup_chains", "-fatal_warnings", "-o", "program.macho", "exit.o", "caller.o", obj)
    run(sys.executable, TESTS / "output-darwin.py", "program.macho", "apple-test")
    return "qemu-aarch64", "./apple-test"


def apple():
    """Link with the Apple C ABI and run each freestanding image under QEMU."""
    target = APPLE
    apple_entry()
    for case in ("main", "abi", "control"):
        run("clang", "-target", target, "-O2", "-ffreestanding", "-fno-builtin", "-fno-stack-protector",
            "-c", TESTS / f"output-{case}.c", "-o", "caller.o")
        for backend in ("auto", "llvm"):
            for level in LEVELS:
                client(case, target, backend, level, "object", "apple.o")
                run(*apple_program("apple.o"))
    ok("Apple arm64 freestanding C and Mach-O segments, native and LLVM O0/O2 under QEMU")


def builtins(arch):
    """Win64 probes large frames with __chkstk. RV32 and RV64 need wide arithmetic."""
    name = {"win64": "WIN64", "riscv32": "RV32", "riscv64": "RV64"}[arch] + "_BUILTINS"
    if archive := os.environ.get(name):
        runtime = Path(archive)
        require(runtime.is_absolute() and runtime.is_file(), f"set {name} to an absolute archive path")
        return runtime
    if arch == "win64":
        runtime, target = "compiler_rt.lib", ["x86_64-windows-msvc"]
    else:
        runtime = f"{arch}.a"
        target = [f"{arch}-freestanding-none", f"-mcpu=generic_rv{arch[-2:]}+m+c"]
    Path("builtins.zig").touch()
    run(os.environ.get("ZIG", "zig"), "build-lib", "-target", *target, "-OReleaseSmall",
        "-fcompiler-rt", f"-femit-bin={runtime}", "builtins.zig")
    return Path(runtime)


def win_program(*inputs):
    run("lld-link", "/nodefaultlib", "/entry:main", "/subsystem:console", "/out:program.exe", *inputs)
    return os.environ.get("WINE") or shutil.which("wine64") or "wine", "./program.exe"


def windows():
    target = WIN64
    runtime = builtins("win64")
    for case in ("main", "abi", "control", "thread"):
        run("clang", "-target", target, "-O2", "-ffreestanding", "-fno-builtin", "-fno-stack-protector",
            "-c", TESTS / f"output-{case}.c", "-o", "caller.obj")
        for level in LEVELS:
            client(case, target, "auto", level, "object", "windows.obj")
            run(*win_program("caller.obj", "windows.obj", runtime))
    ok(f"{target} LLVM O0/O2 caller, callee, callbacks and tail calls executed under Wine")


def linked(arch, obj, module, *flags):
    run("wasm-ld", "-m" + arch, "--no-entry", "--fatal-warnings", *flags, obj, "-o", module)
    validate(module)
    return module


def check_switches(module, level):
    text = Path("control.ll").read_text()
    for name in ("closed_one", "closed_pair", "closed_other", "closed_sparse", "closed_table",
                 "guard_pair", "shared_pair"):
        body = text.split(f"@{name}(", 1)[1].split("\n}", 1)[0]
        trap = name in ("guard_pair", "shared_pair")
        require(("call void @llvm.trap()" in body) == trap, f"wrong trap semantics for {name}")
    if level:
        wat = run("wasm-tools", "print", module)

        def body_of(name):
            return wat.split(f"  (func ${name} ", 1)[1].split("\n  )", 1)[0]

        pair = body_of("closed_pair")
        table = body_of("closed_table")
        require(pair.count("br_if") == 1 and "i64.eqz" in pair and "local.set" not in pair,
                "exhaustive pair should only test the tag once")
        require("br_table" in table and "select" not in table,
                "exhaustive dense switch still checks for an unnamed case")
        require("select" in body_of("shared_pair"), "parallel named edge lost its bounds check")


def wasm_system(arch, level):
    target = f"{arch}-unknown-unknown"
    for case in ("main", "control", "abi", "references"):
        paths = [f"{case}.wasm"]
        client(case, target, "auto", level, "wasm", paths[0])
        if case in ("control", "abi"):
            run("clang", "--target=" + target, "-ffreestanding", "-O2",
                *(["-mtail-call"] if case == "control" else []),
                "-c", TESTS / f"output-{case}.c", "-o", "caller.o")
        if case == "references":
            client(case, target, "llvm", level, "llvm-ir", "references.ll", "+reference-types")
        if case == "control":
            # Saved IR needs to carry the feature enabling musttail even
            # when no target-specific switches accompany the next command.
            client(case, target, "llvm", level, "llvm-ir", "control.ll", "+tail-call")
            check_switches(paths[0], level)
            run("llc", f"-O={level}", "-filetype=obj", "control.ll", "-o", "saved.o")
            paths.append(linked(arch, "saved.o", "saved.wasm", "--export=check_control",
                                "--export=guard_pair", "--export=shared_pair", "--export=__stack_pointer", "caller.o"))
        for backend in ("wasm", "llvm"):
            features = {"control": "+tail-call", "references": "+reference-types"}.get(case, "")
            client(case, target, backend, level, "object", "input.o", features)
            flags = {
                "main": ["--export-all", "--export-table"],
                "control": ["--export=check_control", "--export=guard_pair", "--export=shared_pair",
                            "--export=__stack_pointer", "caller.o"],
                "abi": ["--export=check_abi", "--export=make_pair", "--export=__stack_pointer", "caller.o"],
                "references": ["--export=chain", "--export=route", "--allow-undefined"],
            }[case]
            if case == "control" and backend == "wasm":
                flags.extend(["--export=rooms", "--export=__stack_low"])
                # Older LLD places data first by default and has no inverse flag.
                if "--no-stack-first" in run("wasm-ld", "--help"):
                    flags.append("--no-stack-first")
            paths.append(linked(arch, "input.o", f"{case}-{backend}.wasm", *flags))
        if case == "abi":
            node(case, paths[0])
            for path in paths[1:]:
                node(case, path, "linked")
        elif case == "main":
            run("node", TESTS / "output.mjs", *paths)
            wat = run("wasm-tools", "print", paths[0])
            require("loop" in wat and "br_table" not in wat, "sum loop compiled via dispatcher")
        else:
            node(case, *paths)
            if case == "control":
                client(case, target, "wasm", level, "object", "stack-first.o")
                node(case, linked(arch, "stack-first.o", "stack-first.wasm", "--stack-first",
                                  "--export=rooms", "--export=check_control", "--export=__stack_pointer",
                                  "--export=__stack_low", "caller.o"))
    ok(f"{arch} O{level} direct and linked via both backends, data, calls, references, stack and control")

    for mode in ("private", "shared"):
        features = "+atomics" if mode == "shared" else ""
        flags = ["--shared-memory", "--max-memory=4294967296"] if mode == "shared" else []
        client(mode, target, "wasm", level, "wasm", "atomic.wasm", features)
        node("atomic", "atomic.wasm", mode)
        client(mode, target, "wasm", level, "object", "atomic.o", features)
        node("atomic", linked(arch, "atomic.o", "atomic.wasm", "--export-all", *flags), mode)
    client("workers", target, "wasm", level, "wasm", "workers.wasm", "+atomics")
    node("workers", "workers.wasm", arch[-2:])
    ok(f"{arch} O{level} private and shared atomics, imported memory and four workers")


def frames():
    for arch in ("wasm32", "wasm64"):
        for level in range(4):
            target = f"{arch}-unknown-unknown"
            client("frames", target, "wasm", level, "wasm", "frames.wasm")
            client("frames", target, "wasm", level, "object", "frames.o")
            exports = ["--export=frame_address", "--export=frame_mix",
                       "--export=__stack_pointer", "--export=__stack_low"]
            node("frames", "frames.wasm",
                 linked(arch, "frames.o", "frames-ld.wasm", *exports),
                 linked(arch, "frames.o", "frames-first.wasm", "--stack-first", *exports))
            if level:
                wat = run("wasm-tools", "print", "frames.wasm")
                fn = wat.split("(func $frame_address (;", 1)[1].split("\n  )", 1)[0]
                width = "i32" if arch == "wasm32" else "i64"
                require(f"{width}.lt_u" in fn and ".gt_u" not in fn and "i32.wrap_i64" not in fn,
                        f"{arch} fixed frame should need just one address-width check\n{fn}")
        ok(f"{arch} O0-O3 aligned fixed and dynamic stack, both linked stack placements and exhaustion")


def recursion():
    for arch in ("wasm32", "wasm64"):
        for level in LEVELS:
            for feature in ("+tail-call", "-tail-call"):
                client("recur", arch, "wasm", level, "wasm", "recur.wasm", feature)
                client("recur", arch, "wasm", level, "object", "recur.o", feature)
                linked(arch, "recur.o", "recur-linked.wasm", "--export-all", "--export=__stack_pointer")
                for path in ("recur.wasm", "recur-linked.wasm"):
                    if feature.startswith("-"):
                        validate(path, "--features=-tail-call")
                    if level or feature.startswith("-"):
                        wat = run("wasm-tools", "print", path)
                        require("br_table" in wat and "call $rotate" not in wat and "call $restart" not in wat,
                                "self tail call missed loop or dispatcher lowering")
                flags = ["--deep"] * (level >= 2) + ["--tails"] * feature.startswith("+")
                node("recursion", *flags, "recur.wasm", "recur-linked.wasm")
            client("recur", arch, "llvm", level, "object", "recur-llvm.o", "+tail-call")
            linked(arch, "recur-llvm.o", "recur-llvm.wasm", "--export-all", "--export=__stack_pointer")
            node("recursion", "--tails", "recur-llvm.wasm")
        ok(f"{arch} tail recursion and reductions with parallel edge arguments and narrow assignments")


def loops():
    for arch in ("wasm32", "wasm64"):
        for level in range(4):
            modules = ["loops.wasm"]
            client("loops", arch, "wasm", level, "wasm", "loops.wasm")
            for backend in ("wasm", "llvm"):
                client("loops", arch, backend, level, "object", "loops.o", "+tail-call")
                modules.append(linked(arch, "loops.o", f"loops-{backend}.wasm", "--export-all"))
            client("loops", arch, "wasm", level, "wasm", "loops-shared.wasm", "+atomics")
            client("loops", arch, "wasm", level, "wasm", "loops-basic.wasm", "-bulk-memory")
            validate("loops-basic.wasm", "--features=-bulk-memory")
            node("loops", level, arch, *modules, "loops-shared.wasm", "loops-basic.wasm")
            wat = run("wasm-tools", "print", "loops.wasm")
            if level >= 2:
                for source, private in ((wat, True), (run("wasm-tools", "print", "loops-shared.wasm"), False)):
                    for k in range(32):
                        body = source.split(f"  (func $indexed_{k} ", 1)[1].split("\n  )", 1)[0]
                        folded = private and not 24 <= k <= 28
                        masked = k == 29 or (k < 24 and k % 3 != 0)
                        require((".gt_u" in body) == folded, f"indexed_{k} wrapping guard")
                        if folded:
                            count = 8 if level == 2 or (k < 24 and k % 3 == 2) else 16
                            require(body.count("i64.load") == count + 1 + int(masked),
                                    f"indexed_{k} O{level} group and alignment")
                    for k in range(12):
                        body = source.split(f"  (func $bytes_{k} ", 1)[1].split("\n  )", 1)[0]
                        opcode = "memory.fill" if k < 6 else "memory.copy"
                        require((opcode in body) == (private and k % 6 < 4),
                                f"bytes_{k} O{level} guarded {opcode} eligibility")
                        body = source.split(f"  (func $fields_{k} ", 1)[1].split("\n  )", 1)[0]
                        require(body.count("loop ") == 2, f"fields_{k} should batch")
                        require((body.count("i64.store") == 3) == (private and k in (0, 8, 10, 11)),
                                f"fields_{k} O{level} store coalescing eligibility")
                        stable = private and k in (0, 8, 11)
                        require((body.count("i64.load") == 2) == stable,
                                f"fields_{k} O{level} invariant load eligibility")
                        if stable:
                            batch = body.split("loop ", 1)[1].split("loop ", 1)[0]
                            require(("i64.load" not in batch) == (level == 3),
                                    f"fields_{k} O{level} first-step guard")
                for k in range(7 if level == 3 else 6):
                    body = wat.split(f"  (func $slice_{k} ", 1)[1].split("\n  )", 1)[0]
                    require(body.count("loop ") == 2, f"slice_{k} should batch")
                    batch = body.split("loop ", 2)[1]
                    steps = 8 if level == 3 else 4
                    stable = k in (0, 3, 6)
                    lookups = int(level == 2) if stable else steps
                    require(batch.count("i64.load") == steps + lookups,
                            f"slice_{k} O{level} nested read eligibility")
                    if k < 3:
                        require(batch.count("i32.load8_u") == lookups * (1 if k == 2 else 3),
                                f"slice_{k} O{level} source bounds checks")
                batches = [*(f"affine_{i}" for i in range(64)), "nonlinear", "effect", "ordered32", "ordered64"]
                for name in [*batches, "moving", "condition", "transferred"]:
                    body = wat.split(f"  (func ${name} ", 1)[1].split("\n  )", 1)[0]
                    expected = 2 if name in batches else 1
                    require(body.count("loop ") == expected, f"{name} O{level} counted loop eligibility")
                for i in range(12):
                    name = f"reduce_{i}"
                    body = wat.split(f"  (func ${name} ", 1)[1].split("\n  )", 1)[0]
                    eligible = i < 7 or i == 9
                    require(("loop " in body) == eligible and (f"call ${name}" in body) != eligible,
                            f"{name} O{level} recursive reduction eligibility")
        ok(f"{arch} O0..3 counted loops, indexed reductions, wrapping arithmetic, signed and unsigned endpoints, side effects")


def copies():
    for arch in ("wasm32", "wasm64"):
        for level in range(4):
            target = arch + "-unknown-unknown"
            modules = []
            for backend in ("wasm", "llvm"):
                client("copies", target, backend, level, "object", "copies.o", "+tail-call")
                path = linked(arch, "copies.o", f"copies-{backend}.wasm", "--export-all", "--export=__stack_pointer")
                modules.append(path)
                wat = run("wasm-tools", "print", path)
                require("call $alternate" not in wat, "byval self transfer retained an outgoing call area")
            node("copies", arch, *modules)
        ok(f"{arch} required byval transfers and private mutations through direct and LLVM O0..3")


def reachability():
    for arch in ("wasm32", "wasm64"):
        for level in range(4):
            client("reach", arch, "wasm", level, "wasm", "reach.wasm")
            client("reach", arch, "wasm", level, "object", "reach.o")
            linked(arch, "reach.o", "reach-linked.wasm", "--export-all", "--export-table", "--allow-undefined")
            client("reach", arch, "wasm", level, "wasm", "reach-shared.wasm", "+atomics")
            client("stripped", arch, "wasm", level, "wasm", "stripped.wasm")
            node("reach", arch, "reach.wasm", "reach-linked.wasm", "reach-shared.wasm", "stripped.wasm")
            module = run("wasm-tools", "print", "reach.wasm")
            require('(import "env" "declared_import"' in module, "unused public import was lost")
            for text, shared in ((module, False), (run("wasm-tools", "print", "reach-shared.wasm"), True)):
                for mode in range(9):
                    body = text.split(f"  (func $outgoing_{mode} ", 1)[1].split("\n  )", 1)[0]
                    reused = level >= 2 and mode in (0, 6) and not shared
                    require(body.count("global.get $__stack_pointer") == (1 if reused else 3 if mode == 8 else 2),
                            f"incorrect byval reservation for mode {mode} O{level} shared={shared}")
            require("return_call $tail_target" in module, "lost a required tail transfer")
            if level >= 2:
                one = module.split("  (func $one_read ", 1)[1].split("\n  )", 1)[0]
                two = module.split("  (func $two_reads ", 1)[1].split("\n  )", 1)[0]
                require("local.tee" not in one and "local.set" not in one, "stored single-use load")
                require("local.tee" in two and "drop" in two, "lost later operand or unused trapping load")
            for name in ("cycle_a", "cycle_b", "take_address"):
                require(name.encode() in Path("reach.o").read_bytes(), f"lost {name} object symbol")
                require((f"  (func ${name} " in module) == (level < 2 or name == "take_address"),
                        f"unexpected standalone reachability of {name} at O{level}")
            stripped = run("wasm-tools", "print", "stripped.wasm")
            require("declared_import" in stripped and "target_features" in stripped,
                    "stripped an import or the target feature contract")
            require("take_address" not in stripped and "one_read" in stripped,
                    "stripped module should omit private names and retain exports")
            require(stripped.count("\n  (func ") < module.count("\n  (func "),
                    f"lost function pruning at O{level}")
        ok(f"{arch} O0..3 private cycles, aliases, inlined addresses, stripping and static callbacks")


def leaves():
    Path("replace.c").write_text("long long replaceable(long long x) { return x - 99; }\n")
    for arch in ("wasm32", "wasm64"):
        run("clang", "--target=" + arch, "-ffreestanding", "-O2", "-c", "replace.c", "-o", "replace.o")
        for level in range(4):
            client("leaves", arch, "wasm", level, "wasm", "leaves.wasm")
            client("leaves", arch, "wasm", level, "object", "leaves.o")
            # LLD 20 omits the synthetic stack pointer from --export-all.
            linked(arch, "leaves.o", "leaves-linked.wasm", "--export-all",
                   "--export=__stack_pointer", "--allow-undefined", "replace.o")
            client("reads", arch, "wasm", level, "wasm", "shared-reads.wasm", "+atomics")
            client("leaves", arch, "wasm", level, "wasm", "leaves-basic.wasm", "-bulk-memory,-simd128")
            validate("leaves-basic.wasm", "--features=-bulk-memory,-simd")
            client("leaves", arch, "llvm", level, "object", "leaves-llvm.o", "+tail-call")
            linked(arch, "leaves-llvm.o", "leaves-llvm.wasm", "--export-all",
                   "--export=__stack_pointer", "--allow-undefined", "replace.o")
            node("leaves", arch, "leaves.wasm", "shared-reads.wasm", "leaves-basic.wasm",
                 "--linked", "leaves-linked.wasm", "--llvm", "leaves-llvm.wasm")
            wat = run("wasm-tools", "print", "leaves.wasm")
            if level >= 2:
                shared = run("wasm-tools", "print", "shared-reads.wasm")
                for prefix in ("same", "other", "volatile", "signed", "offset"):
                    for module, private in ((wat, True), (shared, False)):
                        body = module.split("  (func $" + prefix + "_load ", 1)[1].split("\n  )", 1)[0]
                        expected = 1 if private and prefix == "same" else 2
                        require(body.count("i64.load8") == expected, f"{prefix} redundant load eligibility")
                for module, private in ((wat, True), (shared, False)):
                    for i in range(10):
                        body = module.split(f"  (func $clear_{i} ", 1)[1].split("\n  )", 1)[0]
                        require(("memory.fill" not in body) == (private and i in (0, 6, 7, 9)),
                                f"clear_{i} dead zeroing")
                        require(("global.get" not in body) == (private and i in (6, 7)),
                                f"clear_{i} private words")
                    for i in range(9):
                        body = module.split(f"  (func $record_{i} ", 1)[1].split("\n  )", 1)[0]
                        promoted = private and i in (0, 7, 8)
                        for opcode in ("global.get", "i64.load", "i64.store"):
                            require((opcode not in body) == promoted, f"record_{i} {opcode} promotion")
                    for i, count in enumerate((1 if private else 4, 3, 4)):
                        body = module.split(f"  (func $after_arm_{i} ", 1)[1].split("\n  )", 1)[0]
                        require("if (result i64)" in body and body.count("i64.load") == count,
                                f"after_arm_{i} must retain exactly the dominating reads")
                    for i in range(7):
                        body = module.split(f"  (func $guarded_read_{i} ", 1)[1].split("\n  )", 1)[0]
                        if i == 5 and not private:
                            require("call $offset_copy" in body, "shared offset_copy requires a private copy")
                        else:
                            reused = private and i in (0, 1, 6)
                            require(body.count("i64.load") == 2 + int(i == 1) - int(reused),
                                    f"guarded_read_{i} caller reuse")
                    joined = module.split("  (func $read_join ", 1)[1].split("\n  )", 1)[0]
                    require(joined.count("i64.load") == 2, "join must not reuse a conditional load")
                    for i in (*range(9), "fp_4", "fp_8"):
                        body = module.split(f"  (func $after_{i} ", 1)[1].split("\n  )", 1)[0]
                        if i == 7 and not private:
                            require("call $field_7" in body, "shared byval must retain the copy")
                        else:
                            reused = private and i in (0, 6, "fp_4", "fp_8")
                            require((".load" not in body) == reused, f"store forwarding case {i}")
                edges = wat.split("  (func $member_edges ", 1)[1].split("\n  )", 1)[0]
                require("i64.lt_u" in edges and "br_if" not in edges,
                        "membership via distinct edges to the same block")
                for i in range(12):
                    body = wat.split(f"  (func $classify_{i} ", 1)[1].split("\n  )", 1)[0]
                    if i < 6 or i == 11:
                        require("call " not in body and "i64.lt_u" in body
                                and ("i64.shr_u" in body) == (i != 2), f"classify_{i} range or bit test")
                    else:
                        require(f"call $member_{i}" in body, f"classify_{i} must keep the original predicate")
                discarded = wat.split("  (func $discard_word ", 1)[1].split("\n  )", 1)[0]
                require("i64.store" in discarded and "call " not in discarded and "const 257" not in discarded,
                        "discarded inline result should only retain effects")
                last = wat.split("  (func $final_field_0 ", 1)[1].split("\n  )", 1)[0]
                require("i64.load offset=5" in last and "load8" not in last and "call " not in last,
                        "last field load should check the full byval range")
                for size in (13, 14):
                    nested = wat.split(f"  (func $pass_last_{size} ", 1)[1].split("\n  )", 1)[0]
                    require("i64.load offset=5" in nested and ("load8" in nested) == (size == 14),
                            f"incorrect nested byval check for {size} bytes")
                predicate = wat.split("  (func $predicate ", 1)[1].split("\n  )", 1)[0]
                require("i64.gt_s" in predicate and "extend" not in predicate and "i64.and" not in predicate,
                        "expanded comparison should stay in i32 through a boolean test")
            for mode in range(5):
                body = wat.split("  (func $guard_" + str(mode) + " ", 1)[1].split("\n  )", 1)[0]
                if level >= 2 and mode != 3:
                    ty = "i32" if mode == 2 else "i64"
                    require(f"if (result {ty})" in body, f"missing conditional expansion {mode} O{level}")
                else:
                    require(f"call $choose_{mode}" in body, f"unexpected conditional expansion {mode} O{level}")
            # A remaining call to modify_edge must not stand in for modify.
            called = set(re.findall(r"\b(?:return_)?call\s+\$([^\s()]+)", wat))
            require("snapshot" in called, "lost a byval snapshot across a nested store")
            require(("relay" in called) == (level < 3), f"nested store expansion budget at O{level}")
            for name in ("read", "twice", "offsets", "product", "difference", "assemble", "bump_byte"):
                require((name in called) == (level < 2), f"{name} expansion missed O{level}")
            require({"write", "compare"} <= called, "byval storage lost its identity")
            require({"straddle", "volatile_record"} <= called,
                    "invalid word forwarding for a straddling read or volatile store")
            require("alternate" not in called and {"modify", "identity", "modify_edge"} <= called,
                    "byval tail recursion needs read-only copies without observable addresses")
        ok(f"{arch} O0..3 scalar calls, byval source bounds, isolation and address identity")


def transfers():
    for template in ("wasm/bulk.ll", "freestanding/memory.ll"):
        run("opt", "-passes=verify", "-disable-output", ROOT / "targets" / template)
    for arch in ("wasm32", "wasm64"):
        # Recompile saved IR without supplying any target-specific flags.
        client("transfers", arch, "llvm", 2, "llvm-ir", "transfers.ll", "-bulk-memory")
        run("llc", "-O2", "-filetype=obj", "transfers.ll", "-o", "saved.o")
        saved = linked(arch, "saved.o", "saved.wasm", "--export-all")
        validate(saved, "--features=-bulk-memory")
        node("transfers", arch, "--llvm", saved)
        for level in range(4):
            for bulk in ("+bulk-memory", "-bulk-memory"):
                paths = []
                for simd in (True, False):
                    tag = "vector" if simd else "scalar"
                    features = bulk if simd else bulk + ",-simd128"
                    for kind, suffix in (("wasm", "wasm"), ("object", "o")):
                        path = f"transfers-{tag}.{suffix}"
                        run(built("wasm-only"), arch, level, kind, path, features, "transfers", env=ISOLATED)
                        validate(path)
                        if kind == "object":
                            path = linked(arch, path, f"transfers-linked-{tag}.wasm", "--export-all")
                        if bulk.startswith("-"):
                            validate(path, "--features=-bulk-memory")
                        if not simd:
                            validate(path, "--features=-simd")
                        if kind == "wasm" and level >= 1:
                            wat = run("wasm-tools", "print", path)
                            for name in ("copy13", "zero32", "move16", "move23", "fill16", "fill7"):
                                body = wat.split(f"  (func ${name} ", 1)[1].split("\n  )", 1)[0]
                                vector = level >= 2 and simd and name not in ("copy13", "fill7")
                                op = "v128.store" if vector else "i64.store"
                                require(op in body and "memory." not in body and "loop" not in body,
                                        f"{name} did not use direct {op}")
                        paths.append(path)
                node("transfers", arch, *paths)
                client("transfers", arch, "llvm", level, "object", "transfers-llvm.o", bulk)
                llvm = linked(arch, "transfers-llvm.o", "transfers-llvm.wasm", "--export-all")
                if bulk.startswith("-"):
                    validate(llvm, "--features=-bulk-memory")
                else:
                    wat = run("wasm-tools", "print", llvm)
                    require("memory.fill" in wat and "memory.copy" in wat, f"{arch} unused +bulk-memory")
                node("transfers", arch, "--llvm", llvm)
            ok(f"{arch} O{level} direct and LLVM transfers with and without bulk memory, direct bounds")


def optimization():
    for arch in ("wasm32", "wasm64"):
        sizes = []
        for level in range(4):
            path = Path("opt.wasm")
            run(built("wasm-only"), arch, level, "wasm", path, env=ISOLATED)
            validate(path)
            sizes.append(path.stat().st_size)
            node("optimization", arch, level, path)
            wat = run("wasm-tools", "print", path)
            for width in (8, 16, 32):
                require(f"i64.extend{width}_s" in wat, "missing sign extension selection")
            cycle = wat.split("  (func $edge_cycle ", 1)[1].split("\n  )", 1)[0]
            require(("i64.mul" in cycle) == (level < 2), "incorrect liveness for a loop parameter")
            body = wat.split("  (func $folded ", 1)[1].split("\n  )", 1)[0]
            if level >= 2:
                require("i64.const -8" in body and "i64.mul" not in body and "select" not in body,
                        "optimized word constants or dead-code elimination regressed")
            else:
                require("i64.mul" in body and "select" in body, "expected the original operations")
        require(sizes[2] < sizes[0], "optimized code grew beyond the unoptimized baseline")
        ok(f"{arch} folding, dead operations and observable loads O0..3, bytes {sizes}")


def numeric(count):
    run("opt", "-passes=verify", "-disable-output", ROOT / "targets/wasm/builtins.ll")
    Path("libm.syms").write_text("fma\nfmaf\nround\nroundf\n")
    programs = []
    for level in LEVELS:
        for kind, ext in (("llvm-ir", "ll"), ("object", "o")):
            run(built("output-numeric"), HOST, level, kind, "num." + ext)
        verify_ir("num.ll", HOST)
        programs.append(f"./numeric{level}")
        run("clang", "-O2", TESTS / "output-numeric.c", "num.o", "-o", programs[-1], "-lm")
    run("clang", "-std=c11", "-ffp-contract=off", "-O2", TESTS / "output-fma.c", "-o", "fma", "-lm")
    n = min(1_000_000, max(20_000, count * 200))
    for precision in (32, 64):
        with open(f"fma{precision}.dat", "wb") as out:
            run("./fma", precision, n, out=out)
    for arch in ("wasm32", "wasm64"):
        for level in LEVELS:
            def emit(kind, path, *features):
                run(built("wasm-only"), arch, level, kind, path, *features, env=ISOLATED)
                validate(path)
                return path

            paths = [emit("wasm", "numeric.wasm"),
                     linked(arch, emit("object", "numeric.o"), "lib.wasm", "--export-all"),
                     emit("wasm", "legacy.wasm", "-multivalue,-nontrapping-fptoint,-sign-ext")]
            validate("legacy.wasm", "--features=-multi-value,-saturating-float-to-int,-sign-extension")
            run(built("output-numeric"), arch, level, "object", "num-llvm.o", "+simd128")
            validate("num-llvm.o")
            paths.append(linked(arch, "num-llvm.o", "num-llvm.wasm", "--export-all",
                                "--allow-undefined-file=libm.syms"))
            for case in ("wide", "float", "vector"):
                node(case, *paths)
            for precision in (32, 64):
                node("fma", f"fma{precision}.dat", precision, *paths)
            node("optimization", arch, level, *paths[:3])
            node("differential", paths[0], *programs)
            ok(f"{arch} O{level} wide, floating point, SIMD, FMA ({n} random per type), host byte comparison")


def words(own):
    oracle = TESTS / "output-words.py"
    run(sys.executable, oracle, "words.bin")
    for level in LEVELS:
        for backend in ("native", "llvm"):
            client("words", HOST, backend, level, "object", "words.o")
            run("clang", "-shared", "words.o", "-o", "words.so")
            run(sys.executable, oracle, "words.bin", "./words.so")
        for arch in () if own else ("wasm32", "wasm64"):
            client("words", arch, "wasm", level, "wasm", "words.wasm")
            client("words", arch, "llvm", level, "object", "words.o")
            node("words", "words.bin", "words.wasm", linked(arch, "words.o", "words-llvm.wasm", "--export-all"))
        ok(f"O{level} integer widths 1 through 64 and unaligned packed loads and stores")


def fuzz_object(exe, target, backend, level, first, n):
    """Compile one module, then check the object with an independent linker and caller."""
    report = run(exe, target, backend, level, "fuzz.o", first, n, "object", timeout=600,
                 env=None if backend == "llvm" else ISOLATED)
    if target == HOST:
        run("clang", "-fPIC", "-shared", "-O2", TESTS / "output-fuzz.c", "fuzz.o", "-o", "fuzz.so")
        run(sys.executable, TESTS / "output-fuzz.py", "fuzz.so", "fuzz.o.expected", first, n)
    else:
        validate("fuzz.o")
        module = linked(target, "fuzz.o", "fuzz-llvm.wasm" if backend == "llvm" else "fuzz.wasm", "--export-all", "--export=__stack_pointer",
                        "--allow-undefined")
        node("fuzz", module, first, n, "fuzz.o.expected")
    return report


def fuzz(count, own):
    exe = built("output-fuzz")
    reference = {}
    for level in LEVELS:
        # Limit each optimizer invocation to 250 definitions. Every
        # format and backend must agree on the full interpreter oracle.
        for target in ((HOST,) if own else (HOST, "wasm32", "wasm64")):
            for backend in ("native" if target == HOST else "wasm", "llvm"):
                start = time.monotonic()
                for first in range(1, count + 1, 250):
                    n = min(250, count - first + 1)
                    fuzz_object(exe, target, backend, level, first, n)
                    expected = Path("fuzz.o.expected").read_bytes()
                    require(reference.setdefault(first, expected) == expected,
                            f"{target} {backend} O{level} changed the oracle at seed {first}")
                ok(f"{target} {backend} linked O{level} {count * 3} returns and memory images "
                   f"({time.monotonic() - start:.2f}s)")
        for arch in () if own else ("wasm32", "wasm64"):
            start = time.monotonic()
            path = Path("random.wasm")
            run(exe, arch, "wasm", level, path, 1, count, env=ISOLATED, timeout=600)
            emitted = time.monotonic()
            validate(path)
            require(Path("random.wasm.expected").read_bytes() == b"".join(reference.values()),
                    f"{arch} direct O{level} changed the oracle")
            checked = time.monotonic()
            node("fuzz", path, 1, count)
            ok(f"{arch} O{level} {count * 3} results, stack and memory images, {path.stat().st_size} bytes, "
               f"oracle+generation {emitted-start:.2f}s, Node {time.monotonic()-checked:.2f}s")


def cross_fuzz(count, target):
    """Use the same seeds and memory images as the host on little endian peers."""
    arch = target.split("-")[0]
    flags, runtime = [], []
    if target == APPLE:
        apple_entry()
    elif target == WIN64:
        runtime.append(builtins("win64"))
    elif arch.startswith("riscv"):
        runtime.append(builtins(arch))
        flags = [f"-march=rv{arch[-2:]}imc", "-mabi=ilp32" if arch.endswith("32") else "-mabi=lp64"]
    for level in LEVELS:
        for backend in (("native", "llvm") if target == APPLE else ("llvm",)):
            for first in range(1, count + 1, 250):
                n = min(250, count - first + 1)
                Path("seeds.h").write_text("".join(f"SEED({s})\n" for s in range(first, first + n)))
                run(built("output-fuzz"), target, backend, level, "fuzz.o", first, n,
                    env=ISOLATED if backend == "native" else None)
                run("clang", "-target", target, *flags, "-O2", "-ffreestanding", "-fno-builtin",
                    "-fno-stack-protector", "-std=c23", "-I.", "--embed-dir=.", "-c",
                    TESTS / "output-fuzz-cross.c", "-o", "caller.o")
                if target == APPLE:
                    command = apple_program("fuzz.o")
                elif target == WIN64:
                    command = win_program("caller.o", "fuzz.o", *runtime)
                else:
                    run("ld.lld", "-static", "-o", "program", "caller.o", "fuzz.o", *runtime)
                    command = (f"qemu-{arch}", "./program")
                code = subprocess.run(command, timeout=180).returncode
                hint = f"seed {first+code-1}" if 0 < code <= n else f"exit {code} in seeds {first}..{first+n-1}"
                require(code == 0, f"{target} {backend} O{level} {hint}")
            ok(f"{target} {backend} O{level} {count * 3} returns and memory images")


class Piece(NamedTuple):
    name: str             # also its directory's, except for what is compiled
    needs: tuple          # the pieces that have to have passed
    check: Callable
    arguments: tuple = ()
    place: str = ""


def tool_errors():
    run(built("output-errors"), env=ISOLATED)
    run(built("llvm-tools"))
    ok("CIR op policy audit, malformed input, invalid IR, missing tools and target features")


def arm_code(compiler):
    ok(run(sys.executable, ROOT / "tools/arm.py", compiler, "--built", WORK / "built", timeout=900).strip())


def pieces(compiler, args):
    """All that is checked. Of those that can begin, the first here does: the long ones, and what others wait for."""
    main, system, fuzzer = ("output",), ("output", "output-system"), ("output-fuzz",)
    if not args.own:
        yield Piece("client-targets", (), client_targets, (compiler,))
    for name in ("output-system", "output", "output-fuzz"):
        yield Piece(name, (), build, (compiler, name), "built")
    if args.own:
        yield Piece("fuzz", fuzzer, fuzz, (args.count, True))
        yield Piece("words", system, words, (True,))
        yield Piece("host", system, host)
        yield Piece("deployment-targets", main, deployment_targets)
        return
    for name in ("cir", *(() if DARWIN else ("arm-calls", "arm-fuzz", "arm-soft", "arm-code"))):
        yield Piece(name, (), arm.build, (compiler, WORK / "built", name), "built")
    for name in CLIENTS:
        if name not in ("output-system", "output", "output-fuzz"):
            yield Piece(name, (), build, (compiler, name), "built")
    yield Piece("fuzz", fuzzer, fuzz, (args.count, False))
    if args.cross_fuzz:
        for target in (APPLE, "aarch64-unknown-linux-gnu", "riscv32-unknown-linux-gnu", "riscv64-unknown-linux-gnu",
                       *([WIN64] if args.wine else [])):
            yield Piece(f"cross-fuzz-{target}", fuzzer, cross_fuzz, (args.count, target))
    if not DARWIN:
        yield Piece("arm", tuple(arm.PROGRAMS), arm_code, (compiler,))
    if args.cross_ports:
        yield Piece("ports", (*system, "cir"), ports)
    yield Piece("text-targets", ("cir",), text_targets)
    if args.embedded:
        yield Piece("embedded", (*system, "text-targets", "client-targets"), embedded)
    if args.wine:
        yield Piece("windows", system, windows)
    if not DARWIN:
        yield Piece("cross", system, cross)
        yield Piece("many", system, many)
    yield Piece("loops", system, loops)
    yield Piece("transfers", (*system, "wasm-only"), transfers)
    yield Piece("numeric", ("output-numeric", "wasm-only"), numeric, (args.count,))
    yield Piece("host", system, host)
    for arch in ("wasm32", "wasm64"):
        for level in LEVELS:
            yield Piece(f"wasm-system-{arch}-O{level}", system, wasm_system, (arch, level))
    yield Piece("words", system, words, (False,))
    for name, check in (("frames", frames), ("recursion", recursion), ("reachability", reachability),
                        ("leaves", leaves), ("copies", copies), ("target-models", target_models)):
        yield Piece(name, system, check)
    yield Piece("deployment-targets", main, deployment_targets)
    yield Piece("tool-errors", ("output-errors", "llvm-tools"), tool_errors)
    yield Piece("instructions", ("wasm-instructions",), wasm_instructions)
    yield Piece("optimization", ("wasm-only",), optimization)


def chosen(every, only):
    """All pieces, or those named in ONLY with what they need, in the order they are in."""
    if not only:
        return every
    known, wanted, todo = {piece.name: piece for piece in every}, set(), list(only)
    while todo:
        name = todo.pop()
        require(name in known, f"no piece is named {name}; there are {' '.join(known)}")
        if name not in wanted:
            wanted.add(name)
            todo += known[name].needs
    return [piece for piece in every if piece.name in wanted]


def perform(piece):
    """In a process of the pool: one piece, in its directory. The seconds it took."""
    global said
    began = said = time.monotonic()
    os.chdir(WORK / (piece.place or piece.name))
    piece.check(*piece.arguments)
    return time.monotonic() - began


def failure(piece, error):
    """What went wrong, and in which piece."""
    if isinstance(error, SystemExit):
        text = str(error)
    else:
        text = "outputs FAIL  " + "".join(traceback.format_exception(error)).rstrip()
    return f"{text}\n(in {piece.name})"


def perform_all(waiting, jobs):
    names = [piece.name for piece in waiting]
    require(len(set(names)) == len(names), f"two pieces have one name: {sorted(names)}")
    for place in {piece.place or piece.name for piece in waiting}:
        (WORK / place).mkdir()
    passed, failures, running = set(), [], {}
    with ProcessPoolExecutor(jobs, initializer=set_work, initargs=(WORK,)) as pool:
        while True:
            for piece in list(waiting):
                if failures or len(running) == jobs:
                    break
                if passed.issuperset(piece.needs):
                    waiting.remove(piece)
                    running[pool.submit(perform, piece)] = piece
            if not running:
                break
            for future in wait(running, return_when=FIRST_COMPLETED).done:
                piece = running.pop(future)
                if error := future.exception():
                    failures.append(failure(piece, error))
                    print(failures[-1], file=sys.stderr, flush=True)
                    continue
                passed.add(piece.name)
                print(f"     {piece.name}: {future.result():.1f} s", flush=True)
                if piece.name in CLIENTS and passed.issuperset(CLIENTS):
                    ok(f"{len(CLIENTS)} clients compiled without linking LLVM")
    if failures:
        raise SystemExit("\n".join([*failures, f"outputs FAIL  {len(failures)} of {len(names)} pieces failed, "
                                    f"{len(waiting)} were not begun"]))
    require(not waiting, f"never begun, for what they need never passed: {' '.join(piece.name for piece in waiting)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--count", type=int, default=6000)
    parser.add_argument("--wine", action="store_true", help="also run the C tests under Wine with Zig or WIN64_BUILTINS")
    parser.add_argument("--cross-ports", action="store_true",
                        help="exercise 18 additional Linux ABIs with QEMU, cross binutils and m68k GCC")
    parser.add_argument("--embedded", action="store_true",
                        help="run AVR and MSP430 C peers in QEMU and MSPDebug")
    parser.add_argument("--cross-fuzz", action="store_true",
                        help="also run the interpreter corpus via QEMU and optionally --wine (requires Zig or builtins)")
    parser.add_argument("--own", action="store_true",
                        help="only what is for the machine this runs on: its linker, its code, its versions; none of it WebAssembly")
    parser.add_argument("--only", action="append", metavar="PIECE",
                        help="only this piece and what it needs; may be given several times (see pieces())")
    parser.add_argument("--jobs", type=int, default=2,
                        help="how many pieces run at once (default 2); one that compiles takes up to 3.5 GiB")
    args = parser.parse_args()
    require(args.jobs > 0, "--jobs must be positive")
    require(not (args.cross_fuzz or args.cross_ports or args.embedded) or not DARWIN, "cross tests need Linux")
    require(args.count > 0, "--count must be positive")
    require(not args.own or not (args.wine or args.cross_fuzz or args.cross_ports or args.embedded), "--own leaves out all that is for other machines")
    tools(args.own)
    compiler = args.compiler.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="stogir-outputs-") as work:
        set_work(Path(work).resolve())
        perform_all(chosen(list(pieces(compiler, args)), args.only), args.jobs)
    print("outputs PASS")


if __name__ == "__main__":
    main()
