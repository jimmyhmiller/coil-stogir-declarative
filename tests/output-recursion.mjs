import {readFileSync} from "node:fs";
import assert from "node:assert/strict";

const flags = process.argv.slice(2).filter(a => a.startsWith("--"));
const deep = flags.includes("--deep"), tails = flags.includes("--tails");
for (const path of process.argv.slice(2 + flags.length)) {
    const { instance: { exports: e } } = await WebAssembly.instantiate(readFileSync(path));
    const sp = e.__stack_pointer.value;
    const ptr = typeof sp === "bigint" ? 42n : 42;
    for (const n of [0n, 1n, 2n, 3n, 62n, 63n]) {
        for (const [x, y] of [[500n, -700n], [-(1n << 63n), (1n << 62n) + 17n]]) {
            let a = x, b = y, sum = 0n;
            for (let k = 0n; k < n; ++k) {
                sum += b;
                [a, b] = [b, a];
            }
            const expected = BigInt.asIntN(64, sum + a - b);
            assert.equal(e.edge_sum(n, x, y), expected, path);
            assert.equal(e.edge_sum_join(n, x, y), expected, path);
            assert.equal(e.__stack_pointer.value, sp, path);
        }
    }
    for (const [i, of] of [v => v & 1n, v => BigInt.asIntN(8, v), v => BigInt.asUintN(16, v)].entries())
        for (const n of [0n, 1n, 2n, ...(tails ? [1000001n] : [])])
            for (const v of [0n, 1n, 200n, 70001n]) {
                const got = e[`whole_${i}`](n, v);
                assert.equal(BigInt(got) & 0xffffffffn, BigInt.asUintN(32, of(v)), `${path} whole_${i}(${n}, ${v})`);
            }
    if (deep) {
        const x = 500n, y = -700n;
        const expected = 500000n * (x + y) + y + (y - x);
        for (const f of [e.edge_sum, e.edge_sum_join]) {
            assert.equal(f(1000001n, x, y), expected, path);
            assert.equal(e.__stack_pointer.value, sp, path);
        }
    }
    for (const n of [0n, 1n, 2n, 1000001n, 1000002n]) {
        const x = 500n, y = -700n;
        const expected = (n & 1n ? y : x) + BigInt.asIntN(8, 129n + 3n * n);
        assert.equal(e.rotate(n, x, y, 129), expected, path);
        assert.equal(e.restart(n, 0n, ptr), 42n + (n & 1n), path);
        assert.equal(e.restart(n, 1n, ptr), 42n + (1n ^ (n & 1n)), path);
        assert.equal(e.__stack_pointer.value, sp, path);
    }
}
