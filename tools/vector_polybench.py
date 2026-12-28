"""Exercise the unmodified PolyBench computational kernels from llvm-test-suite."""
import hashlib
import os
import statistics
import subprocess
from pathlib import Path

from suite import programs

# PolyBench includes its own clock and, in llvm-test-suite, its own formatter.
# Use the same counter reader and exact validation for both compilers. A few
# programs use formatted output directly, so request exact hexadecimal floats.
WRAPPER = """#include <stdio.h>
#include <unistd.h>
#include <string.h>
#include <math.h>
#include <polybench.h>
#include "{name}.h"

void vector_start(void);
void vector_stop(void);
int vector_check(void);
void vector_element(double, int, char *);

#undef polybench_start_instruments
#undef polybench_stop_instruments
#undef polybench_prevent_dce
#define polybench_start_instruments vector_start()
#define polybench_stop_instruments vector_stop()
#define polybench_prevent_dce(fn) do {{ if (vector_check()) {{ fn; }} }} while (0)
#define print_element vector_element
#if defined(DATA_TYPE_IS_DOUBLE) || defined(DATA_TYPE_IS_FLOAT)
#undef DATA_PRINTF_MODIFIER
#define DATA_PRINTF_MODIFIER "%a "
#endif
#include "{name}.c"
"""


def benchmarks(root):
    return [p for p in programs(root) if p.name.startswith("Polybench/") and
            not p.name.startswith("Polybench/utilities/")]


def invoke(exe, check):
    env = os.environ.copy()
    env.pop("VECTOR_DUMP", None)
    if check:
        env["VECTOR_DUMP"] = "1"
    result = subprocess.run([exe], check=True, env=env, capture_output=True, timeout=300)
    counters, sep, binary = result.stdout.partition(b"\n")
    values = [int(x) for x in counters.split()]
    if not sep or len(values) != 3 or values[0] <= 0 or (not check and min(values) <= 0):
        raise ValueError(f"{exe} returned invalid counters {counters[:200]!r}")
    # The suite either calls print_element or uses fprintf with DATA_PRINTF_MODIFIER.
    body = binary or result.stderr
    if check != bool(body):
        raise ValueError(f"unexpected output length {len(body)} from {exe}")
    return dict(zip(("ns", "cycles", "instructions"), values)), body


def prepare(program, base, opts, dataset, flags):
    src = Path(program.sources[0])
    directory = base / src.stem
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "kernel.c").write_text(WRAPPER.format(name=src.stem))
    common = [*flags, "-w", "-D" + dataset.upper() + "_DATASET", *program.flags,
              "-c", "kernel.c", "-o"]
    commands = {arm: [exe, f"-O{opts.level}", *common, arm + ".o"]
                for arm, exe in (("Stogir", opts.compiler), ("LLVM", opts.clang))}
    reference = [opts.clang, "-O1", "-fno-vectorize", "-fno-slp-vectorize", *common, "scalar.o"]
    return directory, commands, reference


def link_and_check(program, opts, directory, commands, reference, observer):
    subprocess.run(reference, cwd=directory, check=True)
    for arm in ["scalar", *commands]:
        subprocess.run([opts.clang, arm + ".o", observer, "-lm", "-o", arm], cwd=directory, check=True)
    _, expected = invoke(directory / "scalar", True)
    for arm in commands:
        _, output = invoke(directory / arm, True)
        if output != expected:
            offset = next((i for i, (a, b) in enumerate(zip(expected, output)) if a != b),
                          min(len(expected), len(output)))
            raise ValueError(f"{program.name}, {arm} differs from the scalar result at byte {offset} "
                             f"({len(output)} vs {len(expected)} bytes)")
    return len(expected), hashlib.sha256(expected).hexdigest()


def measure(opts, stage, flags, compile_pair):
    """Use separate translation units. Do not mix the programs into the microbenchmarks."""
    import tempfile

    suite = opts.polybench.resolve()
    cases = benchmarks(suite)
    if not cases:
        raise ValueError(f"no PolyBench programs under {suite}")
    rows, builds, samples = [], [], []
    revision = subprocess.run(["git", "-C", suite, "rev-parse", "HEAD"], text=True, capture_output=True)
    manifest = dict(dataset=opts.dataset, suite=str(suite), revision=revision.stdout.strip() or None,
                    programs={}, wrapper=WRAPPER)
    with tempfile.TemporaryDirectory(dir=stage) as work:
        base = Path(work)
        observer = base / "observer.o"
        driver = Path(__file__).resolve().parents[1] / "tests/vector-polybench.c"
        timing = [] if opts.check else ["-DVECTOR_TIMING"]
        subprocess.run([opts.clang, "-Wall", "-Wextra", "-O2", *timing, "-c", driver, "-o", observer], check=True)
        for i, program in enumerate(cases, 1):
            directory, commands, reference = prepare(program, base, opts, opts.dataset, flags)
            name = directory.name
            if not name.replace("-", "").replace("_", "").isalnum() or name in manifest["programs"]:
                raise ValueError(f"invalid or duplicate PolyBench program name {name!r}")
            print(f"PolyBench {i}/{len(cases)}   {name}", flush=True)
            compilation = compile_pair(directory, commands, 0 if opts.check else opts.compile_rounds)
            size, digest = link_and_check(program, opts, directory, commands, reference, observer)
            manifest["programs"][name] = dict(commands=commands, source=program.name,
                                              checked_bytes=size, result_sha256=digest)
            if opts.check:
                continue
            for values in compilation:
                builds.append(dict(program=name, **values))
            trials = {arm: [] for arm in commands}
            for j in range(opts.rounds):
                for arm in list(commands)[::1 if j % 2 == 0 else -1]:
                    values, _ = invoke(directory / arm, False)
                    samples.append(dict(program=name, compiler=arm, round=j, **values))
                    trials[arm].append(values)
            row = dict(program=name, checked_bytes=size)
            for arm in commands:
                build = [r for r in compilation if r["compiler"] == arm]
                row[f"{arm}_compile_ns"] = statistics.median(r["ns"] for r in build)
                row[f"{arm}_object_bytes"] = (directory / (arm + ".o")).stat().st_size
                for metric in trials[arm][0]:
                    numbers = [r[metric] for r in trials[arm]]
                    center = statistics.median(numbers)
                    row[f"{arm}_{metric}"] = center
                    row[f"{arm}_{metric}_mad"] = statistics.median(abs(n - center) for n in numbers)
            for metric in ("ns", "cycles", "instructions", "compile_ns", "object_bytes"):
                row[metric + "_ratio"] = row["Stogir_" + metric] / row["LLVM_" + metric]
            rows.append(row)
    return manifest, rows, builds, samples
