// The C wrappers flatten strings into (bytes, length, capacity), regardless
// of the field order chosen for the in-memory representation.
const G = @import("lower.zig");
const B = @import("builtins");
const L = @import("lir");
const V = G.Value;
const Str = B.str.RocStr;
const List = B.list.RocList;

pub fn words(g: *G, p: V, comptime T: type) [3]V {
    const c = g.c;
    return .{
        c.load(p, T.targetFieldOffset(.bytes, 8)),
        c.load(p, T.targetFieldOffset(.length, 8)),
        c.load(p, T.targetFieldOffset(.capacity_or_alloc_ptr, 8)),
    };
}

pub fn mode(g: *G, unique: u64, bit: u64) V {
    const m = B.utils.UpdateMode;
    return g.c.word(@backingInt(if (unique & bit != 0) m.InPlace else m.Immutable));
}

pub fn payload(g: *G, idx: @import("layout").Idx) @import("layout").Idx {
    const l = g.layouts.getLayout(idx);
    if (l.tag != .struct_) return idx;
    const data = g.layouts.getStructData(l.getStruct().idx);
    const fields = g.layouts.struct_fields.sliceRange(data.getFields());
    return if (fields.len == 1 and fields.get(0).index == 0) fields.get(0).layout else idx;
}

fn utf8(g: *G, target: G.Local) !V {
    const ls = g.layouts;
    const c = g.c;
    const ret = ls.getLayout(g.idxOf(target));
    if (ret.tag != .tag_union) return error.Utf8Result;
    const info = ls.getTagUnionData(ret.getTagUnion().idx);
    const rec = ls.getLayout(payload(g, ls.getTagUnionVariants(info).get(0).payload_layout));
    if (rec.tag != .struct_) return error.Utf8Error;
    const id = rec.getStruct().idx;
    const Layout = B.dev_wrappers.StrFromUtf8Layout;
    const p = c.slot(@sizeOf(Layout), @alignOf(Layout));
    c.store(p, @offsetOf(Layout, "disc_offset"), c.word(info.discriminant_offset.get(ls.targetUsize())), 4);
    c.store(p, @offsetOf(Layout, "disc_size"), c.word(info.discriminant_size), 4);
    c.store(p, @offsetOf(Layout, "err_index_offset"), c.word(ls.getStructFieldOffsetByOriginalIndex(id, 0)), 4);
    c.store(p, @offsetOf(Layout, "err_problem_offset"), c.word(ls.getStructFieldOffsetByOriginalIndex(id, 1)), 4);
    return p;
}
pub fn lower(g: *G, s: anytype) !void {
    const c = g.c;
    const args = g.store.getLocalSpan(s.args);
    const dst = try g.addr(s.target);
    if (s.op == .str_from_parts) {
        const array = c.slot(@intCast(@sizeOf(Str) * args.len), @alignOf(Str));
        for (0..args.len) |i| c.copy(c.ptr(array, @intCast(i * @sizeOf(Str))), try g.addr(G.at(args, i)), @sizeOf(Str));
        _ = try g.builtinCall(.str_from_parts, &.{ dst, array, c.word(args.len) }, .VOID);
        return;
    }
    const scalar = switch (s.op) {
        .str_is_eq, .str_is_eq_static_small, .str_static_small_word_eq, .str_static_small_word_caseless_eq, .str_contains, .str_starts_with, .str_ends_with, .str_caseless_ascii_equals, .str_count_utf8_bytes, .str_get_utf8_byte_unsafe => true,
        .str_concat, .str_append, .str_split_first, .str_split_last, .str_trim, .str_trim_start, .str_trim_end, .str_with_ascii_lowercased, .str_with_ascii_uppercased, .str_reserve, .str_release_excess_capacity, .str_to_utf8, .str_from_utf8, .str_from_utf8_lossy, .str_from_utf8_validated, .str_split_on, .str_join_with, .str_inspect, .str_repeat, .str_drop_prefix, .str_drop_suffix, .str_with_capacity, .str_substring_unsafe => false,
        else => return error.StringPrimitive,
    };
    const id = @import("base").LowLevelBuiltins.strOp(s.op);
    var buffer: [9]V = undefined;
    var n: usize = 0;
    if (!scalar) {
        buffer[n] = dst;
        n += 1;
    }
    for (0..args.len) |i| {
        const local = G.at(args, i);
        const idx = g.idxOf(local);
        const tag = g.layouts.getLayout(idx).tag;
        if (idx == .str or tag == .list or tag == .list_of_zst) {
            if (n + 3 > buffer.len) return error.StringArgs;
            const ptr = try g.addr(local);
            buffer[n..][0..3].* = if (idx == .str) words(g, ptr, Str) else words(g, ptr, List);
            n += 3;
        } else {
            if (n >= buffer.len) return error.StringArgs;
            buffer[n] = try g.scalar(local);
            n += 1;
        }
    }
    if (n >= buffer.len) return error.StringArgs;
    switch (s.op) {
        .str_concat, .str_append, .str_trim, .str_trim_start, .str_trim_end, .str_with_ascii_lowercased, .str_with_ascii_uppercased, .str_reserve, .str_release_excess_capacity => {
            buffer[n] = mode(g, g.store.stmtRowOrDefault(s.extra).unique_args, 1);
            n += 1;
        },
        .str_split_first, .str_split_last => {
            const ret = g.layouts.getLayout(g.idxOf(s.target));
            if (ret.tag != .struct_) return error.SplitResult;
            const rec = ret.getStruct().idx;
            const layout = c.slot(@sizeOf(B.dev_wrappers.StrSplitFirstLayout), 4);
            for (0..3) |i| c.store(layout, @intCast(4 * i), c.word(g.layouts.getStructFieldOffsetByOriginalIndex(rec, @intCast(i))), 4);
            c.zero(dst, g.size(s.target));
            buffer[n] = layout;
            n += 1;
        },
        .str_from_utf8 => {
            c.zero(dst, g.size(s.target));
            buffer[n] = try utf8(g, s.target);
            n += 1;
        },
        else => {},
    }
    const value = try g.builtinCall(id, buffer[0..n], if (scalar) .I64 else .VOID);
    if (scalar) try g.put(s.target, value);
}
