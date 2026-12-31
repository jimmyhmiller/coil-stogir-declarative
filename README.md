# A declarative native backend

We’re building a native code generator to compete with LLVM on compile time and the speed of the code it produces. Coil is its first compiler integration. It feeds the backend Coil IR (CIR), and the backend takes it from there through optimization, instruction selection, register allocation, and machine-code emission. It’s early days, but the lowest optimization level already has a clear advantage in code-generation time.

For a compiler that already builds CIR, start with the [module output
guide](OUTPUTS.md) and the [standalone client](tests/output.coil).
Stogir can select the native object writer, use an optional LLVM toolchain
for other triples or write WebAssembly modules and linkable objects directly.
The existing single-function native and JIT APIs still work without LLVM.

For a language runtime that compiles as it runs, [`jit/`](jit/README.md) has maps of the
references and other values in a frame at each call.

[Project optimization rules](APPLICATION_RULES.md) let an application adjust
native compiler decisions without rebuilding the compiler. Start with
[a profile-free SQLite policy](policies/sqlite-index.rules) or edit the
[standard profile-guided policy](policies/standard-pgo.rules).

## How it compares with LLVM

| Compared with LLVM | AArch64 macOS | x86-64 Linux |
| --- | ---: | ---: |
| Code generation at `-O0` | **8× as fast** | **10× as fast** |
| Code generation at `-O0` with debug info | **14× as fast** | **16× as fast** |
| Generated-code runtime at `-O0` | 1.00× as fast | 0.87× as fast |
| Optimized runtime vs. LLVM `-O3` (CPU cycles) | 0.91× as fast | 0.83× as fast |

In these benchmarks, we generated code 8–10× as fast as LLVM at `-O0`, and our optimized compiler build used 10–20% more CPU cycles to check its own source. [Benchmark notes](handoff.md)

## How it’s built

The backend describes its internals in small domain-specific languages (DSLs). The files in [`backend/`](backend/), [`targets/a64/`](targets/a64/), [`targets/x64/`](targets/x64/), [`targets/riscv64/`](targets/riscv64/), [`direct/`](direct/), [`cir/`](cir/) and [`native/`](native/) define the IR, optimization rules, pass algorithms, calling conventions, and instruction encodings. Coil readers in [`lang/`](lang/) turn those descriptions into Coil modules as Coil compiles them ([`Coil.toml`](Coil.toml) maps each extension to its reader), and [`rt/`](rt/) provides the runtime they use. [`adapter/`](adapter/) takes Coil’s CIR to the backend.

