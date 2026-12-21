import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

for (const path of process.argv.slice(2)) {
  const bytes = readFileSync(path);
  const calls = [];
  const { instance: { exports: e } } = await WebAssembly.instantiate(bytes, {
    host: { echo(x) { calls.push(x); return x; } },
  });
  assert.equal(typeof e.choose, "function");
  assert.equal("choose_impl" in e, false);
  const values = [null, undefined, false, -0, NaN, 1.125, -9n, 'test', {}, () => 7, Symbol('opaque')];
  for (const a of values) for (const b of values) {
    for (const k of [0n, 1n, 2n, -1n, 1n << 48n]) {
      assert.equal(e.choose(k, a, b), k ? a : b);
      assert.equal(e.route(k, a, b), k ? a : b);
    }
    for (let n = 0; n < 16; n++) {
      calls.length = 0;
      const result = e.chain(BigInt(n), a, b);
      assert.equal(calls.length, n * 2);
      let previous = null;
      for (let i = n, pos = 0; i; i--) {
        const current = i & 1 ? a : b;
        assert.equal(calls[pos++], current);
        assert.equal(calls[pos++], previous);
        if (n & 2) previous = current;
      }
      assert.equal(result, previous);
    }
  }
  console.log(path, '3,146 host-reference cases passed');
}
