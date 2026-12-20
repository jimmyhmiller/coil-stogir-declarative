// Layout-aware materialization of fixed-size LIR values. Field indices in
// LIR are semantic. Storage order is owned entirely by Roc's layout store.
const std = @import("std");
const layout = @import("layout");
const lir = @import("lir");
const builtins = @import("builtins");
const Dynamic = @import("dynamic.zig");
const G = @import("lower.zig");
const Local = G.Local;
const V = G.Value;
const Str = builtins.str.RocStr;
const List = builtins.list.RocList;

pub fn literal(g: *G, target: Local, value: lir.LiteralValue) !void {
    const c = g.c;
    const dst = try g.slot(target);
    switch (value) {
        .i64_literal => |l| try g.put(target, c.int(l.value)),
        .i128_literal => |id| c.store(dst, 0, c.wide(@bitCast(g.store.stmtRow(id).value)), 16),
        .dec_literal => |l| c.store(dst, 0, c.wide(@bitCast(l)), 16),
        .f32_literal => |l| c.store(dst, 0, c.word(@as(u32, @bitCast(l))), 4),
        .f64_literal => |l| c.put(dst, 0, c.word(@bitCast(l))),
        .str_literal => |l| try text(g, dst, l, null),
        .bytes_literal => |l| try text(g, dst, l.bytes, l.len),
        .proc_ref => |pid| c.put(dst, 0, c.symbol(try g.frag.proc(pid))),
        .static_data => |s| {
            const n = g.size(target);
            if (n > 0) c.copy(dst, c.symbol(try g.frag.constant(s.id)), n);
        },
    }
}

fn text(g: *G, dst: V, l: lir.LIR.StrLiteral, list_len: ?u32) !void {
    const c = g.c;
    const data = g.store.getStringLiteral(l);
    const backing = g.store.getStringLiteralBacking(l);
    const bytes = Str.word_count * 8;
    if (list_len == null and backing.len < bytes) {
        var small: [bytes]u8 = @splat(0);
        @memcpy(small[0..data.len], data);
        small[Str.targetFlagByteOffset(8)] = Str.small_str_flag | @as(u8, @intCast(data.len));
        for (0..Str.word_count) |i| c.put(dst, @intCast(8 * i), c.word(std.mem.readInt(u64, small[8 * i ..][0..8], .little)));
        return;
    }
    const n: u64 = if (list_len) |len| len else data.len;
    const shift = if (list_len != null) @as(u6, List.capacity_shift) else @as(u6, Str.capacity_shift);
    const empty = list_len != null and data.len == 0;
    const base = if (empty) c.word(0) else c.symbol(try g.frag.literal(l.backing));
    const whole = empty or (l.offset == 0 and data.len == backing.len);
    const cap = if (whole) c.word(n << shift) else c.binary(.OR, base, c.word(builtins.list.SEAMLESS_SLICE_TAG));
    const p = if (empty) base else c.ptr(base, l.offset);
    inline for (.{ Str, List }) |T| {
        if ((list_len == null) == (T == Str)) {
            c.put(dst, T.targetFieldOffset(.bytes, 8), p);
            c.put(dst, T.targetFieldOffset(.capacity_or_alloc_ptr, 8), cap);
            c.put(dst, T.targetFieldOffset(.length, 8), c.word(n));
        }
    }
}

fn allocate(g: *G, id: layout.Idx) !V {
    const abi = g.layouts.builtinBoxAbi(id);
    return g.builtinCall(.allocate_with_refcount, &.{
        g.c.word(abi.elem_size), g.c.word(abi.elem_alignment), g.c.word(@intFromBool(abi.contains_refcounted)),
    }, .I64);
}

pub fn move(g: *G, target: Local, value: Local) !void {
    if (g.dyn(target)) |d| return Dynamic.move(g, target, value, d.desc);
    if (g.dyn(value)) |d| return Dynamic.move(g, target, value, d.desc);
    if (g.size(target) != g.size(value)) return error.LayoutMismatch;
    g.c.copy(try g.slot(target), try g.slot(value), g.size(target));
}

pub fn product(g: *G, dst: V, id: layout.Idx, fields: lir.LocalSpan) !void {
    const c = g.c;
    const ty = g.layouts.getLayout(id);
    switch (ty.tag) {
        .zst => return,
        .box_of_zst => c.put(dst, 0, c.word(0)),
        .box => {
            const p = try allocate(g, id);
            try product(g, p, ty.getIdx(), fields);
            c.put(dst, 0, p);
        },
        .struct_ => {
            const record = ty.getStruct().idx;
            const values = g.store.getLocalSpan(fields);
            for (0..values.len) |i| {
                const local = G.at(values, i);
                const offset = g.layouts.getStructFieldOffsetByOriginalIndex(record, @intCast(i));
                const n = g.layouts.getStructFieldSizeByOriginalIndex(record, @intCast(i));
                if (n == 0) continue;
                if (n != g.size(local)) return error.FieldWidth;
                c.copy(c.ptr(dst, offset), try g.slot(local), n);
            }
        },
        else => return error.NonProduct,
    }
}
pub fn tag(g: *G, dst: V, id: layout.Idx, disc: u32, payload: ?Local) !void {
    const c = g.c;
    const ty = g.layouts.getLayout(id);
    switch (ty.tag) {
        .zst => return,
        .box_of_zst => c.put(dst, 0, c.word(0)),
        .box => {
            const p = try allocate(g, id);
            try tag(g, p, ty.getIdx(), disc, payload);
            c.put(dst, 0, p);
        },
        .scalar => c.store(dst, 0, c.word(disc), g.sizeOf(id)),
        .tag_union => {
            const info = g.layouts.getTagUnionData(ty.getTagUnion().idx);
            const off = info.discriminant_offset.get(g.layouts.targetUsize());
            if (payload) |v| {
                if (g.size(v) > g.sizeOf(id)) return error.PayloadWidth;
                c.copy(dst, try g.slot(v), g.size(v));
            }
            if (info.discriminant_size != 0) c.store(dst, off, c.word(disc), info.discriminant_size);
        },
        else => return error.NonTag,
    }
}

