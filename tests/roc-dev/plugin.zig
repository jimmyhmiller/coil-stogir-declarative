// Build this module with the same Roc checkout, Zig and target as the driver.
// The C entrypoint crosses a dynamic library boundary within that build only.
const std = @import("std");
const dispatch = @import("backend").dev.LirCodeGenMod.dev_dispatch;
const CG = @import("fragment.zig").CG;
const Lower = @import("lower.zig");
const Cir = @import("cir.zig");

export fn roc_dev_emit(raw: *anyopaque, id: u32, signature: *const [8]usize) c_int {
    const local = comptime dispatch.signature(CG);
    if (!std.mem.eql(usize, &local, signature)) {
        std.debug.print("Mismatched Roc code generator ABI {any} {any}\n", .{ local, signature.* });
        return 1;
    }
    const cg: *CG = @ptrCast(@alignCast(raw));
    const c = Cir.worker() catch return 1;
    var arena = std.heap.ArenaAllocator.init(std.heap.c_allocator);
    defer arena.deinit();
    var g = Lower.init(cg, @fromBackingInt(id), arena.allocator(), c);
    g.run() catch |err| {
        g.diagnose(err);
        return 1;
    };
    return 0;
}
