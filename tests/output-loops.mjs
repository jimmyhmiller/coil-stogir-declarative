// Interpret each iteration literally, independently of the compiler's
// coefficient composition. Cases straddle both batch boundaries.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const word = x => BigInt.asIntN(64, x);
const compare = [(a, b) => a < b, (a, b) => a <= b, (a, b) => a > b, (a, b) => a >= b];
const [level, direct, linked, llvm] = process.argv.slice(2);
for (const path of [direct, linked, llvm]) {
    const { instance: { exports: e } } = await WebAssembly.instantiate(readFileSync(path));
    let rows = 0;
    const view = new DataView(e.memory.buffer);
    const offset = Number(e.last_seen.value);
    for (let k = 0; k < 12; k++) {
        const narrow = x => k === 4 || k === 9 ? BigInt.asIntN(8, x) : word(x);
        const result = x => k === 11 ? BigInt.asIntN(8, x) : word(x);
        for (let count = 0n; count <= 79n; count++) {
            const start = word(125n + count * 782573125986593211n);
            const second = word(-79n - count * 81298722284777n);
            let a = narrow(start), b = second, seen = -1n;
            view.setBigInt64(offset, seen, true);
            const stack = [];
            for (let n = count; n; n--) {
                if (k === 9) seen = a;
                stack.push([a ^ n, a]);
                [a, b] = [narrow(b + 17n), a];
            }
            let r = result(a);
            while (stack.length) {
                const [x, before] = stack.pop();
                if (k === 10) seen = before;
                r = result([x + r, r * x, x & r, r | x, r ^ x, r - x,
                            r - 29n, x - r, r + r, x + r, x + r, x + r][k]);
            }
            const value = e["reduce_" + k](count, k === 4 || k === 9 ? Number(narrow(start)) : start, second);
            assert.equal(BigInt(value), r, path + " reduction " + k + " at depth " + count);
            assert.equal(view.getBigInt64(offset, true), seen, path + " effect order " + k);
        }
    }
    if (Number(level) >= 2 && path !== llvm) {
        assert.equal(e.reduce_6(1000000n, 42n, 7n), 42n + 500000n * 17n - 29000000n);
    }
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
    assert.equal(e.condition(-3n, 193n, -1n), 195n);
    assert.equal(e.transferred(-3n, 193n, -1n), -1n + 193n * 196n);
    const bits = new DataView(new ArrayBuffer(8));
    for (const width of [32, 64]) {
        const round = width === 32 ? Math.fround : x => x;
        let sum = round(-0), y = 93;
        for (let i = 1; i <= 512; i++) {
            bits["setFloat" + width](0, sum, true);
            const expected = width === 32 ? BigInt(bits.getUint32(0, true)) : bits.getBigInt64(0, true);
            assert.equal(e["ordered" + width](1n, BigInt(i), -0, 93), expected, path + " step " + i);
            sum = round(sum + round(y / i));
            y = (y + 87) << 24 >> 24;
        }
    }
    console.log(path, rows, "affine comparisons, ordered updates and fallback cases passed");
}
