# Backend Compile-Time Performance Ideas

This document captures measured baselines, profiling breakdowns, concrete high-payoff ideas for pushing backend compile time at `-O2` / `-O3` to **2×+ faster** (and beyond), and lessons learned / dead ends discovered across Waves 1–77.

---

## 1. Where We Are Today (Waves 1–77)

Measured on the 500-function real-IR corpus (`bench-o2` / `bench-o3`) and `tests/bench.coil` (Apple Silicon M-series host):

| Benchmark | Original Baseline (`7cce29c0`) | After Waves 1–77 | Speedup |
|---|---:|---:|---:|
| AArch64 `-O2` (500 fns) | 715.9 ms | ~439 ms | **~1.63×** |
| AArch64 `-O3` (500 fns) | 682.6 ms | ~440 ms | **~1.55×** |
| x86-64 `-O2` (500 fns) | 729.7 ms | ~469 ms | **~1.56×** |
| `bench 2000 60 rich` | 2,112 ms | ~1,364 ms | **~1.55×** |
| `bench 500 200 rich` | 1,519 ms | ~966–1,039 ms | **~1.55×** |

### Current Phase & Hotspot Breakdown (~400–439 ms A64 / ~469 ms X64)

1. **Early IR (`~86.5 ms`)**
   - `early3.simplify.run`: **24.0 ms**
   - `early16.forward.run`: **17.1 ms**
   - `early20.simplify.run`: **12.2 ms**
   - `early15.promote.run`: **6.1 ms**
   - `early44.simplify.run`: **4.0 ms**
   - `thread.run`: **2.7 ms**
   - Remaining early passes: ~20.4 ms

