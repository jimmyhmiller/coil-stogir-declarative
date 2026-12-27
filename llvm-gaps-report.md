# Missing LLVM Optimizations: Gap Analysis & Stogir Design Roadmap

**Baseline:** `main` @ `3796f3be` (`0970e43a` + upstream `build-speed` merges), benchmarked against Clang 23 `-O3` across 14 real-world C apps (28 workloads, 5 interleaved rounds, SHA-256 verified):

| Metric | Clang 23 `-O3` | Stogir Native (`3796f3be`) | Delta |
|---|---:|---:|---:|
| Geomean cycles (median) | `1.0000x` | **`0.9986x`** | **-0.14% (faster)** |
| Geomean cycles (min) | `1.0000x` | **`0.9952x`** | **-0.48% (faster)** |
| Geomean retired instructions | `1.0000x` | `1.0044x` | +0.44% |
| Code size (`__text`) | `4,249,612 B` | `4,784,560 B` (`1.126x`) | +12.6% |
| Compile CPU | `38,565 ms` | **`8,367 ms`** | **4.61x faster** |

### Remaining Laggards vs Clang 23 `-O3`

| Workload | Cycles (vs Clang) | Insns (vs Clang) | Primary Bottleneck |
|---|---:|---:|---|
| `wren/delta_blue` | `1.140x` | `1.021x` | Missing LLVM `!tbaa` translation in `stogir-llvm` (backend already has TBAA in `forward.pass`) |
| `yyjson/numbers` | `1.064x` | `1.079x` | RA spills in `_yyjson_read_opts` / `_write_root`; borrow lowering (`sbc`) in `_write_f64_raw` |
| `stb_image/round trip` | `1.057x` | `1.044x` | Loop-invariant `cmp w3, #0; b.gt` inside both hash-chain loops of `_stbi_zlib_compress` |
| `wren/map_string` | `1.055x` | `0.974x` | Dispatch/layout & I-cache |
| `wren/method_call` | `1.047x` | `0.989x` | Indirect dispatch / post-RA scheduling |
| `lz4/level 9` | `1.043x` | `1.084x` | Loop-invariant `cmp w25, #2` (`dict == usingDictCtxHc`) inside hot inner loops + 2–4 spills |
| `yyjson/tweets` | `1.043x` | `1.019x` | Spills in `_yyjson_read_opts` / `_write_root` |
| `brotli/unpack` | `1.028x` | `0.997x` | Post-RA scheduling / dispatch layout (fewer insns than Clang, slower cycles) |
| `brotli/quality 5` | `1.020x` | `1.058x` | Register pressure / spills in `_BrotliCompressFragmentFastImpl9` (~290 `[sp]` vs Clang ~73) |
| `zstd/unpack` | `0.972x` | `1.077x` | Extra insns in sequence loop; RA callee-saved assignment sensitivity across `bl memcpy` |
| `monocypher/all` | `0.993x` | `1.072x` | Scalar crypto instruction count / SLP |

Because Stogir already edges out Clang `-O3` on geomean cycles, there is no single missing 20% scalar pass. Instead, there are **5 structural LLVM capabilities** that explain the remaining 3–8% per-app gaps (plus code size and broader numeric/media workloads).

---

## 1. Priority-Ordered Register Allocation & Live-Range Splitting (`RAGreedy` vs Linear Scan)

### What Stogir Already Has
- `backend/alloc.pass`: Linear scan over live ranges with holes, copy coalescing, constant/splat rematerialization (`remakable?`, `splat-const?`), weighted spill-cost scoring (`spill-price`, `evict-cost`), whole-interval eviction (`take-whole`), and a narrow callee-saved eviction hook in `try-while` (`backend/alloc.pass:2069-2093`).
- `backend/cfg.pass`: `next-in-loop` (`backend/cfg.pass:735-754`) keeps **call-free** loops contiguous in linear-scan order (`not cur.loop-calls`), which already eliminated all spills in `LZ4HC`'s inner match loop and cut `_write_root` spills from `380 -> 302`.

