# Handoff: closing the gap with clang -O2 (parity worktree)

Last updated 2026-12-21.

## The task

Jimmy gave a list of 47 programs where stogir-cc (Stogir-compiled C) is slower than clang 23 -O2, and asked for us to be as fast on all of them. The method, from memory: sort the gaps into missing general optimizations, build each one in a general way, re-measure, repeat. Keep going through the plan.

## Where the work is

- Worktree `.worktrees/parity`, branch `parity`. **Nothing is committed.** Don't commit or push without being asked.
- The base is `main` at a52ebeb.
- **Staged** changes are the code generation work ported from `parametric-optimization`, without its search engine. That is layout, register, schedule, states, checksum, rewrite rules, `tools/flip.py` and `tools/suite.py`. This is build "p0".
- **Unstaged** changes are this session's work, listed below.
- `out/stogir-c` is an untracked copy of `~/Documents/Code/projects/stogir-c` (HEAD d5ff0b5) with this work's changes on top; until p107 it lacked d5ff0b5 itself, which cost 270 MB on sqlite3.c, built against this backend. Two of its changes must still be **ported to the stogir-c repo** through a worktree there:
  - `src/lower/cir.loom` ~188: on AArch64, `be::align_loops(u, if x64 { 16 } else { 4 })`.
  - `compiler/bridge/obj.coil`: the Mach-O writer, with `most-aligned` and the aligned data start. Without it, objects are malformed ("filesize greater than vmsize") when a section is 64-aligned.
- The project pad (`pad read clang-parity-2026-12-21`, notebook `coil-stogir-declarative`) has the table of missing optimizations. Its state is as of the middle of this session; add the items from this file.

## What was done (unstaged), by optimization

| Change | Where | Effect, measured |
|---|---|---|
| Choices between loaded floats made without branches (`computed-anyway`); FMA, FMIN, FMAX and rounding priced | `choices.pass`, `thread.pass` | perlin 1.52 → 1.00 of clang |
| An early way out folded into a `ret` | `emit.pass` encode, `targets/a64/peephole.pass` fold-return | fib2 1.10 → 1.01 |
| Chains that go round a loop reassociated | new `backend/chains.pass` (+ target stubs, units, Coil.toml, plans.pipeline) | puzzle 1.225 → 1.138 |
| A count that comes down by any constant step; `held-up` across diamonds; `forward.incoming` off the frame and of same-width integer types | `loops.pass`, `forward.pass` | Bubblesort 1.22 → 1.00 |
| `loops.counts-down` after the steps settle | `loops.pass`, `plans.pipeline` | nussinov inner loop is clang's 9 instructions |
| `loops.one-latch`: a loop gone round to from several places gets one latch, so it can be turned | `loops.pass` turn | ackermann tests before opening its frame |
| `ubfx` for a bitfield taken from the middle of a narrower value | `targets/a64/a64.lower` | rijndael 11% fewer instructions |
| AArch64 loops aligned (≤ 64 bytes kept to one line); the padding goes after an instruction that never falls through, if there is one, and only if the loops in between stay aligned (`place()`, `moves?`, `never-falls?`) | out/stogir-c cir.loom, `emit.pass`, both `peephole.pass` | a small hot loop crossing a 4 KiB boundary costs ~30% on this Mac. nussinov 0.89, ks 0.89. Mean over all programs 0.998 |
| Addresses apart when they add up the same values but for constants (`sums-apart?`, `sum-of`) | `forward.pass` | 23 programs faster, TSVC by up to 18% |
| `reduce()` groups addresses by step and root (`forward.base`), not by exact base, takes `SUB(x, i*step)` as a step back, and accepts a constant start below a constant bound with no entry test (`below?`) | `loops.pass` | s281: 10 instructions a round, like clang |
| A load whose address next round is one of this round's accesses (sums compared with the loop's back values swapped in: `moved-sum`, `moves-onto?`, `later-there`, `firstable?`) is carried | `loops.pass` pass-on | s291: 2 loads for 2 elements, not 3 |
| **Peeling**: a block parameter a round behind a stepped value (`im1 = i`) has its loop's first round written out before the loop, and is then that value less its step (`unroll.peel`, `behind`, `made-of?`, under flip bit 18) | `unroll.pass`, `cfg.pass` comment | s291 vectorized 16 wide like clang. CrossingThresholds-flt 0.93 of clang, -dbl 1.00 |
| The ranges bug from the jvm session: `first-guess` tested `k == 2` after ways became 1-based, so no counter was guessed to count up (fixed upstream on jit-support as dc8e788) | `ranges.pass` | bounds checks of counted loops are proven again |
| A signed division made unsigned is also made 32-bit when the dividend's range fits (`unsigned-of`), so the vectorizer can do it | `ranges.pass` | fixes the gemver/atax slowdown the ranges fix exposed. gemver 0.965, atax 0.96, bicg 0.99 of the build without the fix |
| Hangs turned into panics: `cfg.blocks`/`cfg.dominators` on control in no block, or a block nothing reaches | `cfg.pass` | |

