# coil-stogir-declarative

> **Moved into Coil (2026-11-15).** The backend is developed in the Coil
> repository's `src/native-backend/` (its sources, languages, runtime, adapter
> and tests; nothing is generated) with its tests run by
> `scripts/tests/native-backend.py` and its tools in `scripts/native-backend/`.
> This repository carries that directory at its root, its tools as `tools/` and
> its test runner as `tools/check.py`, with the history since the move, up to
> Coil f4bddde8f. The summary below describes the standalone project as it was before
> the move.

## Summary

A compiler backend written language-first: everything that knows a node, a
register, an instruction or an algorithm of compilation is in small languages
under `src/`; `compiler/` holds only the implementations of those languages and
a generic runtime. The plan and status are in the `coil-stogir-declarative` pad.