### What LLVM Does That We Don't
1. **Priority-ordered allocation (`RAGreedy`)**: Virtual registers are allocated in decreasing order of spill weight / loop hotness (innermost loop-carried variables first, low-frequency loop invariants later), **completely independent of basic-block layout order**.
2. **Call-boundary & loop-boundary live-range splitting**: When a hot value spans a call-free hot loop *and* a rare call arm, LLVM splits the live range around the call arm (save before the rare call, reload after it) rather than spilling the variable inside the hot loop or consuming a callee-saved register for an outer cold invariant.
3. **Eviction cascade & last-chance recoloring**: When a hot loop-carried variable wants a callee-saved register currently held by a low-weight invariant, LLVM evicts the invariant and re-queues it to find another free register (or split cleanly), rather than forcing the hot variable into a caller-saved register that splits at every call.

### Concrete Evidence in Our Suite
- **Contiguous-loop experiment (`opt51`)**: Keeping *all* loops contiguous in `cfg.pass` dropped **`yyjson/numbers` by `-6.1%`** (`1.074x -> 1.008x`), cutting `_yyjson_read_opts` spills by `-60` and `_write_root` spills by `-26`, while also cutting `sqlite` instructions by `-1%`.
- **Why we had to gate it on `not cur.loop-calls`**: In `ZSTD_decompressBlock_internal`'s `L0` sequence-decode loop, keeping `L0` contiguous placed a rare `bl memcpy` arm adjacent to the hot body. Because linear scan allocates in block order, low-weight loop-invariant `prefixStart` (`x26`) had already claimed a callee-saved register before hot loop-carried `bitContainer` (`x27`) was allocated. `bitContainer` fell back to a caller-saved register, split across `bl memcpy`, and incurred 7 spills on the bitstream critical path (`zstd/unpack`: `0.963x -> 1.087x`, `+12.9%`).
- **`brotli/quality 5`**: `_BrotliCompressFragmentFastImpl9` still has ~290 `[sp]` accesses vs Clang's ~73 even after rematerializing its 5 immediate vector constants.

### Stogir-Shaped Design Path
We do **not** need to replace linear scan with full `RAGreedy` (linear scan is a major reason Stogir compiles 4.6x faster than Clang). Incremental upgrades inside `alloc.pass` + `cfg.pass` can capture most of the win:

1. **Fix callee-saved eviction in `try-while` (`backend/alloc.pass:2069-2093`)**:
   - Currently `try-while` only evicts a callee-saved holder `r.live` if:
     - `p.owner.slot == 0`
     - `r.live.owner.weight < p.owner.weight / 4`
     - `needed-next(r.live, pos) > until`
   - That third check (`needed-next(r.live, pos) > until`) fails whenever `prefixStart` has *any* read inside `L0` before `bl memcpy` — even though `prefixStart` is a 1-write loop invariant (`writes.len == 1`) that only costs 1 reload if evicted, whereas splitting multi-write `bitContainer` (`writes.len >= 2`) adds a store on *every* write in every iteration plus reloads.
   - Allow evicting a 1-write non-induction callee-saved holder when `p` is multi-write / loop-carried (`p.owner.writes.len > 1`) and `p.owner.weight >= 2 * r.live.owner.weight`, even if `needed-next(r.live, pos) <= until` (splitting `r.live` cleanly at `pos` so it reloads into a caller-saved register at its read).
2. **Re-enable contiguous layout for outer / rare-call loops in `backend/cfg.pass:735-754`**:
   - Once (1) prevents `zstd/unpack` from regressing, allow `next-in-loop` on loops whose calls are only in non-header / rare arms (or all loops), immediately capturing the `-6%` on `yyjson/numbers` and spill reductions in `yyjson/tweets`, `sqlite`, and `brotli`.
3. **Optional Phase 2 — Two-tier allocation / call-arm splitting**:
   - Allocate high-weight loop-carried vregs that cross calls *before* general linear scan (or allow bounded re-queuing of evicted invariants so an evicted value can take a free register instead of immediately going to the frame).

**Expected Payoff:** **Highest single lever** on the current benchmark suite (`~0.5–1.5%` geomean cycles).  
**Compile-time / Complexity Risk:** Low compile-time impact; moderate correctness surface (fully verified by `alloc.checking` + `cir-fuzz`).

