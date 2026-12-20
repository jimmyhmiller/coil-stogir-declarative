// Translate Stogir's code, location rows and relocations to Roc's owning
// procedure artifact. The normal Roc composer and fast linker do placement.
const std = @import("std");
const layout = @import("layout");
const lir = @import("lir");
const CodeGen = @import("backend").dev.LirCodeGenMod;
const Cir = @import("cir.zig");
const Self = @This();
pub const CG = CodeGen.LirCodeGen(.arm64mac);
pub const Pid = lir.LirProcSpecId;
const Value = Cir.Value;
const Abi = @import("convention.zig");
const Target = union(enum) {
    proc: Pid,
    rc: u64,
    symbol: u32,
};
const Allocator = std.mem.Allocator;

arena: Allocator,
cg: *CG,
targets: std.ArrayList(Target) = .empty,
incoming: Abi.Args = .{},
failures: std.AutoHashMapUnmanaged(u32, lir.LIR.FailureMeaning) = .empty,
outgoing: std.AutoHashMapUnmanaged(u32, Abi.Args) = .empty,

fn add(self: *Self, target: Target) Allocator.Error!u32 {
    const index: u32 = @intCast(self.targets.items.len);
    try self.targets.append(self.arena, target);
    return index;
}

pub fn external(self: *Self, name: []const u8) !u32 {
    const symbol = try self.cg.internSymbolName(name, .shared);
    return self.add(.{ .symbol = @backingInt(symbol) });
}

pub fn proc(self: *Self, id: Pid) !u32 {
    const spec = self.cg.store.getProcSpecImmediate(id);
    if (spec.linked) {
        var buf: [lir.ProcIdentity.symbol_name_len]u8 = undefined;
        return self.external(spec.identity.writeSymbolName(&buf));
    }
    if (spec.external or spec.is_static_initializer) return error.InvalidCallTarget;
    return self.add(.{ .proc = id });
}

pub fn rc(self: *Self, key: layout.RcHelperKey, atomicity: lir.LIR.RcAtomicity) !u32 {
    const encoded = key.encode() | (@as(u64, @backingInt(atomicity)) << layout.RcHelperKey.encoded_bits);
    const item = try self.cg.rc_helper_scheduled.getOrPut(encoded);
    if (!item.found_existing) {
        try self.cg.rc_helper_worklist.append(self.cg.allocator, .{ .key = key, .atomicity = atomicity });
    }
    return self.add(.{ .rc = encoded });
}

pub fn literal(self: *Self, backing: @import("base").StringLiteral.Idx) !u32 {
    const strings = self.cg.static_strings;
    const index = strings.ordinal(backing) orelse return error.MissingLiteral;
    const symbol = try self.cg.codegen.symbols.internInternal(self.cg.allocator, strings.entries[index].symbol_name, .shared);
    return self.add(.{ .symbol = @backingInt(symbol) });
}
pub fn constant(self: *Self, id: lir.LIR.StaticDataId) !u32 {
    const owner = self.cg.borrowed_static_data_symbols orelse self.cg;
    const info = owner.static_data_symbols.get(id) orelse return error.MissingConstant;
    const symbol = try self.cg.codegen.symbols.internInternal(self.cg.allocator, info.name, .program);
    self.cg.fragment_context.static_data = true;
    return self.add(.{ .symbol = @backingInt(symbol) });
}

// PAGE21/PAGEOFF12 are direct references into the final image. Roc resolves
// the same shared names it uses for cross-unit data and procedure references.
fn addressSymbol(self: *Self, target: Target) !u32 {
    var buf: [lir.ProcIdentity.symbol_name_len]u8 = undefined;
    const name = switch (target) {
        .symbol => |symbol| return symbol,
        .proc => |id| self.cg.store.getProcSpecImmediate(id).identity.writeSymbolName(&buf),
        .rc => |key| try CodeGen.compiledRcHelperSymbolName(self.arena, self.cg.layout_store, key),
    };
    return @backingInt(try self.cg.internSymbolName(name, .shared));
}

fn targetAt(self: *Self, id: i64) !Target {
    if (id < 0) return error.BadRelocation;
    if (id < self.targets.items.len) return self.targets.items[@intCast(id)];
    const runtime = [_][]const u8{ "memcpy", "memset", "memmove", "__divti3", "__udivti3", "__modti3", "__umodti3" };
    const k = id - 0x40000000;
    if (k < 0 or k >= runtime.len) return error.BadRelocation;
    return .{ .symbol = @backingInt(try self.cg.internSymbolName(runtime[@intCast(k)], .shared)) };
}

