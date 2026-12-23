"""Random functions that call and are called by C, as the RISC-V convention has it (lp64d).

write(count, seed) gives CIR and C. Function `each_K` of the CIR mixes its parameters into a
word, calls the C function `peer_K` with values it has, mixes in what that gives, and returns
something made of the word. The C has `peer_K`, and `same_K`, which is `each_K` over again; its
`main` calls both with the same arguments and returns 1 for a difference, having said which.

A record is passed here as compilers lower one for this convention: a record of two fields of 8
bytes as two values that go together, a larger one as its address. One of 8 bytes or less with
two fields is not here: whether it takes one register or two depends on what is left, which is
for the compiler to count."""
import random

SIZED, SEXT, ZEXT = 24, 0x8080, 0x400
SRET, UNNAMED, ADDRESS, ALIGN16 = 0x100, 0x200, 0x2000, 0x10000000


def narrow(log, signed):
    return (log + 1) << SIZED | (SEXT if signed else ZEXT)


# C type, the CIR types of its values, the flags of each.
KINDS = {
    "i64": ("int64_t", ["i64"], [0]),
    "i32": ("int32_t", ["i64"], [narrow(2, True)]),
    "u32": ("uint32_t", ["i64"], [narrow(2, False)]),
    "i16": ("int16_t", ["i64"], [narrow(1, True)]),
    "u8": ("uint8_t", ["i64"], [narrow(0, False)]),
    "f64": ("double", ["f64"], [0]),
    "f32": ("float", ["f32"], [0]),
    "i128": ("__int128", ["i128"], [0]),
    "ii": ("struct ii", ["i64", "i64"], [1 << 16, 0]),
    "dd": ("struct dd", ["f64", "f64"], [1 << 16, 0]),
    "id": ("struct id", ["i64", "f64"], [1 << 16, 0]),
    "di": ("struct di", ["f64", "i64"], [1 << 16, 0]),
    "big": ("struct big", ["i64"], [ADDRESS]),
}
WEIGHTS = [("i64", 6), ("i32", 2), ("u32", 3), ("i16", 1), ("u8", 1), ("f64", 6), ("f32", 3), ("i128", 2),
           ("ii", 2), ("dd", 2), ("id", 2), ("di", 2), ("big", 1)]
# What C passes past the named ones: narrower integers and floats are widened first.
UNNAMED_KINDS = ["i64", "i32", "u32", "f64", "f64", "i128", "ii", "dd", "di", "big"]
BITS = {"i32": ("sext", 32), "u32": ("zext", 32), "i16": ("sext", 16), "u8": ("zext", 8)}
FIELDS = {"ii": "ii", "dd": "dd", "id": "id", "di": "di", "big": "iii"}

HEAD = """#include <stdint.h>
#include <stdarg.h>
#include <stddef.h>
struct ii { int64_t a, b; };
struct dd { double a, b; };
struct id { int64_t a; double b; };
struct di { double a; int64_t b; };
struct big { int64_t a, b, c; };
typedef uint64_t W;
#define APART __attribute__((noinline))
static inline W of_d(double x) { W r; __builtin_memcpy(&r, &x, 8); return r; }
static inline W of_f(float x) { uint32_t r; __builtin_memcpy(&r, &x, 4); return r; }
#define MIX(x) (h = (h ^ (W)(x)) * 1099511628211u)
"""


class Cir:
    def __init__(self):
        self.lines, self.n = [], 0

    def op(self, text, ty=None):
        self.n += 1
        self.lines.append(f"    %t{self.n}{': ' + ty if ty else ''} = {text}")
        return f"%t{self.n}"

    def mix(self, h, value, ty):
        """The word `h` with a value of CIR type `ty` mixed in."""
        if ty == "i128":
            return self.mix(self.mix(h, self.op(f"lo {value}"), "i64"), self.op(f"hi {value}"), "i64")
        if ty != "i64":
            value = self.op(f"bitcast {value}", "i64")
            if ty == "f32":
                value = self.op(f"zext {value} [bits=32]", "i64")
        return self.op(f"mul {self.op(f'xor {h}, {value}')}, 1099511628211")


def c_mix(kind, x):
    if kind in FIELDS:
        return " ".join(f"MIX({'of_d' if f == 'd' else ''}({x}.{n}));" for f, n in zip(FIELDS[kind], "abc"))
    if kind == "i128":
        return f"MIX({x}); MIX({x} >> 64);"
    return f"MIX({'of_d' if kind == 'f64' else 'of_f' if kind == 'f32' else ''}({x}));"


