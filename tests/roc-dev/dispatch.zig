// Hook for Roc's existing native procedure worker. Both routes hand the same
// kind of relocatable fragment back to CodeExcerpt. Dispatch is fixed before
// creating workers and remains read-only until the command has joined them.
const std = @import("std");
const Emit = *const fn (*anyopaque, u32, *const [8]usize) callconv(.c) c_int;

var emit: ?Emit = null;
var inspect: ?Emit = null;
var stats = false;
var bodies = std.atomic.Value(usize).init(0);
var helpers = std.atomic.Value(usize).init(0);
var identity = std.atomic.Value(u64).init(0);

fn open(path: [*:0]const u8, name: [*:0]const u8) Emit {
    const handle = std.c.dlopen(path, .{ .NOW = true, .LOCAL = true }) orelse
        std.debug.panic("Loading Roc dev plugin {s} failed: {s}", .{ path, std.c.dlerror() orelse "unknown error" });
    return @ptrCast(@alignCast(std.c.dlsym(handle, name) orelse
        std.debug.panic("Roc dev plugin lacks {s}", .{name})));
}

pub fn begin() void {
    if (std.c.getenv("ROC_DEV_CIR")) |path| emit = open(path, "roc_dev_emit");
    if (std.c.getenv("ROC_DEV_INSPECT")) |path| inspect = open(path, "roc_dev_inspect");
    stats = std.c.getenv("ROC_DEV_STATS") != null;
    bodies.store(0, .monotonic);
    helpers.store(0, .monotonic);
    identity.store(0, .monotonic);
}

pub fn finish() void {
    if (stats) std.debug.print("dev-emission backend={s} procedures={d} rc_helpers={d} identity={x}\n", .{
        if (emit != null) "cir" else "native", bodies.load(.monotonic), helpers.load(.monotonic), identity.load(.monotonic),
    });
}

pub fn helper() void {
    if (stats) _ = helpers.fetchAdd(1, .monotonic);
}

pub fn signature(comptime CG: type) [8]usize {
    return .{
        @sizeOf(CG),                        @offsetOf(CG, "store"),                                    @offsetOf(CG, "layout_store"),  @offsetOf(CG, "codegen"),
        @sizeOf(@FieldType(CG, "codegen")), @sizeOf(@typeInfo(@FieldType(CG, "store")).pointer.child), @offsetOf(CG, "proc_registry"), @offsetOf(CG, "code_refs"),
    };
}

pub fn generate(cg: anytype, id: u32, key: [32]u8) bool {
    if (stats) {
        _ = bodies.fetchAdd(1, .monotonic);
        _ = identity.fetchAdd(std.mem.readInt(u64, key[0..8], .little), .monotonic);
    }
    if (inspect == null and emit == null) return false;
    const CG = @TypeOf(cg.*);
    if (comptime CG.roc_target != .arm64mac) @panic("The CIR dev plugin requires arm64mac");
    const layout = comptime signature(CG);
    if (inspect) |observer| if (observer(cg, id, &layout) != 0) @panic("Roc LIR inspection failed");
    if (emit) |compile| {
        if (compile(cg, id, &layout) != 0) std.debug.panic("CIR failed to compile procedure {d}", .{id});
        if (cg.codegen.currentOffset() == 0) @panic("CIR emitted an empty procedure");
        return true;
    }
    return false;
}
