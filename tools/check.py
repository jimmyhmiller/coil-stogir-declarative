#!/usr/bin/env python3
"""The native backend's own tests (tests/). Coil runs the same as
scripts/tests/native-backend.py, over its src/native-backend.

    tools/check.py <coil> [--count N] [--clients] [--outputs] [--cross-ports] [--embedded] [--riscv64] [--csmith CC] [--jobs N]
    tools/check.py <coil> --clients-only
    tools/check.py <coil> ... --part NAME
    tools/check.py --parts

With --outputs, also run the module writers' ABI, cross-target,
WebAssembly execution and interpreter comparisons (tools/outputs.py).
With --riscv64, also run RISC-V code under QEMU (tools/riscv64.py).
With --csmith CC, also compare 300 random C programs compiled by CC, a stogir-cc built with
this backend, with clang's (tools/csmith.py); csmith has to be on PATH, or named by CSMITH.
With --jobs N, N tests are built at once, and N parts of a fuzzer or N pieces of tools/outputs.py run; what is
checked is the same.
With --part NAME, run only the checks of one part, of those that the other options ask for; --parts
lists the parts as JSON. CI gives each a machine of its own. Every check is in one part (PARTS).

On the host's machine (macOS on AArch64, Linux on x86-64), each test built by
COIL and run:

  - the split: the backend holds no Coil outside lang/ (the languages), rt/
    (the runtime their output stands on), adapter/ (from the compiler's CIR)
    and tests/, so that everything else is written in the languages;
  - each-rule-once: no rule is another over again, and none is for what one before it takes
    (tools/rules.py finds both);
  - machines: the backends of all the machines (targets/all.machines) compile, not only
    the host's, which is all that the tests are built of: what the passes they share say
    is there on each;
  - rules: every rewrite rule and every fact, checked against the meanings of
    the nodes;
  - overflows: whether sums, differences and products fit, at every width, against
    the same asked another way;
  - fitting: what is said of a sum or product, that it fits so many bits, tried as the
    program runs, at each place in the plan where that can be asked;
  - wraps: loops with a loop inside that reads at a place that comes round, by a mask, a
    remainder or a narrower number, done several outer rounds at once and one at a time;
  - places: such loops made at random of widenings, sums, products and shifts, with counters of
    8 to 64 bits that begin and end where those come round;
  - counted: how many rounds such a loop inside goes, by a pointer that has a step of its own, against
    code of the compiler straight from CIR too;
  - leaving: a function that ends by jumping to another, with vectors, doubles, floats and words on the stack;
  - stacked: what a call puts on the stack: records copied there, words from there in another order, under
    room reserved as the function runs, by a tail call, past what an instruction reaches, and in a ring;
  - toy: the languages' independent calculator and storage/analysis clients,
    under LLVM O1 and native O0;
  - link: an object written by the backend and linked in memory, then linked
    by the system linker into a C program, twice (the second with LINK_BASE=1);
  - translate: CIR made nodes by a `.translate` into backend/nodes.ir, each
    node in the order and with the inputs its rules say; and what such a
    translation cannot say, refused with a located error;
  - nodes: a node set whose block parameter is not the first node declared,
    refused with a located error;
  - machine: an `.abi`, `.layout` or `.isa` that leaves out where a result is
    written, whose definitions an image goes by, what a name begins with or what
    is between functions, refused with a located error;
  - simulator: the cost models (targets/a64/m2.uarch, targets/x64/zen5.uarch) have
    a cost for every instruction that the simulator reads, without which it does
    not compile; and every instruction of a64.isa and x64.isa is read as what it
    was written as;
  - variadic, results, passing: calls, several results, arguments;
  - cir-text: both LangKit syntaxes, round trips, diagnostics, execution and
    an operation added only to cir.ops;
  - cir-interp, direct: CIR's reference interpreter (made from cir.ops), and
    hand-built functions compiled straight from CIR;
  - trace-machines: one process that compiles for every machine, and what its trace says of each,
  - block-args: repeated destinations, parallel moves, SSA and edits,
    interpreted and compiled directly and through O2 and O3;
  - dominance: all four-block control-flow graphs with no edges into
    entry, checked by removing each possible dominator in turn;
  - optimized: hand-built functions through the optimizer (level 2), run
    with and without bounds checks. On AArch64 check the generated instructions.
  - memory: ordering across barriers and temporary records selected by a branch;
  - pressure: test overlapping integer, floating-point and matrix operations
    with register limits and check that both targets benefit from retries;
  - scheduled-notes: variable ranges must follow the reordered stores,
    and adding them must leave the machine code unchanged;
  - located: where variables are said to be while a call is on, in loops and after
    paths that meet, alone and in a module, which must leave the code unchanged;
  - retold: a value that is gone, told by the one it was made of: the steps of every
    operation against what it gives;
  - narrow: values of 8 and 16 bits compared with constants, every comparison,
    as a value, a choice and a branch;
  - shift-counts: shifts by constants as large as there are, which count modulo the width;
  - baseline: bits counted and numbers rounded on an x86-64 without LZCNT,
    TZCNT, POPCNT and SSE4.1; bits counted and turned round on any, with others above them;
  - endings: what small code may not share: instructions with a branch that goes
    elsewhere, and calls whose exceptions are handled otherwise;
  - merged: records made parts of a longer one, partly over each other, in units
    told of memmove, of memcpy alone and of no routine;
  - scale: quadruple the number of incoming branches or copies of one local
    and check how many more instructions compilation takes;
  - guard: a frame's guard word lies between its objects and the saved registers, so that writing past
    the end of an array reaches the guard first;
  - far: a function longer than its branches reach, from both compiles, and a
    call further than a call reaches;
  - loaded: images put in memory: sharing pages, beside code that runs, given
    back, in a forked process;
  - maps: random programs over objects that a collector moves at every call of the
    runtime, at both levels, against the interpreter; every reference in every frame
    is found by its map, and what calls show is where the map says (jit/);
  - rounds: random loops with a budget of rounds between polls and their tests made once
    before them, left there or not, against the same loops with neither (jit/rounds.coil);
  - early: what those tests' pass reads before a loop, where no round may come to it: words
    that are not there then, and an object that a call moves;
  - whole-products: sums and stores of products twice as wide as what is multiplied, from
    vectors, at both levels;
  - vector-lanes: shifts, bit operations, casts and interleaved transfers, including AVX2
    on hosts with it, against the scalar loop and selected instruction encodings.
  - tiers, tiers-crew: what the tiers (jit/tier.coil) promise a client: letting go, giving up,
    naming, several threads and forks, each in a process that may not hang
  - dynamic: random programs in a small dynamic language, interpreted and compiled in
    tiers (jit/tier.coil) with a collector that moves objects, which must agree;
  - review-two: a process with two sets of tiers forks, and both go on in both;
  - sharing: which nodes value numbering shares does not depend on how operations
    are numbered in backend/nodes.ir;
  - kept: the store for data that outlives code (rt/kept.coil);
  - cir-fuzz: COUNT random CIR functions, loops entered past their heads among
    them, compiled straight from CIR and by the optimizer, against that
    interpreter; that there is nothing in CIR they are not made of; and that what is said
    to fit so many bits does, at each place in the plan where that can be tried;
  - inline-asm: assembly in functions (adapter/inline-asm.coil), run at each level, with more
    values live across it than there are registers;
  - assembler: every instruction of every machine's .asm file, as LLVM's assembler has it;
  - fuzz: COUNT random graphs, in chunks under a
    time limit so that code that never returns fails, a failing chunk run again
    a seed at a time to name the seeds; every transformation must have fired,
    and every value live between blocks must have a home of its own there.
"""

from __future__ import annotations

import argparse
import atexit
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

SOURCES = Path(__file__).resolve().parents[1]
# The environment variables a project's configuration lives in (coil's
# scripts/compiler/project_config.py): a test starts from none of them.
PROJECT_VARIABLES = (
    "COIL_NAMESPACE_ROOTS", "COIL_NAMESPACE_EXCLUDES", "COIL_READERS", "COIL_MODULE_MAP",
    "COIL_MANIFEST_PROVIDERS", "COIL_MANIFEST_PATH", "COIL_PACKAGE_NAME", "COIL_UNITS",
    "COIL_WORKSPACE_PACKAGES", "COIL_STDLIB", "COIL_STDLIB_PROFILE", "COIL_PRELUDE",
    "COIL_CORE_PROVIDERS", "COIL_META_JIT", "COIL_PROJECT_CHILD",
)
CHUNK = 250
SINGLES = ["soft", "rules", "arm-words", "thumb-words", "overflows", "fitting", "policy", "toy", "translate", "variadic", "results", "passing", "updates", "cir-interp", "dominance", "direct", "block-args", "trace-machines", "optimized", "sharing", "kept", "loaded", "maps", "rounds", "wraps", "places", "counted", "leaving", "stacked", "dynamic", "tiers", "tiers-crew", "memory", "products", "whole-products", "vector-lanes", "choices", "pressure", "scheduled-notes", "located", "retold", "narrow", "shift-counts", "baseline", "far", "scale", "endings", "merged", "early", "review-two", "guard", "inline-asm", "in-place"]

# Those of them that are built as one program, tests/together.coil, which does as the name it is run by
# says: each has the whole optimizer in it, and to build that is most of what they take.
TOGETHER = ["fitting", "variadic", "results", "passing", "updates", "block-args", "memory", "baseline",
    "guard", "link", "inline-asm", "maps", "rounds", "wraps", "places", "counted", "leaving", "stacked",
    "dynamic", "tiers", "tiers-crew", "early", "review-two", "products", "whole-products", "vector-lanes", "pressure",
    "scheduled-notes", "located", "narrow", "shift-counts", "far", "scale", "endings", "merged", "in-place"]

# The parts of the checks that can run on machines of their own (--part), of about the same length.
# Each check is in one of them, by the name it is begun with in main; one in none stops every run.
PARTS = {
    "clients": ["split", "whole", "each-rule-once", "library-boundary", "column-sets", "translate-boundary", "nodes-boundary",
        "machine-boundary", "stack-rules", "simulator", "machines", "cir-text"],
    "code": ["soft", "rules", "baseline", "arm-words", "thumb-words", "overflows", "fitting", "policy", "toy", "translate", "variadic",
        "results", "passing", "updates", "cir-interp", "dominance", "direct", "block-args",
        "trace-machines", "optimized", "sharing", "kept", "loaded", "memory", "choices", "guard", "link", "inline-asm", "in-place", "assembler"],
    "loops": ["maps", "rounds", "wraps", "places", "counted", "leaving", "stacked", "dynamic", "tiers",
        "tiers-crew", "early", "review-two"],
    "fuzz": ["products", "whole-products", "vector-lanes", "pressure", "scheduled-notes", "located", "retold", "narrow", "shift-counts",
        "far", "scale", "endings", "merged", "cir-fuzz", "fuzz", "riscv64", "csmith"],
    "outputs": ["outputs"],
}
# What only the machine it runs on can answer: its own code, run, as C passes arguments there, by a compiler
# that writes code while other threads run it; its linker; its object files. With --own these are run and no
# others, on a Mac, of which there are few: Linux has the rest.
OWN = {"variadic", "passing", "direct", "optimized", "inline-asm", "tiers-crew", "far", "link", "cir-fuzz", "outputs"}


