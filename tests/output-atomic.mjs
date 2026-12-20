// Results are zero-extended, including signed min/max. Neighbouring bytes
// must survive every access. Check atomics and private lowering identically.
import fs from "node:fs";
import assert from "node:assert/strict";

const [file, mode] = process.argv.slice(2);
const { instance: { exports: e } } = await WebAssembly.instantiate(fs.readFileSync(file));
const wide = typeof e.__heap_base.value === "bigint";
const ptr = x => wide ? BigInt(x) : x;
assert.equal(e.memory.buffer instanceof SharedArrayBuffer, mode === "shared", "sharing contract");
const data = new DataView(e.memory.buffer);
const at = 64;
let rows = 0;
let seed = 0x123456789abcdefn;
function word() {
  seed = BigInt.asUintN(64, seed * 6364136223846793005n + 1442695040888963407n);
  return seed;
}

for (const size of [1, 2, 4, 8]) {
  const bits = size * 8;
  const mask = BigInt.asUintN(bits, -1n);
  const signed = x => BigInt.asIntN(bits, x);
  for (let k = 0; k < 13; k++) {
    const run = e["op" + size + "_" + k];
    assert.ok(run);
    for (let i = 0; i < 256; i++) {
      const value = word(), old = value & mask;
      const arg = k === 10 && (i & 1) ? value : word();
      const x = arg & mask, y = word();
      data.setBigUint64(at, value, true);
      const next = [old + x, old - x, old & x, old | x, old ^ x, x,
        signed(old) > signed(x) ? old : x, signed(old) < signed(x) ? old : x,
        old > x ? old : x, old < x ? old : x, old === x ? y : old, old, x][k];
      const actual = BigInt.asUintN(64, run(ptr(at), arg, y));
      assert.equal(actual, k === 12 ? x : old, "return " + size + "/" + k + "/" + i);
      assert.equal(data.getBigUint64(at, true), (value & ~mask) | (next & mask),
        "memory " + size + "/" + k + "/" + i);
      rows++;
    }
    if (size !== 1) assert.throws(() => run(ptr(at + 1), 1n, 0n), WebAssembly.RuntimeError);
  }
}
console.log(file, rows, "atomic operations and alignment traps passed");
