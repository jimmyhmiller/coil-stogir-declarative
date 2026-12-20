const std = @import("std");
const lir = @import("lir");
const layout = @import("layout");
const B = @import("builtins");
const G = @import("lower.zig");
const Cir = @import("cir.zig");
const V = G.Value;
const LL = lir.LowLevel;
const Control = @import("control.zig");
const Strings = @import("strings.zig");
const Checked = lir.CheckedArithmetic;

pub fn lower(g: *G, s: anytype) !void {
    const args = g.store.getLocalSpan(s.args);
    const c = g.c;
    if (s.op == .list_len) return g.put(s.target, c.load(try g.addr(G.at(args, 0)), B.list.RocList.targetFieldOffset(.length, 8)));
    if (g.store.stmtRowOrDefault(s.extra).dyn_elem_desc) return @import("dynamic.zig").list(g, s);
    const name = @tagName(s.op);
    if (std.mem.startsWith(u8, name, "str_")) return Strings.lower(g, s);
    if (std.mem.startsWith(u8, name, "list_")) return @import("lists.zig").lower(g, s);
    if (args.len == 0) return error.MissingOperand;
    const a = G.at(args, 0);
    const id = g.idxOf(a);
    const n = g.size(a);
    const signed = signedInt(id);
    switch (s.op) {
        .erased_capture_load_borrowed => c.copy(try g.addr(s.target), try g.scalar(a), g.size(s.target)),
        .bool_not => try g.put(s.target, c.cmp(.eq, try g.scalar(a), c.word(0))),
        .bool_likely, .u8_to_u16, .u8_to_u32, .u8_to_u64, .u16_to_u32, .u16_to_u64, .u32_to_u64, .u32_to_u8_wrap, .u32_to_u16_wrap, .u16_to_u8_wrap, .u64_to_u16_wrap, .u64_to_u32_wrap, .u64_to_u8_wrap => try g.put(s.target, try g.scalar(a)),
        .u8_to_str, .i8_to_str, .u16_to_str, .i16_to_str, .u32_to_str, .i32_to_str, .u64_to_str, .i64_to_str, .u128_to_str, .i128_to_str => {
            const ptr = try g.addr(a);
            _ = try g.builtinCall(.int_to_str, &.{ try g.addr(s.target), if (n == 16) c.load(ptr, 0) else try g.scalar(a), if (n == 16) c.load(ptr, 8) else c.word(0), c.word(n), c.word(@intFromBool(signed)) }, .VOID);
        },
        .u8_from_str, .u16_from_str, .u32_from_str, .u64_from_str => {
            const ls = g.layouts;
            const ret = ls.getLayout(g.idxOf(s.target));
            if (ret.tag != .tag_union) return error.ParseResult;
            const tag = ls.getTagUnionData(ret.getTagUnion().idx);
            const dst = try g.addr(s.target);
            const words = Strings.words(g, try g.addr(a), B.str.RocStr);
            const width: u32 = switch (s.op) {
                .u8_from_str => 1,
                .u16_from_str => 2,
                .u32_from_str => 4,
                .u64_from_str => 8,
                else => unreachable,
            };
            c.zero(dst, g.size(s.target));
            _ = try g.builtinCall(.int_from_str, &.{ dst, words[0], words[1], words[2], c.word(width), c.word(0), c.word(tag.discriminant_offset.get(ls.targetUsize())) }, .VOID);
        },
        else => {
            if (args.len != 2) return error.UnsupportedPrimitive;
            const b = G.at(args, 1);
            if (id == .f32 or id == .f64) return float(g, s.op, a, b, s.target);
            if (n == 16) return wide(g, s.op, a, b, s.target, signed);
            const value = try integer(g, s.op, id, n * 8, signed, try g.scalar(a), try g.scalar(b));
            try g.put(s.target, value);
        },
    }
}