---

## 2. Loop Unswitching (`SimpleLoopUnswitch`)

### What Stogir Already Has
- `backend/guards.pass`: Already contains full loop-body cloning (`body?`, `two-ways`) for alias-guarded store hoisting (`version`), SIMD row packing (`lanes.pack`), and store-to-load round carrying (`carry-round`). All three assume single-exit loops with no live-out scalar values.
- `backend/unroll.pass`: Fully unrolls small constant-trip loops, exposing invariant branches inside them, but does nothing for dynamic-trip loops.

### What LLVM Does That We Don't
1. **Trivial loop unswitching** (zero code growth): When a loop-invariant branch inside a loop has one arm that immediately exits the loop (e.g., `if (cond) break;` or `if (cond) return;`), hoist the check above the loop preheader without duplicating the loop body at all.
2. **Non-trivial loop unswitching**: When a loop-invariant `if` (or small `switch`) branches to two non-trivial arms inside the loop, clone the loop into `cond == true` and `cond == false` versions, fold the condition to `1` and `0` in each copy, and immediately run simplification/DCE/LICM.
   - Handles **multi-exit loops** and **live-out scalar values** (inserting `REGION` + `BLOCK-PARAM` joins per exit).
   - Often eliminates entire dead inner loops, dead stores, dead calls, and frees 2–4 registers in the specialized hot loop.

### Concrete Evidence in Our Suite
- **`lz4/level 9` (`1.043x` cyc / `1.084x` insns)**: `_LZ4HC_compress_generic_internal` (99.6% of runtime) tests `cmp w25, #2` (`dict == usingDictCtxHc`) inside multiple hot inner match-finding loops. Unswitching eliminates the test *and* the dead dictionary-context path inside each hot loop, reducing register pressure in loops currently carrying 2–4 `[sp]` reloads per iteration.
- **`stb_image/round trip` (`1.057x` cyc / `1.044x` insns)**: `_stbi_zlib_compress` (62% of runtime) runs a loop-invariant `cmp w3, #0; b.gt` inside both hot hash-chain loops (`7f6c..7f78` — the rotated entry guard of inlined `stbiw__zlib_countm`). Removing those 2 instructions drops Stogir's hash-chain loop from 18 instructions to 16 instructions (matching Clang's instruction count while using a cleaner pointer-increment induction variable).

### Stogir-Shaped Design Path
Our `opt54b` prototype in `backend/guards.pass` proved that multi-exit loop cloning with live-out `BLOCK-PARAM` reconstruction works cleanly and passes all 28 SHA-256 checks, and revealed two exact blockers to resolve:

1. **Pipeline settling (`backend/plans.pipeline:380-418`)**:
   - `loops.run` caps at 12 rounds (`while changed > 0 and rounds < 12`) and sets `loops-settled = (changed == 0)`.
   - When a large multi-loop function like `_stbi_zlib_compress` or `_LZ4HC_compress_generic_internal` hits 12 rounds and `reload.wrote-in-loop?` is `false`, `guards.run` exits immediately (`if not loops-settled { return }`).
   - Fix: run `when loops.unsettled? { start-over; cfg.build; loops.settled }` right after `loops.run` (before `homes.again` and `guards.run`).
2. **Diagnose and generalize the remaining rejection in `unswitch-body?`**:
   - Instrument/inspect which exact guard rejected `_stbi_zlib_compress`'s hash-chain loop and `_LZ4HC_compress_generic_internal`'s inner loops (candidates: `selected.len > 120`, a `CALL` in a cold error exit, `exit-for-use` when a live-out value is consumed past a post-loop merge rather than dominated by one exit, or a condition loaded from a `SLOT`/outer-loop invariant).
   - Add **trivial unswitching** first (zero `__text` cost, always profitable).
   - For non-trivial unswitching, keep a tight cost budget (`__text` discipline): prioritize invariant branches that (a) guard an inner loop, (b) eliminate a `CALL` or `STORE` in one copy, or (c) guard >= 4 instructions inside a small loop (`<= 24` blocks).
   - Run `until-stable { block-params.run; simplify.run }` right after unswitching so dead code and folded inner branches are cleaned up before `loops.strides`, `switches.run`, and `schedule.pass`.

