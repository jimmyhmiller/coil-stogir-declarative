#!/usr/bin/env python3
"""One Roc build per backend. Inspection and correctness checks are untimed."""
import argparse
import collections
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import time


def command(work, packages, target):
    source = packages / "cli-repo/examples/http-simple.roc"
    deps = dict(re.findall(r'"(https://github.com/roc-lang/(basic-cli|http)/[^"]+)"', source.read_text()))
    local = {"basic-cli": "cli29", "http": "http"}
    if sorted(deps.values()) != sorted(local):
        raise ValueError("Expected basic-cli and http package declarations")
    args = [str(work / 'roc-source/zig-out/bin/roc'), "build", "--opt=dev", "--no-cache"]
    for url, package in sorted(deps.items()):
        path = packages / local[package] / "main.roc"
        if not path.exists():
            raise FileNotFoundError(path)
        args.extend(["--replace-dep", url, str(path)])
    return [*args, "--output=" + str(target), str(source)]


def sections(path):
    data = path.read_bytes()
    assert struct.unpack_from("<II", data) == (0xfeedfacf, 0x0100000c), "Expected arm64 Mach-O"
    pos = 32
    result = {}
    for _ in range(struct.unpack_from("<I", data, 16)[0]):
        cmd, size = struct.unpack_from("<II", data, pos)
        if cmd == 0x19:
            for i in range(struct.unpack_from("<I", data, pos + 64)[0]):
                at = pos + 72 + i * 80
                section, segment = [x.rstrip(b'\0') for x in struct.unpack_from("<16s16s", data, at)]
                if section != b"__text" or segment not in (b"__TEXT", b"__ROC_TEXT"):
                    continue
                n, start = struct.unpack_from("<QI", data, at + 40)
                assert 0 < n <= len(data) - start
                prefix = "roc_text" if segment == b"__ROC_TEXT" else "text"
                assert prefix + "_bytes" not in result
                result[prefix + "_bytes"] = n
                result[prefix + "_sha256"] = hashlib.sha256(data[start:start+n]).hexdigest()
        pos += size
    assert len(result) == 4
    return result


def build(work, packages, backend, timed):
    out = work / "roc-dev"
    folder = out / ("timed" if timed else "diagnostic")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / backend
    args = command(work, packages, target)
    overrides = {"ROC_DEV_STATS": "1"}
    if backend == "inspect":
        overrides["ROC_DEV_INSPECT"] = str(out / "inspect.dylib")
    elif backend == "stogir":
        overrides["ROC_DEV_CIR"] = str(out / "plugin.dylib")
        if not timed:
            overrides["ROC_CIR_TRACE"] = "1"
    target.with_suffix(".cmd").write_text("\n".join(args) + "\n")
    target.with_suffix(".env.json").write_text(json.dumps(overrides, indent=2))
    log = target.with_suffix(".log")
    target.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp, log.open("wb") as stream:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CIR_", "ROC_", "SG_", "DYLD_", "ZIG_"))}
        env.update(overrides, HOME=temp, TMPDIR=temp + "/", XDG_CACHE_HOME=temp + "/cache")
        if timed:
            load1 = os.getloadavg()[0]
            t = time.perf_counter_ns()
        p = subprocess.Popen(args, stdout=stream, stderr=stream, cwd=temp, env=env)
        _, status, usage = os.wait4(p.pid, 0)
        if timed:
            elapsed = time.perf_counter_ns() - t
        p.returncode = os.waitstatus_to_exitcode(status)
    messages = log.read_text(errors="replace")
    if p.returncode or "0 errors and 0 warnings" not in messages:
        print(messages[-1300:])
        raise SystemExit(f"{backend} build failed ({p.returncode}), see {log}")
    stats = re.findall(r"dev-emission backend=(\w+) procedures=(\d+) rc_helpers=(\d+) identity=([a-f0-9]+)", messages)
    (engine, count, helpers, identity), = stats
    assert int(count) > 0 and engine == ("cir" if backend == "stogir" else "native")
    subprocess.run(["codesign", "--verify", "--strict", target], check=True)
    print(backend, "procedures", count, "rc helpers", helpers, "identity", identity)
    if backend == "inspect":
        lines = [line.split() for line in messages.splitlines() if line.startswith("PROC ")]
        assert int(count) == len(lines)
        print(collections.Counter(line[2] for line in lines))
        print(collections.Counter(op for line in lines for op in line[6:]))
    if not timed:
        return
    source = Path(args[-1])
    user, system = usage.ru_utime * 1000, usage.ru_stime * 1000
    reported = re.search(r"0 errors and 0 warnings found in (\d+(?:\.\d+)?)(ms|s) ", messages)
    compiler_ms = float(reported[1]) * (1000 if reported[2] == "s" else 1) if reported else None
    row = dict(mode="dev", example=source.stem, backend=backend, source=str(source.relative_to(packages)),
               source_lines=len(source.read_bytes().splitlines()), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
               wall_ms=round(elapsed / 1e6, 3), compiler_reported_ms=compiler_ms, user_ms=round(user, 3), system_ms=round(system, 3),
               cpu_ms=round(user + system, 3), max_rss_bytes=usage.ru_maxrss, load1=load1,
               output_bytes=target.stat().st_size, **sections(target), procedures=int(count),
               rc_helpers=int(helpers), procedure_identity=identity)
    target.with_suffix(".json").write_text(json.dumps(row, indent=2))
    print(backend, row["wall_ms"], "ms")
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--packages", type=Path)
    parser.add_argument("--diagnose", choices=("inspect", "stogir", "native"))
    args = parser.parse_args()
    work = args.work.resolve()
    packages = (args.packages or work / "roc-large/packages").resolve()
    if args.diagnose:
        build(work, packages, args.diagnose, False)
        return
    native, cir = [build(work, packages, engine, True) for engine in ("native", "stogir")]
    for key in ("source_sha256", "procedures", "rc_helpers", "procedure_identity"):
        assert native[key] == cir[key], key
    assert native["roc_text_sha256"] != cir["roc_text_sha256"]
    cir["dev_over_stogir"] = round(native["wall_ms"] / cir["wall_ms"], 6)
    native["dev_over_stogir"] = None
    with (work / "roc-dev/http-simple.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=native.keys())
        writer.writeheader()
        writer.writerows([native, cir])


if __name__ == "__main__":
    main()
