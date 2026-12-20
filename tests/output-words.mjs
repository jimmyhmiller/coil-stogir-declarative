import {readFileSync} from "node:fs";
import assert from "node:assert/strict";

const [, , oracle, ...files] = process.argv;
const bytes = readFileSync(oracle);
const rows = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
const functions = [["arithmetic", 38, 38]];
for (let w = 1; w <= 64; w++) functions.push(["width"+w, w % 8 ? 14 : 15, 15]);
for (const w of [1, 8, 16, 32]) functions.push(["subword"+w, 29, 29]);
const rowSize = 16 + 8 * functions.reduce((n, [, , stride]) => n + stride, 0);
assert.equal(bytes.length, 1577 * rowSize);
for (const file of files) {
    const {instance: {exports: e}} = await WebAssembly.instantiate(readFileSync(file));
    const p = typeof e.__heap_base.value === "bigint" ? 128n : 128;
    const actual = new DataView(e.memory.buffer, 128);
    for (let pos = 0; pos < bytes.length; pos += rowSize) {
        const x = rows.getBigUint64(pos,true), y = rows.getBigUint64(pos+8,true);
        let offset = pos+16;
        for (const [name, size, stride] of functions) {
            e[name](p,x,y);
            for (let i = 0; i < size; i++) {
                const got = actual.getBigUint64(8*i,true);
                const expected = rows.getBigUint64(offset+8*i,true);
                if (got !== expected) assert.equal(got,expected,[file,name,x,y,i].join(" "));
            }
            offset += 8 * stride;
        }
    }
    console.log(file, "passed all integer widths");
}
