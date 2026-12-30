# Compiling CIR modules

A client chooses a target **before** it lays out data and classifies calls.
Stogir accepts finished `native.cir/Func` values and a symbol table. The
module API lives in this repository. No part of it imports Coil's compiler.

The [cir command](cir/README.md#compile-a-program) compiles a text file
directly. The [C and Rust builders](clients/README.md#choose-a-target)
can emit one or more functions with this same target selection. Use the
module API below for data definitions, linkage and explicit ABI details.

## Try a complete client

Build [tests/output.coil](tests/output.coil) with a Coil as recent as
[the pinned compiler](coil). It defines two arithmetic functions, a loop,
a memory update, an alias and data containing addresses. The C and JavaScript
callers check 5,121 inputs each. From the repository root on Linux x86-64 run

```sh
work=$(mktemp -d)
(cd tests && coil build output.coil --backend native -O0 -o "$work/output")
"$work/output" x86_64-unknown-linux-gnu auto 2 object "$work/native.o"
cc -no-pie tests/output-main.c "$work/native.o" -o "$work/caller"
"$work/caller"
"$work/output" riscv32-unknown-linux-gnu auto 2 object "$work/rv.o" +m
llvm-readobj --file-headers "$work/rv.o"
"$work/output" x86_64-unknown-linux-gnu llvm 2 llvm-ir "$work/example.ll"
opt -passes=verify -disable-output "$work/example.ll"

PATH=/nonexistent "$work/output" wasm32 auto 2 wasm "$work/direct.wasm"
"$work/output" wasm64 wasm 2 object "$work/linked.o"
wasm-ld -mwasm64 --no-entry --export-all --export-table "$work/linked.o" -o "$work/linked.wasm"
wasm-tools validate "$work/direct.wasm"
node tests/output.mjs "$work/direct.wasm" "$work/linked.wasm"
```

On Apple silicon use `arm64-apple-macosx11.0.0` and omit `-no-pie`.
Only the RISC-V and IR commands above need the LLVM backend. The
`wasm-ld` command demonstrates a separate link step for relocatable output.
Node 24 or newer supports memory64 and table64.

## Build a module

In a sibling client's `Coil.toml` add the dependency below. For a release
use a Git dependency pinned to the Stogir commit you tested, as Coil does.

```toml
[dependencies]
native-backend = { path = "../coil-stogir-declarative" }
```

The following library function emits a module with one exported function.
Start with `(target/options "wasm32-unknown-unknown")` and set `.output` to
`"wasm"` for a complete module. The default output is a linkable object.

```coil
(module example)
(import "coil.alloc" :use [Allocator])
(import "native.cir" :as cir)
(import "native.cir-ops" :as op)
(import "native-backend.module" :as mod)
(import "native-backend.output-target" :as target)
(import "native-backend.output" :as output)

(defn generate [(a (dyn Allocator)) (opts target/Options)]
  (-> (Result (slice u8) String))
  (match (output/resolve a opts)
    (Err [reason] (Err reason))
    (Ok [t]
      (let [m (mod/new a t) (mut body) (cir/Func::new)
            f (cast (ptr cir/Func) (mut body))]
        (defer (cir/func-free! f))
        (cir/set-block! f (cir/new-block! f))
        (let [x (cir/arg! f op/T-I64 false)]
          (cir/ret1! f (cir/op2! f op/OP-MUL op/T-I64 x x 0 0)))
        (cir/finish! f)
        (mod/function! m "square" f [op/T-I64] mod/GLOBAL)
        (output/compile m)))))
```

Allocate `a` from `native-backend.rt.scratch/open` using `scratch/allocator`.
Use the returned bytes or copy them out before `scratch/close!`. Names, data,
source locations and CIR bodies are borrowed until compilation completes.
Keep bodies at stable addresses. `cir/func-free!` releases each body's own
storage. Use a separate arena for each concurrent compilation.

Entry block parameters are the function arguments. Inside the body,
[typed block parameters and narrow integers](cir/README.md#integer-widths)
are preserved when the function is reused across targets. Convert narrow
values to and from words at calls, returns and memory operations. Describe
the external C width separately with the ABI flags below.

## Target selection

[Options and Target](adapter/output-target.coil) are public records.
`target/backend-for` predicts the route without starting any tools.
`output/resolve` checks the request and returns `(Result Target String)`.
Use `.pointer-bytes`, `.pointer-align`, `.little-endian`, `.layout`,
`.arch` and `.abi` to choose offsets and ABI pieces. `.program-space`
is the LLVM address space of functions (zero on unified targets). `.options` retains
the request, `.backend` names the selected writer and `.llvm-major` is zero
on the two in-process non-LLVM routes. `target/os-of` classifies the OS
field of both `arch-vendor-os-env` and short `arch-os-env` triples. For
example `aarch64-w64-mingw32` uses `winarm64` and `aarch64-apple-linux-gnu`
uses `aapcs64`. Explicit object formats preserve the ABI, including
`x86_64-linux-gnux32-elf` (`x32`, four-byte pointers) and
`aarch64-windows-gnu-coff` (`winarm64`). Read the resolved pointer width
even on a 64-bit architecture. Both Apple arm64e and arm64_32 use
`darwinpcs`, with different pointer sizes. The generic `target-c` value
means the producer must supply the platform's C argument classification.

| Requested backend | Targets and selection | Output |
| --- | --- | --- |
| `auto` | Native for x86-64 Linux GNU/musl and arm64 macOS/Darwin. Direct for wasm32 and wasm64. LLVM for other triples or an explicit IR request. | By selected backend |
| `native` | x86-64 Linux System V LP64, Apple arm64, and by name RV64GC Linux (no vectors or halves), and `armv4t-none-eabi` and `thumbv4t-none-eabi` (levels 0 and 1; whole numbers of up to 64 bits, and `f32` and `f64` by [routines](#floating-point-on-arm)). A versioned Apple triple sets the Mach-O deployment minimum, with a floor of macOS 11. | `object` |
| `llvm` | Targets registered with the selected LLVM, including native targets and both Wasm widths. Requires 16-, 32- or 64-bit data pointers. | `object` or `llvm-ir` |
| `wasm` | wasm32 or wasm64, including triples with a host suffix | `object` or `wasm` |

`.level` accepts 0 through 3. At level 2, `.size` asks for small code: 1 for
code little slower than usual (`-Os`), 2 for the smallest (`-Oz`). LLVM
gets the attributes `optsize` and `minsize`, and the direct Wasm writer
makes the same code for each. Set `.features` to comma-separated tokens
such as `"+m,+a"` or `"-bulk-memory,-sign-ext"`. Native accepts `lzcnt`
on x86-64 and `lse` on arm64. LLVM accepts `.cpu`, target-specific
features and `.relocation` values `"default"`, `"pic"` and `"static"`.
On LLVM Wasm, `-bulk-memory` also disables LLVM's default copy and
fill subset unless you explicitly request `+bulk-memory-opt`. Use
`target/llvm-features a options` to obtain the same flag string for
an in-process LLVM machine. Direct Wasm features are listed below. A failure in verification or a
selected backend is returned to the client without retrying another route.

Use [verify/validate](adapter/verify.coil) to preflight an assembled module.
`output/compile` calls it automatically. A nonempty diagnostic names the
error. The module boundary checks symbols and their types, call and return
signatures, operand ranges, dominance, CFG edges, target features, immediates
and stack requirements. `verify/capability` gives the per-opcode check
before building a body. [cir/cir.output](cir/cir.output) lists result and
operand patterns, requirements and the names LLVM has for them. Its reader checks
coverage against [cir/cir.ops](cir/cir.ops).

### Exhaustive switches and traps

Use `TRAP` if reaching an arm must stop the program. Use `NEVER` only
when the producer proves the arm cannot execute. As specified in
[cir.ops](cir/cir.ops), a bare `UNREACHABLE` in the exclusive default
block of a switch means that all possible values have named cases.
If the block also serves a named case or has another predecessor, keep
the trap. A named edge and a default edge can have the same predecessor.

The LLVM writer emits `unreachable` for an impossible arm and an
explicit `llvm.trap` call for a trap. Optimized direct Wasm tests an
exhaustive two-case tag once. An exhaustive dense switch can index a
branch table directly after adjusting the tag. Other dense switches
check the high bits before narrowing a 64-bit selector.

### Thumb

`thumbv4t-none-eabi` has the calling convention and limits of `armv4t-none-eabi`, and functions in Thumb's
instructions. Thumb has no rules for products of 64 bits, wide choices and shifts by an unknown count,
rotations, counts of bits, atomic updates or frames of more than 8 KB. A function with one of those is compiled for ARM,
into the same object file, whose symbols say which each is. Code of the one kind calls the other
by the linker: ld.lld puts a few instructions between them where it has to.

### Floating point on ARM

ARMv4T has no instructions for it, so the native backend does it in whole numbers: signs in
place, and the rest by calls with values as their bits, in the registers that whole numbers of
their size have (AAPCS32 without floating registers). An object that does floating point
refers to `__aeabi_dadd`, `__aeabi_fmul`, `__soft_sqrt` and so on (`rt/soft_names.coil`), and
one that divides 64 bits to `__divdi3` and its like. `tools/soft.py COIL armv4t-none-eabi soft.o`
makes a library of them all from `rt/soft_routines.coil`; link it after the object. Its
symbols are weak, so another library's come first; `llvm-objcopy` makes them so. It has what our
own code calls, and not all that a C compiler may, nor C's `sqrt` and `floor`.

## Symbols and calling conventions

Use [native-backend.module](adapter/module.coil) as `mod`. Every CIR symbol
number indexes this module. The builder records duplicate names, invalid IDs
and conflicting definitions for verification. Signatures belong to functions,
initializers to data, and instruction annotations to function definitions.
Mismatches are reported even when the writer would skip that symbol.

* `mod/reserve!` allocates a number before building a recursive function
  or a forward initializer. `mod/define!` takes a finished body and binding.
  Call `mod/result!` once per result in return order. `mod/function!` does
  all three when the number is not needed in advance. `mod/symbol` returns
  a stable pointer to the symbol. Linkage is `GLOBAL`, `LOCAL`, `WEAK` or
  `HIDDEN`. `mod/alias!` names a definition in this module.
* `mod/external!` declares an imported `FUNCTION` or `DATA`. Add each fixed
  parameter with `mod/parameter!` and each result with `mod/result!`.
  `mod/import-function!` accepts slices of parameters and results.
  Wasm function imports default to `env` and the symbol name. Set
  `.import-module` and `.import-name` for other hosts. Global definitions
  default to exporting their names in standalone modules. Set
  `.export-name` to change the host-visible name. In an object the
  linker chooses ordinary exports. A different `.export-name` on a
  `GLOBAL`, `HIDDEN` or `WEAK` function records an explicit export for
  the linker. `LOCAL` functions are private to their object. To make
  an otherwise private function visible to the host, give it `HIDDEN`
  linkage and a distinct export name. Use an alias when another object
  needs a second linker name. Wasm names must be valid UTF-8. Preflight
  checks for duplicate export names in both modules and objects.
* `mod/data!` or `mod/define-data!` takes initial bytes, power-of-two
  alignment, writability and binding. `mod/reference!` replaces a
  pointer-sized field at a byte offset with a symbol address plus a signed
  byte addend. Supply fields in ascending order, without overlap. The
  producer writes other bytes in target byte order. Mark Linux ELF TLS via
  `.tls` and use `TLSADDR` for its address. The initial-exec model requires
  storage assigned at program load. A static initializer cannot take a
  thread-local address.
* Set `.source` on a definition and `.locations` for CIR location IDs to
  emit LLVM source and line information. `.inline` and `.section` request
  LLVM inlining policy and an explicit object section. Direct Wasm writes
  a name section. The existing native assembler API remains available for
  JIT code, platform-specific relocations and native debug records.

The contract is **ABI-lowered CIR**. Stogir cannot recover a source struct
from already flattened arguments or retarget field offsets. Rebuild
target-dependent CIR when switching targets. The `.abi` field distinguishes
`sysv64`, `x32`, `win64`, `darwinpcs`, `aapcs64`, `winarm64`, `riscv32`,
`riscv64` and `wasm`. With `target-c` consult that triple's C ABI.
[tests/output-abi.coil](tests/output-abi.coil) and its
[C peer](tests/output-abi.c) exercise both directions.

| Source or lowered piece | CIR representation |
| --- | --- |
| Word, f32, f64, 128-bit integer or SIMD | `T-I64`, `T-F32`, `T-F64`, `T-I128` or `T-V128`. A word always has 64 bits inside CIR. |
| Pointer | `T-I64` with `cir/AF-ADDRESS`. The ABI and memory fields use the target width. |
| C integer | `mod/narrow bytes signed` for 1, 2, 4 or 8 bytes. Keep the word extended in the body. `mod/RESULT-BIT` describes an i1 result. |
| Result returned in caller storage | First pointer parameter with `cir/AF-SRET`, no register results. |
| Aggregate passed by value | Use `cir/af-byval` for an ABI-managed copy. For caller-managed copies pass the copy with `AF-ADDRESS \| AF-INDIRECT`. Add `AF-LENT` where nothing uses the copy's address once the call has returned (without `AF-INDIRECT`, nor writes there): the frame is then free for the function's other tail calls, and copies are forwarded. A call that lends its own frame must be `CALL`, not `TAILCALL`. So must one that can reach the frame in a way its arguments do not show: mark it with `cir/calls-in-frame!`, or a `TAILCALL` with a `.tail-hint`, which then is an ordinary call. With every such call marked or lent to, a producer may set `.frame-escapes` to false after `finish!`; no other call may then reach the frame, whether by its arguments, by what an earlier call gave back, or by what one kept. For a register aggregate, put the remaining piece count in bits 16–23 of each piece. |
| Multiple register results | Supply ordered types. A call's following `CALLRES` values carry subsequent pieces. The native return-register budget and Wasm multivalue requirement are checked. |

The direct emitter checks the portable Wasm limit of 1,000 parameters.
Count two slots per `I128` and one for a variadic argument area, including
on indirect calls.

Use matching flags on `cir/arg-flagged!` and each `cir/call!` operand.
`mod/function-abi!` sets a single result's flags and the calling convention.
C is the default. LLVM also accepts `Fast`, `Cold`, `Tail`, `SwiftTail`
and the restricted `PreserveNone` register prototype. Direct Wasm accepts
`Tail` as well as C. Direct calls inherit their declaration. An indirect
call uses `cir/none` as the symbol and the function address as the callee.
Use `mod/call-site!` for result flags, a nondefault convention or variadic
status missing from an indirect call. Only set nonnull annotations when
the producer can guarantee them.

For a variadic import call `mod/variadic!` on the declaration, apply C default
promotions and mark each trailing operand `AF-VARIADIC`. CIR has no
`va_start` instruction for a variadic definition. Explicit tail transfers
must be possible with the selected ABI, stack and result convention. Set
`.tail-hint` for an optional sibling call. An explicit `CALL-LAST` cannot
be weakened by this hint, and whoever asks for it answers for the frame:
nothing may use an address in it, or in a by-value parameter, afterwards. When an optional call returns a narrow integer
to a wider caller, the callee's extension is applied before conversion
to the caller's result type. On LLVM WebAssembly set `+tail-call` for a
guaranteed transfer. With that feature, the printer also promotes eligible
return-position calls with matching prototypes and no escaping frame to
`musttail`. Ordinary pointer arguments are eligible, even at `-O0`. Hidden
result pointers and by-value storage need separate ABI handling.

On both Wasm routes, a bit, byte or 16-bit C result travels in an i32.
The emitter truncates incoming values before using them and extends
outgoing values according to their signedness. The same applies to byte
and 16-bit C parameters. Host imports and indirect calls may supply
unspecified upper bits. An optional return-position call to such a
callee can use an ordinary call to perform this conversion. A required
tail transfer delegates the complete return ABI to the target, including
the correct extension if the target is a host function.

Both Wasm emitters use a loop for a self transfer that only forwards
read-only incoming by-value copies. The updated arguments cross their
usual ABI boundaries in parallel. Each copy must remain private and
have sufficient size and alignment. Caller-provided by-value parameters
must point to distinct, complete private copies outside the callee's
stack area, including when called from a host. A required transfer that
would leave copies in released stack space fails validation. An optional
call that needs new copies keeps its call frame until the callee returns.

## LLVM

The [shared printer](adapter/llvm.coil) lowers CIR directly. The optional
[tool driver](adapter/llvm-tools.coil) runs `opt` and `llc` using argument
vectors and private temporary files. Put matching LLVM 21 or newer tools
on `PATH` or set `.llvm-bin` to their directory. Only `opt` is needed for
IR. `llvm-tools/targets a opts` returns the registered-target banner.
Resolution obtains the target machine layout from `opt` before the client
builds any functions. Compilation runs `verify,default<Olevel>,verify` and
then `llc` for object output. A missing tool, a version mismatch, a
nonzero exit, a timeout, empty output or an ignored CPU or feature
fails the request. Tool diagnostics also fail the request, with one
exception. LLVM 21's LoongArch32 advisory on the standardization status
of `ilp32s`, `ilp32f` or `ilp32d` is reported to stderr when it is
the only diagnostic. The default deadline is 300,000 ms per invocation. Set `.llvm-timeout-ms` to zero to remove that deadline.
`.llvm-warnings` prints what a tool warns of on stderr and goes on, for a
client whose IR has loop hints LLVM may not be able to follow.
`.llvm-passes` names passes to run after the level's own, such as
`asan<use-after-scope>`. `.llvm-sections` gives each function and datum
of the object a section of its own.

For a microcontroller, select its actual CPU before resolving the target.
For example, use `avr-unknown-none` and `.cpu = "atmega328p"`. The AVR
and MSP430 targets have two-byte pointers, `size_t` and C `int`. On AVR,
functions live in program space 1. Address-valued CIR arguments and data
fields still use the ordinary pointer representation. Stogir converts
function addresses, references and indirect calls at the LLVM boundary.
For AVR objects at O0 it passes `-optimize-regalloc` to `llc`. Use the
same flag with `llc -O=0` on saved AVR IR. LLVM 21 through 23's fast
allocator can overwrite the source of a sign extension. The optimization
level of the IR and the other code generation passes stays at O0.
These 16-bit targets are available to CIR clients. Coil's language
runtime requires 32- or 64-bit pointers.

LLVM treats a load of memory nobody wrote as `undef`, which may be another
value at each use. The writer does not freeze loads: that costs time, slows
some loops, and would not make two loads agree. See
[what a program may do with such bits](cir/README.md#memory-nobody-wrote).
The writer does freeze a divisor, which it has to read twice.

An embedder with an LLVM TargetMachine can set the backend to `"llvm"`,
use `target/describe opts layout major`, then `llvm/ir m`. This returns
validated CIR translated to text. The embedder must verify and optimize
that text with its own LLVM. Coil uses the same function printer with
its in-process machine and richer debug metadata. For LLVM Wasm, keep
the reference legalization pass after optimization when using externref.
See [llvm-references.coil](adapter/llvm-references.coil) and
[the runtime definitions](targets/wasm/builtins.ll). Optimization can
introduce wide operations even when the input uses only 64-bit values.
LLVM Wasm objects include weak definitions for these integer helpers.
The linker can discard unused definitions.

Wasm and bare-metal LLVM triples (OS `none`) also get weak implementations
of memory libcalls unless the module provides the symbol. The shared
[runtime](adapter/llvm-runtime.coil) uses target-width `size_t` and
[byte loops](targets/freestanding/memory.ll) with builtin recognition
disabled. With `+bulk-memory`, Wasm uses [intrinsic wrappers](targets/wasm/bulk.ll)
for copies, moves and fills. For portable CIR, provide valid memory
ranges. Use `MEMMOVEV` if source and destination may overlap. Other
operations may still require target compiler-rt, libc or libm, just as
for a C object.

Portable operations include CFG and parallel transfers, total integer
division, shifts, overflow, i128 arithmetic, saturating float conversion,
vector operations, unaligned and packed accesses, atomic updates, stack
save/restore, dynamic allocation and memory intrinsics. Target-dependent
instructions are checked separately. For example, `FRAMEADDR` needs a
physical frame, `THREAD-POINTER` needs a supported platform mapping,
and x87 and ISA-specific SIMD operations require the matching native
writer. The module API rejects arbitrary `MACHINE` fragments, pinned
`SHIMCALL` operations, exception landing-pad contracts and the reserved
`VLOAD-LANE` opcode whose CIR declaration supplies no lane information.

## Direct WebAssembly

For a Wasm-only binary import [native-backend.wasm](adapter/wasm.coil).
`wasm/resolve` and `wasm/compile` have the same signatures as their
`output` counterparts. They require neither the LLVM adapter nor a process
launcher. [tests/wasm-only.coil](tests/wasm-only.coil) is a runnable client.

Its instructions are declared in [targets/wasm/wasm.isa](targets/wasm/wasm.isa): the number of
each, its operands, and what it takes from the stack and leaves there. Which of them compute an
operation is in [targets/wasm/wasm.lower](targets/wasm/wasm.lower): integers, 128 bits, floating
point, vectors, loads, stores, atomics, copies and fills, the stack's pointer, and the loops that
read or write many places at once. Its [reader](lang/stack_rules.coil) follows what is on the stack through every
rule, so one that takes what is not there, or leaves something else than the result, does not build.
What C's arguments and results are on the stack, and where those are
that a function does not name, is in [targets/wasm/wasm.abi](targets/wasm/wasm.abi). Where blocks
and loops begin and end is found by [cir/output-structure.pass](cir/output-structure.pass), which
names no instruction. [targets/wasm/locals.pass](targets/wasm/locals.pass) finds what is known, what is
needed, what is computed where it is read, and which local each other value has.
Beside it, each in a file of its own, is what the writer decides before it writes:
[which functions are written where they are called](targets/wasm/expand.pass) and which are [only a
test for some constants](targets/wasm/membership.pass), [which records are kept in locals](targets/wasm/records.pass),
[which loops are done several rounds at a time](targets/wasm/loops.pass), what [calls](targets/wasm/calls.pass)
need in memory, what a [tail call](targets/wasm/tail.pass) may keep of its caller, [which local or load
can be used again](targets/wasm/reuse.pass), how [branches and switches](targets/wasm/jumps.pass) go, [which
functions a final module needs](targets/wasm/reach.pass), and [the numbers](targets/wasm/numbers.pass) of its
types, functions and data. The writer in `adapter/wasm*.coil` walks the function and has the state of that:
the locals, what is open around it, and what a linker is to fill in.
[targets/wasm/module.layout](targets/wasm/module.layout) is the file, for a module that runs and for an
object. What takes long is written as text, in
[targets/wasm/math.wat](targets/wasm/math.wat).

`.output = "wasm"` writes an instantiable binary in one pass through the
module API. It has no implicit start function. Supply a host object for
each declared import. Calls through function pointers use the function
table, with index zero reserved for null. Function address fields have
zero addend. Data exports are globals holding linear-memory addresses.
Pass i64 values to JavaScript as BigInt. WebAssembly pointers and table
indices use i32 on wasm32 and i64 on wasm64. `T-REF` is an opaque externref
value and cannot reside in memory. A CIR i128 is two i64s, low word first.
For C, lower indirect and aggregate returns according to the target ABI
before constructing the signature.

| Standalone option | Default and contract |
| --- | --- |
| `.data-base` | 1,024. Data segments are placed at aligned addresses. |
| `.stack-size` | 1 MiB, a multiple of 16. The linear stack grows down above static data. Allocation checks for underflow. |
| `.memory-max` | Zero omits a private maximum or uses 4 GiB for shared memory. Explicit maxima are in bytes, multiples of 65,536. |
| `.import-memory` | False. Set true to supply `env.memory` of matching width, limits and sharing mode. |
| `.export-memory`, `.export-stack` | True. Exports `memory` and `__stack_pointer`. `__heap_base` is the first address available for allocation. |
| `.export-table` | False. Set true for host access to a used `__indirect_function_table`. |
| `.strip` | False. Omit the `name` section and remove functions without a remaining reference in the module. |

At O2 and O3, standalone modules omit private functions unreachable
from exports and static data. The [reachability pass](targets/wasm/reach.pass)
follows aliases, direct calls and symbolic addresses. It keeps all
declared imports, including unused imports, and all data definitions.
By default, reachable source functions retain their names and bodies,
even when every call site expands inline. Set `.strip` for smaller
modules. In that mode, an address, export or non-expanded transfer
keeps the function callable, and inlined bodies still contribute their
own references. Stripping also removes unreachable functions at O0
and O1. It retains the `target_features` contract. Engine inlining
decisions can change with function count, so measure the stripped form
when execution speed matters. Relocatable objects retain linker symbols
and reject `.strip`.

For concurrent instances over one imported shared memory, arrange
initialization before workers start and assign disjoint stacks. An active
data segment is written on each instantiation. A shared-memory object link
can instead use the linker's passive initialization. See
[output-workers.mjs](tests/output-workers.mjs).

`.output = "object"` writes a relocatable Wasm binary including `linking`,
segment information, symbols, relocations and `target_features`. Use this
form for imported data and separate compilation. The linker controls
memory layout, stack, exports and resolving runtime symbols. Example for an
object using atomics at the 32-bit width, with a one MiB stack, is

```sh
wasm-ld -mwasm32 --no-entry --export-all --shared-memory --max-memory=4294967296 \
  -z stack-size=1048576 input.o -o linked.wasm
```

`.features` selects proposals. Prefix a name with `+` or `-`. A consumer
must support the instructions and memory/table widths present in the file.

| Feature | Direct behavior |
| --- | --- |
| `memory64` | Follows the triple. A conflicting setting is rejected. |
| `simd128`, `reference-types` | Available by default. Disabling the required proposal rejects vectors or host references respectively. |
| `multivalue` | Available by default. Required for several Wasm results, including a direct i128 result. Internal arithmetic also has a single-result fallback. |
| `tail-call` | Available by default. Explicit transfers require it and a compatible stack and signature. Optional hints can emit a call and return. |
| `bulk-memory`, `nontrapping-fptoint`, `sign-ext` | Available by default. Disabling selects equivalent loops, range checks or shifts. |
| `atomics` | Off by default. Enable for shared memory. Shared object linking requires bulk memory. Alternatively promise private memory with `.single-thread = true`, which permits private lowering. |

A direct CIR store that crosses the end of memory traps before it writes
any byte. For a packed word or `I128`, the emitter stores the highest
chunk first, so the first bounds check covers all the pieces. This
does not make a non-atomic store atomic with respect to other threads.

With `-bulk-memory` the copy and fill loops check the full ranges before
writing, including the starting address of an empty range. The check
uses the current page count, so memory growth takes effect immediately.

Fixed frame bases, outgoing call areas and saved stack pointers use
the memory index width.
At O1 and above, standalone modules check a fixed allocation against
the aligned stack floor before subtraction. A relocatable object instead
checks the result against the linker's `__stack_low` and rejects wrap
and null addresses. Dynamic sizes keep all 64 bits through both checks,
including on wasm32. A failed check leaves the stack pointer unchanged.

O0 keeps distinct locals. O1 reuses typed locals and fuses adjacent
stores and reads into `local.tee`. Narrow results stay in i32 locals until
a full CIR word is needed. Host returns are truncated at the call
boundary, including one-bit results. In private memory, copies and fills
of 1 to 32 known bytes, including by-value arguments, use overlap-safe
loads and stores. O2 and O3 use 16-byte SIMD chunks when available,
including mixed-size tails on moves. Select `-simd128` for scalar copies.

O2 and O3 also fold scalar expressions, eliminate dead computations,
emit single-use trees on the operand stack and inline small scalar
functions. A block-local `local.tee` can disappear when expansion leaves
no subsequent read of the stored value. An unused load still executes
and drops its result. Object relocations account for removed writes.

The inlining budget includes nested callees, with a depth
limit of three at O2 and four at O3. O3 also accepts larger bodies.
An expanded scalar function can make a conditional choice between two
values supplied to a common return block. A typed Wasm `if` evaluates
only the chosen arm, including any potentially trapping loads. A call
with an unused result still executes its stores and trapping operations.
A discarded physical result consumes all its Wasm values, including both
halves of an i128. Expansion can omit the return conversion altogether.

Short equality and inequality chains over one integer can become an
unsigned range check or a [guarded bit test](targets/wasm/membership.pass).
For a pure predicate, each constant and the class of all other inputs
determine every comparison. The emitter follows the branch arguments
for each class and requires a boolean result. A separate range check
prevents the masked Wasm shift count from admitting values 64 apart.

An expansion can write ordinary memory. Any such store, even in a nested
call, keeps an enclosing by-value copy intact in case the addresses alias.
In private memory, O2 and O3 reuse loads through argument pointers,
including across inlined calls and into the next block when it has
only that incoming edge. Reuse requires the same address local,
extension, offset semantics, type and load width. Overwritten locals,
stores, opaque calls, volatile accesses, fences and control-flow joins
invalidate the corresponding information. In an inlined conditional,
a value read by the condition is available in either arm. Neither arm
can supply a read in the other arm or after the join.
A full-width word, float or double just stored
from a caller argument can likewise supply a load through the same
address in the callee. The store still executes. A nonzero displacement
on a byval load retains its nonwrapping range check.

For a non-tail call in private memory the caller may already have built
a complete, private copy of a by-value argument. The emitter reuses
such a slot when its size and alignment match, the current block
initializes it completely before the call and no other use observes
its contents or address. A callee may mutate this copy. The analysis
excludes volatile stores, dynamic frames, explicit stack observations
and variadic arguments.

A read-only aggregate parameter can use the original bytes when its
address never escapes and every access is within the copy. A load
reaching the last byte in straight-line code, including a nested
expansion, checks the full source range via a nonwrapping
Wasm memory offset. Other copies retain a separate range check. Ordinary
pointer arithmetic still wraps at the address width.

O2 and O3 can keep a [private record](targets/wasm/records.pass) of
up to eight words in locals. Each read must see a fully initialized
field within one word. For a function with a frame, every use of
that slot must occur in one basic block. The check follows ordinary
pointer arguments through expanded callees as well as by-value copies.
Shared memory, volatile accesses, observable addresses, dynamic stack
operations and reads spanning words retain memory storage. Object
emission preserves calls to replaceable definitions.

The first clear of a fresh fixed slot in the entry block can disappear
when later stores initialize the entire object before any use of the
address. Even a single unwritten byte keeps the zero initialization.
The scan stops at intervening effects and at calls that could observe
the destination. A promoted slot can also start with zeroed words.

The emitter structures reducible loops and forward branches directly.
A direct self tail call can reuse its frame as a loop when its arguments
require no new area and the frame stays private and fixed. A by-value
argument can forward another read-only incoming copy if no use exposes
its address and the complete source range is readable. Mutation, address
comparisons and shared memory keep the private copy. Loop lowering also
works for a self-call hint with the tail-call feature disabled. Other
hints on such hosts can still use a physical call and return.

At O2 and O3, a recursive function that returns a wrapping word can
also accumulate a pending addition, multiplication, AND, OR or XOR in
a loop. Subtracting a value from a recursive result accumulates its
negation. The [recognizer](cir/output-reduction.pass) checks for a single
use of the last self call with no intervening effects. Both arms receive
their block arguments in parallel. They can return separately or pass
the answer to a common return block. Earlier calls and stores keep
their order. A narrow return, by-value parameter, live frame,
floating-point reduction or non-associative use keeps the recursive call.

At O2 and O3, small counted self loops can advance 16 or 64 iterations
at once. The compiler composes additions, subtractions and multiplication
by constants on full-width integer parameters with wrapping arithmetic.
It checks the original ordering and the remaining unsigned distance
before advancing. The original loop handles short trips, the remainder
and inclusive endpoints. For other short bodies with an invariant bound,
the emitter can unroll four or eight steps. Each step preserves
floating-point rounding and ABI conversions. The cost limit includes
inlined calls. A changing bound or a live use of the entry test in the
body keeps the original loop.

An unrolled loop can reuse an inlined load through an unchanged argument.
The [interval check](cir/output-recurrence.pass) uses the pointer width
and rejects overlapping writes, including wraparound. O2 repeats the
load once per batch. O3 can run a guarded first iteration before the
loop and reuse that value across batches. If the loop has no writes,
the same rule covers a nested call whose inputs are all constant or
unchanged. It can also reuse the first successful bounds check on an
unchanged by-value source because linear memory cannot shrink. A changing
source still requires a check on every transfer. The first store precedes
any subsequent trapping load. Intermediate stores to one fixed address
can disappear only when no operation in the remaining steps can trap
or read them from memory. Shared memory, volatile accesses and uncertain
aliasing retain the original accesses.

For an [integer reduction](cir/output-indexed.pass) over an indexed
array, the emitter computes one address for eight or sixteen loads.
It keeps the original order of operations, signed or unsigned extension
and wrapping arithmetic. A masked index first advances or retreats to
an aligned group. If a group crosses the pointer boundary, the ordinary
loop resumes before the first load. This matters even with valid
addresses on both sides of a full 4 GiB wasm32 memory. The optimization
requires a single ordinary integer load, a unit change to the index,
an unchanged base and no other effects or changing arguments.

For a [unit-stride byte loop](cir/output-bytes.pass), O2 and O3 can
issue `memory.fill` or `memory.copy` before the loop. The emitter checks
for a positive trip count, a representable length and two in-bounds
endpoints. A forward copy into a higher overlapping address must read
earlier writes, so it keeps the scalar loop. The same loop handles
wraparound and retains every successful write before a trap. Shared
memory, volatile accesses and `-bulk-memory` disable the transformation.

Multiple-entry loops use a dispatcher. Switches use jump tables or
comparisons. Edge values are read before any destination local changes.
[Arithmetic helpers](targets/wasm/math.wat) implement wide division and
single-rounding fused multiply-add inside the module.

## Validation

The native suite remains independent. The output gate builds eight Coil
clients, the command-line driver and the C and Rust target examples. It
checks dynamic dependencies, empties the tool path for native and direct
emission, compares integer parameter and return attributes with Clang,
runs C and JavaScript callers, verifies IR and debug information,
and compares random return bits, stack restoration and mutated memory.
Run from a checkout on x86-64 Linux or Apple silicon with the pinned Coil, Cargo,
LLVM 21+ including `clang`, `opt`, `llc`, `llvm-readobj` and `llvm-dwarfdump`,
`wasm-ld`, `wasm-tools` and Node 24+. Linux also needs `ld.lld`,
`ld64.lld`, `lld-link` and QEMU user emulation for ARM, AArch64, big-endian
AArch64 and RV32/RV64. The [CI workflow](.github/workflows/check.yml)
shows tool setup. The ARM7TDMI checks compile the same CIR functions to
ARM and Thumb objects and inspect their CPU attributes and instruction
sets. On Linux an ARM caller invokes both under QEMU's ARMv4T `ti925t`
model, including calls that switch instruction sets.

```sh
python3 tools/check.py "$(command -v coil)" --outputs --count 6000
# Just the module gate
python3 tools/outputs.py "$(command -v coil)" --count 6000 --jobs 4
# Extended Linux runs
python3 tools/outputs.py "$(command -v coil)" --count 6000 --cross-ports --embedded --cross-fuzz --wine
```

The gate is made of pieces, each in a process and a directory of its own, and
`--jobs N` runs N of them at once (2 unless given; `tools/check.py` passes its
own on). A piece that compiles takes up to 3.5 GiB. When one fails, that is said
at once, the ones that run are finished, no other begins, and every failure is
said again at the end. The longest piece compiles the library of the C and Rust
clients, once for both: no number of jobs makes the gate shorter than that.

For each seed at O0 and O2 the gate runs the interpreter and checks
eight outputs. Those include native and LLVM host objects, direct
and LLVM objects linked by `wasm-ld` at both widths, and both direct
standalone modules. Every route must reproduce the same interpreter bytes.
Each run checks three return values, 512 memory bytes after every call
and, on Wasm, the restored stack pointer. Object batches contain at
most 250 functions to keep a failure reproducible.

For backend timings use the same generator and object checks with

```sh
python3 -B tools/benchmark-outputs.py "$(command -v coil)" \
  --count 250 --trials 3 --levels 0 1 2 3 --json samples.json
```

The benchmark builds a native O2 client. Each sample calls
`output/resolve` once and times `output/compile` separately on a fresh
module. This includes target lookup in the first timer and verification,
optimization and object emission in the second. The LLVM measurements
include the cost of the external tools. Module construction, the
interpreter, output file writes, linking and execution happen outside
these timers. The script alternates backend order, checks every object
and reports medians. Use `--first` to select a different seed range.

One Linux x86-64 run on seeds 1–250 with Coil `5a14a652310c` and
LLVM 21.1.8 produced the following medians. Times are milliseconds
per module. Size is the relocatable object before linking.

| Target | Backend | O2 resolve | O0 compile | O1 compile | O2 compile | O3 compile | O2 bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| x86-64 | native | 0.008 | 59.9 | 59.1 | 522.9 | 518.4 | 559,528 |
| x86-64 | LLVM | 26.040 | 636.7 | 2385.6 | 2716.5 | 2915.2 | 515,224 |
| wasm32 | direct | 0.007 | 24.4 | 26.3 | 27.0 | 27.2 | 765,284 |
| wasm32 | LLVM | 24.595 | 838.9 | 2100.2 | 2380.3 | 2538.0 | 382,443 |
| wasm64 | direct | 0.007 | 25.5 | 25.6 | 27.1 | 27.1 | 755,549 |
| wasm64 | LLVM | 25.382 | 748.9 | 1928.1 | 2338.7 | 2492.7 | 358,203 |

At O2 the direct Wasm writer took about 108 microseconds per function
on this corpus. Its objects were about twice the size of LLVM's.
Actual programs have different code and data distributions. To compare
whole-program compile time, execution and linked size, use
`scripts/benchmarks/outputs.py` in Coil. Coil uses in-process LLVM.

`--cross-ports` links the public module example, packed CIR fields and
the ABI fixture to independent C peers and executes them on 18 additional
Linux triples. The packed tests check the byte order, sign extension
and both neighboring bytes of unaligned fields.
It covers i386/i686, Arm and Thumb, both Arm byte orders, 32- and 64-bit
PowerPC, SystemZ, both SPARC widths, MIPS O32/N32/N64, LoongArch64, m68k
and Hexagon. Each peer runs at both CIR O0 and O2. The ABI fixture
includes calls in both directions, records, callbacks and C varargs.

On Ubuntu, install `qemu-user`, `binutils-sparc64-linux-gnu`,
`binutils-powerpc64-linux-gnu` and `gcc-m68k-linux-gnu` for this option.
It uses GNU ld for SPARC32, PowerPC64 ELFv1 and m68k. Set `M68K_CC`
to select a different cross-GCC. The m68k ABI test builds its variadic
reader with GCC and its other C code with Clang at O0. In a C-only
reproduction, Clang 21's m68k `va_arg` expects stack alignment that
its caller does not provide. Optimizing the m68k C oracle can also
overwrite arguments for the callback with a later multiply's operands.
Use the same compiler family on both sides of m68k structure returns.
Clang passes the result address on the stack and GCC uses A1.
The m68k packed field test uses a GCC caller. Clang 21 at O1 through O3
can miscompare the six-byte field even with a C callee. For Hexagon,
the LLVM writer disables GP-relative small data, matching the C
peer's `-G0`. This lets LLD link constant masks with the default
relocation model as well as PIC.

`--embedded` runs O0 through O3 with AVR GCC and Clang callers under
QEMU's Arduino Uno model and an MSP430 Clang caller under MSPDebug.
The [C program](tests/output-embedded.c) checks pointer arithmetic,
static data, function pointers, aliases, callbacks, narrow extensions,
mutated memory and the freestanding memory routines. Each firmware
also calls `dispatch` and `helper` 2,048 times in total, checking signed
comparisons and byte wrapping near both ends of the 64-bit range.
The O0 and O2 images link objects from the text CIR driver. The other
two link objects from the [C](tests/cir-targets.c) and
[Rust](clients/rust/tests/targets.rs) clients respectively. The program
reports the first failed check over a UART or in the simulator's memory. The test
links AVR libgcc and supplies the [MSP430 multiply helper](tests/output-msp430.s)
in the compiler runtime's calling convention. On Ubuntu install
`qemu-system-misc`, `gcc-avr`, `avr-libc`, `binutils-msp430` and `mspdebug`.

`--cross-fuzz` adds execution of the same interpreter corpus on
little-endian cross targets. Set `WINE` to the Wine runner and `ZIG` to
Zig for compiler-rt or supply absolute `WIN64_BUILTINS`, `RV32_BUILTINS`
and `RV64_BUILTINS` archive paths. Cross fuzzing uses C23 `#embed`.
On Linux the Apple harness runs linked freestanding Mach-O segments at
their linked addresses under QEMU with a Linux exit shim. Run the hosted
suite on macOS for system linker and OS integration. The Windows runner
executes freestanding x64 PE binaries under Wine.

For inspection use `wasm-tools print` and `llvm-readobj --sections --symbols
--relocations`. The output gate reports random-corpus bytes and separate
generation and Node times. The generation figure includes the reference
oracle. In Coil, `python3 scripts/tests/wasm-emitter.py --compiler PATH
--measure` checks that both guest widths emit the same binaries as a native
client, then compares end-to-end builds, sizes and execution of a JSON
parser on all three targets.
