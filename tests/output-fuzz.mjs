// Check all return bits, every memory byte and the shadow stack after
// each invocation. The oracle and imports are the same as for native code.
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { libm } from "./numeric.mjs";

const [, , path, first, n, oracle = path + ".expected"] = process.argv;
const count = Number(n);
const expected = readFileSync(oracle);
const binary = readFileSync(path);
const word = v => BigInt.asUintN(64, v);
const env = {
    helper1: a => a*7n+3n,
    helper3: (a, b, c) => (a-b*5n) ^ (word(c) >> 3n),
    helper12: (a, b, c, d, e, f, g, h, i, j, k, l) =>
        (a+d*3n+h*5n) ^ (i*7n+j*11n+k*13n-l),
};
// LLVM's code calls the target's library to round away from zero and to fuse; ours has all in it.
if (path.endsWith("-llvm.wasm")) Object.assign(env, libm);
const {instance} = await WebAssembly.instantiate(binary, {env});
const exports = instance.exports;
assert.equal(expected.length, count * 1800);
const stack = exports.__stack_pointer;
const initial = stack.value;
const addr = typeof initial === "bigint" ? BigInt : Number;
const memory = new Uint8Array(exports.memory.buffer, 128, 512);
for (let program = 0; program < count; ++program) {
    const seed = Number(first) + program;
    const fn = exports["seed" + seed];
    for (let trial = 0; trial < 3; ++trial) {
        const i = (program * 3 + trial) * 600;
        const args = Array.from({length: 10}, (_, k) => expected.readBigUInt64LE(i+8*k));
        args[4] = addr(memory.byteOffset);
        for (let j = 0; j < memory.length; ++j) memory[j] = j*37+trial*11;
        try {
            const result = word(fn(...args));
            assert.equal(result, expected.readBigUInt64LE(i+80));
            assert.equal(stack.value, initial, "unrestored stack pointer");
            for (let j = 0; j < memory.length; ++j) {
                if (memory[j] !== expected[i+88+j]) {
                    assert.equal(memory[j], expected[i+88+j], "byte " + j);
                }
            }
        } catch (error) {
            console.error({path, seed, trial});
            throw error;
        }
    }
}
console.log(n, "CIR programs,", count*3, "returns, memory images and stack checks passed");
