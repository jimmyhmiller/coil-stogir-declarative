#!/usr/bin/env python3
"""Compare scalar C kernels compiled by stogir-cc and clang on Apple Silicon or Linux x86-64.

    python3 tools/vectorize.py path/to/stogir-cc --out out/vectors
    python3 tools/vectorize.py path/to/stogir-cc --only '^(dot|sum)' --check

Disassembly measures static SIMD coverage across all paths.
Runtime and compiler measurements are interleaved, recorded raw and summarized
per kernel and size. A separate scalar build is only a correctness oracle.
"""
import argparse
import bisect
import csv
import ctypes
import errno
import hashlib
import json
import math
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import vector_polybench
import vector_tsvc
from suite import LIBC, Usage
from vector_cases import PREAMBLE, cases, scenarios, stress_cases

ROOT = Path(__file__).resolve().parents[1]
APPLE_ARM = sys.platform == "darwin" and platform.machine() == "arm64"
LINUX_X64 = sys.platform == "linux" and platform.machine() == "x86_64"
FLAGS = ["-march=native" if LINUX_X64 else "-mcpu=native", "-ffp-contract=off", "-fno-math-errno"]
ARMS = {"Stogir": "s_", "LLVM": "l_"}


def header(items, expanded=False):
    def shape(t, step, extra):
        return "{%d,%d,%d,%d}" % (int(t[1:])//8, step, extra, t[0] == "f")

    lines = []
    rows = []
    configs = {}
    for c in items:
        options = tuple(scenarios(c, expanded))
        if options not in configs:
            symbol = f"inputs_{len(configs)}"
            lines.append(f"static const struct scenario {symbol}[] = {{")
            for s in options:
                lines.append(f'    {{"{s.name}", {s.key}, {s.hit}, {s.alias}, {s.distance}, '
                             f'{int(s.offset)}, {s.predicate}, {s.density}}},')
            lines.extend(["    {0}", "};"])
            configs[options] = symbol
        args = ", ".join(p + c.name for p in ["r_", *ARMS.values()])
        lines.append(f"extern kernel {args};")
        shapes = ", ".join(map(shape, [c.a, c.d, c.b], c.extent, c.extra))
        rows.append(f'    {{"{c.name}", {args}, {shapes}, {c.fixed}, {int(c.overlap)}, {c.inputs}, {configs[options]}}},')
    return "\n".join([*lines, "static const struct test tests[] = {", *rows, "    {0}", "};", ""])


def run(argv, **kw):
    return subprocess.run(argv, check=True, text=True, **kw)


def build_driver(items, directory, clang, expanded=False, check=False):
    (directory / "kernels.h").write_text(header(items, expanded))
    run([clang, "-O1", "-fno-vectorize", "-fno-slp-vectorize", "-DPREFIX=r_", *FLAGS,
         "-c", "kernels.c", "-o", "oracle.o"], cwd=directory)
    timing = [] if check else ["-DVECTOR_TIMING"]
    run([clang, "-O2", "-Wall", "-Wextra", *timing, "-I.", ROOT / "tests/vector-driver.c",
         "oracle.o", "Stogir.o", "LLVM.o", "-lm", "-o", "run"], cwd=directory)


def capture(*argv):
    return run(argv, stdout=subprocess.PIPE).stdout.strip()


def executable(name):
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"missing executable {name}")
    return str(Path(found).absolute())


def llvm_tool(name, beside=None):
    # Keep clang, the object reader and disassembler from the same installation.
    if beside:
        path = Path(beside).resolve().with_name(name)
        if path.is_file():
            return str(path)
    return executable(name)


