"""Measure the TSVC codelets in llvm-test-suite with the suite's own clock boundaries."""
import hashlib
import re
import shutil
import statistics
import subprocess
import tempfile
from pathlib import Path

DRIVER = Path(__file__).resolve().parents[1] / "tests/vector-tsvc.c"
HOOKS = """void vector_begin(void);
void vector_end(const char *, const void *, unsigned long long);
"""
# Two loops use a one-dimensional subscript on row zero that runs past
# its bounds. Retain the exact sequence of elements and keep both indices
# inside the two-dimensional array.
ROW_FIXES = {
    "e[i] = (s + (TYPE)1.) * aa[0][i];": "e[i] = (s + (TYPE)1.) * aa[i / LEN2][i % LEN2];",
    "f1 = aa[0][i];": "f1 = aa[i / LEN2][i % LEN2];",
}


def instrument(source):
    for old, new in ROW_FIXES.items():
        if source.count(old) + source.count(new) != 1:
            raise ValueError(f"unrecognized TSVC array access, expected {old!r} or its corrected form")
        source = source.replace(old, new)
    # Seven functions start the clock again after initialization. Resetting
    # at each original call keeps the last start, exactly as in the source.
    source = source.replace("start_t = clock();", "vector_begin(); start_t = clock();")
    source = source.replace("end_t = clock();",
                            "vector_end(__func__, &global_data, sizeof global_data); end_t = clock();")
    return HOOKS + source


def prepare(opts, directory, target, flags):
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(target / "tsc.c", directory / "tsc.c")
    common = [*flags, "-w", "-c", "tsc.c", "-o"]
    commands = {arm: [exe, f"-O{opts.level}", *common, arm + ".o"]
                for arm, exe in (("Stogir", opts.compiler), ("LLVM", opts.clang))}
    reference = [opts.clang, "-O1", "-fno-vectorize", "-fno-slp-vectorize", *common, "scalar.o"]
    return commands, reference


def observer(opts, base, precision):
    kind = "float" if precision == "flt" else "double"
    common = [opts.clang, "-O2", "-Wall", "-Wextra", "-I.", "-DTYPE=" + kind, "-c", DRIVER]
    checker, timer = base / f"{kind}-check.o", base / f"{kind}-time.o"
    subprocess.run([*common, "-DCHECK_TSVC", "-o", checker], cwd=base, check=True)
    subprocess.run([*common, "-DVECTOR_TIMING", "-o", timer], cwd=base, check=True)
    return checker, timer


def invoke(directory, name, repeat, check):
    run = subprocess.run([directory / name, str(repeat), "17"], check=True, cwd=directory,
                         capture_output=True, timeout=300)
    rows = {}
    # Only the timed binary samples counters. The check binary reports
    # observations even when its codelet is shorter than a clock tick.
    fields = ("calls", "size") if check else ("ns", "cycles", "instructions")
    for line in run.stderr.decode().splitlines():
        kernel, *raw = line.split()
        if kernel in rows:
            raise ValueError(f"duplicate TSVC test in {directory.name} ({line})")
        values = dict(zip(fields, map(int, raw), strict=True))
        if min(values.values()) <= 0:
            raise ValueError(f"invalid counters in {directory.name} ({line})")
        rows[kernel] = values
    if not rows:
        raise ValueError(f"no clock boundaries for {directory.name}")
    state = (directory / "state.bin").read_bytes() if check else b""
    if check and sum(r["size"] for r in rows.values()) != len(state):
        raise ValueError(f"incomplete observation in {directory.name}")
    return rows, run.stdout, state


def validate(opts, directory, commands, reference, repeat, checker):
    subprocess.run(reference, cwd=directory, check=True)
    for arm in ["scalar", *commands]:
        subprocess.run([opts.clang, arm + ".o", checker, "-lm", "-o", arm], cwd=directory, check=True)
    kernels, output, state = invoke(directory, "scalar", repeat, True)
    for arm in commands:
        checked, text, actual = invoke(directory, arm, repeat, True)
        if list(checked.items()) != list(kernels.items()):
            raise ValueError(f"{directory.name} {arm} codelet or iteration count mismatch")
        if actual != state:
            at = 0
            for name, entry in kernels.items():
                end = at + entry["size"]
                if actual[at:end] != state[at:end]:
                    diff = next(i for i in range(at, end) if actual[i] != state[i])
                    raise ValueError(f"{directory.name} {arm} {name} result byte {diff-at} "
                                     f"is {actual[diff]:02x}, expected {state[diff]:02x}")
                at = end
        if text != output:
            raise ValueError(f"{directory.name} {arm} checksum mismatch")
    (directory / "state.bin").unlink()
    return kernels, hashlib.sha256(state + output).hexdigest(), output


