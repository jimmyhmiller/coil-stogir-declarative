import assert from "node:assert/strict";
import {readFileSync} from "node:fs";

const {instance} = await WebAssembly.instantiate(readFileSync(process.argv[2]), {});
const {memory, write_and_read, write_other_domain} = instance.exports;
const data = new DataView(memory.buffer);
let x = 0x412554bbfde51n;
for (let i = 0; i < 65536; ++i) {
    const w = BigInt.asUintN(16, x + 1n);
    data.setBigUint64(128, -1n, true);
    data.setBigUint64(144, 0n, true);
    assert.equal(write_and_read(128n, 144n, x), w);
    assert.equal(data.getBigUint64(128, true), 0xffffffffffff0000n | w);
    assert.equal(data.getBigUint64(144, true), x);
    assert.equal(write_other_domain(128n, 128n, x), BigInt.asUintN(16, x));
    assert.equal(write_other_domain(128n, 144n, x), 7n);
    x = BigInt.asUintN(64, x * 6364136223846793005n + 1442695040888963407n);
}
