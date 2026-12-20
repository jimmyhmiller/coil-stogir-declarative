// Typed access to the Coil IR builder. One Unit is owned by one procedure
// worker. Values are SSA names local to this procedure.
const std = @import("std");
pub const Op = @import("cir_ops").Op;
pub const Type = @import("cir_ops").Type;
pub const Value = enum(u32) { none = 0xffffffff, _ };
pub const Block = enum(u32) { _ };
pub const Predicate = enum(i64) { eq, ne, slt, sle, sgt, sge, ult, ule, ugt, uge };
const Unit = opaque {};
const H = *Unit;
const Self = @This();

extern fn rcir_make() H;
extern fn rcir_worker() ?H;
pub fn worker() error{OutOfMemory}!Self {
    return .{ .unit = rcir_worker() orelse return error.OutOfMemory };
}
extern fn rcir_release(H) void;
extern fn rcir_begin(H) void;
extern fn rcir_block(H) Block;
extern fn rcir_position(H, Block) void;
extern fn rcir_arg(H, i64, u32) Value;
extern fn rcir_slot(H, i64, i64) Value;
extern fn rcir_literal(H, i64, u64, u64) Value;
extern fn rcir_address(H, u32) Value;
extern fn rcir_offset(H, Value, i64) Value;
extern fn rcir_load(H, i64, Value, i64, i64, i32) Value;
extern fn rcir_store(H, Value, Value, i64, i64) void;
extern fn rcir_inst(H, Op, i64, Value, Value, Value, i64, i64) Value;
extern fn rcir_branch(H, Block) void;
extern fn rcir_choose(H, Value, Block, Block) void;
extern fn rcir_trap(H) void;
extern fn rcir_invoke(H, u32, Value, [*]const Type, usize, [*]const Value, ?[*]const u32, usize, i32) Value;
pub extern fn rcir_sret() u32;
extern fn rcir_result(H, Value, i64) Value;
extern fn rcir_ret(H, Value, Value) void;
extern fn rcir_finish(H) usize;
extern fn rcir_code(H) [*]const u8;
extern fn rcir_reloc_count(H) usize;
extern fn rcir_reloc_at(H) [*c]const i64;
extern fn rcir_reloc_kind(H) [*c]const i64;
extern fn rcir_reloc_symbol(H) [*c]const i64;
extern fn rcir_unwind_count(H) usize;
extern fn rcir_unwind(H) [*c]const i64;
extern fn rcir_instructions(H) usize;
extern fn rcir_locate(H, u64) void;
extern fn rcir_row_count(H) usize;
extern fn rcir_rows(H) [*c]const u64;

pub fn locate(self: Self, token: u64) void {
    rcir_locate(self.unit, token);
}