**Expected Payoff:** **High on `lz4/level 9` and `stb_image`** (`~0.3–0.7%` geomean cycles).  
**Compile-time / Complexity Risk:** Low compile-time cost; watch `__text` growth carefully.

---

## 3. Relational & Path-Sensitive Range Analysis (`SCEV` + `LazyValueInfo` / `CVP`)

### What Stogir Already Has
- `backend/ranges.pass`: Tracks **per-value** signed and unsigned constant intervals (`[lo, hi]`) while walking the dominator tree, narrows on branch predicates against constants (`x < 10`, `x >= 0`), and solves loop `BLOCK-PARAM` intervals via optimistic widening.
- `backend/bits.pass`: Known-zero/known-one bit masks and demanded-bits propagation.
- `backend/loops.pass`: Recognizes unit-step and constant-stride induction variables (`stride`, `count-down`, `widen-index`).

### What LLVM Does That We Don't
1. **Relational / difference constraints (`LazyValueInfo`, `CorrelatedValuePropagation`, `ConstraintElimination`)**:
   - Tracks inequalities *between two SSA values* (`a < b`, `a <= b - k`, `a != b`), not just a single SSA value against a constant.
   - Example from `_stbi_zlib_compress`:
     - Outer loop header proves `i < data_len - 3` (signed, non-wrapping).
     - Inside the loop: `rem = data_len - i`, `limit = smin(258, rem)`.
     - Inner loop entry guard checks `limit > 0`.
     - Per-value intervals only know `i in [INT_MIN, INT_MAX]` and `data_len in [INT_MIN, INT_MAX]`, so `rem` is completely unknown.
     - With a single relational fact `i < data_len - 3 => data_len - i >= 4`, `smin(258, rem)` has lower bound `4 > 0`, so Clang **deletes `cmp w3, #0; b.gt` with zero code duplication** (no unswitching needed!).
2. **`ScalarEvolution` (`SCEV`) + `IndVarSimplify`**:
   - Represents affine recurrences `{start, +, step}<loop>` symbolically, computes exact backedge-taken counts, proves non-wrapping for 32-bit counters bounded by an invariant `n`, widens 32-bit IVs to 64-bit (eliminating `sxtw`/`uxtw` inside loops), and eliminates redundant bounds checks (`i < n` when `i < m` and `m <= n`).

### Concrete Evidence in Our Suite
- **`stb_image/round trip` (`1.057x` cyc)**: Eliminates `cmp w3, #0; b.gt` in both hot hash-chain loops of `_stbi_zlib_compress` without cloning the loops.
- **32-bit indexed loops (`cjson`, `lz4`, `zstd`, `stb_image`, `lua`)**: Eliminates remaining `sxtw` / 32-bit compare pairs where `loops.widen-index` cannot currently prove non-wrapping from `i < n`.
- **Coil self-compilation / `--debug-checks`**: Bounds-check elimination on slice/array loops (`i < len` => `i` in bounds, `i + 1 <= len`, transitive `i < m <= n`) is directly unlocked by relational facts.

### Stogir-Shaped Design Path
Full LLVM `SCEV` is large and compile-time expensive; a **scoped relational fact table** inside `backend/ranges.pass` gets the highest-value 80% cheaply:

1. **Piggyback on `ranges.pass`'s existing dominator-tree walk**:
   - Maintain a small push/pop stack of dominating relations `(lhs, rhs, kind, offset)` where `kind` is signed `<`/`<=` or unsigned `<u`/`<=u`, e.g., `a < b + k` (covering `a < b`, `a < b - 3`, `a <= b`).
   - Normalize `LT(a, SUB(b, CONST k))` (with non-wrapping or known `b >= INT_MIN + k`) to `a - b <= -(k + 1)`.
