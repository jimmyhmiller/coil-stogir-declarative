# Open issues: the Stogir backend

Updated 2026-12-25. **[measured]**: measured with `stogir-cc` vs Homebrew `clang 23.1.4` on `arm64-apple-darwin`. **[old]**: from earlier notes, not checked again. Delete an entry when it is fixed.

The C compiler's issues are in `stogir-c/ISSUES.md`, Rust's in `stogir-rustc/ISSUES.md`, Coil's in `coil/ISSUES.md`.

## Performance

- **C at `-O1`** [measured]: 1.208x clang's retired instructions geomean (zlib 1.097, SQLite 1.114, bzip2 1.163, QuickJS 1.197, Lua 1.280, CoreMark 1.426), down from 1.28x. `-O1` code size is 0.901x clang.
- **Code size at `-O2`** [measured]: 1.057x clang geomean on C (zlib 0.905, SQLite 1.016, QuickJS 1.028, Lua 1.051, bzip2 1.083, CoreMark 1.297, while running at 0.982x clang's retired instructions); Coil's compiler 47% [old].

## Missing

- **RISC-V 64:** objects only (not wired into the in-process JIT); Coil itself has never run on RISC-V 64 hardware/emulator. (`Zfh`/`Zfhmin` half-floats are implemented.) RVV 1.0 vectors are on branch `riscv64-vectors`, not here: they are used whatever the target has, so all optimized code dies on plain RV64GC, and at some seeds the compiler aborts. They need a choice by feature (`+v`) and `tools/riscv64.py` to pass.
- **ARMv4T and Thumb:** no optimizer (`-O2`), never run on a real console.