unit: H,
pub fn init() Self {
    return .{ .unit = rcir_make() };
}
pub fn deinit(self: Self) void {
    rcir_release(self.unit);
}
pub fn begin(self: Self) void {
    rcir_begin(self.unit);
    self.position(self.block());
}
pub fn block(self: Self) Block {
    return rcir_block(self.unit);
}
pub fn position(self: Self, id: Block) void {
    rcir_position(self.unit, id);
}
pub fn arg(self: Self) Value {
    return rcir_arg(self.unit, @backingInt(Type.I64), 0);
}
pub fn slot(self: Self, size: u32, alignment: u32) Value {
    std.debug.assert(alignment > 0 and std.math.isPowerOfTwo(alignment));
    return rcir_slot(self.unit, @max(1, size), alignment);
}
pub fn word(self: Self, x: u64) Value {
    return rcir_literal(self.unit, @backingInt(Type.I64), x, 0);
}
pub fn int(self: Self, x: i64) Value {
    return self.word(@bitCast(x));
}
pub fn wide(self: Self, x: u128) Value {
    return rcir_literal(self.unit, @backingInt(Type.I128), @truncate(x), @truncate(x >> 64));
}
pub fn symbol(self: Self, idx: u32) Value {
    return rcir_address(self.unit, idx);
}
pub fn ptr(self: Self, base: Value, offset: i64) Value {
    return if (offset == 0) base else rcir_offset(self.unit, base, offset);
}
pub fn read(self: Self, ty: Type, p: Value, off: i64, len: u32, signed: bool) Value {
    return rcir_load(self.unit, @backingInt(ty), p, off, len, @intFromBool(signed));
}
pub fn load(self: Self, p: Value, off: i64) Value {
    return self.read(.I64, p, off, 8, false);
}
pub fn store(self: Self, p: Value, off: i64, x: Value, len: u32) void {
    rcir_store(self.unit, p, x, off, len);
}
pub fn put(self: Self, p: Value, off: i64, x: Value) void {
    self.store(p, off, x, 8);
}
pub fn emit(self: Self, op: Op, ty: Type, x: Value, y: Value, z: Value, a: i64, b: i64) Value {
    return rcir_inst(self.unit, op, @backingInt(ty), x, y, z, a, b);
}
pub fn binary(self: Self, op: Op, x: Value, y: Value) Value {
    return self.emit(op, .I64, x, y, .none, 0, 0);
}
pub fn ext(self: Self, x: Value, width: u32, signed: bool) Value {
    if (width == 64) return x;
    return self.emit(if (signed) .SEXT else .ZEXT, .I64, x, .none, .none, width, 0);
}
pub fn cmp(self: Self, pred: Predicate, x: Value, y: Value) Value {
    return self.emit(.ICMP, .I64, x, y, .none, @backingInt(pred), 0);
}
pub fn select(self: Self, cond: Value, yes: Value, no: Value) Value {
    return self.emit(.SELECT, .I64, cond, yes, no, 0, 0);
}
pub fn copy(self: Self, dest: Value, src: Value, size: u32) void {
    if (dest == src or size == 0) return;
    if (size <= 8 and std.math.isPowerOfTwo(size)) {
        self.store(dest, 0, self.read(.I64, src, 0, size, false), size);
    } else {
        _ = self.emit(.MEMCPY, .VOID, dest, src, .none, size, 0);
    }
}
pub fn zero(self: Self, dest: Value, size: u32) void {
    if (size != 0) _ = self.emit(.MEMZERO, .VOID, dest, .none, .none, size, 0);
}
pub fn br(self: Self, dest: Block) void {
    rcir_branch(self.unit, dest);
}
pub fn condBr(self: Self, cond: Value, yes: Block, no: Block) void {
    rcir_choose(self.unit, cond, yes, no);
}
pub fn trap(self: Self) void {
    rcir_trap(self.unit);
}
pub fn call(self: Self, symbol_id: u32, args: []const Value, results: []const Type) Value {
    return rcir_invoke(self.unit, symbol_id, .none, results.ptr, results.len, args.ptr, null, args.len, 0);
}
pub fn callWith(self: Self, id: u32, args: []const Value, flags: ?[*]const u32, results: []const Type, tail: bool) Value {
    return rcir_invoke(self.unit, id, .none, results.ptr, results.len, args.ptr, flags, args.len, @intFromBool(tail));
}
pub fn indirect(self: Self, fnptr: Value, args: []const Value, results: []const Type) Value {
    return rcir_invoke(self.unit, 0xffffffff, fnptr, results.ptr, results.len, args.ptr, null, args.len, 0);
}
pub fn second(self: Self, v: Value) Value {
    return rcir_result(self.unit, v, 1);
}
pub fn ret(self: Self, x: Value, y: Value) void {
    rcir_ret(self.unit, x, y);
}
pub const Output = struct {
    bytes: []const u8,
    sites: []const i64,
    kinds: []const i64,
    symbols: []const i64,
    unwind: []const i64,
    instructions: usize,
    rows: []const u64,
};
pub fn finish(self: Self) Output {
    const h = self.unit;
    const len = rcir_finish(h);
    const n = rcir_reloc_count(h);
    const u = rcir_unwind_count(h);
    const rows = rcir_row_count(h);
    return .{
        .bytes = rcir_code(h)[0..len],
        .sites = if (n == 0) &.{} else rcir_reloc_at(h)[0..n],
        .kinds = if (n == 0) &.{} else rcir_reloc_kind(h)[0..n],
        .symbols = if (n == 0) &.{} else rcir_reloc_symbol(h)[0..n],
        .unwind = if (u == 0) &.{} else rcir_unwind(h)[0..u],
        .instructions = rcir_instructions(h),
        .rows = if (rows == 0) &.{} else rcir_rows(h)[0..rows],
    };
}

test "CIR calls and data references use Roc's native relocation shapes" {
    const b = init();
    defer b.deinit();
    b.begin();
    const x = b.arg();
    const local = b.slot(8, 8);
    b.locate(17);
    b.put(local, 0, x);
    const addr = b.symbol(0);
    const ret0 = b.call(1, &.{ local, addr }, &.{.I64});
    b.ret(ret0, .none);
    const out = b.finish();
    try std.testing.expect(out.bytes.len > 0);
    try std.testing.expectEqualSlices(i64, &.{ 1, 2, 0 }, out.kinds);
    try std.testing.expectEqualSlices(i64, &.{ 0, 0, 1 }, out.symbols);
    try std.testing.expect(out.rows.len >= 2 and out.rows[1] == 17);
    try std.testing.expect(out.unwind.len >= 3 and out.unwind.len % 3 == 0);
    b.begin();
    const arg0 = b.arg();
    const yes = b.block();
    const no = b.block();
    b.condBr(b.cmp(.ne, arg0, b.word(0)), yes, no);
    b.position(yes);
    b.ret(b.binary(.ADD, arg0, b.word(1)), .none);
    b.position(no);
    b.ret(b.word(0), .none);
    const leaf = b.finish();
    try std.testing.expect(leaf.bytes.len > 0);
    try std.testing.expectEqual(0, leaf.sites.len);
}
