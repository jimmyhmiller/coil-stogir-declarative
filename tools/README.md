# Tools for the native backend

Development tools for the backend in `src/native-backend/`, run from anywhere
after `python3 scripts/dev.py build candidate` (they use
`build/bin/coil-candidate`). Its tests are `scripts/tests/native-backend.py`.

- `selfcheck.sh` — the compiler built by the backend at -O2 rebuilds itself to
  the same object (`build/bin/coil-self`).
- `stress.sh` — the corpus and the self-check under inlining limits far above
  the defaults (`SMALL=`, `GROWTH=`, `ONCE=`).
- `runtime.sh [profile]` — `coil-self` against the candidate (LLVM at -O3),
  each checking the compiler's own source: instructions and cycles, and with
  `profile`, time by function.
- `bisect.sh 'COMMAND'` — which function a trial (`DECLARATIVE_TRIAL`) goes
  wrong in, by halving how many functions it is on for.
- `debugger.sh [stops]` — what lldb shows in the corpus built with `-g` by the
  backend against LLVM's `-O0 -g` build (`debugger-trace.py` takes one trace).
- `csmith.py STOGIR-CC` — random C programs of csmith's at every level, against
  clang (`check.py --csmith STOGIR-CC` runs it after the other tests).
- `rules.py` — whether the rules are the best there are. `shared` reads every
  machine's `.lower` and finds the rules that say what is true of any machine:
  those made by the very calls a smaller pattern is made by, by cause, and the
  patterns that several machines have. It suggests and does not prove: a rule
  moved to `backend/*.rewrite` is checked by `tests/rules.coil`. (It does not
  read `.select` files.) `twice` finds rules that are another over again, and
  those that could be one with a list; `hidden` the rules nothing gets to, for
  one before them takes all they are for; `build` and `needed` what is made
  without each rule; `missing` where clang needs less. `loose` leaves
  each condition of the shared rules out in turn and says which rules are still
  right without it, and `derived` each rule, and says which the others come to
  the same without (both under two minutes). Neither is proof: how numbers have
  to do with one another, and values less than zero, their random examples hardly
  show. Compile programs both ways before taking anything out.
- `disasm.py [a64|x64]` — disassemble the `code:` line a fuzzer seed prints.
- The sweep against LLVM over the corpus, demos, stdlib suites and examples is
  `scripts/tests/stogir-x86-sweep.py`.

## Testing one optimization in a function

At `-O2` and above, `DECLARATIVE_OFF` takes a decimal bit mask. The bit
numbers are listed in [cfg.pass](../backend/cfg.pass). Use
`DECLARATIVE_SHOW='?'` to list the CIR function names and module indices
seen by the compiler. For instance, bit 15 controls jump tables. The
mask is a signed 64-bit integer. To disable bit 63 (combining equality
ladders) on its own, pass `DECLARATIVE_OFF=-9223372036854775808`.

```sh
DECLARATIVE_SHOW='?' stogir-cc -O2 -c sqlite3.c -o base.o
DECLARATIVE_OFF=32768 DECLARATIVE_OFF_FOR=sqlite3VdbeExec \
    stogir-cc -O2 -c sqlite3.c -o variant.o
```

`DECLARATIVE_OFF_FOR` takes exact, comma-separated names. An unset or
empty value leaves the mask applicable to every function. If you also set
`DECLARATIVE_OFF_AT`, both the name and the module index must match.
The name filter works for frontends that submit one function at a time
with index `-1`. It applies when the backend optimizes that function.
Code already inlined into a different function follows its caller's
settings. Check that the selected body changed before timing a variant.

## Seeing what each step did to a graph

`graphs.py` compiles one function and writes a page with its graph after each
step of the [default plan](../backend/plans.pipeline) that changed it. What the
step added and changed is coloured, and what it removed is listed.

```sh
python3 tools/graphs.py sum tests/cir-text/sum.cir     # out/steps/sum.html
python3 tools/graphs.py module.name program.coil       # by coil's own backend, with inlining
```

The arrow keys go from step to step, and V changes between control flow blocks
and the nodes themselves. A value that floats is in no block before the function
is scheduled, so the block it is shown in is an estimate. The blocks are laid out
by the Graphviz plugin `ion-layout`, found beside this repository or by
`ION_LAYOUT`; build it with its `scripts/build.sh`. The file's own comment has
the other options.

## Finding what is decided badly

`flip.py search` makes each of those 64 choices the other way in each benchmark
of llvm-test-suite, times whatever gives other code, and names the functions
that a real gain comes from. A choice that is right in most programs and wrong
in a few is a rule with something missing: the search says where to look, not
what to write.

```sh
python3 -B tools/flip.py search STOGIR_CC --suite SUITE/src --programs Puzzle
python3 -B tools/flip.py compare OLD_CC NEW_CC --suite SUITE/src
```

