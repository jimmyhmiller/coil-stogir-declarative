#!/usr/bin/env python3
"""survey.py OLD NEW --suite DIR [--applications DIR --drivers DIR] : what a change of compiler does to some 250 C programs.

OLD and NEW are two C compilers, each run as `CC -O3 -w -g0 FLAGS -c FILE -o OBJECT`. DIR of --suite is the
`src` directory of llvm-test-suite; the applications are those of tools/suite.py. In turn:

  1. every program is compiled by both: the size of its code, the instructions that took, and whether the
     code is the same. Of one whose code is the same nothing more is asked;
  2. the others are run once by each, several at a time: whether they say the same, and the instructions;
  3. those whose instructions changed by more than --over (1%) are timed, one at a time on CPU --cpu, and
     so are --more others whose code changed, by how many cycles they took in 2 and as long as time lasts.
     OLD is timed twice in each round, and the difference between those two is what a change has to
     pass to be one.

It fails if a program is not built or run by NEW that is by OLD, says something else, or takes --slower
(5%) more cycles beyond that difference, or --longer (2%) more instructions. With --lock FILE the timing
holds that file's lock. Linux only: it counts with perf.
"""
import argparse
import concurrent.futures
import fcntl
import json
import math
import os
import pathlib
import subprocess
import sys
import time

import suite

if sys.platform != "linux":
    sys.exit("survey.py counts with perf, which only Linux has")

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("old")
ap.add_argument("new")
ap.add_argument("--suite", required=True, type=pathlib.Path)
ap.add_argument("--applications", type=pathlib.Path)
ap.add_argument("--drivers", type=pathlib.Path, help="benchmarks/programs of stogir-c")
ap.add_argument("--work", type=pathlib.Path, required=True, help="a new folder for what is made")
ap.add_argument("--level", default="-O3")
ap.add_argument("--jobs", type=int, default=int(os.environ.get("WORK_CORES", "4")))
ap.add_argument("--only", default="", help="programs with this in their names")
ap.add_argument("--over", type=float, default=1.0)
ap.add_argument("--more", type=int, default=20)
ap.add_argument("--slower", type=float, default=5.0)
ap.add_argument("--longer", type=float, default=2.0)
ap.add_argument("--rounds", type=int, default=3)
ap.add_argument("--again", type=int, default=7)
ap.add_argument("--minutes", type=float, default=8.0, help="for the timing")
ap.add_argument("--cpu", type=int, default=14)
ap.add_argument("--lock", type=pathlib.Path)
args = ap.parse_args()
if bool(args.applications) != bool(args.drivers):
    ap.error("--applications and --drivers go together")
if args.work.exists():
    ap.error(f"{args.work} is there already")
args.work.mkdir(parents=True)
SIDES = {"old": args.old, "new": args.new}
CPUS = os.sched_getaffinity(0)


def counted(command, where):
    """What `command` said wrong, if it failed, and the instructions it took."""
    p = subprocess.run(["perf", "stat", "-x", ",", "-e", "instructions:u", "-o", where, "--", *command],
                       capture_output=True, text=True, timeout=600)
    if p.returncode:
        return (p.stderr or p.stdout or f"exit {p.returncode}")[:200], 0
    return None, sum(int(l.split(",")[0]) for l in where.read_text().splitlines() if l[:1].isdigit())


def built(program):
    """By side: what went wrong, or the code's bytes, the instructions its compilation took and its code."""
    out = {}
    for side, cc in SIDES.items():
        d = args.work / "x" / program.name.replace("/", "__") / side
        d.mkdir(parents=True)
        objects, wrong, cost, size, code = [], None, 0, 0, []
        for i, source in enumerate(program.sources):
            o = d / f"{i}.o"
            wrong, took = counted([cc, args.level, "-w", "-g0", *program.flags, "-c", source, "-o", str(o)], d / "counts")
            if wrong:
                break
            cost += took
            objects.append(str(o))
            said = subprocess.run(["size", str(o)], capture_output=True, text=True, check=True).stdout.splitlines()[1]
            size += int(said.split()[0])
            code.append(o.read_bytes())
        if not wrong:
            p = subprocess.run(["cc", *objects, "-o", str(d / "prog"), "-lm"], capture_output=True, text=True)
            wrong = p.stderr[-200:] if p.returncode else None
        out[side] = {"wrong": wrong} if wrong else {"size": size, "cost": cost, "code": code}
    same = "code" in out["old"] and "code" in out["new"] and out["old"]["code"] == out["new"]["code"]
    for side in out.values():
        side.pop("code", None)
    return program, same, out


def ran(program, side, folder, seconds=120):
    exe = args.work / "x" / program.name.replace("/", "__") / side / "prog"
    return suite.run(program, exe, args.work / "run" / program.name.replace("/", "__") / folder, seconds)


def tried(program):
    return program, {side: ran(program, side, side) for side in SIDES}


def geometric(ratios):
    return math.exp(sum(map(math.log, ratios)) / len(ratios)) if ratios else 1.0


def per_cent(ratio):
    return f"{100 * (ratio - 1):+.2f}%"


began = time.time()
programs = suite.programs(args.suite)
if args.applications:
    (args.work / "made").mkdir()
    programs += suite.applications(args.applications, args.drivers, args.work / "made")
programs = [p for p in programs if args.only in p.name]
if not programs:
    sys.exit("survey: no programs")