def measured(argv, directory, env):
    """Include startup, front end, optimization and writing the object."""
    if LINUX_X64:
        fields = ("ns", "cpu_ns", "cycles", "instructions", "max_rss_bytes")
        output = run([directory / "meter", *argv], cwd=directory, env=env, stdout=subprocess.PIPE)
        values = list(map(int, output.stdout.split()))
        if len(values) != len(fields) or min(values) <= 0:
            raise ValueError(f"invalid Linux compiler counters: {values}")
        return dict(zip(fields, values))
    info = (ctypes.c_uint8 * 256)()
    counters = Usage()
    start = time.perf_counter_ns()
    with subprocess.Popen(argv, cwd=directory, env=env) as process:
        # Observe exit without reaping. proc_pid_rusage needs a live pid.
        while LIBC.waitid(1, process.pid, info, 4 | 0x20):
            error = ctypes.get_errno()
            if error != errno.EINTR:
                raise OSError(error, "waitid")
        wall = time.perf_counter_ns() - start
        if LIBC.proc_pid_rusage(process.pid, 6, ctypes.byref(counters)):
            raise OSError(ctypes.get_errno(), "proc_pid_rusage")
        _, status, usage = os.wait4(process.pid, 0)
        process.returncode = os.waitstatus_to_exitcode(status)
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, argv)
    return dict(ns=wall, cpu_ns=round((usage.ru_utime + usage.ru_stime) * 1e9),
                cycles=counters.cycles, instructions=counters.instructions,
                max_rss_bytes=usage.ru_maxrss)


def compile_pair(directory, commands, rounds):
    # Trace settings and disabled passes from an interactive terminal
    # would change the code or time spent in compilation.
    env = {k: v for k, v in os.environ.items() if not k.startswith("DECLARATIVE_")}
    env["DECLARATIVE_THREADS"] = "1"
    if not rounds:
        env["DECLARATIVE_CHECK"] = "1"
    elif LINUX_X64:
        run([commands["LLVM"][0], "-O2", "-Wall", "-Wextra", ROOT / "tests/vector-compile.c",
             "-o", "meter"], cwd=directory)
    for name in commands:
        run(commands[name], cwd=directory, env=env)
    results = []
    for i in range(rounds):
        for name in list(commands)[::1 if i % 2 == 0 else -1]:
            counts = measured(commands[name], directory, env)
            results.append(dict(compiler=name, round=i, **counts))
    return results


# llvm-objdump on Darwin prints the arrangement on the mnemonic, for example
# add.16b. 128-bit memory traffic alone doesn't demonstrate packed arithmetic.
ARRANGEMENT = re.compile(r"^([a-z0-9]+)\.(16b|8b|8h|4h|4s|2s|2d)$")
MEMORY = re.compile(r"^(ld|st)(?:[1-4]\.|(?:p|r|ur|np)\s+q\d+\b)")
STRUCTURE = re.compile(r"^(?:ld|st)[2-4]\.")
LANE = re.compile(r"^(?:ld|st)1\.[bhsd]\s+\{[^}]*\}\[")
LANE_MOVE = re.compile(r"^(?:mov|ins)\.[bhsd]\s+v\d+\[\d+\],")
SCALAR_POPCOUNT = {"cnt.8b", "addv.8b", "uaddlv.8b"}
MOVE = {"mov", "movi", "mvni", "dup", "ins", "smov", "umov", "fmov"}


def packed_widths(widths):
    return dict(widest_packed_bits=max(widths, default=0),
                **{f"packed_{bits}": widths.count(bits) for bits in (64, 128, 256, 512)})


def evidence(body):
    packed, memory, stack, structure, calls = [], 0, 0, 0, 0
    lanes = 0
    for line in body:
        mnemonic = line.split()[0]
        if MEMORY.match(line):
            if "[sp" in line or "[x29" in line:
                stack += 1
            else:
                memory += 1
            structure += bool(STRUCTURE.match(line))
            lanes += bool(LANE.match(line))
        elif LANE_MOVE.match(line):
            lanes += 1
        elif (match := ARRANGEMENT.fullmatch(mnemonic)) and match[1] not in MOVE:
            packed.append(mnemonic)
        if mnemonic in {"bl", "blr"}:
            calls += 1
    # Scalar 32/64-bit popcount uses a SIMD register, CNT and ADDV.
    if not memory and set(packed) <= SCALAR_POPCOUNT:
        packed = []
    kind = "packed" if packed else "structure" if structure or lanes else "memory" if memory else "scalar"
    widths = [64 if op.endswith((".8b", ".4h", ".2s")) else 128 for op in packed]
    return dict(kind=kind, packed=len(packed), **packed_widths(widths), vector_memory=memory,
                vector_stack=stack, structures=structure, lane_transfers=lanes, calls=calls)