Tests, all in `tests/optimized.coil` and all registered in the main list. Each was confirmed to fail when its optimization is taken out:
- `middle-fields`, `twice-round`, `stepped-until`, `carried-last`
- `apart-by-constants`: sums-apart
- `lagging-by-one`: peel + vectors
- `both-ways`: reduce groups, SUB, constant bound
- `same-place`: regression for the p14 miscompile
- `small-remainders`: unsigned-of

To build and run: `cd tests; coil build optimized.coil --release -O1 -o $Z/opt-test`, then run `$Z/opt-test`. The current state gives 0 failures.

## A miscompile found and fixed this session

Build p14's first `moves-onto?` treated any part of an address other than the loop's own block parameters as the same in both rounds. So `p[i]` read and written in one round was "carried" from the round before. That broke oourafft, bzip2, CoMD, dc, SMG2000, pcompress2 and nbench. The fix: such parts must be `steady?` (`moved-varies`). The `same-place` test catches it.

## Measurements

Builds are in `$Z/cc/<tag>`. Comparisons are by cycles, as a ratio to the older build; the "ins" column is the instruction ratio. They were run with all.py, which also checks every output.

- p10 → p11 (padding moved): mean 1.0018. Over 20M cycles 0.9995. Gains were nussinov 0.925, chomp 0.944 and CrossingThresholds-dbl 0.948. There are some placement losses (netbench-url 1.068, IRSmk 1.058), not re-checked.
- p11 → p12 (sums-apart): mean 0.9766 over the 23 that changed. No losses (LoopRerolling-dbl 1.029 was noise: 0.998 on rerun).
- p12 → p15 (groups, carried loads, peel, ranges fix): mean 0.9978, **no output differences**.
  - Gains: CrossingThresholds-flt 0.794, CrossingThresholds-dbl 0.924, cholesky 0.923, lu 0.944, bzip2-compress 0.957, zlib 0.964.
  - On rerun: lua, health, correlation and durbin were noise.
  - floyd-warshall stays at about 1.03 with unchanged instructions: placement, not looked at.
  - gemver, atax and bicg came from the ranges fix and are fixed in p16.
- **p16** is the current state. It has not yet had a full all.py run.

## Checks

`python3 tools/check.py $(which coil)` on p16: **native-backend: PASS**. That covers every suite, the fuzz run (6000 programs, every transformation fired), cir-fuzz (6000 + 1000 checked) and narrow (3.17M comparisons, 0 wrong). The output is in `/private/tmp/claude-501/s/152174149966/scratchpad/check-p16.txt`.

## Next steps

1. Run all.py p12 p16 and p0 p16 (regressions, outputs). Also time compiling with every optimization ("watch compile speed"), and measure CoreMark, SQLite, Lua, QuickJS and the Coil compiler.
2. Port the out/stogir-c changes to the stogir-c repo (see above).
3. Re-measure all 47 against clang with p16, then continue the catalogue:
   - nsieve-bits / 8b10b / Packing: the latch should be put above the test; that takes one jump a round instead of two. `layout.cut` scores the two cuts within about 1/16 of a round. The cut depends on a jump costing twice a taken branch and on the guess of eight rounds per loop. That looks like a weight-tuning dead end; find a structural reason first.
   - himenobmtxpa: we vectorize 8 wide, clang 16; ordered float reduction.
   - Addresses in backprop, queens, LinearDependence, LoopRerolling, huffbench and CrystalMk. Recheck them after the new `reduce` grouping.
   - FMA placement in mandel-2 / flops / whetstone.
   - mst: put `localmalloc` in its callers.
   - Reloads, `adrp` in loops and `ldrh`+`sxth` in gnugo / 8b10b / g721 / drop3 / Fhourstones.
   - puzzle (~1.135; `eor3` behind an arm-sha3 flag).
   - Not yet diagnosed: dry, fldry, adpcm (noisy), miniAMR, llubenchmark, bc, bzip2, zlib, QuickJS.
