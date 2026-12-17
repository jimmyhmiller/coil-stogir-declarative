# coil-stogir-declarative

> **Developed here.** This is the backend's home (decided 2026-12-17). It went
> into Coil's `src/native-backend/` on 2026-11-15 and came back out: this
> repository has that directory's history up to Coil f4bddde8f. What Coil
> changed in its copy since then is being brought here, after which Coil takes
> this repository as a dependency instead of its copy. The rustc backend that was
> developed here is [stogir-rustc](https://github.com/jimmyhmiller/stogir-rustc).
> Status and plans are in the `coil-stogir-declarative` pad.

## Summary

A compiler backend written language-first: everything that knows a node, a
register, an instruction or an algorithm of compilation is in small languages;
`lang/` holds the implementations of those languages and `rt/` a generic
runtime they stand on. `adapter/` takes Coil's CIR to the backend.
