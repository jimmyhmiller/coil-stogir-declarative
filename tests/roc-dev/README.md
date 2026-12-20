# Roc dev LIR to CIR on Apple silicon

This opt-in fixture replaces procedure emission in a local build of Roc's
native dev backend. Both routes use the same Roc command, Boxy lowering,
LIR, platform host, builtins and fast linker. No LLVM IR or bitcode passes
between Roc and Stogir.

`roc.patch` hooks the object-file path of `emitProcFragment`. With
`ROC_DEV_CIR` unset, Roc uses its native emitter. When it is set, the driver
loads the library once and dispatches **every object-mode procedure** to
`plugin.zig`. An unsupported operation, an empty body or a plugin failure
stops the build. There is no per-procedure fallback.

- `lower.zig` and its helpers translate Roc LIR to CIR. `bridge.coil` runs
  Stogir's quick ARM64 emitter (O0). The builder and scratch space are
  reused within each worker thread.
- `fragment.zig` returns code, relocations, unwind rows and failure sites
  to Roc. The failure sites preserve the identity of unavailable values so
  Roc can retry dependent computations during compilation.
- `convention.zig` uses Roc's ARM64 encoder for small calling-convention
  adapters when Roc expects the callee to pop an argument block. Roc still
  generates the entry wrappers, reference-counting helpers and code outside
  object-mode procedure emission.

## Reproduce

Start at the Stogir repository root on an arm64 Mac with Xcode command
line tools, Coil 0.2.1 and Python 3.9 or newer. The verification server
uses loopback port 9000. The scratch directory holds all downloaded
projects, compiler build products, logs and results.

```sh
set -eu
cd tests/roc-dev
work=$(mktemp -d "${TMPDIR:-/tmp}/roc-dev.XXXXXX")
work=$(cd "$work" && pwd -P)
echo "$work"
./prepare.sh "$work"
(
    export PATH="$work/zig:$PATH" ZIG_GLOBAL_CACHE_DIR="$work/zig-cache"
    cd "$work/roc-source"
    zig build roc -Doptimize=ReleaseFast -j4 --verbose --summary failures \
        >"$work/logs/roc-dev-build.log" 2>&1
)
STOGIR_ARCH=aarch64 coil build bridge.coil --lib --release -o "$work/roc-dev/cir.a"
python3 plugin.py "$work" --test-lir
python3 plugin.py "$work"
python3 compare.py "$work"
python3 verify.py "$work/roc-dev/timed/native" "$work/roc-dev/timed/stogir"
```

`prepare.sh` pins URLs and SHA-256 digests. It extracts Roc 0.1.0, Zig
0.17.1 for arm64 macOS, and the unmodified 29-line `http-simple.roc`
example from basic-cli 0.28.0. Both builds use `--replace-dep` to supply
the local basic-cli 0.29.0 platform in place of the example's 0.27.0
and a local copy of http 1.0.0. To reuse downloads, prepopulate the five
named archives in `$work/archives` before preparing a fresh directory.

Keep the verbose build log. `plugin.py` reuses Roc's exact module graph
and generated options from that log. It generates Zig's CIR declarations
from this checkout's `cir/cir.ops`. The plugin shares internal objects
with Roc and checks key sizes and offsets at entry. Always build the
driver and plugin from the same patched sources and Zig toolchain.

## What the measurement covers

`compare.py` starts one process per backend with `roc build --opt=dev
--no-cache`, a fresh home, working directory and cache. Wall time starts
before process creation and ends when the process exits with a linked
executable. It includes plugin loading for Stogir. Downloads, compiler
construction, plugin construction, signature checks and output checks
are outside the interval. The prebuilt platform host is shared. OS file
caches are left alone. A single pair does not measure variability.

The harness writes `$work/roc-dev/http-simple.csv`. Commands, environment
overrides, logs, binaries and per-build metrics are in `$work/roc-dev/timed`.
It checks the build diagnostics, procedure count and identity checksum,
helper count, signatures and distinct `__ROC_TEXT,__text` sections.
`verify.py` checks the actual GET requests and exact UTF-8, JSON and HTML
output for short and long responses without measuring execution time.

For separate untimed diagnostics, build the observer with
`python3 plugin.py "$work" --inspect` and use
`python3 compare.py "$work" --diagnose inspect` for a native LIR inventory
or `python3 compare.py "$work" --diagnose stogir` for the CIR trace. These
write to `$work/roc-dev/diagnostic` and leave the timing files alone.

## Limits

This is an arm64 macOS experiment tied to a specific Roc internal ABI.
Coverage includes this HTTP program and its dependencies, plus focused
tests for branches, large returns, stack and indirect arguments, and
relocations. Gaps include hot reload, interpolated string patterns, tail
calls with argument blocks or carried values, stack-passed host arguments,
host results with more than two pieces and some primitives. The fixture
is excluded from ordinary Stogir tests.