# llvm-objdump uses AT&T syntax on x86. Require vector operands as
# well as an actual packed operation. Scalar SSE and AVX use XMM too.
X86_ARITH = re.compile(
    r"^v?(?:gf2p8affine|p(?:abs|ack|add|align|and|avg|blend|broadcast|clmul|cmp|conflict|cvt|dp|erm|extr|hadd|hsub|insr|"
    r"lzcnt|madd|max|min|mov|mul|or|popcnt|rol|ror|sad|sh[lr]d|shuf|sign|sll|sra|srl|sub|ternlog|test|unpck|xor)|"
    r"cvt\w*p[sdh]|"
    r"(?:add|sub|mul|div|sqrt|rcp|rsqrt|fm|fnm|cmp|min|max|round|blend|shuf|unpck|perm|hadd|hsub|"
    r"and|xor|or|dp|mov[lh]|reduce|scale|fixup|range|rndscale|extract|insert|compress|expand)\w*(?:ps|pd|ph)|"
    r"(?:extract|insert)[fi]|perm[il]|shuf[fi]|gather|scatter)")
X86_LOAD = re.compile(r"^v?(?:mov(?:[au]p[sd]|dqu|dqa|ntp[sd]|ntdq)|lddqu|maskmov|pmaskmov)")


def x86_evidence(body):
    widths = []
    memory = stack = lanes = calls = 0
    frame = any(re.match(r"movq? %rsp, %rbp\b", line) for line in body)
    for line in body:
        mnemonic = line.split()[0]
        calls += mnemonic in {"call", "callq"}
        registers = re.findall(r"%[xyz]mm\d+", line)
        if not registers:
            continue
        op = mnemonic.removeprefix("v")
        lane = op.startswith(("pextr", "pinsr", "insertps", "extractps"))
        lanes += lane
        # A self-XOR or compare of a register with itself makes a constant.
        constant = (op.startswith(("pxor", "xor", "pcmpeq")) and
                    len(registers) > 1 and registers[0] == registers[1] and "(" not in line)
        arithmetic = (not constant and not lane and not op.startswith(("pbroadcast", "pmovmsk"))
                      and X86_ARITH.match(mnemonic))
        if arithmetic:
            widths.append(max({"x": 128, "y": 256, "z": 512}[r[1]] for r in registers))
        if "(" in line and (X86_LOAD.match(mnemonic) or arithmetic):
            if "%rsp" in line or (frame and "%rbp" in line):
                stack += 1
            else:
                memory += 1
    kind = "packed" if widths else "structure" if lanes else "memory" if memory else "scalar"
    return dict(kind=kind, packed=len(widths), **packed_widths(widths), vector_memory=memory, vector_stack=stack,
                structures=0, lane_transfers=lanes, calls=calls)


def reachable(body, arm):
    """Follow direct branches, including fallbacks and scalar tails.

    A function can have a literal pool inside its symbol. Decoding those
    bytes as instructions, particularly on x86, produces spurious calls,
    stack references and vector operations. For an unresolved indirect
    jump keep the entire symbol and flag the conservative classification.
    """
    by_address = {int(addr, 16): i for i, (_, addr) in enumerate(body)}
    pending, seen = [0], set()
    while pending:
        i = pending.pop()
        while i < len(body) and i not in seen:
            seen.add(i)
            line = body[i][0]
            op = line.split()[0]
            if op in {"ret", "retq", "retab", "retaa", "ud2", "brk"}:
                break
            if arm:
                jump = op in {"b", "br"}
                conditional = op.startswith("b.") or op in {"cbz", "cbnz", "tbz", "tbnz"}
            else:
                jump = op in {"jmp", "jmpq"}
                conditional = op.startswith(("j", "loop"))
            if jump or conditional:
                # Addresses printed in disassembly comments are not
                # direct branch destinations.
                if op == "br" or (not arm and "*" in line):
                    return body, False
                target = re.search(r"\s(0x[0-9a-f]+)\b", line.partition(";" if arm else "#")[0])
                if not target:
                    return body, False
                dest = by_address.get(int(target[1], 16))
                if dest is not None:
                    pending.append(dest)
                if jump:
                    break
            i += 1
    return [body[i] for i in sorted(seen)], True


