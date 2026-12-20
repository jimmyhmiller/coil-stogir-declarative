const std = @import("std");
const layout = @import("layout");
const lir = @import("lir");
const G = @import("lower.zig");
const Cir = @import("cir.zig");
const CG = @import("fragment.zig").CG;
const Executable = @import("backend").ExecutableMemory;
const a = std.testing.allocator;

fn compile(store: *lir.LirStore, layouts: *layout.Store, args: []const G.Local, body: G.Id, ret: layout.Idx) !Executable {
    const proc = try store.addProcSpec(.{
        .name = store.freshSyntheticSymbol(),
        .identity = lir.ProcIdentity.forTest(1),
        .args = try store.addLocalSpan(args),
        .body = .some(body),
        .ret_layout = ret,
    }, .none);
    var cg = try CG.init(a, store, layouts, .{}, .default);
    defer cg.deinit();
    const cir = Cir.init();
    defer cir.deinit();
    var arena = std.heap.ArenaAllocator.init(a);
    defer arena.deinit();
    var worker = G.init(&cg, proc, arena.allocator(), cir);
    try worker.run();
    try std.testing.expectEqual(0, cg.code_refs.items.len);
    try std.testing.expectEqual(0, worker.frag.targets.items.len);
    return try Executable.init(cg.codegen.getCode());
}
test "Roc LIR parameter and two disjoint return paths" {
    var store = lir.LirStore.init(a);
    defer store.deinit();
    var layouts = try layout.Store.init(a, @import("base").target.TargetUsize.native);
    defer layouts.deinit();
    const predicate = try store.addLocal(.{ .layout_idx = .bool });
    const left = try store.addLocal(.{ .layout_idx = .u64 });
    const right = try store.addLocal(.{ .layout_idx = .u64 });
    const yes = try store.addCFStmt(.{ .ret = .{ .value = left } }, .test_fixture);
    const no = try store.addCFStmt(.{ .ret = .{ .value = right } }, .test_fixture);
    const branch = try store.addCFStmt(.{ .switch_initialized_payload = .{ .cond = predicate, .payload = left, .cond_mask = 1, .initialized_branch = yes, .uninitialized_branch = no } }, .test_fixture);
    var image = try compile(&store, &layouts, &.{ predicate, left, right }, branch, .u64);
    defer image.deinit();
    const f: *const fn (u64, u64, u64) callconv(.c) u64 = @ptrCast(image.memory.ptr);
    try std.testing.expectEqual(41, f(1, 41, 73));
    try std.testing.expectEqual(73, f(0, 41, 73));
}
test "Roc large results use a leading pointer and keep word order" {
    var store = lir.LirStore.init(a);
    defer store.deinit();
    var layouts = try layout.Store.init(a, @import("base").target.TargetUsize.native);
    defer layouts.deinit();
    const id = try layouts.putCaptureStruct(&.{ .u64, .u64, .u64 });
    const first = try store.addLocal(.{ .layout_idx = .u64 });
    const second = try store.addLocal(.{ .layout_idx = .u64 });
    const out = try store.addLocal(.{ .layout_idx = id });
    const ret = try store.addCFStmt(.{ .ret = .{ .value = out } }, .test_fixture);
    const body = try store.addCFStmt(.{ .assign_struct = .{ .target = out, .fields = try store.addLocalSpan(&.{ first, second, first }), .next = ret } }, .test_fixture);
    var image = try compile(&store, &layouts, &.{ first, second }, body, id);
    defer image.deinit();
    const f: *const fn (*[3]u64, u64, u64) callconv(.c) void = @ptrCast(image.memory.ptr);
    var result: [3]u64 = undefined;
    f(&result, 246, 369);
    try std.testing.expectEqual([3]u64{ 246, 369, 246 }, result);
}

test "Roc callee-pop bridge keeps stack words and a large indirect argument" {
    const abi = @import("convention.zig");
    const block = abi.Args.init(10, 96);
    try std.testing.expectEqual(112, block.pop);
    var code = abi.Emitter.init(a);
    defer code.deinit();
    const outer_call = try block.outgoing(&code);
    try abi.bind(&code, outer_call, code.buf.items.len);
    try block.incoming(&code);
    const cir = Cir.init();
    defer cir.deinit();
    cir.begin();
    const ptr = cir.arg();
    for (0..7) |_| _ = cir.arg();
    const x = cir.arg();
    const y = cir.arg();
    cir.ret(cir.binary(.ADD, cir.load(ptr, 88), cir.binary(.SUB, x, y)), .none);
    const body = cir.finish();
    try std.testing.expectEqual(0, body.sites.len);
    try code.buf.appendSlice(a, body.bytes);
    var image = try Executable.init(code.buf.items);
    defer image.deinit();
    const f: *const fn (*const [12]u64, u64, u64, u64, u64, u64, u64, u64, u64, u64) callconv(.c) u64 = @ptrCast(image.memory.ptr);
    var record: [12]u64 = @splat(9);
    record[11] = 123;
    try std.testing.expectEqual(128, f(&record, 1, 2, 3, 4, 5, 6, 7, 14, 9));
}
