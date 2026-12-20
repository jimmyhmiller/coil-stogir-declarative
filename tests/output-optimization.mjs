// A known condition can drop an arithmetic chain. An unused memory
// access must still trap, even if its result was on the untaken arm.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";

const [, , arch, level, ...paths] = process.argv;
const addr = arch === "wasm64" ? BigInt : Number;
for (const path of paths) {
    const {instance: {exports: e}} = await WebAssembly.instantiate(readFileSync(path));
    const n = Number(level) >= 2 ? -8n : -9n;
    for (const x of [0n, 23n, -1234n, 1n << 63n])
        assert.equal(e.folded(x), n, path);
    for (let i = -256n; i < 256n; ++i) {
        const x = i * 0x120af8cf61bea043n;
        const count = i & 31n;
        const start = count & 1n ? x + x : x ^ 9n;
        assert.equal(e.edge_cycle(count, x), BigInt.asIntN(64, start + count * (count + 1n) / 2n));
        assert.equal(e.signed_parts(x),
            BigInt.asIntN(8, x) + BigInt.asIntN(16, x) + BigInt.asIntN(32, x));
        const a = BigInt.asIntN(32, x >> 16n);
        const b = BigInt.asUintN(32, x >> 7n);
        const y = a < b ? a + 5n*x + 4294967305n : b ^ x;
        assert.equal(e.project(Number(a), Number(b), x), Number(BigInt.asIntN(32, y)));
    }
    assert.equal(e.checked_load(addr(32)), 1n);
    assert.throws(() => e.checked_load(addr(-1)), WebAssembly.RuntimeError);
}
