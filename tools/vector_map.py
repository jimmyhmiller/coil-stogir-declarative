#!/usr/bin/env python3
"""Build an offline, multi-target view of one Stogir and Clang comparison.

Run vectorize.py in x86/ for the native x86 target. Pair it with apple/
for ARM64, avx2/ for x86-64-v3 on the same Linux host, or both.
The standard input grid and all named kernels must agree. Per-target reports
and archives retain every repetition, input scenario, source and disassembly.
"""
import argparse
import csv
import hashlib
import json
import math
import shutil
import statistics
import tempfile
import zipfile
from collections import defaultdict
from pathlib import Path

from vector_coverage import FAMILIES, LABELS, coverage_svg, runtime_svg

MACHINES = (("apple", "arm64"), ("x86", "x86_64"))
ARMS = ("Stogir", "LLVM")
METRICS = ("cycles", "ns", "instructions")
COSTS = ("ns", "cpu_ns", "cycles", "instructions", "max_rss_bytes", "text_bytes", "object_bytes")


def read(root, file):
    with (root / file).open(newline="") as stream:
        yield from csv.DictReader(stream)


def unique(rows, key):
    result = {}
    for row in rows:
        name = key(row)
        if name in result:
            raise ValueError(f"duplicate entry {name}")
        result[name] = row
    return result


def numbers(row, keys):
    values = [float(row[k]) for k in keys]
    if any(not math.isfinite(x) or x <= 0 for x in values):
        raise ValueError(f"expected positive measurements for {keys}")
    return values


def run(row):
    return numbers(row, [a + "_" + metric for metric in METRICS for a in ARMS])


def build_costs(root, name, rounds):
    grouped = defaultdict(list)
    for row in read(root, name):
        grouped[row.get("program", "Kernels"), row["compiler"]].append(row)
    result = {}
    for (program, arm), samples in grouped.items():
        if arm not in ARMS or len(samples) != rounds or {int(s["round"]) for s in samples} != set(range(rounds)):
            raise ValueError(f"invalid compilation samples for {program} by {arm}")
    for program in sorted({p for p, _ in grouped}):
        pair = []
        for metric in COSTS:
            for arm in ARMS:
                samples = grouped.get((program, arm))
                if not samples:
                    raise ValueError(f"missing {arm} build of {program}")
                # PolyBench does not collect text or object sizes in the compilation samples.
                if metric not in samples[0] and name == "polybench-compile.csv" and metric in ("text_bytes", "object_bytes"):
                    pair.append(None)
                    continue
                value = statistics.median(float(s[metric]) for s in samples)
                if not math.isfinite(value) or value <= 0:
                    raise ValueError(f"invalid {metric} for {program} by {arm}")
                pair.append(value)
        result[program] = pair
    return result


