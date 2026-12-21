// Interpret each iteration literally, independently of the compiler's
// coefficient composition. Cases straddle both batch boundaries.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const word = x => BigInt.asIntN(64, x);
const compare = [(a, b) => a < b, (a, b) => a <= b, (a, b) => a > b, (a, b) => a >= b];
const [level, arch, direct, linked, llvm, ...rest] = process.argv.slice(2);
for (const path of [direct, linked, llvm, ...rest]) {
    const { instance: { exports: e } } = await WebAssembly.instantiate(readFileSync(path));
    let rows = 0;
    const view = new DataView(e.memory.buffer);
    const offset = Number(e.last_seen.value);
    const end = view.byteLength;
    const start = end - 1024, other = start + 400;
    const bytes = new Uint8Array(e.memory.buffer, start, 768);
    // Model a forward copy byte by byte so that a write may change
    // a later input. In a trapping run the prefix must remain visible.
    const area = new Uint8Array(e.memory.buffer, start);
    const original = Uint8Array.from(area, (_, i) => i * 17 + 141);
    for (let k = 0; k < 12; k++) {
        const step = k % 6 === 5 ? 2 : 1;
        const copy = k >= 6;
        const run = (dest, src, first, count) => {
            area.set(original);
            const model = original.slice();
            let trap = false, i = 0;
            for (; i < count; i += step) {
                if (dest + i >= area.length || (copy && src + i >= area.length)) {
                    trap = true;
                    break;
                }
                model[dest + i] = copy ? model[src + i] : 0xa7;
            }
            const a = word(BigInt(start + dest - 2) - first);
            const b = copy ? word(BigInt(start + src - 7) - first) : 0x19a7n;
            const call = () => e["bytes_" + k](a, b, word(first), word(first + BigInt(count)));
            if (trap) assert.throws(call, WebAssembly.RuntimeError);
            else assert.equal(call(), word(first + BigInt(i)), path + " index " + k);
            assert.deepEqual(area, model, path + " bytes " + k + " at " + dest + "/" + src);
        };
        for (const count of [-2, 0, 1, 15, 32, 65, 243]) {
            for (const dest of [120, 150, 151, 165, 500]) {
                run(dest, 150, 3n, count);
            }
        }
        if (path !== llvm) {
            run(11, 500, k % 6 === 2 ? (1n << 63n) - 19n : -19n, 102);
            run(1017, 970, 0n, 25);
            run(15, 1019, 0n, 25);
            run(1024, 1024, 0n, 0);
            // Even a range that exceeds the address space starts with
            // a successful prefix. Trap after two bytes, not at the guard.
            run(1022, 120, 0n, 4294967297);
        }
    }
    const left = start + 512, right = start + 768;
    const sample = (base, index) => word(BigInt(base + index * 19) * 0x57a6328c291558ffn);
    for (let k = 0; k < 7; k++) {
        for (const base of [left, right]) {
            for (let i = 0; i < 32; i++) view.setBigInt64(base + 8 * i, sample(base, i), true);
        }
        const ptr = arch === "wasm32" && k < 2 ? Number : BigInt;
        const run = (n, p, q) => e["slice_" + k](0n, BigInt(n), 29n, ptr(p), ptr(q));
        for (let n = 0; n <= 32; n++) {
            let result = 29n;
            for (let i = 0; i < 32; i++) {
                const address = i & 1 ? right : left;
                view.setBigInt64(start + 16 * i, BigInt(address), true);
                const base = k === 1 || k === 2 ? address : k === 5 && i ? right : left;
                if (i < n) result = word(result + sample(base, i) + (k === 6 ? BigInt(right) : 0n));
            }
            assert.equal(run(n, start, k === 5 ? right : start + 16), result, path + " slice " + k + "/" + n);
            if (k === 5) assert.equal(view.getBigInt64(start, true), BigInt(n ? right : left));
        }
        if (path !== llvm && k < 3) {
            // The first word is valid. The full copy crosses the end
            // on the first step, or the second for an advancing source.
            view.setBigInt64(end - 8, BigInt(left), true);
            view.setBigInt64(end - 24, BigInt(left), true);
            assert.equal(run(0, end - 8, start), 29n);
            assert.throws(() => run(16, end - (k === 2 ? 24 : 8), start), WebAssembly.RuntimeError);
        }
    }
    const ptr = arch === "wasm32" ? Number : BigInt;
    const base = start + 512;
    for (let i = 0; i < 1024; i++) view.setUint8(start + i, (i * 61 + 153) & 255);
    for (let k = 0; k < 32; k++) {
        const run = e["indexed_" + k], init = -0x67ac35fe1a8c53n;
        const width = k < 24 ? 1 << (k & 3) : k === 29 ? 1 : 8;
        const scale = k < 24 && (k & 8) ? -width : width;
        const down = k < 24 ? (k & 4) !== 0 : k === 31;
        const mask = k < 24 ? [-1, 31, 23][k % 3] : k === 28 ? 3 : k === 29 ? 31 : -1;
        const op = k < 24 ? k % 6 : 0;
        for (const first of k >= 30 ? [down ? -4 : -45] : [-7, 0, 3, 7]) {
            let acc = init;
            for (let n = 0; n <= 40; n++) {
                const index = first + (down ? -n : n);
                assert.equal(run(BigInt(first), BigInt(index), init, ptr(base)), acc,
                             path + " indexed " + k + "/" + first + "/" + n);
                const at = base + (index & mask) * scale + (k < 24 ? 2 : k === 26 ? n : 0);
                let v = 0n;
                for (let j = width - 1; j >= 0; j--) v = (v << 8n) | BigInt(view.getUint8(at + j));
                if (k >= 12 && k < 24) v = BigInt.asIntN(width * 8, v);
                acc = word(k === 27 ? v - acc : [acc + v, acc - v, acc * v, acc & v, acc | v, acc ^ v][op]);
            }
        }
        if (path !== llvm) assert.equal(run(0n, 0n, init, ptr(end)), init);
    }
    if (path !== llvm) {
        assert.throws(() => e.indexed_25(-31n, -1n, 2n, ptr(end - 8)), WebAssembly.RuntimeError);
        assert.throws(() => e.indexed_30(0n, 31n, 2n, ptr(end - 64)), WebAssembly.RuntimeError);
    }
    const expected = new DataView(new ArrayBuffer(bytes.length));
    for (let k = 0; k < 12; k++) {
        const read = [8, 4, arch === "wasm32" ? 0 : -4, 8, 8, 8, 0, 8, 0, 8, 0, 8][k];
        const write = k === 1 ? 8 : k === 8 ? -8 : 0;
        for (let n = 0; n <= 35; n++) {
            for (let i = 0; i < bytes.length; i++) bytes[i] = (i * 131 + n) & 255;
            new Uint8Array(expected.buffer).set(bytes);
            let z = 9n;
            for (let i = 0; i < n; i += k === 11 ? 3 : 1) {
                const p = 16 + (k === 3 ? i * 8 : 0);
                expected.setBigInt64(p + write, BigInt(i + 7), true);
                const base = k === 9 ? other - start + i * 8 : p;
                z = word(z + expected.getBigInt64(base + read, true));
                if (k === 7) z = word(z + expected.getBigInt64(other - start + read, true));
            }
            assert.equal(e["fields_" + k](7n, BigInt(n + 7), 9n, BigInt(start + 16),
                                            BigInt(k === 6 ? start + 16 : other)), z, path + " case " + k);
            assert.deepEqual(bytes, new Uint8Array(expected.buffer));
        }
    }
    if (path !== llvm) {
        // The skipped body cannot trap. The first step writes before
        // trapping on the load that would be reused later in the batch.
        assert.equal(e.fields_0(9n, 9n, 12n, BigInt(end), 0n), 12n);
        const last = BigInt(end - 8);
        assert.throws(() => e.fields_0(19n, 35n, 12n, last, 0n), WebAssembly.RuntimeError);
        assert.equal(view.getBigInt64(end - 8, true), 19n);
        // A moving source first traps in the second step. Its earlier
        // store must be visible, even midway through a batch.
        assert.throws(() => e.fields_9(19n, 35n, 12n, BigInt(start), last - 8n), WebAssembly.RuntimeError);
        assert.equal(view.getBigInt64(start, true), 20n);
    }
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
    if (path === direct && arch === "wasm32" && Number(level) >= 2) {
        // Valid memory on both sides of the pointer boundary distinguishes
        // wrapping CIR addition from a nonwrapping Wasm memarg. Touch only
        // the first and last pages of the enlarged address space.
        e.memory.grow(65536 - end / 65536);
        const full = new DataView(e.memory.buffer), p = 2 ** 32 - 24;
        for (let i = 0; i <= 31; i++) full.setBigInt64((p + i * 8) >>> 0, BigInt(i + 1), true);
        assert.equal(e.indexed_30(0n, 32n, 2n, p), 530n);
        assert.equal(e.indexed_31(31n, 0n, 2n, p), 529n);
    }
    console.log(path, rows, "affine comparisons, indexed folds, ordered updates and fallback cases passed");
}