4. s291 still copies its carried register each round (`mov.16b v0, v3`), and the setup before its vector loop spills a lot.
5. gnugo's output differs in every build, base included. random.c:45 overflows `int` (undefined behavior), so its timings aren't comparable. Note this in the pad.
6. Update the pad cell `clang-parity-2026-12-21`.
7. Open bug, reported by the jvm session: a backend choice breaks ties on node-kind numbers, so the output depends on the order of `backend/nodes.ir`.
   - Inserting a node kind (AGAIN) in the middle of nodes.ir renumbered every later kind, and pifft and miniGMG changed deterministically: `ldrsw` became a plain load plus `add ..., sxtw`.
   - With AGAIN appended at the end instead, all 248 flip programs are byte-identical again.
   - Which pass does it is not found yet. Details are in stogir-jvm/handoff.md. The fix is to break the tie on something meaningful, not on the kind's number.
   - jit-support now has dc8e788 (ranges), 3c1b116 (AGAIN, appended last) and 138e2d8 (jit/loops, jit/rounds).

## Tools (scratchpad `Z=/private/tmp/claude-501/s/152174149966/scratchpad`, may be cleared on reboot)

- `$Z/t/stage.sh TAG`: builds stogir-cc from this tree into `$Z/cc/TAG` (~21 s). A build that "finishes" in 2–3 s failed. To see the error, run `coil build out/stogir-c --meta-opt=2 --release --backend llvm -o ...`.
- `$Z/t/vs.py TAG,TAG,cl PROGRAM...`: environment `N` (runs), `SEC`. It alternates runs and reports least, median and instructions.
- `$Z/t/hot.py PROGRAM TAG` (TOP, SECS, MIN, FN) for profiles.
- `$Z/t/all.py OLD NEW`: all 267 programs, ~10 min. Output differences show as `OUTPUT name`.
- `$Z/t/cross.py BINARY`: lists loops crossing a 4 KiB boundary.
- `$Z/k/tree.py LOG NODES DEPTH`: prints a node's inputs from a `DECLARATIVE_SHOW=fn DECLARATIVE_TIMES=1` dump.
- `DECLARATIVE_OFF=<bitmask>` turns choices off (see `backend/cfg.pass`). Bit 18 (262144) is address counters, grouped recurrences and now peeling.

## Coordination

The jvm session (branch jit-support, `.worktrees/jit-support`) committed the ranges counter fix as dc8e788 there. It asked us to take the gemver/atax follow-up, which is now `unsigned-of` in `ranges.pass` here. **Tell it** which commit to take once this is committed, or it will pick it up when the branches meet. Same-line edits in `first-guess` on both sides will give at most a trivial conflict.

## Since then (p17 to p58)

Nothing is committed. Each step is a build of the tree at that point, in the scratch folder. All of it is in the working tree.

