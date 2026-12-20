// Run both linked objects and complete modules with the same host.
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";

for (const path of process.argv.slice(2)) {
    const bytes = readFileSync(path);
    assert.ok(WebAssembly.validate(bytes), path);
    const {instance} = await WebAssembly.instantiate(bytes);
    const e = instance.exports;
    const {sum, sum_alias, triangle, update, memory, refs} = e;
    const table = e.__indirect_function_table;
    const wide = typeof refs.value === "bigint";
    const addr = wide ? BigInt : Number;
    const data = new DataView(memory.buffer);
    const read = i => wide ? Number(data.getBigUint64(i, true)) : data.getUint32(i, true);
    const base = Number(refs.value);
    const payload = read(base);
    assert.equal(payload % 32, 3);
    assert.equal(data.getUint8(payload), "d".charCodeAt(0));
    const callback = table.get(addr(read(base + (wide ? 8 : 4))));
    assert.equal(callback, sum);
    const fixed = Number(e.fixed_refs.value);
    assert.equal(fixed % 64, 0);
    assert.equal(read(fixed), payload - 2);
    assert.equal(table.get(addr(read(fixed + (wide ? 8 : 4)))), sum);
    const cell = 128;
    for (let x = -1024n; x <= 4096n; x++) {
        const y = 2n*x - 301n;
        const want = 3n*(x+y);
        data.setInt32(cell, Number(y), true);
        assert.equal(sum(y, x), want);
        assert.equal(sum_alias(x, y), want);
        assert.equal(callback(x, y), want);
        assert.equal(update(addr(cell), x), want);
        assert.equal(data.getInt32(cell, true), Number(want));
        assert.equal(triangle(x), x > 0n ? (x*(x+1n))/2n : 0n);
    }
    console.log("wasm" + (wide ? "64" : "32"), "5121 inputs passed", path);
}
