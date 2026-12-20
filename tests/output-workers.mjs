// Four independent instances update the same linear memory. Start the
// workers together and verify both the aggregate and every old value.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { Worker, isMainThread, parentPort, workerData } from 'node:worker_threads';

const count = 25000;
const workers = 4;
if (isMainThread) {
  const module = new WebAssembly.Module(fs.readFileSync(process.argv[2]));
  const wide = process.argv[3] === '64';
  const memory = new WebAssembly.Memory({ address: wide ? 'i64' : 'i32',
    initial: wide ? 32n : 32, maximum: wide ? 256n : 256, shared: true });
  const control = new Int32Array(memory.buffer, 0, 1);
  const calls = Array.from({length: workers}, () => new Promise((resolve, reject) => {
    const worker = new Worker(new URL(import.meta.url), {workerData: {module, memory, wide}});
    worker.on('message', m => {
      if (m === 'ready') {
        if (Atomics.add(control, 0, 1) + 1 === workers) Atomics.notify(control, 0);
      } else resolve(m);
    });
    worker.on('error', reject);
    worker.on('exit', status => { if (status !== 0) reject(new Error('worker exit ' + status)); });
  }));
  const previous = (await Promise.all(calls)).flat().sort((a, b) => a - b);
  assert.equal(previous.length, workers * count);
  for (let i = 0; i < previous.length; i++) assert.equal(previous[i], i);
  const values = new BigUint64Array(memory.buffer, 64, 2);
  assert.equal(values[0], BigInt(workers * count));
  assert.equal(values[1], BigInt(workers * count - 1));
  console.log(process.argv[2], previous.length, 'concurrent atomic adds and CAS maxima passed');
} else {
  const {module, memory, wide} = workerData;
  const {exports: e} = new WebAssembly.Instance(module, {env: {memory}});
  const control = new Int32Array(memory.buffer, 0, 1);
  const previous = [];
  parentPort.postMessage('ready');
  for (;;) {
    const n = Atomics.load(control, 0);
    if (n >= workers) break;
    Atomics.wait(control, 0, n, 10000);
  }
  for (let i = 0; i < count; i++) {
    const old = e.op8_0(wide ? 64n : 64, 1n, 0n);
    previous.push(Number(old));
    e.op8_8(wide ? 72n : 72, old, 0n);
  }
  parentPort.postMessage(previous);
}