2. **High-value inference rules (O(small scope depth), capped at ~32 active facts)**:
   - **Difference lower bound**: When computing the interval of `SUB(b, a)`, if a dominating fact says `a < b - k` (non-wrapping) or `a <u b`, immediately tighten `SUB(b, a)`'s interval to `[k + 1, ...]` (for signed `nsw`) or `[1, ...]` (for unsigned `a <u b`). That feeds straight into `SMIN`/`SMAX`/`UMIN`/`UMAX` and `LT(0, limit)` in `ranges.pass` automatically!
   - **Direct & 1-hop transitive comparison folding**: Fold `LT(a, c)` if `a < b` and `b <= c` (or `a <= b` and `b < c`), and `NE(a, b)` if `a < b`.
   - **Feed into `loops.widen-index`**: Expose `ranges.less-than?(i, n)` so `widen-index` can widen 32-bit counters guarded by a loop-invariant upper bound.

**Expected Payoff:** **Medium on C benchmarks (`stb_image`, indexed loops), very high on bounds-checked Coil code.**  
**Compile-time / Complexity Risk:** Very low compile-time cost (reuses `ranges.pass`'s dominator walk); small, easily fuzzed (`ranges`/`fitting`/`cir-fuzz`) implementation.

---

## 4. General Auto-Vectorization (`LoopVectorize` + `SLPVectorizer`)

### What Stogir Already Has
Stogir already has solid targeted SIMD passes:
- `backend/vectors.pass`: Whole-loop vectorization for countable, top-tested, unit-stride loops (runtime alias checks, scalar epilogue, and even outer-loop vectorization around a single inner loop).
- `backend/lanes.pass` & `backend/reductions.pass`: Row packing and horizontal window-sum reductions.
- `backend/slp.pass`: **2-wide** lockstep SLP on adjacent 8-byte stores (`f64`/`i64` pairs) and widening reductions.
- `backend/pairs.pass`: Pairs two 16-byte vectors into 32-byte AVX2 vectors on x86-64.

### What LLVM Does That We Don't
1. **General `SLPVectorizer`**:
   - `slp.pass` only pairs **2 adjacent 8-byte lanes** (`adjacent?` checks offset `+8`) in strict lockstep.
   - LLVM packs **4x32-bit (`f32`/`i32`), 8x16-bit (`i16`), and 16x8-bit (`i8`)** isomorphic scalar trees, handles **operand commutation** (`a + b` paired with `b + a`), **broadcast/splat leaves**, **shuffled/strided loads**, **tree-root horizontal reductions** (e.g., 4-way dot products or checksum mixes), and **cost-models extract/insert overhead** across arbitrary DAGs.
2. **General `LoopVectorize`**:
   - **Predication / if-converted loop bodies**: Vectorizes loops containing `if/else` (lowering `COND`/`SELECT` to `cmgt` + `bsl` masks), whereas `vectors.pass` currently rejects loops with internal control flow.
   - **Interleaved memory accesses**: Recognizes AoS strides (`p[i].r, p[i].g, p[i].b, p[i].a`) and emits `ld2`/`ld3`/`ld4` / `st2`/`st3`/`st4` on AArch64.
   - **Broader reduction kinds**: `min`/`max`, bitwise `and`/`or`/`xor`, floating-point reductions (under `contract`/fast-math), and multiple simultaneous reductions in one loop.
   - **Target-aware VF & interleave factor cost modeling**: Picking VF=4 vs VF=8 vs VF=16 and 2x/4x unroll-and-jam based on register pressure and execution port balance.

### Concrete Evidence in Our Suite
- On the current 14 C apps, most remaining laggards (`yyjson`, `wren`, `lz4`, `brotli`) are control-flow-heavy parsers, interpreters, and LZ compressors where auto-vectorization rarely applies.
- Where it *does* apply (and will matter enormously on broader workloads): **`monocypher/all` (`1.072x` insns)**, **`box2d`**, **`lodepng`**, **`stb_image` (filters/color/resizing)**, audio/DSP, physics, and ML/numeric kernels.

### Stogir-Shaped Design Path
Rather than building a monolithic LLVM `LoopVectorize`, two focused extensions deliver the highest return per line of code:

1. **Generalize `backend/slp.pass` to `N`-wide (`2x64`, `4x32`, `8x16`)**:
   - Seed from contiguous store chains of length 4 (`4x32-bit`) or 8 (`8x16-bit`) and 4-term associative reduction trees.
   - Walk `N` isomorphic nodes in lockstep, allowing commutative operand swaps (`ADD`, `MUL`, `AND`, `OR`, `XOR`, `FADD`, `FMUL`), constant leaves (packed into a single vector constant/splat), and uniform leaves (splatted once).
   - Gate on a simple cost check (`scalar_insns - vector_insns - pack_extract_cost >= 2`).
2. **Extend `backend/vectors.pass` for if-converted (`COND`) bodies and `min`/`max`/bitwise reductions**:
   - Since `selects.pass` already if-converts small diamonds into `COND` nodes, teaching `vectors.pass` to lower `COND(cmp, a, b)` to vector compare + bitwise select (`VSELECT` / `bsl`) unlocks predicated loop vectorization without changing `vectors.pass`'s CFG model.
   - Adding `SMIN`/`SMAX`/`UMIN`/`UMAX`/`AND`/`OR`/`XOR` to `vectors.pass`'s reduction recognizer is similarly self-contained.

**Expected Payoff:** Modest on the current 14 C apps, **very high on numeric, media, image, physics, and crypto workloads**.  
**Compile-time / Complexity Risk:** Medium complexity for `N`-wide SLP; low compile-time impact if seeded only from contiguous stores/reductions.

---

## 5. Tail Duplication, Load-PRE, Post-RA Scheduling, and Code-Size Discipline

This is a cluster of targeted late-middle-end and machine-level passes that address the remaining 1–3% instruction/cycle gaps and our `+12.6%` `__text` overhead vs Clang.

### What Stogir Already Has
- `backend/thread.pass`: Threads incoming edges through a join when the join's branch condition is *statically known* on that edge.
- `backend/forward.pass` & `backend/sinks.pass`: Full load forwarding, redundant store elimination, and store sinking into joins.
- `backend/pressure.pass`: **Pre-RA** instruction scheduling (with pressure-guided retries).
- `backend/layout.pass`: Pettis-Hansen hot-trace layout with `calls-in?` penalizing immediate call blocks.
- `targets/a64/peephole.pass`: Local move retargeting, `ldp`/`stp` pairing, post-index folding, flag fusion (`subs`/`adds`/`ands`/`bics`), and duplicate-compare removal.

### What LLVM Does That We Don't
1. **Unconditional tail duplication (`TailDuplication`)**:
   - `thread.pass` only clones a join when the branch condition becomes constant on an incoming edge.
   - LLVM also duplicates tiny shared tails (<= 4 instructions, especially **indirect-branch / switch-dispatch blocks** and tiny loop latches) even when the target isn't statically known. In bytecode interpreters (`wren`, `lua`, `mujs`) and state-machine decompressors (`brotli/unpack`, `zstd/unpack`), duplicating the dispatch tail gives each opcode its own indirect branch predictor entry and eliminates a `b dispatch` jump per iteration.
2. **Partial Redundancy Elimination (`GVN-PRE` / `Load-PRE`)**:
   - `forward.pass` only eliminates a load when it is redundant on *all* incoming paths.
   - When a load is already in a register on the hot path (e.g., 1 of 2 predecessors, or written on the backedge) and missing on the cold entry/slow path, Load-PRE inserts the load on the missing predecessor and joins via a `BLOCK-PARAM` — removing the load from the hot path.
3. **Post-RA instruction scheduling & machine-level sinking (`PostRAScheduler` / `MachineSink`)**:
   - `pressure.pass` runs *before* RA. Any `[sp]` reloads, spills, rematerialized constants, and parallel-move copies inserted by `alloc.pass` + `emit.pass` are never rescheduled.
   - A reload inserted right before its consumer stalls for 3–4 cycles on L1D latency even when independent ALU instructions sit immediately above it.
   - This shows up directly in **`brotli/unpack` (`1.028x` cycles despite `0.997x` instructions)** and **`wren/method_call` (`1.047x` cycles despite `0.989x` instructions)**.
4. **Layout & target-lowering polish + code-size discipline (`__text = 1.126x`, `+535 KB`)**:
   - **Multi-block call-arm detection in `backend/layout.pass`**: `calls-in?(s)` only checks whether the single successor block `s` contains a `CALL`. In `cjson/_print_value`, the hot single-byte `strb` fast path still jumps over a `bl sprintf` escape block because the call lives in a switch/multi-block arm.
   - **Borrow lowering (`sbc`) in `targets/a64/a64.lower`**: Clang emits 17 `sbc` instructions in `yyjson/_write_f64_raw` (`cmp x10, #1000; ...; sbc x8, x0, xzr` for `x - (a <u b)`) vs Stogir's `0` (`cset + sub`). Lowering `SUB(x, once ZEXT(ULT(...)))` (with `once` only on `ZEXT`, not `ULT`, matching line 610's `ADD(once ZEXT(flags c), x)` so `drop-repeats` merges shared compares) saves 1 instruction per borrow.
   - **Code size (`__text = 1.126x`)**: Tighter unroll/versioning/switch budgets and cross-block tail merging (`BranchFolding`) improve L1 I-cache density on large switch-heavy functions (`yyjson`, `sqlite`, `brotli`, `wren`).

