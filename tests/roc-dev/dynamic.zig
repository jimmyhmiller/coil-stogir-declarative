// Boxy values are described at runtime. In the LIR their local contains a
// pointer to the payload, a distinction that also applies at call boundaries.
const std = @import("std");
const lir = @import("lir");
const builtins = @import("builtins");
const desc = @import("boxy_runtime").TypeDesc;
const G = @import("lower.zig");
const V = G.Value;
const Local = G.Local;
const Calls = @import("calls.zig");
const erased = builtins.erased_callable;

pub fn payloadSize(g: *G, local: Local) !V {
    if (g.dyn(local)) |d| return g.c.read(.I64, try g.scalar(d.desc), @offsetOf(desc, "size"), 4, false);
    return g.c.word(g.size(local));
}

fn frame(g: *G) !void {
    const c = g.c;
    const locals = g.store.getLocalSpan(g.spec.frame_locals);
    var bytes = c.word(0);
    var offsets: std.ArrayList(struct { local: Local, off: V }) = .empty;
    for (0..locals.len) |i| {
        const local = G.at(locals, i);
        const d = g.dyn(local) orelse continue;
        if (d.storage != .frame and d.storage != .frame_callable) continue;
        const callable = d.storage == .frame_callable;
        const p = try g.scalar(d.desc);
        const alignment = if (callable) c.word(erased.payload_alignment) else c.read(.I64, p, @offsetOf(desc, "alignment"), 4, false);
        const rounded = c.binary(.AND, c.ptr(c.binary(.ADD, bytes, alignment), -1), c.binary(.SUB, c.word(0), alignment));
        const data = if (callable) c.ptr(rounded, erased.payload_alignment) else rounded;
        try offsets.append(g.allocator, .{ .local = local, .off = data });
        const end = if (callable) c.ptr(data, erased.capture_offset) else data;
        bytes = c.binary(.ADD, end, c.read(.I64, p, @offsetOf(desc, "size"), 4, false));
    }
    if (offsets.items.len == 0) return;
    const base = c.emit(.DYNALLOCA, .I64, bytes, .none, .none, 16, 0);
    for (offsets.items) |pair| c.put(try g.slot(pair.local), 0, c.binary(.ADD, base, pair.off));
}

fn index(g: *G, idx: lir.LIR.DynIndex) !V {
    return switch (idx) {
        .immediate => |i| g.c.word(i),
        .local => |l| try g.scalar(l),
    };
}

fn addresses(g: *G, span: lir.LocalSpan) !V {
    const args = g.store.getLocalSpan(span);
    const array = g.c.slot(@intCast(args.len * 8), 8);
    for (0..args.len) |i| g.c.put(array, @intCast(8 * i), try g.addr(G.at(args, i)));
    return array;
}

fn component(g: *G, local: Local, ptr: V) !void {
    if (g.dyn(local)) |d| {
        if (d.storage == .view) return g.c.put(try g.slot(local), 0, ptr);
        _ = try g.runtime("roc_desc_copy", &.{ try g.scalar(d.desc), try g.addr(local), ptr }, .VOID);
    } else g.c.copy(try g.slot(local), ptr, g.size(local));
}

pub fn move(g: *G, target: Local, src: Local, descriptor: Local) !void {
    if (target == src) return;
    _ = try g.runtime("roc_desc_copy", &.{ try g.scalar(descriptor), try g.addr(target), try g.addr(src) }, .VOID);
}

fn closure(g: *G, target: Local, op: anytype) !void {
    if (g.frag.cg.erased_capture_prefix != 0) return error.HotReload;
    const c = g.c;
    const zero = c.word(0);
    const function = c.symbol(try g.frag.proc(op.proc));
    const record = try g.addr(op.capture);
    const result = if (op.frame) |local|
        try g.runtime("roc_desc_closure_frame", &.{ function, record, try g.scalar(local), zero, zero }, .I64)
    else if (op.reuse) |reuse|
        try g.runtime("roc_desc_closure_reuse", &.{ function, record, try g.scalar(reuse), c.word(@intFromBool(op.reuse_unique)), zero, zero, zero }, .I64)
    else
        try g.runtime("roc_desc_closure", &.{ function, record, zero, zero, zero }, .I64);
    try g.put(target, result);
}

