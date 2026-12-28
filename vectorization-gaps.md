# Closing the vectorization gaps with LLVM

**First coordinate the x86 work. Then optimize the paths that cost cycles even when both compilers use SIMD.** The first diagnostic for a slow loop is which path it takes at the failing length. The widest instruction anywhere in the function answers a different question.

## Work already in progress

The inspected Stogir pair uses the `vectorization` branches of this backend and `stogir-c`. The shared work on packing expressions with multiple users and hoisting loop bounds is already in its ancestry. I also found two related branches outside the inspected pair. Their effects on these workloads are unmeasured.

| Area | Work to reuse | What to reconcile |
| --- | --- | --- |
| x86 instruction selection | `vector-constants` in `.worktrees/build-speed` handles AVX encodings, memory operands, 32-byte arithmetic, widening and combining vector halves. | Keep the checks for operand order, masking and inactive lanes when combining its rules with the 512-bit paths here. An AVX2 instruction is not necessarily valid at twice the width. |
| Vector formation | The same branch recognizes float records and matches the halves of vector values. | In `backend/pairs.pass`, prove the **whole** value is available at its new use. A later input to the high half can make moving the pair across a store invalid. Check this with an intervening aliasing store and with a disjoint store. |
| CPU selection | `avx-said` in the C frontend carries feature overrides, BMI2 and whether floating-point exceptions are observable. | Preserve native CPU detection, per-function switches, GFNI and the individual AVX-512 feature bits. Check both switch orders and that disabling AVX suppresses dependent operations. Keep exception observability separate from permission to reassociate sums. |

### Suggested order for the combined checkout

1. **Unify the feature contract.** Resolve `compiler/bridge/backend.coil`, `src/driver/driver.loom`, `src/driver/x64_machine.loom` and `src/lower/cir.loom` in the C driver together with `adapter/output-target.coil` here. Verify the flags arriving at the backend for baseline x86-64, v2, v3, v4, Sandy Bridge and native, including explicit disables.
2. **Keep the encoder and decoder in agreement.** Resolve `targets/x64/x64.isa`, `x64.lower`, `x64.opcodes`, `simd.pass` and `sim/decode-x64.pass` together. Check VEX versus EVEX, preserved operands, mask reads, zeroing versus merging, and compressed displacements in `tests/read-back-x64.coil`. Inspect the resulting objects with an independent disassembler. Masked-off addresses must remain untouched.
3. **Reconcile pairing last.** Review `backend/pairs.pass` and the scheduling dependencies together. Run the memory-order tests and the coupled recurrence in `tests/vector-lanes.coil` before judging profitability. Keep one release of the module in `check-from-large-table` in `tests/optimized.coil`. A textual merge alone does not establish correct worker lifetime.
4. **Remeasure the combined source.** The graph and tables should always compare one clean Stogir source pair with LLVM. Do not add projected gains from overlapping changes. Use the same generated C, targets and inputs for both compilers.

## Recommended engineering order

This review uses the latest generated objects. A complete paired timing run is still pending. The order reflects the scope of each change and the evidence in the assembly.

1. **Remove redundant shuffles for interleaved data.** In `distance_squared_f32`, Stogir separates the three coordinates of both inputs before subtracting. LLVM subtracts and squares contiguous vectors, then separates the results for summation. Teach [the record handling in vectors.pass](backend/vectors.pass) to move identical lane-wise operations ahead of a common permutation when every field participates and both layouts match. Preserve the order of the final additions. Use `cross_product_f32` as a counterexample because it mixes coordinates. Check permutation counts, stack accesses and cycles.
2. **Account for setup and tails in short loops.** Start at `worth-from`, `enter` and `segmented` in [vectors.pass](backend/vectors.pass). The segmented scan currently enters at one full group. Price mask setup, dependent shifts and the remainder. On Apple, `two_tests_u8` has a scalar tail with branches. LLVM has a four-element path and uses conditional compare and select at the end. Test 7, 16, 17, 31, 127 and 128 elements, predictable and mixed predicates, plus zero length. Avoid speculative reads where the scalar code skips a load.
3. **Account for register pressure when selecting a width.** Inspect `mix3_u16` on x86. Wide permutation constants, insertions and stack transfers add setup work to a 512-bit loop. Count the simultaneously live data and index vectors when choosing a group. Reuse the cost walk in [pairs.pass](backend/pairs.pass). Limit alternative plans to those that change the expected number of shuffles or spills. Avoid compiling every loop at every width.
4. **Let runtime evidence decide which coverage gaps to close.** Inspect the paths below. Favor a change when the affected lengths cost more cycles and the new path preserves memory and floating-point semantics.

### How to decide whether a change is worth keeping

Follow the [comparison instructions](tools/README.md#comparing-vectorization-with-llvm). Count each standard function and length once. Track the geometric mean, the 95th percentile and counts above 1.10× and 1.50× LLVM cycles separately for each CPU. Split losses by whether both functions use packed instructions. Inspect the branch taken at each slow length. Check alternate inputs, TSVC and PolyBench separately.

Require correct outputs and untouched guard bytes. Review signed-zero ties separately. Preserve elapsed time, instructions, generated bytes, compiler CPU and wall time, peak memory and raw repetitions. Check compilation of application files alongside the generated kernels. Treat changes within run-to-run noise as inconclusive.

## Which SIMD gaps are real?

The table counts functions containing a reachable packed arithmetic operation or permutation. A wide load, lane transfer or interleaving store alone is outside that definition. The four columns are mutually exclusive.

| Processor | Both | Stogir only | LLVM only | Neither | Functions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Apple M2 Max | 975 | 94 | 14 | 204 | 1,287 |
| Ryzen AI Max+ 395 | 1,088 | 61 | 37 | 101 | 1,287 |

**Apple.** Twelve of the 14 LLVM-only entries already move multiple elements with NEON. For instance, `stride3_u8` uses `ld3` and `duplicate4_u8` uses `st4`. A shuffle added to either could increase the count without saving a cycle. The two scalar candidates are worth separate experiments.

- `delayed_scan_f32` computes `d[i] = d[i-2] + a[i]`. Carry the even and odd sums in two lanes, preserving the addition order within each chain. Compare against the existing two independent scalar chains. Test lengths 0 through 5, odd final counts, signed zero, infinities and alias rejection. Only use a 64-bit load when both lanes are live.
- `update_last4_f32` updates only field 3 from field 0 and a second input. Price a structure load plus lane stores against four scalar updates. Preserve the three untouched fields and reject any read past the last valid field.

**x86-64.** All 37 LLVM-only entries are scalar in the Stogir object. Twelve are indexed gathers or scatters. Isolate the index calculation from the transfer when reading LLVM's assembly. Packed masking of indices does not prove that the loads or stores themselves were vectorized.

- Start with independent reads of 32- and 64-bit elements, known index range and legal scale. Compare the unrolled scalar loop with a gather on the actual target. Vary table size, locality, duplicate indices, and offsets. Do not widen a byte or halfword load beyond the object to make a gather possible.
- Treat writes separately. Prove that the last writer wins for repeated indices, or retain ordered stores. A histogram also has a read-modify-write dependency. Never turn it into independent gather/add/scatter steps without handling collisions.
- For sparse record updates, compare masked transfers with the existing scalar path. Verify first and last fields, incomplete records, in-place swaps and shifted overlap. Keep invalid or excluded addresses behind guard pages in the tests.
