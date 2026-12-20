// Parallel byval swaps must preserve the two originals at every iteration.
// A return_call through a deallocated outgoing argument area loses one
// of the copies when the second iteration reuses the same stack slots.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const [, , arch, ...paths] = process.argv;
const ptr = arch === "wasm64" ? BigInt : Number;
for (const path of paths) {
    const { instance: { exports: e } } = await WebAssembly.instantiate(readFileSync(path));
    // With stack-first linking the stack can occupy the entire initial memory.
    e.memory.grow(ptr(1));
    const memory = new Uint8Array(e.memory.buffer);
    const top = memory.length - 16;
    const p = ptr(top);
    const q = ptr(top - 16);
    memory[top] = 10;
    memory[top - 16] = 50;
    const before = e.__stack_pointer.value;
    for (const n of [0, 1, 2, 3, 4, 5, 6, 7, 1000000, 1000001]) {
        assert.equal(e.alternate(BigInt(n), p, q, p), n % 2 ? 50n : 10n, path);
        const odd = Math.ceil(n / 2), even = Math.floor(n / 2);
        const acc = BigInt.asIntN(8, 129n + 3n * BigInt(odd) - 5n * BigInt(even));
        const expected = acc + (odd % 2 ? 50n : 10n) + (even % 2 ? 400n : 800n);
        assert.equal(e.copy_edges(BigInt(n), p, q, 129, 800n, 400n), expected, path);
        assert.equal(e.__stack_pointer.value, before, path);
    }
    assert.equal(e.identity(1n, p, q, p), 0n, path);
    assert.equal(e.modify(4n, p, q, p), 12n, path);
    assert.equal(memory[top], 11, path);
    assert.equal(memory[top - 16], 50, path);
    memory[top] = 10;
    assert.equal(e.modify_edge(4n, p, q, p), 12n, path);
    assert.equal(memory[top], 11, path);
    assert.equal(memory[top - 16], 50, path);
    memory[top] = 10;
    assert.equal(e.modify_edge(1n, p, q, ptr(0)), 11n, path);
    assert.equal(memory[top], 10, path);
    assert.equal(memory[top - 16], 11, path);
    assert.equal(e.__stack_pointer.value, before, path);
}
