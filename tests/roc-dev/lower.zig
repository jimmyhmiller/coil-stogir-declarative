// Roc's ARC-complete statement LIR to CIR. Each LIR local has a stable
// location. The contents, including explicitly mutable join parameters,
// stay available at the same address across every incoming edge.
const std = @import("std");
const lir = @import("lir");
const layout = @import("layout");
const builtins = @import("builtins");
const Cir = @import("cir.zig");
const Fragment = @import("fragment.zig");
const Dynamic = @import("dynamic.zig");
const Control = @import("control.zig");
const Values = @import("values.zig");
const Calls = @import("calls.zig");
const Primitives = @import("primitives.zig");
const Self = @This();
pub const Value = Cir.Value;
pub const Local = lir.LocalId;
pub const Id = lir.CFStmtId;
pub const at = lir.LirStore.GuardedList.at;
const Block = Cir.Block;
const Task = struct { stmt: Id, block: Block };

allocator: std.mem.Allocator,
store: *const lir.LirStore,
layouts: *const layout.Store,
id: Fragment.Pid,
spec: lir.LirProcSpec,
c: Cir,
frag: Fragment,
locals: std.AutoHashMapUnmanaged(Local, Value) = .empty,
labels: std.AutoHashMapUnmanaged(Id, Block) = .empty,
joins: std.AutoHashMapUnmanaged(lir.JoinPointId, Block) = .empty,
tasks: std.ArrayList(Task) = .empty,
current: ?Id = null,
result_ptr: Value = .none,
region: Value = .none,
pending: Value = .none,
carry: Value = .none,
caller: Value = .none,

