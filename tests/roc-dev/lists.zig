const B = @import("builtins");
const List = B.list.RocList;
const G = @import("lower.zig");
const Strings = @import("strings.zig");
const Idx = @import("layout").Idx;

fn callback(g: *G, elem: ?Idx, add: bool) !G.Value {
    const idx = elem orelse return g.c.word(0);
    return g.c.symbol(try g.frag.rc(.{ .op = if (add) .incref else .decref, .layout_idx = idx }, .atomic));
}
pub fn lower(g: *G, s: anytype) !void {
    const args = g.store.getLocalSpan(s.args);
    const c = g.c;
    const dst = try g.addr(s.target);
    if (args.len == 0) return error.MissingList;
    const first = G.at(args, 0);
    const abi = g.layouts.builtinListAbi(g.idxOf(if (s.op == .list_with_capacity) s.target else first));
    const width = c.word(abi.elem_size);
    const alignment = c.word(abi.elem_alignment);
    const rc = c.word(@intFromBool(abi.contains_refcounted));
    const elem = if (abi.contains_refcounted) abi.elem_layout_idx else null;
    const unique = g.store.stmtRowOrDefault(s.extra).unique_args;
    if (s.op == .list_with_capacity) {
        if (abi.elem_size == 0) return error.ZeroWidthListAllocation;
        _ = try g.builtinCall(.list_with_capacity, &.{ dst, try g.scalar(first), alignment, width, rc }, .VOID);
        return;
    }
    const ptr = try g.addr(first);
    const a = Strings.words(g, ptr, List);
    if (s.op == .list_map_prepare_reuse) return c.copy(dst, ptr, @sizeOf(List));
    if (s.op == .list_slack_unique) return g.put(s.target, try g.builtinCall(.list_slack_unique, &a, .I64));
    if (args.len != 2) return error.ListArguments;
    const second = G.at(args, 1);
    if (s.op == .list_get_unsafe) {
        if (abi.elem_size != g.size(s.target)) return error.ListResult;
        const offset = c.binary(.MUL, try g.scalar(second), width);
        c.copy(dst, c.binary(.ADD, a[0], offset), @intCast(abi.elem_size));
        return;
    }
    if (abi.elem_size == 0) return error.ZeroWidthListUpdate;
    const mode = Strings.mode(g, unique, 1);
    switch (s.op) {
        .list_append_unsafe => _ = try g.builtinCall(.list_append_unsafe, &.{ dst, a[0], a[1], a[2], try g.addr(second), width }, .VOID),
        .list_concat => {
            const b = Strings.words(g, try g.addr(second), List);
            _ = try g.builtinCall(.list_concat, &.{ dst, a[0], a[1], a[2], b[0], b[1], b[2], alignment, width, rc, try callback(g, elem, true), try callback(g, elem, false), c.word(unique & 3) }, .VOID);
        },
        .list_reserve, .list_reserve_for_append => {
            _ = try g.builtinCall(if (s.op == .list_reserve) .list_reserve else .list_reserve_for_append, &.{ dst, a[0], a[1], a[2], alignment, try g.scalar(second), width, rc, try callback(g, elem, true), try callback(g, elem, false), mode }, .VOID);
        },
        .list_sublist, .list_sublist_borrowed => {
            const record = g.layouts.getLayout(g.idxOf(second)).getStruct().idx;
            const p = try g.addr(second);
            const start = c.load(p, g.layouts.getStructFieldOffsetByOriginalIndex(record, 1));
            const length = c.load(p, g.layouts.getStructFieldOffsetByOriginalIndex(record, 0));
            if (s.op == .list_sublist_borrowed) {
                _ = try g.builtinCall(.list_sublist_borrowed, &.{ dst, a[0], a[1], a[2], width, start, length, rc }, .VOID);
            } else {
                _ = try g.builtinCall(.list_sublist, &.{ dst, a[0], a[1], a[2], alignment, width, start, length, rc, try callback(g, elem, false), mode }, .VOID);
            }
        },
        else => return error.ListPrimitive,
    }
}
