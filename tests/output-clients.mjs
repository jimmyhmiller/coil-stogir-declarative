import assert from "node:assert/strict";
import {readFileSync} from "node:fs";

const values = [-(1n << 63n), -257n, -255n, -1n, 0n, 1n, 248n, 249n, 255n, 256n, (1n << 63n) - 1n];
const expected = x => BigInt.asUintN(8, x + 7n);
const stripped = process.argv[2] === "--stripped";
for (const file of process.argv.slice(stripped ? 3 : 2)) {
    const {module, instance} = await WebAssembly.instantiate(readFileSync(file), {});
    if (stripped) assert.equal(WebAssembly.Module.customSections(module, "name").length, 0, file);
    const {dispatch, helper} = instance.exports;
    for (const a of values) {
        assert.equal(helper(a), expected(a));
        for (const b of values) assert.equal(dispatch(a, b), expected(a > b ? a : b));
    }
}