2. **Late IR (`~165.6 ms`)**
   - `ranges.run` (2×): **14.4 ms** (**#1 single pass on `bench`**, 77 samples / ~10% of total)
   - `halves.shorten` + `halves.run` + `late367.simplify`: **14.3 ms**
   - `narrow.run` / `speed.run` / `orders.run` / `last.run`: **9.7 ms**
   - `forward.run` (late, 2×): **9.4 ms**
   - `bits.unread`: **8.5 ms**
   - `facts.solve` (3×): **8.3 ms** (24 samples on `bench`)
   - `cfg.build` (65× invocations): **8.0 ms** (29 samples on `bench`: `collect-cfg!` 15, `ordering` 8, `wire-blocks` 6)
   - `straight.run` + `straight.together`: **5.5 ms**
   - `loops.run`: **4.6 ms**
   - `unroll.run`: **4.5 ms**
   - `reload.run`: **3.8 ms**
   - ~100 smaller `simplify.run` sites + tail passes: **~74.6 ms**

3. **Codegen (`~147.9 ms` A64 / `~173.2 ms` X64)**
   - `alloc.run`: **50.9 ms** A64 / **67.9 ms** X64 (**#1 hotspot overall**)
   - `emit.run`: **28.3 ms** A64 / **32.4 ms** X64 (**#2 on `bench`**, 49 samples: `emit.pass.run`/`encode` 22, `rewrite` 10, `block-code` 9, `peephole` 8)
   - `schedule.build`: **28.1 ms** A64 / **31.4 ms** X64
   - `select.run`: **22.2 ms** A64 / **23.1 ms** X64
   - `alloc.prepare`: **15.6 ms** A64 / **15.6 ms** X64

4. **Cross-cutting Runtime & Memory Hotspots (`bench` sample counts)**
   - `rt/graph.coil`: `wake-rewrite!` (20), `keep-reached!` (16), `intern!` (12), `kill-and-wake!` (12), `replace-uses-waking!` (9)
   - `simplify.run-counting`: 36 samples
   - `_platform_memset`: **21 samples** (`begin-bare!`, `plans.pipeline.code`, `loops.pass.run`, `inst-grow!`, `phys-grow!`, `drop-loose-cycles!`)

Getting from ~440 ms down to **≤ 350 ms (≥ 2.0×)** requires **~90–100 ms** of additional savings across the big architectural buckets below.

---

## 2. Tier 1 — Highest-Payoff Architectural Ideas (Est. −60 to −110 ms)

### Idea 1: Overhaul `alloc.pass` Data Structures & Hot Loops (Est. −20 to −35 ms)
`alloc.prepare` + `alloc.run` is **66.5 ms** on A64 and **83.5 ms** on X64 (~15–18% of the entire backend).

1. **Replace `rt/lists.Lists` for `v.reads` and `v.writes` with flat CSR or inline-first storage**
   - Today every instruction operand appends to `v.reads` / `v.writes` via linked-chunk `Lists`, allocating cells and forcing pointer-chasing in `build-lives()`, `find-changes()`, `coalesce()`, and `merge-pair()`.
   - Most vregs (70–85%) have **1 write and 1–2 reads** in a single block!
   - **Design**: Store `(first-write: Int32, first-read: Int32, second-read: Int32, extra-head: Int32)` or build a single flat CSR (`read-off[Vreg]`, `read-pos[]` and `write-off[Vreg]`, `write-pos[]`) in one linear pass over `Inst` during `alloc.prepare`. That completely eliminates `Lists` cell allocations, gives O(1) contiguous indexing, and unlocks fast `build-vreg-ranges()` (which previously regressed only because `Lists` indexing was O(i)).
2. **Raw-pointer kernel for `build-lives()` and `advance()` / `scan()`**
   - Move the inner `build-lives()` block-bitvector union (`live-in` / `live-out` fixed-point) into a tight `rt/` helper using raw `u64` pointers with word-level `or` + change detection, and iterate blocks in reverse post-order (RPO) so acyclic functions converge in 1 pass instead of 2–3.
   - Skip `live-in` / `live-out` completely for single-block functions (`Block.count == 1`), and skip block-local vregs from the cross-block bitvectors altogether (pack cross-block vregs into compact dense indices `0..cross-count` so the bitvector width shrinks 3–5×!).
3. **Accelerate X64 `coalesce()` / `merge-pair()` / `settle()`**
   - X64 `alloc.run` is **17 ms slower** than A64 (`67.9 ms` vs `50.9 ms`), largely due to 2-address copy coalescing (`coalesce`, `merge-pair`, `try-whole`, `take-whole`) and tighter register pressure.
   - Maintain per-vreg `[min-pos, max-pos]` summary intervals (cheap once CSR/inline def-use exists) to reject non-overlapping or definitely-conflicting `merge-pair()` candidates in O(1) before walking pieces.
   - In `take-whole()` / `take-last-needed()`, maintain a small free-register bitmask per class and a sorted/indexed active-end bitset (`ends-bits` extended or per-class `u64` active masks) to avoid scanning all physical registers on every allocation.
4. **Skip `alloc.prepare` work for trivial/small blocks & dead copies**
   - Fuse `alloc.prepare`'s multiple walks over `Inst` (currently building `reads`, `writes`, `vreg-blk`, `starts`, `ends`, `calls` in separate passes) into a single linear forward pass over `Inst`.

---

### Idea 2: Rewrite Engine & `rt/graph.coil` Compact Layout + Incremental Rewriting (Est. −20 to −35 ms)
`simplify.run` accounts for **~65–80 ms** across the pipeline (`early3` 24 ms, `early20` 12 ms, `late367` + ~100 smaller sites ~40 ms), and `rt/graph.coil` core routines show up heavily in sampling.

1. **Pack `NodeMeta` into a single 32-bit or 64-bit word per node**
   - Today, checking a node's `op`, `type`, `dead`/`filed`, and `uses` touches **3–4 separate arrays** (3–4 cache lines per node visited in GVN/rewrites/passes!).
   - Packing `(op: u16, type: u8, flags: u8)` into one `u32` (or `(op: u16, type: u8, flags: u8, uses: u32)` into one `u64`) cuts cache misses dramatically across every rewrite rule, `intern!`, `wake-rewrite!`, and pass scan.
2. **Avoid full-graph rescans in `simplify.run` / `until-stable` when worklist is empty or tiny**
   - Today `plans.pipeline` calls `simplify.run` at **112 sites**, many inside `until-stable { ... simplify.run }` loops where the preceding pass made 0 edits (or edited 2 nodes).
   - Track a graph `rewrite-dirty` worklist (or `last-simplify-edits` watermark per rewrite pass):
     - If `graph.edits == last-simplify-edits`, `simplify.run` returns in **O(1)**!
     - If only `k` nodes (e.g. `k <= 32`) were created/modified since the last `simplify.run`, seed the rewrite worklist with just those `k` nodes + their direct users instead of scanning `1..Node.count`!
   - Even better: differentiate `simplify` vs `narrow` vs `orders` vs `speed` dirty sets (or per-op dirty bitmask `dirty-ops: u64` / `[u64; 3]`), so `narrow.run` / `orders.run` / `speed.run` skip immediately if none of their root ops changed!
3. **Smarter `wake-rewrite!` & `replace-uses-waking!` fanout control**
   - `wake-rewrite!` is 20 samples on `bench` because replacing a widely-used node (like a constant or parameter) wakes every user even when the rewrite pass has no rule matching that user's op.
   - Pass the pass's `root-op-mask` (or `interesting-op-tbl`) into `wake-rewrite!` so non-matching user ops are never queued in the worklist at all.
   - Deduplicate `wake-rewrite!` with a 1-bit `in-work` flag inside `NodeMeta` (eliminating a separate array lookup).
4. **Faster `intern!` (GVN hash table) & `canonical!`**
   - Right now `intern!` is 12 samples on `bench`.
   - Split the GVN hash table or fast-path arity-1 and arity-2 pure nodes (90%+ of interned nodes!) with a dedicated inline hash combining `(op, ty, in0, in1)` without looping over `arity`.
   - Skip `intern!` during bulk graph construction when a node is obviously fresh (e.g., an input was just created with `uses == 0`), only inserting it lazily or directly into the table without probing for duplicates! (Huge win in `early3` and `adapter/build.coil`!)
5. **Eliminate redundant `keep-reached!` / `drop-unreached!` / `drop-loose-cycles!` sweeps**
   - `keep-reached!` is 16 samples on `bench`.
   - Only run `drop-unreached!` when control edges were actually deleted (`ctrl-kills > last-drop-ctrl-kills`), and skip `drop-loose-cycles!` when the function has no `LOOP` or `REGION` nodes (`not op-seen?(LOOP) and not op-seen?(REGION)`).

---

### Idea 3: `plans.pipeline` Pass Fusion, Deduplication & Tiering (`-O2` vs `-O3`) (Est. −15 to −30 ms)

1. **Deduplicate `bits.tell-all()` across `bits.unread`, `halves.shorten`, and `halves.run`**
   - Currently `bits.tell-all()` runs **3 separate times** in late IR (`bits.unread`, `halves.shorten`, `halves.run`) even when nothing invalidated demanded bits between them.
   - Cache `bits.told-at = graph.edits`: if `bits.tell-all()` is called when `graph.edits == bits.told-at`, return immediately in O(1)!
   - Even better: check if `halves.shorten` and `halves.run` can share one demanded-bits computation (or run `halves.shorten` right after `bits.unread` when demanded bits are already warm).
2. **Deduplicate `facts.solve` (currently 8.3 ms across 3+ runs, 24 samples in `bench`)**
   - Cache `facts.solved-at = graph.edits` so `facts.solve` is an O(1) no-op if the graph didn't change.
   - Furthermore, check whether `facts.solve` inside `when loops.has-loop?` before `orders.run` actually needs a full re-solve when only non-value / non-bound ops changed.
3. **Pre-gate low-hit passes in `late` with O(1) op/type bitchecks**
   - Audit every pass in `plans.pipeline:late` with hit rate < 10% across the 500-fn corpus:
     - `straight.run` + `straight.together` (**5.5 ms**): only useful when the function has consecutive scalar loads/stores or vector-packable straight-line chains; add an O(1) `straight.wanted?` pre-check (e.g. `load-count >= 2 or store-count >= 2`) before doing full block walks.
     - `reload.run` (**3.8 ms**): skip if the function has no `LOAD` or no `STORE`/`CALL` (or no `LOOP` for `reload.after-loops`).
     - `arrivals.run`, `combine.neighbours`, `twins.run`, `asked.run`, `members.run`, `sinks.run`, `tested.run`, `wanted.run`, `fixed.run`: add O(1) `op-seen?` / `Block.count` pre-checks in `plans.pipeline` so trivial functions (1–3 blocks, no loops, no memory ops) fly straight through `late`!
4. **Separate `-O2` vs `-O3` pipeline budgets (if allowed by policy)**
   - Currently `-O2` and `-O3` run virtually identical `plans.pipeline` (`default`), which is why A64 `-O2` (439 ms) and `-O3` (440 ms) take the exact same time!
   - If `-O2` is allowed to skip the most expensive, rarely-triggered `-O3` passes (e.g., 2nd `ranges.run` on non-hot loops, `pressure.candidate?` retry loop on non-spilling functions, `endings.run`, `straight.together`, aggressive `unroll` / `vectors` exploration on cold blocks), `-O2` can easily gain an extra **15–25%** while keeping `-O3` at maximum code quality.
   - Note: even **without** changing `-O2` vs `-O3` output quality, tightening `pressure.candidate?` (to skip the retry allocation+emit pass when spill count is 0 or below threshold) directly saves double `alloc.run + emit.run`!

---

## 3. Tier 2 — Medium-Large Targeted Ideas (Est. −25 to −45 ms)

### Idea 4: `emit.pass` + `lang/isa.coil` Single-Pass Encoding & Zero-Overhead Byte Emission (Est. −10 to −15 ms)
`emit.run` is **28.3 ms** A64 / **32.4 ms** X64 (**#2 hotspot on `bench`**, 49 samples: `encode` 22, `rewrite` 10, `block-code` 9, `peephole` 8).

1. **Single-pass fixed-width encoding on AArch64 (`emit.pass`)**
   - AArch64 instructions are **always 4 bytes**!
   - Yet `emit.pass` runs a multi-pass layout/relaxation loop (`sizes` → `offsets` → `encode`, plus branch relaxation) designed for variable-length x86-64.
   - On AArch64 (fixed-width ISA, `isa.FIXED-WIDTH != 0`):
     - Compute block byte offsets in **one O(B) pass** (`block-bytes = live-inst-count * 4`, or exact count skipping `COMPILER-BARRIER`).
     - Emit all 32-bit instruction words directly in **one single pass** with direct branch displacements known upfront (only falling back to long-branch veneer if a function exceeds ±128 MB, which is virtually never)!
     - Pre-reserve the exact `total-bytes` in `code` once (`room-u8!(total-bytes)`), then use an **unchecked `put-u32-unchecked!`** raw pointer store inside `encode()` instead of bounds-checking + capacity-checking on every single instruction!
2. **Faster `block-code()` & `rewrite()` in `emit.pass`**
   - `emit.pass:rewrite()` (10 samples) and `block-code()` (9 samples) copy/rewrite every `Inst` from `select`/`alloc` into final physical instructions.
   - Fuse virtual-to-physical register substitution directly into `encode()` (or do in-place register rewrite on `Inst` without allocating/copying a second instruction stream where possible).
   - Skip `peephole` passes completely on 1-instruction blocks (e.g. single `JMP`/`RET` exit trampolines).
3. **x86-64 encoding fast paths**
   - Pre-reserve `inst-count * 15` bytes in the code buffer (or per-block upper bound) so `put-u8!` inside `lang/isa.coil` generated encoders doesn't check capacity on every byte (REX, opcode, ModRM, SIB, disp, imm = 4–6 capacity checks per instruction!).
   - Pack short branch relaxation to skip re-encoding blocks whose length didn't change.

---

### Idea 5: `ranges.pass` Caching & Fast Convergence (Est. −5 to −9 ms)
`ranges.run` is **14.4 ms** (2× calls) and the **#1 single pass on `bench` (77 samples / ~10%)**.

1. **Replace global `fc` cache clear on every `note()` with versioned/narrow invalidation**
   - Today `ranges.pass` uses an epoch-tagged `find` cache (`fc`), and **every single `note()`** bumps `find-epoch`, invalidating cached interval queries for the *entire function* even when `note()` only refined one unrelated variable or one dominated branch!
   - Instead, track a **scope stack** or **per-node generation / small fixed-size undo log** (`saved-fc` only for nodes whose inputs were actually noted, or a 2-level cache: immutable global facts from `facts.solve` that NEVER invalidate on `note()`, plus a small branch-local overlay table for the 1–8 variables actually refined along the current dominator path!).
   - That alone avoids recomputing the same loop-invariant / parameter intervals dozens of times per branch!
2. **Fast-path `walk()`, `give()`, `decide()`, and `plainly()`**
   - In `walk()`, avoid pushing/popping dominator-tree scopes for blocks that neither branch on a range-relevant comparison nor contain any range-testable uses (`block-has-range-test` precomputed in 1 linear pass).
   - In `plainly()` / `decide()`, short-circuit immediately on `CONST` and nodes whose `bits > 64` or `float` before touching cache arrays.
   - Note on loop params: keep the tightening round in `guesses-held?()` (required by `tests/optimized.coil:tested-before-too` — see Section 4), but skip `guesses-held?()` entirely for loops with **0** range-relevant guards inside the loop body!

---

### Idea 6: `schedule.pass` & `select.pass` + `lang/lower.coil` (Est. −10 to −18 ms)
`schedule.build` is **28.1 / 31.4 ms** and `select.run` is **22.2 / 23.1 ms** (~50 ms combined).

1. **`schedule.pass`: Trim `tighten()` / `reorder()` and accelerate `latest()` / `order-block()`**
   - `schedule.build` runs early placement → late placement (`latest`) → block ordering (`order-block`) → pressure-aware `tighten()` / `reorder()`.
   - For functions with small blocks (e.g. `<= 8` live nodes) or low peak live count (`<= available-regs - 4`), skip `tighten()` / `reorder()` entirely — there is no register pressure to relieve!
   - In `latest()`, maintain a precomputed `dom-depth[Block]` and fast binary-lifting / LCA cache; for nodes whose users are all in the same block as their early block (the common case ~65% of pure nodes!), `latest(n) == early(n)` in O(1) without calling `lca` at all.
   - In `order-block()`, avoid priority-queue / ready-list sorting overhead for chains where `ready.len == 1` (fast-path single-ready pop without scanning priorities or computing latencies!).
2. **`select.pass` + `lang/lower.coil`: Faster rule matching & emission**
   - `select.run` builds bottom-up DP tiles (`choose-rule`), runs fusion passes (`find-sum`, `find-halves`, `find-pairs`, `find-carry`), and emits machine `Inst`s (`lower.emit`).
   - **Rule-table dispatch**: in `lang/lower.coil`, generate a dense jump-table / decision tree per `(op, type-class)` so `choose-rule` evaluates the fewest possible predicates (especially for `ADD`, `LOAD`, `STORE`, `CONST`, `IF`, `CMP`, which are >70% of all nodes).
   - **Single-pass tree tiling for acyclic single-use subtrees**: skip DP cost array writes for leaf constants and trivial 1-rule ops (`PARAM`, `BLOCK-PARAM`, `COPY`, `JMP`, `RET`).
   - **Pre-gate fusion passes**: only call `find-halves` when `op-seen?(UMULH) or op-seen?(SMULH)`, `find-carry` when `op-seen?(ZEXT) and op-seen?(ULT)`, `find-pairs` when block has `>= 2` loads or `>= 2` stores.

---

### Idea 7: `cfg.pass` Incremental Maintenance & Eliminating `_platform_memset` Hotspots (Est. −8 to −15 ms)

1. **`cfg.pass` (8.0 ms across 65 calls; 29 samples on `bench`)**
   - `cfg.build` is called 65 times in `plans.pipeline`; even with `built-at == ctrl-edits` early exit, any single dead-branch fold triggers a full `collect-cfg!` (15 samples) + `ordering` (8 samples) + `wire-blocks` (6 samples) + dominator tree + loop tree rebuild!
   - **Split CFG layers**: separate lightweight *block+edge* rebuild (`collect-cfg!`) from *dominator tree* (`doms`) and *loop forest* (`loops`). Many passes only need `Block` + `preds`/`succs`, not dominators or loop depths — compute dominators & loops lazily on first query (`ensure-doms()`, `ensure-loops()`), or only when `ctrl-edits != doms-at`!
   - **Fast-path single-block / straight-line CFGs**: if `Block.count <= 2`, dominator tree and loop detection are trivial O(1) (no Cooper-Harvey-Kennedy iterative solver, no DFS arrays!).
   - **Reuse `Block` list storage (`persist`)** instead of clearing and reallocating `preds`/`succs` vectors on every `start-over`.
2. **Eliminate the 21 `_platform_memset` samples**
   - Sampling pinpointed `_platform_memset` in:
     - `begin-bare!` (clearing node/column arrays at function start)
     - `plans.pipeline.code` (clearing codegen columns)
     - `loops.pass.run` (clearing loop arrays)
     - `inst-grow!` / `phys-grow!` (zero-initializing newly grown instruction & vreg arrays)
     - `drop-loose-cycles!` (zeroing visited/state arrays)
   - **Fixes**:
     - Use epoch-stamped `persist` arrays in `loops.pass` and `drop-loose-cycles!` (zero `memset` per call!).
     - In `inst-grow!` and `phys-grow!`, **don't zero-fill fields that are immediately overwritten on `emit-inst!` / `new-vreg!`** (use uninitialized resize `set-len-uninit!` for `a0/a1/a2/a3/op/kind`, only zeroing sparse flag fields or writing all fields unconditionally in the constructor!).
     - In `begin-bare!`, only zero the active prefix `0..Node.count` (or use epoch stamps for remaining `Node` columns; Wave 68 already reduced `Node` columns to 57 / 1-word bitmask — converting the next ~20 sparse columns to `persist` epochs shrinks `begin-bare!` even further!).
3. **`facts.flow` (8.9 ms; 24 samples on `bench`)**
   - Skip `solve-forward!` user walks whenever a node's fact stays at `top` (no information gained — cannot refine any user!).
   - For acyclic functions (`not op-seen?(LOOP)`), evaluate `facts.solve` in **single-pass topological (RPO) order** with ZERO worklist pushes/pops! (Loops only need the worklist on loop headers and their reachable bodies.)

---

## 4. Tier 3 — Architectural / Compiler-Wide Multipliers (Longer-Term, 2×–4× Total)

1. **Function-level parallelism across threads (multi-core compilation)**
   - Each function's `unit.State` is already completely self-contained (`persist` arrays live per `unit.State` instance, zero global mutable state!).
   - Running `plans.default` across a thread pool of `N` worker `unit.State`s (each reusing its own warm `persist` buffers across functions!) gives near-linear `4×–8×` wall-clock scaling on multi-function modules (like compiling Coil itself, Box2D, llama.cpp, etc.).
   - Bonus: keeping one warm `unit.State` per worker thread preserves all `persist` buffer reuse with zero locking!
2. **Avoid re-optimizing trivial / wrapper functions**
   - Functions with `Node.count <= 16` and no loops/calls/memory ops (getters, setters, enum constructors, thin wrappers — often 30–50% of real programs!) can run a stripped-down `plan tiny` (`tidy`, `select`, `alloc`, `emit`) instead of checking 80+ gates in `early` + `late`.
3. **Compile-time `.pass` / `.lower` / `.rewrite` codegen improvements (`lang/`)**
   - **Direct struct-of-arrays (SoA) vs AoS where fields are read together**: `Inst` fields (`op`, `a0`, `a1`, `a2`, `kind`) are almost always accessed together in `alloc`, `peephole`, and `emit`; keeping hot `Inst` fields in a single compact 32-byte struct (`[InstHot]`) instead of 8 separate `Col` arrays eliminates 6–7 cache-line fetches per instruction across `select` → `alloc` → `peephole` → `emit`!
   - **Inline `Block` / `Vreg` / `Inst` bounds-check elision** in `lang/pass-expr.coil` when iterating `for b in Block`, `for i in Inst`, `for v in Vreg` (the loop bound IS the array length!).

---

## 5. Lessons Learned & Dead Ends (Do Not Repeat)

These ideas were tested empirically during Waves 1–77 and **reverted** for concrete reasons:

1. **Coarse gating of `cfg.build`, late `forward.run`, or post-loop `ranges.run` in `plans.pipeline`**
   - *What happened*:
     - `when cfg.outdated? { cfg.build }` missed control-edge rewrites by `thread.run` / `selects.route` that didn't kill block `head`/`last`, causing a **60 GB stale-CFG OOM** when late `forward.run` ran.
     - `when forward.need-late? { forward.run }` missed forwarding exposed by `ranges`/`thread`/`switches`/`unroll`, regressing `blood-compress` (`+324M` insts, `1.05× → 1.09×`), `llama.cpp` (`+16.5M` insts), and `libwebp lossless` (`1.04× → 1.06×`).
     - `when ranges.after-loops-wanted?` missed post-loop interval folding.
   - *Rule*: Rely on **exact** `graph.edits` / `ctrl-edits` watermarks inside each pass (`cfg.build`, `forward.run`, `ranges.run`) rather than manual `mark-dirty` flags scattered across caller passes.
2. **Skipping the early `when cfg.has-v128? { masks/picked/gathered }` block in `plans.pipeline`**
   - *What happened*: Broke x86-64 `tests/optimized.coil:check-gathered-words` (`words out of vectors: 4, not 0`).
   - *Rule*: Keep it gated by `when cfg.has-v128?` (zero cost on non-v128 functions).
3. **`early3.simplify.run-light`**
   - *What happened*: Skipping full rewrites at `early3` simply deferred simplifications into `promote`, `forward`, and `early20`, making the total early phase slower.
4. **Raising `collect-groups!` threshold (`5 → 20`) in `lang/rewrite.coil`**
   - *What happened*: Regressed `speed.run` (+3.0 ms), `narrow.run` (+2.0 ms), and `last.run` (+1.6 ms) because pushing nodes to `work` disables the `fast-grp` linear-scan fast path and introduces linked-list chasing + sorting.
5. **`build-vreg-ranges()` over `rt/lists.Lists` `v.reads`/`v.writes` in `alloc.pass`**
   - *What happened*: Regressed `alloc.run` by `+1.8 ms` A64 / `+3.0 ms` X64 because `Lists` indexing is O(i) and scanning `b.succs` per vreg was more expensive than the existing liveness scan.
   - *Rule*: Only revisit vreg-range summaries **after** replacing `Lists` `v.reads`/`v.writes` with flat CSR/inline storage (Idea 1.1).
6. **Pre-sizing GVN `.table` to `next_pow2(count * 2)` in `rt/graph.coil:grow-table!`**
   - *What happened*: Oversized `.table` 4× (only pure nodes are interned, not control/memory/params), hurting L1 locality and `memset` time (`early3.simplify.run +1.0 ms`).
7. **Reducing `forward.pass:MOST-KNOWN()` from `64 → 32`**
   - *What happened*: Saved ~1.5 ms compile time but missed store-to-load forwards on large functions, growing `.o` code size by `+5.5 KB` (`+0.6%`).
8. **Skipping the tightening pass in `ranges.pass:guesses-held?()` or skipping `p-guessed > 1`**
   - *What happened*: Broke `tests/optimized.coil:tested-before-too` (`no vector adds`), which relies on the 2nd monotonic-counter guess and tightening round.
9. **Epoch-based `persist` arrays across functions (`cir-fuzz` cross-function determinism)**
   - *What happened*: Advancing `alloc-blk-base += Block.count + 2` (using the *current* function's block count instead of saving `alloc-blk-next = alloc-blk-base + Block.count + 2`) caused a smaller function after a larger function to collide with stale block marks (`cir-fuzz 250 3501`, seed 3611). Similarly, growing `read-bits-arr` without growing parallel `telling-in-arr` caused `--debug-checks` OOB on `cir-fuzz-checked` seed 220.
   - *Rule*: Whenever adding a `persist` epoch/offset, always track `next` (never advance by the *new* function's size), always grow parallel arrays together, and always test with `cir-fuzz 250 3501` and `cir-fuzz --debug-checks`.

---

## 6. Recommended Attack Order for the Next Sprint (to Clear ≥ 2.0×)

| Priority | Target | Est. Savings | Risk |
|---|---|---:|---|
| 1 | `alloc.pass` flat CSR/inline def-use + compact cross-block liveness + X64 `coalesce` intervals | −20 to −35 ms | Medium |
| 2 | `rt/graph.coil` packed `NodeMeta` + `simplify.run` dirty-op/small-worklist fast path + filtered `wake-rewrite!` | −15 to −25 ms | Medium |
| 3 | `emit.pass` + `lang/isa.coil` single-pass A64 encode + pre-reserved unchecked byte writes | −10 to −15 ms | Low-Med |
| 4 | `plans.pipeline` `bits.tell-all()` / `facts.solve` edit-watermark caching + low-hit pass pre-gates (`straight`, `reload`, `arrivals`) | −8 to −15 ms | Low |
| 5 | `ranges.pass` 2-level immutable/local `fc` cache (no global invalidation per `note()`) | −5 to −9 ms | Medium |
| 6 | `schedule.pass` skip `tighten`/`reorder` under low pressure + `ready.len == 1` fast path | −5 to −10 ms | Low |
| 7 | `cfg.pass` lazy doms/loops + `inst-grow!`/`phys-grow!` uninit resize + acyclic RPO `facts.solve` | −8 to −15 ms | Medium |
| 8 | Compact `InstHot` SoA→AoS struct + function-level multi-threaded compilation | −15 ms single-thread / **4–8× multi-core** | High |
