// Interpret each iteration literally, independently of the compiler's
// coefficient composition. Cases straddle both batch boundaries.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const word = x => BigInt.asIntN(64, x);
const compare = [(a, b) => a < b, (a, b) => a <= b, (a, b) => a > b, (a, b) => a >= b];
for (const path of process.argv.slice(2)) {
    const { instance: { exports: e } } = await WebAssembly.instantiate(readFileSync(path));
    let rows = 0;
    for (let k = 0; k < 64; k++) {
        const less = compare[k & 3];
        const test = (x, n) => (k & 8 ? less(n, x) : less(x, n)) !== Boolean(k & 16);
        const ascending = test(0n, 1n);
        const stride = k >= 32 ? 1n << 56n : k & 1 ? 3n : 1n;
        const min = k & 4 ? 0n : -(1n << 63n);
        const max = min + (1n << 64n) - 1n;
        const step = ascending ? stride : -stride;
        for (const n of [0, 1, 2, 15, 16, 17, 31, 32, 63, 64, 65, 128, 129, 200, 253]) {
            const distance = stride * BigInt(n);
            for (const base of [min + stride, max - stride - distance, (min + max - distance) / 2n]) {
                const x = ascending ? base : base + distance;
                const bound = ascending ? base + distance : base;
                for (const [i, end] of [[x, bound], [bound, x]]) {
                    const a = word(0x7fffffffffffffffn - i), b = word(0xba9876543210fedcn + end);
                    let u = a, v = b;
                    for (let j = i; test(j, end); j += step) {
                        [u, v] = [word(u * 1000003n + j + v - 7n), word(-5n * u + 8n * j + 3n)];
                    }
                    assert.equal(e[`affine_${k}`](word(i), word(end), a, b), word(u - v),
                        `${path} predicate case ${k}, ${i} to ${end}`);
                    rows++;
                }
            }
        }
    }
    let r = -2n;
    for (let i = 0n; i < 151n; i++) r = word(r * r + i);
    assert.equal(e.nonlinear(0n, 151n, -2n), r);
    assert.equal(e.moving(0n, 193n, 0n), 97n * 96n / 2n);
    assert.equal(e.effect(0n, 193n, 0n), 193n * 192n / 2n);
    assert.equal(new DataView(e.memory.buffer).getBigInt64(128, true), 192n);
    console.log(path, rows, "affine comparisons and fallback cases passed");
}