# What building one test may take at most: a machine of CI has 16 for two of them, and one that runs out is shut
# down without a word of what it did. A test with --debug-checks is built with -O0: the checks are the same, and
# with -O1 the optimizer takes more than twice the memory, 10 for the largest, and longer than the test then saves.
BUILD_GIGABYTES = 9


def fail(message: str) -> None:
    raise SystemExit(f"native-backend: FAIL — {message}")


class Checks:
    """The checks of this run: all, or those of one part. Says when each begins and what it took."""

    def __init__(self, part: str | None, own: bool) -> None:
        self.own = own
        self.known = [name for names in PARTS.values() for name in names]
        self.part, self.asked, self.ran, self.running, self.since = part, set(), 0, "", 0.0
        if twice := {name for name in self.known if self.known.count(name) > 1}:
            fail(f"in more than one of the PARTS: {' '.join(sorted(twice))}")
        if unknown := OWN.difference(self.known):
            fail(f"in OWN and in none of the PARTS: {' '.join(sorted(unknown))}")
        for name in SINGLES:
            self.wants(name)

    def wants(self, name: str) -> bool:
        if name not in self.known:
            fail(f"the check {name} is in none of the PARTS, so no machine would run it")
        return (self.part is None or name in PARTS[self.part]) and (name in OWN or not self.own)

    def begin(self, name: str, given: bool = True) -> bool:
        """Whether to run this check now; GIVEN says whether the options ask for it."""
        self.end()
        if name in self.asked:
            fail(f"two checks are named {name}")
        self.asked.add(name)
        if not self.wants(name) or not given:
            return False
        self.ran, self.running, self.since = self.ran + 1, name, time.monotonic()
        print(f"     {name}: begun")
        return True

    def end(self) -> None:
        if self.running:
            print(f"     {self.running}: {time.monotonic() - self.since:.1f} s")
        self.running = ""

    def finish(self) -> None:
        self.end()
        if gone := [name for name in self.known if name not in self.asked]:
            fail(f"in PARTS, and there is no such check: {' '.join(gone)}")
        if not self.ran:
            fail(f"the options given ask for none of the checks in the part {self.part}")


def check_block_arguments(exe: Path, output: str, work: Path) -> None:
    # The same two values in opposite orders on distinct arms. Ignore
    # numbering and the dump's inline constant annotations.
    text = re.sub(r"\[CONST [^\]]+\]", "", output)
    if not re.search(r"CONDBR %v\d+, b1\((%v\d+), (%v\d+)\), b1\(\2, \1\)\n"
                     r"b1\(%v\d+: i64, %v\d+: i64\):", text):
        fail(f"the CIR dump lost a branch argument or a typed parameter:\n{output}")
    for case, expected in (
        ("missing", "wrong number of block arguments"),
        ("extra", "wrong number of block arguments"),
        ("type", "block argument type mismatch"),
        ("value", "invalid block argument"),
        ("entry", "cannot branch to the function entry block"),
        ("after-term", "edge must belong to the final terminator"),
        ("second-term", "edge must belong to the final terminator"),
        ("index", "invalid successor index"),
        ("target", "invalid branch target"),
        ("sealed", "cannot add an edge to a sealed block"),
        ("sealed-args", "cannot change arguments of a sealed block"),
        ("late", "declare block parameters before reading variables"),
        ("param-input", "a block parameter only has an owner"),
        *((f"ssa-{name}", "does not dominate this use") for name in
          ("operand", "parameter", "edge", "inferred", "explicit", "order", "retired",
           "unreachable", "unplaced", "call-result")),
    ):
        result = subprocess.run([exe, case], cwd=work, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, timeout=10)
        if result.returncode == 0 or expected not in result.stdout:
            fail(f"invalid block argument case {case}: expected {expected!r}, got:\n{result.stdout}")


def check_split() -> None:
    # explorer/ is an application beside the backend, not a part of it, and examples/ are programs it compiles.
    allowed = {"lang", "rt", "adapter", "jit", "tests", "explorer", "examples"}
    # Worktrees, dependency checkouts and generated projects can each
    # contain their own complete source tree. Check this package only.
    skip = {".git", ".coil", ".worktrees", "out"}
    stray = []
    for root, dirs, files in os.walk(SOURCES):
        if Path(root) == SOURCES:
            dirs[:] = [d for d in dirs if d not in allowed and d not in skip]
        stray.extend((Path(root) / name).relative_to(SOURCES) for name in files if name.endswith(".coil"))
    if stray:
        fail("the backend holds Coil that should be written in a language: "
             + " ".join(str(p) for p in stray))
    for source in (SOURCES / "native").glob("*.pass"):
        declarations = [line.strip() for line in source.read_text().splitlines()
                        if line.strip() and not line.lstrip().startswith("#")]
        if not declarations or not (declarations[0] == "library declarative" or declarations[0].startswith("part declarative ")):
            fail(f"native infrastructure must use the strict declarative language: {source.name}")
    print("ok   the split: no Coil outside lang/, rt/, adapter/, jit/ and tests/")


