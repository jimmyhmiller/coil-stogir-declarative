#!/usr/bin/env python3
"""Find what the compiler decides badly, by deciding it the other way and timing the result.

    flip.py search STOGIR_CC [PROGRAM...]
        For each program, make each numbered choice of the compiler (`cfg.on?(N)`, listed in
        backend/cfg.pass) the other way. What gives other code is timed; the best are timed again
        with the code in eight places, beside a second build of the unchanged one; and of what is
        still better, the functions that make it so are named.

    flip.py compare OLD NEW [PROGRAM...]
        Every program that two compilers make different code of: whether it still says the same,
        and its cycles, over four places, beside a second build by OLD.

PROGRAM is any part of a name. A gain is only shown as one if it is more than twice what the
second build of the same code differs by. Programs marked "held" are not to be tuned for: they are
there to say whether what helps the others is general.
"""
import argparse
import collections
import concurrent.futures
import hashlib
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import suite

ROOT = Path(__file__).resolve().parents[1]
CHOICES = 64
NEAR = (0, 8, 24, 40)                          # bytes the code is moved along by
FAR = (0, 4, 8, 16, 24, 32, 40, 48)


def held(name):
    return hashlib.sha256(name.encode()).digest()[0] % 4 == 0


def label(program):
    return program.name + (" (held)" if held(program.name) else "")


def geomean(xs):
    return math.exp(sum(map(math.log, xs)) / len(xs))


def choice_names():
    """What backend/cfg.pass says of each choice: one or two to a line, some going on in the next."""
    said, last = {}, None
    for line in (ROOT / "backend/cfg.pass").read_text().splitlines():
        if not line.startswith("#   "):
            last = None
            continue
        for part in re.split(r"\s{2,}(?=\d+ )", line[1:]):
            m = re.match(r"\s*(\d+) (\S.*)", part)
            if m and int(m[1]) < CHOICES:
                last = int(m[1])
                said[last] = m[2].strip()
            elif last is not None:
                said[last] += " " + part.strip()
    return said