Where code lies can be worth more than what it does: a first look at nine gains
found three that were only that. So a gain is timed again with the code in
eight places, beside a second build of the unchanged code, and shown only if it
is over 1% and over twice what that second build differs by. The machine need
not be idle, but builds and runs should not outnumber its fast cores (`--jobs`).

Both also take six applications: SQLite, Lua, QuickJS, zlib, bzip2 and CoreMark
(`--programs app/` for only them). They need `--applications`, a directory of
their sources, and `--drivers`, `benchmarks/programs` of stogir-c. Do not leave
them out: a rule that no suite program was slowed by made CoreMark run 6% more
instructions.

`compare` checks that every program two compilers build differently still says
the same, then times it the same way over four places. It exits with 1 if one
does not. A quarter of the programs, by a hash of the name, are marked `held`:
do not tune for them. They say whether a rule helps programs it was not made for.
Cycles come from macOS's own count per process, so timing works only there.

## Checking a change before it lands

`survey.py` compares two compilers over the same programs on Linux, and fails if
one is no longer built, says something else, or got slower:

```sh
python3 tools/survey.py OLD_CC NEW_CC --suite SUITE/src --applications DIR \
    --drivers ../stogir-c/benchmarks/programs --work NEW_FOLDER --lock FILE
```

It counts instructions first, for every program whose code changed. It times
those that changed by over 1%, and the 20 others whose cycles seemed to move
most, one at a time and beside a second run of the old one. It was written after
a fix that made one program 25% slower, with 2% more instructions, had landed
unseen. Programs left untimed when its minutes are over are named. `flip.py
compare` looks harder at a few programs: it moves the code about.

## Comparing vectorization with LLVM

[vectorize.py](vectorize.py) compiles ordinary scalar C with a release
build of `stogir-cc` and LLVM Clang. It checks the answers before measuring
either compiler. A single machine gives a full report. A matched pair of
Apple Silicon and Linux x86-64 runs also gives a [family view](vector_map.py)
and portable comparison. On an x86 host with AVX-512, an optional third
column shows the same compiler pair restricted to x86-64-v3 (AVX2).

Use the same clean backend and stogir-c revisions on both machines. Set
`FRONT` to the stogir-c checkout using this backend and `CLANG` to LLVM
Clang with `llvm-objdump`, `llvm-nm` and `llvm-size` alongside it. Linux
timing needs permission to read hardware cycles and instructions with
`perf_event_open`. For a quick check without hardware counters or report
files, run the first command. The optional stress set adds combinations
that would give particular operators too much weight in the timing grid.

```sh
python3 tools/vectorize.py "$FRONT/out/bin/stogir-cc" --clang "$CLANG" --check --scenarios --stress
python3 tests/vector-evidence.py
python3 tests/vector-map.py
```

For the full comparison set `CPU` to `apple` on the Mac or `x86` on the
Linux host, `SUITE` to a matching llvm-test-suite checkout, and `SOURCES`
to stogir-bench's `out/sources` directory. Omit the last three options to
measure only the generated kernels. Run one benchmark at a time.

```sh
python3 tools/vectorize.py "$FRONT/out/bin/stogir-cc" --clang "$CLANG" \
    --frontend-revision "$(git -C "$FRONT" rev-parse HEAD)" \
    --out "out/vectorization/$CPU" --level 3 --scenarios --stress \
    --rounds 9 --us 250 --compile-rounds 7 \
    --sizes 1 7 16 17 31 64 127 128 1024 4096 65537 \
    --polybench "$SUITE" --tsvc "$SUITE" --sources "$SOURCES"
```

To include the AVX2 column, run the command again on the same Linux
machine with `CPU=avx2` and add `--march x86-64-v3`. The target flag
applies to both compilers and the scalar reference. Use the same
executables for the two x86 targets. The combined report verifies their
hashes and the target flags recorded in both compiler commands.

When running from a source export, supply the corresponding commit
with `--backend-revision`. Put the complete output directories side by
side, then run `python3 tools/vector_map.py out/vectorization`. Open
`out/vectorization/index.html` or unpack `stogir-llvm.zip` and open the
same page offline. The two SVG charts show runtime by length and SIMD
coverage. The combined report checks revisions, source hashes, case sets,
measurement settings and input lengths. Avoid combining files from
different experiments.

### Interpreting the results

- For each case, divide the Stogir median by the LLVM median on the same
  machine. A cycle change of −20% means Stogir used 80% as many cycles.
  The overall result is the geometric mean of these ratios. Each
  variable-length kernel has one case per requested length. Fixed loops
  and straight-line blocks each count once. Alternate inputs, TSVC and
  PolyBench are shown separately. The ±10% band describes the distribution
  of costs. It is not a confidence interval.
- The driver alternates compiler order and times batches. Per-call costs
  include the call and driver loop. Absolute measurements are host-specific.
  Apple uses process counters and Linux uses hardware events in user mode.
  Use the raw samples and median absolute deviations to investigate small
  differences. Elapsed times are particularly sensitive to other work on
  the machine.
