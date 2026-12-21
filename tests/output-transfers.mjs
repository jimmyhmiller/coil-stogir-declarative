// Compare both implementations of Wasm transfers to an independent byte
// model, including traps. A range error must leave the destination intact.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const [, , arch, ...paths] = process.argv;
// LLVM memory intrinsics require valid ranges and non-overlapping memcpy.
// The direct implementation also promises Wasm bounds and copy behavior.
const llvm = paths[0] === "--llvm";
if (llvm) paths.shift();
for (const path of paths) {
    const { instance: { exports: e } } = await WebAssembly.instantiate(readFileSync(path));
    const bytes = new Uint8Array(e.memory.buffer);
    const sample = Uint8Array.from({length: 128}, (_, i) => (i * 19 + 1) & 255);
    const window = bytes.subarray(-sample.length);
    const limit = BigInt(bytes.length);
    const base = limit - 128n;
    const pattern = Uint8Array.from({length: 16}, (_, i) => 255 - i * 11);
    const words = new DataView(pattern.buffer);
    for (const size of [1, 2, 3, 4, 5, 6, 7, 8, 16]) {
        const store = addr => e["store" + size](
            addr, words.getBigUint64(0, true), words.getBigUint64(8, true));
        for (let remaining = llvm ? size : 0; remaining <= size + 2; remaining++) {
            window.set(sample);
            const expected = sample.slice();
            const address = limit - BigInt(remaining + 5);
            if (remaining < size) assert.throws(() => store(address), WebAssembly.RuntimeError);
            else {
                expected.set(pattern.subarray(0, size), window.length - remaining);
                store(address);
            }
            assert.deepEqual(window, expected, [path, "store", size, remaining].join(" "));
        }
        if (!llvm) {
            bytes.fill(0, 0, 20);
            store(-4n);
            assert.deepEqual(bytes.subarray(1, 1 + size), pattern.subarray(0, size));
            assert.equal(bytes[0], 0);
            assert.equal(bytes[1 + size], 0);
            assert.throws(() => store(-6n), WebAssembly.RuntimeError);
        }
    }
    for (let n = 0; n <= 34; ++n) {
        for (const op of ["copy", "move", "fill", "zero"]) {
            const fill = op === "fill" || op === "zero";
            const cases = [[op + n, []]];
            if (op !== "zero") cases.push([op, [BigInt(n)]]);
            for (const [name, rest] of cases) {
                for (const [d, s] of [[0, 72], [45, 48], [48, 45], [51, 51],
                                      [128-n, 50], [50, 128-n], [129-n, 0], [0, 129-n]]) {
                    if (llvm && (d+n > 128 || (!fill && s+n > 128)
                            || (op === "copy" && Math.abs(d-s) < n))) continue;
                    window.set(sample);
                    const expected = sample.slice();
                    const dst = base + BigInt(d);
                    const src = fill ? -391n : base + BigInt(s);
                    const invoke = () => e[name](dst, src, ...rest);
                    const label = [path, name, d, s, n].join(" ");
                    if (d+n > 128 || (!fill && s+n > 128)) {
                        assert.throws(invoke, WebAssembly.RuntimeError, label);
                    } else {
                        if (fill) expected.fill(op === "zero" ? 0 : Number(src), d, d+n);
                        else expected.copyWithin(d, s, s+n);
                        invoke();
                    }
                    assert.deepEqual(window, expected, label);
                }
            }
        }
    }
    // Zero length still checks the start against the one-past address.
    for (const op of [e.move, e.copy, e.fill]) {
        op(0n, 0n, 0n);
        op(limit, limit, 0n);
        if (llvm) continue;
        assert.throws(() => op(limit + 1n, 0n, 0n), WebAssembly.RuntimeError);
        assert.throws(() => op(-1n, 0n, 2n), WebAssembly.RuntimeError);
        assert.throws(() => op(base, base, -1n), WebAssembly.RuntimeError);
        assert.throws(() => op(base, base, 1n << 32n), WebAssembly.RuntimeError);
        if (op !== e.fill) {
            assert.throws(() => op(base, -2n, 6n), WebAssembly.RuntimeError);
            if (arch === "wasm32") {
                window.set(sample);
                op(base + (1n << 32n) + 2n, base, 79n);
                assert.deepEqual(window, sample.slice().copyWithin(2, 0, 79));
            }
        }
    }
    // The bounds check has to use the current size after memory.grow.
    const old = e.memory.grow(arch === "wasm32" ? 3 : 3n);
    assert.equal(BigInt(old) * 65536n, limit);
    const extra = new Uint8Array(e.memory.buffer, Number(limit));
    e.fill(limit + 65535n, 17n, 65537n);
    assert.ok(extra.subarray(65535, 131072).every(byte => byte === 17));
    e.move(limit + 131071n, limit + 65535n, 65537n);
    assert.ok(extra.subarray(131071).every(byte => byte === 17));
    if (!llvm) assert.throws(() => e.fill(limit + 131071n, 0n, 65538n), WebAssembly.RuntimeError);
    assert.ok(extra.subarray(131071).every(byte => byte === 17));
}
