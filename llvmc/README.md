# LLVM-C Compatible Backend for Stogir (Written in Coil)

A drop-in LLVM-C (`libLLVM.a`, `libLLVM.dylib`, and `llvm-config`) implementation
written entirely in Coil on top of Stogir's native code generator and in-process
JIT loader. Projects that compile against standard `<llvm-c/*.h>` headers can
link against this library instead of upstream LLVM for dramatically faster AOT
and JIT compile times.

## Build the SDK

```sh
python3 llvmc/build.py --opt O1
```

This builds `out/llvm-c-sdk/`:

- `lib/libLLVM.a` (and symlink `libLLVM-C.a`)
- `lib/libLLVM.dylib` (or `.so` on Linux, plus `libLLVM-C.dylib`)
- `bin/llvm-config` — a drop-in `llvm-config` pointing to standard `<llvm-c/*.h>`
  headers and Stogir's libraries

For fast local iteration during development, pass `--opt O0 --no-shared`.

## Using with existing LLVM-C projects

Put `out/llvm-c-sdk/bin` first on `PATH` (or point `LLVM_CONFIG` to
`out/llvm-c-sdk/bin/llvm-config`):

```sh
SDK="$(pwd)/out/llvm-c-sdk"
cc -std=c11 $("$SDK/bin/llvm-config" --cflags) my_compiler.c \
   $("$SDK/bin/llvm-config" --libs --system-libs) -o my_compiler
```

Or with dynamic linking (`--link-shared`):

```sh
cc -std=c11 $("$SDK/bin/llvm-config" --cflags) my_compiler.c \
   $("$SDK/bin/llvm-config" --ldflags --libs --link-shared --system-libs) -o my_compiler
```

## Architecture

Everything lives in `llvmc/` and is written in Coil:

| Module | Role |
| --- | --- |
| `enums.coil` | Exact numeric values for all LLVM-C 23 enums and attribute kind IDs |
| `ir.coil` | In-memory LLVM IR model with context-interned structural types, value/use tracking, basic blocks, globals, metadata, and attributes |
| `datalayout.coil` | Full LLVM DataLayout parser and ABI/store/bit size, alignment, and struct offset engine |
| `print.coil` | Canonical textual LLVM IR printer (`LLVMPrintModuleToString`, `LLVMPrintValueToString`, `LLVMPrintTypeToString`) |
| `verify.coil` | Module and function verifier (`LLVMVerifyModule`, `LLVMVerifyFunction`) |
| `lower.coil` | LLVM IR → Stogir CIR (`native.cir` + `native-backend.module`) lowering: RPO block ordering, PHI → block arguments, arbitrary integer widths & `i128`, floats, structs/arrays/vectors, GEPs, globals with relocations, atomics, varargs, and 30+ `llvm.*` intrinsics |
| `compile.coil` | AOT object emission via `native-backend.output` (`LLVMTargetMachineEmitToFile` / `EmitToMemoryBuffer`) and native in-process JIT via `native-backend.rt.jit` (`ExecutionEngine` / MCJIT + ORC v2 `LLJIT`) with `dlsym` external resolution |
| `api_core.coil` | `Core.h` context, module, type, value, constant, global, function, basic block, attribute, metadata, memory buffer, and pass manager exports |
| `api_builder.coil` | `LLVMBuild*` IRBuilder exports with constant folding and both opaque-pointer (`*2`) and legacy typed-pointer support |
| `api_target.coil` | `Target.h`, `TargetMachine.h`, `Analysis.h`, `Transforms/PassBuilder.h`, `Linker.h`, `Comdat.h`, `Error.h`, `Support.h`, `BitWriter.h`, and all 20 target initializers |
| `api_jit.coil` | `ExecutionEngine.h`, `Orc.h`, and `LLJIT.h` exports including `IRTransformLayer` callbacks, resource trackers and custom definition generators. `STOGIR_JIT_LEVEL=0\|1\|2` in the environment sets the level of everything that is JIT-compiled |
| `api_debug.coil` | `DebugInfo.h` (`DIBuilder`) exports |
| `api_compat.coil` | Extended `Core.h`, `DebugInfo.h`, `BitReader.h`, `IRReader.h`, `Orc.h`, `OrcEE.h`, `Object.h`, `Disassembler.h`, and `Remarks.h` exports completing 100% LLVM 23 C API symbol coverage |
| `lib.coil` | Library entry module exporting all symbols |

## Tests & Benchmarks

```sh
SDK="$(pwd)/out/llvm-c-sdk"

# The cases of a switch, asked of the shared library
python3 tests/llvmc_switch.py "$SDK/lib/libLLVM."*
# Core compatibility test suite (DataLayout, MCJIT, ORC v2 LLJIT, AOT object emission + native link)
cc -std=c11 $("$SDK/bin/llvm-config" --cflags) tests/llvmc_test.c \
   $("$SDK/bin/llvm-config" --libs --system-libs) -o out/llvmc_test
out/llvmc_test out/llvmc_out.o
cc -std=c11 tests/llvmc_aot_harness.c out/llvmc_out.o -lm -o out/llvmc_aot_harness
out/llvmc_aot_harness

# Compile-speed benchmark (200 functions / ~10,000 IR instructions)
cc -O2 -std=c11 $("$SDK/bin/llvm-config" --cflags) tests/llvmc_bench.c \
   $("$SDK/bin/llvm-config" --ldflags --libs --link-shared --system-libs) -o out/llvmc_bench
out/llvmc_bench 200
```
