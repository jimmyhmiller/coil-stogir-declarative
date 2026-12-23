"""One small function for each operation of CIR, at each width and with constants of each size.

write() gives the CIR, and a C header with a line for each: X(name, what it gives), that being
'i' for a word, and 'd' and 's' for the bits of a double and of a single, whose NaNs are all one.
Every function takes three words. operations.c calls them with values from a list and sums up
what they give, so that two machines, or two levels, are compared by their sums.

Each that is one block is there again as NAME_crowded: computed while more integers and floating
values than there are registers for are to be read after it, of which it gives the sum as well. An
operation that writes a register nobody knows it writes changes that."""

INTEGER = "add sub mul and or xor shl lshr ashr sdiv udiv srem urem".split()
SHIFTS = ("shl", "lshr", "ashr")
ORDERS = "eq ne slt sle sgt sge ult ule ugt uge".split()
FLOATING_ORDERS = "oeq one olt ole ogt oge une ueq ord uno ult ule ugt uge slt sle".split()
CONSTANTS = (0, 1, 5, -7, 2047, 2048, -2048, -2049, 0x12345678, 1 << 40)
WIDE = ["%w = pair %a, %b"]
# Both words of the 128-bit %z.
BOTH = ["%l = lo %z", "%h = hi %z", "%r = xor %l, %h"]
WAYS = ["condbr %t, yes, no", "", "yes:", "ret %b", "", "no:", "%r = add %c, 1"]
# Two words of memory, with something of `n` bytes at the end of the first; and all there is
# to know of them after.
def memory(n):
    return ["%m = alloca [size=64, align=16]", "store %m, %a [bytes=8]", "store %m, %b [bytes=8, offset=8]",
            f"%p = addi %m [offset={8 - n if n < 8 else 0}]"]
AFTER = ["%u: i64 = load %m [bytes=8]", "%v: i64 = load %m [offset=8, bytes=8]", "%w = mul %u, 31",
         "%x = add %w, %v", "%y = mul %x, 31", "%r = add %y, %q"]


CROWD = 34


def crowded(body, gives):
    """The one block `body`, with what is said above around it. The floating values are whole
    numbers small enough for their sums to be exact."""
    before = [line for v in "abc" for line in (f"%{v}_low = and %{v}, 4095", f"%{v}_d: f64 = sitofp %{v}_low")]
    after = []
    for i in range(CROWD):
        v = "abc"[i % 3]
        before += [f"%i_{i} = add %{v}, {i * 37 + 1}", f"%n_{i} = add %{v}_low, {i * 37 + 1}", f"%d_{i}: f64 = sitofp %n_{i}"]
    # What is a NaN on one machine is one on another, but not the same one.
    after += ["%sum_0 = copy %r"] if gives == "i" else [
        f"%size = and %r, {(1 << (63 if gives == 'd' else 31)) - 1}",
        f"%sum_0 = icmp %size, {0x7ff << 52 if gives == 'd' else 0xff << 23} [predicate=ult]"]
    after += ["%all_0: f64 = fadd %d_0, %d_0"]
    for i in range(CROWD):
        after += [f"%by_{i} = mul %sum_{i}, 31", f"%sum_{i + 1} = add %by_{i}, %i_{i}"]
        after += [f"%twice_{i}: f64 = fadd %all_{i}, %all_{i}", f"%all_{i + 1}: f64 = fadd %twice_{i}, %d_{i}"] if i < 24 else [
                  f"%all_{i + 1}: f64 = fadd %all_{i}, %d_{i}"]
    return before + body + after + [f"%whole: i64 = fptosi %all_{CROWD} [bits=64]", f"%crowd = xor %sum_{CROWD}, %whole"]


