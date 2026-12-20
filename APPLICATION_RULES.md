# Project optimization rules

## Goal

A project can change optimization decisions when invoking an installed compiler. A profile supplies optional evidence. Standard PGO uses the same language, actions and legality checks as a project policy. Neither policy code nor profile readers belong in the optimized application.

## Using rules in a build

The native optimizing compiler loads policies at **compile time**. An edit to a file changes the next invocation of the installed compiler. Application startup, deployment and normal execution need no policy engine. With no rule or profile flag, the normal optimization settings apply. Native code generation supports `-O2`, `-O3`, `-Os` and `-Oz` on macOS arm64 and Linux x86-64 or AArch64. The first frontend is stogir-c. Its native profile format is separate from LLVM profiles.

### Start without a profile

Save this as `index.rules` for a SQLite amalgamation that frequently compares integer and binary text keys.

```text
rule index-comparators match indirect-call
  when caller.name == "sqlite3BtreeIndexMoveto"
  => promote("vdbeRecordCompareInt", "vdbeRecordCompareString")

rule consider-direct-arms match call
  when caller.name == "sqlite3BtreeIndexMoveto" and default < 180 and
       (callee.name == "vdbeRecordCompareInt" or callee.name == "vdbeRecordCompareString")
  => inline-budget(180)
```

```sh
stogir-cc -O2 -frules=index.rules -fexplain-rules -c sqlite3.c -o sqlite3.o
```

SQLite still chooses its comparator. For a compatible call the emitted code tests the chosen function pointer. A match calls the known local function and gives the inliner a chance to see it. Any other address takes the original indirect call with the original operands. Custom collations and unusual keys retain their normal implementation. An unrelated call with an incompatible signature is rejected at compilation. Changing these preferences can affect code size, branch behavior and speed.

[The complete SQLite example](policies/sqlite-index.rules) also handles page parsers and short binary comparisons and defers to observed sites when used with a profile. [A smaller example](policies/example.rules) adjusts budgets for small loop helpers and enables dynamic-length copies without naming application functions.

### Train and use the standard policy

```sh
stogir-cc -O2 -fprofile-generate -pthread main.c worker.c -o train
STOGIR_PROFILE_FILE=read.prof ./train read
STOGIR_PROFILE_FILE=write.prof ./train write
stogir-cc -O2 -fprofile-use=read.prof -fprofile-use=write.prof \
  -fexplain-rules -pthread main.c worker.c -o app 2>decisions.log
```

Use the same headers, defines, target and optimization level for both compilations. In a separate build, pass `-fprofile-generate` at both compile and link time. Link the training executable with stogir-cc so it can include `runtime/profile.c` and pthread support. Other uninstrumented objects may participate. Rebuild each instrumented object for the final program.

- Both flags accept `=PATH` and default to `default.stogirprof`. Output selection checks a nonempty `STOGIR_PROFILE_FILE`, the explicit link path, then the path embedded in each unit. Conflicting unit paths require a common destination. Relative names use the process startup directory.
- Training uses thread-local counters. A normal exit merges them and atomically replaces one output file. Use different paths for separate processes and repeat `-fprofile-use` to sum their counts. Reusing one path overwrites it. A forked child writes no inherited profile. An exec starts a new recording. Abnormal exit and `_Exit` cannot publish final counters.
- Use executable training on hosted targets. The runtime allocates memory, uses pthreads and registers an exit handler. Do not use it in async-signal handlers, a replacement allocator or a shared library. The ordinary optimized application needs none of this runtime.
- A stale or missing translation unit, truncated profile, invalid site or counter overflow stops compilation. Recollect after source or target changes. A linked unit that never ran is valid and has no observed sites.
- Generated dependency files include user rule files, transitive imports and profiles. Include these contents, flags and the compiler binary in external build cache keys. A training link additionally depends on the runtime source.

### View, replace or extend PGO

```sh
stogir-cc -fprint-rules > local.rules
stogir-cc -O2 -fprofile-use=read.prof -fno-standard-pgo -frules=local.rules \
  -c worker.c -o worker.o
```

`-fprint-rules` emits the exact embedded [standard PGO source](policies/standard-pgo.rules). `-fprofile-use` normally loads it before any project files. To keep most of that policy, pass a file containing only the changes, with `-fprofile-use` and `-frules`. For example, a project that prioritizes code size could use the following.

```text
disable very-hot-inline
disable two-targets
override hot-inline match call
  when profile.calls >= 50000 and callee.size <= 100 and default < 80
  => inline-budget(80)
```

The shipped rules use call counts for hot inlining and short library operations, coverage for one or two direct targets, and branch counts for edge weights. Thresholds are editable choices. The backend does not infer a hardware branch miss rate from an edge frequency. `-fno-standard-pgo` leaves the observations available to project rules. Explicit `import standard-pgo` also works without observations, in which case its measured conditions cannot match.