class Bench:
    """Builds and runs of one program, in a directory of its own."""

    def __init__(self, program, where, seconds):
        self.program, self.where, self.seconds = program, where, seconds
        where.mkdir(parents=True)

    def build(self, tag, compiler, pad=0, **tuning):
        """Whether it builds. A program says its own name, so each is made as `prog` and then moved."""
        place = self.where / tag
        place.mkdir()
        nops = self.where / f"pad{pad}.o"
        if pad and not nops.exists():
            text = ".text\n.p2align 2\n.globl _moved_along\n_moved_along:\n" + "nop\n" * (pad // 4 - 1) + "ret\n"
            subprocess.run(["cc", "-x", "assembler", "-c", "-", "-o", nops], input=text, text=True, check=True)
        p = self.program
        line = [compiler, "-O2", "-w", *([nops] if pad else []), *p.flags, *p.sources, "-o", place / "prog", "-lm"]
        env = {k: v for k, v in os.environ.items() if not k.startswith("DECLARATIVE_")}
        done = subprocess.run([str(x) for x in line], capture_output=True, cwd=place,
                              env={**env, **{f"DECLARATIVE_{k}": str(v) for k, v in tuning.items()}})
        return done.returncode == 0

    def code(self, tag):
        return hashlib.sha256((self.where / tag / "prog").read_bytes()).hexdigest()

    def run(self, tag):
        return suite.run(self.program, self.where / tag / "prog", self.where / "run", self.seconds)

    def least(self, tags, times):
        """The least cycles of each, running them in turn; None if one fails or says something else."""
        best, said = {}, None
        for _ in range(times):
            for tag in tags:
                r = self.run(tag)
                if r is None:
                    return None
                said = said or (r.status, r.output)
                if (r.status, r.output) != said:
                    raise Different(tag)
                if tag not in best or r.cycles < best[tag].cycles:
                    best[tag] = r
        return best

    def placed(self, builds, pads, times):
        """Cycles of each build, `(compiler, tuning)` by name, added up over places; and instructions."""
        for name, (compiler, tuning) in builds.items():
            for pad in pads:
                if not self.build(f"{name}-{pad}", compiler, pad, **tuning):
                    return None
        best = self.least([f"{name}-{pad}" for pad in pads for name in builds], times)
        for name in builds:
            for pad in pads:
                shutil.rmtree(self.where / f"{name}-{pad}")
        if best is None:
            return None
        return {name: (sum(best[f"{name}-{pad}"].cycles for pad in pads),
                       sum(best[f"{name}-{pad}"].instructions for pad in pads)) for name in builds}


class Different(Exception):
    pass


def timed(program, cycles, args):
    """Whether a run is long enough to time, and short enough. Applications are few, so they may be long."""
    return args.least <= cycles / 1e6 and (cycles / 1e6 <= args.most or program.name.startswith("app/"))


def off(bit):
    return {"OFF": (1 << bit) - (1 << 64 if bit == 63 else 0)}


def better(ratio, control):
    return ratio < 1 - max(0.01, 2 * abs(control - 1))


Found = collections.namedtuple("Found", "bit ratio control instructions functions")


def functions(exe):
    """The code of each function, without the addresses in it."""
    text = subprocess.run(["objdump", "-d", "--no-show-raw-insn", exe], capture_output=True, text=True, check=True).stdout
    found = {}
    for part in re.split(r"\n(?=[0-9a-f]+ <)", text):
        m = re.match(r"[0-9a-f]+ <_?(.*)>:\n", part)
        if m:
            found[m[1]] = re.sub(r"(?m)^\s*[0-9a-f]+:|0x[0-9a-f]{6,}|<.*?>", "", part[m.end():])
    return found


def blame(bench, compiler, bit, gain):
    """Which functions, with the choice made the other way in them alone, give a quarter of the gain or more."""
    was, now = (functions(bench.where / t / "prog") for t in ("as-is", f"off{bit}"))
    changed = sorted((f for f in now if now[f] != was.get(f)), key=lambda f: -len(now[f]))[:12]
    tags = ["as-is"]
    for i, f in enumerate(changed):
        if bench.build(f"only{i}", compiler, OFF_FOR=f, **off(bit)):
            tags.append(f"only{i}")
    best = bench.least(tags, 4)
    for t in tags[1:]:
        shutil.rmtree(bench.where / t)
    if best is None:
        return []
    share = {changed[int(t[4:])]: 1 - best[t].cycles / best["as-is"].cycles for t in tags[1:]}
    return [f for f in sorted(share, key=lambda f: -share[f]) if share[f] > max(0.005, (1 - gain) / 4)]


def search(bench, args):
    """The choices that are worth making the other way in one program."""
    compiler = args.compilers[0]
    if not bench.build("as-is", compiler):
        return "does not build"
    first = bench.least(["as-is"], 1)
    if first is None:
        return "takes too long, or its input is missing"
    if not timed(bench.program, first["as-is"].cycles, args):
        return f"runs for {first['as-is'].cycles / 1e6:.0f}M cycles"
    seen, tags = {bench.code("as-is")}, {}
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        built = list(pool.map(lambda bit: bench.build(f"off{bit}", compiler, **off(bit)), range(CHOICES)))
    for bit in range(CHOICES):
        tag = f"off{bit}"
        if not built[bit]:
            return f"does not build without choice {bit}"
        code = bench.code(tag)
        if code in seen:
            shutil.rmtree(bench.where / tag)
        else:
            seen.add(code)
            tags[bit] = tag
    ratio = {}
    for bit, tag in tags.items():
        best = bench.least([tag, "as-is"], 2)
        if best is None:
            continue
        ratio[bit] = best[tag].cycles / best["as-is"].cycles
    found = []
    for bit in sorted(ratio, key=ratio.get)[:3]:
        if ratio[bit] > 0.985:
            break
        sums = bench.placed({"as-is": (compiler, {}), "off": (compiler, off(bit)), "again": (compiler, {})}, FAR, 3)
        if sums is None:
            continue
        base = sums["as-is"]
        gain, control = sums["off"][0] / base[0], sums["again"][0] / base[0]
        if better(gain, control):
            found.append(Found(bit, gain, control, sums["off"][1] / base[1], blame(bench, compiler, bit, gain)))
    return len(tags), found


def compare(bench, args):
    old, new = args.compilers
    if not (bench.build("old", old) and bench.build("new", new)):
        return "does not build"
    if bench.code("old") == bench.code("new"):
        return "same code"
    first = bench.least(["old", "new"], 1)
    if first is None:
        return "takes too long, or its input is missing"
    if not timed(bench.program, first["old"].cycles, args):
        return "says the same, not timed"
    sums = bench.placed({"old": (old, {}), "new": (new, {}), "again": (old, {})}, NEAR, 3)
    if sums is None:
        return "takes too long"
    base = sums["old"]
    return sums["new"][0] / base[0], sums["again"][0] / base[0], sums["new"][1] / base[1]


def each(work, args):
    """`work` for every program asked for, some at once, until the time is up. Applications go first."""
    end = time.time() + args.seconds

    def one(program):
        if time.time() > end:
            return program, "not reached"
        where = Path(scratch) / program.name.replace("/", "_")
        try:
            return program, work(Bench(program, where, args.timeout), args)
        except Different as e:
            return program, f"DIFFERENT: {e} does not say what the first did"
        finally:
            shutil.rmtree(where, ignore_errors=True)

    with tempfile.TemporaryDirectory(prefix="flip-") as scratch, concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        known = suite.applications(args.applications, args.drivers, Path(scratch)) if args.applications.is_dir() else []
        if not known:
            print(f"no applications in {args.applications}: only the suite", flush=True)
        chosen = [p for p in known + suite.programs(args.suite) if not args.programs or any(x in p.name for x in args.programs)]
        if not chosen:
            sys.exit("no such program")
        yield from pool.map(one, chosen)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=("search", "compare"))
    p.add_argument("compilers", nargs="+", metavar="STOGIR_CC")
    p.add_argument("--programs", nargs="+", default=[], help="only those with one of these in their name")
    p.add_argument("--suite", type=Path, default=ROOT / "out/suite/src", help="the llvm-test-suite")
    p.add_argument("--applications", type=Path, default=ROOT / "out/catalogue/progs",
                   help="the sources of SQLite, Lua, QuickJS, zlib, bzip2 and CoreMark, a directory each")
    p.add_argument("--drivers", type=Path, default=ROOT.parent / "stogir-c/benchmarks/programs", help="what Lua, QuickJS and zlib are given to do")
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--seconds", type=int, default=600, help="begin no other program after this long")
    p.add_argument("--timeout", type=int, default=30, help="the longest a run may take")
    p.add_argument("--least", type=float, default=40, help="millions of cycles a program must run for to be timed")
    p.add_argument("--most", type=float, default=1500, help="and may, if it is not an application")
    args = p.parse_args()
    if len(args.compilers) != (1 if args.what == "search" else 2):
        p.error("search takes one compiler, compare two")
    args.compilers = [str(Path(c).resolve()) for c in args.compilers]
    args.suite = args.suite.resolve()

    left, wrong = collections.Counter(), 0
    if args.what == "search":
        names, wins = choice_names(), collections.defaultdict(list)
        for program, result in each(search, args):
            if isinstance(result, str):
                left[re.sub(r"\d+M", "too few or too many", result) if "cycles" in result else result] += 1
                wrong += result.startswith("DIFFERENT")
                if result.startswith("DIFFERENT"):
                    print(f"{label(program)}: {result}", flush=True)
                continue
            tried, found = result
            print(f"{label(program)}: {tried} other codes, {len(found)} better", flush=True)
            for f in found:
                wins[f.bit].append((program, f))
                print(f"    without {f.bit:2}  cycles x{f.ratio:.3f}  same code x{f.control:.3f}  instructions x{f.instructions:.3f}"
                      f"  in {', '.join(f.functions) or 'no one function'}", flush=True)
        for bit, there in sorted(wins.items(), key=lambda w: -len(w[1])):
            print(f"choice {bit} ({names.get(bit, 'not described')}): {len(there)} programs, x{geomean([f.ratio for _, f in there]):.3f}")
    else:
        done = []
        for program, result in each(compare, args):
            if isinstance(result, str):
                left[result] += 1
                wrong += result.startswith("DIFFERENT")
                if result.startswith("DIFFERENT"):
                    print(f"{label(program)}: {result}", flush=True)
                continue
            done.append((program, *result))
            ratio, control, instructions = result
            sure = better(ratio, control) or better(1 / ratio, control)
            print(f"{label(program):56} cycles x{ratio:.3f}  same code x{control:.3f}  instructions x{instructions:.3f}{'  *' if sure else ''}", flush=True)
        for kind, those in (("tuned for", [t for t in done if not held(t[0].name)]), ("held", [t for t in done if held(t[0].name)])):
            if those:
                print(f"{kind}: {len(those)} programs, cycles x{geomean([t[1] for t in those]):.4f}, "
                      f"same code x{geomean([t[2] for t in those]):.4f}, instructions x{geomean([t[3] for t in those]):.4f}")
    print("; ".join(f"{n} {why}" for why, n in left.most_common()))
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