faults, neither, unlike, sizes = [], [], [], {}
with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
    for program, same, out in pool.map(built, programs):
        old, new = out["old"].get("wrong"), out["new"].get("wrong")
        if old:
            neither.append(program.name)        # nothing to compare with
        elif new:
            faults.append(f"{program.name}: not built any more: {new}")
        else:
            sizes[program.name] = out
            if not same:
                unlike.append(program)
if not sizes:
    sys.exit("survey: no program was built by both")
print(f"{len(sizes)} programs built, {len(neither)} that OLD does not build left out; the code of {len(unlike)} changed [{time.time() - began:.0f}s]")
for what, name in (("size", "code size"), ("cost", "compile instructions")):
    total = sum(o["new"][what] for o in sizes.values()) / sum(o["old"][what] for o in sizes.values())
    each = geometric([o["new"][what] / o["old"][what] for o in sizes.values() if o["old"][what] and o["new"][what]])
    print(f"{name}: all together {per_cent(total)}, geometric mean {per_cent(each)}")
    for n, o in sizes.items():
        if n.startswith("app/"):
            print(f"  {n}: {per_cent(o['new'][what] / o['old'][what])}")
sys.stdout.flush()

runs, unrun, unsteady = {}, [], []
with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
    for program, out in pool.map(tried, unlike):
        old, new = out["old"], out["new"]
        if old is None:
            unrun.append(program.name)
            continue
        if new is None:
            faults.append(f"{program.name}: did not end any more, or in time")
            continue
        if (old.output, old.status) != (new.output, new.status):
            # One that says how long it took, or so, says another thing each time.
            again = ran(program, "old", "again")
            if again is not None and (again.output, again.status) == (old.output, old.status):
                faults.append(f"{program.name}: says something else")
                continue
            unsteady.append(program.name)
            continue
        runs[program.name] = (program, old, new)
print(f"{len(runs)} of them run [{time.time() - began:.0f}s]; without a run to compare: {', '.join(unrun) or 'none'}; "
      f"another output each time, so not compared: {', '.join(unsteady) or 'none'}")
ratio = {n: new.instructions / old.instructions for n, (_, old, new) in runs.items()}
print(f"instructions run, geometric mean of those: {per_cent(geometric(list(ratio.values())))}")
moved = sorted((n for n in ratio if abs(ratio[n] - 1) > args.over / 100), key=lambda n: -abs(ratio[n] - 1))
for n in sorted(moved, key=lambda n: -ratio[n]):
    print(f"  {n}: {per_cent(ratio[n])}")
rest = sorted((n for n in ratio if n not in moved), key=lambda n: -abs(runs[n][2].cycles / runs[n][1].cycles - 1))
sys.stdout.flush()

def timed(program, got, rounds):
    """Adds the cycles of so many more rounds of both to `got`; whether all of them ended."""
    for i in range(rounds):
        lock = open(args.lock, "a") if args.lock else None
        try:
            if lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
            os.sched_setaffinity(0, {args.cpu})
            for k in list(got)[i % 3:] + list(got)[:i % 3]:
                r = ran(program, "new" if k == "new" else "old", "timed-" + k)
                if r is None:
                    return False
                got[k].append(r.cycles)
        finally:
            os.sched_setaffinity(0, CPUS)
            if lock:
                lock.close()
    return True


def slower(t):
    """By how much NEW is slower than the better of OLD's two, and how far those are apart."""
    base = min(t["old"], t["again"])
    return t["new"] / base - 1, abs(t["old"] - t["again"]) / base


def too_slow(t):
    worse, noise = slower(t)
    return worse > noise + args.slower / 100


times, untimed, until = {}, [], time.time() + 60 * args.minutes
for n in moved + rest[:args.more]:
    if time.time() > until:
        untimed.append(n)
        continue
    program = runs[n][0]
    got = {"old": [], "new": [], "again": []}
    ended = timed(program, got, args.rounds)
    # A machine that is busy for a while can do this to a few rounds: what looks slower gets
    # --again more, once, and is judged by the least of all of them.
    if ended and too_slow({k: min(v) for k, v in got.items()}):
        ended = timed(program, got, args.again)
    if not ended:
        faults.append(f"{n}: did not end while it was timed")
        continue
    times[n] = {k: min(v) for k, v in got.items()}
print(f"cycles, the least of {args.rounds} [{time.time() - began:.0f}s]; OLD beside itself in brackets")
for n, t in sorted(times.items(), key=lambda x: -x[1]["new"] / x[1]["old"]):
    worse, noise = slower(t)
    if too_slow(t):
        faults.append(f"{n}: {100 * worse:.1f}% more cycles, where OLD differs from itself by {100 * noise:.1f}%")
    if abs(worse) > noise:
        print(f"  {n}: {t['old'] / 1e6:.1f}M -> {t['new'] / 1e6:.1f}M, {per_cent(t['new'] / t['old'])} ({per_cent(t['again'] / t['old'])})")
for n in ratio:
    if ratio[n] > 1 + args.longer / 100:
        faults.append(f"{n}: {per_cent(ratio[n])} instructions run")
if untimed:
    print(f"NOT TIMED, as the {args.minutes:g} minutes were over: {', '.join(untimed)}")
(args.work / "survey.json").write_text(json.dumps({"built": sizes, "times": times, "instructions": ratio, "faults": faults}))
for f in faults:
    print("FAIL", f)
print(f"survey: {'FAIL' if faults else 'PASS'} in {(time.time() - began) / 60:.1f} minutes")
sys.exit(1 if faults else 0)