def c_made(kind, h):
    """A value of `kind` made of word `h`."""
    ty = KINDS[kind][0]
    if kind in FIELDS:
        return f"({ty}){{" + ", ".join(
            f"(double)(int32_t)({h} >> {i})" if f == "d" else f"(int64_t)({h} + {i})"
            for i, f in enumerate(FIELDS[kind])) + "}"
    if kind == "i128":
        return f"(__int128)((unsigned __int128)({h} + 1) << 64 | {h})"
    return f"({ty})(int32_t)({h})" if kind in ("f64", "f32") else f"({ty})({h})"


def cir_made(cir, kind, h, leaving):
    """The values of a `kind` made of word `h`; as C would have them in registers, if `leaving`."""
    def double(i, ty="f64"):
        word = cir.op(f"lshr {h}, {i}") if i else h
        return cir.op(f"sitofp {cir.op(f'sext {word} [bits=32]', 'i64')}", ty)

    def plus(i):
        return cir.op(f"add {h}, {i}") if i else h
    if kind in ("ii", "dd", "id", "di"):
        return [double(i) if f == "d" else plus(i) for i, f in enumerate(FIELDS[kind])]
    if kind == "big":
        at = cir.op("alloca [size=24, align=8]")
        for i in range(3):
            cir.lines.append(f"    store {at}, {plus(i)} [bytes=8, offset={8 * i}]")
        return [at]
    if kind == "i128":
        return [cir.op(f"pair {h}, {plus(1)}")]
    if kind in ("f64", "f32"):
        return [double(0, kind)]
    if kind in BITS:
        how, bits = BITS[kind]
        # A function gives back 32 bits with their sign, whatever their type.
        return [cir.op(f"{'sext' if leaving and bits == 32 else how} {h} [bits={bits}]", "i64")]
    return [h]


def mix_values(cir, h, kind, values):
    if kind == "big":
        for i in range(3):
            h = cir.mix(h, cir.op(f"load {values[0]} [offset={8 * i}, bytes=8]", "i64"), "i64")
        return h
    for value, ty in zip(values, KINDS[kind][1]):
        h = cir.mix(h, value, ty)
    return h


