import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

for (const path of process.argv.slice(2)) {
  const {instance: {exports: e}} = await WebAssembly.instantiate(readFileSync(path));
  const sp = e.__stack_pointer;
  const initial = sp.value;
  const ptr = value => typeof initial === 'bigint' ? value : Number(value);
  const low = e.__stack_low ? BigInt(e.__stack_low.value) : 1040n;
  // The 33-byte slot takes a 48-byte frame, rounded down to 256 bytes
  // after subtraction. A frame may never have the null address.
  const floor = (low > 0n ? low + 255n : 256n) & -256n;
  const threshold = floor + 48n;
  for (const size of [0n, 1n, 16n, 47n, threshold - 16n, threshold - 1n]) {
    sp.value = ptr(size);
    assert.throws(() => e.frame_address(), WebAssembly.RuntimeError, path);
    assert.equal(sp.value, ptr(size), path + ' changed sp on exhaustion');
  }
  for (const extra of [0n, 1n, 16n, 255n, 256n, 512n]) {
    sp.value = ptr(threshold + extra);
    assert.equal(e.frame_address(), floor + (extra & -256n) + 25n, path);
    assert.equal(sp.value, ptr(threshold + extra), path);
  }
  // Exercise address bits above the signed 32-bit boundary without
  // dereferencing the address or passing it to the host as a pointer.
  sp.value = ptr(0xf0000100n);
  assert.equal(e.frame_address(), 0xf0000019n, path);
  sp.value = initial;
  for (const x of [0n, -1n, 1n << 34n, (1n << 63n) - 1n]) {
    assert.equal(e.frame_mix(x), BigInt.asIntN(64, x + 1n), path);
    assert.equal(sp.value, initial, path);
  }
}