pub fn init(cg: *Fragment.CG, id: Fragment.Pid, allocator: std.mem.Allocator, c: Cir) Self {
    return .{
        .allocator = allocator,
        .store = cg.store,
        .layouts = cg.layout_store,
        .id = id,
        .spec = cg.store.getProcSpec(id),
        .c = c,
        .frag = .{ .arena = allocator, .cg = cg },
    };
}
pub fn diagnose(self: *Self, err: anyerror) void {
    const stmt = if (self.current) |s| self.store.getCFStmt(s) else null;
    const op = if (stmt) |s| switch (s) {
        .assign_low_level => |x| @tagName(x.op),
        .assign_ref => |x| @tagName(x.op.kind),
        .assign_literal => |x| @tagName(x.value),
        .dyn => |x| @tagName(self.store.stmtRow(x.data)),
        else => "",
    } else "";
    std.debug.print("CIR rejection {s} proc {d} {s} abi={s} stmt={d} {s}.{s}\n", .{ @errorName(err), @backingInt(self.id), self.spec.identity.symbolHex(), @tagName(self.spec.abi), if (self.current) |s| @backingInt(s) else 0, if (stmt) |s| @tagName(s) else "signature", op });
}
pub fn run(self: *Self) !void {
    self.c.begin();
    try Calls.bind(self);
    if (self.spec.hosted.get()) |hosted| {
        try Calls.host(self, hosted);
    } else {
        const root = self.spec.body.get() orelse return error.NoBody;
        self.c.br(try self.label(root));
        while (self.tasks.pop()) |task| {
            self.c.position(task.block);
            try self.chain(task.stmt);
        }
    }
    const out = self.c.finish();
    try self.frag.publish(self.id, out);
    if (std.c.getenv("ROC_CIR_TRACE") != null) std.debug.print("CIR {s} {d} instructions {d} bytes {d} relocations\n", .{ self.spec.identity.symbolHex(), out.instructions, out.bytes.len, out.sites.len });
}
pub fn representation(self: *const Self, idx: layout.Idx) layout.Idx {
    var result = idx;
    while (true) {
        const l = self.layouts.getLayout(result);
        if (l.tag != .closure) return result;
        result = l.getClosure().captures_layout_idx;
    }
}
pub fn idxOf(self: *const Self, local: Local) layout.Idx {
    return self.representation(self.store.localLayout(local));
}
pub fn sizeOf(self: *const Self, idx: layout.Idx) u32 {
    const l = self.layouts.getLayout(self.representation(idx));
    if (l.tag == .dynamic) return 8;
    return self.layouts.layoutSizeAlign(l).size;
}
pub fn size(self: *const Self, local: Local) u32 {
    return self.sizeOf(self.store.localLayout(local));
}
pub fn dyn(self: *const Self, local: Local) ?lir.LIR.DynLocal {
    return self.store.getLocal(local).dyn;
}
pub fn slot(self: *Self, local: Local) !Value {
    const entry = try self.locals.getOrPut(self.allocator, local);
    if (!entry.found_existing) {
        const n = self.size(local);
        // Register arguments and results can touch a whole final word.
        entry.value_ptr.* = self.c.slot(std.mem.alignForward(u32, @max(1, n), 8), if (n > 8) 16 else 8);
    }
    return entry.value_ptr.*;
}
pub fn addr(self: *Self, local: Local) !Value {
    const p = try self.slot(local);
    return if (self.dyn(local) != null) self.c.load(p, 0) else p;
}
pub fn scalar(self: *Self, local: Local) !Value {
    const idx = self.idxOf(local);
    const n = self.size(local);
    if (n == 0) return self.c.word(0);
    if (n > 8 or !std.math.isPowerOfTwo(n)) return error.ExpectedScalar;
    const signed = switch (idx) {
        .i8, .i16, .i32 => true,
        else => false,
    };
    return self.c.read(.I64, try self.slot(local), 0, n, signed);
}
pub fn put(self: *Self, local: Local, v: Value) !void {
    const n = self.size(local);
    if (n == 0) return;
    if (n > 8 or !std.math.isPowerOfTwo(n)) return error.ExpectedScalar;
    self.c.store(try self.slot(local), 0, v, n);
}
pub fn runtime(self: *Self, name: []const u8, args: []const Value, ret: Cir.Type) !Value {
    return self.c.call(try self.frag.external(name), args, if (ret == .VOID) &.{} else &.{ret});
}
pub fn builtinCall(self: *Self, fn_id: builtins.builtin_registry.BuiltinFn, args: []const Value, ret: Cir.Type) !Value {
    switch (fn_id) {
        .roc_crashed, .checked_error_crashed, .crash_str, .checked_error_crash_str => {
            const sym = try self.frag.external(fn_id.symbolName());
            if (self.current) |id| {
                if (self.store.failureMeaning(id)) |meaning| try self.frag.failures.put(self.allocator, sym, meaning);
            }
            return self.c.call(sym, args, &.{});
        },
        else => return self.runtime(fn_id.symbolName(), args, ret),
    }
}
pub fn rc(self: *Self, local: Local, key: layout.RcHelperKey, atomicity: lir.LIR.RcAtomicity, count: u32) !void {
    const ptr = try self.addr(local);
    if (self.dyn(local)) |d| {
        const descriptor = try self.scalar(d.desc);
        if (key.op == .incref) {
            _ = try self.runtime("roc_desc_incref", &.{ descriptor, ptr, self.c.word(count) }, .VOID);
        } else {
            _ = try self.runtime("roc_desc_decref", &.{ descriptor, ptr }, .VOID);
        }
        return;
    }
    const target = try self.frag.rc(key, atomicity);
    _ = self.c.call(target, if (key.op == .incref) &.{ ptr, self.c.word(count) } else &.{ptr}, &.{});
}
pub fn label(self: *Self, id: Id) !Block {
    const e = try self.labels.getOrPut(self.allocator, id);
    if (!e.found_existing) {
        e.value_ptr.* = self.c.block();
        try self.tasks.append(self.allocator, .{ .stmt = id, .block = e.value_ptr.* });
    }
    return e.value_ptr.*;
}
fn chain(self: *Self, first: Id) !void {
    const c = self.c;
    var id = first;
    while (true) {
        self.current = id;
        const stmt = self.store.getCFStmt(id);
        c.locate(@as(u64, @backingInt(id)) + 1);
        switch (stmt) {
            .init_uninitialized => |s| {
                _ = try self.slot(s.target);
            },
            .dyn => |s| try Dynamic.lower(self, s.target, self.store.stmtRow(s.data)),
            .assign_literal => |s| try Values.literal(self, s.target, s.value),
            .assign_ref => |s| try Values.reference(self, s.target, s.op),
            .assign_packed_erased_fn => |s| try Control.pack(self, s.target, self.store.stmtRow(s.data)),
            .str_match => |s| return Control.matchOne(self, s),
            .str_match_set => |s| return Control.matchSet(self, s),
            .comptime_exhaustiveness_failed => return Control.fail(self, lir.LIR.comptime_exhaustiveness_failure_message, false),
            .runtime_error => return Control.fail(self, "hit a runtime error", false),
            .crash => |s| return Control.crash(self, s),
            .assign_list => |s| try Values.list(self, s.target, s.elems),
            .assign_struct => |s| try Values.product(self, try self.slot(s.target), self.idxOf(s.target), s.fields),
            .assign_tag => |s| try Values.tag(self, try self.slot(s.target), self.idxOf(s.target), s.discriminant, s.payload),
            .store_struct => |s| try Values.product(self, try self.scalar(s.dest), s.struct_layout, s.fields),
            .store_tag => |s| try Values.tag(self, try self.scalar(s.dest), s.tag_layout, s.discriminant, s.payload),
            .set_local => |s| try Values.move(self, s.target, s.value),
            .assign_low_level => |s| try Primitives.lower(self, s),
            .assign_call => |s| if (try Calls.direct(self, s)) return,
            .incref => |s| try self.rc(s.value, s.rc.concrete, s.atomicity, s.count),
            inline .decref, .free => |s| try self.rc(s.value, s.rc.concrete, s.atomicity, 1),
            .decref_if_initialized => |s| {
                const data = self.store.stmtRow(s.data);
                const take = c.block();
                const skip = c.block();
                c.condBr(c.binary(.AND, try self.scalar(s.cond), c.word(data.cond_mask)), take, skip);
                c.position(take);
                try self.rc(s.value, data.rc.concrete, data.atomicity, 1);
                c.br(skip);
                c.position(skip);
            },
            .switch_stmt => |s| {
                const cond = try self.scalar(s.cond);
                const cases = self.store.getCFSwitchBranches(s.branches);
                for (0..cases.len) |i| {
                    const branch = at(cases, i);
                    const miss = c.block();
                    c.condBr(c.cmp(.eq, cond, c.word(branch.value)), try self.label(branch.body), miss);
                    c.position(miss);
                }
                c.br(try self.label(s.default_branch));
                return;
            },
            .switch_initialized_payload => |s| {
                const is_set = c.binary(.AND, try self.scalar(s.cond), c.word(s.cond_mask));
                c.condBr(is_set, try self.label(s.initialized_branch), try self.label(s.uninitialized_branch));
                return;
            },
            .join => |s| {
                try self.joins.put(self.allocator, s.id, try self.label(s.body));
                c.br(try self.label(s.remainder));
                return;
            },
            .jump => |s| {
                c.br(self.joins.get(s.target) orelse return error.UnknownJoin);
                return;
            },
            .ret => |s| return Calls.returnLocal(self, s.value),
            else => return error.UnsupportedStatement,
        }
        id = switch (stmt) {
            inline else => |s| if (comptime @typeInfo(@TypeOf(s)) == .@"struct" and @hasField(@TypeOf(s), "next")) s.next else unreachable,
        };
        if (self.labels.get(id)) |block| {
            c.br(block);
            return;
        }
    }
}