def write(count, seed=1):
    rng = random.Random(seed)
    cir, c, table = [], [HEAD], []
    kinds, weights = zip(*WEIGHTS)

    def some(low, high):
        return rng.choices(kinds, weights, k=rng.randint(low, high))

    for k in range(count):
        mine, own = some(0, 14), rng.choice(kinds)
        named, gives = some(0, 14), rng.choice(kinds)
        unnamed = []
        if rng.random() < 0.35:
            # The last one named is of a type C does not widen past the named ones.
            named = some(0, 5) + [rng.choice(UNNAMED_KINDS)]
            unnamed = rng.choices(UNNAMED_KINDS, k=rng.randint(0, 10))
        # A call that ends the function needs no more of the stack than the function was given:
        # it has the function's own parameters, or all it passes goes in registers.
        last = not unnamed and rng.random() < 0.4
        if last and rng.random() < 0.5:
            mine = [p for p in mine if p != "big"]
            named = list(mine)
        held = [ty for p in named for ty in KINDS[p][1]]
        last = last and "big" not in named and (named == mine or (
            sum(ty in ("f64", "f32") for ty in held) <= 8
            and sum({"i64": 1, "i128": 2}.get(ty, 0) for ty in held) <= 8))
        if last:
            gives = own = rng.choice(["i64", "f64", "f32", "ii", "di", "i128"])
        variadic = bool(unnamed)

        # C: the function called, and the same as the CIR.
        proto = ", ".join(f"{KINDS[p][0]} p{i}" for i, p in enumerate(named)) or "void"
        ty = KINDS[gives][0]
        body = [f"W h = {k + 1};"] + [c_mix(p, f"p{i}") for i, p in enumerate(named)]
        if variadic:
            body.append(f"va_list l; va_start(l, p{len(named) - 1});")
            body += [f"{{ {KINDS[p][0]} x = va_arg(l, {KINDS[p][0]}); {c_mix(p, 'x')} }}" for p in unnamed]
            body.append("va_end(l);")
        c.append(f"APART {ty} peer_{k}({proto}{', ...' if variadic else ''}) {{ {' '.join(body)} return {c_made(gives, 'h')}; }}")

        mine_proto = ", ".join(f"{KINDS[p][0]} p{i}" for i, p in enumerate(mine)) or "void"
        # Each argument is a parameter of its kind, or made of the word.
        choice = []
        for p in named + unnamed:
            have = [i for i, q in enumerate(mine) if q == p and p != "big"]
            choice.append(rng.choice(have) if have and rng.random() < 0.8 else None)
        passed = ", ".join(c_made(p, "h") if at is None else f"p{at}" for p, at in zip(named + unnamed, choice))
        body = ["W h = 7;"] + [c_mix(p, f"p{i}") for i, p in enumerate(mine)]
        if last:
            body.append(f"return peer_{k}({passed});")
        else:
            body.append(f"{ty} r = peer_{k}({passed}); {c_mix(gives, 'r')}")
            body += [c_mix(p, f"p{i}") for i, p in enumerate(mine) if i % 2 == 0]
            body.append(f"return {c_made(own, 'h')};")
        c.append(f"extern {KINDS[own][0]} each_{k}({mine_proto});")
        c.append(f"static APART {KINDS[own][0]} same_{k}({mine_proto}) {{ {' '.join(body)} }}")
        made = ", ".join(c_made(p, f"(s * {2 * i + 3}u + (s >> 7))") for i, p in enumerate(mine))
        c.append(f"static int try_{k}(W s) {{ {KINDS[own][0]} x = each_{k}({made}), y = same_{k}({made}); "
                 f"W h = 1; {c_mix(own, 'x')} W a = h; h = 1; {c_mix(own, 'y')} return a != h; }}")
        table.append(f"try_{k}")

        # CIR.
        f = Cir()
        params, values = [], []
        if own == "big":
            params.append(f"%out: i64 [flags={ADDRESS:#x}, sret=true]")
        for i, p in enumerate(mine):
            names = []
            for j, (t, flags) in enumerate(zip(*KINDS[p][1:])):
                names.append(f"%p{i}_{j}")
                params.append(f"%p{i}_{j}: {t}" + (f" [flags={flags:#x}]" if flags else ""))
            values.append(names)
        h = f.op("const [low=7]", "i64")
        for p, names in zip(mine, values):
            h = mix_values(f, h, p, names)
        args = []
        results = [] if gives == "big" else KINDS[gives][1]
        if gives == "big":
            out = f.op("alloca [size=24, align=8]")
            args.append(f"{out}!{SRET:#x}")
        for i, (p, at) in enumerate(zip(named + unnamed, choice)):
            past = i >= len(named)
            for v, flags in zip(cir_made(f, p, h, False) if at is None else values[at], KINDS[p][2]):
                flags |= UNNAMED if past else 0
                args.append(f"{v}!{flags:#x}" if flags else v)
        arrow = "void" if not results else results[0] if len(results) == 1 else "(" + ", ".join(results) + ")"
        called = f"@peer_{k}({', '.join(args)}) -> {arrow}"
        returns = "void" if own == "big" else KINDS[own][1][0] if len(KINDS[own][1]) == 1 else "(" + ", ".join(KINDS[own][1]) + ")"
        if last:
            f.lines.append(f"    tailcall {called}")
        else:
            names = [f"%r{i}" for i in range(len(results))]
            f.lines.append(f"    {', '.join(names)}{' = ' if names else ''}call {called}")
            if gives == "big":
                names = [out]
            elif gives in BITS:
                how, bits = BITS[gives]
                names = [f.op(f"{how} {names[0]} [bits={bits}]", "i64")]
            h = mix_values(f, h, gives, names)
            for i, p in enumerate(mine):
                if i % 2 == 0:
                    h = mix_values(f, h, p, values[i])
            if own == "big":
                for i in range(3):
                    f.lines.append(f"    store %out, {f.op(f'add {h}, {i}')} [bytes=8, offset={8 * i}]")
                f.lines.append("    ret")
            else:
                f.lines.append("    ret " + ", ".join(cir_made(f, own, h, True)))
        cir.append(f"fn @each_{k}({', '.join(params)}) -> {returns} {{\nentry:\n" + "\n".join(f.lines) + "\n}\n")
    c.append("static int (*const tries[])(W) = {" + ", ".join(table) + "};")
    c.append("""#define PUT(c) (*(volatile char *)0x10000000 = (c))
int main(void) {
    int bad = 0;
    for (int k = 0; k < (int)(sizeof tries / sizeof *tries); k++)
        for (W s = 1; s; s = s * 6364136223846793005u + 1442695040888963407u, s = s >> 61 ? s : 0)
            if (tries[k](s)) {
                bad = 1;
                for (int d = 10000; d; d /= 10) PUT('0' + k / d % 10);
                PUT('\\n');
                break;
            }
    return bad;
}
#include "output-start.h"
""")
    return "\n".join(cir), "\n".join(c)