pub fn invoke(g: *G, target: Local, cl: V, arg: V, size: V, reuse: bool, deferred: bool, drive: lir.LIR.PendingDrive) !void {
    const c = g.c;
    const function = c.load(cl, 0);
    const dest = if (g.size(target) == 0) c.word(0) else try g.addr(target);
    if (deferred) {
        if (g.pending == .none) return error.NoPendingCell;
        _ = try g.builtinCall(.native_callable_defer, &.{ g.pending, function, cl, arg, size, c.word(@intFromBool(reuse)) }, .VOID);
        try Calls.drive(g, drive, dest);
    } else {
        if (drive != .none) return error.UnexpectedDrive;
        _ = try g.builtinCall(.native_callable_call, &.{ function, dest, arg, c.ptr(cl, erased.capture_offset), if (reuse) cl else c.word(0) }, .VOID);
    }
}

pub fn lower(g: *G, local: ?Local, op: lir.LIR.DynOp) !void {
    const c = g.c;
    if (op == .frame_alloc) return frame(g);
    const t = local orelse return error.MissingDynamicTarget;
    switch (op) {
        .frame_alloc => unreachable,
        .table_entry => |s| try g.put(t, c.load(try g.scalar(s.table), @intCast(lir.LIR.tableEntryOffset(s.index, 8)))),
        .copy => |s| try move(g, t, s.src, s.desc),
        .field_addr => |s| try component(g, t, try g.runtime("roc_desc_field_addr", &.{ try g.scalar(s.desc), try g.addr(s.base), try index(g, s.field_index) }, .I64)),
        .list_item_addr => |s| try component(g, t, try g.runtime("roc_desc_list_item_addr", &.{ try g.scalar(s.elem_desc), try g.addr(s.list), try g.scalar(s.index) }, .I64)),
        .box_payload_addr => |s| try component(g, t, try g.runtime("roc_desc_box_payload_addr", &.{ try g.scalar(s.desc), try g.addr(s.box) }, .I64)),
        .tag_discriminant => |s| try g.put(t, try g.runtime("roc_desc_tag_discriminant", &.{ try g.scalar(s.desc), try g.addr(s.base) }, .I64)),
        .tag_payload_addr => |s| try component(g, t, try g.runtime("roc_desc_tag_payload_addr", &.{ try g.scalar(s.desc), try g.addr(s.base), c.word(s.payload_index) }, .I64)),
        .record => |s| _ = try g.runtime("roc_desc_build_record", &.{ try g.scalar(s.desc), try g.addr(t), c.word(s.fields.len), try addresses(g, s.fields) }, .VOID),
        .record_update => |s| _ = try g.runtime("roc_desc_update_record", &.{ try g.scalar(s.base_desc), try g.addr(s.base), try g.scalar(s.desc), try g.addr(t), try g.scalar(s.plan), c.word(s.values.len), try addresses(g, s.values) }, .VOID),
        .tag => |s| _ = try g.runtime("roc_desc_build_tag", &.{ try g.scalar(s.desc), try index(g, s.discriminant), try g.addr(t), c.word(s.payloads.len), try addresses(g, s.payloads) }, .VOID),
        .list => |s| _ = try g.runtime("roc_desc_build_list", &.{ try g.scalar(s.elem_desc), try g.addr(t), c.word(s.elems.len), try addresses(g, s.elems) }, .VOID),
        .box => |s| _ = try g.runtime("roc_desc_build_box", &.{ try g.scalar(s.desc), try g.addr(t), try g.addr(s.payload) }, .VOID),
        .slot_alloc => |s| _ = try g.runtime("roc_desc_slot_alloc", &.{ try g.scalar(s.desc), try g.addr(t) }, .VOID),
        .slot_store => |s| _ = try g.runtime("roc_desc_slot_store", &.{ try g.scalar(s.desc), try g.addr(s.slot), try g.addr(s.value), try g.addr(t) }, .VOID),
        .eq => |s| try g.put(t, try g.runtime("roc_desc_eq", &.{ try g.scalar(s.desc), try g.addr(s.lhs), try g.addr(s.rhs) }, .I64)),
        .hash => |s| try g.put(t, try g.runtime("roc_desc_hash", &.{ try g.scalar(s.desc), c.load(try g.addr(s.hasher), 0), try g.addr(s.value) }, .I64)),
        .inspect => |s| _ = try g.runtime("roc_desc_inspect", &.{ try g.addr(t), try g.scalar(s.desc), try g.scalar(s.names), try g.addr(s.value) }, .VOID),
        .view => |s| try component(g, t, try g.scalar(s.address)),
        .adapt => |s| _ = try g.runtime("roc_desc_adapt", &.{ try g.scalar(s.plan), try g.addr(t), try g.addr(s.src) }, .VOID),
        .closure => |s| try closure(g, t, s),
        .call_erased => |s| try invoke(g, t, c.load(try g.addr(s.closure), 0), if (s.args) |arg| try g.addr(arg) else c.word(0), if (s.args) |arg| try payloadSize(g, arg) else c.word(0), s.reuse_closure, s.deferred, s.drive),
    }
}