def machine(root, arch):
    info = json.loads((root / "manifest.json").read_text())
    if info["arch"] != arch:
        raise ValueError(f"{root} must contain {arch} measurements")
    if info.get("dirty"):
        raise ValueError(f"{root} was measured with uncommitted source changes")
    if hashlib.sha256((root / "kernels.c").read_bytes()).hexdigest() != info["source_sha256"]:
        raise ValueError(f"{root} has an inconsistent kernel source hash")
    cov = unique(read(root, "coverage.csv"), lambda r: (r["kernel"], r["compiler"]))
    names = sorted({k for k, _ in cov})
    if not names or set(cov) != {(k, arm) for k in names for arm in ARMS}:
        raise ValueError("missing or extra coverage rows")
    if not info["sizes"] or len(set(info["sizes"])) != len(info["sizes"]) or min(info["sizes"]) < 1:
        raise ValueError("expected distinct positive input lengths")
    normal = {}
    other = defaultdict(dict)
    lengths = {}
    for row in read(root, "performance.csv"):
        k = row["kernel"]
        if any((k, arm) not in cov or cov[k, arm]["family"] != row["family"] for arm in ARMS):
            raise ValueError(f"inconsistent family of {k}")
        if row["fixed"] not in ("True", "False") or int(row["n"]) <= 0:
            raise ValueError(f"invalid length for {k}")
        label = "fixed" if row["fixed"] == "True" else str(int(row["n"]))
        if lengths.setdefault((k, label), int(row["n"])) != int(row["n"]):
            raise ValueError(f"changed length for {k} at {label}")
        if row["scenario"] != "standard":
            group = other[row["scenario"]]
            if (k, label) in group:
                raise ValueError(f"duplicate input for {k} at {label}")
            values = run(row)
            group[k, label] = [values[i] / values[i+1] for i in range(0, len(values), 2)]
            continue
        if (k, label) in normal:
            raise ValueError(f"duplicate {k} at {label}")
        normal[k, label] = row
    if not normal or any(not records.keys() <= normal.keys() for records in other.values()):
        raise ValueError("missing standard inputs")
    kernels = []
    for k in names:
        fixed = int(normal[k, "fixed"]["n"]) if (k, "fixed") in normal else 0
        sizes = ["fixed"] if fixed else list(map(str, info["sizes"]))
        if any((k, size) not in normal for size in sizes):
            raise ValueError(f"missing standard length for {k}")
        data = [run(normal.pop((k, size))) for size in sizes]
        static = [[cov[k, a]["kind"], int(cov[k, a]["widest_packed_bits"]),
                   int(cov[k, a]["text_bytes"])] for a in ARMS]
        kernels.append([k, cov[k, ARMS[0]]["family"], fixed, static, data])
    if normal:
        raise ValueError("unexpected extra lengths")
    suites = {}
    inputs = {name: sorted(rows) for name, rows in other.items()}
    programs = {}
    for name in ("polybench", "tsvc"):
        if name not in info:
            continue
        details = json.loads((root / (name + ".json")).read_text())
        programs[name] = set(details["programs"])
        if name == "tsvc":
            inputs[name] = [details["instrumented_sha256"], {k: v["repetitions"] for k, v in details["programs"].items()}]
        else:
            inputs[name] = [details["wrapper"], {k: v["source"] for k, v in details["programs"].items()}]
        rows = []
        for row in read(root, name + ".csv"):
            label = row["kernel"] + " · " + row["precision"] if name == "tsvc" else row["program"]
            rows.append([label, row.get("family", "PolyBench"), run(row)])
        expected = info[name]["codelets" if name == "tsvc" else "programs"]
        if not rows or len(rows) != expected or len({r[0] for r in rows}) != expected:
            raise ValueError(f"incomplete or duplicate rows in {name}")
        suites[name] = sorted(rows)
    scenarios = {s: [len(rows), *map(statistics.geometric_mean, zip(*rows.values()))]
                 for s, rows in other.items()}
    rounds = info["compile_rounds"]
    builds = build_costs(root, "compile.csv", rounds)
    if set(builds) != {"Kernels"}:
        raise ValueError("missing kernel build samples")
    for suite in suites:
        costs = build_costs(root, suite + "-compile.csv", rounds)
        if len(costs) != info[suite]["programs"] or set(costs) != programs[suite]:
            raise ValueError(f"missing compilation samples in {suite}")
        builds.update({suite + "/" + name: v for name, v in costs.items()})
    if "sources" in info:
        files = json.loads((root / "sources.json").read_text())
        inputs["sources"] = {name: file["sha256"] for name, file in files.items()}
        costs = build_costs(root, "sources-samples.csv", rounds)
        if costs.keys() != files.keys() or len(files) != info["sources"]["files"]:
            raise ValueError("source list differs from compiled programs")
        builds.update({"sources/" + name: v for name, v in costs.items()})
    if not all((root / name).is_file() for name in ("index.html", "vectorization.zip")):
        raise ValueError(f"{root} needs the full report and its data archive")
    return dict(info=info, kernels=kernels, builds=builds, suites=suites, scenarios=scenarios), inputs


def check_pair(a, x, b, y):
    if x != y:
        raise ValueError("different scenarios, suite inputs or source hashes")
    for key in ("backend", "frontend", "optimization", "source_sha256", "sizes", "scenarios",
                "rounds", "us", "compile_rounds", "threads"):
        if a["info"].get(key) in (None, "") or a["info"][key] != b["info"].get(key):
            raise ValueError(f"the reports must match on {key}")
    for suite in ("polybench", "tsvc"):
        first, second = (dict(d["info"].get(suite, {})) for d in (a, b))
        # The Linux checkout can be a source export. Check the source digest
        # in that case, and compare revisions when both are known.
        r1, r2 = first.pop("revision", None), second.pop("revision", None)
        if first != second or (r1 and r2 and r1 != r2) or (first and not (r1 and r2) and not first.get("input_sha256")):
            raise ValueError(f"inconsistent {suite} settings or revisions")
    if [r[:3] for r in a["kernels"]] != [r[:3] for r in b["kernels"]]:
        raise ValueError("measured kernels and lengths differ")
    for key in ("suites", "builds", "scenarios"):
        if a[key].keys() != b[key].keys():
            raise ValueError(f"inconsistent {key} across platforms")
    for suite in a["suites"]:
        if [r[:2] for r in a["suites"][suite]] != [r[:2] for r in b["suites"][suite]]:
            raise ValueError(f"{suite} inputs differ")