def text_size(obj, clang):
    listing = capture(llvm_tool("llvm-size", clang), "-A", str(obj))
    sizes = re.findall(r"^(?:__text|\.text)\s+(\d+)\b", listing, re.M)
    if len(sizes) != 1:
        raise ValueError(f"expected one text section in {obj}")
    return int(sizes[0])


def disassemble(obj, clang, prefix="", items=None):
    def read(tool, *args):
        return capture(llvm_tool(tool, clang), *args, str(obj))

    listing = read("llvm-objdump", "-d", "--no-show-raw-insn").replace(str(obj), obj.name, 1)
    obj.with_suffix(".s").write_text(listing + "\n")
    length = text_size(obj, clang)
    symbols = read("llvm-nm", "--defined-only", "-n")
    # Use symbol addresses. The disassembler may label the first function
    # of a section with an assembler-local alias.
    marker = "_" if APPLE_ARM else ""
    found = re.findall(r"^([0-9a-f]+) T " + marker + prefix + r"(\w+)$", symbols, re.M)
    starts, names = zip(*sorted((int(address, 16), name) for address, name in found))
    if (items is not None and set(names) != {c.name for c in items}) or len(names) != len(set(starts)) or starts[0]:
        raise ValueError(f"unexpected function symbols in {obj}")
    bodies = defaultdict(list)
    for address, instruction in re.findall(r"^\s*([a-f0-9]+):[ \t]+(\S.*)$", listing, re.M):
        i = bisect.bisect_right(starts, int(address, 16)) - 1
        bodies[names[i]].append((" ".join(instruction.split()), address))
    classify = evidence if APPLE_ARM else x86_evidence
    result = {}
    for name, start, end in zip(names, starts, [*starts[1:], length]):
        body = bodies[name]
        if not body:
            raise ValueError(f"no instructions decoded for {name} in {obj}")
        body, resolved = reachable(body, APPLE_ARM)
        result[name] = dict(text_bytes=end - start, direct_control_flow=resolved,
                            undecoded=sum(text.startswith("<unknown>") for text, _ in body),
                            **classify([text for text, _ in body]),
                            assembly="\n".join(f"{address:>6}  {text}" for text, address in body))
    return result, dict(text_bytes=length, object_bytes=obj.stat().st_size)