fn relocation(self: *Self, offset: usize, kind: i64, target: Target) !void {
    const cg = self.cg;
    switch (kind) {
        0 => switch (target) {
            .symbol => |sym| try cg.appendAssembledRelocation(.{ .linked_function = .{
                .offset = offset,
                .symbol = @fromBackingInt(sym),
                .kind = .aarch64_call26,
            } }),
            .proc, .rc => {
                const ref: CG.CodeRefTarget = switch (target) {
                    .proc => |id| .{ .proc = id },
                    .rc => |key| .{ .rc_helper = key },
                    .symbol => unreachable,
                };
                try cg.codegen.registerAssembledCallSite(offset);
                try cg.code_refs.append(cg.allocator, .{ .site = offset, .form = .call, .target = ref });
            },
        },
        1, 2 => try cg.appendAssembledRelocation(.{ .linked_data = .{
            .offset = offset,
            .symbol = @fromBackingInt(try self.addressSymbol(target)),
            .kind = if (kind == 1) .page21 else .pageoff12,
        } }),
        else => return error.UnhandledRelocation,
    }
}

// Stogir records triples of byte offset, unwind register and CFA distance.
// The first epilogue bounds the prologue, even for leaf procedures.
fn frame(out: Cir.Output) !CG.AssembledFrame {
    if (out.unwind.len % 3 != 0) return error.MalformedUnwind;
    var result = CG.AssembledFrame{
        .prologue_size = 0,
        .stack_alloc = 0,
        .frame_size = 0,
        .callee_saved_mask = 0,
        .epilogue_offset = @intCast(out.bytes.len - 4),
        .uses_frame_pointer = false,
    };
    var i: usize = 0;
    while (i < out.unwind.len) : (i += 3) {
        const loc = out.unwind[i];
        const reg = out.unwind[i + 1];
        const delta = out.unwind[i + 2];
        if (loc < 0 or loc > out.bytes.len) return error.MalformedUnwind;
        if (reg == -1) {
            result.epilogue_offset = @intCast(loc);
            break;
        }
        if (reg == 31 and delta > 0) {
            result.frame_size = @max(result.frame_size, @as(u32, @intCast(delta)));
        } else if (reg == 29 and delta > 0) {
            result.uses_frame_pointer = true;
        } else if (reg >= 19 and reg <= 28 and delta < 0) {
            result.callee_saved_mask |= @as(u32, 1) << @intCast(reg);
        }
        result.prologue_size = @intCast(loc);
    }
    result.stack_alloc = result.frame_size -| (if (result.uses_frame_pointer) @as(u32, 16) else 0);
    return result;
}

pub fn publish(self: *Self, id: Pid, out: Cir.Output) !void {
    if (out.bytes.len == 0 or out.bytes.len % 4 != 0 or out.rows.len % 2 != 0) return error.InvalidBody;
    const cg = self.cg;
    var info = try frame(out);
    var emitter = Abi.Emitter.init(self.arena);
    defer emitter.deinit();
    try self.incoming.incoming(&emitter);
    const prefix = emitter.buf.items.len;
    const adapt = prefix != 0 or self.outgoing.count() != 0;
    var sites: []const i64 = out.sites;
    if (adapt) {
        try emitter.buf.appendSlice(self.arena, out.bytes);
        const shifted = try self.arena.alloc(i64, out.sites.len);
        for (out.sites, out.symbols, out.kinds, shifted) |site, sym, kind, *new| {
            if (site < 0 or site + 4 > out.bytes.len or @mod(site, 4) != 0) return error.InvalidSite;
            const origin = prefix + @as(usize, @intCast(site));
            new.* = @intCast(origin);
            if (kind == 0 and sym >= 0) {
                if (self.outgoing.get(@intCast(sym))) |args| {
                    const stub = emitter.buf.items.len;
                    new.* = @intCast(try args.outgoing(&emitter));
                    try Abi.bind(&emitter, origin, stub);
                }
            }
        }
        sites = shifted;
        info.prologue_size += @intCast(prefix);
        info.epilogue_offset += @intCast(prefix);
    }
    const bytes = if (adapt) emitter.buf.items else out.bytes;
    const start = try cg.appendAssembledRegion(bytes, .{ .proc = id }, 0, info);
    try cg.registerAssembledProc(cg.store.getProcSpecImmediate(id).identity, start);
    for (sites, out.symbols, out.kinds) |site, symbol, kind| {
        if (site < 0 or site + 4 > bytes.len or @mod(site, 4) != 0) return error.InvalidSite;
        const at = start + @as(usize, @intCast(site));
        try self.relocation(at, kind, try self.targetAt(symbol));
        // During compile-time evaluation a failed read of a not-yet-ready
        // producer is retryable. Roc identifies that read by the return PC.
        if (kind == 0) {
            if (self.failures.get(@intCast(symbol))) |meaning| {
                try cg.appendAssembledFailureSite(.{ .offset = @intCast(at + 4), .meaning = meaning });
            }
        }
    }
    var i: usize = 0;
    while (i < out.rows.len) : (i += 2) {
        const token = out.rows[i + 1];
        if (token == 0 or out.rows[i] >= out.bytes.len) continue;
        const stmt: lir.CFStmtId = @fromBackingInt(@intCast(token - 1));
        const loc = cg.store.stmtLoc(stmt);
        if (loc.hasLocation() and !cg.store.stmtOriginKind(stmt).isArcInserted()) {
            try cg.appendAssembledLineEntry(.{
                .offset = @intCast(start + prefix + out.rows[i]),
                .loc = loc,
                .region = cg.store.stmtRegion(stmt),
            });
        }
    }
}
