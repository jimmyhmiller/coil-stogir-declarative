# Project optimization rules

## Goal

A project can change optimization decisions when invoking an installed compiler. A profile supplies optional evidence. Standard PGO uses the same language, actions and legality checks as a project policy. Neither policy code nor profile readers belong in the optimized application.

## Delivery plan

1. **Read and compose policies.** Use a LangKit grammar for named rules, conditions, typed facts, imports, overrides and disables. Bound evaluation and diagnose malformed or conflicting inputs with locations. Share immutable policy data between compilation workers. Exercise it with unit tests independent of either machine.
2. **Ship the profile-free path first.** Connect the compiler driver to per-compilation settings. Let a rule change a call's inlining budget, limit optimization for selected functions or request guarded specialization. Preserve explicit noinline, interposition, ABI, target, growth and safety constraints. Verify the same installed binary reacts to file edits and that an ordinary build still works with no inputs.
3. **Collect observations.** Give each unit a fingerprint of the target and pre-optimization program. Identify call sites before simplification. Instrument training builds with a thread-safe runtime. Resolve local targets without reading a symbol dump. Write versioned data, aggregate runs deterministically, reject malformed and mismatched input and retain unknown calls in coverage. Verify output under concurrent callers and multiple translation units.
4. **Use the observations.** Distribute the standard policy as editable source embedded in the compiler. Drive hot inlining, guarded direct calls and short library operations through it. Plan extra call edges before ordering recursive groups. Preserve the original call on every speculative miss. Feed the inliner the counts for the selected targets. Test overrides and the same policy with no observations.
5. **Validate and document.** Test compiler diagnostics, matched and missed guards, stale profiles, unsafe library substitutions, bounds and overlap, profile-free use, output equivalence and training-runtime removal. Run backend and C suites, then exercise real SQLite and a multi-file program. Track cycles, time, instructions, code size and build cost. Verify the supported native targets. Keep a reproducible example with the flags, source, policies and evidence.
6. **Roll out deliberately.** Enable only on explicit request. Keep the default path free of per-site profile lookup. Review each transformation independently. A rule can request an action, and the compiler remains responsible for constructing valid code. An extension which cannot meet that contract stays outside this interface.

## Design boundaries

A rule observes a particular decision, tests immutable facts and requests one bounded action. Missing observations are distinct from zero. Rules that read absent profile facts cannot make a decision on that evidence. Static facts and unprofiled rules still work. The policy cannot access raw compiler pointers or inject host code.

Profiling and profitability are independent of correctness. A guard compares values already evaluated by the caller. The fast path uses only facts established by that guard. All other inputs take the original path. A profile never authorizes a new load or the removal of a possible target. Builtins require the frontend to certify the library contract.

The first consumers are the native optimizing backend and stogir-c. LLVM and Wasm have their own output pipelines. Unsupported combinations must produce a diagnostic. The same driver invocation must never leak policy settings into another unit.