## Language reference

`rule NAME match KIND [when CONDITION] => ACTION(ARGUMENTS)` declares a named request. Whitespace and `#` line comments separate tokens. Names may contain dots and hyphens, so put spaces around subtraction. Strings use double quotes with no escapes. Expressions support decimal natural numbers, booleans, strings, parentheses, `not`, `*`, `+`, `-`, `==`, `!=`, numeric comparisons, `and` and `or` in decreasing precedence, with addition and subtraction at one level and all comparisons at one level. Arithmetic saturates at 0 and 2⁶³−1. A missing measurement is unknown. Even `not (profile.calls > 0)` is unknown without evidence. Use `not profile.available` to select unseen sites. A definite true operand still settles `or`, and a definite false operand settles `and`.

Files passed via repeated `-frules=FILE` are evaluated in argument order. `import "file.rules"` resolves relative to the importing file. `import O2`, `import O3`, `import Os` and `import standard-pgo` use embedded sources, available via `-fprint-rules=NAME`. O-level bundles tune the exposed decisions only. Use the compiler optimization flag to select the full pipeline. Imports run once. Cycles and duplicate declarations are errors. `override NAME match …` replaces an active declaration and `disable NAME` removes one. The last active match wins separately for each action. A rejected action leaves the compiler's normal behavior in place.

| Match | Action | Meaning and bounds |
| --- | --- | --- |
| `module` | `inline-limits(small, loop, spread)` | Base and loop allowances 0–4,096 and combined spread 0–1,048,576 in inliner cost units |
| `module` | `growth-limit(n)` | Caller graph size threshold 1–1,048,576 nodes. Guard insertion estimates added nodes. The inliner retains its exceptions for mandatory, single-use and non-growing calls |
| `function` | `no-unroll()`, `no-vectorize()` | Disable the respective transformation in matching functions |
| `function` | `align-loops(n)` | Alignment in bytes, a power of two up to 64 or 0 to disable |
| `function` | `branch-miss-penalty(n)`, `select-budget(n)` | A miss costs 16–1,024 sixteenths of a cycle. Speculated work may cost 1–512 in the same units. Zero selects the backend default |
| `call` | `inline-budget(expression)` | Per-site allowance clamped to 4,096. A zero allowance skips discretionary inlining. Legality, explicit noinline and target rules still apply |
| `call` | `specialize(index, value)` | Compare an already evaluated argument with a representable literal. Index 0–255, starting at 0. Use the constant in the direct arm, retain the original call on a miss |
| `indirect-call` | `promote(1)`, `promote(2)` | Guard the top one or two eligible measured local functions |
| `indirect-call` | `promote("first"[, "second"])` | Guard one or two named local definitions even without observations |
| `builtin` | `expand()` | Request a checked short path for a certified library call |
| `branch` | `weights(yes, no)` | Two numeric expressions supply relative true and false counts. Missing evidence or an all-zero result cannot supply weights |

Arguments other than `inline-budget` and `weights` use literals. Results are requests. A condition can refer only to facts that exist at its decision point.

| Available at | Facts |
| --- | --- |
| All decisions | `target.arch` (`"aarch64"` or `"x86_64"`) |
| All except module | `function.name`, `function.blocks`, `function.values` |
| Call, indirect call, builtin and branch | `site.id` (unit-local CIR value in the function), `profile.available`, `profile.calls` (visits for a branch) |
| All call kinds | `caller.name`, `site.argc` |
| Call and builtin | `callee.name`, `site.constants` |
| Inlining only | `default`, `callee.size`, `callee.private`, `callee.callsites`, `site.cold`, `site.in_loop` |
| Indirect call | `profile.first`, `profile.second`, `profile.top1_pct`, `profile.top2_pct`, `profile.second_pct` |
| Branch | `profile.taken`, `profile.other`, `profile.true_pct` |

Percentages are rounded down. `top2_pct` is combined coverage. Unknown, cross-unit and incompatible targets count against coverage. Equal counts use symbol order. A guard's direct arm gets only its own observations. A copied call cannot claim the original site's full count, and argument guards have no value histogram. Prefer semantic conditions to `site.id`, which is meaningful only for that lowered program.

## Safety and implementation

[The reader](adapter/policy-read.coil) parses [the grammar](lang/policy.rulesyntax) once per invocation. It checks types and bounds, then shares the immutable [decision program](rt/policy.coil) across workers. Limits are 1 MiB of policy text, 128 files, import depth 16, 1,024 rules, 65,536 expressions and expression depth 48. There is no host callback, arbitrary memory access, loop or user-supplied graph mutation.