- Packed operations or permutations on a reachable path count as SIMD.
  A wide copy alone does not count. A kernel may have several paths or
  spend most of its time outside the vector loop. Use the generated source
  and disassembly to check the explanation for a timing difference.
- Compile speed is Clang elapsed time divided by Stogir elapsed time.
  Both compilers target the host with contraction disabled and math errno
  disabled. Stogir uses one compiler thread. The headline compilation
  processes all generated kernels in one translation unit. Application
  source files measure compilation only. Linking is excluded.
- Correctness checks use an independent scalar build, end-of-buffer guard
  pages, offset buffers, overlapping streams where legal, edge values and
  whole-output comparisons. Equal-zero min/max ties are reported separately
  when the backend selects a different sign from scalar Clang. The
  permitted result is checked against Stogir's bit-level semantics.
- [PolyBench](vector_polybench.py) checks binary output using the original
  computational kernels. [TSVC](vector_tsvc.py) checks that the work ran
  and records its row-index corrections, iteration counts and source hashes.
  The archives include the raw timings, compiler metrics, exact commands,
  generated C, and both compilers' instruction evidence.

## Measuring the size of code

`size.py` compiles whole programs and compares the bytes of their code, for
compilers given as `NAME=PATH,FLAG,FLAG`. The first is what the others are
compared with. `@KEY=VALUE` among the flags sets `DECLARATIVE_KEY`:

```sh
python3 tools/size.py compare clang=clang,-Os small=stogir-cc,-Os \
    smallest=stogir-cc,-Oz --applications DIR --drivers ../stogir-c/benchmarks/programs
```

`functions` lists the functions that grew most, `choices` turns each of the 64
choices off and measures what that does to size, and `run` checks that every
build of the programs says the same and counts its instructions and cycles.
Tables of jumps are in the code on AArch64 here, and beside it in Clang's.

## Timing the optimizer

Run the same compile a second time with `DECLARATIVE_TIMES=1`. For example,

```sh
stogir-cc -O2 -c sqlite3.c -o base.o
DECLARATIVE_TIMES=1 stogir-cc -O2 -c sqlite3.c -o timed.o 2>steps.log
cmp base.o timed.o
```

An optimized compile reports the number of functions, graph construction
and the steps of the [default plan](../backend/plans.pipeline) on stderr.
Each `optimized` row ends with the **sum of wall nanoseconds** over functions
and loop iterations. A step's number identifies its position in the expanded
plan. Sum rows with the same name to compare whole passes. Steps skipped by
a guard have zero cost. The graph row includes per-function setup.

Each worker times its own steps. Totals can exceed elapsed time with several
workers. They exclude guard predicates, code placement, the frontend and
linking. Use separate runs without timers for end-to-end measurements. The
direct pipeline below `-O2` retains its millisecond report.

## Comparing code generation and self-hosted runtime on x86-64 Linux

Use a separate, compatible Coil checkout with the current backend in
`src/native-backend` and a bootstrap compiler with LLVM support. The
example uses Coil d77d62, dynamic LLVM 21 and a fixed CPU. Run from the
Coil source root. Adjust the CPU and paths for your system.

```sh
export COIL_STDLIB="$PWD/src/stdlib"
export LLVM_CONFIG=/usr/lib/llvm-21/bin/llvm-config
export COIL_LLVM_LINK=dynamic
mkdir -p build/bin
coil build src/compiler/dsls/entry.coil --meta-opt=2 --backend llvm --release -o "$PWD/build/bin/host"
taskset -c 3 python3 /path/to/coil-stogir-declarative/tools/compare_coil.py \
    . build/bin/host --perf --repeat 4 --json build/comparison.json
```

Both object builds use the same compiler, source tree, `-O2`,
`--no-debug`, a single code generation thread, and the same system
linker. The program records the compiler's `backend.codegen` span and
total emit-obj wall and CPU time separately. Increase `--builds` to
repeat compilation. One pair can take several minutes. The native
executable must reproduce the host's native object byte for byte.
Each executable then checks the same compiler source. The first pair
warms the cache, subsequent pairs alternate order. The reported ratios
are native divided by LLVM, so smaller is faster. Raw samples go in
the JSON file. Omit `--perf` where user-mode counters are unavailable.

Add `--keep build/measured` to retain the objects and the exact linked
executables in a new directory. The raw object size includes relocations
and symbol tables. Inspect the linked code separately when investigating
instruction cache behavior. From the same checkout and shell, run

```sh
size -A build/measured/native build/measured/llvm
export COIL_STDLIB="$PWD/src/stdlib" COIL_LLVM_LINK=dynamic DECLARATIVE_THREADS=1
for mode in native llvm
do
    taskset -c 3 perf record -e cycles:u -o "build/$mode.perf" -- \
        "build/measured/$mode" check src/compiler/dsls/entry.coil --meta-opt=2
    perf report -i "build/$mode.perf" --stdio --no-children
done
```