def functions():
    made = []

    def f(name, body, gives="i"):
        made.append((name.replace("-", "m"), body, gives))

    for o in INTEGER:
        shift = o in SHIFTS
        f(f"{o}64", [f"%r = {o} %a, %b"])
        for k in CONSTANTS:
            f(f"{o}_k{k}", [f"%r = {o} %a, {k}"])
            f(f"{o}_l{k}", [f"%r = {o} {k}, %a"])
        f(f"{o}128", WIDE + ["%b1 = or %b, 1", "%x = pair %b1, %c", f"%z = {o} %w, {'%b' if shift else '%x'}"] + BOTH)
        if o in ("sdiv", "udiv", "srem", "urem"):
            # By every value and by zero, which no routine is asked for.
            f(f"{o}128_any", WIDE + ["%n: i128 = sext %c [bits=64]", f"%z = {o} %w, %n"] + BOTH)
            for k in (0, 7, -1):
                f(f"{o}128_k{k}", WIDE + [f"%n: i128 = sext {k} [bits=64]", f"%z = {o} %w, %n"] + BOTH)
        for w in (8, 16, 32):
            f(f"{o}{w}", [f"%x: i{w} = trunc %a"] + ([] if shift else [f"%y: i{w} = trunc %b"])
              + [f"%z = {o} %x, {'%b' if shift else '%y'}", f"%r = zext %z [bits={w}]"])
    for o in ("neg", "not"):
        f(o, [f"%r = {o} %a"])
        f(f"{o}128", WIDE + [f"%z = {o} %w"] + BOTH)
    for o in ("smulh", "umulh"):
        f(o, [f"%r = {o} %a, %b"])
    for w in (8, 16, 32, 64, 24, 5, 1):
        for o in ("rotl", "rotr"):
            f(f"{o}{w}", [f"%r = {o} %a, %b [w={w}]"])
        for o in ("clz", "ctz", "popcnt", "bitrev"):
            f(f"{o}{w}", [f"%r = {o} %a [w={w}]"])
        for o in ("sext", "zext"):
            f(f"{o}{w}", [f"%r: i64 = {o} %a [bits={w}]"])
            f(f"{o}{w}_128", [f"%z: i128 = {o} %a [bits={w}]", "%l = lo %z", "%h = hi %z", "%r = sub %l, %h"])
        if w in (16, 32, 64):
            f(f"bswap{w}", [f"%r = bswap %a [w={w}]"])
        if w in (8, 16, 32, 64):
            for o in ("addo", "subo", "mulo"):
                for signed, how in enumerate(("zext", "sext")):
                    f(f"{o}{w}_{signed}", [f"%x: i64 = {how} %a [bits={w}]", f"%y: i64 = {how} %b [bits={w}]",
                                           f"%r = {o} %x, %y [w={w}, signed={signed}]"])
    for p in ORDERS:
        f(f"icmp_{p}", [f"%r = icmp %a, %b [predicate={p}]"])
        for x, y in ("cb", "bc"):
            f(f"icmp128{x}_{p}", WIDE + [f"%x = pair %{x}, %{y}", f"%r = icmp %w, %x [predicate={p}]"])
        for k in (0, 5, -3, 4096):
            f(f"icmp_{p}_k{k}", [f"%r = icmp %a, {k} [predicate={p}]"])
        for w in (8, 16, 32):
            f(f"icmp{w}_{p}", [f"%x: i{w} = trunc %a", f"%y: i{w} = trunc %b", f"%r = icmp %x, %y [predicate={p}]"])
        f(f"select_{p}", [f"%t = icmp %a, %b [predicate={p}]", "%r = select %t, %b, %c"])
        f(f"branch_{p}", [f"%t = icmp %a, %b [predicate={p}]"] + WAYS)
        f(f"branch_{p}_0", [f"%t = icmp %a, 0 [predicate={p}]"] + WAYS)
    f("select128", WIDE + ["%x = pair %b, %c", "%t = icmp %a, %c [predicate=slt]", "%z = select %t, %w, %x"] + BOTH)
    for scale in (0, 1, 2, 3, 8, 24, 100):
        for offset in (-40, 100000):
            f(f"ptradd{scale}_{offset}", [f"%r = ptradd %a, %b [scale={scale}, offset={offset}]"])

    for t, gives in (("f64", "d"), ("f32", "s")):
        given = []
        for v in "abc":
            given += ([f"%{v}f: f64 = bitcast %{v}"] if t == "f64" else
                      [f"%{v}w: f64 = bitcast %{v}", f"%{v}f: f32 = fptrunc %{v}w"])
        back = ["%r: i64 = bitcast %f"]
        for o in "fadd fsub fmul fdiv fmin fmax fminnm fmaxnm".split():
            f(f"{o}_{t}", given + [f"%f = {o} %af, %bf"] + back, gives)
        if t == "f32":   # Of the bits as given: a conversion would make a signaling NaN quiet.
            bits = [line for v in "ab" for line in (f"%{v}f: f32 = bitcast %{v}",)]
            for o in "fmin fmax fminnm fmaxnm".split():
                f(f"{o}_bits", bits + [f"%f = {o} %af, %bf"] + back, gives)
        for o in "fneg fabs fsqrt".split():
            f(f"{o}_{t}", given + [f"%f = {o} %af"] + back, gives)
        for mode in "even up down zero away".split():
            f(f"frint_{mode}_{t}", given + [f"%f = frint %af [mode={mode}]"] + back, gives)
        f(f"fma_{t}", given + ["%f = fma %af, %bf, %cf"] + back, gives)
        for p in FLOATING_ORDERS:
            compare = f"fcmp %af, %bf [predicate={p}]"
            f(f"fcmp_{p}_{t}", given + [f"%r = {compare}"])
            f(f"fselect_{p}_{t}", given + [f"%t = {compare}", "%f = select %t, %bf, %cf"] + back, gives)
            f(f"fbranch_{p}_{t}", given + [f"%t = {compare}"] + WAYS)
        for b in (32, 64):
            for o in ("fptosi", "fptoui"):
                f(f"{o}{b}_{t}", given + [f"%r: i64 = {o} %af [bits={b}]"])
        for o in ("sitofp", "uitofp"):
            f(f"{o}_{t}", [f"%f: {t} = {o} %a"] + back, gives)
    f("fpext", ["%w: f64 = bitcast %a", "%s: f32 = fptrunc %w", "%f: f64 = fpext %s", "%r: i64 = bitcast %f"], "d")

    for n in (1, 2, 4, 8):
        for signed in ("false", "true"):
            f(f"load{n}_{signed}", memory(n)[:3] + [f"store %m, %c [bytes={n}, offset=5]",
                                                    f"%r: i64 = load %m [offset=4, bytes={n}, signed={signed}]"])
        for how in "add sub and or xor exchange smax smin umax umin".split():
            f(f"rmw{n}_{how}", memory(n) + [f"%q = atomic-rmw %p, %c [how={how}, bytes={n}]"] + AFTER)
        for found in (0, 1):
            expected = f"%e: i64 = load %p [bytes={n}]" if found else "%e = copy %b"
            f(f"cmpxchg{n}_{found}", memory(n) + [expected, f"%q = cmpxchg %p, %e, %c [bytes={n}]"] + AFTER)
    ends = ["", "z:", "ret 10", "", "o:", "ret 11", "", "m:", "ret 12", "", "l:", "ret %b", "", "h:", "ret %c", "",
            "none:", "%r = add %a, 9"]
    f("switch_far", ["switch %a, none, 0: z, 1: o, -1: m, 100000: l, 4294967296: h"] + ends)
    f("switch_near", ["%i = and %a, 15", "switch %i, none, 0: z, 1: o, 2: m, 3: l, 4: h, 5: z, 6: o, 7: m, 8: l, 9: h"] + ends)
    for size in (3, 8, 31, 64, 200):
        f(f"copy{size}", ["%m = alloca [size=256, align=8]", "%n = alloca [size=256, align=8]",
                          f"memzero %m [bytes={size}]", "store %m, %a [bytes=2]", "store %m, %b [bytes=1, offset=2]",
                          f"memcpy %n, %m [bytes={size}]", "%x: i64 = load %n [bytes=2]",
                          "%y: i64 = load %n [bytes=1, offset=2]", f"%z: i64 = load %n [bytes=1, offset={size - 1}]",
                          "%w = mul %x, 31", "%v = add %w, %y", "%u = mul %v, 31", "%r = add %u, %z"])
    # Shapes: a branch over more than it reaches, a frame an instruction cannot say a place in
    # the end of, and room made as the function runs.
    over = ["%x0 = xor %c, 1"] + [f"%x{i} = {('add', 'mul', 'xor')[i % 3]} %x{i - 1}, %{'abc'[i % 3]}" for i in range(1, 4001)]
    f("far", ["%t = icmp %a, %b [predicate=slt]", "condbr %t, yes, no", "", "yes:"] + over
      + ["ret %x4000", "", "no:", "%r = add %c, 1"])
    f("frame", ["%m = alloca [size=300000, align=16]", "store %m, %a [bytes=8]", "store %m, %b [bytes=8, offset=299992]",
                "store %m, %c [bytes=4, offset=5000]", "%x: i64 = load %m [bytes=8]",
                "%y: i64 = load %m [bytes=8, offset=299992]", "%z: i64 = load %m [bytes=4, offset=5000]",
                "%w = mul %x, 31", "%v = add %w, %y", "%u = mul %v, 31", "%r = add %u, %z"])
    for align in (16, 64):
        f(f"room{align}", ["%n = and %a, 1023", "%size = add %n, 16", f"%m = dynalloca %size [align={align}]",
                           "store %m, %b [bytes=8]", "%at = add %m, %n", "store %at, %c [bytes=8, offset=8]",
                           "%k = dynalloca 48 [align=16]", "store %k, %a [bytes=8, offset=40]",
                           "%x: i64 = load %m [bytes=8]", "%y: i64 = load %at [bytes=8, offset=8]",
                           f"%low = and %m, {align - 1}", "%w = mul %x, 31", "%v = add %w, %y", "%r = add %v, %low"])
    return made + [(name + "_crowded", crowded(body, gives), "i") for name, body, gives in made
                   if name != "far" and not any(line.endswith(":") for line in body)]


def write():
    cir, header = [], []
    for name, body, gives in functions():
        lines = "".join(f"{'' if not line or line.endswith(':') else '    '}{line}\n" for line in body)
        cir.append(f"fn @{name}(%a: i64, %b: i64, %c: i64) -> i64 {{\nentry:\n{lines}    ret %{'crowd' if name.endswith('_crowded') else 'r'}\n}}\n")
        header.append(f"X({name}, '{gives}')\n")
    return "\n".join(cir), "".join(header)
