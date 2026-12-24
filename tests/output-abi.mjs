// The host, independent of the emitter, checks the WebAssembly C ABI
// directly. For linked modules the exact same tests run from C.
import fs from 'node:fs';
import assert from 'node:assert/strict';

const [file, mode] = process.argv.slice(2);
const bytes = fs.readFileSync(file);
if (mode === 'linked') {
  const { instance: { exports: e } } = await WebAssembly.instantiate(bytes);
  const before = e.__stack_pointer.value;
  assert.equal(e.check_abi(), 0, file);
  assert.equal(e.__stack_pointer.value, before);
} else {
  let e;
  const memory = () => new DataView(e.memory.buffer);
  const args = {
    host_byte(n) { return n & 255; }, // high bits unspecified
    host_big(out, x) {
      const view = memory();
      for (let i = 0; i < 3; i++) view.setBigInt64(Number(out) + 8*i, x + BigInt((i + 1)*10), true);
    },
    host_take(p) {
      const view = memory(), i = Number(p);
      const r = view.getBigInt64(i, true) + view.getBigInt64(i + 8, true) + view.getBigInt64(i + 16, true);
      view.setBigInt64(i, 999n, true);
      return r;
    },
    host_mix(tag, area) {
      const view = memory(), i = Number(area), wide = typeof area === 'bigint';
      if (!tag) { assert.equal(i, 0); return 11n; }
      assert.equal(i % 16, 0);
      const small = view.getInt32(i, true);
      const number = view.getFloat64(i + 8, true);
      const ptr = wide ? view.getBigUint64(i + 16, true) : view.getUint32(i + 16, true);
      return BigInt(small + number*2) + view.getBigInt64(Number(ptr), true) + view.getBigInt64(i + 24, true);
    },
  };
  ({instance: {exports: e}} = await WebAssembly.instantiate(bytes, {env: args}));
  const before = e.__stack_pointer.value;
  const addr = x => typeof before === 'bigint' ? BigInt(x) : x;
  const p = addr(192);
  assert.equal(e.advance(p), addr(195));
  const callback = e.callback();
  assert.equal(e.__indirect_function_table.get(callback)(7n), 8n);
  for (let x = -2048n; x <= 2048n; x++) {
    assert.equal(e.extended(Number(x), Number(x * 7n)), BigInt.asIntN(8, x) - BigInt.asUintN(16, x * 7n));
    assert.equal(e.widen_byte(x), BigInt.asIntN(8, x) + 1n);
    assert.equal(e.inc_byte(Number(x)), Number(BigInt.asIntN(8, x + 1n)));
    assert.equal(e.hint_byte(x), BigInt.asIntN(8, x));
    assert.equal(e.hint_indirect(x), BigInt.asIntN(8, x));
    assert.equal(e.hint_u16(x), Number(BigInt.asUintN(16, BigInt.asIntN(8, x))));
    assert.equal(e.round_trip(x), x * 4n + 70n);
    e.make_big(p, x);
    for (let i = 0; i < 3; i++) assert.equal(memory().getBigInt64(192 + 8*i, true), x + BigInt(i + 1));
    assert.equal(e.consume_big(p), x * 3n + 6n);
    assert.deepEqual(e.make_pair(x, 37n), [x + 37n, x - 37n]);
    e.make_c_pair(p, x, 37n);
    assert.equal(memory().getBigInt64(192, true), x + 37n);
    assert.equal(memory().getBigInt64(200, true), x - 37n);
    assert.equal(e.unpack(x), x * 2n);
    memory().setBigInt64(192, x, true);
    assert.equal(e.mixed_args(p, x), 2n * x + 6n);
    assert.equal(e.invoke(callback, x), x + 8n);
    let last = x;
    for (let i = x & 15n; i > 0n; i--) last = last * 3n + i;
    assert.equal(e.lends_on(x & 15n, p), last);
    assert.equal(e.lends_onward(x & 15n, p), last);
    assert.equal(e.keeps_on(x & 15n, p), last);
    assert.equal(e.keeps_onward(x & 15n, p), last);
    assert.equal(e.keeps_inside(x & 15n, p), last);
    assert.equal(e.lends_hinted(x & 15n, p), last);
    assert.equal(e.keeps_hinted(x & 15n, p), last);
    assert.equal(e.lends_often(100n, x), x + 5050n);
    assert.equal(e.__stack_pointer.value, before);
  }
}
console.log(file, '4,097 ABI rows passed');
