// The ABI checks must hold for physical calls and inlined operations.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const [, , arch, ...paths] = process.argv;
const addr = arch === "wasm64" ? BigInt : Number;
const widths = [1, 8, 8, 16, 16, 32, 32];
const env = Object.fromEntries(widths.map((_, i) => [`receive_${i}`, x => Number(BigInt.asIntN(32, x))]));
for (let i = 1; i < widths.length; i++) env[`send_${i}`] = x => BigInt(x);
let linked = false, llvm = false;
for (const path of paths) {
    if (path === "--linked") { linked = true; continue; }
    if (path === "--llvm") { linked = llvm = true; continue; }
    const { instance: { exports: e } } = await WebAssembly.instantiate(readFileSync(path), { env });
    // A stack-first link can reserve the entire initial memory. Grow once
    // so the test data stays outside the stack and end stays out of bounds.
    e.memory.grow(addr(1));
    const end = e.memory.buffer.byteLength;
    new Uint8Array(e.memory.buffer).set([128, 41, 96], end-3);
    const left = addr(end-3), right = addr(end-1);
    assert.equal(e.same_load(left, right), 256n, path);
    assert.equal(e.other_load(left, right), 224n, path);
    assert.equal(e.other_load(left, left), 256n, path);
    assert.equal(e.volatile_load(left, right), 256n, path);
    assert.equal(e.signed_load(left, right), 0n, path);
    assert.equal(e.offset_load(left, right), 169n, path);
    assert.throws(() => e.other_load(left, addr(end)), WebAssembly.RuntimeError);
    assert.throws(() => e.offset_load(right, left), WebAssembly.RuntimeError);
    const mem = new DataView(e.memory.buffer);
    for (const x of [0n, 0x12c8230151f65b48n, -93n]) {
        const y = BigInt.asIntN(64, x * 234568917n + 113n);
        const field = n => BigInt.asIntN(24, n >> 16n);
        const across = BigInt.asIntN(24, ((x >> 56n) & 255n) | (y << 8n));
        mem.setBigInt64(end - 192, 15n, true);
        for (let k = 0; k < 10; k++) {
            const last = k === 6 ? 0n : k === 1 ? BigInt.asUintN(32, y) : y;
            const expected = BigInt.asIntN(64, x + last + (k === 9 ? 15n : 0n));
            assert.equal(e["clear_" + k](addr(end - 224), x, y), expected, path + " clear " + k);
        }
        for (let k = 0; k < 9; k++) {
            const expected = k === 2 ? across : field(y) + (k === 8 ? field(x) : 0n);
            assert.equal(e["record_" + k](x, y), expected, path + " record " + k);
        }
    }
    {
        const p = addr(end - 80), q = addr(end - 64);
        const a = -0x5337ac83980071n, b = 0x831726a0b1n;
        for (let k = 0; k < 7; k++) {
            const read = e["guarded_read_" + k];
            for (const other of [p, q]) {
                mem.setBigInt64(end - 72, a, true);
                mem.setBigInt64(end - 56, b, true);
                assert.equal(read(p, other, -1n), a);
                const x = k === 1 && other !== p ? b : a;
                const y = k === 2 && other === p ? 11n : k === 4 ? BigInt.asUintN(32, a) : a;
                assert.equal(read(p, other, 11n), x + y, path + " guarded read " + k);
            }
        }
        assert.equal(e.read_join(p, 1n), a + a);
        assert.equal(e.read_join(p, 0n), a);
        for (const x of [a, b]) {
            for (const n of [-10n, 13n]) {
                for (const other of [p, q]) {
                    mem.setBigInt64(end - 72, x, true);
                    mem.setBigInt64(end - 56, b, true);
                    const y = other === p ? x : b;
                    assert.equal(e.after_arm_0(p, other, n), x + x + (x < 0n ? n : 0n));
                    assert.equal(e.after_arm_1(p, other, n), x + (n < 0n ? x + n : y));
                    const after = other === p && x < 0n ? n : x;
                    assert.equal(e.after_arm_2(p, other, n), after + after + (x < 0n ? n : 0n));
                    assert.equal(mem.getBigInt64(end - 72, true), after);
                }
            }
        }
        if (!llvm) {
            // A wrapping load succeeds. The following byval check must
            // still trap on the nonwrapping effective address.
            const wrapped = addr(-8);
            assert.equal(e.guarded_read_5(wrapped, q, -1n), mem.getBigInt64(0, true));
            assert.throws(() => e.guarded_read_5(wrapped, q, 0n), WebAssembly.RuntimeError);
        }
    }
    for (const size of [4, 8]) {
        for (const x of [-0, 0, 1.5, Infinity, NaN, -Math.PI]) {
            const expected = size === 4 ? Math.fround(x) : x;
            assert.equal(e["after_fp_" + size](addr(end - 48), x), expected, path);
            assert.equal(mem["getFloat" + (size * 8)](end - 45, true), expected, path);
        }
    }
    for (let i = 0; i < 9; i++) {
        const field = e["after_" + i], off = i === 6 || i === 7 ? 7 : 0;
        const value = -0x7110f77b9a010709n;
        mem.setBigInt64(end - 32, 5n, true);
        mem.setBigInt64(end - 17, 0n, true);
        const got = field(addr(end - 24), addr(end - 32), value);
        const written = i === 5 ? 17n : value;
        const expected = [value, 5n, value, value, BigInt.asUintN(32, value), 17n,
                          value, value, BigInt.asUintN(64, value) >> 56n];
        assert.equal(got, expected[i], path);
        assert.equal(mem.getBigInt64(end - 24 + off, true), written, path);
    }
    if (e.memory.buffer instanceof SharedArrayBuffer) continue;
    for (const n of [0n, 1n, -1n, 0x100000000n, 0x7fffffffffffffffn])
        assert.equal(e.guard_4(n), BigInt.asIntN(64, (n === 0n ? -99n : n) + 11n), path);
    const log = Number(e.membership_trace.value);
    const min = -(1n << 63n), max = -min - 1n;
    for (const x of [min, -1n, 0n, 1n, 2n, 3n, 65n, 66n, max])
        assert.equal(e.member_edges(x), BigInt(x === 1n || x === 2n), path + " parallel edges " + x);
    for (let k = 0; k < 12; k++) {
        const first = k === 2 ? -1n : k === 3 ? min : k === 4 ? max - 63n : 0n;
        const offsets = k === 2 ? [0n, 1n, 2n, 3n] : k === 5 ? [0n, 8n, 8n, 9n] :
                        k === 6 ? [0n, 8n, 9n, 64n] : k === 7 ? [-1n, 0n, 1n, max] : [0n, 8n, 9n, 63n];
        const keys = offsets.map(i => i + first);
        const probes = new Set([min, max, ...keys]);
        for (let i = -80n; i <= 144n; i++) probes.add(BigInt.asIntN(64, first + i));
        for (const n of probes) {
            const v = k === 9 ? BigInt.asIntN(8, n) : n;
            const match = keys.slice(0, 3).includes(v);
            const expected = k === 10 && !match ? v : BigInt(keys.includes(v) !== (k === 1));
            mem.setBigInt64(log, -711n, true);
            assert.equal(e["classify_" + k](n), expected, path + " membership " + k + "/" + n);
            assert.equal(mem.getBigInt64(log, true), k === 8 && !match ? n : -711n);
        }
    }
    for (let mode = 0; mode < 4; mode++) {
        const f = e["guard_" + mode], bad = addr(end);
        for (const n of [-4097n, -1n, 0n, 12n, 0x7fffffffffffffffn]) {
            let expected = n < 0n ? (mode === 0 ? n : n + 128n) : (mode === 1 ? n : 96n);
            if (mode === 2) expected = BigInt.asIntN(8, expected);
            if (mode === 3) expected++;
            const a = n < 0n && mode !== 0 ? left : bad;
            const b = n >= 0n && mode !== 1 ? right : bad;
            assert.equal(f(a, b, n), BigInt.asIntN(64, expected + 11n), path);
            if (a !== bad || b !== bad) assert.throws(() => f(bad, bad, n), WebAssembly.RuntimeError);
        }
    }
    for (const x of [0n, 1n, 2n, -1n, -2n, 256n, 0x8000n, 0x80010081n, 0xffff_ffff_0000_0000n]) {
        const arg = BigInt.asIntN(64, x);
        assert.equal(e.predicate(arg), arg > 0n ? 100n : arg, path);
        for (const [i, bits] of widths.entries()) {
            const value = (i % 2 ? BigInt.asIntN : BigInt.asUintN)(bits, arg);
            const exported = Number(BigInt.asIntN(32, value));
            const label = path + " input " + x + " signature " + i;
            if (i !== 0) {
                assert.equal(e["incoming_" + i](Number(BigInt.asIntN(32, arg))), value, label);
                assert.equal(e["outgoing_" + i](arg), BigInt(exported), label);
            }
            assert.equal(e["convert_" + i](arg), exported, label);
            assert.equal(e["indirect_" + i](arg), value, label);
            assert.equal(e["forward_" + i](arg), exported, label);
            assert.equal(e["via_table_" + i](arg), exported, label);
            assert.equal(e[`observe_${i}`](arg), value + (value ? 5n : -7n), path);
            assert.equal(e[`receive_edge_${i}`](arg), value || 91n, path);
            assert.equal(e[`roundtrip_${i}`](arg), value, path);
        }
    }
    assert.equal(e.interposed(100n), linked ? 1n : 107n, path);
    for (const x of [21n, -1n, 0n, 0x7fffffffffffffffn]) {
        assert.equal(e.nested_pair(x, -13n), BigInt.asIntN(64, x * x - 169n), path);
        for (const y of [0n, -4n, 0x815661de11n, 0x0013714556n]) {
            const field = BigInt.asIntN(24, y >> 16n);
            const cross = BigInt.asIntN(24, (y << 8n) | (BigInt.asUintN(64, x) >> 56n));
            assert.equal(e.within(x, y), field, path);
            assert.equal(e.marked(x, y), field, path);
            assert.equal(e.crossing(x, y), cross, path);
        }
    }
    const sp = e.__stack_pointer.value;
    const bytes = new Uint8Array(e.memory.buffer);
    const at = end - 13;
    const p = addr(at);
    for (const value of [0, 0x7ff0, 0x8020, 0x138842, 0xffffff]) {
        bytes.set([value, value >> 8, value >> 16], at + 1);
        const original = bytes.slice(at);
        for (let x = -258n; x <= 258n; x++) {
            const expected = BigInt.asIntN(16, BigInt(value) + BigInt.asIntN(8, x)) + 9n;
            assert.equal(e.read_field(p, x), expected, path);
            const other = BigInt.asIntN(16, BigInt(value) + BigInt.asIntN(8, x + 1n));
            assert.equal(e.nested_field(p, x), expected - 9n + other, path);
            assert.equal(e.touch_field(p, x), expected, path);
            assert.equal(e.compare_address(p, x), 9n, path);
        }
        assert.deepEqual(bytes.subarray(at), original, path);
        assert.equal(e.__stack_pointer.value, sp, path);
    }
    const last = 0x83f7128d13015542n;
    bytes[at + 4] = 0;
    new DataView(bytes.buffer).setBigUint64(at + 5, last, true);
    assert.equal(e.pass_last_13(p), BigInt.asIntN(64, last), path);
    assert.equal(e.pass_last_14(addr(at - 1)), BigInt.asIntN(64, last << 8n), path);
    assert.equal(e.final_field_0(p), BigInt.asIntN(64, last), path);
    assert.equal(e.final_field_1(p), BigInt.asIntN(64, 2n * last), path);
    assert.equal(e.final_field_2(p), last >> 40n, path);
    for (const n of [0, 1, 127, 255]) {
        for (const snapshot of [false, true]) {
            bytes[at] = n;
            const next = (n + 1) & 255;
            const invoke = snapshot ? e.snapshot_then_write : e.write_then_read;
            assert.equal(invoke(p), BigInt(n + next + (snapshot ? n : 0)), path);
            assert.equal(bytes[at], next, path);
        }
    }
    for (const [k, call] of [e.discard_word, e.discard_wide].entries()) {
        const x = 0xff1199679812n + BigInt(k);
        assert.equal(call(p, x), x, path);
        assert.equal(new DataView(bytes.buffer).getBigInt64(at, true), x, path);
    }
    const q = addr(at - 16);
    bytes[at] = 10;
    bytes[at - 16] = 50;
    assert.equal(e.alternate(1000000n, p, q, p), 10n, path);
    assert.equal(e.alternate(1000001n, p, q, p), 50n, path);
    assert.equal(e.identity(1n, p, q, p), 0n, path);
    assert.equal(e.modify(4n, p, q, p), 12n, path);
    assert.equal(bytes[at], 11, path);
    assert.equal(bytes[at - 16], 50, path);
    // Only the first frame may write through the incoming addresses.
    bytes[at] = 10;
    assert.equal(e.modify_edge(4n, p, q, p), 12n, path);
    assert.equal(bytes[at], 11, path);
    assert.equal(bytes[at - 16], 50, path);
    bytes[at] = 10;
    assert.equal(e.modify_edge(1n, p, q, addr(0)), 11n, path);
    assert.equal(bytes[at], 10, path);
    assert.equal(bytes[at - 16], 11, path);
    assert.equal(e.__stack_pointer.value, sp, path);
    // LLVM byval requires a complete source object. The direct emitter
    // additionally checks its full range, even for omitted copies.
    if (llvm) continue;
    const wrapped = mem.getBigInt64(6, true);
    assert.equal(e.after_6(addr(-1), p, 23n), 23n);
    assert.throws(() => e.after_7(addr(-1), p, 42n), WebAssembly.RuntimeError);
    assert.equal(mem.getBigInt64(6, true), 42n);
    mem.setBigInt64(6, wrapped, true);
    assert.equal(e.discard_guard(p, addr(end), -1n), -1n);
    assert.throws(() => e.discard_guard(p, addr(end), 1n), WebAssembly.RuntimeError);
    bytes[end - 1] = 42;
    assert.throws(() => e.snapshot_then_write(addr(end - 1)), WebAssembly.RuntimeError);
    assert.equal(bytes[end - 1], 42, path);
    assert.throws(() => e.pass_last_13(addr(-1)), WebAssembly.RuntimeError);
    assert.throws(() => e.pass_last_14(p), WebAssembly.RuntimeError);
    for (let i = 0; i < 3; i++) {
        const field = e["final_field_" + i];
        assert.throws(() => field(addr(at + 1)), WebAssembly.RuntimeError);
        assert.throws(() => field(addr(-1)), WebAssembly.RuntimeError);
    }
    assert.throws(() => e.alternate(1n, p, addr(at + 1), p), WebAssembly.RuntimeError);
    // The load only consumes bytes 1..3 but the byval source is 13 bytes.
    assert.throws(() => e.read_field(addr(at + 1), 0n), WebAssembly.RuntimeError);
    assert.throws(() => e.read_field(addr(-1), 0n), WebAssembly.RuntimeError);
    assert.throws(() => e.nested_field(addr(at + 1), 0n), WebAssembly.RuntimeError);
}