The backend is developed here. [Coil](https://github.com/jimmyhmiller/coil) runs it as `--backend native`, and takes it as a git dependency pinned to a commit, in its `Coil.toml` and `src/compiler/Coil.toml`. [`tools/`](tools/) are the tools that were Coil’s `scripts/native-backend/`. See Coil’s [native backend reference](https://github.com/jimmyhmiller/coil/blob/main/docs/reference/NATIVE_BACKEND.md) for how Coil uses it.

## Native targets

| Target | Calling convention | Object format |
| --- | --- | --- |
| AArch64 macOS | AAPCS64 with Apple platform conventions | Mach-O |
| x86-64 Linux | System V AMD64 | ELF |
| RV64GC Linux | RISC-V lp64d | ELF, as an object only |

- **`-O0` and `-O1` compile directly from CIR.** The backend walks each function, matches CIR operations against instruction-selection rules, and assigns registers as it emits code. The scalar variables used most keep a register for the whole function. With debug information a debugger is told where each variable is, in the frame or in a register, and how to find each function's caller (`native/cfi.pass`).
- **`-O2` uses an optimizing graph pipeline.** Any higher level is the same. The backend translates CIR into a graph, simplifies it with rewrites and inferred facts, and runs passes such as memory forwarding and loop transforms. It then schedules the graph, selects instructions, allocates registers, and lays out stack frames.
- **Optimized code can be made small.** `module-size!` takes 1 for code little slower than usual, as `-Os` asks of a C compiler, or 2 for the smallest, as `-Oz` does. Blocks that end alike share one ending (`backend/endings.pass`), functions start right after one another, and unrolling, block layout, saved registers and inline copies are weighed by their bytes. A function said to be aligned with `module-aligned!` still is.
- **A client may ask for the light plan in place of the default one** (`module-light!`, `work-light!` in `adapter/machine.coil`; `backend/plans.pipeline`), for a compile that costs about twice the direct one: frame objects become values, stores are forwarded to loads and the graph is simplified, with no loop, range or vector passes. stogir-c and Coil use it for their `-O1`.
- **AArch64 and x86-64 support object emission and in-memory execution.** The backend handles C calling conventions, including variadic calls and aggregate arguments and results. In Coil, the native backend also provides code generation for metaprograms, JIT sessions, and the REPL, and can emit DWARF debug information.

RISC-V is made for and never run on: Coil has no compiler that runs there. It has no vectors
or half-precision floats, which are refused with an error, so a module for it goes to LLVM
unless the native backend is asked for by name.

[ARM](targets/arm/) (ARMv4T, the processor of a Game Boy Advance) is being written: whole
numbers, memory and calls by the compile straight from CIR, at `-O0` and `-O1`, into an
object file for `armv4t-none-eabi`. Floating point is done in whole numbers, by [a step](native/cir-soft.pass)
before that compile and [a library](OUTPUTS.md#floating-point-on-arm). Numbers and addresses are
passed as C has them; a record passed by its bytes, and the optimizer, are refused with an error.
LLVM is the default for it. For `thumbv4t-none-eabi` functions are in [Thumb](targets/thumb/), its
instructions of 16 bits, which are smaller and in a cartridge faster; one that Thumb's rules refuse is
ARM's in the same object file. [`tools/gba.py`](tools/gba.py) makes a Game Boy Advance cartridge of a Coil
program, such as [a ball that the buttons push](examples/gba/ball.coil), for emulators, and
[`tools/gba_play.py`](tools/gba_play.py) plays one without a window.

### Adding a machine

A machine is a directory in [`targets/`](targets/) and a line in
[`targets/all.machines`](targets/all.machines). [`targets/riscv64/`](targets/riscv64/) is the
smallest to start from. What is written for each:

| File | What it says |
| --- | --- |
| `M.machine` | The triples it is for, its object format, its CPU `feature`s, `func-flag`/`asm-flag` mappings, target `setting`s, `native` OS, LLVM `layout`, calling `conventions`, result capacities, its default backend (`default llvm` if optional), and the host it runs on, if Coil runs there. |
| `M.isa`, `M.abi` | Its registers, instructions, and `sched` latencies (composable across `include` / `part` files such as `x64-simd.isa` and `a64-simd.isa`), and its C calling convention (with named `variant`s). |
| `M.lower` | The instructions for each graph node and the templates the passes ask for by name, composable across `include` / `fragment` files (e.g. `a64-{templates,simd}.lower`, `x64-{templates,simd,wide}.lower`). |
| `direct/M.select` | The instructions for each CIR operation, at `-O0` and `-O1`. |
| `elf.layout` or another | Its object file. |
| `M.asm` | Its assembly, for programs that have some: names, constraints, and each instruction as it is written and the bits it is ([`lang/asm.coil`](lang/asm.coil)). `refuse "why"` alone is a start. |
| `room.pass`, `peephole.pass`, `simd.pass` | The passes that are the machine's own, composable via `include` / `part` (e.g. `x64/simd-{convert,wide,masks}.pass`, `a64/simd-order.pass`) and optional when `.needs` gives defaults: a target without vectors needs no `simd.pass`, local instruction rewrites can be written with statically validated `peephole` rules, and dense opcode predicates/maps use O(1) `table` declarations. |

A machine can begin with the compile straight from CIR alone: `only quick` in its `.machine`
says so, as [`targets/arm/arm.machine`](targets/arm/arm.machine) does. It then needs of
`M.lower` just the templates `direct/` asks for, and none of the passes, and is an instance of
[`adapter/only-quick.coil`](adapter/only-quick.coil) and not of `adapter/machine.coil`. What both
share is [`adapter/quick.coil`](adapter/quick.coil).

Everything else is written once for any machine, and compiled for each. What it asks of one
is listed in [`direct/machine.needs`](direct/machine.needs) for the compiler of `-O0` and `-O1`,
in [`direct/`](direct/), and in [`backend/machine.needs`](backend/machine.needs) for the optimizer, in
[`backend/`](backend/), with `= default` for optional capabilities, templates, and hooks; `direct/M.select` and `M.lower` are the machine that gives it. Machine-owned passes declare their own private `state`, `column`, and `tally` storage directly inside `targets/M/` (allocated lazily only for that machine). The last pieces are `adapter/machine-M.instance` and `adapter/quick-M.instance`, and `Coil.toml` names those
and `M.isa` (`native-backend.machine-M`, `native-backend.quick-M` and `native-backend.M.target`). Whatever is missing without a default is an error that names it.

The optimizing adapter can turn a call in return position into a jump,
including when a void wrapper discards a scalar result. It keeps the
frame live if an address into it escaped, even for a call without arguments.
Set `Asm.no-sibling-calls` to keep ordinary calls and disable conversion
of tail recursion to loops. Explicit CIR tail calls retain their semantics.

When optimizing a module for speed, the backend can inline the remaining
direct recursive calls of a small read-only function. It copies complete
levels from one simplified body, subject to instruction, graph and depth
limits. Other callers see the small body. Size optimization, the light
plan, noinline and interposable definitions suppress this expansion.
`DECLARATIVE_CALLS=1` shows the number of copies.

## Inline assembly

[`adapter/inline-asm.coil`](adapter/inline-asm.coil) puts a program's `asm` in a function. It takes
what LLVM's `call asm` has: a template (`$0`, `${0:w}`, `$$`, `$(att$|intel$)`), constraints
(`=&r`, `0`, `{x0}`, `I`, `*m`, `{@ccz}`, `!i`, `~{memory}`) and the inputs. A front end calls
`plan`, reports `.problem` and `.line` if the assembly is wrong, and else calls `put!`, which gives
the outputs. C and Rust clients have it as `cir_asm` and `Builder::asm`.

- Every fact about a machine is in its `.asm` file. [`rt/inline-asm.coil`](rt/inline-asm.coil), which
  gives operands their registers, and [`rt/assembler.coil`](rt/assembler.coil) know none. To add an
  instruction is to add a line there; `tests/assembly.py` then compares it with LLVM's assembler.
- Operands get registers when the assembly is put in the function, which makes it a `shimcall`. The
  optimizer keeps every one that has code, in its place among accesses of memory, also if nothing
  uses what it gives.
- AArch64, x86-64 (AT&T's syntax and Intel's) and RISC-V have it. On ARM and Thumb it is refused.
- What is not there is an error at its line: instructions that a table lacks (AVX and SVE among
  them), other sections, `.p2align`, `.cfi` directives, operands of 128 bits that are whole
  numbers, and symbols as immediate numbers on x86-64.

## Block arguments in CIR

The function signature declares the entry block's parameters. A call
supplies the entry arguments. A branch supplies the arguments for its
chosen destination. Each transfer binds the parameters simultaneously,
so a loop can swap two values and two arms can reach the same block
with different arguments.

```text
fn @difference(%c: i64, %a: i64, %b: i64) -> i64 {
entry:
    condbr %c, join(%a, %b), join(%b, %a)
join(%x: i64, %y: i64):
    %d = sub %x, %y
    ret %d
}
```

The [builder](native/README.md#building-blocks) can declare these parameters
explicitly or infer them from variable definitions and uses. The builder
and the [text reader](cir/README.md) check that each argument is available
at the branch that passes it. The
[executable examples](tests/block-args.coil) cover both forms.

## Using Stogir with rustc

[stogir-rustc](https://github.com/jimmyhmiller/stogir-rustc) is an experimental
rustc backend that runs on this one, for Cargo's debug and release builds on
Apple silicon and Linux. It was developed here until December 2026, and has its
history from here.

### Reductions

A loop like `*out += a[i] * b[i]` can spend much of its time storing
intermediate results. Moving those stores past a read of `*out` would
change the answer. [Loop analysis](backend/loops.pass) first looks for
stores that dominate the only exit and cannot overlap any other access.
It can move several independent fields to that exit.

When the addresses depend on runtime inputs, [range checks](backend/guards.pass)
bound subscripts before computing byte spans. They cover the initial
index and reject wraparound. A failing check keeps the original scalar
loop. Calls, volatile and atomic operations, barriers and unsupported
exits prevent this transformation.

[SIMD lowering](backend/lanes.pass) can accumulate independent output
columns in parallel. Each floating-point lane still evaluates its terms
in the original order. For modular integer sums it can also combine
terms of a single output. If the output overlaps a later input, it can
publish the sum before the overlap, run the conflicting group in scalar
order and resume vector work. The target descriptions set the minimum
number of groups needed to justify the setup.

## Vectorization

The [loop vectorizer](backend/vectors.pass) chooses a group size from the
widths of the loads, arithmetic and reductions. It can check distances
between streams before entering a vector loop. For example, an update to
`dst[i]` can be safe when the buffers coincide and unsafe when `dst` starts
one element after `src`. Short trips, tails and failed guards can still take
a scalar path. [Straight-line packing](backend/straight.pass) and
[combining adjacent vectors](backend/pairs.pass) also affect the generated
instructions.

Use the [vectorization comparison](tools/README.md#comparing-vectorization-with-llvm)
to find which loops use SIMD, where the generated code spends more cycles
than Clang, and what compiling each input costs. Start with a family and
input length, then select a kernel to inspect its scalar C and both
disassemblies.

## Reading and writing CIR

[Textual CIR](cir/README.md) has a flat SSA syntax (`.cir`) and an
S-expression syntax (`.scir`). Both use typed block parameters and pass
values on branches. LangKit parses each syntax. The shared reader builds
the same native CIR functions as the compiler frontends.

```sh
mkdir -p out
coil build adapter/cir-cli.coil --release -O1 -o out/cir
out/cir --check tests/cir-text/sum.cir
out/cir --to scir tests/cir-text/sum.cir
out/cir --to cir tests/cir-text/abs.scir
```

Set `DECLARATIVE_SHOW=cir:sum` or `DECLARATIVE_SHOW=scir:sum` when running
a compiler built with this backend to inspect the function named `sum`.

The [C and Rust clients](clients/README.md) build native CIR directly and
emit text or a host object. The [target API](clients/README.md#choose-a-target)
also compiles one or more functions to native or cross-target objects,
verified LLVM IR and standalone WebAssembly. The [cir command](cir/README.md#compile-a-program)
compiles either text syntax to those same outputs. The operation builders
are generated from the same [operation declarations](cir/cir.ops).

## The DSLs

| File | What you describe |
| --- | --- |
| [`.ir`](backend/nodes.ir) | Graph node types, operands, results, and semantics, composable across dialect files via `include` / `dialect` with `requires CONST` auto-gating (e.g. [`simd.ir`](backend/simd.ir), [`wide-simd.ir`](backend/wide-simd.ir), [`x86.ir`](backend/x86.ir)). The node definitions give the optimizer and rule tests a shared definition of what an operation means. |
| [`.ops`](cir/cir.ops) | CIR types, operations, operand and result constraints, named immediates and semantics. These declarations also drive the clients, text reader, printer and reference interpreter. |
| [`.syntax`](cir/cir.syntax) | LangKit grammars for the flat and [S-expression](cir/scir.syntax) spellings of CIR. |
| [`.rewrite`](backend/simplify.rewrite) | Graph patterns and their replacements, with guards for rules that only apply under certain conditions (auto-gated on dialect requirements). |
| [`.flow`](backend/facts.flow) | Facts about values and how to derive them from inputs. Rewrite guards can use facts such as a value’s upper bound on bit width. Facts can also be [of blocks and nodes](backend/block-facts.flow), found for all blocks and kept, or [solved for what is asked](backend/known-divisors.flow). |
| [`.pass`](backend/alloc.pass) | Compiler algorithms that work over entities such as nodes and blocks, composable via `include` / `part`, plus statically validated N-instruction `peephole` rewrite blocks and O(1) `table` lookups. A pass declares typed columns for its data (including private target-owned state in `targets/M/*.pass`), while the modular pass compiler (`lang/{decls,needs,unit,pass-expr,peephole,pass}.coil`) handles storage and code generation. |
| [`.isa`](targets/a64/a64.isa) | Registers, register classes, instruction operands, `sched` issue latencies, and the bits or bytes that encode each instruction, composable across `include` / `part` files. For a machine with no registers, [WebAssembly](targets/wasm/wasm.isa), what each instruction takes from its stack and leaves there. |
| [`.abi`](targets/a64/a64.abi) | Calling convention details such as argument and result registers, stack placement, frame conventions, and named `variant`s. Or, for a machine without registers, what C's types are on its stack: [WebAssembly](targets/wasm/wasm.abi). |
| [`.lower`](targets/a64/a64.lower) | Rules that match graph nodes and emit target instructions, plus reusable instruction templates, composable across `include` / `fragment` files. For a machine with no registers, [WebAssembly](targets/wasm/wasm.lower), the rules are of CIR operations, and write for a stack. |
| [`.select`](targets/a64/direct/a64.select) | Rules that select instructions directly from CIR during the `-O0` and `-O1` walk. |
| [`.layout`](targets/a64/macho.layout) | The ordered blocks and fields that make up an object file, including headers and relocation records, composable across `include` / `fragment` files (e.g. shared [`elf64-sections.layout`](targets/elf64-sections.layout) and [`elf32-arm-sections.layout`](targets/elf32-arm-sections.layout)). Also how the file writes a C name, and whether another image may replace a definition it exports. Or a file of a program's own records, with lengths and counts that come before what they are of: [WebAssembly](targets/wasm/module.layout). |
| [`.machine`](targets/a64/a64.machine), [`.machines`](targets/all.machines) | Target triples, object formats, CPU `feature`s, `func-flag`/`asm-flag` mappings, `setting`s, LLVM `layout`, calling `conventions`, result capacities, and the list of machines. |
| [`.needs`](direct/machine.needs) | What passes that are written once for any machine ask of one: registers, conventions, instruction templates, and selection, with `= default` for optional capabilities and hooks. |
| [`.unit`](backend/optimizer.unit) | The set of schemas, target descriptions, rules, and passes that make up a compiler. |
| [`.pipeline`](backend/plans.pipeline) | Named plans and composable `inline plan`s that order passes, repeat steps until stable, gate steps at compile time with `when target.CONST`, and statically enforce `analysis ... owns COL...` / `contract` / `ensure` freshness invariants. |

The [calculator in `tests/toy/`](tests/toy/) is a small example you can read end to end. Its rewrite file contains this rule:

```text
rule times-two : TIMES(x, LIT 2) => PLUS(x, x)
```

The calculator defines those nodes in its own `.ir` file and uses a `.flow` file to infer how many low bits may be set. Its pipeline simplifies expressions, solves those facts, then runs more rewrites using the results. It uses the same readers as the native backend.

## Tests

The suite checks rewrite rules and facts against node semantics, links objects in memory and through the system linker, and exercises calling conventions. It also compares randomly generated programs with reference evaluators for both the direct CIR and optimizing graph paths.

The optimizing compiler reuses pass storage within each worker. A pipeline
restart preserves settings and tallies for the current graph. Starting a new
function clears them, including the tallies that decide whether to run
simplification again. The CIR fuzzer compiles each function both ways, first
with the worker's previous storage and then with fresh storage. It compares
code, relocations and location information before running the result. To
exercise a split switch followed by a function sensitive to an extra pass,
run `cir-fuzz 4 121` from a test build.

Run the suite on AArch64 macOS, x86-64 Linux or AArch64 Linux with a Coil compiler as recent as the sources (the commit in [`coil`](coil) or later):

```sh
python3 tools/check.py "$(which coil)"   # --count N: programs each fuzzer runs (6000)
```

Add `--clients` for C and Rust, or `--clients-only` for their tests
and the CIR text fixtures. These checks use a C11 compiler and Cargo.
On x86-64 Linux and Apple silicon, `--outputs` also exercises the module
API, textual driver, target-aware C and Rust clients, external C callers,
LLVM verification and Wasm execution. CI runs both `--clients` and
`--outputs`. [Output validation](OUTPUTS.md#validation) lists the tools
and cross-target checks.

Add `--part NAME` to run only one part of the checks asked for; `--parts` lists the parts.
CI runs each on a Linux machine of its own. A new check goes into one of the `PARTS` in
`tools/check.py`, and every run stops with an error if it is in none.

Add `--riscv64` to run RISC-V code too, or run [`tools/riscv64.py`](tools/riscv64.py) by itself.
It compares every CIR operation with the host's own code, random calls to and from C with
Clang's, and random CIR programs with the interpreter, at every level under QEMU. It needs a
Clang that knows RISC-V, `ld.lld` and `qemu-system-riscv64`.
[`tools/arm.py`](tools/arm.py) does the first and the last of these for what there is of ARM, and plays that ball
in mGBA; `--outputs` runs it on Linux.

The [explorer](explorer/) shows what the backend did to a program: each pass, each rule that fired, the graph after every step and the code, in a Mac window or as text and JSON.

Coil runs the same tests on the commit it pins with `scripts/tests/native-backend.py`. The other tools in [`tools/`](tools/) run from a Coil checkout.

## License and credits

[MIT](LICENSE), with [CIR’s operation declarations](cir/cir.ops) under [Apache 2.0 with the LLVM exception](LICENSES/). The [NOTICE](NOTICE) traces the backend’s lineage through coil-stogir and Dmitry Stogov’s IR, and through coil-tpde and TPDE.