const compiled = @import("boxy_runtime").compiled;
const Request = compiled.ListOpRequest;
const Op = compiled.ListOp;
fn listOp(op: lir.LowLevel) !Op {
    @setEvalBranchQuota(50000);
    return switch (op) {
        .list_move_out_unsafe => .map_extract_unsafe,
        inline else => |tag| blk: {
            const name = @tagName(tag);
            if (comptime !std.mem.startsWith(u8, name, "list_")) return error.DynamicPrimitive;
            if (comptime !@hasField(Op, name[5..])) return error.DynamicListPrimitive;
            break :blk @field(Op, name[5..]);
        },
    };
}
pub fn list(g: *G, s: anytype) !void {
    const args = g.store.getLocalSpan(s.args);
    if (args.len == 0) return error.MissingElementDescriptor;
    const extra = g.store.stmtRowOrDefault(s.extra);
    const c = g.c;
    const dst = try g.addr(s.target);
    if (s.op == .list_map_prepare_reuse) return c.copy(dst, try g.addr(G.at(args, 0)), @sizeOf(builtins.list.RocList));
    const op = try listOp(s.op);
    if (op == .map_can_reuse and !extra.interchangeable.get(g.layouts.targetUsize())) return g.put(s.target, c.word(0));
    const request = c.slot(@sizeOf(Request), @alignOf(Request));
    c.zero(request, @sizeOf(Request));
    c.store(request, @offsetOf(Request, "op"), c.word(@backingInt(op)), 4);
    c.store(request, @offsetOf(Request, "unique_args"), c.word(extra.unique_args & 3), 4);
    c.put(request, @offsetOf(Request, "elem"), try g.scalar(G.at(args, args.len - 1)));
    c.put(request, @offsetOf(Request, "out"), dst);
    if (op != .with_capacity) c.put(request, @offsetOf(Request, "list"), try g.addr(G.at(args, 0)));
    const Operand = enum { list2, element, number, range };
    const operands: []const Operand = switch (op) {
        .capacity, .slack_unique, .owned_unique, .map_can_reuse, .map_cast_unsafe, .clear, .release_excess_capacity, .reverse => &.{},
        .with_capacity, .get_unsafe, .map_extract_unsafe, .item_size_at_most, .drop_at, .reserve, .reserve_for_append => &.{.number},
        .append_unsafe, .prepend => &.{.element},
        .concat => &.{.list2},
        .append_range_within, .append_range_within_unsafe, .swap => &.{ .number, .number },
        .copy_range_within => &.{ .number, .number, .number },
        .append_sublist => &.{ .list2, .number, .number },
        .map_write_unsafe, .replace_unsafe, .set, .set_in_place_unsafe => &.{ .number, .element },
        .sublist, .sublist_borrowed => &.{.range},
    };
    const first: usize = @intFromBool(op != .with_capacity);
    if (operands.len + first + 1 != args.len) return error.ListOperandCount;
    var numbers: u32 = 0;
    for (operands, first..) |operand, i| {
        const local = G.at(args, i);
        switch (operand) {
            .list2 => c.put(request, @offsetOf(Request, "list2"), try g.addr(local)),
            .element => c.put(request, @offsetOf(Request, "element"), try g.addr(local)),
            .number => {
                c.put(request, @offsetOf(Request, "n") + numbers * 8, try g.scalar(local));
                numbers += 1;
            },
            .range => {
                const record = g.layouts.getLayout(g.idxOf(local)).getStruct().idx;
                for (0..2) |j| {
                    const offset = g.layouts.getStructFieldOffsetByOriginalIndex(record, @intCast(1 - j));
                    c.put(request, @intCast(@offsetOf(Request, "n") + 8 * j), c.load(try g.slot(local), offset));
                }
            },
        }
    }
    if (op == .replace_unsafe) {
        if (g.dyn(s.target)) |d| {
            c.put(request, @offsetOf(Request, "ret_desc"), try g.scalar(d.desc));
        } else {
            const idx = g.layouts.getLayout(g.idxOf(s.target)).getStruct().idx;
            const fst = g.layouts.getLayout(g.layouts.getStructFieldLayoutByOriginalIndex(idx, 0));
            const li: u32 = @intFromBool(fst.tag != .list and fst.tag != .list_of_zst);
            c.put(request, @offsetOf(Request, "out"), c.ptr(dst, g.layouts.getStructFieldOffsetByOriginalIndex(idx, li)));
            c.put(request, @offsetOf(Request, "out_value"), c.ptr(dst, g.layouts.getStructFieldOffsetByOriginalIndex(idx, 1 - li)));
        }
    }
    _ = try g.runtime("roc_desc_list_op", &.{request}, .VOID);
}