[The unit plan](adapter/policy-apply.coil) resolves [eligible local targets](adapter/policy-targets.coil) before ordering recursive groups. [Guard insertion](adapter/policy-rewrite.coil) works on original sites and verifies the resulting graph. The fast arms reuse the existing arguments and calling convention. The fallback preserves effects, results and tail position. Address checks, ABI restrictions and inliner legality are independent of the evidence.

[Short library paths](backend/short-memory.pass) require a frontend-certified hosted library contract. A replacement definition, weak or renamed symbol, incompatible prototype, disabled builtin or freestanding mode prevents certification. A real fortification bound must still be checked. Dynamic copies and moves cover zero and 4–64 bytes, up to 16 without SIMD. Moves read both ends before writing, including for overlapping buffers. Fills cover zero and 4–16 bytes. Comparison inspects the first word only with at least eight bytes available and returns the signed difference of the first differing unsigned bytes, otherwise delegating to the original. `strcspn` handles one- and two-byte reject sets and reads each next byte only after checking the preceding terminator.

[Profile format v1](adapter/policy-profile.coil) starts with `stogir-profile 1` and ends with `end N`, where N is the number of rows. Each row has six decimal fields `unit caller value kind outcome count`. Kind 0 marks a linked unit. Kind 1 counts a direct call. Kind 2 uses local symbol index plus one, or zero for an unknown address. Kind 3 records a false or true outcome as 0 or 1. Raw process addresses are never serialized. The reader accepts at most 2,000,000 rows in total and a per-site aggregate of at most 92,233,720,368,547,758. A structural fingerprint covers the preprocessed C tokens, target, code generation settings, symbols, data, pre-optimization CIR, ABI and library contracts. It detects mismatches and is not a source of correctness assumptions.

`-fexplain-rules` writes decisions to stderr with the rule location, name, caller and site where applicable. Inlining reports the old and requested budget, observed count, simplified size, cost when priced and the outcome. A negative cost means estimated savings. The compiler can revisit a site during simplification. For branch diagnostics, `DECLARATIVE_SHOW=choose` also exposes the backend's choice trace. It distinguishes the edge probability from hardware miss sampling.

## Verification and rollout

Run `python3 tools/check.py "$(command -v coil)" --clients --outputs` here and `python3 tools/test.py` in stogir-c. Its `tools/check_rules.py` runs against one built compiler. Set `STOGIR_CC` to test an installed or relocated copy. Compare application output against a trusted build, include unseen callbacks and inputs, then measure held-out workloads and code size. The stogir-c `tools/compare_rules.py` driver performs the four-way SQLite experiment with one speedtest1 driver, matching training inputs, counter collection, per-run verification and a record of the exact policy.

Opt in by project and workload. Disable individual rules when investigating regressions. To roll back entirely, remove the policy and profile flags and rebuild affected objects. Keep policies in project source control and profiles as versioned build inputs. New actions require a typed interface, legality checks, bounded work, diagnostics and differential tests before adoption.

## Delivery plan

1. **Read and compose policies.** Use a LangKit grammar for named rules, conditions, typed facts, imports, overrides and disables. Bound evaluation and diagnose malformed or conflicting inputs with locations. Share immutable policy data between compilation workers. Exercise it with unit tests independent of either machine.
2. **Ship the profile-free path first.** Connect the compiler driver to per-compilation settings. Let a rule change a call's inlining budget, limit optimization for selected functions or request guarded specialization. Preserve explicit noinline, interposition, ABI, target, growth and safety constraints. Verify the same installed binary reacts to file edits and that an ordinary build still works with no inputs.
3. **Collect observations.** Give each unit a fingerprint of the target and pre-optimization program. Identify call sites before simplification. Instrument training builds with a thread-safe runtime. Resolve local targets without reading a symbol dump. Write versioned data, aggregate runs deterministically, reject malformed and mismatched input and retain unknown calls in coverage. Verify output under concurrent callers and multiple translation units.
4. **Use the observations.** Distribute the standard policy as editable source embedded in the compiler. Drive hot inlining, guarded direct calls and short library operations through it. Plan extra call edges before ordering recursive groups. Preserve the original call on every speculative miss. Feed the inliner the counts for the selected targets. Test overrides and the same policy with no observations.
5. **Validate and document.** Test compiler diagnostics, matched and missed guards, stale profiles, unsafe library substitutions, bounds and overlap, profile-free use, output equivalence and training-runtime removal. Run backend and C suites, then exercise real SQLite and a multi-file program. Track cycles, time, instructions, code size and build cost. Verify the supported native targets. Keep a reproducible example with the flags, source, policies and evidence.
6. **Roll out deliberately.** Enable only on explicit request. Keep the default path free of per-site profile lookup. Review each transformation independently. A rule can request an action, and the compiler remains responsible for constructing valid code. An extension which cannot meet that contract stays outside this interface.
