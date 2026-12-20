const std = @import("std");
const lir = @import("lir");
const B = @import("builtins");
const G = @import("lower.zig");
const V = G.Value;
const Cir = @import("cir.zig");

// Crash messages are raw slices (not necessarily Roc strings). Materialize
// their exact bytes on the cold path without depending on literal interning.
fn immediate(str: []const u8) u64 {
    var buf: [8]u8 = @splat(0);
    @memcpy(buf[0..str.len], str);
    return std.mem.readInt(u64, &buf, .little);
}
pub fn fail(g: *G, message: []const u8, checked: bool) !void {
    const c = g.c;
    const bytes = c.slot(@intCast(std.mem.alignForward(usize, @max(1, message.len), 8)), 8);
    var i: usize = 0;
    while (i < message.len) : (i += 8) c.put(bytes, @intCast(i), c.word(immediate(message[i..@min(i + 8, message.len)])));
    _ = try g.builtinCall(if (checked) .checked_error_crashed else .roc_crashed, &.{ bytes, c.word(message.len) }, .VOID);
    c.trap();
}

pub fn crash(g: *G, s: anytype) !void {
    switch (s.msg) {
        .literal => |l| try fail(g, g.store.getString(l), s.checked_error),
        .local => |l| {
            _ = try g.builtinCall(if (s.checked_error) .checked_error_crash_str else .crash_str, &.{try g.addr(l)}, .VOID);
            g.c.trap();
        },
    }
}
pub fn check(g: *G, bad: V, message: []const u8) !void {
    const c = g.c;
    const stop = c.block();
    const next = c.block();
    c.condBr(bad, stop, next);
    c.position(stop);
    try fail(g, message, false);
    c.position(next);
}

pub fn pack(g: *G, t: G.Local, info: lir.LIR.PackedErasedFnData) !void {
    const c = g.c;
    const e = B.erased_callable;
    if (g.frag.cg.erased_capture_prefix != 0) return error.HotReload;
    const n = if (info.capture_layout) |id| g.sizeOf(id) else 0;
    const capture = if (info.capture) |local| try g.addr(local) else if (n == 0) c.word(0) else return error.MissingCapture;
    const entry = c.symbol(try g.frag.proc(info.proc));
    const drop = switch (info.on_drop) {
        .none => c.word(0),
        .rc_helper => |key| if (g.layouts.rcHelperPlan(key) == .noop) c.word(0) else c.symbol(try g.frag.rc(key, .atomic)),
    };
    if (info.reuse) |old| {
        const mode = if (info.reuse_unique) B.utils.UpdateMode.InPlace else B.utils.UpdateMode.Immutable;
        const val = try g.builtinCall(.erased_callable_repack, &.{ try g.scalar(old), entry, drop, capture, c.word(n), c.word(@backingInt(mode)) }, .I64);
        return g.put(t, val);
    }
    const size = e.payloadSize(n);
    const data = if (info.frame) blk: {
        const storage = c.slot(@intCast(e.payload_alignment + size), e.payload_alignment);
        c.put(storage, e.payload_alignment - 8, c.int(B.utils.REFCOUNT_FRAME));
        break :blk c.ptr(storage, e.payload_alignment);
    } else try g.builtinCall(.allocate_with_refcount, &.{ c.word(size), c.word(e.payload_alignment), c.word(@intFromBool(e.allocation_has_refcounted_children)) }, .I64);
    c.put(data, 0, entry);
    c.put(data, 8, drop);
    if (n > 0) c.copy(c.ptr(data, e.capture_offset), capture, n);
    try g.put(t, data);
}

const Source = struct { ptr: V, len: V };
fn strSource(g: *G, local: G.Local) !Source {
    const c = g.c;
    const str = B.str.RocStr;
    const p = try g.addr(local);
    const len = c.load(p, str.targetFieldOffset(.length, 8));
    const short = c.cmp(.slt, len, c.word(0));
    const last = c.read(.I64, p, str.targetFlagByteOffset(8), 1, false);
    return .{
        .ptr = c.select(short, p, c.load(p, str.targetFieldOffset(.bytes, 8))),
        .len = c.select(short, c.binary(.AND, last, c.word(str.small_str_len_mask)), len),
    };
}
fn match(g: *G, src: Source, arm: anytype, yes: Cir.Block, no: Cir.Block) !void {
    if (arm.steps.len != 0) return error.InterpolatedStringPattern;
    const c = g.c;
    const text = g.store.getStringLiteral(arm.prefix);
    const valid = c.cmp(if (arm.end == .exact) .eq else .uge, src.len, c.word(text.len));
    if (text.len == 0) return c.condBr(valid, yes, no);
    const compare = c.block();
    c.condBr(valid, compare, no);
    c.position(compare);
    var pos: usize = 0;
    var different = c.word(0);
    while (pos < text.len) {
        const n = std.math.floorPowerOfTwo(usize, @min(text.len - pos, 8));
        const actual = c.read(.I64, src.ptr, @intCast(pos), @intCast(n), false);
        const expected = c.word(immediate(text[pos..][0..n]));
        different = c.binary(.OR, different, c.binary(.XOR, actual, expected));
        pos += n;
    }
    c.condBr(different, no, yes);
}
pub fn matchOne(g: *G, s: anytype) !void {
    try match(g, try strSource(g, s.source), g.store.stmtRow(s.data), try g.label(s.on_match), try g.label(s.on_miss));
}
pub fn matchSet(g: *G, s: anytype) !void {
    const arms = g.store.getStrMatchArms(s.arms);
    const src = try strSource(g, s.source);
    for (0..arms.len) |i| {
        const arm = G.at(arms, i);
        const next = g.c.block();
        try match(g, src, arm, try g.label(arm.on_match), next);
        g.c.position(next);
    }
    g.c.br(try g.label(s.on_miss));
}
