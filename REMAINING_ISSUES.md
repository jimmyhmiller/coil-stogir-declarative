# Remaining Issues — Plain-English Breakdown

This explains every issue still listed in [ISSUES.md](ISSUES.md): what it actually means, where the work lives, and why it wasn't finished in the previous pass.

They split into **three buckets**:
1. **Doable right here in this repo** — real features/improvements we *can* build here, but each is either a large project on its own or cannot be executed/measured on this Mac.
2. **Lives in a different repository** — the backend piece in this repo is already done; the rest of the code lives in `coil`, `stogir-llvm`, or `stogir-c`, which are not in this workspace.
3. **Requires physical hardware or external benchmarks** — can only be verified on real hardware or with external benchmark suites.

---

## 1. Doable right here in this repo (not yet built)

These *can* be worked on in this repository if you want me to tackle them — I held off because each is a major standalone feature or hard to end-to-end test on this machine.

### A. RISC-V 64 vector support (`RVV`)
- **What it is:** Right now the RISC-V 64 backend ([targets/riscv64/riscv64.isa](targets/riscv64/riscv64.isa), [targets/riscv64/simd.pass](targets/riscv64/simd.pass)) targets plain `RV64GC` (scalar integers + floats + the `Zfh` half-floats we just added). It has zero vector registers or vector instructions, so any 128-bit SIMD operation (`V128` / auto-vectorized loops) panics or is refused.
- **What it would take:** Adding the RISC-V Vector extension (`RVV 1.0`, `vsetvli` + vector load/store/ALU/float encodings) to `riscv64.isa`, `riscv64.lower`, `direct/riscv64.select`, and replacing the stub in `targets/riscv64/simd.pass`.
- **Limitation on this Mac:** `qemu-riscv64` is not installed here, so we can verify instruction encodings via `llvm-objdump` / `llvm-mc`, but cannot actually *execute* compiled RISC-V 64 binaries locally.

### B. RISC-V 64 "objects only"
- **What it is:** The RISC-V 64 backend currently emits ELF `.o` object files (you pass them to a linker like `ld`/`lld` to make an executable). It is not wired into the in-process JIT (`jit/`) or standalone executable linker, and `adapter/output-target.coil` still defaults `riscv64` to LLVM unless explicitly requested.
- **What it would take:** Wiring RISC-V 64 relocations into the JIT loader / object writer (and flipping the default in `adapter/output-target.coil` once RVV/testing are solid). Still needs `qemu-riscv64` or RISC-V hardware to run.

### C. ARMv4T and Thumb `-O2` optimizer
- **What it is:** ARMv4T and Thumb (Game Boy Advance / ARM7TDMI 32-bit targets) currently only have the `-O0` direct code generator ([targets/arm/direct/arm.select](targets/arm/direct/arm.select), [targets/thumb/direct/thumb.select](targets/thumb/direct/thumb.select)). They do **not** run the optimizing compiler (`backend/`).
- **What it would take:** The optimizer expects every target to implement the trait in [backend/machine.needs](backend/machine.needs) (~350 lines of register-allocator, instruction-selection, peephole, frame, and scheduling hooks, plus 64-bit value splitting onto 32-bit registers — the optimizer currently assumes 64-bit native registers everywhere). This is essentially a full new backend port, not a small bug fix.
- **Good news:** `qemu-arm` *is* installed on this Mac, so ARMv4T/Thumb code can be tested in QEMU if we decide to build this.

### D. `-O2 -g`: non-parameter values that are "gone"
- **What it is:** When `-O2` optimizes away a local variable (for example, `let b = a * 2 + 1` where `b` is folded away or dead), a debugger stops at a breakpoint and asks "what is `b`?" Right now, if `b` was computed from a dead function *parameter*, our new entry-value tracking in [backend/locate.pass](backend/locate.pass) can still report it. If `b` was computed from another local variable or a dead intermediate expression that got deleted, the debugger shows `<optimized out>` ("reported nowhere").
- **What it would take:** Extending [rt/said.coil](rt/said.coil) / [backend/locate.pass](backend/locate.pass) to keep a chain of arithmetic/recovery expressions ("salvage debug info") whenever optimizations delete or fold an instruction, similar to LLVM's `salvageDebugInfo`. Doable in this repo, moderate-sized feature.

