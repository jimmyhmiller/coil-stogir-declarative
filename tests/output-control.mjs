import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

for (const path of process.argv.slice(2)) {
  const {instance: {exports: e}} = await WebAssembly.instantiate(readFileSync(path));
  const stack = e.__stack_pointer;
  const initial = stack.value;
  if (e.guard_pair) {
    for (const test of [e.guard_pair, e.shared_pair]) {
      assert.equal(test(0n), 12n);
      assert.equal(test(1n), 37n);
      for (const x of [7n, -1n, 1n << 32n]) assert.throws(() => test(x), WebAssembly.RuntimeError);
    }
  }
  if (e.check_control) {
    const code = e.check_control();
    assert.equal(code, 0, path + ' returned ' + code);
  } else {
    const hi = 2n**63n - 1n, lo = -hi-1n;
    const list = [hi,lo,0n,1n,-1n,-128n,2147483648n,-2147483648n,262145n,lo+1n];
    assert.equal(e.closed_one(7n), 12n);
    assert.equal(e.closed_other(-3n), 12n);
    assert.equal(e.closed_other(hi), 37n);
    for (const n of [0n, 1n, 2n, 3n]) {
      assert.equal(e.closed_table(n), n % 2n ? 37n : 12n);
      if (n < 2n) assert.equal(e.closed_pair(n), e.closed_table(n));
    }
    assert.deepEqual([hi, 7n, lo+1n].map(x => e.closed_sparse(x)), [12n, 37n, 12n]);
    const close = [0n, 3n, 1n, 5n, 4n, 8n].map(x => hi-x);
    for (const [func, keys] of [[e.dense, close], [e.sparse, list]]) {
      for (const x of keys) for (const d of [-1n, 0n, 1n, 2n**32n, -(2n**32n)]) {
        const k = BigInt.asIntN(64, x + d);
        const n = keys.indexOf(k);
        assert.equal(func(k), n < 0 ? 93n : n % 2 ? 37n : 12n);
      }
    }
    for (let i = 0n; i <= 2048n; i++) {
      assert.equal(e.rotate_three(i % 59n, 31n, 32n, 33n), 31n + (i%59n)%3n);
      assert.equal(e.rooms(i + 16n, i), 4n*i + 16n);
      assert.equal(e.reuse_slot(i), i*2n + 23n);
      assert.equal(stack.value, initial);
    }
    for (const i of [0n, 1n, 2n, 3n, 4n, -1n, 1n << 43n]) {
      assert.equal(e.edge_order(i, 17n, 6n), i ? 16n : -16n);
      assert.equal(e.edge_address(i, 17n, 6n), [17n, 6n, 34n, 23n][Number(i)] ?? 15n);
    }
    assert.equal(e.countdown(1000000n, 42n), 500000500042n);
  }
  assert.equal(stack.value, initial);
  // Direct code must reject stack exhaustion and wrap *before* publishing
  // an invalid stack pointer. LLVM does not check the stack limit.
  if (!e.check_control || e.rooms) {
    // Taking the entire address range would return null with --stack-first.
    // Crossing the lower bound must trap in either linker layout.
    const available = BigInt(initial) - BigInt(e.__stack_low?.value ?? 0);
    for (const size of [-1n, BigInt(initial), available + 1n, 1n << 50n]) {
      assert.throws(() => e.rooms(size, 0n), WebAssembly.RuntimeError);
      assert.equal(stack.value, initial);
    }
  }
  console.log(path, 'control flow, dynamic stack and 1,000,000 tail calls passed');
}