def time_codelets(opts, directory, target, commands, repeat, timer, expected, output):
    # Relink the same measured object with the original empty dummy function.
    subprocess.run([opts.clang, "-O2", "-c", target / "dummy.c", "-o", "dummy.o"], cwd=directory, check=True)
    for arm in commands:
        subprocess.run([opts.clang, arm + ".o", timer, "dummy.o", "-lm", "-o", arm],
                       cwd=directory, check=True)
    for i in range(opts.rounds):
        for arm in list(commands)[::1 if i % 2 == 0 else -1]:
            counters, text, _ = invoke(directory, arm, repeat, False)
            if list(counters) != list(expected) or text != output:
                raise ValueError(f"{target.name} {arm} timed output mismatch")
            for name, values in counters.items():
                yield dict(program=target.name, kernel=name, compiler=arm, round=i, **values)


def targets(root):
    return sorted(path.parent for path in root.glob("*/tsc.c"))


def measure(opts, stage, flags, compile_pair, disassemble):
    suite = opts.tsvc.resolve()
    root = suite / "MultiSource/Benchmarks/TSVC"
    source = (root / "tsc.inc").read_text()
    groups = targets(root)
    if not groups:
        raise ValueError(f"no TSVC programs under {root}")
    revision = subprocess.run(["git", "-C", suite, "rev-parse", "HEAD"], text=True, capture_output=True)
    manifest = dict(suite=str(suite), revision=revision.stdout.strip() or None,
                    source_sha256=hashlib.sha256(source.encode()).hexdigest(),
                    row_corrections=[fix for old, fix in ROW_FIXES.items() if old in source], programs={})
    rows, builds, samples, details = [], [], [], {}
    with tempfile.TemporaryDirectory(dir=stage) as work:
        base = Path(work)
        for file in ["tests.h", "types.h"]:
            shutil.copyfile(root / file, base / file)
        src = instrument(source)
        (base / "tsc.inc").write_text(src)
        manifest["instrumented_sha256"] = hashlib.sha256(src.encode()).hexdigest()
        observers = {p: observer(opts, base, p) for p in ("flt", "dbl")}
        for i, target in enumerate(groups, 1):
            name = target.name
            family, suffix = name.rsplit("-", 1)
            precision = {"flt": "f32", "dbl": "f64"}[suffix]
            # s176 does 4 * (ntimes / LEN) whole repetitions. s331 can
            # stop at the last vector, so give that group enough iterations
            # to measure the search above the cost of sampling the counters.
            repeat = 32000 if family in ("Symbolics", "Searching") else 256
            directory = base / name
            commands, reference = prepare(opts, directory, target, flags)
            print(f"TSVC {i}/{len(groups)}   {name}", flush=True)
            compilation = compile_pair(directory, commands, 0 if opts.check else opts.compile_rounds)
            checker, timer = observers[suffix]
            observed, digest, output = validate(opts, directory, commands, reference, repeat, checker)
            manifest["programs"][name] = dict(commands=commands, repetitions=repeat,
                                               observations=observed, result_sha256=digest)
            if opts.check:
                continue
            static = {}
            for arm in commands:
                static[arm], sizes = disassemble(directory / (arm + ".o"), opts.clang)
                for b in compilation:
                    if b["compiler"] == arm:
                        builds.append(dict(program=name, family=family, precision=precision, **b, **sizes))
            timed = list(time_codelets(opts, directory, target, commands, repeat, timer, observed, output))
            samples.extend(timed)
            for kernel, observation in observed.items():
                key = f"{kernel}_{precision}"
                if key in details:
                    raise ValueError(f"duplicate TSVC kernel {key}")
                body = re.search(r"^int\s+" + re.escape(kernel) + r"\(.*?^}", src, re.M | re.S)
                if not body:
                    raise ValueError(f"missing source for {name} {kernel}")
                row = dict(program=name, family=family, precision=precision, kernel=kernel,
                           repetitions=repeat, calls=observation["calls"], checked_bytes=observation["size"])
                details[key] = dict(source=body[0])
                for arm in commands:
                    stats = static[arm][kernel]
                    details[key][arm] = stats
                    row.update({arm + "_" + k: v for k, v in stats.items() if k != "assembly"})
                    values = [s for s in timed if s["kernel"] == kernel and s["compiler"] == arm]
                    if len(values) != opts.rounds:
                        raise ValueError(f"incomplete TSVC timings for {name} {kernel} {arm}")
                    for metric in ("ns", "cycles", "instructions"):
                        numbers = [s[metric] for s in values]
                        center = statistics.median(numbers)
                        row[f"{arm}_{metric}"] = center
                        row[f"{arm}_{metric}_mad"] = statistics.median(abs(n - center) for n in numbers)
                for metric in ("ns", "cycles", "instructions", "text_bytes"):
                    row[metric + "_ratio"] = row["Stogir_" + metric] / row["LLVM_" + metric]
                rows.append(row)
    return manifest, rows, builds, samples, details, (root / "LICENSE.TXT").read_text()
