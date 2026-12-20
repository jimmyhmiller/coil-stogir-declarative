import {readFileSync} from "node:fs";
import assert from "node:assert/strict";

const [, , oracle, ...files] = process.argv;
const bytes = readFileSync(oracle);
const rows = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
assert.equal(bytes.length, 1577 * 8000);
for (const file of files) {
    const {instance: {exports: e}} = await WebAssembly.instantiate(readFileSync(file));
    const p = typeof e.__heap_base.value === "bigint" ? 128n : 128;
    const actual = new DataView(e.memory.buffer, 128);
    for (let pos = 0; pos < bytes.length; pos += 8000) {
        const x = rows.getBigUint64(pos,true), y = rows.getBigUint64(pos+8,true);
        let offset = pos+16;
        for (let w = 0; w <= 64; w++) {
            const name = w ? "width"+w : "arithmetic";
            e[name](p,x,y);
            const size = !w ? 38 : w % 8 ? 14 : 15;
            for (let i = 0; i < size; i++) {
                const got = actual.getBigUint64(8*i,true);
                const expected = rows.getBigUint64(offset+8*i,true);
                if (got !== expected) assert.equal(got,expected,[file,name,x,y,i].join(" "));
            }
            offset += w ? 120 : 304;
        }
    }
    console.log(file, "passed all integer widths");
}
