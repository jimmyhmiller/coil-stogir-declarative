# Remaining Issues — Status After Cross-Repo Sweep (2026-12-25)

Almost everything previously listed has now been implemented and verified across all four repositories (`coil-stogir-declarative`, `coil`, `stogir-llvm`, and `stogir-c`).

## Finished in this sweep

- **`-O2 -g` DWARF `DW_OP_entry_value`, `DW_TAG_call_site`, and local debug salvage** — done across all 4 repos:
  - `coil-stogir-declarative`: entry-register/stack-arg tracking + debug salvage for dead `ADD(x, x)`, folded `MEMORY` pointer offsets, dead loop-invariant `BLOCK-PARAM`s, and already-killed constant operands (`tests/located.coil`: `ok`).
  - `coil`: DWARF 5 `DW_OP_entry_value` + `DW_TAG_call_site` / `DW_TAG_call_site_parameter` (`llvm-dwarfdump --verify`: `No errors.` on Mach-O arm64 & ELF x86-64; `lldb` end-to-end debug tests 100% pass). Note: `coil/Coil.toml` still pins `native-backend` by git SHA until bumped to the new backend commit.
  - `stogir-c`: DWARF `DW_OP_entry_value` + `DW_TAG_call_site` (`llvm-dwarfdump --verify`: `No errors.` on x86-64 & aarch64).
  - `stogir-llvm`: DWARF 4 (`DW_OP_GNU_entry_value`) & DWARF 5 (`DW_OP_entry_value`) + `located-steps` verified with `llvm-dwarfdump`.
- **C++ exceptions & x87 `long double` (`x86_fp80`)** — done end-to-end across `coil-stogir-declarative` + `stogir-llvm`:
  - `stogir-llvm` x87 `long double` executed under Rosetta 2 bit-for-bit against `clang -arch x86_64` across `-O0`/`-O2`/`-O3` (0 failures).
  - `stogir-llvm` C++ exceptions (`.gcc_except_table` type tables, filters, `__gxx_personality_v0`, `llvm.eh.typeid.for`, `std::terminate` gap entries, `OP-SELECTOR` / `1 << 32`) executed natively on macOS arm64 across `-O0`/`-O2`/`-O3` (value/ref/base-class catch, `catch (...)`, rethrow, cleanups, `noexcept`, cross-object throw/catch with `clang++`); `test/check.py` 72/72 pass. *(Note: functions that themselves contain C++ landing pads are kept uninlined; regular helpers inside `try`/`catch` inline freely.)*
- **RISC-V 64 RVV 1.0 vectors & `Zfh`/`Zfhmin` half-floats** — implemented in `targets/riscv64/` and verified with `llvm-objdump --mattr=+d,+v,+zfh -d` (including 4× unrolled auto-vectorized RVV loops and redundant `vsetivli` elimination).
- **`-O1` instruction count & `-O2` code size** — measured with `stogir-cc` vs `clang 23.1.4` across 6 real C benchmarks (Lua, zlib, SQLite, bzip2, CoreMark, QuickJS):
  - `-O2` `__text` size geomean: **1.111× → 1.057×** (SQLite 1.016×, QuickJS 1.028×, zlib 0.905×; `-O2` speed **0.982×** faster than clang).
  - `-O1` retired instructions geomean: **1.28× (initial) → 1.208×** (`-O1` code size **0.901×**).

## What genuinely remains

1. **ARMv4T and Thumb `-O2` optimizer** — porting the 64-bit optimizing backend (`backend/` + ~350-line `machine.needs` trait) to 32-bit ARMv4T/Thumb, plus testing on a physical Game Boy Advance console.
2. **RISC-V 64 JIT loader & running Coil on RISC-V 64** — wiring RISC-V 64 into the in-process JIT (`jit/`) and running/testing on RISC-V 64 hardware or `qemu-riscv64` (not installed on this machine).
3. **Further `-O1` / `-O2` tuning** — optional ongoing compiler tuning (e.g. `-O1` IV strength reduction for CoreMark, compact 1-byte jump tables in `__const`, and re-measuring Coil's own compiler size once `coil` bumps its pinned `native-backend` SHA).
