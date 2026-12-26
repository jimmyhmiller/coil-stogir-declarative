# Where does each compiler optimization win?

**A research note for Stogir · December 2026**

A compiler can often say when an optimization pays for itself, even when it cannot know how often that situation occurs. The useful result is a map of the winning implementations, the boundaries between them, and the cost of choosing the wrong one.

For Stogir, start with a corpus compiled under [editable rules](APPLICATION_RULES.md). Use the out-of-order simulator to price the emitted code and derive those maps without running the applications or collecting profiles. Then ask which better implementations the compiler could discover for itself. The numerical cost examples here are illustrative.

This note connects three questions. [How do we price an implementation?](#what-kind-of-function-does-the-simulator-give-us) [Which changes could matter to an application?](#which-changes-would-speed-up-an-application) [How can we search for new transformations?](#how-can-stogir-discover-an-optimization)

## Start with the difference

Suppose two versions perform an expensive operation whose cost is unknown. For the same input, their costs in modeled cycles are

$$
C_A(x)=F(x)+12n+8,\qquad C_B(x)=F(x)+4n+32.
$$

Subtracting gives $C_B-C_A=24-8n$. They tie at three iterations. B wins for every larger count. We never needed a numerical estimate of $F$.

This is the first thing to try when a function contains calls, data-dependent exits, or branches. Keep the unknown quantities in the model. Cancel a term only when both variants perform the same work equally often under the same cost assumptions. If B calls the same routine twice and A calls it once, the extra invocation belongs in the difference. If the call arguments or cache context change, its cost may change too.

The central research question is **how much of the difference can we determine from the compiler's knowledge of the transformation?**

## What kind of function does the simulator give us?

There are two distinct mappings.

1. **Machine events to cost.** Time blocks and repeated loop paths with the simulator. Retain a coefficient for each priced event. Count call boundary overhead separately from the callee's own work.
2. **Source work to machine events.** Map an input size, branch outcome, loop bound, or aliasing condition to the events each version performs. This mapping changes when the compiler unrolls, vectorizes, inlines, or eliminates code.

For a particular version $i$, one useful model is

$$
C_i(x)=a_i+\sum_b c_{ib}v_{ib}(x)+\sum_l t_{il}r_{il}(x)
       +\sum_j h_{ij}k_{ij}(x)+\sum_j d_{ij}m_{ij}(x).
$$

| Variable | Meaning per invocation |
|---|---|
| $a$ | Fixed work, if accounted for separately |
| $v$ | Block visits outside paths already charged as repeated loops |
| $r$ | Repetitions of each priced loop path |
| $k$ | Calls charged the boundary overhead $h$ |
| $m$ | Mispredictions charged the penalty $d$ |

For fixed coefficients this is affine in the event counts, apart from numerical rounding. The timing engine that produced the coefficients can be nonlinear. Pipeline overlap, memory dependencies and different paths through a loop can change the coefficients. A complete-path timing can check whether the sum of separately timed pieces is a good approximation.

The model need not be linear in the original inputs. Nested loops can introduce products. If a branch executes $n$ times and misses at rate $m$, the expected miss count is $nm$. A vectorized loop introduces integer quotients and remainders.

**Keep branch frequency and misprediction rate separate.** For a branch whose arms cost 4 and 20 cycles, with probability $p$ of the expensive arm and a 15-cycle miss penalty, the expected cost is $4+16p+15m$. Knowing how often an arm runs does not determine how predictable the sequence is.

A reusable simulator result should expose the coefficients, their units, the mapping to blocks and loop paths, and the default weights used by an ordinary inspection. Re-evaluating those defaults should reproduce the existing component totals. Recovering a formula in source arguments is a separate analysis.

## A graph with more than one crossover

Consider a scalar loop and a vector loop that processes groups of 16 and finishes the remaining items one at a time.

$$
C_s(n)=4+0.8n,\qquad
C_v(n)=12+3\lfloor n/16\rfloor+1.2(n\bmod16).
$$

| Items | Scalar cycles | Vector cycles | Winner |
|---:|---:|---:|---|
| 8 | 10.4 | 21.6 | Scalar |
| 16 | 16.8 | 15.0 | Vector |
| 20 | 20.0 | 19.8 | Vector |
| 21 | 20.8 | 21.0 | Scalar |
| 24 | 23.2 | 24.6 | Scalar |
| 31 | 28.8 | 33.0 | Scalar |
| 32 | 29.6 | 18.0 | Vector |
| 48 | 42.4 | 21.0 | Vector |

Write $n=16q+r$, where $q$ is a nonnegative integer and $0\le r<16$. Then

$$
C_v-C_s=8-9.8q+0.4r.
$$

For $q=0$ the difference is positive. For $q=1$ it is negative exactly when $r\le4$. For $q\ge2$ even the largest remainder cannot make it positive. That proves the entire winner map for this model.

~~~text
Input n      0 ───────── 15   16 ── 20   21 ───── 31   32 ──────────▶
Winner          scalar         vector       scalar          vector
~~~

A search for the first profitable input would miss the reversal at 21. A search for a single threshold beyond which vectorization always wins would return 32. Those are different questions.

For several fixed widths, split by remainder modulo their least common multiple and solve within each class. This works when the remaining expressions are affine on each class. It can get expensive as the common period grows. More general integer-set counting techniques apply to structured loop nests.

## The geometry of choosing code

Let $D$ be the allowed workload domain. At each point the best modeled cost among the compiled candidates is the **lower envelope**

$$
C^*(x)=\min_i C_i(x).
$$

Version $i$ wins wherever all inequalities $C_i(x)\le C_j(x)$ hold. With affine costs and a convex polyhedral domain, this is an intersection of half-spaces. Linear programming can determine whether the region is empty. For piecewise-affine costs, solve on the common pieces. Integer counts may require integer feasibility checks.

For a two-dimensional plot, put source item count on one axis and the number of expensive-arm visits on the other. The constraint $0\le k\le n$ gives a triangular domain. Coloring each feasible point by its cheapest version shows the decision boundaries. Using the number of visits $k$ instead of the frequency $p=k/n$ can preserve linearity and avoids dividing by zero.

Three questions are especially useful.

- **Where does the winner change?** Look for ties on the lower envelope, changes in guards, quotient boundaries, and neighboring integer inputs. A crossing between two losing versions is irrelevant to dispatch.
- **Can a candidate be eliminated?** If the maximum of $C_A-C_B$ over the domain is at most zero, A is never more expensive than B. Consider code size and other objectives before discarding B.
- **Which uncertainty matters?** For $C=20+n(3+8p+15m)$, the sensitivities to $p$ and $m$ are $8n$ and $15n$. For optimization, differentiate the cost *difference* and multiply by a plausible range of variation. Large shared costs may have no influence on the decision.

The domain matters as much as the equations. At a fork, outgoing counts must sum to incoming visits. At a join, incoming counts add. Loop bounds, correlations between predicates, and unreachable paths add constraints. Flow conservation alone can admit impossible executions. A witness from a relaxed domain is a case to investigate.

## Choosing a default without a profile

The lower envelope is an oracle that gets to see the workload. A static compiler usually cannot. One way to choose a single version is to minimize worst-case relative regret over a declared domain with positive costs.

$$
R_i=\max_{x\in D}\left(\frac{C_i(x)}{C^*(x)}-1\right).
$$

For a proposed tolerance $\rho$, test whether $C_i(x)\le(1+\rho)C_j(x)$ for every candidate $j$ and every feasible $x$. For affine costs on a bounded polytope, each violation test is a linear optimization problem. Binary search on $\rho$ gives the smallest achievable tolerance to a chosen precision.

Use absolute regret when costs can be zero. Report sensitivity to domain bounds. A finite sweep establishes a result only at the sampled points. An exact regional result still concerns the simulator model, with no guarantee of a corresponding hardware speedup.

If runtime dispatch is allowed, charge for the guard, prediction errors, and extra code. A dispatch test can inspect a known length. It usually cannot inspect a future branch frequency. For a purely static policy, restrict predicates to facts available at the compiler decision point.

## A first Stogir experiment

This experiment holds the available transformations fixed. It measures how much better the compiler could do by choosing among them. The [discovery experiment](#how-can-stogir-discover-an-optimization) expands the set of transformations itself.

1. **Compile four policies.** Use ordinary optimization, no unrolling, no vectorization, and both disabled. Retain the original rule facts, emitted bodies, relocations, and transformation metadata. Share timing results for genuinely equivalent bodies under the same target assumptions.
2. **Account for every changed function.** For known control flow, time the complete path including setup, guards, remainders, and exits. For unresolved control flow, keep visit counts and unknown costs explicit. Report which comparisons are decided, conditional, or still unresolved. Never assign a missing cost a value of zero.
3. **Align the work.** For a 16-wide loop followed by a 4-wide loop and a scalar tail, allocate $\lfloor n/16\rfloor$, $\lfloor(n\bmod16)/4\rfloor$, and $n\bmod4$ iterations respectively when the fast path is taken. Check that their weighted sum is $n$. If an alias guard fails, charge the scalar path for all $n$ items.
4. **Find boundaries and counterexamples.** Compute which candidates can win, their largest regressions, and the inputs that cause them. Test both sides of every inferred boundary. Distinguish an analytical bound from a sampled estimate.
5. **Learn a small editable rule.** Start with thresholds on `function.blocks` and `function.values`. Search all trees up to depth two, including splits that become useful only in combination. Score each leaf by the cost of its selected action across its rows. Compare the best uniform choice, the best choice per function, the best choice per distinct fact vector, and the best small tree.
6. **Validate the combined policy.** Compile the generated rules together. Reprice actual changed callers and callees when compilation decisions interact. Freeze the rule before evaluating entire held-out projects. Report text size, coverage, the worst project and the largest individual regressions.

Equal project weights followed by equal function weights within a project are a reasonable starting convention. They measure corpus-wide code quality. For whole-program execution time, function invocation counts are additional unknowns. Charge callee work exactly once. In particular, inlining can move work from a callee into its caller.

## What to build into a performance explorer

Start with a difference plot. Put the workload parameter on the horizontal axis and candidate cost minus incumbent cost on the vertical axis. Mark zero, ties, guard boundaries and the worst regression. Show integer points around discontinuities.

Add a two-parameter winner map, a regret plot for each static choice, and a view of the terms that survive subtraction. Selecting a region should reveal the assumptions, emitted code, and the compiler facts that could distinguish it. Highlight situations where the oracle sees a profitable distinction that the rule language cannot express.

## Prior art and reading order

### 1. Finding optimality regions

[Parametric Query Optimization for Linear and Piecewise Linear Cost Functions (VLDB 2002)](https://www.cse.iitb.ac.in/~sudarsha/Pubs-dir/PQO-VLDB2002.pdf) is the closest mathematical analogue. Database optimizers compare alternative query plans over unknown cardinalities and selectivities. The paper develops methods for computing the plans that can be optimal and their regions of optimality. Substitute compiled variants for plans and workload parameters for selectivities.

### 2. Comparing implementations directly

[Relational Cost Analysis (POPL 2017)](https://www.cs.cmu.edu/~janh/papers/CicekBGGH17.pdf) develops a formal approach to bounding differences between related computations. The transferable idea is to exploit shared work directly. Its formal guarantees depend on its own cost semantics.

### 3. Recovering costs as functions of program inputs

[Parametric Timing Analysis (2001)](https://www.cs.fsu.edu/~whalley/papers/lctes01.pdf), [Generalizing Parametric Timing Analysis (2007)](https://arcb.csc.ncsu.edu/~mueller/ftp/pub/mueller/papers/lctes07-2.pdf), and [Context-sensitive Parametric WCET Analysis (2015)](https://drops.dagstuhl.de/storage/01oasics/oasics-vol047_wcet2015/OASIcs.WCET.2015.55/OASIcs.WCET.2015.55.pdf) trace the development of parameterized worst-case execution time analysis. The last paper addresses execution-history effects.

[Parametric WCET as a Function of Procedure Arguments (2024)](https://doi.org/10.1016/j.sysarc.2024.103086) derives formulas from binary code that relate control flow to procedure arguments. This is particularly relevant to the gap between a model in block visits and a model in user-visible inputs. A worst-case bound answers a different question from an expected or typical cost.

### 4. Pricing the machine-level components

[LLVM MCA](https://llvm.org/docs/CommandGuide/llvm-mca.html) and [Facile](https://arxiv.org/abs/2310.13212) provide reference points for static throughput and resource analysis. [HayStack](https://arxiv.org/abs/2001.01653) uses symbolic counting to analyze cache misses for structured programs under a fully associative LRU cache model. Its cache assumptions matter when transferring the technique to a hardware target.

### 5. Making compiler decisions

[GCC's loop vectorizer](https://gnu.googlesource.com/gcc/+/trunk/gcc/tree-vect-loop.cc) already computes profitability thresholds. Search for `vect_estimate_min_profitable_iters`. This is a practical example of calculating when setup costs are recovered.

[Finding Representative Sets of Optimizations for Adaptive Multiversioning](https://arxiv.org/abs/1407.4075) studies how to retain a small set of implementations and use decision trees or induced rules to select among them. It uses empirical performance data. The Stogir research question is how much of that decision quality can be recovered from static cost functions alone.

## Which changes would speed up an application?

The simulator estimates what a compiler rule could save locally. A profile tells us where the workload spends time. A dependency graph or a causal experiment helps establish how much of the local saving reaches the user.

These are three ways to use the same cost functions. The first experiment above stays entirely profile-free.

| Mode | Evidence | Question |
|---|---|---|
| Static | Simulated costs and feasible workload regions | Which rules win across inputs? |
| Profile-informed | Costs plus observed counts, sizes and branch outcomes | Which changes would save the most work on this workload? |
| Causal | Costs plus controlled performance experiments | Which changes would improve a chosen latency or throughput metric? |

### Rank opportunities in a serial program

Let $w_f$ be the fraction of **elapsed time** spent exclusively in function $f$. Let $s_f$ be the fractional reduction in that function's execution time. If all other work stays the same, the fraction of application time saved is $w_f s_f$. The speedup factor is $1/(1-w_f s_f)$.

These fictional numbers illustrate how the ranking can change.

| Function | Exclusive time share | Local time reduction | Application time saved |
|---|---:|---:|---:|
| sqlite3VdbeExec | 42% | 12% | 5.04% |
| sqlite3BtreeMoveto | 18% | 22% | 3.96% |
| sqlite3Strlen30 | 2% | 65% | 1.30% |
| sqlite3Malloc | 9% | 3% | 0.27% |

The first change would save 5.04% of elapsed time, equivalent to about a 1.053× speedup. An on-CPU sample share alone can overstate the elapsed-time share when the application waits for I/O.

For an input-dependent rule, evaluate both cost functions over the **same observed distribution**. If a loop usually processes 15 or 17 items, evaluating at the mean of 16 can hide nearly all of the scalar cleanup. Preserve correlations between input size, control flow and calling context. Sum predicted cycles before taking the ratio. A branch-count profile alone may lack these observations.

### A concurrent program has moving bottlenecks

Suppose two tasks start together and both must finish before C can start.

~~~text
          ┌── A (100 ms) ──┐
Start ────┤                ├── C (40 ms) ── End
          └── B  (60 ms) ──┘
~~~

The elapsed time is $\max(100,60)+40=140$ ms. The tasks perform 200 ms of total work. B has 40 ms of slack, meaning it could take 40 ms longer without delaying completion.

| Hypothetical change | Elapsed time | Time saved |
|---|---:|---:|
| Eliminate B's cost | 140 ms | 0 ms |
| Halve A's cost | 100 ms | 40 ms |
| Eliminate A's cost | 100 ms | 40 ms |
| Halve C's cost | 120 ms | 20 ms |
| Halve both A and B | 90 ms | 50 ms |

If $s$ is the fraction of A's time removed, the response curve is

$$
T(s)=\max(100(1-s),60)+40.
$$

The critical point is $s=0.4$. Every millisecond saved on A reaches the user until A takes 60 ms. Beyond that point B determines when C can start. Improving B alone initially saves nothing, yet improving B alongside A adds 10 ms to the joint saving. This is why independently estimated benefits cannot generally be added.

For a fixed acyclic dependency graph, let $c_v(x)$ be the duration of task $v$ and $F_v(x)$ its earliest finish time. With enough workers and all relevant dependencies represented,

$$
F_v(x)=c_v(x)+\max_{u\in\mathrm{pred}(v)}F_u(x),
$$

where a source task starts at zero. This is **max-plus algebra**. Sequential work adds, and a join waits for the latest predecessor. The longest path gives the span. [OpenCilk's Cilkscale](https://www.opencilk.org/doc/reference/cilkscale/) describes work and span and their relationship to parallelism.

With affine task costs, the completion time is the **upper envelope** of path costs. Each path switch is a potential bottleneck change. The compiler then seeks the **lower envelope** across implementations. A graph view could mark both kinds of boundary. At a particular input, a forward pass computes finish times and a backward pass computes slack without enumerating every path.

### Which dependencies can we model?

| Dependency | Useful evidence | Main uncertainty |
|---|---|---|
| Register and loop-carried dependencies | Instruction dependencies, issue resources and repeated-path timing | Overlap changes across paths and iterations |
| Memory dependence | Alias proofs, vectorization guards and address relationships | Unknown overlap, cache state and memory latency |
| Forks, joins and producer-consumer edges | Task identities and synchronization events | Missing edges and changing task granularity |
| Locks and shared queues | Ownership, wait intervals and queue occupancy | A speedup can change acquisition order or backpressure |
| Finite cores and shared caches | Scheduling traces, cache and bandwidth measurements | Rescheduling, coherence traffic and interference |

With finite resources, the span is a lower bound on elapsed time. A trace can add resource-order edges to explain an observed schedule. Replaying those edges after a transformation assumes the same ordering remains valid. Avoid double-counting a blocked interval as both task work and time spent waiting for its predecessor. A long-running pipeline also needs a throughput model or direct progress measurements. One request's critical path alone cannot predict sustained throughput.

### Connect compiler decisions to causal profiling

[Coz, *Finding Code that Counts with Causal Profiling* (SOSP 2015)](https://arxiv.org/abs/1608.03676) estimates how accelerating a code region would affect a running program. It creates virtual speedups by selectively delaying other threads and measures progress at designated points. A completed transaction can define throughput. Paired start and finish points can define latency.

Let $S_f(r,x)$ be the local fractional time reduction predicted for rule $r$ in region $f$ on workload $x$. Let $P_f(s)$ be the measured response of an application metric to a virtual reduction $s$ in that region. A first estimate of the application's response is

$$
\widehat{\mathrm{benefit}}_f(r,x)=P_f\!\left(S_f(r,x)\right).
$$

Match the code region, workload and units before composing these functions. A 2× local speedup corresponds to a 50% time reduction. A rule that only accelerates large inputs may behave differently from a uniform virtual speedup. A real transformation can also change memory traffic, synchronization or code layout. The response curve is experimentally grounded evidence for prioritization, with uncertainty that should travel with the prediction.

### Test whether the ranking works

1. Pick a specific objective, such as transaction throughput or request latency, and record workload and worker count.
2. Estimate achievable local improvements from the compiled variants. Keep the input regions where each change wins or loses.
3. For the optional profile-informed experiment, estimate the workload's time in those regions. For parallel workloads, identify the relevant task dependencies and slack.
4. For the optional causal experiment, measure response curves for promising regions. Report the range tested and uncertainty across repetitions. Flag predictions outside the measured range.
5. Compile the leading changes individually and together. On independent runs, compare predicted and observed changes in the chosen metric. Track ranking accuracy, prediction error and cases where the sign was wrong.

The useful report would pair each candidate rule with its predicted local saving, expected application impact, uncertainty, and the next bottleneck. The strongest test is whether following that ranking finds better improvements within a fixed compilation and measurement budget.

## How can Stogir discover an optimization?

The lower envelope only includes implementations we gave the simulator. What if every one of them does the same expensive work? The next experiment should **search for equivalent ways to perform the work, then learn when to choose each one**. The entire search should run as a local program under a fixed compute budget, with no language model in the loop.

### What the first search taught us

The `rule-search` prototype at `695f3b8` exported reusable simulator cost terms, priced distinct compiled bodies and fitted small policies offline. The M2 model experiment covered 18 training projects and three held-out projects. It tried ten settings involving unrolling, vectorization, selection budgets and branch miss penalties.

Even an oracle choosing independently for each of the 3,512 training rows could lower the conservative score by only **0.096%**. Each project had equal weight, shared evenly among its rows, and each row used its worst modeled log cost ratio across scenarios. This bounds the gain from choosing among those ten columns on that table. It says little about the time an application spends in one hot loop. A more elaborate genetic search over those same choices would face the same bound.

Consider the midpoint in XSBench's binary search.

~~~c
mid = min + floor((max - min) / 2.0);
~~~

None of those policy actions could introduce a new identity between floating-point rounding and integer shifts. The [rewrite that landed in Stogir](backend/halves.pass#L219) was written by hand. It gives us a known answer for testing discovery.

There are three separate questions to answer for each opportunity.

| Question | Search output | How to check it |
|---|---|---|
| What other computation gives the same result? | A replacement and its required assumptions | Verify the transformation under the IR semantics |
| Where does it pay? | A cost difference over the same source work, including code size and uncertainty | Find winning regions and reprice complete emitted variants |
| Can the compiler choose it here? | A default, a predicate on available facts or a guarded alternative | Compile the policy and measure the gap to the oracle |

Changing the search algorithm alone cannot add a missing operator or make a future input observable. Spend the search budget where the gap arises.

### Choose regions by potential application impact

Start with the current policy and collect typed IR before the decisions of interest. Map emitted instructions back to candidate expressions, loops and call sites. Keep the original implementation available throughout. Group repeated shapes across the corpus so one synthesis result can serve many sites. Retain the context of each occurrence for proof and pricing.

For an independently replaceable region $r$, estimate the saving of variant $v$ over scenarios $x$ as

$$
G(r,v)=\sum_x w_{r,x}\big(C_{r,0}(x)-C_{r,v}(x)\big).
$$

Here $w_{r,x}$ counts invocations in a workload and the costs are cycles per invocation. A loss contributes negatively. Divide the sum by the baseline workload cycles to express the estimated share saved. Reprice overlapping edits together. For concurrency, use the [dependency or causal model](#a-concurrent-program-has-moving-bottlenecks) to translate work into elapsed time.

Before alternatives exist, rank regions by the work that could disappear. Even removing an entire region that accounts for 0.1% of serial time saves at most 0.1% if everything else is unchanged. Look for repeated dispatch, redundant conversions, loop-carried dependencies and expensive calls. Use the simulator's [bottleneck estimates](sim/ooo.pass) to prioritize which kind of transformation to try. Reserve some budget for regions whose costs are uncertain.

A profile can supply weights. Without one, retain feasible ranges for counts and evaluate several declared scenarios. Report robust wins, conditional wins and unresolved costs separately. Record the assumptions behind a guessed hot path. An assumption can direct the search but cannot justify a rewrite.

### Discover local rewrites with an e-graph

An **e-graph** stores equivalent expressions together in an *e-class*. Its nodes refer to child classes, so one parent can stand for many combinations of implementations. If two children become provably equal, their uses in the same pure operation can share a class too. [Equality saturation](https://arxiv.org/abs/2004.03082) applies known equalities without immediately discarding either side. Stop at saturation or an explicit resource limit.

For example, with wrapping 32-bit arithmetic, `x * 8`, `x << 3` and `(x << 2) + (x << 2)` can share one class. This allows a later optimization to use a form an earlier greedy choice would have discarded. The e-graph still needs a source of new equalities.

Use [Souper](https://arxiv.org/abs/1711.04422) as a model for extracting real compiler expressions and [Ruler](https://arxiv.org/abs/2108.10436) for inferring rewrites by enumerating terms and eliminating redundant equalities.

1. Extract a pure expression with typed input values, target widths, path assumptions and an explicit result. Keep the original expression even if it exceeds the enumeration bound.
2. Enumerate well-typed replacements in order of increasing cost or size. Start with inputs, small constants and constants from the region. Build larger terms from previously seen classes. Canonicalize commutative operands and skip expressions already equal under known rules.
3. Evaluate terms on shared input vectors including boundary values. Matching outputs nominate pairs for proof. Feed every counterexample back into the vectors to split other false matches.
4. Ask a verifier whether a legal input can distinguish the results. Model finite widths, shifts, rounding, exceptional values, overflow and any observable effects. Preserve a counterexample on failure. Treat a timeout or unsupported operation as unresolved.
5. Merge proven equalities within the context where they hold. Keep conditional facts scoped to their guards. A one-way refinement can authorize a directed replacement without authorizing an e-class merge.
6. Abstract constants or weaken preconditions and prove each generalization again. Save the verified rule, assumptions, proof evidence and regression cases for reuse.

Start with pure regions. Loads, stores, calls and traps require explicit ordering and effect reasoning before alternatives can cross them. [Efficient Extraction for Effectful E-Graphs](https://arxiv.org/abs/2609.31887) and [eggcc](https://github.com/egraphs-good/eggcc) give a concrete reference for that extension.

### A blind test using the integer shift

Disable the handwritten rewrite and clear any learned copy from the starting rule set and caches. Give the search the whole XSBench IR, a general typed operator vocabulary and a fixed budget. Withhold the function name, target pattern and expected replacement from the search procedure. Use them only in the evaluator.

The [CIR rounding operation](cir/cir.ops#L115) with mode 2 becomes [`ROUND-DOWN`](adapter/machine.coil#L1999). An [existing simplification](backend/simplify.rewrite#L125) turns division by 2.0 into multiplication by 0.5. Let $a$ be the lower index and $x$ the signed 32-bit difference between indices. The search can enumerate an integer replacement for the entire result.

~~~text
original     FTOSI(FADD(SITOF(a), ROUND-DOWN(FMUL(SITOF(x), 0.5))))
candidate    ADD(a, SAR(x, 1))
~~~

Setting $a=0$ illustrates how a few observations narrow the choices.

| Expression | −5 | −3 | −1 | 0 | 1 | 3 | 5 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `FTOSI(ROUND-DOWN(FMUL(SITOF(x), 0.5)))` | −3 | −2 | −1 | 0 | 0 | 1 | 2 |
| `SAR(x, 1)` | −3 | −2 | −1 | 0 | 0 | 1 | 2 |
| `SDIV(x, 2)` | −2 | −1 | 0 | 0 | 0 | 1 | 2 |

Negative odd inputs immediately reject truncating division. The proof for the shift uses exact representation of signed 32-bit integers in binary64, exact scaling by $2^{-k}$ for $1\le k\le31$, and arithmetic right shift rounding toward negative infinity. The result fits in signed 32 bits. This reasoning assumes that floating-point status changes are unobservable.

XSBench adds the integer base **before** conversion back to an integer. To replace the whole expression with integer addition, establish that the sum fits or use the [conversion's explicit range contract](backend/nodes.ir#L254). Without that guarantee a saturating conversion can disagree with a wrapping add. The [regression tests](tests/optimized.coil#L937) exercise this distinction.

Score region selection, discovery, proof and extraction separately. Did the search reach the midpoint, propose and verify the shift, and finally emit the integer subtraction, shift and addition? Check the reference output independently. Recovering one known optimization tests the machinery. A fresh held-out discovery is the stronger test.

### Search across control flow with supercompilation

Local superoptimization searches for a cheaper expression. Supercompilation can change which operations execute at all. Consider a scanner whose state determines how to handle the next byte. Its input bytes are unknown, but the scanner starts in state A.

~~~text
Original loop                          Specialized loop entries

while bytes remain                     A: if empty, finish
    b = read one byte                     b = read one byte
    switch state                          if starts_field(b), go to B
        A: if starts_field(b)             go to A
               state = B
        B: emit(b)                     B: if empty, finish
           if ends_field(b)               b = read one byte
               state = A                  emit(b)
                                          if ends_field(b), go to A
                                          go to B
~~~

The specialized code encodes the state in the program counter. Each iteration still reads exactly one byte and emits in the same order. No assumption about the byte sequence was required. If the final state is observable, each exit must return the corresponding state.

A supercompiler builds a graph of configurations. Each records the program point, symbolic values, path conditions and relevant memory state.

- **Drive** by symbolically executing a step. At entry A the switch has one possible destination. The unknown byte test still has two.
- **Fold** when execution returns to a configuration already handled, up to a valid mapping of live values. The next unread position becomes a loop parameter.
- **Generalize** when keeping every distinction would keep creating configurations. For example, forget the exact byte offset or share one generic loop for rare states. Bound unfolding and code growth, and keep a correct unspecialized continuation.

[Multi-result supercompilation](https://arxiv.org/abs/2008.04669) keeps alternative decisions in a shared graph. We could keep the original switch, specialize just A, or specialize both states. The configuration graph tracks control and context. An e-graph can share equivalent computations **inside** a configuration. Two expressions proved equal on the A path may disagree on the B path.

Suppose the same input consumes $n$ bytes and changes state $t$ times, with $0\le t\le n$. Imagine these modeled costs after canceling common work.

| Implementation | Cycles |
|---|---:|
| Original switch | $14n+3t$ |
| Specialize A | $24+8n+9t$ |
| Specialize both | $48+5n+20t$ |

At $n=64$, specializing both wins for $t=0\ldots15$. Specializing A wins for $16\ldots59$, ties the switch at 60 and loses beyond that. The cheapest structure depends on the workload. A real scanner may also need time spent in each state and separate misprediction counts. A compiler cannot dispatch on the future number of transitions unless it has a way to know it.

### Use the simulator during extraction

Extraction chooses a concrete program from the alternatives. A local estimate such as the cost of an add plus the costs of its operands helps narrow the search. It can count a shared value twice and miss a longer dependency chain, instruction fusion or a spill. An expression that looks expensive alone may be nearly free when its result is already live.

Keep a bounded, diverse set of candidates across estimated latency, resource demand, code size and workload scenarios. Lower them in the surrounding region through instruction selection, register allocation and scheduling. Simulate the emitted code, including setup, guards and exits. Use those results to guide the next expansion. Apply [dominance tests](#the-geometry-of-choosing-code) to complete alternatives with comparable effects, context and costs. Trimming a partial search by a heuristic can lose the eventual winner.

~~~text
compile the corpus under the incumbent policy and save IR and baseline costs
while the search has budget and untried choices
    choose a region by potential impact and uncertainty
    enumerate small terms or expand one control-flow configuration
    reject candidates with counterexamples and verify the survivors
    record proven alternatives with their conditions
    extract promising variants, keeping the incumbent as a fallback
    lower and simulate each distinct variant in context
    update cost functions, winning regions and the search queue
fit a policy from the verified alternatives and available facts
compile the combined policy and reprice changed code
freeze the policy before evaluating held-out projects
~~~

Use increasing-size enumeration for small terms. For larger configurations, try beam search first. Keep a fixed number of promising partial choices plus room for unexplored structures. A seeded evolutionary search can also mutate specialization decisions or combine compatible proven alternatives. Compare strategies under the same budgets for verification, lowering, simulation and elapsed time. Count distinct useful results and estimated application savings.

Cache proofs by typed expression, assumptions and semantics version. Cache timing terms by emitted code, relocations, relevant layout and context, target and simulator version. New workload weights can reuse terms when the event prices and source mapping still apply. Save counterexamples, budgets, seeds, search decisions and unresolved cases so the next local run can resume and explain its choices.

### Turn discoveries into editable decisions

A proof says where a transformation is legal. The cost model says where it is worthwhile. The policy can only use information available when it acts.

| Observed gap | Next experiment |
|---|---|
| Even the best variant per region saves little | Generate different computations or enlarge the region |
| The oracle wins but identical compiler facts demand different choices | Find an observable fact, price a runtime guard or use a robust default |
| The facts distinguish the winners but a small rule misses them | Try richer predicates and measure their held-out benefit |
| A rule scores well offline but loses in the combined build | Reprice interactions, including inlining, layout and register pressure |
| Hardware reverses a simulated win | Check workload assumptions, instruction modeling and the measured bottleneck |

Emit an [editable policy](APPLICATION_RULES.md#language-reference) when its actions already exist. A new typed identity such as the shift requires a backend rewrite or a verified mechanism for loading one. Store that discovery with its proof conditions and tests. Once the compiler supports the action, the rule language can govern its use.

### What to build and how to judge it

1. **Recover the hidden shift.** Start with pure integer and binary64 expressions, a bounded enumerator, an e-graph and a verifier. Log which step failed if the blind test misses the known result.
2. **Find a new win.** Search a training corpus with no program execution in the inner loop. Rank by potential application cycles saved and worst regression. Freeze the discovered rules before opening held-out projects. Run finalists on hardware with correctness checks, code size, build time and repeated paired measurements. Keep simulated predictions separate from measured results.
3. **Test structural gains.** Add bounded multi-result supercompilation for a loop with repeated dispatch. Compare the best local rewrite with the best specialized control flow under the same code-size and search budgets. Check effects and fallback paths.
4. **Measure reuse.** Repeat on fresh projects with and without the accumulated verified rules. Record time to the first useful discovery, solver calls, distinct bodies simulated and savings on unseen code. A successful search should leave the next run less work to do.

## What is worth investigating

The individual ingredients have substantial prior art. This review establishes no novelty claim. The interesting experiment is to connect automatic discovery, verification, machine-level timing, source-level work mappings and compact compiler rules in one reproducible search.

For each discovery, publish the original and replacement computations, the proof conditions, **where the winner changes, which decisions are robust and which missing compiler fact would most improve the policy**. Report how much of the predicted application saving survives deployment under a fixed search budget.