### E. `-O1` instruction count and `-O2` code size tuning
- **What it is:** Measured against `clang`:
  - At `-O1`, Stogir emits ~1.28× as many instructions as `clang -O1` (Lua 1.36×, zlib 1.38×, SQLite 1.20×).
  - At `-O2`, Stogir's binaries are 0–15% larger than `clang -O2` on C, 41% larger on CoreMark, and 47% larger on Coil's own compiler.
- **Why it wasn't "fixed":** These aren't single bugs — they are ongoing performance/size tuning (inlining thresholds, loop unroll factors, spill/reload compactness, instruction selection idioms). Even if we tweak heuristics in `backend/`, we don't have `stogir-c`, Lua, zlib, SQLite, CoreMark, or the Coil compiler source in this workspace to measure whether those ratios actually went down.

---

## 2. Code lives in a DIFFERENT repository (not in this workspace)

For these, the **Stogir backend side in this repo is already finished**, and the remaining code belongs to another project:

### A. Coil's DWARF writer (`coil` repo) — `DW_OP_entry_value`
- **Done here:** [backend/locate.pass](backend/locate.pass) now emits location records `ENTRY-REGISTER` (`7`) and `AT-ENTRY-REGISTER` (`8`) for dead register arguments (and derived expressions) and frame offsets for dead stack arguments, verified in [tests/located.coil](tests/located.coil).
- **Still needed in `coil`:** Coil's object/DWARF writer has to read those `7`/`8` location codes and serialize them into DWARF `DW_OP_entry_value` expressions and `DW_TAG_call_site_parameter` entries in `.debug_info` / `.debug_loclists`. That DWARF writer is part of the `coil` compiler repo, not this repo.

### B. `stogir-llvm` translator (`stogir-llvm` repo) — C++ exception tables & `x87`
- **Done here:**
  - The backend **already** implements `OP-X87` (80-bit `long double` on x86-64, all 17 modes in [cir/cir.ops](cir/cir.ops) and `targets/x64/`).
  - The backend **now** implements `OP-SELECTOR`, the `1 << 32` normal-return flag, `find-handler`, and inliner selector propagation ([tests/endings.coil](tests/endings.coil)).
- **Still needed in `stogir-llvm`:** The external LLVM-IR-to-CIR translator (`stogir-llvm`, referenced in `~/handoffs-2026-12-23/evening/backend-refused.md`) still needs to translate LLVM's `x86_fp80` instructions into CIR `X87`, and emit `.gcc_except_table` (LSDA) type tables and filter tables for C++ `catch (T&)` / `noexcept` clauses. That translator is not in this workspace.

---

## 3. Requires physical hardware or external test environments

### A. Running Coil itself on RISC-V 64
- Requires building/bootstrapping the `coil` compiler repo for RISC-V 64 and running it on a RISC-V 64 machine or `qemu-riscv64`.

### B. Running ARMv4T / Thumb on a real Game Boy Advance console
- Everything so far has been verified under `qemu-arm`, not flashed onto physical GBA hardware.

### C. Re-measuring C (`stogir-c`) and Coil benchmarks
- Requires `stogir-c`, `coil` source, and the Lua / zlib / SQLite / CoreMark benchmark harnesses to measure updated `-O1` instruction counts and `-O2` code sizes.

---

## Summary: What can I still do right now if you want?

If you want me to keep going inside this repo, the real actionable items we **can** build here are:
1. **`-O2 -g` debug salvage for non-parameter locals** (tracking dead/folded local expressions in `backend/locate.pass` & `rt/said.coil` — medium effort, fully testable here).
2. **RISC-V 64 `RVV` vector backend** (large effort; verifiable via `llvm-mc`/`llvm-objdump` here, though not runnable without `qemu-riscv64`).
3. **ARMv4T / Thumb `-O2` optimizer port** (very large effort — 32-bit register splitting across `backend/` + implementing `machine.needs`; testable in `qemu-arm`).
4. **General `-O1` instruction count / `-O2` code-size reductions** (tuning `backend/inline.pass`, unrolling, and `targets/{a64,x64}` codegen using local tests + `llvmc` C programs to measure before/after).
