import {readFileSync} from "node:fs";
import assert from "node:assert/strict";

for (const path of process.argv.slice(2)) {
    const { instance: { exports: e } } = await WebAssembly.instantiate(readFileSync(path));
    const sp = e.__stack_pointer.value;
    const ptr = typeof sp === "bigint" ? 42n : 42;
    for (const n of [0n, 1n, 2n, 1000001n, 1000002n]) {
        const x = 500n, y = -700n;
        const expected = (n & 1n ? y : x) + BigInt.asIntN(8, 129n + 3n * n);
        assert.equal(e.rotate(n, x, y, 129), expected, path);
        assert.equal(e.restart(n, 0n, ptr), 42n + (n & 1n), path);
        assert.equal(e.restart(n, 1n, ptr), 42n + (1n ^ (n & 1n)), path);
        assert.equal(e.__stack_pointer.value, sp, path);
    }
}