def write_table(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def median(rows, field):
    return statistics.median(row[field] for row in rows)


def summarize(items, directory, rounds, sizes, expanded=False):
    samples = defaultdict(list)
    with (directory / "samples.csv").open() as f:
        for row in csv.DictReader(f):
            values = {key: int(row[key]) / int(row["calls"]) for key in ("ns", "cycles", "instructions")}
            if min(values.values()) <= 0:
                raise ValueError(f"counter unavailable in {row}")
            samples[row["kernel"], int(row["n"]), row["scenario"], row["compiler"]].append(values)
    results = []
    for case in items:
        for n in [case.fixed] if case.fixed else sizes:
            for config in scenarios(case, expanded):
                line = dict(kernel=case.name, family=case.family, n=n, fixed=bool(case.fixed), scenario=config.name)
                for arm in ARMS:
                    values = samples.pop((case.name, n, config.name, arm))
                    if len(values) != rounds:
                        raise ValueError(f"unexpected sample count for {case.name} n={n}")
                    for metric in values[0]:
                        center = median(values, metric)
                        line[f"{arm}_{metric}"] = center
                        line[f"{arm}_{metric}_mad"] = statistics.median(abs(v[metric] - center) for v in values)
                for metric in ("ns", "cycles", "instructions"):
                    line[f"{metric}_ratio"] = line[f"Stogir_{metric}"] / line[f"LLVM_{metric}"]
                results.append(line)
    if samples:
        raise ValueError("unexpected samples in results")
    return results


def groups(rows):
    """Every (function, length) has equal weight. Keep the short and fixed cases."""
    buckets = defaultdict(list)
    for row in rows:
        size = "fixed" if row["fixed"] else str(row["n"])
        for group in [("all", "all"), ("all", size), (row["family"], "all"), (row["family"], size)]:
            buckets[row["scenario"], *group].append(row)
    for (scenario, family, size), subset in buckets.items():
        ratios = sorted(row["cycles_ratio"] for row in subset)
        result = dict(scenario=scenario, family=family, size=size, cases=len(ratios),
                      faster=sum(r <= 1 for r in ratios),
                      over_110=sum(r > 1.1 for r in ratios),
                      over_150=sum(r > 1.5 for r in ratios),
                      median_cycles_ratio=statistics.median(ratios),
                      p95_cycles_ratio=ratios[math.ceil(.95 * len(ratios)) - 1],
                      max_cycles_ratio=max(ratios))
        for metric in ["ns", "cycles", "instructions"]:
            key = metric + "_ratio"
            result[key] = statistics.geometric_mean(row[key] for row in subset)
        yield result


def compiler_inputs(root):
    """A cross section of the scalar C in stogir-bench/out/sources."""
    for src in ("yuv", "enc", "lossless", "filters", "upsampling"):
        yield f"libwebp/src/dsp/{src}.c", [f"-I{root / 'libwebp'}"]
    for src in ("pitch", "bands"):
        yield f"opus/celt/{src}.c", ["-DOPUS_BUILD", "-DVAR_ARRAYS",
                f"-I{root / 'opus/include'}", f"-I{root / 'opus/celt'}"]
    yield "lz4/lib/lz4.c", []
    yield "apps/zlib/deflate.c", []
    yield "yyjson/src/yyjson.c", []
    yield "llama2c/run.c", []
    yield "wren/src/vm/wren_vm.c", [f"-I{root / 'wren/src' / d}" for d in ("include", "vm", "optional")]
    yield "apps/sqlite/sqlite3.c", ["-DSQLITE_THREADSAFE=0", "-DSQLITE_OMIT_LOAD_EXTENSION"]


def compile_sources(opts, stage):
    root = opts.sources.resolve()
    manifest, rows, samples = {}, [], []
    for path, flags in compiler_inputs(root):
        print(f"Compiling {path}", flush=True)
        commands = {arm: [exe, f"-O{opts.level}", *FLAGS, "-w", *flags, "-c", str(root / path), "-o", arm + ".o"]
                    for arm, exe in (("Stogir", opts.compiler), ("LLVM", opts.clang))}
        with tempfile.TemporaryDirectory(dir=stage) as tmp:
            work = Path(tmp)
            result = compile_pair(work, commands, 0 if opts.check else opts.compile_rounds)
            if opts.check:
                continue
            source = (root / path).read_bytes()
            manifest[path] = dict(sha256=hashlib.sha256(source).hexdigest(), commands=commands)
            row = dict(program=path, source_bytes=len(source))
            for arm in commands:
                obj = work / (arm + ".o")
                text = text_size(obj, opts.clang)
                times = [r for r in result if r["compiler"] == arm]
                for sample in times:
                    samples.append(dict(program=path, text_bytes=text, object_bytes=obj.stat().st_size, **sample))
                row[f"{arm}_text_bytes"] = text
                row[f"{arm}_object_bytes"] = obj.stat().st_size
                for metric in ("ns", "cpu_ns", "cycles", "instructions", "max_rss_bytes"):
                    row[f"{arm}_{metric}"] = median(times, metric)
            for metric in ("ns", "cpu_ns", "cycles", "instructions", "max_rss_bytes", "text_bytes", "object_bytes"):
                row[metric + "_ratio"] = row["Stogir_" + metric] / row["LLVM_" + metric]
            rows.append(row)
    return manifest, rows, samples


def suite_digest(directory):
    # An exported llvm-test-suite tree may have no .git directory.
    # Cover the wrappers' includes as well as the computational kernels.
    digests = {}
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix in {".h", ".c", ".inc"}:
            digests[path.relative_to(directory).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    if not digests:
        raise ValueError(f"no suite sources under {directory}")
    return hashlib.sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest()


def metadata(commands, opts, checked, directory):
    def digest(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    checkout = (ROOT / ".git").exists()
    cpu = (capture("sysctl", "-n", "machdep.cpu.brand_string") if APPLE_ARM else
           re.search(r"^model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text(), re.M)[1])
    return dict(
        utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        cpu=cpu, target=FLAGS[0],
        os=platform.platform(), arch=platform.machine(), clang=capture(opts.clang, "--version").splitlines()[0],
        stogir=capture(opts.compiler, "--version").splitlines()[0],
        backend=capture("git", "-C", str(ROOT), "rev-parse", "HEAD") if checkout else opts.backend_revision,
        dirty=bool(capture("git", "-C", str(ROOT), "status", "--porcelain")) if checkout else None,
        frontend=opts.frontend_revision,
        compiler_sha256={arm: digest(command[0]) for arm, command in commands.items()},
        source_sha256=digest(directory / "kernels.c"), commands=commands,
        compile_rounds=opts.compile_rounds, threads=1, rounds=opts.rounds, us=opts.us,
        sizes=opts.sizes, checks=checked, optimization=opts.level, scenarios=opts.scenarios,
    )


def report(directory, data):
    template = Path(__file__).with_name("vector-report.html").read_text()
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("</", "<\\/")
    page = template.replace("__VECTOR_DATA__", payload)
    (directory / "index.html").write_text(page)
    files = ["manifest.json", "coverage.csv", "compile.csv", "groups.csv",
             "performance.csv", "samples.csv", "kernels.h", "kernels.c", "LLVM.s", "Stogir.s"]
    with zipfile.ZipFile(directory / "vectorization.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        standalone = re.sub(r'<a class="download" .*?</a>', "", page, count=1)
        archive.writestr("index.html", standalone)
        if data.get("sources"):
            files.extend(SOURCE_FILES)
        if data["polybench"]:
            files.extend(POLY_FILES)
        if data["tsvc"]:
            files.extend(TSVC_FILES)
        for name in files:
            archive.write(directory / name, name)
        for src in ["tests/vector-compile.c", "tests/vector-driver.c", "tests/vector-counters.h", "tests/vector-polybench.c",
                    "tools/vectorize.py", "tools/vector_cases.py", "tools/vector-report.html",
                    "tools/vector_polybench.py", "tools/vector_tsvc.py", "tests/vector-tsvc.c", "tools/suite.py"]:
            archive.write(ROOT / src, src)


SOURCE_FILES = ["sources.json", "sources.csv", "sources-samples.csv"]
TSVC_FILES = ["tsvc.json", "tsvc.csv", "tsvc-compile.csv", "tsvc-samples.csv", "tsvc-details.json", "tsvc-license.txt"]
POLY_FILES = ["polybench.json", "polybench.csv", "polybench-compile.csv", "polybench-samples.csv"]


def exercise(opts, items, directory, check, expanded=False):
    (directory / "kernels.c").write_text(PREAMBLE + "\n".join(c.source() for c in items))
    commands = {arm: [cc, f"-O{opts.level}", *FLAGS, f"-DPREFIX={prefix}",
                      "-c", "kernels.c", "-o", arm + ".o"]
                for cc, (arm, prefix) in zip([opts.compiler, opts.clang], ARMS.items())}
    print(f"Compiling {len(items)} kernels", flush=True)
    compilation = compile_pair(directory, commands, 0 if check else opts.compile_rounds)
    build_driver(items, directory, opts.clang, expanded, check)
    args = list(map(str, [0 if check else opts.rounds, opts.us, *opts.sizes]))
    print("Checking generated code" if check else "Checking generated code and timing each pair", flush=True)
    with (directory / "samples.csv").open("w") as samples:
        test = subprocess.run([directory / "run", *args], stdout=samples, stderr=subprocess.PIPE, text=True)
    sys.stderr.write(test.stderr)
    test.check_returncode()
    checked = int(re.search(r"(\d+) comparisons, 0 failing kernels", test.stderr)[1])
    ties = re.search(r"(\d+) min/max signed zero ties differ", test.stderr)
    return commands, compilation, checked, int(ties[1]) if ties else 0


def compare(opts, items, directory):
    stress = None
    if opts.stress:
        extended = list(stress_cases())
        with tempfile.TemporaryDirectory(prefix="corners-", dir=directory) as tmp:
            _, _, count, tied = exercise(opts, extended, Path(tmp), True)
        stress = {"cases": len(extended), "checks": count, "signed_zero_ties": tied}
    commands, compilation, checked, ties = exercise(opts, items, directory, opts.check, opts.scenarios)
    applications = []
    if opts.polybench:
        poly, applications, costs, timings = vector_polybench.measure(opts, directory, FLAGS, compile_pair)
        if not opts.check:
            (directory / "polybench.json").write_text(json.dumps(poly, indent=2) + "\n")
            for name, rows in zip(POLY_FILES[1:], [applications, costs, timings]):
                write_table(directory / name, rows)
    loops, codelets, license_text = [], {}, ""
    if opts.tsvc:
        tsvc, loops, costs, timings, codelets, license_text = vector_tsvc.measure(
            opts, directory, FLAGS, compile_pair, disassemble)
        if not opts.check:
            (directory / "tsvc.json").write_text(json.dumps(tsvc, indent=2) + "\n")
            for name, rows in zip(TSVC_FILES[1:4], [loops, costs, timings]):
                write_table(directory / name, rows)
            (directory / "tsvc-details.json").write_text(json.dumps(codelets, indent=2) + "\n")
            (directory / "tsvc-license.txt").write_text(license_text)
    sources = []
    if opts.sources:
        manifest, sources, samples = compile_sources(opts, directory)
        if not opts.check:
            (directory / "sources.json").write_text(json.dumps(manifest, indent=2) + "\n")
            write_table(directory / "sources.csv", sources)
            write_table(directory / "sources-samples.csv", samples)
    if opts.check:
        return
    details = {c.name: dict(family=c.family, source=c.source()) for c in items}
    compilers = {}
    coverage = []
    for arm, prefix in ARMS.items():
        stats, sizes = disassemble(directory / (arm + ".o"), opts.clang, prefix, items)
        times = [row for row in compilation if row["compiler"] == arm]
        compilers[arm] = dict(sizes, **{k: median(times, k) for k in times[0] if k not in {"compiler", "round"}})
        for row in times:
            row.update(sizes)
        for case in items:
            metrics = stats[case.name]
            details[case.name][arm] = metrics
            coverage.append(dict(kernel=case.name, family=case.family, compiler=arm,
                                 **{k: v for k, v in metrics.items() if k != "assembly"}))
    runtime = summarize(items, directory, opts.rounds, opts.sizes, opts.scenarios)
    overview = list(groups(runtime))
    info = metadata(commands, opts, checked, directory)
    info["signed_zero_ties"] = ties
    if stress:
        info["stress"] = stress
    if sources:
        info["sources"] = dict(files=len(sources), source_bytes=sum(s["source_bytes"] for s in sources))
    if applications:
        info["polybench"] = dict(dataset=opts.dataset, revision=poly["revision"], programs=len(applications),
                                 input_sha256=suite_digest(opts.polybench / "SingleSource/Benchmarks/Polybench"))
    if loops:
        info["tsvc"] = dict(revision=tsvc["revision"], programs=len(tsvc["programs"]), codelets=len(loops),
                            row_corrections=tsvc["row_corrections"],
                            input_sha256=suite_digest(opts.tsvc / "MultiSource/Benchmarks/TSVC"))
    (directory / "manifest.json").write_text(json.dumps(info, indent=2) + "\n")
    for name, rows in [("compile", compilation), ("coverage", coverage), ("performance", runtime), ("groups", overview)]:
        write_table(directory / (name + ".csv"), rows)
    report(directory, dict(info=info, builds=compilers, groups=overview, runtime=runtime, details=details,
                           sources=sources, polybench=applications, tsvc=loops, codelets=codelets, license=license_text,
                           tsvc_builds=costs if loops else []))
    print(f"Compile speedup {compilers['LLVM']['ns'] / compilers['Stogir']['ns']:.2f}x")
    for row in overview:
        if row["family"] == "all" and row["scenario"] == "standard":
            print(f"{row['size']:>6}   {row['cases']:5} pairs   {row['cycles_ratio']:.3f}x cycles   "
                  f"{row['ns_ratio']:.3f}x elapsed   {row['over_110']} over 1.10x")


def positive(value):
    if not 0 < int(value) <= 2**26:
        raise argparse.ArgumentTypeError("expected a positive integer up to 2^26")
    return int(value)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("compiler", help="release build of stogir-cc against this checkout")
    ap.add_argument("--clang", help="LLVM clang, defaults to clang next to llvm-objdump")
    ap.add_argument("--out", type=Path, default=ROOT / "out/vectorization")
    ap.add_argument("--only", help="regular expression matching kernel names")
    ap.add_argument("--check", action="store_true", help="only run correctness checks, leave no files")
    ap.add_argument("--scenarios", action="store_true",
                    help="also vary alignment, aliasing, strides, shifts, branch patterns and search positions")
    ap.add_argument("--stress", action="store_true",
                    help="also check divisors, rounding, permutations, overlapping strides, recurrences and short rows")
    ap.add_argument("--sources", type=Path, help="also compile application C files from stogir-bench/out/sources")
    ap.add_argument("--backend-revision", help="backend revision to record when running outside Git")
    ap.add_argument("--frontend-revision", help="stogir-c revision to record in the manifest")
    ap.add_argument("--polybench", type=Path, help="also measure PolyBench under this llvm-test-suite checkout")
    ap.add_argument("--tsvc", type=Path, help="also measure TSVC under this llvm-test-suite checkout")
    ap.add_argument("--dataset", choices=["medium", "large"], default="medium", help="PolyBench dataset")
    ap.add_argument("--march", choices=["native", "x86-64", "x86-64-v2", "x86-64-v3", "x86-64-v4"],
                    help="Linux x86-64 ISA for both compilers and the scalar reference (default native)")
    ap.add_argument("--level", choices=[2, 3], type=int, default=3)
    ap.add_argument("--sizes", nargs="+", type=positive, default=[17, 128, 4096])
    ap.add_argument("--rounds", type=positive, default=9)
    ap.add_argument("--us", type=positive, default=250, help="target minimum duration in microseconds per arm")
    ap.add_argument("--compile-rounds", type=positive, default=7)
    opts = ap.parse_args()
    if not (APPLE_ARM or LINUX_X64):
        ap.error("requires an Apple Silicon Mac or a Linux x86-64 host")
    if opts.march:
        if not LINUX_X64:
            ap.error("--march requires Linux x86-64")
        FLAGS[0] = "-march=" + opts.march
    if opts.dataset != "medium" and not opts.polybench:
        ap.error("--dataset applies to --polybench")
    if len(set(opts.sizes)) != len(opts.sizes):
        ap.error("sizes must be distinct")
    opts.compiler = executable(opts.compiler)
    opts.clang = executable(opts.clang) if opts.clang else llvm_tool("clang", executable("llvm-objdump"))
    items = [c for c in cases() if not opts.only or re.search(opts.only, c.name)]
    if not items or len(set(c.name for c in items)) != len(items):
        ap.error("expected a nonempty set of uniquely named kernels")
    dest = opts.out.resolve()
    if not opts.check:
        dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vector-", dir=None if opts.check else dest) as temp:
        stage = Path(temp)
        compare(opts, items, stage)
        if not opts.check:
            if (dest / "manifest.json").is_file():
                prior = json.loads((dest / "manifest.json").read_text())
                for key, files in (("polybench", POLY_FILES), ("tsvc", TSVC_FILES), ("sources", SOURCE_FILES)):
                    if not getattr(opts, key) and key in prior and "compiler_sha256" in prior:
                        for name in files:
                            (dest / name).unlink(missing_ok=True)
            for entry in stage.iterdir():
                if entry.name != "index.html":
                    entry.replace(dest / entry.name)
            (stage / "index.html").replace(dest / "index.html")
            print(dest / "index.html")


if __name__ == "__main__":
    main()
