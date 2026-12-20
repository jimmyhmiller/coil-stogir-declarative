// The Roc convention passes a hidden result address before any arguments
// when a fixed result exceeds two words. Only C host calls use AAPCS x8.
const std = @import("std");
const lir = @import("lir");
const layout = @import("layout");
const builtins = @import("builtins");
const G = @import("lower.zig");
const Cir = @import("cir.zig");
const V = G.Value;
const Local = G.Local;

fn carries(g: *G, proc: lir.LirProcSpec) bool {
    if (proc.abi != .roc or proc.tail_group == .none) return false;
    const params = g.store.getLocalSpan(proc.args);
    for (0..params.len) |i| if (g.dyn(G.at(params, i)) != null) return true;
    return false;
}

const Abi = @import("convention.zig").Args;
const Part = struct {
    words: u32,
    indirect: bool = false,
    pad: bool = false,
};
const Cursor = struct {
    used: u32 = 0,
    pointees: u32 = 0,
    pressure: u32 = 0,

    fn next(self: *Cursor, g: *G, local: Local) Part {
        const words = (g.size(local) + 7) / 8;
        const even = switch (g.idxOf(local)) {
            .i128, .u128, .dec => true,
            else => false,
        };
        const gap = even and self.used < 8 and self.used % 2 == 1;
        // Roc computes the indirect decision before placing the final
        // (possibly indirect) arguments, including 128-bit alignment holes.
        self.pressure = @max(self.pressure, self.used);
        if (even and self.pressure < 8 and self.pressure % 2 == 1) self.pressure += 1;
        const indirect = words > 1 and self.pressure + words > 8;
        if (indirect) self.pointees += words * 8;
        self.pressure += if (indirect) 1 else words;
        const pad = gap and !indirect;
        const n = if (indirect) 1 else words;
        self.used += @as(u32, @intFromBool(pad)) + n;
        return .{ .words = n, .indirect = indirect, .pad = pad };
    }
};

pub fn bind(g: *G) !void {
    const proc = g.spec;
    const params = g.store.getLocalSpan(proc.args);
    const c = g.c;
    var invocation: V = .none;
    if (proc.abi == .roc) {
        if (g.sizeOf(proc.ret_layout) > 16) g.result_ptr = c.arg();
        var cursor = Cursor{ .used = @intFromBool(g.result_ptr != .none) };
        for (0..params.len) |i| {
            const local = G.at(params, i);
            const part = cursor.next(g, local);
            if (part.pad) _ = c.arg();
            if (part.indirect) {
                c.copy(try g.slot(local), c.arg(), g.size(local));
            } else for (0..part.words) |k| c.put(try g.slot(local), @intCast(k * 8), c.arg());
        }
        if (proc.dyn_result.get()) |result| c.put(try g.slot(result), 0, c.arg());
        if (carries(g, proc)) g.carry = c.arg();
        if (proc.takesPendingCell()) g.pending = c.arg();
        const trailing: usize = @as(usize, @intFromBool(proc.dyn_result != .none)) + @intFromBool(g.carry != .none) + @intFromBool(g.pending != .none);
        g.frag.incoming = Abi.init(cursor.used + trailing, cursor.pointees);
    } else {
        if (g.frag.cg.erased_capture_prefix != 0) return error.HotReload;
        _ = c.arg(); // result descriptor
        const ret = c.arg();
        const packed_args = c.arg();
        const capture = c.arg();
        const reuse = c.arg();
        if (proc.reads_caller_drives) invocation = c.arg();
        if (proc.dyn_result.get()) |result| {
            c.put(try g.slot(result), 0, ret);
        } else g.result_ptr = ret;
        const capture_arg = proc.erased_capture_arg.get() orelse return error.NoCaptureParameter;
        var index: usize = 0;
        for (0..params.len) |i| {
            const p = G.at(params, i);
            const slot = try g.slot(p);
            if (p == capture_arg) {
                c.put(slot, 0, capture);
            } else if (p == proc.erased_reuse_arg.get()) {
                c.put(slot, 0, reuse);
            } else {
                const off = if (proc.abi == .erased_callable) blk: {
                    const plan = g.store.getErasedCallArgsPlan(proc.erased_call_args.get() orelse return error.MissingPlan);
                    const offsets = g.store.getErasedCallArgOffsets(plan);
                    if (index >= offsets.len) return error.BadArgumentPlan;
                    break :blk G.at(offsets, index);
                } else if (index == 0) @as(u32, 0) else return error.ExtraRecordParameter;
                const src = c.ptr(packed_args, off);
                if (g.dyn(p) != null) c.put(slot, 0, src) else c.copy(slot, src, g.size(p));
                index += 1;
            }
        }
    }
    if (proc.uses_pending_cell and !proc.takesPendingCell()) {
        const nc = builtins.native_callable;
        const cell = c.slot(nc.pendingByteSize(8), 8);
        c.zero(cell, nc.zeroed_words * 8);
        g.pending = cell;
        if (invocation != .none) {
            g.caller = try g.builtinCall(.native_callable_caller_cell, &.{invocation}, .I64);
            g.pending = c.select(g.caller, g.caller, cell);
        }
    }
}

