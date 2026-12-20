# A declarative native backend

We’re building a native code generator to compete with LLVM on compile time and the speed of the code it produces. Coil is its first compiler integration. It feeds the backend Coil IR (CIR), and the backend takes it from there through optimization, instruction selection, register allocation, and machine-code emission. It’s early days, but the lowest optimization level already has a clear advantage in code-generation time.

For a compiler that already builds CIR, start with the [module output
guide](OUTPUTS.md) and the [standalone client](tests/output.coil).
Stogir can select the native object writer, use an optional LLVM toolchain
for other triples or write WebAssembly modules and linkable objects directly.
The existing single-function native and JIT APIs still work without LLVM.

## How it compares with LLVM

| Compared with LLVM | AArch64 macOS | x86-64 Linux |
| --- | ---: | ---: |
| Code generation at `-O0` | **8× as fast** | **10× as fast** |
| Code generation at `-O0` with debug info | **14× as fast** | **16× as fast** |
| Generated-code runtime at `-O0` | 1.00× as fast | 0.87× as fast |
| Optimized runtime vs. LLVM `-O3` (CPU cycles) | 0.91× as fast | 0.83× as fast |

In these benchmarks, we generated code 8–10× as fast as LLVM at `-O0`, and our optimized compiler build used 10–20% more CPU cycles to check its own source. [Benchmark notes](handoff.md)

## How it’s built

The backend describes its internals in small domain-specific languages (DSLs). The files in [`backend/`](backend/), [`targets/a64/`](targets/a64/), [`targets/x64/`](targets/x64/), [`direct/`](direct/), [`cir/`](cir/) and [`native/`](native/) define the IR, optimization rules, pass algorithms, calling conventions, and instruction encodings. Coil readers in [`lang/`](lang/) turn those descriptions into Coil modules as Coil compiles them ([`Coil.toml`](Coil.toml) maps each extension to its reader), and [`rt/`](rt/) provides the runtime they use. [`adapter/`](adapter/) takes Coil’s CIR to the backend.

The backend is developed here. [Coil](https://github.com/jimmyhmiller/coil) runs it as `--backend native`, and takes it as a git dependency pinned to a commit, in its `Coil.toml` and `src/compiler/Coil.toml`. [`tools/`](tools/) are the tools that were Coil’s `scripts/native-backend/`. See Coil’s [native backend reference](https://github.com/jimmyhmiller/coil/blob/main/docs/reference/NATIVE_BACKEND.md) for how Coil uses it.

## Native targets

| Target | Calling convention | Object format |
| --- | --- | --- |
| AArch64 macOS | AAPCS64 with Apple platform conventions | Mach-O |
| x86-64 Linux | System V AMD64 | ELF |

- **`-O0` and `-O1` compile directly from CIR.** The backend walks each function, matches CIR operations against instruction-selection rules, and assigns registers as it emits code.
- **`-O2` uses an optimizing graph pipeline.** Any higher level is the same. The backend translates CIR into a graph, simplifies it with rewrites and inferred facts, and runs passes such as memory forwarding and loop transforms. It then schedules the graph, selects instructions, allocates registers, and lays out stack frames.
- **Both targets support object emission and in-memory execution.** The backend handles C calling conventions, including variadic calls and aggregate arguments and results. In Coil, the native backend also provides code generation for metaprograms, JIT sessions, and the REPL, and can emit DWARF debug information.

The optimizing adapter can turn a call in return position into a jump,
including when a void wrapper discards a scalar result. It keeps the
frame live if an address into it escaped, even for a call without arguments.
Set `Asm.no-sibling-calls` to keep ordinary calls and disable conversion
of tail recursion to loops. Explicit CIR tail calls retain their semantics.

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

## The DSLs

| File | What you describe |
| --- | --- |
| [`.ir`](backend/nodes.ir) | Graph node types, operands, results, and semantics. The node definitions give the optimizer and rule tests a shared definition of what an operation means. |
| [`.ops`](cir/cir.ops) | The linear CIR instruction set, including opcode numbers, operands, immediates, and operation semantics. The same descriptions feed instruction selection and the reference interpreter. |
| [`.rewrite`](backend/simplify.rewrite) | Graph patterns and their replacements, with guards for rules that only apply under certain conditions. |
| [`.flow`](backend/facts.flow) | Facts about values and how to derive them from inputs. Rewrite guards can use facts such as a value’s upper bound on bit width. |
| [`.pass`](backend/alloc.pass) | Compiler algorithms that work over entities such as nodes and blocks. A pass declares typed columns for its data, while the language implementation handles the columns’ storage. |
| [`.isa`](targets/a64/a64.isa) | Registers, register classes, instruction operands, and the bits or bytes that encode each instruction. |
| [`.abi`](targets/a64/a64.abi) | Calling convention details such as argument and result registers, stack placement, and frame conventions. |
| [`.lower`](targets/a64/a64.lower) | Rules that match graph nodes and emit target instructions, plus reusable instruction templates. |
| [`.select`](targets/a64/direct/a64.select) | Rules that select instructions directly from CIR during the `-O0` and `-O1` walk. |
| [`.layout`](targets/a64/macho.layout) | The ordered blocks and fields that make up an object file, including headers and relocation records. Also how the file writes a C name, and whether another image may replace a definition it exports. |
| [`.unit`](targets/a64/a64.unit) | The set of schemas, target descriptions, rules, and passes that make up a compiler. |
| [`.pipeline`](backend/plans.pipeline) | Named plans that order the passes. A plan can repeat a group of steps until it stops changing the graph. |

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

On Linux x86-64 or Apple silicon, add `--outputs` to run the module
clients, external C callers, LLVM verification and Wasm execution tests.
[Output validation](OUTPUTS.md#validation) lists the tools and cross-target checks.

Coil runs the same tests on the commit it pins with `scripts/tests/native-backend.py`. The other tools in [`tools/`](tools/) run from a Coil checkout.

## License and credits

[MIT](LICENSE), with [CIR’s operation declarations](cir/cir.ops) under [Apache 2.0 with the LLVM exception](LICENSES/). The [NOTICE](NOTICE) traces the backend’s lineage through coil-stogir and Dmitry Stogov’s IR, and through coil-tpde and TPDE.