fn signedInt(id: layout.Idx) bool {
    return switch (id) {
        .i8, .i16, .i32, .i64, .i128, .dec => true,
        else => false,
    };
}
fn predicate(op: LL, signed: bool) ?Cir.Predicate {
    return switch (op) {
        .num_is_eq => .eq,
        .num_is_lt => if (signed) .slt else .ult,
        .num_is_lte => if (signed) .sle else .ule,
        .num_is_gt => if (signed) .sgt else .ugt,
        .num_is_gte => if (signed) .sge else .uge,
        else => null,
    };
}
fn integer(g: *G, op: LL, id: layout.Idx, bits: u32, signed: bool, x: V, y: V) !V {
    const c = g.c;
    if (predicate(op, signed)) |pred| return c.cmp(pred, x, y);
    if (Checked.classify(op)) |entry| {
        if (entry.mode == .crash_on_overflow or entry.mode == .overflows) {
            const flag: Cir.Op = switch (entry.operation) {
                .add => .ADDO,
                .sub => .SUBO,
                .mul => .MULO,
            };
            const bad = c.emit(flag, .I64, x, y, .none, bits, @intFromBool(signed));
            if (entry.mode == .overflows) return bad;
            try Control.check(g, bad, Checked.overflowMessage(op) orelse return error.NoOverflowMessage);
        }
        return c.binary(switch (entry.operation) {
            .add => .ADD,
            .sub => .SUB,
            .mul => .MUL,
        }, x, y);
    }
    switch (op) {
        .num_bitwise_and => return c.binary(.AND, x, y),
        .num_bitwise_or => return c.binary(.OR, x, y),
        .num_bitwise_xor => return c.binary(.XOR, x, y),
        .num_shift_left_by, .num_shift_right_by, .num_shift_right_zf_by => {
            const amount = c.binary(.AND, y, c.word(bits - 1));
            const shift: Cir.Op = if (op == .num_shift_left_by) .SHL else if (signed and op == .num_shift_right_by) .ASHR else .LSHR;
            return c.binary(shift, if (shift == .LSHR) c.ext(x, bits, false) else x, amount);
        },
        .num_div_by_checked, .num_div_trunc_by_checked, .num_rem_by_checked => {
            try Control.check(g, c.cmp(.eq, y, c.word(0)), Checked.zeroDenominatorMessage(op, id) orelse return error.NoDivideMessage);
            if (op == .num_rem_by_checked) return c.binary(if (signed) .SREM else .UREM, x, y);
            if (signed) {
                const low = c.int(@as(i64, -1) << @intCast(bits - 1));
                const bad = c.binary(.AND, c.cmp(.eq, x, low), c.cmp(.eq, y, c.int(-1)));
                try Control.check(g, bad, Checked.overflowMessage(op) orelse return error.NoOverflowMessage);
            }
            return c.binary(if (signed) .SDIV else .UDIV, x, y);
        },
        else => return error.IntegerPrimitive,
    }
}

fn float(g: *G, op: LL, a: G.Local, b: G.Local, t: G.Local) !void {
    const c = g.c;
    const ty: Cir.Type = if (g.idxOf(a) == .f32) .F32 else .F64;
    const x = c.read(ty, try g.addr(a), 0, g.size(a), false);
    const y = c.read(ty, try g.addr(b), 0, g.size(b), false);
    if (predicate(op, true)) |pred| return g.put(t, c.emit(.FCMP, .I64, x, y, .none, @backingInt(pred), 0));
    const opcode: Cir.Op = switch (op) {
        .num_float_add => .FADD,
        .num_float_sub => .FSUB,
        .num_float_mul => .FMUL,
        .num_div_by => .FDIV,
        else => return error.FloatPrimitive,
    };
    c.store(try g.addr(t), 0, c.emit(opcode, ty, x, y, .none, 0, 0), g.size(t));
}

