# Building CIR from C and Rust

Both clients construct [native CIR](../native/cir.pass) in memory. They share
the type rules, immediate fields and control-flow checks used by the
[text reader](../cir/README.md). You can print either syntax or compile the
finished function to an object for the system linker.

## Try the examples

Run these commands at the repository root. Use Python 3.10 or newer and a
Coil compiler at the revision in [`coil`](../coil) or a compatible newer
revision. The build uses `coil` on the path unless you set `COIL` to the
compiler's absolute path.

```sh
python3 clients/build.py
cc -std=c11 -Iout/cir-sdk clients/c/max.c out/cir-sdk/libcir.a -lm -o out/max-c
out/max-c out/max-c.o

cargo run --offline --manifest-path clients/rust/Cargo.toml --example max -- out/max-rust.o
```

Each example prints the function. The optional filename receives the object
file. Link either object into a program that declares
`int64_t max_signed(int64_t, int64_t)`. [The link test](../tests/cir-clients-link.c)
uses the function with signed inputs including both extremes of `int64_t`.

The C build produces `cir.h` and `libcir.a` in `out/cir-sdk`. Use
`--out DIRECTORY` to choose a different location. In another Rust project,
add the local crate to `[dependencies]` using
`cir = { path = "/path/to/coil-stogir-declarative/clients/rust" }`. Cargo
runs the same generator in its own output directory. It needs no external
crates. Set `PYTHON` to choose the interpreter for Cargo.

## One block, two incoming values

These are the builders from [max.rs](rust/examples/max.rs) and [max.c](c/max.c).
The builder creates the entry block and uses its parameters as the
function arguments. The two arms of `condbr` enter the same block with
different values for its one parameter.

```rust
use cir::{Builder, Function, Icmp, I64};

fn build_max() -> cir::Result<Function> {
    let (mut f, [a, b]) = Builder::new("max_signed", [I64, I64], I64)?;
    let (done, [result]) = f.block([I64])?;
    let gt = f.icmp(Icmp::Sgt, a, b)?;
    f.condbr(gt, done.with([a]), done.with([b]))?;
    f.at(done)?;
    f.ret(result)?;
    f.finish()
}
```

```c
#include "cir.h"

CirFunction *build_max(CirError *err) {
    CirBuilder *f = cir_begin("max_signed", CIR_I64, err);
    if (!f) return NULL;
    CirValue a = cir_arg(f, CIR_I64);
    CirValue b = cir_arg(f, CIR_I64);
    CirBlock done = cir_block(f);
    CirValue result = cir_param(f, done, CIR_I64);
    CirValue gt = cir_icmp(f, CIR_ICMP_SGT, a, b);
    cir_condbr(f, gt, CIR_EDGE(done, a), CIR_EDGE(done, b));
    cir_at(f, done);
    cir_ret(f, result);
    return cir_finish(f, err);
}
```

The emitted flat CIR has the following shape.

```cir
fn @max_signed(%v0: i64, %v1: i64) -> i64 {
b0:
    %v3 = icmp %v0, %v1 [predicate=sgt]
    condbr %v3, b1(%v0), b1(%v1)

b1(%v2: i64):
    ret %v2
}
```

## Building a function

Declare the signature and any argument flags before emitting instructions.
Use `CIR_VOID` or `VOID` for a single-result helper with no return value.
An explicit list of return types is empty for void.

| Task | C | Rust |
| --- | --- | --- |
| Dynamic signature | `cir_begin_many(name, types, n, err)` | `Builder::start(name, types)?` |
| Argument with ABI flags | `cir_arg_with(f, ty, flags, sret)` | `f.arg_with(ty, flags, sret)?` |
| Constant word | `cir_iconst(f, -1)` | `f.iconst(-1)?` |
| Constant bits | `cir_const(f, ty, low, high)` | `f.constant(ty, low, high)?` |
| Low eight bits | `cir_trunc(f, CIR_I8, x)` | `f.trunc(I8, x)?` |
| Signed byte to word | `cir_sext(f, byte, 8)` | `f.sext(byte, 8)?` |
| Byte to unsigned halfword | `cir_zext_as(f, CIR_I16, byte, 8)` | `f.zext_as(I16, byte, 8)?` |
| Type inferred from operands | `cir_add(f, a, b)` | `f.add(a, b)?` |
| Stack slot | `cir_alloca(f, 32, 16)` | `f.alloca(32, 16)?` |
| Explicit result type | `cir_load(f, CIR_I64, p, 8)` | `f.load(I64, p, 8)?` |
| Override a default result | `cir_zext_as(f, CIR_I128, x, 32)` | `f.zext_as(I128, x, 32)?` |
| Intern a name | `cir_symbol(f, "helper")` | `f.symbol("helper")?` |
| Return several values | `cir_ret_many(f, values, n)` | `f.ret_many(&values)?` |
| Return nothing | `cir_ret_void(f)` | `f.ret_void()?` |