### Stogir-Shaped Design Path
Each piece is small, local, and low-risk:
1. **Post-RA reload hoisting** in `targets/a64/peephole.pass`: within a basic block, hoist `[sp]` reloads up past a small window (e.g., 4–6) of independent non-aliasing ALU/load instructions so L1D load latency is hidden.
2. **Multi-block `calls-in?` in `backend/layout.pass`**: propagate "leads unconditionally to a call within 2 blocks" so call-free fast paths always fall through cleanly.
3. **Small-tail / indirect-dispatch duplication** before `layout.pass`: duplicate `<= 4`-instruction blocks ending in `SWITCH`/`BR` into hot predecessors (`loop-depth > 0`) under a strict code-size cap.
4. **Targeted Load-PRE** in `backend/forward.pass`: for 2-predecessor joins where a load is already available on one predecessor (and not aliased on the other), hoist the load to the missing predecessor if the join is hotter than that predecessor.
5. **General borrow rule** in `targets/a64/a64.lower`: `SUB(x, once ZEXT(ULT(a, b)))` and `SUB(x, once ZEXT(ULT(a, CONST k)))` -> `subs` + `sbc(sf, out, x, zr)`.

**Expected Payoff:** **Medium** (`~0.3–0.8%` geomean cycles, targeted wins on `brotli/unpack`, `wren`, `yyjson/numbers`, `cjson`, plus smaller `__text`).  
**Compile-time / Complexity Risk:** Very low (every item is local and bounded).

