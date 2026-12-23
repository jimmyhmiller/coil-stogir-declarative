#!/usr/bin/env python3
"""How large the code of real programs is, and which of the compiler's choices make it so.

    size.py compare NAME=COMPILER,FLAG,FLAG... ...
        The bytes of code and of constants each build makes of each program. The first is what the
        others are measured against. `@SMALL=8` among the flags sets DECLARATIVE_SMALL for that build.

    size.py choices COMPILER [--level=-Os]
        For each numbered choice (`cfg.on?(N)`, listed in backend/cfg.pass), how much smaller or
        larger the code is without it.

    size.py functions NAME=COMPILER,FLAG... NAME=COMPILER,FLAG... [--programs sqlite]
        The functions whose size two builds differ most in.

    size.py run NAME=COMPILER,FLAG... ...
        Whether each build of each program says what the first does, and the cycles and instructions
        it takes. The first is run as two programs: what those differ by is what a difference has to
        be more than.

All but `run` compile and never link, so a busy machine changes nothing. Programs are those of
tools/suite.py; `--applications` is a directory made by benchmarks/programs/fetch.py of stogir-c.
"""
import argparse
import collections
import concurrent.futures
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import flip
import suite


def sections(obj):
    """Bytes of code, and of what is never written, in an object of this machine's format."""
    code = constant = 0
    if sys.platform == "darwin":
        for name, size in re.findall(r"Section \((__\w+, __\w+)\): (\d+)", subprocess.run(
                ["size", "-m", obj], capture_output=True, text=True, check=True).stdout):
            if name == "__TEXT, __text":
                code += int(size)
            elif name.startswith("__TEXT") or name == "__DATA, __const":
                constant += int(size)
    else:
        for name, size in re.findall(r"^(\.\S+)\s+(\d+)", subprocess.run(
                ["size", "-A", obj], capture_output=True, text=True, check=True).stdout, re.M):
            if name.startswith(".text"):
                code += int(size)
            elif name.startswith((".rodata", ".data.rel.ro", ".eh_frame")):
                constant += int(size)
    return code, constant


def functions(obj):
    """Bytes from each function's start to the next one's."""
    listed = subprocess.run(["nm", "-n", obj], capture_output=True, text=True, check=True).stdout
    starts = [(int(a, 16), n) for a, n in re.findall(r"^([0-9a-f]+) [tT] (\S+)$", listed, re.M) if not n.startswith(("ltmp", "l_"))]
    end = sections(obj)[0]
    return {n: b - a for (a, n), (b, _) in zip(starts, starts[1:] + [(end, "")])}


class Corpus:
    def __init__(self, args, work):
        self.work, self.jobs, self.count = work, args.jobs, 0
        found = suite.applications(args.applications.resolve(), args.drivers.resolve(), work)
        # The two of bzip2 are one program run two ways.
        self.programs = [p for p in found if p.name != "app/bzip2-decompress" and
                         (not args.programs or any(x in p.name for x in args.programs))]

    def compile(self, build, program, source):
        compiler, flags, tuning = build
        self.count += 1
        obj = self.work / f"{self.count}-{Path(source).stem}.o"
        env = {k: v for k, v in os.environ.items() if not k.startswith("DECLARATIVE_")}
        env.update({"DECLARATIVE_THREADS": "1", **{f"DECLARATIVE_{k}": str(v) for k, v in tuning.items()}})
        done = subprocess.run([compiler, *flags, "-w", *program.flags, "-c", source, "-o", obj],
                              capture_output=True, text=True, env=env, cwd=self.work)
        if done.returncode:
            sys.exit(f"{compiler} {' '.join(flags)} {tuning}: {source} did not compile\n{done.stderr[-2000:]}")
        return obj

    def measure(self, builds, of):
        """`of` each object, by build and program: a list, one for each source."""
        # The longest first, so that the last to finish is not one of them.
        asked = sorted(((Path(s).stat().st_size, b, p.name, s) for b in builds for p in self.programs for s in p.sources),
                       key=lambda x: -x[0])
        by_name = {p.name: p for p in self.programs}

        def one(ask):
            _, b, p, s = ask
            obj = self.compile(builds[b], by_name[p], s)
            result = of(obj)
            obj.unlink()
            return b, p, result

        out = collections.defaultdict(list)
        with concurrent.futures.ThreadPoolExecutor(self.jobs) as pool:
            for b, p, result in pool.map(one, asked):
                out[b, p].append(result)
        return out

    def totals(self, builds):
        sizes = self.measure(builds, sections)
        return {k: (sum(c for c, _ in v), sum(d for _, d in v)) for k, v in sizes.items()}


def build_named(text):
    name, _, line = text.partition("=")
    compiler, *rest = line.split(",")
    tuning = dict(x[1:].split("=", 1) for x in rest if x.startswith("@"))
    return name, (compiler, [x for x in rest if not x.startswith("@")], tuning)


def compare(corpus, args):
    builds = dict(map(build_named, args.what))
    sizes = corpus.totals(builds)
    first, *others = builds
    print(f"{'code bytes':16}" + "".join(f"{b:>18}" for b in builds))
    for p in corpus.programs:
        base = sizes[first, p.name][0]
        print(f"{p.name:16}{base:18}" + "".join(f"{sizes[b, p.name][0]:10} {sizes[b, p.name][0] / base:6.3f}x" for b in others))
    for at, what in enumerate(("code", "constants")):
        ratios = [flip.geomean([max(1, sizes[b, p.name][at]) / max(1, sizes[first, p.name][at]) for p in corpus.programs]) for b in others]
        print(f"{what + ' geomean':16}{'':18}" + "".join(f"{r:17.3f}x" for r in ratios))