pub fn reference(g: *G, target: Local, ref: lir.RefOp) !void {
    const c = g.c;
    const local = ref.source;
    if (g.dyn(local)) |d| switch (ref.kind) {
        .field => return Dynamic.lower(g, target, .{ .field_addr = .{ .base = local, .desc = d.desc, .field_index = .{ .immediate = ref.index } } }),
        .tag_payload_struct => return Dynamic.lower(g, target, .{ .tag_payload_addr = .{ .base = local, .desc = d.desc, .payload_index = 0 } }),
        .local => return move(g, target, local),
        else => return error.DynamicReference,
    };
    if (g.dyn(target) != null) {
        if (ref.kind == .local) return move(g, target, local);
        return error.DynamicReference;
    }
    const n = g.size(target);
    if (n == 0) return;
    const dst = try g.slot(target);
    var src = try g.slot(local);
    var ty = g.layouts.getLayout(g.idxOf(local));
    switch (ref.kind) {
        .local, .list_reinterpret, .nominal => {
            if (n != g.size(local)) return error.ReferenceWidth;
            c.copy(dst, src, n);
            return;
        },
        else => {},
    }
    if (ty.tag == .box) {
        src = c.load(src, 0);
        ty = g.layouts.getLayout(ty.getIdx());
    }
    switch (ref.kind) {
        .field => {
            if (ty.tag != .struct_) return error.FieldSource;
            const idx = ty.getStruct().idx;
            if (g.layouts.getStructFieldSizeByOriginalIndex(idx, ref.index) != n) return error.FieldAccessWidth;
            c.copy(dst, c.ptr(src, g.layouts.getStructFieldOffsetByOriginalIndex(idx, ref.index)), n);
        },
        .discriminant => {
            if (ty.tag == .scalar) return g.put(target, try g.scalar(local));
            if (ty.tag == .zst or ty.tag == .box_of_zst) return g.put(target, c.word(0));
            if (ty.tag != .tag_union) return error.DiscriminantSource;
            const tu = g.layouts.getTagUnionData(ty.getTagUnion().idx);
            const off = tu.discriminant_offset.get(g.layouts.targetUsize());
            try g.put(target, if (tu.discriminant_size == 0) c.word(0) else c.read(.I64, src, off, tu.discriminant_size, false));
        },
        .tag_payload, .tag_payload_struct => {
            if (ty.tag != .tag_union) return error.PayloadSource;
            const tu = g.layouts.getTagUnionData(ty.getTagUnion().idx);
            const payload = g.layouts.getTagUnionVariants(tu).get(ref.variant_index).payload_layout;
            const l = g.layouts.getLayout(payload);
            if (ref.kind == .tag_payload and l.tag == .struct_) {
                const idx = l.getStruct().idx;
                if (g.layouts.getStructFieldSizeByOriginalIndex(idx, ref.index) != n) return error.PayloadFieldWidth;
                src = c.ptr(src, g.layouts.getStructFieldOffsetByOriginalIndex(idx, ref.index));
            } else if (g.sizeOf(payload) != n) return error.PayloadAccessWidth;
            c.copy(dst, src, n);
        },
        else => unreachable,
    }
}

pub fn list(g: *G, local: Local, values: lir.LocalSpan) !void {
    const c = g.c;
    const dst = try g.slot(local);
    if (values.len == 0) return c.zero(dst, @sizeOf(List));
    const info = g.layouts.builtinListAbi(g.idxOf(local));
    const data = if (info.elem_size == 0) c.word(0) else try g.builtinCall(.allocate_with_refcount, &.{
        c.word(info.elem_size * values.len), c.word(info.elem_alignment), c.word(@intFromBool(info.contains_refcounted)),
    }, .I64);
    const elems = g.store.getLocalSpan(values);
    for (0..elems.len) |i| {
        const item = G.at(elems, i);
        if (g.size(item) != info.elem_size) return error.ListElementWidth;
        if (info.elem_size != 0) c.copy(c.ptr(data, @intCast(i * info.elem_size)), try g.slot(item), @intCast(info.elem_size));
    }
    c.put(dst, List.targetFieldOffset(.bytes, 8), data);
    c.put(dst, List.targetFieldOffset(.length, 8), c.word(values.len));
    c.put(dst, List.targetFieldOffset(.capacity_or_alloc_ptr, 8), c.word(@as(u64, values.len) << List.capacity_shift));
}
