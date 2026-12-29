# Vectorization coverage and remaining work

The x86 work from the handoff is integrated in the backend, the C frontend, the LLVM IR adapter and the benchmark checkout. The adapter uses the same backend as the C driver. The measurements below use direct C input.

**Prioritize loops where a measured loss affects an application.** Start with the path taken at the problem length. A vector instruction elsewhere in the function can hide a costly alias check, short scalar path or remainder loop.

## What the objects contain

This table covers the same 1,337 standard functions at `-O3` on each target. The four columns are mutually exclusive. A function qualifies if its reachable code contains a packed operation or permutation. Whole-vector loads and stores, structure transfers and lane moves alone are recorded separately. Counts describe the presence of instructions and say nothing about how frequently those instructions run.

| Target | Both | Stogir only | LLVM only | Neither |
| --- | ---: | ---: | ---: | ---: |
| Apple M2 Max, Apple M2 target | 994 | 97 | 23 | 223 |
| Ryzen AI Max+ 395, x86-64-v3 | 1,085 | 113 | 10 | 129 |
| Ryzen AI Max+ 395, native | 1,152 | 87 | 16 | 82 |

The measured release uses backend `cddafe41` and C frontend `2c4a56c`. Clang is 23.1.4 on macOS and 23.1.8 on Linux. Both sides use the same target, `-ffp-contract=off` and `-fno-math-errno`. The [comparison guide](tools/README.md#comparing-vectorization-with-llvm) covers reproducing the tests and collecting timings.

### Where the counts need interpretation

- **Apple.** Twelve of the 23 LLVM-only cases use structure transfers or lane moves in Stogir. Eight others are signed and unsigned remainders. In `rempair_u32`, LLVM sets the low bits of four divisors with one `orr.4s`. Both compilers use scalar `udiv` and `msub` for each lane. Time that sequence before adding more packing or unpacking.
- **AVX2.** The ten cases include leading-zero counts, conversion to signed 64-bit integers, row operations, indirect reads and a delayed scan. Verify the floating-point domain, the behavior at zero, exact tail bounds and the real iteration dependency before choosing a substitute sequence.
- **Native Ryzen.** Twelve of the sixteen cases involve indexed transfers. In `gather_u64`, LLVM masks indices and issues `vpgatherdq`. For every indexed case, distinguish packed index calculations from the actual reads and writes. Check duplicate indices before changing a scatter. Preserve the last writer and all intervening reads.
- **All three targets.** `delayed_scan_f32` appears on each list. Follow the dependency across iterations and compare the two-step recurrence with the scalar chain at small sizes. Preserve the order of floating-point additions and test odd lengths.

## Compile time on application code

The comparison here is Stogir against its own merged handoff. Each build compiles 174 C files from 15 programs. The total compares sums of per-program medians. The equal-weight result is the geometric mean of each program's median paired ratio. Negative values mean less time. Measurements include startup, preprocessing, parsing, optimization and writing object files. They exclude linking and execution.

| Target | Total at -O2 | Total at -O3 | Equal weight at -O2 | Equal weight at -O3 |
| --- | ---: | ---: | ---: | ---: |
| M2 Max, default | −4.0% | −3.4% | −2.5% | −2.2% |
| Ryzen, default | −4.3% | −4.6% | −3.2% | −3.0% |
| M2 Max, Apple M2 target | −4.1% | −3.4% | −2.3% | −2.2% |
| Ryzen, x86-64-v3 | −3.8% | −3.9% | −2.0% | −2.1% |
| Ryzen, native | −2.0% | −1.8% | +0.4% | +0.8% |

The default runs have no CPU or thread overrides. Explicit targets use one worker. On Linux, `-march=native` discovers usable features across the processors and enables AVX-512 on this host. The handoff treated that option as an unspecified target. Use `x86-64-v3` to hold AVX2 availability fixed.

With `-march=native -O3` on Ryzen, SQLite and QuickJS each saved about 46 ms. LodePNG added 23.5 ms and stb_image added 25.6 ms. In a separate paired test of the same release with AVX-512 enabled or disabled, enabling it added 11.9 ms to LodePNG and 3.1 ms to stb_image. For stb_image, investigate the processing common to narrower widths first.

Generated tests show a different cost. The 15,609-function stress file takes about 18% longer at Apple M2 `-O3` and 46% longer on native Ryzen. Compiling the Apple functions by emitted instruction type localized most of the extra time to the 5,222 functions that gained packed operations. The 3,253 that stayed scalar also took more time. The 6,858 packed by both builds got cheaper. The remaining 276 functions include changed transfer patterns. These partitions are diagnostic builds, so they do not sum exactly to the original translation unit.

In three instrumented runs on native Ryzen, the two invocations of vector pairing accounted for about 379 ms of extra work on the stress file. The same passes added about 8 ms in LodePNG and 7 ms in stb_image. On this processor even the 6,855 functions that already contained packed operations cost 20.5% more to compile as a separate group. Investigate the work of selecting and lowering additional widths in that group.

The private measurement report in `out/compile-cost/report/compile-time.md` includes absolute times, intervals and links to the underlying measurements. It uses a discarded warm-up and 10 or 12 alternating pairs per application. The handoff could not compile libdeflate on either host, so it is excluded throughout. Large generated suites have their own results.

## Recommended engineering order

1. **Find the expensive functions in the two image libraries.** Start with lowering, simplification, scheduling and register allocation. Count extra blocks, duplicated tails, spill slots and instruction bytes. Check the runtime paths before trading a runtime win for a cheaper compile. For a decline at both AVX2 and native widths, inspect the common transformations first.
2. **Keep the cost of failed vectorization low.** Use the scalar stress group to isolate analysis work. In [pairs.pass](backend/pairs.pass), candidates are already collected once per width. Prefer an early check using facts the compiler already has if it avoids another full graph traversal. Preserve candidate order, shared uses and the original memory dependencies. Compare generated object bytes whenever the change should affect only compilation cost.
3. **Use register pressure and short-loop costs to select a width.** Track simultaneous data and index vectors, the permutations needed at each width, setup, masking and scalar tails. Look at `mix3_u16`, small segmented scans and sparse record updates. Avoid running all optimization passes at every width. Keep the simpler path if widening adds spills without a measured benefit.
4. **Treat irregular memory separately.** Measure independent gathers with different table sizes, duplicate indices and access locality. Avoid out-of-bounds wide reads for byte or halfword elements. Check invalid masked addresses behind guard pages, repeated writes, in-place updates and shifted overlap. A histogram has a read-modify-write dependency even if the target can scatter.
5. **Check effects beyond the hot loop.** Test lengths around each vector boundary, different predicates and alternate input distributions. Track real applications separately from the standard kernels, stress cases, TSVC and PolyBench. For comparisons with LLVM use one current source pair and the same CPU flags and input. Keep all measured metrics. Report the geometric mean, 95th percentile and cases above 1.10× and 1.50× LLVM cycles.

## Verification

Across the three targets and two optimization levels, the generated suites completed 76,543,584 comparisons with no failing kernels. On each x86 target at each level, 7,710 min/max ties differed in the sign of zero from scalar Clang. The tests checked the exact sign against Stogir’s specified result.

Use [the generated cases](tools/vector_cases.py), the [scalar oracle](tests/vector-driver.c) and [the lane tests](tests/vector-lanes.coil). Run `tools/vectorize.py` with `--check --stress --scenarios --sizes 17 128 4096` at optimization levels 2 and 3 on Apple Silicon and at both x86 targets. For opposite-signed zero ties the oracle checks LLVM against scalar Clang and Stogir against the exact sign required by [rt/bits.coil](rt/bits.coil).

In the C checkout, `tools/test.py` covers feature switches, masks, aliases and tail behavior. Run `coil run tests/x64_switches/features.coil` to check repeated, different and malformed Linux processor flag lists. Keep BMI1 and BMI2 permissions independent, and check explicit enables and disables in both orders. From the backend's `tests` directory, run `coil run narrow.coil`, `coil run vector-lanes.coil` and `coil run read-back-x64.coil` for arithmetic, memory and instruction encoding checks.
