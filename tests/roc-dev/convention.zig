// Roc's argument block grows down from SP. Roc reclaims the block in the
// callee, including space budgeted for aggregates passed by address. CIR
// follows AAPCS and reclaims outgoing arguments in the caller. Bridge only
// nonempty blocks, using Roc's ARM64 instruction encoder for the ABI stubs.
// Both layouts put the same pointer/word sequence in x0..x7 then [SP, ...].
const std = @import("std");
const CG = @import("fragment.zig").CG;
pub const Emitter = @FieldType(@FieldType(CG, "codegen"), "emit");

pub const Args = struct {
    stack: u32 = 0,
    pop: u32 = 0,

    pub fn init(words: usize, pointees: u32) Args {
        const stack: u32 = @intCast((words -| 8) * 8);
        return .{ .stack = stack, .pop = std.mem.alignForward(u32, stack + pointees, 16) };
    }

    // Copy just the stack-passed words. A by-address argument already has
    // storage in the caller. Its block reservation is part of the ABI.
    fn enter(self: Args, emitter: *Emitter, bytes: u32) !void {
        if (self.stack > 32752) return error.StackArgumentLimit;
        try emitter.stpPreIndex(.w64, .FP, .LR, .ZRSP, -2);
        try emitter.addRegRegImm12(.w64, .FP, .ZRSP, 0);
        var left = bytes;
        while (left >= 4096) : (left -= 4096) {
            try emitter.subRegRegImm12Shifted(.w64, .ZRSP, .ZRSP, 1, true);
            try emitter.ldrRegMemUoff(.w64, .IP0, .ZRSP, 0);
        }
        if (left > 0) try emitter.subRegRegImm12(.w64, .ZRSP, .ZRSP, @intCast(left));
        for (0..self.stack / 8) |i| {
            try emitter.ldrRegMemUoff(.w64, .IP0, .FP, @intCast(i + 2));
            try emitter.strRegMemUoff(.w64, .IP0, .ZRSP, @intCast(i));
        }
    }

    fn leave(emitter: *Emitter) !void {
        try emitter.addRegRegImm12(.w64, .ZRSP, .FP, 0);
        try emitter.ldpPostIndex(.w64, .FP, .LR, .ZRSP, 2);
    }

    // At the exported entry we receive a Roc call. Run the CIR body
    // immediately following the stub, then discharge the incoming block.
    pub fn incoming(self: Args, emitter: *Emitter) !void {
        if (self.pop == 0) return;
        try self.enter(emitter, std.mem.alignForward(u32, self.stack, 16));
        const site = emitter.buf.items.len;
        try emitter.bl(0);
        try leave(emitter);
        var pages = self.pop / 4096;
        while (pages > 0) {
            const n = @min(pages, 4095);
            try emitter.addRegRegImm12Shifted(.w64, .ZRSP, .ZRSP, @intCast(n), true);
            pages -= n;
        }
        if (self.pop % 4096 != 0) try emitter.addRegRegImm12(.w64, .ZRSP, .ZRSP, @intCast(self.pop % 4096));
        try emitter.ret();
        try bind(emitter, site, emitter.buf.items.len);
    }

    // An outgoing stub is entered by an ordinary CIR call. The relocated BL
    // targets the Roc entry point, whose return already consumes the block.
    pub fn outgoing(self: Args, emitter: *Emitter) !usize {
        try self.enter(emitter, self.pop);
        const site = emitter.buf.items.len;
        try emitter.bl(0);
        try leave(emitter);
        try emitter.ret();
        return site;
    }
};

pub fn bind(emitter: *Emitter, site: usize, target: usize) !void {
    if (target < site or target - site >= 1 << 27) return error.BranchDistance;
    const n = emitter.buf.items.len;
    emitter.buf.items.len = site;
    defer emitter.buf.items.len = n;
    try emitter.bl(@intCast(target - site));
}
