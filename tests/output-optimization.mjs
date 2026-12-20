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
    assert.equal(e.checked_load(addr(32)), 1n);
    assert.throws(() => e.checked_load(addr(-1)), WebAssembly.RuntimeError);
}