| step | what | where |
|---|---|---|
| p17 | tests of one value on different ways are told apart | thread.pass `tests-apart` |
| p18 | registers a call wants are opened together, and values brought back alike | select.pass, emit.pass |
| p19 | a value needed between is not spilled over; opening late | alloc.pass |
| p20, p25, p29 | groups of rounds as long as a cache line; whether streams are far enough apart is asked by group length | vectors.pass, simd.pass |
| p21 | EOR3 where there is one (`arm-sha3`) | native/asm.pass, a64.isa, a64.lower, stogir-c's bridge |
| p22 | what is seldom reached counts for less in what an inlined function costs | inline.pass `seldom-wanted` (**no test yet**) |
| p23, p26 | addresses in the frame made outside a loop; p26 fixes a miscompile of p23 (cir-fuzz seed 315) | schedule.pass, room.pass, alloc.pass, emit.pass |
| p24, p28, p31 | loops that do nothing go, `<=` ones too | loops.pass |
| p27 | the two products of a float sum are kept apart where fusing would make a chain | products.pass, a64.lower `apart(x)` |
| p30 | unrolls again after a frame object became a value | plans.pipeline |
| p32 | NOT of a truth is one `eor` | a64.lower (**its test `turned-about` passes without it too**) |
| p33 | first and last rounds that a test asks for are split off (pathfinder 1.09 to 0.88) | unroll.pass `edges` |
| p34 | dry's objects of 16 bytes or more start at multiples of 16 (1.07 to 1.00); one bit of a shifted number is tested alone | stogir-c cir.loom `placed_align`, speed.rewrite, bits.pass |
| p35 to p41 | variables of 8 and 16 bits are kept in whole registers | bits.pass `whole-shorts`, `read-past` |
| p42 | a way on which what is read next is null is not taken; only where the front end says nothing is at address 0 (`-fno-delete-null-pointer-checks` turns it off) | never.pass, machine.coil, cir.coil, stogir-c |
| p43, p44 | bits from the middle are one `ubfx`; put under others by `orr`, not `bfi` | simplify.rewrite, a64.lower |
| p45, p46 | layout: a jump costs 1.25 branches taken, not 2, and a ring is closed before its cuts are priced (nsieve-bits 1.06 to 1.00) | layout.pass |
| p47 | `d == 1 or d == 3` is one question (perimeter 1.13 to 1.01) | selects.pass `either-of` |
| p48 to p50 | a function that calls itself more than once is done at once more often than not; bits are put under others by `orr` only where the two meet at a join (enc-md5 1.19 back to 1.03) | cfg.pass `find-done`, mach.pass `meets?` |
| p51 | what a loop's last round wrote is not read again after it | plans.pipeline, reload.pass `wrote-in-loop?` |
| p52, p53 | a loop that is come to is taken to have a round, but not where p48 says a function is done (ks 0.96 to 0.89) | layout.pass `goes-round?` |
| p54 | `a[i + c]` in a loop reads from `a + c`, made before it (Packing-flt 1.09 to 0.83; chomp 17% fewer instructions) | loops.pass `bases`, schedule.pass |
| p55 | constants a choice reads are made outside the loop; i32 and u32 of one number are one; `cmn` with a constant times 4096 | room.pass, schedule.pass `one-of-each`, a64.lower, a64.isa |
| p56, p57 | `!x` of what is 0 or 1 is `x ^ 1` | speed.rewrite `other-of-two` |
| p58 | a function that calls itself is a loop to what it calls: that may be as large as what is called in one (Fhourstones) | adapter/machine.coil `goes-round?` |

gnugo's output differs from clang's and that is **not** a miscompile: `*i * 137 % 3833` in its random.c overflows an int,
and we fold the 137 into the division. With `-fwrapv`, or that one file built by clang, the output is the same. The suite's
reference output is for wrapping.

### Things that look like regressions and are not

- **chomp** takes about 570M or about 1800M cycles by chance, with the same instructions. Every build of ours since p0 does that; clang's
  does not, but its own loop moved by 4 bytes does it too. It is the walk of the list in `get_value`, and which it is depends on where
  the loop is and where the program is loaded. The cause is a guess (loads that share an entry in the prefetcher), not shown. Look at
  all runs, not the least.
- **adpcm, netbench-url**: writing a file that is new costs the program up to a quarter more instructions for about a second.
  `tools/suite.py` runs once first and does not count it.
- Stepping pointers by `ldp ..., [x], #64` and not by an `add` is no faster in vector loops (measured by itself, 3.06 against 3.14
  cycles a round, and nothing past the first cache).

### Finding out why something is slower