Use [narrow integers](../cir/README.md#integer-widths) as local values and
block parameters. Operations on matching narrow integers wrap to that
width. Widen the result to a word before returning it or passing it to a
call. Keep C ABI flags on the word.

A normal `add` carries no range promise. Use
`cir_add_with(f, a, b, (CirAddOptions){.fits = 32})` or
`f.add_with(a, b, AddOptions { fits: 32 })?` only if you can promise that
the result fits in 32 signed bits whenever it matters. The backend relies
on that information. For load and store options C spells the keyword
fields `is_signed` and `is_volatile`. Rust uses `signed` and `volatile`.

Declare block parameters before the first incoming edge or entering the
block. For an edge without arguments use `cir_to(block)` in C or pass the
block directly in Rust. C also accepts `cir_edge(block, values, n)`. The
`CIR_EDGE` macro takes one or more values and creates a C compound literal
whose lifetime ends at the end of the enclosing C block. The branch copies
the arguments. End the current block with a terminator before selecting a
new block. Each block can be selected once. The builder checks argument
types at each branch. Once all edges are known, the CIR verifier checks
each operand at its instruction and each edge argument at its source
terminator. A value computed on one arm can only be passed where that
definition is available.

Calls take a symbol or a pointer value. In C use
`cir_call(f, cir_direct(helper, &x, 1), CIR_I64)` or replace `cir_direct`
with `cir_indirect`. In Rust use `let [result] = f.call(helper, &[x], [I64])?;`.
For more examples see the [C tests](../tests/cir-clients.c) and
[Rust tests](rust/tests/builder.rs). They include loops, switches,
several results, indirect calls and debugger metadata.

## Branch measurements

Immediately after `cir_condbr` or `f.condbr(...)?`, call
`cir_branch_profile(f, site, yes, no, misses, samples)` in C or
`f.branch_profile(site, yes, no, misses, samples)?` in Rust. Supply
a nonzero site ID for the matching code and true and false edge
counts. Supply hardware branch misses with their sample count only
if measured. Zeroes for both members of either pair omit it.
See [CIR branch profiles](../cir/README.md#branch-profiles) for the
counter and validity requirements.

## Packed fields

Word loads and stores take any size from 1 through 8 bytes. For example,
`cir_load(f, CIR_I64, p, 3)` and `f.load(I64, p, 3)?` load an unsigned
24-bit field. Use the load options for sign extension. The native code
touches only those three bytes. See [memory sizes](../cir/README.md#integer-widths)
for the other types and restrictions on atomic operations.

## Aligned addresses

An address may be any number unless you say otherwise. After a load or store,
`cir_aligned(f)` in C or `f.aligned()?` in Rust promises that what it touches
is at a multiple of as many bytes, or of a register's if that is less. Some
machines (ARMv4T) otherwise have to go a byte at a time. A volatile access that
a register can hold is done at once, so its address has to be aligned. A wrong promise reads
or writes something else, or stops the program.

## Memory certificates

After an ordinary load or store, an atomic store or a call, use
`cir_access(f, domain, group, path, bytes, grants)` in C or
`f.access(domain, group, path, bytes, grants)?` in Rust. This attaches to
the preceding instruction, including a store with no value handle.
Only use certificates for accesses of 1, 2, 4, 8 or 16 bytes. For a call,
which promises something of all that it writes, give 0 bytes and grants 2.

Use this only when you can guarantee the [access
contract](../cir/README.md#optional-memory-certificates) for the whole
module. A writer with grant bit 1 cannot supply any part of a reader
with grant bit 0 in a different group of the same domain. Specify 1
for reading, 2 for writing, or 3 for both. Omit it if uncertain. Add 4 to a
load whose bytes never change once the function has read them.
The builder checks placement, size and bounds. It cannot verify the
source language's alias rules.

## Lifetimes and errors

- A builder copies names and borrows input buffers just for the call.
  Values, blocks and symbols are distinct, function-local handles.
- C remembers the first error. `cir_error(f)` borrows that message until the
  builder is consumed. `cir_finish(f, err)` consumes the builder on success
  or failure. `CirError` receives a copy of the message. Pass `NULL` if you
  do not need the diagnostic. To abandon construction use `cir_builder_free`.
- Rust returns `cir::Result`. Use `?` to propagate errors. `finish(self)`
  consumes the builder. Both unfinished and finished functions release
  their storage on drop.
- `cir_text`, `cir_sexp` and `cir_object` return buffers owned by the
  finished function. They remain valid until `cir_function_free`. Rust
  exposes the same data as `to_cir()`, `to_scir()` and `compile()?`.
  Keep each builder and its function on one thread.

The default build uses the direct backend and emits one host object per function.
The object writer supports arm64 Mach-O on macOS and AArch64 or x86-64 ELF
on Linux. Link external symbols separately. Use trusted CIR and follow the
target ABI, including register flags and instruction-specific promises.
The checker validates the CIR structure. The target may still reject it.
The object API reports unsupported `tlsaddr` and coverage
instrumentation. These functions can still be built and printed.

## Inline assembly

`cir_asm` and `Builder::asm` take what LLVM's `call asm` does: a template, constraints, the
inputs, and the type of each output that is a value. `target` is the triple that it is for, this
machine if it is not given.

```c
CirType types[] = {CIR_I64};
CirValue args[] = {x, y}, sum;
cir_asm(f, (CirAsm){.text = "add $0, $1, $2", .constraints = "=r,r,r",
                    .args = args, .nargs = 2, .types = types, .count = 1}, &sum);
```

A mistake in it is the builder's error, such as `inline assembly, line 2: ...`. Assembly that may
go to other blocks (`!i`) also gives a number to switch on, 0 for what follows it and 1 for the
first of those blocks: use `cir_asm_goto`, or the second value that `asm` gives in Rust.

## Choose a target

Build the C library with `python3 clients/build.py --targets` or enable
the Rust crate's `targets` feature. This adds the same target resolver,
verifier and module writers used by [Coil clients](../adapter/output.coil).
The original host-object calls keep their behavior in either build.

Resolve before choosing pointer widths, offsets or ABI flags. A target
owns its options and exposes the selected backend, architecture, ABI,
data layout, pointer size and alignment in bytes, byte order, function
address space and LLVM major version when applicable.

Read the size and alignment separately. An ATmega328P has two-byte
data pointers with one-byte alignment. LLVM puts its functions in
program address space 1. MSP430 data pointers are also two bytes,
with two-byte alignment and functions in address space 0. The C field
`cir_target_info(target).program_space` and Rust method
`target.program_space()` report that address space.

For example, given a finished function
`fn` and a destination file `file`, a C caller can write a Wasm module
without a linker.

```c
bool write_wasm(CirFunction *fn, FILE *file, CirError *err) {
    CirTargetOptions options = cir_target_options("wasm32-unknown-unknown");
    options.output = "wasm";
    options.settings.level = 2;
    CirTarget *target = cir_resolve(options, err);
    if (!target) return false;
    CirArtifact *module = cir_compile_for(fn, target, err);
    cir_target_free(target);
    if (!module) return false;
    size_t n = cir_artifact_size(module);
    bool ok = fwrite(cir_artifact_data(module), 1, n, file) == n;
    cir_artifact_free(module);
    return ok;
}
```

Rust can compile several functions together. Here automatic selection
uses LLVM for a 32-bit RISC-V object.

```rust
fn compile_rv32(functions: &[&cir::Function]) -> cir::Result<cir::Artifact> {
    let mut options = cir::TargetOptions::new("riscv32-unknown-none-elf");
    options.features = "+m";
    options.settings.level = 2;
    let target = options.resolve()?;
    assert_eq!(target.pointer_bytes(), 4);
    target.compile(functions)
}
```

| Output | C option | Rust option | Automatic selection |
| --- | --- | --- | --- |
| Relocatable object (default) | `"object"` | `Output::Object` | Native for Apple arm64 and Linux x86-64, direct Wasm for wasm32 and wasm64, LLVM for other triples |
| Standalone WebAssembly | `"wasm"` | `Output::Wasm` | Direct Wasm for wasm32 or wasm64 |
| Verified LLVM IR | `"llvm-ir"` | `Output::LlvmIr` | LLVM |

Set `backend` to `"native"`, `"wasm"` or `"llvm"` in C or use
`Backend::Native`, `Backend::Wasm` or `Backend::Llvm` in Rust to force
a route. Unsupported combinations and failed compiles return a diagnostic.
A selected LLVM route uses LLVM 21 or newer. Put matching `opt` and `llc`
on `PATH` or set `llvm_bin` to their directory. To use LLVM for Wasm,
request an object and link it with `wasm-ld`. Neither direct backend
needs LLVM.

Initialize options with the constructors above. `level` accepts 0 through 3.
To omit the name section and prune unused private functions in a
standalone Wasm module, use `cir_resolve_with_strip(options, true, err)`
in C or `options.resolve_with_strip(true)?` in Rust. The usual resolvers
keep names. Stripping is an error for object and LLVM IR output.

The other settings control the LLVM subprocess timeout, Wasm stack, memory,
table and exports. Set `single_thread` only if memory is private to one
thread. [The option definitions](../adapter/output-target.coil) specify
units and defaults.

- In C, `cir_target_info(target)` returns a description whose strings borrow
  the target. `cir_compile_many(target, functions, count, err)` accepts an
  array of finished functions. In Rust, use `function.compile_for(&target)`
  for a single function or `target.compile(&[&f, &g])` for several.
- Each definition has global linkage. A call can reference another definition
  by name in any order. The first direct call supplies the signature of an
  imported function. Other uses must agree. A symbol referenced only as an
  address is external data. Use the [module API](../adapter/module.coil)
  for explicit declarations, data definitions, aliases and custom linkage.
  Host coverage instrumentation needs a separate machine-specific adapter.
- Compilation borrows the inputs. Both the target and the functions can be
  reused after an error. Result bytes live until `cir_artifact_free` or Rust
  `Artifact` drop, independently of both inputs. A Rust artifact implements
  `AsRef<[u8]>` and dereferences to a byte slice.

[The C test](../tests/cir-targets.c) and [the Rust test](rust/tests/targets.rs)
show independent symbol tables, multi-function output and error handling.
`python3 tools/check.py "$(command -v coil)" --clients --outputs` also links
and executes their artifacts.

## Adding an operation

[`cir.ops`](../cir/cir.ops) drives the native opcode tables, interpreter,
both text syntaxes and both clients. The [schema exporter](../adapter/cir-schema.coil)
reads the expanded descriptors. [The generator](generate.py) turns each
ordinary operation into a pair of typed signatures. It also translates
Coil's emitted C ABI into the private Rust declarations. The build keeps
`cir.json` with the expanded metadata alongside the bindings.

- Enums become named types. Their arguments come before value operands.
- Fields marked `optional` have a zero default and appear in the operation's
  options struct. A builder with `_with` accepts that struct. All field
  checking and bit packing happen in [the shared builder](../adapter/cir-build.coil).
- Signature, block, call, return and debug-reference helpers express native
  structure. An ordinary new operation needs no helper. A new structural
  form or target lowering needs its own implementation.
- Regenerate the C header and library together. The builder checks the
  expanded schema ID to catch mismatched clients. Cargo tracks the input
  files and rebuilds automatically.

Run `python3 tools/check.py "$(command -v coil)" --clients-only` to compile
and run both examples, link and execute the emitted objects, and exercise
diagnostics. The check adds an operation only to a temporary `cir.ops`,
then rebuilds both clients and round-trips their output through both
syntaxes. Use `--clients` to include these checks in the full backend suite.