def combine(root):
    machines = [target for target in MACHINES if target[0] == "x86" or (root / target[0]).exists()]
    if (root / "avx2").exists():
        machines.append(("avx2", "x86_64"))
    if len(machines) < 2:
        raise ValueError("pair the native x86 run with an apple or avx2 run")
    measured = []
    for folder, arch in machines:
        dev, inputs = machine(root / folder, arch)
        info = dev["info"]
        expected = {"apple": "-mcpu=native", "x86": "-march=native", "avx2": "-march=x86-64-v3"}[folder]
        commands = info.get("commands", {})
        flags = [[arg for arg in cmd[1:] if arg.startswith("-m")] for cmd in commands.values()]
        if (info.get("target", expected) != expected or set(commands) != set(ARMS)
                or any(args != [expected] for args in flags)):
            raise ValueError(f"{folder} must use {expected} for both compilers")
        if measured:
            check_pair(measured[0], reference, dev, inputs)
        else:
            reference = inputs
        if folder == "x86":
            native = info
        if folder == "avx2":
            hashes = info.get("compiler_sha256", {})
            if set(hashes) != set(ARMS) or not all(hashes.values()):
                raise ValueError("missing x86 compiler hashes")
            for key in ("cpu", "os", "compiler_sha256", "clang", "stogir"):
                if not info.get(key) or info[key] != native.get(key):
                    raise ValueError(f"x86 targets must share {key}")
        dev["folder"] = folder
        measured.append(dev)
    return measured


def archive_host(archive, directory, folder, *, include_sources):
    # Preserve all relative file links, including CSVs, after unpacking.
    # Copy the standalone version of the host page, which already omits
    # its download link. Include only the files listed in its archive.
    root = directory / folder
    with zipfile.ZipFile(root / "vectorization.zip") as source:
        if "index.html" not in source.namelist():
            raise ValueError(f"incomplete archive for {folder}")
        for file in source.infolist():
            name = file.filename
            parts = Path(name).parts
            if file.is_dir() or Path(name).is_absolute() or ".." in parts or "\\" in name:
                raise ValueError(f"invalid archive path {name!r}")
            if len(parts) > 1:
                if parts[0] not in {"tests", "tools"}:
                    raise ValueError(f"unexpected archive path {name!r}")
                if not include_sources:
                    continue
                destination = name
            else:
                destination = f"{folder}/{name}"
            with source.open(file) as inp, archive.open(destination, "w") as out:
                shutil.copyfileobj(inp, out)


def render(directory):
    data = combine(directory)
    model = dict(devices=data, families=FAMILIES, names=LABELS)
    payload = json.dumps(model, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    template = Path(__file__).with_name("vector-map.html").read_text()
    if template.count("__PAIRED_RESULTS__") != 1:
        raise ValueError("missing results slot in template")
    out = directory / "index.html"
    page = template.replace("__PAIRED_RESULTS__", payload)
    # Publish only after both charts and the portable report are complete.
    # The latter uses the same relative links and all raw data archives.
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        stage = Path(tmp)
        (stage / "index.html").write_text(page)
        coverage_svg(data, stage / "coverage.svg")
        runtime_svg(data, stage / "runtime.svg")
        bundle = "stogir-llvm.zip"
        download = f'<a href="{bundle}" download>All reports and data ↓</a>'
        with zipfile.ZipFile(stage / bundle, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("index.html", page.replace(download, ""))
            for name in ("coverage.svg", "runtime.svg"):
                archive.write(stage / name, name)
            for i, dev in enumerate(data):
                archive_host(archive, directory, dev["folder"], include_sources=i == 0)
            for name in ("vector_map.py", "vector_coverage.py", "vector-map.html"):
                archive.write(Path(__file__).with_name(name), f"tools/{name}")
        for file in ("coverage.svg", "runtime.svg", bundle, "index.html"):
            (stage / file).replace(directory / file)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(render(args.directory).resolve())


if __name__ == "__main__":
    main()