pub fn drive(g: *G, kind: lir.LIR.PendingDrive, ptr: V) !void {
    if (!kind.canDriveHere()) return;
    if (g.pending == .none) return error.NoPendingCell;
    const c = g.c;
    var done: ?Cir.Block = null;
    if (kind == .unless_caller_drives) {
        if (g.caller == .none) return error.MissingCaller;
        done = c.block();
        const run = c.block();
        c.condBr(g.caller, done.?, run);
        c.position(run);
    }
    _ = try g.builtinCall(.native_callable_drive, &.{ g.pending, ptr }, .VOID);
    if (done) |b| {
        c.br(b);
        c.position(b);
    }
}

fn results(g: *G, id: layout.Idx) []const Cir.Type {
    const n = g.sizeOf(id);
    if (n == 0 or n > 16) return &.{};
    if (n > 8) return &.{ .I64, .I64 };
    return switch (g.representation(id)) {
        .f32 => &.{.F32},
        .f64 => &.{.F64},
        else => &.{.I64},
    };
}

fn give(g: *G, src: V) !void {
    const c = g.c;
    const n = g.sizeOf(g.spec.ret_layout);
    if (g.result_ptr != .none) c.copy(g.result_ptr, src, n);
    if (g.carry != .none) _ = try g.runtime("roc_desc_carry_free", &.{g.carry}, .VOID);
    if (n == 0 or g.result_ptr != .none or g.spec.dyn_result != .none) return c.ret(.none, .none);
    const types = results(g, g.spec.ret_layout);
    const val = c.read(types[0], src, 0, if (types[0] == .F32) 4 else 8, false);
    c.ret(val, if (types.len == 2) c.load(src, 8) else .none);
}

pub fn returnLocal(g: *G, local: Local) !void {
    if (g.spec.dyn_result.get()) |result| {
        if (result != local) {
            const desc = (g.dyn(result) orelse return error.MissingDescriptor).desc;
            _ = try g.runtime("roc_desc_copy", &.{ try g.scalar(desc), try g.addr(result), try g.addr(local) }, .VOID);
        }
    } else if (g.size(local) != g.sizeOf(g.spec.ret_layout)) return error.ReturnSize;
    try give(g, try g.addr(local));
}

// Use the same argument plan for local calls and linked Roc units.
pub fn direct(g: *G, s: anytype) !bool {
    const c = g.c;
    const callee = g.store.getProcSpec(s.proc);
    if (callee.abi != .roc) return error.NonRocCall;
    const extra = g.store.stmtRowOrDefault(s.extra);
    const tail = extra.replaces_frame;
    const params = g.store.getLocalSpan(callee.args);
    const args = g.store.getLocalSpan(s.args);
    if (args.len != params.len) return error.ParameterCount;
    const size = g.sizeOf(callee.ret_layout);
    const large = size > 16;
    const dest = if (tail) g.result_ptr else try g.addr(s.target);
    var list: std.ArrayList(V) = .empty;
    const a = g.allocator;
    if (large) {
        if (dest == .none) return error.MissingOutput;
        try list.append(a, dest);
    }
    var cursor = Cursor{ .used = @intFromBool(large) };
    for (0..args.len) |i| {
        const param = G.at(params, i);
        const arg = G.at(args, i);
        const part = cursor.next(g, param);
        if (part.pad) try list.append(a, c.word(0));
        if (g.dyn(param) != null) {
            if (tail) return error.TailCarry;
            try list.append(a, try g.addr(arg));
        } else {
            if (g.dyn(arg) != null or g.size(arg) != g.size(param)) return error.ArgumentSize;
            if (part.indirect) {
                if (tail) return error.TailArgumentBlock;
                try list.append(a, try g.slot(arg));
            } else for (0..part.words) |k| try list.append(a, c.load(try g.slot(arg), @intCast(k * 8)));
        }
    }
    const dyn_ret = callee.dyn_result != .none;
    if (dyn_ret) {
        const p = if (tail) try g.addr(g.spec.dyn_result.get() orelse return error.TailResult) else dest;
        try list.append(a, p);
    }
    if (carries(g, callee)) try list.append(a, c.word(0));
    if (callee.takesPendingCell()) {
        if (g.pending == .none) return error.NoPendingCell;
        try list.append(a, g.pending);
    }
    const abi = Abi.init(list.items.len, cursor.pointees);
    if (tail and (abi.pop != 0 or g.frag.incoming.pop != 0)) return error.TailArgumentBlock;
    if (tail and g.carry != .none) _ = try g.runtime("roc_desc_carry_free", &.{g.carry}, .VOID);
    const types = results(g, callee.ret_layout);
    const callee_id = try g.frag.proc(s.proc);
    if (abi.pop != 0) try g.frag.outgoing.put(a, callee_id, abi);
    const val = c.callWith(callee_id, list.items, null, types, tail);
    if (tail) return true;
    if (!dyn_ret and types.len > 0) {
        if (g.dyn(s.target) == null and g.size(s.target) != size) return error.CallResultSize;
        if (g.dyn(s.target) != null and !std.math.isPowerOfTwo(size)) {
            const tmp = c.slot(16, 8);
            c.put(tmp, 0, val);
            if (types.len == 2) c.put(tmp, 8, c.second(val));
            c.copy(dest, tmp, size);
        } else {
            c.store(dest, 0, val, if (types[0] == .F32) 4 else if (g.dyn(s.target) != null) @min(8, size) else 8);
            if (types.len == 2) c.put(dest, 8, c.second(val));
        }
    }
    try drive(g, extra.drive, if (g.size(s.target) == 0) c.word(0) else dest);
    return false;
}