`tools/topdown.py TAG PROGRAM...` asks the processor (Xcode's CPU Counters, no root needed): how many of clang's cycles more or
fewer go to useful work, to waiting for results (process), to waiting for instructions (deliver), and to mispredicted branches
(discard). Do this first: guessing "mispredictions" was wrong for perimeter, nsieve-bits and huffbench, which all were *deliver*.
One recording at a time, and programs under some 20 ms cannot be counted.

A test for an optimization is worth something only if it fails without it: `tools/variants.py` takes each out of a copy of the tree
and says which tests fail. Two of five did not at first.

## Linux (x86-64, Zen 5) and the last of the Mac, p59 to p106

The goal there is that no benchmark takes 1.10 times clang's cycles or more. The host is `computer.jimmyhmiller.com`, the work in
`~/stogir-parity-bench` (`tree/`, `cc/`, `b/NAME/{cl,us}/prog`, `lbench.py`). Nothing is committed. What was done, by file:

| what | where |
|---|---|
| a record given by its value is copied from where it first was, 16 bytes at a time | copies.pass `given-by-value`, `parameter-in`; select.pass `copy-out` |
| many streams go by one index, of rounds or of bytes; groups are shorter where pairs of reads would fill the registers | vectors.pass `by-index?`, `in-pairs` |
| a vector halfway between two others is made of them, not read | straddles.pass |
| a sum of two addresses only read and written by is folded into each | select.pass `kept-anyway?`, mach.pass `at-each`, x64.lower |
| what is read only to be copied is read where it is wanted | targets/x64/peephole.pass `read-there` |
| a 64-bit counter made a double goes by words if it is asked before the loop that it stays short (trisolv 1.26 to 0.99) | vectors.pass `check-spans` |
| calls of the math library on known numbers are done by MPFR in the compiler (basicmath 1.135 to 1.06) | stogir-c cir.loom `library_operation` |
| a pointer that is one of several objects is in no other (rijndael 1.09 or 2.17 to 1.03) | forward.pass `one-of-others?` |
| how deep the arms of a choice are does not count what both wait for (rawcaudio 1.10 to 0.97) | choices.pass `pick?` |
| masks with the top bit set stay unsigned on x64, so memory is tested by them | schedule.pass `one-of-each` |
| a sum that is only stored keeps its order where a balanced one would want more registers than there are (Shootout/matrix 1.10 to 1.04) | arrivals.pass `no-hurry?` |
| an address shifted by its index is folded into each read and write by it too | select.pass `places`, `scaled-by?` |
| no-ops of up to 15 bytes, so fewer are gone through on the way into a loop (with the last, SimpleMOC 1.10 to 1.08) | x64.isa `no-op`, `longer` |
| on a64 only, a step that several ways into a join bring, and another does not, is made where those meet (anagram on the Mac 1.11 to 1.06; on Zen 5 it cost 6%) | arms.pass `steps-where-met` |
| what a loop that calls keeps in a register for every round is there for what only some rounds read | schedule.pass `kept-in?` |

- **`-O0` crashed** the compiler while `nothing_at_zero` was asked of a unit with no module; it is now asked where there is one.
- **rijndael** took 48M or 98M cycles by which physical pages the file lay in: copies of one binary differ. If a time jumps by 2,
  copy the program a few times and time the copies before looking for a change in the code.
- **miniGMG**'s norms differ from clang's in the last digits. gcc -O2 gives ours, and both change alike with `-fno-builtin-pow`.
- `lbench.py` timings mean nothing while the host is busy: compare the median with `least`.
- **gnugo** plays other moves than clang's: `random.c` overflows an `int` (`*i * 137`). With that product unsigned the outputs are the same.
- FloatMM and himenobmtxpa print other last digits on the Mac: products and sums are fused in other places.
- **yacr2** takes 1.08 or 1.11 times clang's cycles by where the stack starts, which the length of the program's path decides.
  `lstack.py NAME` on the host times both over 16 such places: 1.083 on average.

Final state (p106): 248 programs on the Mac, geomean 0.868, the highest 1.094; 247 on Linux, geomean about 0.866, the highest 1.097.
Larger programs are 0.94 to 1.05 on the Mac and 0.92 to 1.03 on Linux. sqlite3.c compiles in 1.8 s (clang 6.1 s).

## What the work costs to compile (p107, Mac, against `main` at a52ebeb with stogir-c d5ff0b5)

394 files: 2.8% more instructions, 2% more memory. sqlite3.c 5% and 365 MB (main 372), quickjs.c 5% and 219 MB (main 215);
the worst file is miniGMG's solver.c, 22%. Compare with `main`, not with `cc/base`: that is parametric-optimization, which was slower already.

What p107 changed, with no change in how fast programs run (80 changed code; the 20 timed with care are 0.95 to 1.03 of p106, within 1.10 of clang):
- stogir-c's d5ff0b5 (tokens freed after parsing, smaller tree cells) is in the copy. The code it makes is the same.
- `goes-round?` (machine.coil) asks for a direct call of itself, not one through others: in sqlite that inlined far too much.
- `reload.after-loops` looks only at loads of what a deeper loop writes, and uses the blocks as `loops.run` left them.

## What the full checks found before landing (p109)

Benchmarks and small fuzz runs had passed over three wrong answers. Run `tools/check.py` whole, on both machines, before believing a change:
- a64: a compare of a masked value of 8 or 16 bits took the mask with the ones a narrow constant has above its own bits (`narrow`).
- mach.pass: `zeros-above?` trusted such a constant to clear what is above (`none-above?` now; `narrow`, "made up"; stogir-c's 18_atomic_conversions).
- x64: OR and XOR of 8 or 16 bits of memory into a register leave its top half alone, where a 32-bit operation clears it. Eleven of 30,000 fuzz
  programs; those rules now want `width == 64 or clean(a)`. check.py runs seed 715 whatever its count.

Linux, all 247 programs timed on this code: 13 names were timed again with fewer beside them, and the last four alone. Those four are
consumer-lame 1.100, yacr2 1.09, nussinov 1.03 and mvt 1.02. nussinov, mvt, heapsort and jacobi-2d swing by tens of percent when
something else uses memory there, so time them alone.
