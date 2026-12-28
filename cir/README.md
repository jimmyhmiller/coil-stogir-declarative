# Textual CIR

A file holds one or more functions. Both syntaxes build `native.cir/Func`.
The function below returns its argument's absolute value. The `done` block
takes one parameter. The incoming branch supplies either `x` or its negation.

```cir
fn @abs(%x: i64) -> i64 {
entry:
    %negative = icmp %x, 0 [predicate=slt]
    condbr %negative, flip, done(%x)

flip:
    %y = neg %x
    br done(%y)

done(%result: i64):
    ret %result
}
```

Here is the [same function in the S-expression syntax](../tests/cir-text/abs.scir).

```scir
(fn @abs [x i64] -> i64
  (block entry
    (let negative (icmp x 0 :predicate slt))
    (condbr negative flip (done x)))

  (block flip
    (let y (neg x))
    (br (done y)))

  (block done [result i64]
    (ret result)))
```

## Try it

Run these commands at the project root with the Coil version in [`coil`](../coil)
or a compatible newer version.

```sh
mkdir -p out
coil build adapter/cir-cli.coil --release -O1 -o out/cir
out/cir --check tests/cir-text/sum.cir
out/cir --to scir tests/cir-text/sum.cir | out/cir --to cir
out/cir --to scir tests/cir-text/access.cir -o out/access.scir
out/cir --to cir tests/cir-text/abs.scir
```

The tool reads a file or standard input. It recognizes the extension or,
on standard input, the first token. Use `--from cir` or `--from scir` to
override detection. The default output is canonical text in the input
syntax. Use `-o FILE` to write it to a separate file or `-o -` for standard
output. Comments and source formatting are discarded. `--check` runs the
same parser and semantic checks without printing. Errors include a source
location and the span of the offending text. Exit codes are 0 for success,
1 for input, target or output errors and 2 for invalid command options.

To capture a function as it enters the backend, set
`DECLARATIVE_SHOW=cir:NAME` or `DECLARATIVE_SHOW=scir:NAME` in a compiler
built with this revision. Use an exact function name or quote
`DECLARATIVE_SHOW='cir:*'` for all functions. The existing
`DECLARATIVE_SHOW=NAME` and `DECLARATIVE_SHOW=?` diagnostic modes still work.
The dump goes to standard output.

## Compile a program

Use `--target` with `-o` for compilation. The same command accepts both
syntaxes. For example, build a standalone Wasm module from the
[two-function example](../tests/cir-text/dispatch.cir) and call it in Node.

```sh
out/cir --target wasm32-unknown-unknown --to wasm -O2 --print-backend \
    tests/cir-text/dispatch.cir -o out/dispatch.wasm
node -e 'WebAssembly.instantiate(require("node:fs").readFileSync("out/dispatch.wasm"))
    .then(({instance}) => console.log(instance.exports.dispatch(5n, 11n)))'
```

This prints `18n`. Change the triple to `wasm64-unknown-unknown` to use
64-bit memory. The direct Wasm writer needs neither LLVM nor a linker.

The default compilation output is a relocatable object. The following
examples use LLVM for a RISC-V object, a Thumb-1 object for ARM7TDMI, and
verified textual IR. A freestanding object still needs the target's own
startup code and linker setup to make an executable.

```sh
out/cir --target riscv32-unknown-none-elf --features +m -O2 \
    tests/cir-text/sum.cir -o out/sum.o
out/cir --target thumbv4t-none-eabi --cpu arm7tdmi -O2 \
    tests/cir-text/dispatch.cir -o out/dispatch-thumb.o
out/cir --target x86_64-unknown-linux-gnu --to llvm-ir \
    tests/cir-text/abs.scir -o out/abs.ll
```

- `--backend auto` selects direct Wasm for wasm32 and wasm64, native for
  Linux x86-64 and Apple arm64, and LLVM for other targets. `--to llvm-ir`
  selects LLVM. To require a backend, choose `native`, `llvm` or `wasm`.
  A failed selection or compilation returns an error.
- `--wasm-strip` with `--to wasm` omits the name section and removes
  unreferenced private functions after expansion. Objects and LLVM IR
  reject this option.
- `--print-backend` writes the resolved backend, triple, data pointer size
  and alignment in bytes, calling convention and function address space
  to standard error. For example, `--target avr-unknown-unknown --cpu atmega328p`
  reports two-byte pointers, one-byte alignment and program address space 1.
  Use `-o -` for binary or IR
  output on standard output. The driver only replaces an output file
  after successfully compiling and writing the entire result.
