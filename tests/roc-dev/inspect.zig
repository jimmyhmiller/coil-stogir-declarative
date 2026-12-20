// Diagnostic inventory of live, ARC-complete LIR. No IR or object replay.
const std = @import("std");
const lir = @import("lir");
const mod = @import("backend").dev.LirCodeGenMod;
const CG = mod.LirCodeGen(.arm64mac);
const Id = lir.CFStmtId;
const at = lir.LirStore.GuardedList.at;

export fn roc_dev_inspect(raw: *anyopaque, id: u32, signature: *const [8]usize) c_int {
    const local = comptime mod.dev_dispatch.signature(CG);
    if (!std.mem.eql(usize, &local, signature)) {
        std.debug.print("Roc ABI mismatch {any} {any}\n", .{ local, signature.* });
        return 1;
    }
    const cg: *CG = @ptrCast(@alignCast(raw));
    inventory(cg, @fromBackingInt(id)) catch return 1;
    return 0;
}

fn inventory(cg: *CG, id: lir.LirProcSpecId) !void {
    const store = cg.store;
    const proc = store.getProcSpec(id);
    var arena = std.heap.ArenaAllocator.init(std.heap.c_allocator);
    defer arena.deinit();
    const a = arena.allocator();
    var todo: std.ArrayList(Id) = .empty;
    var seen = std.AutoHashMap(Id, void).init(a);
    var out = std.Io.Writer.Allocating.init(a);
    const w = &out.writer;
    try w.print("PROC {s} {s} {d} {d} {d}", .{ proc.identity.symbolHex(), @tagName(proc.abi), proc.args.len, proc.frame_locals.len, @backingInt(proc.ret_layout) });
    if (proc.hosted.get() != null) try w.writeAll(" hosted");
    if (proc.dyn_result.get() != null) try w.writeAll(" dyn_result");
    if (proc.uses_pending_cell) try w.writeAll(" pending");
    if (proc.tail_calls.get() != null) try w.writeAll(" tail");
    if (proc.body.get()) |body| try todo.append(a, body);
    while (todo.pop()) |node| {
        if ((try seen.getOrPut(node)).found_existing) continue;
        const stmt = store.getCFStmt(node);
        try w.print(" {s}", .{@tagName(stmt)});
        switch (stmt) {
            .assign_literal => |s| try w.print(".{s}", .{@tagName(s.value)}),
            .assign_ref => |s| try w.print(".{s}", .{@tagName(s.op.kind)}),
            .assign_low_level => |s| try w.print(".{s}", .{@tagName(s.op)}),
            .dyn => |s| try w.print(".{s}", .{@tagName(store.stmtRow(s.data))}),
            else => {},
        }
        switch (stmt) {
            .switch_stmt => |s| {
                const branches = store.getCFSwitchBranches(s.branches);
                for (0..branches.len) |i| try todo.append(a, at(branches, i).body);
                try todo.append(a, s.default_branch);
                if (s.continuation) |c| try todo.append(a, c);
            },
            .switch_initialized_payload => |s| try todo.appendSlice(a, &.{ s.initialized_branch, s.uninitialized_branch }),
            .join => |s| try todo.appendSlice(a, &.{ s.body, s.remainder }),
            .str_match => |s| try todo.appendSlice(a, &.{ s.on_match, s.on_miss }),
            .str_match_set => |s| {
                const arms = store.getStrMatchArms(s.arms);
                for (0..arms.len) |i| try todo.append(a, at(arms, i).on_match);
                try todo.append(a, s.on_miss);
            },
            .crash, .expect_err, .comptime_exhaustiveness_failed, .runtime_error, .jump, .ret => {},
            inline else => |s| try todo.append(a, s.next),
        }
    }
    std.debug.print("{s}\n", .{out.written()});
}
