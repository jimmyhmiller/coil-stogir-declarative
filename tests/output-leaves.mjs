// The ABI checks must hold for physical calls and inlined operations.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const [, , arch, ...paths] = process.argv;
const addr = arch === "wasm64" ? BigInt : Number;
for (const path of paths) {
    const { instance: { exports: e } } = await WebAssembly.instantiate(readFileSync(path));
    assert.equal(e.interposed(100n), path === paths[0] ? 107n : 1n, path);
    // With a stack-first link the initial memory can end at the top of
    // the stack. Keep the source at the very end of a fresh page so it
    // cannot overlap the caller's outgoing argument area.
    const sp = e.__stack_pointer.value;
    e.memory.grow(addr(1));
    const bytes = new Uint8Array(e.memory.buffer);
    const at = bytes.length - 13;
    const p = addr(at);
    for (const value of [0, 0x7ff0, 0x8020, 0x138842, 0xffffff]) {
        bytes.set([value, value >> 8, value >> 16], at + 1);
        const original = bytes.slice(at);
        for (let x = -258n; x <= 258n; x++) {
            const expected = BigInt.asIntN(16, BigInt(value) + BigInt.asIntN(8, x)) + 9n;
            assert.equal(e.read_field(p, x), expected, path);
            assert.equal(e.touch_field(p, x), expected, path);
            assert.equal(e.compare_address(p, x), 9n, path);
        }
        assert.deepEqual(bytes.subarray(at), original, path);
        assert.equal(e.__stack_pointer.value, sp, path);
    }
    // The load only consumes bytes 1..3 but the byval source is 13 bytes.
    assert.throws(() => e.read_field(addr(at + 1), 0n), WebAssembly.RuntimeError);
    assert.throws(() => e.read_field(addr(-1), 0n), WebAssembly.RuntimeError);
}
