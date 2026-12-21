import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const [, , arch, ...paths] = process.argv;
for (const path of paths) {
    const { module, instance: { exports: e } } = await WebAssembly.instantiate(
        readFileSync(path), { env: { declared_import() { assert.fail("unused import"); } } });
    if (path === "stripped.wasm" || path === "reach.wasm") {
        const names = WebAssembly.Module.customSections(module, "name");
        assert.equal(names.length, path === "stripped.wasm" ? 0 : 1);
        assert.equal(WebAssembly.Module.customSections(module, "target_features").length, 1);
    }
    const addr = arch === "wasm32" ? Number : BigInt;
    e.memory.grow(addr(1));
    const data = new DataView(e.memory.buffer);
    const end = data.byteLength;
    data.setBigInt64(end - 16, -113n, true);
    data.setBigInt64(end - 8, 42n, true);
    assert.equal(e.one_read(addr(end - 8)), 45n);
    assert.equal(e.two_reads(addr(end - 16)), -226n);
    assert.throws(() => e.two_reads(addr(end - 8)), WebAssembly.RuntimeError);
    const address = Number(e.callback_slot.value);
    const slot = arch === "wasm32" ? data.getUint32(address, true) : data.getBigUint64(address, true);
    const table = e.__indirect_function_table;
    const index = arch === "wasm32" ? Number(e.callback_index()) : e.callback_index();
    assert.notEqual(slot, index);
    for (const n of [0n, -2n, 100n]) {
        assert.equal(e.public_alias(n), n + 5n);
        assert.equal(table.get(slot)(n), n + 7n);
        assert.equal(table.get(index)(n), n + 11n);
        assert.equal(e.normally(n), n + 13n);
        assert.equal(e.required(n), n + 13n);
        for (let i = 0; i < 9; i++)
            assert.equal(e["outgoing_" + i](n), i === 2 ? 2n * n : n, path + " outgoing " + i);
    }
}
