# coil-stogir-declarative

> **Developed here.** This is the backend's home (decided 2026-12-17). It went
> into Coil's `src/native-backend/` on 2026-11-15 and came back out: this
> repository has that directory's history, and Coil has no copy any more: its
> `Coil.toml` and `src/compiler/Coil.toml` take this repository as a git
> dependency, pinned to a commit. A change here reaches Coil when both pins are
> moved and Coil has rebuilt itself with it. The rustc backend that was
> developed here is [stogir-rustc](https://github.com/jimmyhmiller/stogir-rustc).
> Status and plans are in the `coil-stogir-declarative` pad.

## Summary

A compiler backend written language-first: everything that knows a node, a
register, an instruction or an algorithm of compilation is in small languages;
`lang/` holds the implementations of those languages and `rt/` a generic
runtime they stand on. `adapter/` takes Coil's CIR to the backend.