def choices(corpus, args):
    said = flip.choice_names()
    compiler, = args.what
    builds = {"all": (compiler, [args.level], {})}
    builds.update({bit: (compiler, [args.level], flip.off(bit)) for bit in range(flip.CHOICES)})
    sizes = corpus.totals(builds)
    print(f"Code without each choice at {args.level}, against all of them: below 1 is smaller")
    rows = []
    for bit in range(flip.CHOICES):
        ratios = [sizes[bit, p.name][0] / sizes["all", p.name][0] for p in corpus.programs]
        rows.append((flip.geomean(ratios), bit, ratios))
    print(f"{'':10}" + "".join(f"{p.name[4:12]:>9}" for p in corpus.programs))
    for mean, bit, ratios in sorted(rows):
        if any(r != 1 for r in ratios):
            print(f"{bit:3} {mean:.4f}" + "".join(f"{r:9.4f}" for r in ratios) + f"  {said.get(bit, '')[:70]}")


def by_function(corpus, args):
    builds = dict(map(build_named, args.what))
    if len(builds) != 2:
        sys.exit("functions takes two builds")
    found = corpus.measure(builds, functions)
    a, b = builds
    rows = []
    for p in corpus.programs:
        for x, y in zip(found[a, p.name], found[b, p.name]):
            rows += [(y.get(n, 0) - x.get(n, 0), x.get(n, 0), y.get(n, 0), p.name, n) for n in x.keys() | y.keys()]
    rows.sort(key=lambda r: -abs(r[0]))
    print(f"{'':>8}{a:>10}{b:>10}")
    for d, x, y, p, n in rows[:args.show]:
        print(f"{d:+8}{x:10}{y:10}  {p} {n}")


def run_all(corpus, args):
    builds = dict(map(build_named, args.what))
    first = next(iter(builds))
    builds = {first: builds[first], "again": builds[first], **builds}
    programs = suite.applications(args.applications.resolve(), args.drivers.resolve(), corpus.work)
    programs = [p for p in programs if not args.programs or any(x in p.name for x in args.programs)]

    def link(ask):
        p, b = ask
        compiler, flags, tuning = builds[b]
        place = corpus.work / "run" / p.name.replace("/", "-") / b
        place.mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("DECLARATIVE_")}
        env.update({f"DECLARATIVE_{k}": str(v) for k, v in tuning.items()})
        done = subprocess.run([str(x) for x in (compiler, *flags, "-w", *p.flags, *p.sources, "-o", place / "prog", "-lm")],
                              capture_output=True, text=True, env=env, cwd=place)
        if done.returncode:
            sys.exit(f"{b}: {p.name} did not build\n{done.stderr[-2000:]}")
        return p.name, b, place / "prog"

    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        made = {(p, b): exe for p, b, exe in pool.map(link, [(p, b) for p in programs for b in builds])}

    def rounds(p):
        best, said, wrong = {}, None, set()
        for _ in range(args.rounds):
            for b in builds:
                r = suite.run(p, made[p.name, b], made[p.name, b].parent.parent / "scratch", 60)
                if r is None:
                    sys.exit(f"{b}: {p.name} took too long, or its input is missing")
                said = said or (r.status, r.output)
                if (r.status, r.output) != said:
                    wrong.add(b)
                best[b] = min(best.get(b, r), r, key=lambda x: x.cycles)
        return p, best, wrong

    # A few at a time, so that each has a fast core.
    with concurrent.futures.ThreadPoolExecutor(min(args.jobs, 3)) as pool:
        found = list(pool.map(rounds, programs))
    others = [b for b in builds if b != first]
    print(f"{'cycles':22}{first + ', M':>14}" + "".join(f"{b:>12}" for b in others))
    for p, best, wrong in found:
        print(f"{p.name:22}{best[first].cycles / 1e6:14.0f}" + "".join(
            f"{'WRONG' if b in wrong else format(best[b].cycles / best[first].cycles, '.3f') + 'x':>12}" for b in others))
    for what in ("cycles", "instructions"):
        print(f"{what + ' geomean':36}" + "".join(
            f"{flip.geomean([getattr(best[b], what) / getattr(best[first], what) for _, best, _ in found]):11.3f}x" for b in others))
    if any(wrong for _, _, wrong in found):
        sys.exit("some program does not say what the first build of it does")


def main():
    here = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("do", choices=("compare", "choices", "functions", "run"))
    parser.add_argument("what", nargs="+")
    parser.add_argument("--applications", type=Path, required=True)
    parser.add_argument("--drivers", type=Path, default=here.parent / "stogir-c/benchmarks/programs")
    parser.add_argument("--programs", nargs="*", help="only programs with one of these in their names")
    parser.add_argument("--level", default="-Os")
    parser.add_argument("--show", type=int, default=40)
    parser.add_argument("--rounds", type=int, default=3, help="how often `run` runs each")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        corpus = Corpus(args, Path(work))
        {"compare": compare, "choices": choices, "functions": by_function, "run": run_all}[args.do](corpus, args)


if __name__ == "__main__":
    main()
