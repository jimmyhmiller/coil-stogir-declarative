# Open issues: the Stogir backend

Written 2026-12-24. **[ran]**: tried that evening. **[measured]**: from that day's handoffs in `~/handoffs-2026-12-24/`. **[old]**: from earlier notes, not checked again. Delete an entry when it is fixed.

The C compiler's issues are in `stogir-c/ISSUES.md`, Rust's in `stogir-rustc/ISSUES.md`, Coil's in `coil/ISSUES.md`.

## Performance

- **C at `-O1`** [measured]: 1.28x clang's instructions (Lua 1.36, zlib 1.38, SQLite 1.20). At `-O0` about 1.21x [calculated].
- **Code size at `-O2`** [old]: C 0 to 15% above clang, CoreMark 41%, Coil's compiler 47%. At `-O1` it is about 10% below clang [measured].

## Debugging optimized code

- **`-O2 -g`**: some non-parameter values that are gone are reported nowhere, and DWARF `DW_OP_entry_value` / call-site parameter emission in Coil's DWARF writer still needs to consume the backend's `ENTRY-REGISTER` / `AT-ENTRY-REGISTER` records (backend tracking for dead register/stack arguments, derived expressions, and `told-counters` loop steps is implemented).

## Missing

- **C++ exceptions** (LSDA type tables and filters) and **x87** in code translated from LLVM (`stogir-llvm`): designs only, in `~/handoffs-2026-12-23/evening/backend-refused.md` sections 2 and 3. (Backend `SELECTOR` opcode, `1 << 32` normal-return flag, `find-handler`, and inliner selector propagation are implemented.)
- **RISC-V 64:** no vectors, objects only; Coil itself has never run there. (Half-float `Zfh`/`Zfhmin` `HFEXT`/`HFTRUNC` is implemented.)
- **ARMv4T and Thumb:** no optimizer (`-O2`), never run on a real console.