fn hostType(piece: layout.abi.RegPiece) !Cir.Type {
    return switch (piece.class) {
        .integer => .I64,
        .float => switch (piece.size) {
            4 => .F32,
            8 => .F64,
            else => error.FloatWidth,
        },
        .vector => .V128,
    };
}

pub fn host(g: *G, hosted: lir.HostedProc) !void {
    const c = g.c;
    const proc = g.spec;
    const locals = g.store.getLocalSpan(proc.args);
    const ids = try g.allocator.alloc(layout.Idx, locals.len);
    for (ids, 0..) |*id, i| id.* = g.idxOf(G.at(locals, i));
    const abi = layout.abi;
    const lowered = try abi.lower(g.allocator, g.layouts, .aarch64_macho, ids, proc.ret_layout, false);
    const plan = try abi.assignPhysicalArgs(g.allocator, g.layouts, .aarch64_macho, lowered, ids);
    const n = g.sizeOf(proc.ret_layout);
    const dst = c.slot(std.mem.alignForward(u32, @max(8, n), 8), 16);
    var list: std.ArrayList(V) = .empty;
    const indirect = lowered.ret == .indirect;
    if (indirect) try list.append(g.allocator, dst);
    var used = [_]usize{ 0, 0 };
    for (plan.args, 0..) |part, i| {
        const ptr = try g.slot(G.at(locals, i));
        switch (part) {
            .none => {},
            .indirect => |loc| {
                if (loc != .register or loc.register != used[0]) return error.HostIndirectLocation;
                try list.append(g.allocator, ptr);
                used[0] += 1;
            },
            .registers => |pieces| for (pieces) |piece| {
                const p = piece.piece;
                const bank: usize = @intFromBool(p.class != .integer);
                while (used[bank] < piece.register_index and bank == 0) : (used[bank] += 1) try list.append(g.allocator, c.word(0));
                if (used[bank] != piece.register_index) return error.HostArgumentLocation;
                const bytes = if (std.math.isPowerOfTwo(p.size)) p.size else 8;
                const v = c.read(try hostType(p), ptr, p.offset, bytes, p.extend == .sign);
                try list.append(g.allocator, v);
                used[bank] += 1;
            },
            .stack_value => return error.HostStackParameter,
        }
    }
    const flags = try g.allocator.alloc(u32, list.items.len);
    @memset(flags, 0);
    if (indirect) flags[0] = Cir.rcir_sret();
    const results_list = if (lowered.ret == .registers) lowered.ret.registers.pieces else &.{};
    if (results_list.len > 2) return error.HostMultiReturn;
    var result_types: [2]Cir.Type = undefined;
    for (results_list, 0..) |p, i| result_types[i] = try hostType(p);
    const symbol = try g.frag.external(g.store.getString(hosted.symbol));
    const call = c.callWith(symbol, list.items, flags.ptr, result_types[0..results_list.len], false);
    for (results_list, 0..) |p, i| {
        c.store(dst, p.offset, if (i == 0) call else c.second(call), if (std.math.isPowerOfTwo(p.size)) p.size else 8);
    }
    try give(g, dst);
}