fn wide(g: *G, op: LL, a: G.Local, b: G.Local, t: G.Local, signed: bool) !void {
    const c = g.c;
    const p = try g.addr(a);
    const q = try g.addr(b);
    const lo = c.load(p, 0);
    const other_lo = c.load(q, 0);
    const hi = c.load(p, 8);
    const other_hi = c.load(q, 8);
    if (predicate(op, signed)) |pred| {
        const same = c.cmp(.eq, hi, other_hi);
        const low = c.cmp(predicate(op, false).?, lo, other_lo);
        try g.put(t, c.select(same, low, c.cmp(pred, hi, other_hi)));
        return;
    }
    const api = @import("base").LowLevelBuiltins;
    if (op == .num_div_trunc_by_checked or op == .num_div_by_checked or op == .num_rem_by_checked) {
        const rem = op == .num_rem_by_checked;
        const dst = try g.addr(t);
        try Control.check(g, c.cmp(.eq, c.binary(.OR, other_lo, other_hi), c.word(0)), Checked.zeroDenominatorMessage(op, g.idxOf(a)) orelse return error.NoDivideMessage);
        if (signed) {
            const lowest = c.binary(.AND, c.cmp(.eq, lo, c.word(0)), c.cmp(.eq, hi, c.word(1 << 63)));
            const neg_one = c.cmp(.eq, c.binary(.AND, other_lo, other_hi), c.int(-1));
            const exceptional = c.binary(.AND, lowest, neg_one);
            if (rem) {
                const skip = c.block();
                const call = c.block();
                c.zero(dst, 16);
                c.condBr(exceptional, skip, call);
                c.position(call);
                _ = try g.builtinCall(api.i128DivRem(true, false), &.{ dst, c.ptr(dst, 8), lo, hi, other_lo, other_hi }, .VOID);
                c.br(skip);
                c.position(skip);
                return;
            }
            try Control.check(g, exceptional, Checked.overflowMessage(op) orelse return error.NoOverflowMessage);
        }
        _ = try g.builtinCall(api.i128DivRem(rem, !signed), &.{ dst, c.ptr(dst, 8), lo, hi, other_lo, other_hi }, .VOID);
        return;
    }
    const entry = Checked.classify(op) orelse return error.WidePrimitive;
    if (entry.operation == .mul and (entry.mode == .overflows or entry.mode == .crash_on_overflow)) {
        const dst = if (entry.mode == .overflows) c.slot(16, 16) else try g.addr(t);
        const flag = try g.builtinCall(api.checkedMul128(!signed), &.{ dst, c.ptr(dst, 8), lo, hi, other_lo, other_hi }, .I64);
        if (entry.mode == .overflows) return g.put(t, flag);
        return Control.check(g, flag, Checked.overflowMessage(op) orelse return error.NoOverflowMessage);
    }
    const x = c.read(.I128, p, 0, 16, false);
    const y = c.read(.I128, q, 0, 16, false);
    const code: Cir.Op = switch (entry.operation) {
        .add => .ADD,
        .sub => .SUB,
        .mul => .MUL,
    };
    const result = c.emit(code, .I128, x, y, .none, 0, 0);
    if (entry.mode == .overflows or entry.mode == .crash_on_overflow) {
        const high = c.emit(.HI, .I64, result, .none, .none, 0, 0);
        const bad = if (signed) blk: {
            const first = c.binary(.XOR, hi, high);
            const second = c.binary(.XOR, other_hi, if (code == .ADD) high else hi);
            break :blk c.cmp(.slt, c.binary(.AND, first, second), c.word(0));
        } else blk: {
            const low = c.emit(.LO, .I64, result, .none, .none, 0, 0);
            const less: Cir.Predicate = if (code == .ADD) .ult else .ugt;
            break :blk c.select(c.cmp(.eq, high, hi), c.cmp(less, low, lo), c.cmp(less, high, hi));
        };
        if (entry.mode == .overflows) return g.put(t, bad);
        try Control.check(g, bad, Checked.overflowMessage(op) orelse return error.NoOverflowMessage);
    }
    c.store(try g.addr(t), 0, result, 16);
}