---

## Recommended Order of Attack

| Priority | Item | Primary Targets | Est. Geomean Win | Effort | Compile-Time Impact |
|---:|---|---|---:|---|---|
| **1** | **Callee-saved eviction in `alloc.pass` + contiguous outer loops in `cfg.pass`** | `yyjson/numbers` (`-6%`), `yyjson/tweets`, `sqlite`, `brotli/q5`, protect `zstd/unpack` | **0.5–1.5% cyc** | Medium | Negligible |
| **2** | **Relational inequalities (`a < b + k`) in `ranges.pass`** | `stb_image`, 32-bit indexed loops, Coil `--debug-checks` | **0.2–0.5% cyc** | Low–Med | Negligible |
| **3** | **Trivial + cost-bounded loop unswitching in `guards.pass`** | `lz4/level 9`, `stb_image` (if not fully solved by #2) | **0.3–0.7% cyc** | Low–Med | Low (watch `__text`) |
| **4** | **Post-RA reload hoisting + multi-block `calls-in?` + `sbc` borrow + small tail-dup** | `brotli/unpack`, `wren`, `yyjson/numbers`, `cjson`, `__text` | **0.3–0.8% cyc** | Low (modular) | Negligible |
| **5** | **4-wide SLP in `slp.pass` + predicated `COND` & min/max reductions in `vectors.pass`** | `monocypher`, `lodepng`, `box2d`, future numeric/media code | Low on current 14 apps, **High** on media/numeric | Med–High | Low–Med |

*(External to this repo: translating LLVM `!tbaa` metadata in `stogir-llvm` is an independent quick win for **`wren/delta_blue` at `1.140x`**, since `backend/forward.pass` already implements TBAA via `kinds-apart?`.)*