def check_whole(coil: str, work: Path) -> None:
    # Every file of the project as a module, those too that no program here has.
    whole = subprocess.run([coil, "check"], cwd=SOURCES, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if whole.returncode:
        fail(f"`coil check` without a file failed:\n{whole.stdout[-3000:]}")
    print("ok   whole: every file of the project checks as a module")


def check_library_boundary(coil: str, work: Path) -> None:
    # A sibling module can mask a missing import in a whole-backend build.
    for source in ("lang/pass.coil", "rt/graph.coil"):
        standalone = subprocess.run([coil, "check", source], cwd=SOURCES,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if standalone.returncode:
            fail(f"{source} did not check on its own:\n{standalone.stdout[-3000:]}")
    # The compiler can load the Mach hook and the portable thread API in
    # one unit even on Linux. Check their C declarations without linking Mach.
    result = subprocess.run([coil, "check", "profiler-abi.coil"], cwd=SOURCES / "tests",
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode:
        fail(f"the profiler conflicts with the thread API:\n{result.stdout[-3000:]}")
    print("ok   profiler and thread API have compatible C declarations")
    boundary = work / "boundary"
    boundary.mkdir()
    (boundary / "Coil.toml").write_text(
        '[package]\nname = "declarative-boundary"\n'
        f'source-roots = [".", {json.dumps(str(SOURCES / "lang"))}]\n'
        '[readers]\n".pass" = "lang.readers/reader"\n'
        '[modules]\n"boundary.value" = "value.pass"\n')
    driver = boundary / "check.coil"
    driver.write_text('(module boundary.check)\n(import "boundary.value" :as value)\n')
    cases = [
        ('library declarative\nfn value() -> u32 = typed[u32](7);\n', None),
        ('library declarative\nfn value() -> u32 { typed[u32](7); }\n', "function equations, not statement bodies"),
        ('library declarative\nrewrite value!() -> u32 { create value = do { typed[u32](7); }; result = value; }\n',
         "procedural control and assignment are not allowed"),
        ('library declarative\ngraph Flow(f: ref[State]) in flow {\n'
         '  blocks = 1; entry = 0; points = 1; successor-count = 0; successor = 0;\n'
         '  predecessors { from i in range(0, 0); yield = i; }\n}\n',
         "graph positions require points, begin and end together"),
    ]
    index_source = ('library declarative\nrecord Cell { value: u64; }\n'
                    'record Table { chunks: list[list[Cell]] capacity CAPACITY; count: i64; }\n'
                    'stable-index append!(table: ref[Table], cell: Cell) {\n'
                    ' chunks = chunks; count = count; shift = typed[i64](SHIFT); lookup = at; length = size; }\n')
    for capacity, shift in [("0", "1"), ("1", "32"), ("1", "0 - 1"), ("2", "31")]:
        cases.append((index_source.replace("CAPACITY", capacity).replace("SHIFT", shift),
                      "invalid stable-index capacity or chunk shift"))
    cases.extend([
        ('library declarative\nfollow value(n: u32) -> u32 { start = n; start = n; view = node; stop = true; next = node; result = node; }\n',
         "duplicate property: start"),
        ('library declarative\nfollow value(n: u32) -> u32 { start = n; view = node; stop = true; next = node; }\n',
         "missing required property: result"),
        ('library declarative\nfollow value(n: u32) -> u32 { start = n; view = node; stop = true; next = node; result = node; typo = n; }\n',
         "unknown property: typo"),
    ])
    for source, diagnostic in cases:
        (boundary / "value.pass").write_text(source)
        result = subprocess.run([coil, "check", str(driver)], cwd=boundary,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if diagnostic is None:
            if result.returncode != 0:
                fail(f"a declarative equation was rejected:\n{result.stdout[-3000:]}")
        elif result.returncode == 0 or diagnostic not in result.stdout:
            fail(f"the declarative boundary did not produce the expected rejection:\n{result.stdout[-3000:]}")
    print("ok   declarative boundary: equations accepted; procedural forms, invalid storage and malformed schemas rejected")


def check_machines(coil: str) -> str:
    """What is wrong with the backends of all the machines together; or nothing."""
    # A build leaves out what the program does not reach, errors and all; `check` does not.
    result = subprocess.run([coil, "check", "adapter/cir-cli.coil"], cwd=SOURCES,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return result.stdout[-3000:] or "no word why" if result.returncode else ""


def check_column_sets(coil: str, work: Path) -> None:
    """Drive lazy plans across full and partial 62-bit words."""
    project = work / "columns"
    project.mkdir()
    (project / "Coil.toml").write_text(
        '[package]\nname = "columns"\nsource-roots = ["."]\n'
        f'[dependencies]\nnative-backend = {{ path = {json.dumps(os.path.relpath(SOURCES, project.resolve()))} }}\n'
        '[modules]\n"test.calc" = "calc.ir"\n"test.unit" = "calc.unit"\n'
        '"test.measure" = "measure.pass"\n"test.unused" = "unused.pass"\n"test.steps" = "steps.pipeline"\n')
    shutil.copy(SOURCES / "tests/toy/calc.ir", project)
    (project / "calc.unit").write_text("unit\nnodes test.calc\npass test.measure\npass test.unused\n")
    (project / "unused.pass").write_text("pass in unit\ncolumn unused: Node -> Int\n")
    (project / "steps.pipeline").write_text("pipeline in unit\nplan visit { measure.mark }\n")
    touched = [0, 61, 62, 123, 124, 185, 186, 248]
    (project / "measure.pass").write_text(
        "pass in unit\n" + "".join(f"column slot-{i}: Node -> Int\n" for i in range(249))
        + "fn mark() { for n in Node { " + " ".join(f"n.slot-{i} = {i + 1}" for i in touched) + " } }\n")
    source = project / "check.coil"
    source.write_text(
        '(module test.check)\n(import "coil.alloc" :use [malloc-allocator])\n'
        '(import "native-backend.rt.graph" :as graph)\n(import "native-backend.rt.lists" :as lists)\n(import "test.calc" :as calc)\n'
        '(import "test.unit" :as st)\n(import "test.steps" :as steps)\n'
        '(defn main [] (-> i64)\n  (let [(mut g) (graph/create (malloc-allocator))\n'
        '        n (cast i64 (calc/begin! (mut g))) (mut cx) (st/create g (malloc-allocator))]\n'
        '    (st/begin-bare! (mut cx)) (steps/visit (mut cx))\n'
        '    (unless (= (lists/col-len (.unused cx)) 0) (panic "unused column was allocated"))\n'
        + "".join(f'    (unless (= (lists/col-get (.slot-{i} cx) n) {i+1}) (panic "lost column {i}"))\n' for i in touched)
        + '    (st/begin! (mut cx))\n'
        '    (unless (and (> (lists/col-len (.unused cx)) n) (= (lists/col-get (.slot-248 cx) n) 0)) (panic "reset"))\n    0))\n')
    exe = project / "check"
    subprocess.run([coil, "build", str(source), "--debug-checks", "-o", str(exe)], cwd=project, check=True)
    subprocess.run([str(exe)], cwd=project, check=True)
    print("ok   250 lazy node columns across five words, including reset")
    # What a plan lets go of: a step that reads it all the same is stopped, however few nodes
    # there are, and after starting over all is zero again. In a release build, as it ships.
    with (project / "measure.pass").open("a") as measure:
        measure.write(
            "entity Thing\n" + "".join(f"column part-{i}: Thing -> Int\n" for i in range(4)) + "column many: Thing -> [Int]\n"
            "fn fresh() { for n in Node { if n.slot-186 != 0 { panic(\"old value of a node\") } } }\n"
            "fn things() { for n in Node { let t = Thing.new()  if t.part-3 != 0 or t.many.len != 0 { panic(\"old value of a thing\") }  t.part-3 = int(n)  t.many.push(int(n)) } }\n"
            "fn read-kept() { for n in Node { if n.slot-61 != 62 { panic(\"lost a kept column\") } } }\n"
            "fn read-other() { for n in Node { if n.slot-186 != 187 { panic(\"lost a column\") } } }\n"
            "fn read-row() { for t in Thing { if t.part-3 == 0 { panic(\"lost a row\") } } }\n"
            "fn read-list() { for t in Thing { if t.many.len != 1 { panic(\"lost a list\") } } }\n")
    (project / "steps.pipeline").write_text(
        "pipeline in unit\nplan visit { measure.fresh  measure.mark  measure.things }\n"
        "plan part { visit  let-go but (slot-61) }\n"
        "plan derived { visit  let-go  measure.read-other  measure.read-row  measure.read-list }\n"
        "plan named { part  measure.read-kept }\n"
        "plan again { part  start-over  visit  measure.read-other  measure.read-row  measure.read-list }\n"
        "plan node { part  measure.read-other }\nplan row { part  measure.read-row }\nplan list { part  measure.read-list }\n")
    plans = ["derived", "named", "again", "node", "row", "list"]
    source.write_text(
        '(module test.check)\n(import "coil.alloc" :use [malloc-allocator])\n(import "coil.primitive" :as primitive)\n(import "coil.string" :as str)\n'
        '(import "native-backend.rt.graph" :as graph)\n(import "test.calc" :as calc)\n'
        '(import "test.unit" :as st)\n(import "test.steps" :as steps)\n'
        '(defn main [(argc i32) (argv (ptr (ptr i8)))] (-> i64)\n'
        '  (let [plan (str/from-cstr (primitive/load (primitive/index argv 1)))\n'
        '        (mut cx) (st/create (graph/create (malloc-allocator)) (malloc-allocator))]\n'
        '    (for [size [1 60000 2 60000]]\n'
        '      (let [(mut g) (graph/create (malloc-allocator))]\n'
        '        (calc/begin! (mut g))\n'
        '        (for [i (range 0 size)] (calc/lit! (mut g) calc/T-NUM (cast u64 i)))\n'
        '        (st/begin-graph! (mut cx) g (malloc-allocator))\n'
        '        (cond ' + " ".join(f'(= plan "{plan}") (steps/{plan} (mut cx))' for plan in plans) + ' :else (panic "no plan"))))\n'
        '    0))\n')
    subprocess.run([coil, "build", str(source), "--release", "-o", str(exe)], cwd=project, check=True)
    for plan, message in [("derived", ""), ("named", ""), ("again", ""),
                          ("node", "measure.read-other may use column slot-186, which the plan let go of before it"),
                          ("row", "measure.read-row may use column part-3, which the plan let go of before it"),
                          ("list", "measure.read-list may use column many, which the plan let go of before it")]:
        result = subprocess.run([str(exe), plan], cwd=project, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if (result.returncode == 0) != (message == "") or message not in result.stdout:
            fail(f"plan {plan}, of columns let go of, gave {result.returncode} and not {message!r}:\n{result.stdout[-2000:]}")
    print("ok   columns let go of: kept as the steps need them, clean after starting over and for the next graph, and an error to read")


def check_translate_boundary(coil: str, work: Path) -> None:
    boundary = work / "translate-boundary"
    boundary.mkdir()
    shutil.copy(SOURCES / "tests" / "translate" / "build.pass", boundary / "build.pass")
    (boundary / "Coil.toml").write_text(
        '[package]\nname = "translate-boundary"\nsource-roots = ["."]\n'
        f'[dependencies]\nnative-backend = {{ path = {json.dumps(os.path.relpath(SOURCES, boundary.resolve()))} }}\n'
        '[modules]\n"translate.build" = "build.pass"\n"translate.rules" = "rules.translate"\n')
    driver = boundary / "check.coil"
    driver.write_text('(module boundary.check)\n(import "translate.rules" :as rules)\n')
    header = ("translate native-backend.cir.ops into native-backend.backend.nodes.ir\n"
              "through translate.build\noperands read where used\n")
    cases = [
        ("rule ADD(x, y) => RETURN(x)", "a rule cannot make a node with a varying number of inputs: RETURN"),
        ("rule ADD(x, y) => ADD(x)", "ADD takes 2 inputs"),
        ("rule LOAD(p) => LOAD(p)", "LOAD takes 2 inputs, or 1 past its control, and then its payload"),
        ("rule ADD(x, y) => EQ:i64(x, y)", "the type of EQ is not a rule's to say"),
        ("form f(x) => ADD(x, x)\nrule ADD(x, y) => f(x)", "say the type of the result: ADD:TYPE"),
        ("rule ZEXT(SHL(x, y)) => x", "a rule names no operands of what made its own"),
    ]
    for rules, diagnostic in cases:
        (boundary / "rules.translate").write_text(header + rules + "\n")
        result = subprocess.run([coil, "check", str(driver)], cwd=boundary,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode == 0 or diagnostic not in result.stdout:
            fail(f"a translation into nodes was not refused with {diagnostic!r}:\n{result.stdout[-3000:]}")
    print("ok   translate boundary: what a translation into nodes cannot say is refused")


def check_nodes_boundary(coil: str, work: Path) -> None:
    boundary = work / "nodes-boundary"
    boundary.mkdir()
    (boundary / "Coil.toml").write_text(
        '[package]\nname = "nodes-boundary"\nsource-roots = ["."]\n'
        f'[dependencies]\nnative-backend = {{ path = {json.dumps(os.path.relpath(SOURCES, boundary.resolve()))} }}\n'
        '[modules]\n"boundary.nodes" = "nodes.ir"\n')
    driver = boundary / "check.coil"
    driver.write_text('(module boundary.check)\n(import "boundary.nodes" :as nodes)\n')
    for dialect in (SOURCES / "backend").glob("*.ir"):
        if dialect.name != "nodes.ir":
            shutil.copy(dialect, boundary / dialect.name)
    source = (SOURCES / "backend" / "nodes.ir").read_text()
    first = "node BLOCK-PARAM(region: ctrl) : T              role block-param\n"
    if source.count(first) != 1:
        fail(f"backend/nodes.ir does not say {first!r} once")
    cases = [
        (source, None),
        (source.replace(first, "") + first, "node BLOCK-PARAM is a block parameter, so it must be the first node declared"),
        (source.replace(first, "node PAIR(a: T, b: T) : T\n"), "node PAIR is the first one declared, so it can have one input at most"),
        (source + '\ninclude "missing.ir"\n', "cannot read included dialect"),
    ]
    for text, diagnostic in cases:
        (boundary / "nodes.ir").write_text(text)
        result = subprocess.run([coil, "check", str(driver)], cwd=boundary,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if diagnostic is None:
            if result.returncode != 0:
                fail(f"a copy of backend/nodes.ir was rejected:\n{result.stdout[-3000:]}")
        elif result.returncode == 0 or diagnostic not in result.stdout:
            fail(f"a node set was not refused with {diagnostic!r}:\n{result.stdout[-3000:]}")
    print("ok   nodes boundary: a node set whose block parameter the runtime would not know is refused")


def check_machine_boundary(coil: str, work: Path) -> None:
    boundary = work / "machine-boundary"
    boundary.mkdir()
    (boundary / "Coil.toml").write_text(
        '[package]\nname = "machine-boundary"\nsource-roots = ["."]\n'
        f'[dependencies]\nnative-backend = {{ path = {json.dumps(os.path.relpath(SOURCES, boundary.resolve()))} }}\n'
        '[modules]\n"boundary.abi" = "rules.abi"\n"boundary.isa" = "rules.isa"\n"boundary.layout" = "rules.layout"\n'
        '"boundary.machine.a64" = "a64/a64.machine"\n"boundary.machine.arm" = "arm/arm.machine"\n')
    (boundary / "a64").mkdir()
    (boundary / "arm").mkdir()
    driver = boundary / "check.coil"
    cases = [
        ("x64/x64.abi", "", "", None),
        ("x64/x64.abi", "indirect-result argument returned\n", "", "say how a function is told where to write its result"),
        ("x64/x64.abi", "argument returned", "nowhere", "the target has no register nowhere"),
        ("x64/x64.abi", "unkept r12 r13 r14 r15 rdi rsi\n", "", "say where a function that keeps no registers has its integer arguments"),
        ("x64/x64.abi", "target isa\n", "target machine\n", "no module in this directory named machine"),
        ("a64/macho.layout", "", "", None),
        ("a64/macho.layout", "exports final\n", "", "say what becomes of exported definitions"),
        ("a64/macho.layout", "exports final", "exports sometimes", "exports are final or interposable"),
        ("a64/macho.layout", 'prefix "_"\n', "", "say what a symbol's name has before it"),
        ("a64/macho.layout", "addends stored\n", "", "say where what is added to an address is"),
        ("a64/macho.layout", "addends stored", "addends lost", "addends are listed or stored"),
        ("a64/macho.layout", "addends stored\n", 'addends stored\ninclude "missing.layout"\n', "cannot read included layout fragment"),
        ("wasm/wasm.abi", "", "", None),
        ("wasm/wasm.abi", "I128 = i64 i64\n", "I128 = i64 i64\nI1 = i32\n", "said already: I1"),
        ("wasm/wasm.abi", "F32 = f32\n", "F32 = address\n", "a type is not an address by itself"),
        ("wasm/wasm.abi", "F32 = f32\n", "F32 =\n", "say what it is on the stack"),
        ("wasm/wasm.abi", "F32 = f32\n", "F31 = f32\n", "no type F31"),
        ("wasm/wasm.abi", "address = address\n", "", "say what an address is"),
        ("wasm/wasm.abi", "under 8 = i32\n", "", "say what a number of fewer bytes is"),
        ("wasm/wasm.abi", "variadic address least 4 never REF\n", "", "say where arguments are that are not named"),
        ("wasm/wasm.abi", "never REF", "never RAF", "no type RAF"),
        ("wasm/wasm.abi", "area 16", "", "say what the memory for them is a multiple of"),
        ("wasm/module.layout", "", "", None),
        ("wasm/module.layout", "each type in p.types { item { text type } }", "each type in p.types { text type item { } } item { sized { item { } } }",
         "an item is of something counted"),
        ("wasm/module.layout", "uleb p.pages", "leb p.pages", "expected a field, found leb"),
        ("a64/a64.isa", "island bl b-symbol", "island bl nowhere", "no instruction named nowhere"),
        ("a64/a64.machine", "", "", None),
        ("a64/a64.machine", "triple aarch64\n", "", "say what a target triple calls the machine"),
        ("a64/a64.machine", "object macho on darwin", "object macho on plan9", "a system is linux or darwin"),
        ("a64/a64.machine", "object elf on linux\n", "object elf on linux\nonly slow\n", "expected `quick`"),
        ("a64/a64.machine", "feature lse crc dotprod i8mm sha3\n", "feature lse lse\n", "feature declared already: lse"),
        ("a64/a64.machine", "feature lse crc dotprod i8mm sha3\n", "feature\n", "say which features the machine accepts"),
        ("a64/a64.machine", "feature lse crc dotprod i8mm sha3\n", "default bogus\n", "default backend is native or llvm"),
        ("a64/a64.machine", "setting aapcs64 no-updates arm-crc arm-dot arm-i8mm arm-sha3\n", "setting aapcs64 aapcs64\n", "setting declared already: aapcs64"),
        ("a64/a64.machine", "setting aapcs64 no-updates arm-crc arm-dot arm-i8mm arm-sha3\n", "setting\n", "say which settings the machine declares"),
        ("a64/a64.machine", "native darwin\n", "native plan9\n", "a native target OS is linux, darwin or none"),
        ("a64/a64.machine", "conventions PreserveNone Tail\n", "conventions Tail Tail\n", "convention declared already: Tail"),
        ("a64/a64.machine", "conventions PreserveNone Tail\n", "conventions\n", "say which calling conventions the machine accepts"),
        ("a64/a64.machine", "func-flag no-updates from !lse\n", "func-flag no-updates from !bogus\n", "feature not declared in this machine: bogus"),
        ("arm/arm.machine", "", "", None),
        ("a64/a64.isa", "", "", None),
        ("a64/a64.isa", "align 16 fill 0\n", "align 16\n", "expected `fill`"),
        ("a64/a64.isa", "fill 0\n", "fill 256\n", "what is between functions is one byte"),
        ("a64/a64.isa", "sched 3 madd vmul16 vmul32\n", "sched 3 bogus-op\n", "no instruction named bogus-op"),
        ("a64/a64.isa", "sched 3 madd vmul16 vmul32\n", "include \"missing.isa\"\nsched 3 madd vmul16 vmul32\n", "cannot read included ISA part"),
        ("arm/arm.isa", "", "", None),
        ("arm/arm.isa", "inst b(to: label)                    = 1110 1010 (to - 8)[25:2]", "inst b(to: label) = 1110 1010 (to - away)[25:2]",
         "what is taken from one a number"),
        ("arm/arm.isa", "inst b(to: label)                    = 1110 1010 (to - 8)[25:2]", "inst b(to: label) = 1110 1010 (to - 8)[25:3] to[2:2]",
         "the fields of to have different numbers added"),
        ("arm/arm.isa", "base rd at\ninst ldrb(", "base rd (at + 8)[11:0]\ninst ldrb(", "a number is added only to a label's distance"),
        ("arm/arm.abi", "", "", None),
        ("arm/arm.abi", "\npairs even\n", "\npairs odd\n", "expected `even`"),
        ("arm/arm.abi", "\nfloats none\n", "\nfloats\n", "name the registers, or say `none`"),
        ("arm/arm.abi", "float-results none\n", "float-results r16\n", "the target has no register r16"),
    ]
    for description, said, instead, diagnostic in cases:
        source = (SOURCES / "targets" / description).read_text()
        if said and source.count(said) != 1:
            fail(f"targets/{description} does not say {said!r} once")
        machine, file = description.split("/")
        kind = file.rsplit(".", 1)[1]
        # What the description is of is the `.isa` beside it (and any included `.isa` parts).
        for isa_part in (SOURCES / "targets" / machine).glob("*.isa"):
            if isa_part.name != f"{machine}.isa":
                shutil.copy(isa_part, boundary / isa_part.name)
        shutil.copy(SOURCES / "targets" / machine / f"{machine}.isa", boundary / "rules.isa")
        # A machine is said in a directory of its name.
        rules = boundary / (description if kind == "machine" else f"rules.{kind}")
        rules.write_text(source.replace(said, instead) if said else source)
        module = f"machine.{machine}" if kind == "machine" else kind
        driver.write_text(f'(module boundary.check)\n(import "boundary.{module}" :as facts)\n')
        result = subprocess.run([coil, "check", str(driver)], cwd=boundary,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if diagnostic is None:
            if result.returncode != 0:
                fail(f"a copy of targets/{description} was rejected:\n{result.stdout[-3000:]}")
        elif result.returncode == 0 or diagnostic not in result.stdout:
            fail(f"a machine's description was not refused with {diagnostic!r}:\n{result.stdout[-3000:]}")
    print("ok   machine boundary: a convention, object file or instruction set that leaves out a fact is refused")
    # Static `.pipeline` analysis contracts: missing required analysis must be refused at compile time.
    pc = work / "pipeline-contracts"
    pc.mkdir()
    (pc / "Coil.toml").write_text(
        '[package]\nname = "pc"\nsource-roots = ["."]\n'
        f'[dependencies]\nnative-backend = {{ path = {json.dumps(os.path.relpath(SOURCES, pc.resolve()))} }}\n'
        '[modules]\n"toy.calc" = "calc.ir"\n"toy.unit" = "calc.unit"\n'
        '"toy.known" = "known.flow"\n"toy.sharpen" = "sharpen.rewrite"\n"toy.tidy" = "tidy.rewrite"\n"toy.steps" = "steps.pipeline"\n')
    for fname in ("calc.ir", "known.flow", "sharpen.rewrite", "tidy.rewrite"):
        shutil.copy(SOURCES / "tests/toy" / fname, pc / fname)
    (pc / "calc.unit").write_text(
        "unit\nnodes toy.calc\nrewrite toy.tidy\nflow toy.known\nrewrite toy.sharpen\n")
    (pc / "check.coil").write_text('(module pc.check)\n(import "toy.steps" :as steps)\n')
    pipe_cases = [
        ("pipeline in unit\nanalysis known by known.solve\ncontract sharpen.run requires known\n"
         "inline plan clean { until-stable { tidy.run } }\n"
         "plan ok { clean  ensure known  sharpen.run }\n", None),
        ("pipeline in unit\nanalysis known by known.solve\ncontract sharpen.run requires known\n"
         "plan bad { tidy.run  sharpen.run }\n", "sharpen.run requires analysis known"),
        ("pipeline in unit\nanalysis known by known.solve\ncontract sharpen.run requires known\n"
         "plan stale { ensure known  start-over  sharpen.run }\n", "sharpen.run requires analysis known"),
        ("pipeline in unit\nanalysis known by known.solve\nplan unknown { ensure missing }\n", "no analysis named missing"),
        ("pipeline in unit\nanalysis known by known.solve\nplan bad-target { when target.MISSING { tidy.run } }\n", "no target constant named MISSING"),
    ]
    for src, diag in pipe_cases:
        (pc / "steps.pipeline").write_text(src)
        res = subprocess.run([coil, "check", str(pc / "check.coil")], cwd=pc,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if diag is None:
            if res.returncode != 0:
                fail(f"valid pipeline contract was refused:\n{res.stdout[-3000:]}")
        elif res.returncode == 0 or diag not in res.stdout:
            fail(f"invalid pipeline contract was not refused with {diag!r}:\n{res.stdout[-3000:]}")
    print("ok   pipeline contracts: static analysis requirements, ensure and inline plans verified")
    # `.needs` defaults: optional parts, constants and templates may be omitted when defaulted; required ones are refused.
    nd = work / "needs-defaults"
    nd.mkdir()
    (nd / "direct").mkdir()
    (nd / "backend").mkdir()
    (nd / "m").mkdir()
    (nd / "m/direct").mkdir()
    shutil.copy(SOURCES / "backend/frames.pass", nd / "backend/frames.pass")
    (nd / "Coil.toml").write_text(
        '[package]\nname = "nd"\nsource-roots = ["."]\n'
        f'[dependencies]\nnative-backend = {{ path = {json.dumps(os.path.relpath(SOURCES, nd.resolve()))} }}\n'
        '[modules]\n"nd.direct.unit" = "direct/direct.unit"\n"nd.direct.machine" = "direct/machine.needs"\n'
        '"nd.direct.mach" = "direct/mach.pass"\n"nd.direct.frames" = "direct/frames.pass"\n'
        '"nd.direct.regs" = "direct/regs.pass"\n"nd.direct.walk" = "direct/walk.pass"\n'
        '"nd.m.isa" = "m/m.isa"\n"nd.m.abi" = "m/m.abi"\n"nd.m.lower" = "m/m.lower"\n'
        '"nd.m.direct.select" = "m/direct/m.select"\n')
    for fname in ("direct.unit", "mach.pass", "frames.pass", "regs.pass"):
        shutil.copy(SOURCES / "direct" / fname, nd / "direct" / fname)
    for wf in (SOURCES / "direct").glob("walk*.pass"):
        shutil.copy(wf, nd / "direct" / wf.name)
    shutil.copy(SOURCES / "targets/riscv64/riscv64.isa", nd / "m/m.isa")
    shutil.copy(SOURCES / "targets/riscv64/riscv64.abi", nd / "m/m.abi")
    shutil.copy(SOURCES / "targets/riscv64/riscv64.lower", nd / "m/m.lower")
    (nd / "m/direct/m.select").write_text(
        (SOURCES / "targets/riscv64/direct/riscv64.select").read_text()
        .replace("native-backend.direct.direct.unit", "nd.direct.unit")
        .replace("native-backend.direct.regs.pass", "nd.direct.regs")
        .replace("native-backend.direct.mach.pass", "nd.direct.mach"))
    (nd / "check.coil").write_text('(module nd.check)\n(import "nd.m.direct.select" :as sel)\n')
    base_needs = (SOURCES / "direct/machine.needs").read_text()
    needs_cases = [
        (base_needs + "\npart opt\n  hook(x: Int) -> Int = 0\n", None),
        (base_needs + "\npart opt\n  hook(x: Int) -> Int\n",
         "this machine's opt has no hook, which every machine gives"),
        (base_needs.replace("sign-link(key) = nothing", "sign-link(key)"),
         "this machine has no template sign-link, which every machine gives"),
    ]
    for src, diag in needs_cases:
        (nd / "direct/machine.needs").write_text(src)
        res = subprocess.run([coil, "check", str(nd / "check.coil")], cwd=nd,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if diag is None:
            if res.returncode != 0:
                fail(f"valid .needs default was refused:\n{res.stdout[-3000:]}")
        elif res.returncode == 0 or diag not in res.stdout:
            fail(f"missing required .needs item was not refused with {diag!r}:\n{res.stdout[-3000:]}")
    print("ok   needs defaults: optional machine parts, constants and templates default cleanly; missing required items refused")
    # Peephole & table static `.isa` validation: bad opcodes, missing RHS operands, and register-class mismatches are refused.
    pb = work / "peephole-boundary"
    pb.mkdir()
    (pb / "m").mkdir()
    (pb / "Coil.toml").write_text(
        '[package]\nname = "pb"\nsource-roots = ["."]\n'
        f'[dependencies]\nnative-backend = {{ path = {json.dumps(os.path.relpath(SOURCES, pb.resolve()))} }}\n'
        '[modules]\n"pb.m.isa" = "m/m.isa"\n"pb.m.abi" = "m/m.abi"\n"pb.m.lower" = "m/m.lower"\n"pb.m.room" = "m/room.pass"\n"pb.m.simd" = "m/simd.pass"\n"pb.m.peephole" = "m/peephole.pass"\n')
    for isa_part in (SOURCES / "targets/a64").glob("*.isa"):
        dest = "m.isa" if isa_part.name == "a64.isa" else isa_part.name
        shutil.copy(isa_part, pb / "m" / dest)
    shutil.copy(SOURCES / "targets/a64/a64.abi", pb / "m/m.abi")
    for lf in (SOURCES / "targets/a64").glob("*.lower"):
        dest = "m.lower" if lf.name == "a64.lower" else lf.name
        shutil.copy(lf, pb / "m" / dest)
    shutil.copy(SOURCES / "targets/a64/room.pass", pb / "m/room.pass")
    for sp in (SOURCES / "targets/a64").glob("simd*.pass"):
        shutil.copy(sp, pb / "m" / sp.name)
    for pp in (SOURCES / "targets/a64").glob("peephole-*.pass"):
        shutil.copy(pp, pb / "m" / pp.name)
    (pb / "check.coil").write_text('(module pb.check)\n(import "pb.m.peephole" :as p)\n')
    peep_base = (SOURCES / "targets/a64/peephole.pass").read_text() + "\n"
    peep_cases = [
        (peep_base + "peephole ok-peep(i: Inst) {\n  rule r : ADD(w, d, a, b) => SUB(w, d, a, b)\n}\n"
                     "table ok-tbl(op: Int) -> Bool default false { ADD SUB }\n", None),
        (peep_base + "peephole bad-op(i: Inst) {\n  rule r : BOGUS(a) => keep\n}\n",
         "no instruction named BOGUS"),
        (peep_base + "peephole bad-arity(i: Inst) {\n  rule r : ADD(w, d, a, b) => SUB(w, d)\n}\n",
         "instruction SUB expects 4 operands, got 2"),
        (peep_base + "peephole bad-cls(i: Inst) {\n  rule r : ADD(w, d, a, b) => FADD(w, d, a, b)\n}\n",
         "has register class gpr, expected simd in FADD"),
        (peep_base + "table bad-tbl(op: Int) -> Bool default false { BOGUS }\n",
         "no instruction named bogus"),
        (peep_base + "include \"missing.pass\"\n",
         "cannot read included pass part"),
    ]
    for src, diag in peep_cases:
        (pb / "m/peephole.pass").write_text(src)
        res = subprocess.run([coil, "check", str(pb / "check.coil")], cwd=pb,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if diag is None:
            if res.returncode != 0:
                fail(f"valid peephole/table was refused:\n{res.stdout[-3000:]}")
        elif res.returncode == 0 or diag not in res.stdout:
            fail(f"invalid peephole/table was not refused with {diag!r}:\n{res.stdout[-3000:]}")
    print("ok   peephole/table boundary: static ISA opcode, arity and register-class validation verified")
    # `.isa` <-> `.uarch` scheduling audit: every instruction in targets/a64/*.isa is mapped in m2.uarch,
    # every `sched mem` opcode maps to a memory uarch class, and every `sched >0` opcode has positive uarch latency.
    isa_text = "\n".join(p.read_text() for p in sorted((SOURCES / "targets" / "a64").glob("a64*.isa")))
    uarch_text = (SOURCES / "targets" / "a64" / "m2.uarch").read_text()
    isa_ops = set(re.findall(r"^inst\s+([a-zA-Z0-9_-]+)\s*\(", isa_text, re.M))
    sched_mem: set[str] = set()
    sched_lat: dict[str, int] = {}
    for m in re.finditer(r"^sched\s+(\S+)\s+(.+)$", isa_text, re.M):
        val = m.group(1)
        for op in m.group(2).split():
            if val == "mem":
                sched_mem.add(op)
            else:
                sched_lat[op] = int(val)
    classes: dict[str, tuple[int, bool]] = {}
    for m in re.finditer(r"^class\s+(\S+)\s+(.+)$", uarch_text, re.M):
        rest = m.group(2)
        lat = int(re.search(r"latency\s+(\d+)", rest).group(1))
        is_mem = " mem" in (" " + rest) or "pair-load" in rest or "pair-store" in rest
        classes[m.group(1)] = (lat, is_mem)
    mapped: dict[str, str] = {}
    for m in re.finditer(r"^map\s+(\S+)\s*=\s*(.+)$", uarch_text, re.M):
        for op in m.group(2).split():
            mapped[op] = m.group(1)
    unmapped = sorted(isa_ops - set(mapped))
    if unmapped:
        fail(f"targets/a64/*.isa instructions unmapped in m2.uarch: {unmapped}")
    bad_mem = [op for op in sorted(sched_mem) if op not in mapped or not classes[mapped[op]][1]]
    if bad_mem:
        fail(f"targets/a64/*.isa `sched mem` ops not in a memory class in m2.uarch: {bad_mem}")
    bad_lat = [op for op, lat in sorted(sched_lat.items()) if lat > 0 and (op not in mapped or classes[mapped[op]][0] <= 0)]
    if bad_lat:
        fail(f"targets/a64/*.isa `sched >0` ops with non-positive latency in m2.uarch: {bad_lat}")
    print(f"ok   isa/uarch audit: all {len(isa_ops)} a64 instructions and sched entries consistent with m2.uarch")
    # x86-64 opcodes <-> zen5.uarch consistency audit: every opcode in x64.opcodes maps to a valid class
    # in zen5.uarch, and every alias references a declared class and known opcode.
    x64_dir = SOURCES / "targets" / "x64"
    x64_op_names = {
        line.split("#", 1)[0].strip().split()[0]
        for line in (x64_dir / "x64.opcodes").read_text().splitlines()
        if line.split("#", 1)[0].strip() and not line.split("#", 1)[0].strip().startswith(("def ", "flag ", "prefix "))
    }
    zen5_text = (x64_dir / "zen5.uarch").read_text()
    zen5_classes = set(re.findall(r"^class\s+(\S+)\s+", zen5_text, re.M))
    zen5_mapped: dict[str, str] = {}
    for m in re.finditer(r"^map\s+(\S+)\s*=\s*(.+)$", zen5_text, re.M):
        if m.group(1) not in zen5_classes:
            fail(f"targets/x64/zen5.uarch maps to unknown class {m.group(1)!r}")
        for op in m.group(2).split():
            zen5_mapped[op] = m.group(1)
    bad_alias_ops = []
    for m in re.finditer(r"^alias\s+(\S+)\s*=\s*(.+?)\s+when\s+", zen5_text, re.M):
        if m.group(1) not in zen5_classes:
            fail(f"targets/x64/zen5.uarch alias targets unknown class {m.group(1)!r}")
        for op in m.group(2).split():
            if op not in x64_op_names:
                bad_alias_ops.append(op)
    unmapped_x64 = sorted(x64_op_names - set(zen5_mapped))
    if unmapped_x64:
        fail(f"targets/x64/x64.opcodes ops unmapped in zen5.uarch: {unmapped_x64}")
    if bad_alias_ops:
        fail(f"targets/x64/zen5.uarch aliases reference unknown x64.opcodes ops: {sorted(set(bad_alias_ops))}")
    print(f"ok   x64/uarch audit: all {len(x64_op_names)} x64 opcodes and aliases consistent with zen5.uarch")
    # Target isolation audit: ALL shared backend/ and direct/ passes must stay free of target names
    # and target-specific CPU feature flags (use semantic capability hooks in backend/machine.needs).
    arch_pat = re.compile(r"\b(a64|x64|riscv64|aarch64|x86_64|arm64|amd64)\b")
    feat_pat = re.compile(
        r"\b(avx|avx2|avx512|avx512vl|avx512vbmi|avx512vbmi2|avx512bitalg|avx512vpopcntdq|avx512vnni|"
        r"sse41|gfni|bmi2|has-fma|no-lzcnt|no-tzcnt|no-popcnt|no-rounding|arm-crc|arm-dot|arm-i8mm|arm-sha3|no-updates)\b"
    )
    leaks: list[str] = []
    all_shared_passes = sorted(list((SOURCES / "backend").glob("*.pass")) + list((SOURCES / "direct").glob("*.pass")))
    for f in all_shared_passes:
        for idx, line in enumerate(f.read_text().splitlines(), 1):
            code = line.split("#", 1)[0]
            if arch_pat.search(code):
                leaks.append(f"{f.relative_to(SOURCES)}:{idx}: target name leak: {code.strip()}")
            if feat_pat.search(code):
                leaks.append(f"{f.relative_to(SOURCES)}:{idx}: target feature leak: {code.strip()}")
    if leaks:
        fail("target isolation audit failed:\n" + "\n".join(leaks[:20]))
    print(f"ok   target isolation audit: all {len(all_shared_passes)} shared passes free of target names and CPU feature leaks")


def refusals(coil: str, work: Path, name: str, source: str, cases: list, beside: tuple = ()) -> int:
    """SOURCE, a machine's rules, with each case's change: refused with what the case says, or right where it says None.
    How many were refused."""
    def one(number: int) -> str:
        added, removed, diagnostic = cases[number]
        home = work / f"{name}-{number}"
        home.mkdir()
        (home / "Coil.toml").write_text(
            f'[package]\nname = "{name}"\nsource-roots = ["."]\n'
            f'[dependencies]\nnative-backend = {{ path = {json.dumps(os.path.relpath(SOURCES, home.resolve()))} }}\n'
            '[modules]\n"boundary.lower" = "rules.lower"\n')
        for file in beside:
            shutil.copy(file, home / file.name)
        (home / "rules.lower").write_text((source.replace(removed, "") if removed else source) + added + "\n")
        (home / "check.coil").write_text('(module boundary.check)\n(import "boundary.lower" :as rules)\n')
        result = subprocess.run([coil, "check", str(home / "check.coil")], cwd=home,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if diagnostic is None:
            return "" if result.returncode == 0 else f"right rules were refused:\n{added}{result.stdout[-3000:]}"
        if result.returncode == 0 or diagnostic not in result.stdout:
            return f"{added or 'a rule less'} was not refused with {diagnostic!r}:\n{result.stdout[-3000:]}"
        return ""

    with ThreadPoolExecutor(max_workers=4) as pool:
        wrong = [text for text in pool.map(one, range(len(cases))) if text]
    if wrong:
        fail("\n".join(wrong))
    return sum(said is not None for _, _, said in cases)


def check_refused_operands(exe: Path) -> None:
    """Each operand that Thumb's fields cannot hold stops the encoder, by the instruction's name."""
    reasons = ["add: operand rd is a register that its field cannot name", "ldr: operand base is a register that its field cannot name",
               "ldr: operand at is not at a multiple", "strh: operand at is not at a multiple", "str: operand at does not fit",
               "lower-stack: operand n is not at a multiple", "mov-imm: operand imm does not fit",
               "branch: what it names is 256 bytes away", "b: its label is between instructions",
               "add-any: none of its registers has the number 8 or a higher one"]
    for i, reason in enumerate(reasons):
        result = subprocess.run([exe, *["x"] * (i + 1)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
        if result.returncode == 0 or reason not in result.stdout:
            fail(f"an operand was not refused with {reason!r}:\n{result.stdout[-1000:]}")
    print(f"ok   {len(reasons)} operands that Thumb's fields cannot hold are refused")


def check_stack_rules(coil: str, work: Path) -> None:
    """WebAssembly's rules with one more, or one changed, that is wrong: each is refused where it is written."""
    source = (SOURCES / "targets" / "wasm" / "wasm.lower").read_text()
    vector = "rule VLOW64(x) when has(sign-ext) => "
    narrow = "rule ICMP(x: I64, y) as i32 => x y compare(predicate)\n"
    load = "rule LOAD(p): F32 => place(bytes) f32-load(log2(bytes), at)\n"
    expanded = "rule [T F in F32 f32, F64 f64, V128 v128] LOAD(p): T => place(bytes) F-load(log2(bytes), at)\n"
    for text in (narrow, expanded):
        if source.count(text) != 1:
            fail(f"targets/wasm/wasm.lower does not say {text!r} once")
    # What is added at the end, what is taken out, and what is said of it.
    cases = [
        ("", "", None),
        (load, expanded, None),
        (vector + "i64x2-extract-lane(0)", "", "takes v128, and nothing is on the stack"),
        (vector + "x y", "", "no operand, template or instruction named y"),
        (vector + "x x", "", "the result is i64, and this leaves v128 v128"),
        (vector + "x i64-eqz", "", "i64-eqz takes i64, and on the stack is v128"),
        ("rule VLOW64(x) => x i64x2-extract-lane(0) i64-extend8-s", "", "ask for has(sign-ext)"),
        ("rule VLOW64(x) when not has(sign-ext) => x i64x2-extract-lane(0) i64-extend8-s", "", "ask for has(sign-ext)"),
        ("rule VLOW64(x) when has(sign-ext) or wide => x i64x2-extract-lane(0) i64-extend8-s", "", "ask for has(sign-ext)"),
        ("rule VLOW64(x) when has(sign-ext) == wide => x i64x2-extract-lane(0) i64-extend8-s", "", "ask for has(sign-ext)"),
        (vector + "$t", "", "nothing is sure to have written $t yet"),
        (vector + "low($q)", "", "nothing is sure to have written $q yet"),
        (vector + "i64(1) set $t i32(1) set $t $t", "", "$t holds i64, not i32"),
        (vector + "i32(1) if(i64) i64(3) tee $a else $a end", "", "nothing is sure to have written $a yet"),
        (vector + "i32(1) if i64(3) set $a end $a", "", "nothing is sure to have written $a yet"),
        (vector + "i64(1) set $x i64(2) set $y mul-high($x, $y, $x)", "", "the template writes $x, and is given it twice"),
        (vector + "i32(1) if(i64) i64(3) end", "", "an if that leaves a value has an else"),
        (vector + "i32(1) if(i64) i64(3) else i32(3) end", "", "the if leaves i64, and this leaves i32"),
        ("template t : -> i64 => i32(1) if i32(1) br-if(0) end i64(1)", "", None),
        (vector + "i32(1) if br-if(0) end i64(1)", "", "br-if takes i32, and nothing is on the stack"),
        ("template t(may set $a: i64) : -> => block i32(1) if br(1) end i64(3) set $a end", "", None),
        (vector + "block i32(1) if br(1) end i64(3) set $a end $a", "", "nothing is sure to have written $a yet"),
        ("template t : -> i64 => block(i64) i64(3) i32(1) br-if(0) end", "", None),
        (vector + "block(i64) i32(1) br-if(0) i64(3) end", "", "br-if takes i64, and"),
        (vector + "block br(0) i64(3) drop end i64(1)", "", "nothing comes after br but the end of its block"),
        (vector + "block i64(1) drop else i64(2) end", "", "a block has no else"),
        ("template t(level) : -> i64 => i64(level)", "", "level is a word of its own in a condition"),
        ("template t : -> i64 => i64(frame-offset)", "", "no number has this name here: frame-offset"),
        ("word there : -> i64\ntemplate t : -> i64 => there", "", "there!"),
        ("template t(x: I64) : -> i64 => x\n" + vector + "t(x)", "", "x is V128, and the template is given I64"),
        ("template t(x: I64) : -> i64 => x\n" + vector + "t(low)", "", "the template is given an operand"),
        ("template t(may set $a: i64) : -> => i32(1) if i64(1) set $a end\ntemplate u(may set $q: i64) : -> => t($q)", "", None),
        ("template t(may set $a: i64) : -> => i32(1) if i64(1) set $a end\n" + vector + "t($q) $q", "",
         "nothing is sure to have written $q yet"),
        (vector + "loop i64(1) end i64(1)", "", "the loop leaves"),
        (vector + "i32(1) if unreachable drop end i64(1)", "", "nothing comes after unreachable"),
        (vector + "truth(x) i64-extend-i32-u", "", "x is not one word"),
        (vector + "call nowhere", "", "the library has no function nowhere"),
        ("rule VLOW64(x) => x i64x2-extract-lane(1)", "", "a rule above is for all that this is for"),
        ("rule UDIV(x: I128, CONST k) when k == 0 => i64(0) i64(0)", "", "k is not one word"),
        ("rule NEG(x: I64) as i32 => i32(x) set $t i32(0) $t i32-sub", "", "a rule `as i32` has no locals"),
        ("", narrow, "there is no rule for whatever ICMP comes here"),
        ("template t : i64 -> i64 => tee $q $q i64-add", "", "$q is not one of them"),
        ("template t($a: i64) : -> => i64(1) set $a", "", "the template is given $a to read"),
        ("template t(set $a: i64) : -> => nothing", "", "the head says that this sets $a, and it does not"),
        ("rule ATOMIC-LOAD(p): I64 when bytes == 3 => place(3) load-word(1, 0, at)", "", "reaches memory at an offset"),
        (load.replace("at)", "0)"), expanded, "nothing here uses `at`"),
        ("rule ATOMIC-LOAD(p): I64 when bytes == 3 => address(p) i64-atomic-load(3, 0)", "", "ask for shared"),
        ('include "missing.lower"\n', "", "cannot read included lower fragment"),
    ]

    wasm_dir = SOURCES / "targets" / "wasm"
    beside = tuple(f for f in wasm_dir.glob("*.lower") if f.name != "wasm.lower")
    refused = refusals(coil, work, "stack-rules", source, cases, beside)
    print(f"ok   stack rules: {refused} rules that are wrong for an operand stack are refused where they are written")


def check_each_rule_once() -> None:
    """No rule of any machine or of what they share is another over again, or is hidden by one before it."""
    files = sorted([*SOURCES.glob("targets/*/*.lower"), *SOURCES.glob("backend/*.rewrite")])
    for what in "twice", "hidden":
        result = subprocess.run([sys.executable, str(SOURCES / "tools" / "rules.py"), what, *map(str, files)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode != 0:
            fail(f"tools/rules.py {what}:\n{result.stdout}")
    print(f"ok   rules: none in {len(files)} files is another over again or hidden by one before it")


def check_parts(coil: str, work: Path) -> None:
    """x86-64's rules with a part that is wrong: each is refused where it is written."""
    machine = SOURCES / "targets" / "x64"
    source = (machine / "x64.lower").read_text()
    pair = "part two ADD(x, y) => nothing is x, y\n"
    any_too = pair + "part two x => nothing is x, x\n"
    cases = [
        (pair + "part two SUB(x, y) => nothing is x", "", "every case of a part says as much"),
        (any_too + "part two SUB(x, y) => nothing is x, y", "", "those come last"),
        (any_too + "rule two t => move(out, t)", "", "cannot start at a part that matches anything"),
        ("part two ADD(x, y) => nothing is $a, y", "", "a temporary first named after `is`"),
        ('include "missing.lower"\n', "", "cannot read included lower fragment"),
    ]
    beside = tuple(machine.glob("*.isa")) + tuple(f for f in machine.glob("*.lower") if f.name != "x64.lower")
    refused = refusals(coil, work, "parts", source, cases, beside)
    print(f"ok   parts: {refused} parts of rules that are wrong are refused where they are written")


def check_clients(coil: str, project: Path, cli: Path, *, extended: bool) -> None:
    """Compile and execute public clients before and after extending the same project."""
    sdk = project / "out" / "cir-sdk"
    rust = project / "clients" / "rust"
    env = {**os.environ, "COIL": coil, "CARGO_TARGET_DIR": str(project / "out" / "cargo"),
           "PYTHON": sys.executable}

    def run(*args: str | Path, text: str = "") -> str:
        result = subprocess.run(args, cwd=project, env=env, input=text, capture_output=True,
                                text=True, timeout=1800)
        if result.returncode:
            fail(f"CIR client command {args} failed:\n{result.stdout[-2000:]}\n{result.stderr[-3000:]}")
        return result.stdout

    def cc(source: str | Path, name: str) -> Path:
        exe = project / name
        run("cc", "-std=c11", "-pedantic", "-Wall", "-Wextra", "-Werror", "-O2", "-I", sdk,
            source, sdk / "libcir.a", "-lm", "-o", exe)
        return exe

    if not extended:
        shutil.copytree(SOURCES / "clients", project / "clients",
                        ignore=shutil.ignore_patterns("target", "__pycache__", "Cargo.lock"))
        shutil.copy(SOURCES / "coil", project)
    run(sys.executable, "clients/build.py")
    manifest = rust / "Cargo.toml"
    if extended:
        # A client compiled before the schema change must fail at creation.
        run("cc", "stale.o", sdk / "libcir.a", "-lm", "-o", "stale")
        stale = subprocess.run([project / "stale"], cwd=project, capture_output=True, text=True, timeout=10)
        if stale.returncode != 1 or "schema mismatch" not in stale.stderr or stale.stdout:
            fail(f"old C header and new library were not rejected: {stale}")
        shutil.copy(SOURCES / "tests" / "cir-extension.rs", rust / "examples" / "weighted.rs")
        flat = run(cc(SOURCES / "tests" / "cir-extension.c", "weighted-c"))
        generated = run("cargo", "run", "--offline", "--manifest-path", manifest, "--example", "weighted")
        if generated != flat or "test-weighted %v0, 2 [scale=4, mode=second]" not in flat:
            fail(f"the clients disagree on the new operation:\nC: {flat}\nRust: {generated}")
        sexp = run(cli, "--to", "scir", text=flat)
        if run(cli, "--to", "cir", text=sexp) != flat:
            fail("the new client operation did not round trip through both text syntaxes")
        print("ok   CIR clients: one new operation, both bindings, both syntaxes and shared diagnostics")
        return

    run("cargo", "test", "--offline", "--manifest-path", manifest)
    run("cc", "-std=c11", "-I", sdk, "-c", "clients/c/max.c", "-o", "stale.o")
    c = run(cc("clients/c/max.c", "max-c"), "max-c.o")
    rs = run("cargo", "run", "--offline", "--manifest-path", manifest, "--example", "max", "--", "max-rust.o")
    if c != rs or run(cli, "--to", "cir", text=rs) != c or "predicate=sgt" not in c:
        fail(f"public client examples produced unexpected CIR:\nC: {c}\nRust: {rs}")
    if (project / "max-c.o").read_bytes() != (project / "max-rust.o").read_bytes():
        fail("the client examples produced different objects")
    flat = run(cc(SOURCES / "tests" / "cir-clients.c", "client-tests"))
    sexp = (project / "client.scir").read_text()
    if run(cli, "--to", "scir", text=flat) != sexp or run(cli, "--to", "cir", text=sexp) != flat:
        fail("client output changed during text round trips")
    for language in ("c", "rust"):
        run("cc", SOURCES / "tests" / "cir-clients-link.c", f"max-{language}.o", "sum.o", "choose.o",
            "swap.o", "packed.o", "widths.o", "access.o", "asm.o", "-o", "linked")
        run(project / "linked")
    print("ok   CIR clients: C11, Rust, typed edges, diagnostics, text, native objects and external calls")


def check_cir_text(coil: str, work: Path, direct: str | None, optimized: str | None, clients: bool) -> None:
    project = work / "cir-text-project"
    project.mkdir()
    shutil.copy(SOURCES / "Coil.toml", project)
    for name in ("lang", "rt", "native", "adapter", "cir", "backend", "direct", "targets", "sim", "policies"):
        shutil.copytree(SOURCES / name, project / name)
    exe = project / "cir-tool"

    # The text-only entry point also accepts operations with no target
    # lowering yet. tools/outputs.py exercises the full compilation driver.
    def build() -> None:
        result = subprocess.run([coil, "build", "adapter/cir-format.coil", "--debug-checks", "-o", str(exe)],
                                cwd=project, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode:
            fail(f"CIR tool did not build:\n{result.stdout[-3000:]}")

    def convert(*args: str, text: str = "", error: str | None = None) -> str:
        result = subprocess.run([exe, *args], cwd=project, input=text, capture_output=True, text=True, timeout=10)
        if error is None:
            if result.returncode or result.stderr:
                fail(f"CIR tool exited {result.returncode}: {result.stderr}")
        elif (result.returncode != 1 or error not in result.stderr or "<stdin>:" not in result.stderr
              or "^" not in result.stderr or result.stdout):
            fail(f"expected a located error containing {error!r}, got {result}")
        return result.stdout

    build()
    if direct is not None and optimized is not None:
        if not direct.startswith("fn @triangle(") or not optimized.startswith("(fn @triangle "):
            fail("a compiler dump omitted the requested function")
        if convert("--to", "cir", text=optimized) != direct or convert("--to", "scir", text=direct) != optimized:
            fail("direct and optimized compilation printed different input CIR")
    for fixture in sorted((SOURCES / "tests" / "cir-text").glob("*.*cir")):
        opposite = "cir" if fixture.suffix == ".scir" else "scir"
        if convert("--check", str(fixture)) or convert(str(fixture)) != fixture.read_text():
            fail(f"{fixture.name} is not canonical")
        other = convert("--to", opposite, str(fixture))
        dest = project / f"converted.{opposite}"
        if convert("--to", opposite, "-o", str(dest), str(fixture)) or dest.read_text() != other:
            fail(f"writing {fixture.name} to a file changed the result")
        if convert("--to", fixture.suffix[1:], "-", text=other) != fixture.read_text():
            fail(f"{fixture.name} did not round trip through {opposite}")
    convert("--check", text="fn @bad() { e: ret %missing }", error="undefined value")
    convert("--check", text="(fn @incomplete [] (block e (ret))", error="expected")

    if clients:
        check_clients(coil, project, exe, extended=False)
    # Rebuild the same project to check the expansion dependency as well.
    flat = "fn @f(%a: i64) -> i64 {\ne:\n    %v = test-weighted %a, 2 [scale=4, mode=second]\n    ret %v\n}\n"
    convert("--check", text=flat, error="unknown CIR operation")
    with (project / "cir" / "cir.ops").open("a") as ops:
        ops.write("\nop TEST-WEIGHTED 240 (a:I64, b:a from const) : a imm scale range(1,16) "
                  "imm2 mode enum TEST(first, second) = a + b * scale + mode\n")
    build()
    sexp = convert("--to", "scir", text=flat)
    if "(let v (test-weighted a 2 :scale 4 :mode second))" not in sexp or convert("--to", "cir", text=sexp) != flat:
        fail("an operation added to cir.ops did not round trip")
    convert("--check", text=flat.replace("scale=4", "scale=17"), error="between 1 and 16")
    convert("--check", text=sexp.replace("mode second", "mode third"), error="unknown mode")
    convert("--check", text=flat.replace("a: i64", "a: f32"), error="does not accept f32")
    convert("--check", text=flat.replace("%a, 2", "%a, %a"), error="must come from a const")
    if clients:
        check_clients(coil, project, exe, extended=True)
    print("ok   CIR text: canonical fixtures, diagnostics and a new operation defined only in cir.ops")


def check_simulator(coil: str) -> None:
    result = subprocess.run([coil, "check", str(SOURCES / "adapter" / "sim-cli.coil")], cwd=SOURCES,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode != 0:
        fail(f"the simulator does not compile:\n{result.stdout[-3000:]}")
    for test in ("read-back.coil", "read-back-x64.coil"):
        result = subprocess.run([coil, "run", test], cwd=SOURCES / "tests",
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode != 0:
            fail(f"the simulator reads instructions as others:\n{result.stdout[-3000:]}")
    print("ok   simulator: every instruction of AArch64 and x86-64 has a cost, and is read as what it was written as")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("compiler")
    parser.add_argument("--count", type=int, default=6000, help="programs each fuzzer runs (default 6000)")
    parser.add_argument("--jobs", type=int, default=1, help="how many tests are built, and parts of a fuzzer or of the output checks run, at once (default 1; the output checks run at least 2)")
    parser.add_argument("--clients", action="store_true", help="also build and run the C and Rust clients")
    parser.add_argument("--clients-only", action="store_true", help="only test CIR clients and text fixtures")
    parser.add_argument("--outputs", action="store_true", help="also run the native, LLVM and direct Wasm module tests")
    parser.add_argument("--cross-ports", action="store_true",
                        help="include the output tests and additional Linux ABI checks under QEMU")
    parser.add_argument("--embedded", action="store_true",
                        help="include the output tests and AVR and MSP430 execution")
    parser.add_argument("--riscv64", action="store_true", help="also run RISC-V code under QEMU")
    parser.add_argument("--csmith", metavar="CC", help="also compare random C programs compiled by CC, a stogir-cc built with this backend")
    parser.add_argument("--own", action="store_true",
                        help="run only what no other machine can answer: its own code, linker and object files")
    parser.add_argument("--part", choices=PARTS, help="run only the checks of this part")
    parser.add_argument("--parts", action="version", version=json.dumps(list(PARTS)), help="list the parts and stop")
    args = parser.parse_args()
    # What was found is said at once, also where the output is a file: a run may be cut off.
    sys.stdout.reconfigure(line_buffering=True)
    if args.clients_only and args.part:
        parser.error("--clients-only cannot be combined with --part")
    if args.clients_only and (args.clients or args.outputs or args.cross_ports or args.embedded or args.riscv64 or args.csmith):
        parser.error("--clients-only cannot be combined with --clients, --outputs, --cross-ports, --embedded, --riscv64 or --csmith")
    if args.own and (args.clients_only or args.cross_ports or args.embedded):
        parser.error("--own cannot be combined with --clients-only, --cross-ports or --embedded")
    if (args.cross_ports or args.embedded) and sys.platform != "linux":
        parser.error("--cross-ports and --embedded need a Linux host")
    csmith = ["--csmith", os.environ["CSMITH"]] if "CSMITH" in os.environ else []
    # What it needs is looked for before the hour the rest may take.
    if args.csmith and subprocess.call([sys.executable, str(SOURCES / "tools/csmith.py"), args.csmith, "--look", *csmith]) != 0:
        return 1
    host = (sys.platform, platform.machine().lower())
    if host not in {("darwin", "arm64"), ("linux", "x86_64"), ("linux", "aarch64")}:
        fail(f"the backend compiles for macOS on AArch64 and Linux on x86-64 and AArch64, not {host}")
    coil = str(Path(args.compiler).resolve())
    for variable in PROJECT_VARIABLES:
        os.environ.pop(variable, None)
    checks = Checks(args.part, args.own)
    if checks.begin("split"):
        check_split()
    if checks.begin("each-rule-once"):
        check_each_rule_once()
    work = Path(tempfile.mkdtemp(prefix="native-backend-tests."))
    (work / "out").mkdir()
    if args.clients_only:
        checks.end()
        check_cir_text(coil, work, None, None, True)
        shutil.rmtree(work)
        return 0
    if checks.begin("whole"):
        check_whole(coil, work)
    if checks.begin("library-boundary"):
        check_library_boundary(coil, work)
    if checks.begin("column-sets"):
        check_column_sets(coil, work)
    if checks.begin("translate-boundary"):
        check_translate_boundary(coil, work)
    if checks.begin("nodes-boundary"):
        check_nodes_boundary(coil, work)
    if checks.begin("machine-boundary"):
        check_machine_boundary(coil, work)
    if checks.begin("stack-rules"):
        check_stack_rules(coil, work)
        check_parts(coil, work)
    if checks.begin("simulator"):
        check_simulator(coil)

    pool = ThreadPoolExecutor(max(1, args.jobs))
    # What was not begun when a check fails is not waited for.
    atexit.register(pool.shutdown, wait=False, cancel_futures=True)
    ahead: dict[tuple, Future] = {}
    machines = pool.submit(check_machines, coil) if checks.wants("machines") else None

    def build(name: str, *, backend: str | None = None, level: int = 1, checked: bool = False) -> Path:
        begun = ahead.pop((name, backend, level, checked), None)
        return begun.result() if begun else build_now(name, backend, level, checked)

    def in_parts(label: str, exe: Path, parts: list, env: dict | None = None) -> None:
        # Each part's arguments, and the seconds it has.
        for part in [pool.submit(run, [exe, *argv], f"{label} {argv}", env, timeout) for argv, timeout in parts]:
            part.result()

    one_build = threading.Lock()

    def build_now(name: str, backend: str | None, level: int, checked: bool) -> Path:
        if name in TOGETHER and (backend, level, checked) == (None, 1, False):
            with one_build:
                whole = work / "together"
                if not whole.exists():
                    build_now("together", None, 1, False)
            exe = work / name
            exe.symlink_to(whole)
            return exe
        exe = work / (f"{name}-checked" if checked else name if backend is None else f"{name}-{backend}-O{level}")
        flags = (["--debug-checks"] if checked else ["--release"]) + [f"-O{level}"] + (["--backend", backend] if backend else [])
        with tempfile.TemporaryFile("w+") as said:
            building = subprocess.Popen([coil, "build", str(SOURCES / "tests" / f"{name}.coil"), *flags, "-o", str(exe)],
                                        cwd=SOURCES / "tests", stdout=said, stderr=subprocess.STDOUT, text=True)
            _, status, used = os.wait4(building.pid, 0)
            building.returncode = os.waitstatus_to_exitcode(status)
            said.seek(0)
            if building.returncode != 0:
                fail(f"tests/{name}.coil did not build ({building.returncode}):\n{said.read()[-3000:]}")
        # macOS counts bytes, Linux kilobytes.
        gigabytes = used.ru_maxrss / (1e9 if sys.platform == "darwin" else 1e6)
        print(f"     {exe.name} built with {gigabytes:.1f} GB at most")
        if gigabytes > BUILD_GIGABYTES:
            fail(f"building tests/{name}.coil {' '.join(flags)} took {gigabytes:.1f} GB, more than {BUILD_GIGABYTES}: "
                 "is something long put in place wherever it is called?")
        return exe

    def run(argv: list, label: str, env: dict | None = None, timeout: int | None = None) -> str:
        try:
            result = subprocess.run([str(a) for a in argv], cwd=work, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, timeout=timeout,
                                    env={**os.environ, **(env or {})})
        except subprocess.TimeoutExpired:
            fail(f"{label} did not finish in {timeout} s")
        if result.returncode != 0:
            # What failed may be far before the end, and may not fail again.
            handle, path = tempfile.mkstemp(prefix=f"native-backend-{re.sub('[^A-Za-z0-9]+', '-', label)}-", suffix=".txt")
            with os.fdopen(handle, "w") as whole:
                whole.write(result.stdout)
            fail(f"{label} exited {result.returncode}, all it said is in {path}:\n{result.stdout[-3000:]}")
        return result.stdout

    if args.jobs > 1:
        for name in ("cir-text", *SINGLES, "assembler", "link", "cir-fuzz", "fuzz"):
            if checks.wants(name):
                ahead[name, None, 1, False] = pool.submit(build_now, name, None, 1, False)
        for name in ("optimized", "cir-fuzz"):
            if checks.wants(name) and not args.own:
                ahead[name, None, 0, True] = pool.submit(build_now, name, None, 0, True)
        if checks.wants("toy"):
            ahead["toy", "native", 0, False] = pool.submit(build_now, "toy", "native", 0, False)

    if checks.begin("machines"):
        if machines.result():
            fail(f"the backends of all the machines did not compile:\n{machines.result()}")
        print("ok   the backends of all the machines compile")

    if checks.begin("cir-text"):
        text = build("cir-text")
        print(f"ok   cir-text: {run([text], 'cir-text').strip()}")
        direct = run([text, "--dump-direct"], "direct CIR dump", {"DECLARATIVE_SHOW": "cir:triangle"})
        optimized = run([text, "--dump-optimized"], "optimized CIR dump", {"DECLARATIVE_SHOW": "scir:triangle"})
        check_cir_text(coil, work, direct, optimized, args.clients)

    for name in SINGLES:
        if not checks.begin(name):
            continue
        exe = build(name)
        out = run([exe], name)
        print(f"ok   {name}: {out.strip().splitlines()[-1] if out.strip() else ''}")
        if name == "block-args":
            check_block_arguments(exe, out, work)
        if name == "thumb-words":
            check_refused_operands(exe)
        if name == "optimized" and not args.own:
            run([build(name, level=0, checked=True)], "optimized, checked", {"DECLARATIVE_CHECK": "1"})
            print("ok   optimized with bounds and graph checks")
            report = run([exe], "optimized timing", {"DECLARATIVE_TIMES": "1", "DECLARATIVE_THREADS": "2"})
            for step in ("optimized: 2 functions", ".simplify.run ", ".alloc.run ", ".emit.run "):
                if step not in report:
                    fail(f"missing {step} from the optimized timing report")
        if name == "toy":
            out = run([build(name, backend="native", level=0)], "toy, native O0")
            print(f"ok   toy/native-O0: {out.strip().splitlines()[-1] if out.strip() else ''}")

    if checks.begin("assembler"):
        if tool := shutil.which("llvm-mc") or shutil.which("llvm-mc", path="/opt/homebrew/opt/llvm/bin"):
            out = run([sys.executable, SOURCES / "tests" / "assembly.py", build("assembler"), Path(tool).parent], "assembler")
            print(f"ok   assembler: {out.strip().splitlines()[-1]}")
        else:
            print("     assembler: NOT RUN, no llvm-mc to compare with")

    if checks.begin("link"):
        link = build("link")
        cc = os.environ.get("CC", "cc")
        for base in (None, "1"):
            env = {"LINK_BASE": base} if base else None
            run([link], "link", env)
            aot = work / "link-aot"
            built = subprocess.run([cc, str(SOURCES / "tests" / "link-main.c"), str(work / "out" / "link.o"),
                                    "-o", str(aot)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if built.returncode != 0:
                fail(f"the system linker rejected the backend's object:\n{built.stdout}")
            run([aot], "link, linked by the system linker")
        print("ok   link: in memory and by the system linker, twice")

    if checks.begin("cir-fuzz"):
        # The generated executable images and their arenas live until exit.
        # Bound peak memory independently of the number of seeds requested.
        cir_fuzz = build("cir-fuzz")
        in_parts("cir-fuzz COUNT, FIRST", cir_fuzz, [((min(CHUNK, args.count + 1 - start), start), 300) for start in range(1, args.count + 1, CHUNK)])
        # A value brought back before a loop kept its register past a call after the loop; a loop
        # whose body goes round within was gone through without end; a choice that depends on
        # itself was followed without end; what only a block argument reads was taken to be read
        # past a test it comes before. Seed 290 combines results of two
        # consecutive bottom-tested loops after both have finished.
        for seed in (290, 5255, 5605, 6551, 37970):
            if args.count < seed:
                run([cir_fuzz, 1, seed], f"cir-fuzz seed {seed}", timeout=60)
        print(f"ok   cir-fuzz: {args.count} CIR programs, 0 failed")
        if not args.own:
            print("ok   cir-fuzz, covered:", run([cir_fuzz, "covered"], "cir-fuzz covered", timeout=120).strip().splitlines()[-1])
            # What is said to fit so many bits is tried as the programs run, at each place in the plan.
            few = min(args.count, 500)
            for place in range(1, 6):
                in_parts(f"cir-fuzz, doubting at place {place}, COUNT, FIRST", cir_fuzz,
                         [((min(CHUNK, few + 1 - start), start), 300) for start in range(1, few + 1, CHUNK)], {"DECLARATIVE_DOUBT": str(place)})
            print(f"ok   cir-fuzz, doubting: {few} CIR programs at each of 5 places, 0 failed")

            # With the bounds of the backend's own lists checked. In seed 63918 a row of writes that
            # took a vector made already was weighed by what lies past the end of one.
            checked = build("cir-fuzz", level=0, checked=True)
            few = min(args.count, 1000)
            in_parts("cir-fuzz, checked, COUNT, FIRST", checked, [((min(100, few + 1 - start), start), 300) for start in range(1, few + 1, 100)])
            run([checked, 1, 63918], "cir-fuzz seed 63918, checked", timeout=60)
            print(f"ok   cir-fuzz, checked: {few} CIR programs, 0 failed")

    if checks.begin("fuzz"):
        fuzz = build("fuzz")
        # Separate multiply and add rounding changed an integer conversion.
        # Keep that seed in the short run even when the full range is smaller.
        if args.count < 17398:
            run([fuzz, 1, 17398], "fuzz rounding regression", timeout=60)
        # 16 bits of memory put over a word on x86-64 left what was above the word there.
        if args.count < 715:
            run([fuzz, 1, 715], "fuzz memory operand regression", timeout=60)
        fired: dict[str, int] = {}
        chunks = [(start, min(CHUNK, args.count + 1 - start)) for start in range(1, args.count + 1, CHUNK)]
        # Ways through a loop are parted in one program of some thousands: that one is in the short run too.
        # (Of most, the tests are passed by before the loops are looked at: thread.pass.)
        if args.count < 10918:
            chunks.append((10918, 1))

        def chunk(part: tuple[int, int]) -> tuple[bool, str]:
            try:
                result = subprocess.run([str(fuzz), str(part[1]), str(part[0])], cwd=work, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, timeout=300)
                return result.returncode == 0, result.stdout
            except subprocess.TimeoutExpired:
                return False, ""

        for (start, n), (ok, out) in zip(chunks, pool.map(chunk, chunks)):
            if not ok:
                bad = []
                for seed in range(start, start + n):
                    try:
                        one = subprocess.run([str(fuzz), "1", str(seed)], cwd=work, stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL, timeout=60)
                        if one.returncode != 0:
                            bad.append(seed)
                    except subprocess.TimeoutExpired:
                        bad.append(seed)
                fail(f"fuzz: seeds {bad} fail ({fuzz} 1 SEED shows one); the chunk said:\n{out[-2000:]}")
            for line in out.splitlines():
                if line.startswith("fired:"):
                    for item in line.split()[1:]:
                        name, count = item.split("=")
                        fired[name] = fired.get(name, 0) + int(count)
        never = [name for name, count in fired.items() if count == 0]
        if not fired:
            fail("fuzz: the fuzzer reported no transformations")
        if never:
            fail("fuzz: never fired, so not tested by these programs: " + " ".join(never))
        print(f"ok   fuzz: {args.count} programs, every transformation fired ({len(fired)})")
    shutil.rmtree(work, ignore_errors=True)
    if checks.begin("riscv64", args.riscv64):
        result = subprocess.call([sys.executable, str(SOURCES / "tools/riscv64.py"), coil, "--count", str(args.count)])
        if result != 0:
            return result
    if checks.begin("csmith", bool(args.csmith)):
        result = subprocess.call([sys.executable, str(SOURCES / "tools/csmith.py"), args.csmith, "--jobs", str(args.jobs), *csmith])
        if result != 0:
            return result
    if checks.begin("outputs", args.outputs or args.cross_ports or args.embedded):
        extra = ["--jobs", str(max(2, args.jobs)), *(["--cross-ports"] if args.cross_ports else []), *(["--own"] if args.own else [])]
        if args.embedded:
            extra.append("--embedded")
        result = subprocess.call([sys.executable, str(SOURCES / "tools/outputs.py"), coil, "--count", str(args.count), *extra])
        if result != 0:
            return result
    checks.finish()
    print("native-backend: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