- Optimization levels are `-O0` through `-O3`. `-Os` is `-O2` with small code
  that is little slower, `-Oz` with the smallest. LLVM uses matching `opt`
  and `llc` (version 21 or newer) on the search path or in `--llvm-bin DIR`.
  Set `--relocation pic` or `--relocation static` for LLVM objects.
- Functions may call other definitions in the file, including forward
  references. Imported functions derive their signatures from direct
  calls. Layout, memory accesses and ABI flags must describe the target.
  The same [module rules](../clients/README.md#choose-a-target) apply to
  the C and Rust builders.

To work on the text syntax before a new operation has machine support,
build `adapter/cir-format.coil` for the check and conversion commands.
It shares the compiler's reader, printer and diagnostics, and can be built
independently of the output policies and machine writers.

## Functions and blocks

- In flat CIR, instructions end at a newline, a semicolon or the closing
  brace. `#` and `//` start comments. S-expression CIR ignores line breaks
  and accepts `;` and `#` comments.
- Function arguments are typed. The result after `->` defaults to `void`.
  Write multiple results as `-> (i64, f64)` or `-> [i64 f64]`.
- The first block is the entry. Its parameters appear once in the function
  signature and receive their values from the caller. Branches can target
  any other block, including one declared later. Every block needs one
  final terminator.
- Value names are unique within a function. Block labels have their own
  namespace. A definition must dominate its uses in reachable code. A
  branch uses arguments at its terminator, so a value local to one arm
  can be passed by that arm. Use a block parameter at the join.
- A branch supplies the destination's parameters in order, with the exact
  count and types. They are bound simultaneously, so `br loop(%b, %a)` can
  swap values. Two arms can pass different arguments to the same block.
  See [the sum loop](../tests/cir-text/sum.cir).
- `switch` takes a selector, a default and distinct integer cases.
  `switch %x, other, -1: end(%v), 0: zero` becomes
  `(switch x other (-1 (end v)) (0 zero))`.

## Values and calls

Use the lowercase names in [cir.ops](cir.ops). In flat CIR, `%` introduces
a value and `@` introduces a symbol. S-expressions allow bare locals.
Keep the `%` on numeric locals to distinguish them from integers.
Quote unusual global names as `@"a b"`. Quoted strings support `\\`, `\"`,
`\n`, `\r`, `\t` and `\xHH` byte escapes.

| Flat CIR | S-expression CIR |
| --- | --- |
| `%v = add %a, 1 [fits=32]` | `(let v (add a 1 :fits 32))` |
| `%f: f64 = const [low=0x3ff0000000000000]` | `(let f:f64 (const :low 0x3ff0000000000000))` |
| `%p = alloca [size=16, align=8]` | `(let p (alloca :size 16 :align 8))` |
| `%v: i64 = load %p [bytes=4, signed=true]` | `(let v:i64 (load p :bytes 4 :signed true))` |
| `store %p, %v [bytes=8]` | `(store p v :bytes 8)` |
| `%old = atomic-rmw %p, %v [how=exchange, lacks=7, bytes=8]` | `(let old (atomic-rmw p v :how exchange :lacks 7 :bytes 8))` |
| `%g = sym [symbol=@object, addend=8]` | `(let g (sym :symbol @object :addend 8))` |
| `%r = call %g(%v) -> i64` | `(let r (call g v -> i64))` |
| `%a, %b = call @pair(%v!0x200) -> (i64, i64)` | `(let [a b] (call @pair v!0x200 -> [i64 i64]))` |
| `tailcall @other(%a) -> i64` | `(tailcall @other a -> i64)` |
| `ret %a, %b` | `(ret a b)` |

An inline integer defaults to an `i64` word. In a narrow integer operation
it takes the width of a matching operand or an explicit result type.
On an edge it takes the width of the destination block parameter.
Decimal and hexadecimal literals can specify all 64 bits. A negative literal
must fit in a signed word. Use `const` for a named constant or a high word. Floating
constants are their bit patterns. A bare symbol as a value denotes its
address. `@17` refers to an existing symbol table slot. `@"17"` is a named
symbol. The reader reserves numeric slots before interning names.

The reader infers results when the operation fixes the type or takes it
from an operand. State the type on the binding when needed. For calls,
state the return types after `->` or type every binding. A call with
neither has no results. A tail call can use the enclosing function's
result signature. `!N` on a call argument preserves its ABI flags.

### Memory nobody wrote

A load from a slot or other memory that nothing has written gives no
particular value. Through LLVM it may even be a different one at each use:

```cir
fn @same(%p: i64) -> i64 {
entry:
    %s = alloca [size=8, align=8]
    %v: i64 = load %s [bytes=8]
    store %p, %v [bytes=8]
    store %p, %v [offset=8, bytes=8]
    ret 0
}
```

The two words at `%p` need not be equal. A program may still read such
bits if its result does not depend on them: to set one bit-field of a fresh
record with `and` and `or`, to copy a record with gaps by words, or to load
or divide before it knows whether the value is wanted. It must not branch
on them, use them as an address, or count on two uses agreeing. So setting
a field with `x ^ ((x ^ v) & mask)` needs `x` to have been written.

### Integer widths

Use `i1`, `i8`, `i16` and `i32` for signless values in a function, including
block parameters. The type fixes the number of bits kept after **each**
operation. For example, `@increment` returns 0 for 255 and 1 for 256.

```cir
fn @increment(%x: i64) -> i64 {
entry:
    %byte: i8 = trunc %x
    %sum = add %byte, 1
    %r = zext %sum [bits=8]
    ret %r
}
```

Constants and arithmetic wrap modulo the type's range. The `fits` promise
is unavailable on narrow arithmetic. A quotient with `exact` 1 is said to
leave no remainder, which makes it a shift or a product. Shift counts are `i64` words reduced
modulo the width. Signed comparisons, signed division, signed remainder,
arithmetic shifts and `sext` interpret the high bit as a sign. Comparisons
produce `i64` zero or one. Both `i1` and `i64` can control `condbr` and `select`.

`trunc` keeps the low bits of a wider source up to `i64`. Extend a narrow
source with `sext` or `zext`, specifying its exact width in `bits`. The
destination defaults to `i64` and may be a wider narrow type. Use `lo`
or a word extension to cross the `i128` boundary. Function signatures,
calls and memory operations keep their existing types and ABI flags.
Truncate loaded words and arguments and extend values before stores,
calls and returns. A store still writes the specified byte count.

A word load or store accepts every byte count from 1 through 8. For
example, `%v:i64 = load %p [bytes=3, signed=true]` reads exactly three
bytes and sign-extends bit 23. Without `signed=true`, the high bits are
zero. A three-byte store writes only the low 24 bits of the word. The
native writers split packed fields into smaller accesses, so a packed
operation provides no atomicity. Atomic operations still require a
power-of-two byte count.

For portable output, use 4 bytes for `f32`, 8 for `f64`, and 16 for
`i128` and `v128`. Only word loads take a sign extension flag. The
host-only builder also accepts 4- and 8-byte accesses to the low part
of a vector.

The [native optimizer](../adapter/machine.coil) keeps the width of an
`i8`, `i16` or `i32` across arithmetic and loop edges. It represents an
`i1` as a word holding zero or one. For direct native compilation and the
LLVM and Wasm writers, [word lowering](../native/cir-words.pass) works on
a private copy. It preserves the original value numbers, edge arguments
and source locations, so a caller can reuse the same typed function.

The semantic checks cover the declared operation constraints, SSA,
control flow and returns. A well-formed function may still require a
particular target, ABI or external symbol. The tool does not link or
execute the input.

## Native metadata

See [calls.cir](../tests/cir-text/calls.cir) for a switch with arguments,
several results, an indirect call and a shim with inline code and a relocation.

- Use `trace-pc=@callback` to name a block coverage callback. Other
  function attributes include `needs-low`, `needs-high`,
  `frame-escapes`, `returns-twice`, `unkept`, `pops`, `keeps-none`, `elsewhere`,
  `no-routines`, `copy-loops`, `memory-routine`,
  `no-contract`, `no-lzcnt`, `no-tzcnt`, `no-popcnt`, `no-rounding`,
  `no-updates`, `has-fma`, `sse41`, `avx`, `avx2`, `bmi2` and `avx512vl`. The native builder can also
  infer that a frame address escapes. The program printer preserves the
  original hint even when the builder infers additional escapes.
- `copy-loops=true` allows an independent variable-size copy loop to use
  the platform memcpy routine. Both `no-routines` and `memory-routine`
  take precedence.
- Function parameters support `flags` and `sret`. Mark an infrequent block
  with `cold=true` or `:cold true`.
- Loads and stores support `volatile`. A `shown` store is also volatile.
- `aligned=true` on a load or store promises that its address is at a multiple of as many bytes as
  it touches, or of a register's if that is less. Without it the address may be any, but for a
  volatile access of 1, 2, 4 or 8 bytes that a register can hold: that is done at once, and has to be aligned.
  `loc` is an opaque native source location token. `marks` is the number
  of debugger marks on an instruction. A producer may use a process-local
  address for `loc`. The token survives a round trip, but can differ
  between runs of that compiler.
- When `said` describes a value or its memory, use a name for `of`, as in
  `said [what=65, of=%v!4, loc=1]`. The optional suffix is the starting
  byte within the variable. The reader resolves these references after
  binding the function's values. A value eliminated before printing is
  described as unavailable.
- A `shimcall` takes a symbol or `-1` for inline code. `code` is a string
  of hex byte pairs. `fixes` contains triples of byte offset, relocation
  kind and symbol. `result` names the first return register and `registers`
  lists additional return registers.

### Branch profiles

A conditional branch can carry one optional observation, written in
flat CIR or SCIR as shown below.

```text
condbr %c, hot, cold [profile=(0x1407, 970, 30, 54, 1000)]
(condbr c hot cold :profile [0x1407 970 30 54 1000])
```

All five integers are unsigned 64-bit values. The first is a nonzero
site identity. The producer checks the profile against the function
and branch before attaching the data. The following two count visits
to the true and false edges, in that order. The last two count
mispredictions and observed branch executions for the same site.
Use zero for both counters of a pair when that measurement is missing.
At least one pair must contain observations. Misses cannot exceed
samples. Taken counts and changes of direction do not measure misses.

Call `cir/branch-profile!` with the function, conditional terminator
value and these five fields. Add rows once per branch in increasing
value order. The observations guide optimization only. All targets
must produce the same results if the annotations are removed.

The LLVM writer attaches `branch_weights` to the conditional branch in
true, false order. It shifts both counts down together to at most 31
bits each, keeping at least one visit for each observed edge.
With only miss samples, it leaves the branch unweighted.

On the optimizing native path, edge frequencies guide layout and
weight the work of each arm. The [choice pass](../backend/choices.pass)
uses a miss rate only with at least 256 samples. Otherwise it uses the
target estimate. It prices the distinct operations for all incoming
values together, the selections, the dependence chain and pressure
above the available caller-saved registers. Costs use sixteenths of
a cycle. The per-function settings `branch-miss-penalty` (16 through
1024) and `select-budget` (1 through 512) override the target's miss
penalty and the cap on speculative work respectively. Zero requests
the default. Neither setting weakens the checks on faults or effects.

Saving and restoring a complete function remaps the observed site.
An equivalent value substitution preserves the observed predicate.
A changed entry, a different predicate or a detached projection
invalidates the mapping. A copy made by inlining or by a loop
transform goes each way in the same proportion as the original, but
has no miss samples of its own.

A producer states a hint of its source language, such as C's
`__builtin_expect`, as a profile too: any nonzero identity, 2000
visits for the expected edge and 1 for the other. An edge taken at
most 10 times in 1024 leads to code that is seldom reached, unless it
is the way out of a loop. With
`DECLARATIVE_SHOW` enabled, lines beginning with `; choice` give
the branch and select estimates. The observed probability and miss
rate use 1024 as their denominator and -1 for unknown.

### Optional memory certificates

An ordinary scalar or vector load or store, an atomic store and a call may
each carry one
`access=(domain, group, path, bytes, grants)` attribute. SCIR uses
`:access [domain group path bytes grants]`. All five fields are unsigned
32-bit numbers. A producer interns the names for the entire module.
Choose nonzero domain and group numbers. A path, including zero, identifies
a particular member and representation within the group. Use the exact
access size, one of 1, 2, 4, 8 or 16 bytes. Omit the certificate for
other sizes, for volatile and shown accesses and for other atomic operations.

Grant bit 0 certifies a reader and bit 1 certifies a writer: 1, 2 or 3.
In one domain, a certified write cannot supply any bytes of a certified
read in a different group. That is a semantic promise by the producer.
Different paths alone imply nothing. If two types overlap, assign them a
common group or omit the certificate. Also omit it for uncertain casts,
raw byte accesses and any language mode where the promise cannot be made.

A call takes `bytes` 0 and grant bit 1 alone. It then makes the promise for
everything the callee writes before it returns: none of that supplies a
certified read of another group in this function. It says nothing of what
the callee reads, so stores before the call are kept. The order in which other
threads see an atomic store does not change either.

Grant bit 2, on a load only, promises that the bytes it read stay as they
are while the function runs, whatever is written, called or acquired. Use it
for a word that is written before an object is published and never again,
such as one that says what the object is. The optimizer then reuses the
value, and what a branch on it decided, wherever the first load comes
before. It says nothing of the time before the first load, so no such load
is moved above the tests that guard it.

Grant bit 3, only together with bit 2, promises that the bytes are there to be
read, and are what they will be, wherever the address is not zero. A pass
that knows that much (`native/cir-rounds.pass`) may make the load earlier.

Grant bit 4, on a load of eight bytes as a word, promises that what is read is an
address and is not zero. It may stand alone: 16 says this and nothing of what may be
written there. A comparison of that address with zero, or of one said to be inside the
same object, is then known. It holds where the program makes the load, so it goes where
a pass makes another load in its place.

```cir
store %p, %n [bytes=4, access=(1, 7, 0, 4, 3)]
store %q, 13 [bytes=4, access=(1, 8, 0, 4, 2)]
%v: i64 = load %p [bytes=4, access=(1, 7, 0, 4, 3)]
```

The native optimizer can reuse `%n`'s low word in the final load. A
subsequent untyped read may still see the second store. An exact fact
surviving under this condition applies only to the same address, size,
descriptor and compatible representation. It does not justify removing
a store or moving an access. Physical separation, scalar `kind` and
parameter promises are independent. Other writers can ignore certificates.

The native builder accepts `cir/access!(f, v, domain, group, path, bytes,
grants)` in increasing value order. The table survives finished function
copies. The inliner resolves module names into the destination graph's
table. A producer combining modules must first remap independent domains.
See the [client builders](../clients/README.md#memory-certificates).

## Using the library

The [C and Rust clients](../clients/README.md) build the same native
functions and can print them in either syntax.

Import [`native-backend.cir-read`](../adapter/cir-read.coil),
[`native-backend.cir-write`](../adapter/cir-write.coil) and
[`native-backend.cir-forms`](../adapter/cir-forms.coil) as `read`, `write`
and `forms`. Pass `false` for flat syntax and `true` for S-expressions.

- `(read/parse text sexp arena)` returns a `Result` holding a
  `forms/Program` or a LangKit `source/Diagnostic`. Each entry in
  `(.functions program)` has an `.f` pointer to a native CIR function.
  `(.symbols program)` maps between symbol names and numeric slots.
- `(write/program program sexp arena)` keeps the source's names and
  result signatures. Named constants, symbols and stack slots are
  printed together at the start of the entry block.
- `(write/native f sexp arena)` works on a finished native function.
  It generates missing names and infers return types from a return or
  tail call. A function with neither defaults to `void`. Use
  `(write/with-symbols f table sexp arena)` with a native assembler to
  print known symbol names. Unknown slots print as numeric symbols.
- Keep the input and arena alive through `(forms/release! program)`,
  which frees the separate native allocations. The caller owns the arena
  and any native functions it passed directly to the printer.

[The execution tests](../tests/cir-text.coil) show how to interpret and
compile a parsed function.

## Extending CIR

The [flat grammar](cir.syntax) and [S-expression grammar](scir.syntax)
describe punctuation and capture the same kinds of forms. Neither lists
operation names, predicates or types. [The operation reader](../lang/ops.coil)
expands [cir.ops](cir.ops) into the native numeric definitions, interpreter
and [text schema](schema.numbers) at compile time.

```text
op ADD 10 (a:I64|I128, b:a) : a imm fits optional = a + b
op LOAD 80 (p:I64) yields I64|I128|F32|F64|V128 imm offset optional imm2 shape pack(bytes:8 range(1,16), signed:1 optional) aux kind optional role load = load(p + offset, bytes, signed)
```

An operand may name allowed types or the type of an earlier operand.
`call:I64 from call` means an `i64` defined by a call instruction. For
`caught`, this selects the first result of the call.
`: a` uses the type of operand `a` for the result. A list such as
`: I64|I128` defaults to the first type. `yields F32|F64` requires an
explicit result type. `range` and `power` have inclusive bounds.
`enum` gives the labels in numeric order. `pack` lays out subfields
from the low bit upward. Fields default to zero where that value is
allowed. Mark a field `optional` to place it in the generated clients'
options structs with a zero default. Calls, branches and result bindings
express their structural fields directly in the syntax.

`promises` before the `=` gives a condition that whoever makes the
instruction says will hold. The interpreter stops with a trap where it does
not. The backend relies on it, so an untrue promise in native code can give any
result. `PTRADD` and `ADDI` have one such field, `inside`: 1 says that the
address made is in the same object as `p`, or just past its end, and so is
null only where `p` is. It is 0 unless set, which promises nothing. Set it only
where the source language guarantees it, as C does for a pointer and a number
added. [say-inside!](../native/cir.pass) sets it on an instruction already
built.

For a new ordinary operation, edit `cir.ops`. The reader, checker, printers
and generated C and Rust clients pick it up together. With `--clients`,
[the test runner](../tools/check.py) verifies this by adding an operation
to a temporary copy and rebuilding. New target lowerings and new structural
forms require their own implementation.
