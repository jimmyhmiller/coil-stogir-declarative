"""Scalar kernels for vectorize.py. No headers, vector extensions or target intrinsics.

Each function has the same ABI. Extents count elements per iteration, including the
extra elements read by a stencil. The driver puts the last accessible element
immediately before a guard page. An explicit fixed count replaces n for SLP cases.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    name: str
    family: str
    code: str
    a: str
    d: str
    b: str
    extent: tuple = (1, 1, 1)
    extra: tuple = (0, 0, 0)
    fixed: int = 0
    overlap: bool = False
    inputs: str = "ordinary"

    def source(self):
        qualifier = "" if self.overlap else "restrict"
        return f"""u64 K({self.name})(void *{qualifier} out, const void *{qualifier} left,
                      const void *{qualifier} right, u64 n, u32 k) {{
    {self.d} *d = out;
    const {self.a} *a = left;
    const {self.b} *b = right;
    {self.code}
}}
"""


PREAMBLE = """typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long long u64;
typedef signed char i8;
typedef short i16;
typedef int i32;
typedef long long i64;
typedef float f32;
typedef double f64;
#define JOIN(x,y) x##y
#define PREFIXED(x,y) JOIN(x,y)
#define K(name) PREFIXED(PREFIX,name)
"""

LOOP = "for (u64 i = 0; i < n; ++i)"


def cases():
    def kernel(family, name, t, code, dst=None, rhs=None, **kw):
        return Case(name + "_" + t, family, code, t, dst or t, rhs or t, **kw)

    def store(family, name, t, expression, **kw):
        return kernel(family, name, t, f"{LOOP} d[i] = {expression}; return 0;", **kw)

    def reduce(name, t, acc, step, init="0", family="reduction", **kw):
        return kernel(family, name, t, f"{acc} s = {init}; {LOOP} {{ {step} }} return s;", **kw)

    for bits in (8, 16, 32, 64):
        u, s = f"u{bits}", f"i{bits}"
        # Narrow products must not overflow C's signed integer promotions.
        cast = "(u32)" if bits < 32 else ""
        for name, expr in (
            ("add", "a[i] + b[i]"), ("sub", "a[i] - b[i]"),
            ("mul", f"{cast}a[i] * b[i]"), ("muladd", f"{cast}a[i] * b[i] + k"),
            ("affine", "a[i] * k + 17u"), ("neg", "-a[i]"),
            ("and", "a[i] & b[i]"), ("or", "a[i] | b[i]"), ("xor", "a[i] ^ b[i]"),
            ("bitselect", "(a[i] & k) | (b[i] & ~k)"), ("not", "~a[i]"),
            ("index", "a[i] + i"), ("splat", f"({u})k"),
            ("divconst", "a[i] / 7u"), ("remconst", "a[i] % 13u"),
            ("divisor", "a[i] / (k | 1u)"), ("divpair", "a[i] / (b[i] | 1u)"),
        ):
            yield store("division" if name.startswith(("div", "rem")) else "integer", name, u, expr)
        yield store("division", "rempair", u, "a[i] % (b[i] | 1u)")
        # A narrow signed division promotes to int. For full-width
        # signed inputs exclude INT_MIN / -1 as well as a zero divisor.
        den = "(b[i] | 1)" if bits < 32 else f"((b[i] & {(1 << (bits - 1)) - 1}) | 1)"
        for name, op in (("divpair", "/"), ("rempair", "%")):
            yield store("division", name, s, f"a[i] {op} {den}")
        # Canonicalization replaces a comparison at the unsigned half
        # with a signed test against zero. Exercise both evaluation orders.
        for name, k in (("high", 1 << (bits - 1)), ("low", (1 << (bits - 1)) - 1)):
            at = f"{k}ULL" if bits > 32 else f"{k}U"
            yield store("condition", f"outside_{name}", u, f"a[i] < {at} || a[i] > {at}")
            yield store("condition", f"inside_{name}", u, f"a[i] >= {at} && a[i] <= {at}")
        for t in (u, s):
            for name, expr in (
                ("min", "a[i] < b[i] ? a[i] : b[i]"), ("max", "a[i] > b[i] ? a[i] : b[i]"),
                ("clamp", "a[i] < 3 ? 3 : a[i] > 97 ? 97 : a[i]"),
                ("select", f"a[i] < ({t})k ? b[i] : ({t})13"),
                ("cmp", "a[i] <= b[i]"), ("mask", "-(a[i] != b[i])"),
                ("range", "a[i] >= 7 && a[i] <= 80 ? b[i] : 0"),
                ("two_tests", "a[i] > 7 && b[i] < 13 ? a[i] : b[i]"),
            ):
                yield store("condition", name, t, expr)
            for op, symbol in (("min", "<"), ("max", ">")):
                yield reduce(op + "_of", t, t, f"if (a[i] {symbol} s) s = a[i];", f"({t})k")
            yield reduce("count", t, "u32", "s += a[i] < b[i];", "k", "mask reduction")
            yield reduce("count64", t, "u64", f"s += a[i] == ({t})k;", "k", "mask reduction")
            yield reduce("any", t, "u32", "s |= a[i] > b[i];", family="mask reduction")
            yield reduce("all", t, "u32", "s &= a[i] >= b[i];", "1", "mask reduction")
            yield store("shift", "shr", t, "a[i] >> 3")
            yield store("shift", "shr_uniform", t, f"a[i] >> (k & {bits-1})")
            yield store("shift", "shr_each", t, f"a[i] >> (b[i] & {bits-1})")
        yield store("shift", "shl", u, f"{cast}a[i] << 3")
        yield store("shift", "shl_uniform", u, f"{cast}a[i] << (k & {bits-1})")
        yield store("shift", "shl_each", u, f"{cast}a[i] << (b[i] & {bits-1})")
        yield store("bits", "rotl", u, f"({cast}a[i] << 5) | (a[i] >> {bits-5})")
        yield store("bits", "rotr_each", u, f"(a[i] >> (b[i] & {bits-1})) | ({cast}a[i] << ((0u-b[i]) & {bits-1}))")
        if bits >= 16:
            yield store("bits", "swap", u, f"__builtin_bswap{bits}(a[i])")
        suffix = "ll" if bits == 64 else ""
        for name, arg in (("popcount", "a[i]"), ("clz", "a[i] | 1u"), ("ctz", f"a[i] | (({u})1 << {bits-1})")):
            expr = f"__builtin_{name}{suffix}({arg})"
            yield store("bits", name, u, expr)
            yield reduce("sum_" + name, u, "u32", f"s += {expr};", family="bits")
        for name, step, init in (
            ("sum", "s += a[i];", "k"), ("product", f"s = {cast}s * a[i];", "k | 1u"),
            ("and_of", "s &= a[i];", f"({u})-1"), ("or_of", "s |= a[i];", "0"),
            ("xor_of", "s ^= a[i];", "k"), ("difference", "s -= a[i];", "k"),
            ("dot", f"s += {cast}a[i] * b[i];", "k"),
            ("sum_if", "if (b[i] > 17) s += a[i];", "k"),
        ):
            yield reduce(name, u, u, step, init)
        for wide in (32, 64):
            if wide <= bits:
                continue
            acc = f"u{wide}"
            for t in (u, s):
                yield reduce(f"sum_to{wide}", t, acc, f"s += ({acc})a[i];", "k", "widening")
                yield reduce(f"dot_to{wide}", t, acc, f"s += ({acc})a[i] * ({acc})b[i];", "k", "widening")
            yield reduce(f"sad_to{wide}", u, acc, "s += a[i] > b[i] ? a[i]-b[i] : b[i]-a[i];", family="widening")
        yield store("saturation", "sat_add", u, f"({u})(a[i] + b[i]) < a[i] ? ({u})-1 : a[i] + b[i]")
        yield store("saturation", "sat_sub", u, "a[i] > b[i] ? a[i]-b[i] : 0")
        if bits < 64:
            yield store("saturation", "avg_round", u, f"((u{2*bits})a[i] + b[i] + 1) >> 1")
            yield store("saturation", "avg", u, f"((u{2*bits})a[i] + b[i]) >> 1")
            yield store("saturation", "absdiff", u, "a[i] > b[i] ? a[i]-b[i] : b[i]-a[i]")
            yield store("saturation", "sat_signed_add", s,
                        f"({('i64' if bits == 32 else 'i32')})a[i] + b[i] > {2**(bits-1)-1} ? {2**(bits-1)-1} : "
                        f"((i64)a[i] + b[i] < -{2**(bits-1)}LL ? -{2**(bits-1)}LL : (i64)a[i] + b[i])")
        for width in (8, 16, 32, 64):
            if width < bits:
                yield store("conversion", f"narrow{width}", u, "a[i]", dst=f"u{width}")
                yield store("conversion", f"clip{width}", u, f"a[i] > {2**width-1}u ? {2**width-1}u : a[i]", dst=f"u{width}")
            elif width > bits:
                for t in (u, s):
                    yield store("conversion", f"extend{width}", t, "a[i]", dst=t[0]+str(width))
        for name, expr in (
            ("shl_wrap", f"({u})({cast}a[i] << (b[i] & {bits-1})) >> 1"),
            ("rot_uniform", f"({cast}a[i] << (k & {bits-1})) | (a[i] >> ((0u-k) & {bits-1}))"),
            ("xor_shift", f"a[i] ^ (a[i] >> {bits//2})"),
            ("bit_clear", "a[i] & (a[i]-1u)"),
            ("parity", f"__builtin_popcount{suffix}(a[i]) & 1"),
        ):
            yield store("bits", name, u, expr)
        for name, expr in (
            ("div3", "a[i] / 3u"), ("div_pow2", "a[i] / 8u"),
            ("rem7", "a[i] % 7u"), ("rem255", "a[i] % 255u"),
            ("div_large", f"a[i] / {2**(bits-1)+1}ULL"),
            ("rem_large", f"a[i] % {2**(bits-1)+1}ULL"),
        ):
            yield store("division", name, u, expr)
        for name, expr in (("div_signed", "a[i] / 7"), ("rem_signed", "a[i] % 13"),
                           ("div_pow2", "a[i] / 8"), ("rem_pow2", "a[i] % 8")):
            yield store("division", name, s, expr)
        if bits < 64:
            wide = "i64" if bits == 32 else "i32"
            hi, lo = 2**(bits-1)-1, -(2**(bits-1))
            for name, expr in (
                ("avg", f"(({wide})a[i] + b[i]) >> 1"),
                ("avg_round", f"(({wide})a[i] + b[i] + 1) >> 1"),
                ("half_difference", f"(({wide})a[i] - b[i]) >> 1"),
                ("sat_sub", f"v < {lo}LL ? {lo}LL : v > {hi} ? {hi} : v"),
                ("clamp_negative", f"a[i] < -77 ? -77 : a[i] > -3 ? -3 : a[i]"),
            ):
                if name == "sat_sub":
                    yield kernel("saturation", name, s, f"{LOOP} {{ {wide} v = ({wide})a[i] - b[i]; d[i] = {expr}; }} return 0;")
                else:
                    yield store("saturation", name, s, expr)
            yield store("saturation", f"clip_signed{bits}", f"i{bits*2}",
                        f"a[i] > {hi} ? {hi} : a[i] < {lo}LL ? {lo}LL : a[i]", dst=s)
            # Near misses must keep the difference between wrapping,
            # saturating, and clipping at a nonstandard bound.
            yield store("overflow", "wrap_avg", u, f"({u})(a[i] + b[i]) >> 1")
            yield store("overflow", "wrap_round", u, f"({u})(a[i] + b[i] + 1u) >> 1")
            yield store("overflow", "carry_equal", u, f"({u})(a[i] + b[i]) <= a[i] ? ({u})-1 : a[i] + b[i]")
            yield store("overflow", "alternate_sum", u, f"({u})(a[i] + b[i]) < a[i] ? ({u})-1 : a[i] - b[i]")
            yield store("overflow", "clamp_inverted", s, "a[i] < 37 ? 37 : a[i] > 19 ? 19 : a[i]")
            yield kernel("overflow", "biased_clip", s,
                         f"{LOOP} {{ {wide} x = ({wide})a[i] + b[i]; d[i] = x > {hi-1} ? {hi-1} : x < {lo}LL ? {lo}LL : x; }} return 0;")
            yield kernel("overflow", "different_bound", s,
                         f"{LOOP} {{ {wide} x = ({wide})a[i] + b[i]; d[i] = x > {hi} ? {hi} : ({wide})a[i] - b[i] < {lo}LL ? {lo}LL : x; }} return 0;")
        if bits > 8:
            half = bits // 2
            for t in (s, u):
                for shift in (3, half):
                    wide = "i64" if bits <= 32 and t == s else "u64"
                    bias = 1 << (shift - 1)
                    if t == s and bits == 64:
                        # Add modulo 2^64 before the arithmetic shift.
                        value = f"(i64)((u64)a[i]+{bias}ULL)"
                    else:
                        value = f"(({wide})a[i]+{bias}LL)"
                    yield store("narrowing", f"round{shift}", t, f"{value} >> {shift}", dst=t[0]+str(half))
                    yield store("narrowing", f"shift{shift}", t, f"a[i] >> {shift}", dst=t[0]+str(half))
        if bits == 8:
            yield reduce("dot_mixed", u, "u32", "s += (u32)a[i] * (u32)b[i];", rhs="i8", family="widening")
        yield kernel("control", "masked", u, f"{LOOP} if (a[i] < b[i]) d[i] = b[i]; return 0;")
        yield kernel("control", "first", u, f"{LOOP} if (a[i] == ({u})k) return i; return n;", inputs="search")
        yield kernel("control", "last", u, f"u64 j = n; {LOOP} if (a[i] == ({u})k) j = i; return j;", inputs="search")
        yield kernel("control", "mismatch", u, f"{LOOP} if (a[i] != b[i]) return i; return n;", inputs="equal")
        yield kernel("control", "filter", u, f"u64 j = 0; {LOOP} if (b[i] < a[i]) d[j++] = a[i]; return j;")

    for t, suff in (("f32", "f"), ("f64", "")):
        for name, expr in (
            ("add", "a[i] + b[i]"), ("sub", "a[i] - b[i]"), ("mul", "a[i] * b[i]"),
            ("div", "a[i] / (b[i] == 0 ? 1 : b[i])"), ("neg", "-a[i]"),
            ("affine", "a[i] * 1.25f + b[i]"), ("saxpy", "a[i] * b[i] + d[i]"),
            ("index", "a[i] + i"), ("select", "a[i] < 0 ? b[i] : a[i]"),
            ("min_cond", "a[i] < b[i] ? a[i] : b[i]"),
            ("abs", f"__builtin_fabs{suff}(a[i])"), ("sqrt", f"__builtin_sqrt{suff}(a[i]*a[i])"),
            ("fma", f"__builtin_fma{suff}(a[i], b[i], d[i])"),
        ):
            yield store("floating point", name, t, expr)
        for op in ("floor", "ceil", "trunc", "round", "fmin", "fmax"):
            args = "a[i], b[i]" if op.startswith(("fmin", "fmax")) else "a[i]"
            inputs = {"fmin": "min_number", "fmax": "max_number"}.get(op, "ordinary")
            yield store("floating point", op, t, f"__builtin_{op}{suff}({args})", inputs=inputs)
        for width in (2, 4, 5, 8):
            terms = "".join(f" + a[i+{j}] * b[i+{j}]" for j in range(width))
            code = (f"{t} s=0; u64 i=0; for (; i+{width}<=n; i+={width}) s=s{terms}; "
                    "for (; i<n; ++i) s += a[i]*b[i]; d[0]=s; return 0;")
            yield kernel("ordered", f"unrolled_dot{width}", t, code, extent=(1, 0, 1), extra=(0, 1, 0))
        for name, expr in (("sum", "a[i]"), ("dot", "a[i] * b[i]"), ("weighted", "a[i]*a[i] + b[i]*b[i]"),
                           ("conditional", "a[i] > 0 ? b[i] : 0")):
            yield kernel("ordered", name, t, f"{t} s = 0; {LOOP} s += {expr}; d[0] = s; return 0;",
                         extent=(1, 0, 1), extra=(0, 1, 0))
        yield reduce("count", t, "u32", "s += a[i] > b[i];", family="mask reduction")
        yield store("conversion", "change_precision", t, "a[i]", dst="f64" if t == "f32" else "f32")
        for name, step in (("exact_step", "2"), ("fraction_step", "-0.046875"), ("rounded_step", "0.1")):
            yield kernel("loop form", name, t, f"{t} x=0; for (u64 i=0; i<1025; ++i) {{ "
                         f"x+=({t})({step}); d[i]=x*a[i]; }} return 0;", fixed=1025)
        for width in (8, 16, 32, 64):
            for prefix in ("i", "u"):
                integer = prefix + str(width)
                yield store("conversion", f"to_{t}", integer, "a[i]", dst=t)
                # The generator supplies finite inputs with magnitude less than 120.
                yield store("conversion", f"to_{integer}", t, "a[i]", dst=integer,
                            inputs="positive" if prefix == "u" else "ordinary")

    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        body = "d[i] = a[i] + b[i];"
        for name, header in (
            ("pointer", "for (const " + t + " *end = a+n; a != end; ) *d++ = *a++ + *b++;"),
            ("reverse", "for (u64 i = n; i-- > 0;) " + body),
            ("until", "for (u64 i = 0; i != n; ++i) " + body),
            ("signed", "for (int i = 0; i < (int)n; ++i) " + body),
            ("nonzero", "for (u64 i = k % 5; i < n; ++i) " + body),
            ("do_while", "if (n) { u64 i = 0; do { " + body + " } while (++i < n); }"),
            ("do_equal", "if (n) { u64 i = 0; do { " + body + " } while (++i != n); }"),
            ("do_down", "if (n) { u64 i = n; do { --i; " + body + " } while (i != 0); }"),
            ("do_signed", "if ((i32)n > 0) { i32 i = 0; do { " + body + " } while (++i < (i32)n); }"),
            ("do_step", "if (n) { u64 i = 0; do { " + body + " i += 2; } while (i < n); }"),
            ("reverse_read", LOOP + " d[i] = a[n-i-1] + b[i];"),
            ("offset", LOOP + " d[i] = a[i+1] + b[i];"),
            ("dependent", "for (u64 i = 1; i < n; ++i) d[i] = d[i-1] + a[i];"),
        ):
            yield kernel("loop form", name, t, header + " return 0;", extra=(int(name == "offset"), 0, 0))
        # Live-outs include the final state, the *previous* state, and an
        # uncarried load. Only the first two match after a legal rotation
        # if the value is passed to the next iteration.
        yield kernel("loop form", "do_last", t,
                     f"u64 i=0; {t} last=0; if (n) do {{ last = a[i]; d[i]=last+b[i]; }} while (++i<n); "
                     "d[n]=last; return i;", extra=(0, 1, 0))
        yield kernel("loop form", "do_prev", t,
                     f"u64 i=0; {t} prev=0, x=0; if (n) do {{ prev=x; x=a[i]; d[i]=prev+b[i]; }} "
                     "while (++i<n); d[n]=prev; return i;", extra=(0, 1, 0))
        yield kernel("loop form", "do_sum", t,
                     f"u64 i=0; {t} sum=0; if (n) do {{ sum+=a[i]; }} while (++i<n); d[0]=sum; return i;",
                     extent=(1, 0, 1), extra=(0, 1, 0))
        yield kernel("loop form", "do_once", t,
                     "u64 i=0; do { " + body + " } while (++i<n); return i;", extra=(1, 1, 1))
        yield kernel("loop form", "do_from", t,
                     "u64 i=k%7; if (i<n) do { " + body + " } while (++i<n); return i;")
        yield kernel("alias", "do_overlap", t,
                     "u64 i=0; if (n) do { " + body + " } while (++i<n); return i;", overlap=True)
        # A carried load may only disappear if its producer always runs,
        # and there is no other store between them. Vary both directions.
        for name, code in (
            ("reverse_scan", "for (u64 i=n; i>1; --i) d[i-2] = d[i-1] + a[i-2];"),
            ("delayed_scan", "for (u64 i=2; i<n; ++i) d[i] = d[i-2] + a[i];"),
            ("partial_scan", "for (u64 i=1; i<n; ++i) if (b[i] > 2) d[i] = d[i-1] + a[i];"),
            ("scan_or_reset", "for (u64 i=1; i<n; ++i) d[i] = b[i] > 2 ? d[i-1] + a[i] : a[i];"),
            ("scan_alias", "for (u64 i=1; i<n; ++i) d[i] = d[i-1] + a[i];"),
            ("overwritten", "for (u64 i=1; i<n; ++i) { d[i] = d[i-1] + a[i]; d[i-1] = b[i]; }"),
            ("volatile_scan", f"for (u64 i=1; i<n; ++i) d[i] = ((volatile {t} *)d)[i-1] + a[i];"),
        ):
            yield kernel("recurrence", name, t, code + " return 0;", overlap=name == "scan_alias")
        if t.startswith("u"):
            for name, expr in (("xor", "d[i-1] ^ a[i]"), ("difference", "d[i-1] - a[i]"),
                               ("max", "d[i-1] > a[i] ? d[i-1] : a[i]"),
                               ("product", "(u32)d[i-1] * a[i]" if t != "u64" else "d[i-1] * a[i]")):
                yield kernel("prefix", "running_" + name, t,
                             f"for (u64 i=1; i<n; ++i) d[i] = {expr}; return 0;")
            yield kernel("prefix", "reverse_even_odd", t,
                         "for (u64 i=n; i>2; --i) d[i-3] = d[i-1] ^ a[i-3]; return 0;")
        yield kernel("alias", "unqualified", t, LOOP + " " + body + " return 0;", overlap=True)
        yield kernel("alias", "in_place", t, LOOP + " d[i] += a[i]; return 0;", overlap=True)
        yield kernel("memory", "stencil", t, LOOP + " d[i] = a[i] + a[i+1] + a[i+2]; return 0;", extra=(2, 0, 0))
        if t in ("u32", "u64", "f32", "f64"):
            yield store("strided", "stride17", t, "a[17*i]", extent=(17, 1, 1), extra=(-16, 0, 0))
            yield kernel("strided", "store17", t, LOOP + " d[17*i] = a[i]; return 0;",
                         extent=(1, 17, 1), extra=(0, -16, 0))
            yield kernel("strided", "column17", t, LOOP + " d[17*i] = a[17*i] + b[17*i]; return 0;",
                         extent=(17, 17, 17), extra=(-16, -16, -16))
        yield kernel("strided", "diagonal", t,
                     f"{LOOP} (d+8*i)[i] += (a+8*i)[i] + (b+8*i)[i]; return 0;",
                     extent=(9, 9, 9), extra=(-8, -8, -8))
        yield kernel("memory", "row_column", t,
                     "for (u32 i=0; i<(u32)n; ++i) d[i] = a[64ull*(i/64)+(i%64)] + b[i]; return 0;")
        yield kernel("memory", "adjacent", t, LOOP + " d[i] = a[i+1] - a[i]; return 0;", extra=(1, 0, 0))
        for step in (2, 3, 4):
            yield store("strided", f"stride{step}", t, f"a[{step}*i]", extent=(step, 1, 1), extra=(1-step, 0, 0))
            expr = " + ".join(f"a[{step}*i+{j}]" for j in range(step))
            yield store("interleaved", f"channels{step}", t, expr, extent=(step, 1, 1))
            flip = " ".join(f"d[{step}*i+{j}] = a[{step}*i+{step-1-j}];" for j in range(step))
            yield kernel("interleaved", f"swap{step}", t, f"{LOOP} {{ {flip} }} return 0;", extent=(step, step, 1))
            yield kernel("interleaved", f"partial{step}", t,
                         f"{LOOP} d[{step}*i] = a[i] + b[i]; return 0;", extent=(1, step, 1), extra=(0, 1-step, 0))
            yield store("strided", f"last_field{step}", t, f"a[{step}*i+{step-1}]", extent=(step, 1, 1))
            yield kernel("interleaved", f"update_last{step}", t,
                         f"{LOOP} d[{step}*i+{step-1}] = d[{step}*i] + b[{step}*i+{step-1}]; return 0;",
                         extent=(1, step, step))
            yield kernel("interleaved", f"two_fields{step}", t,
                         f"{LOOP} {{ d[i] = a[i] + b[{step}*i]; d[i] += b[{step}*i+1]; }} return 0;",
                         extent=(1, 1, step), extra=(0, 0, 2-step))
            yield kernel("interleaved", f"accumulate_field{step}", t,
                         f"{LOOP} d[{step}*i] += a[i] + b[{step}*i]; return 0;",
                         extent=(1, step, step), extra=(0, 1-step, 1-step))
            yield kernel("interleaved", f"in_place{step}", t,
                         f"{LOOP} {{ {t} x = d[{step}*i]; d[{step}*i] = d[{step}*i+{step-1}]; d[{step}*i+{step-1}] = x; }} return 0;",
                         extent=(1, step, 1))
            mix = " ".join(f"d[{step}*i+{j}] = a[{step}*i+{step-1-j}] + b[{step}*i+{j}];" for j in range(step))
            yield kernel("interleaved", f"mix{step}", t, f"{LOOP} {{ {mix} }} return 0;", extent=(step, step, step))
        yield kernel("alias", "swap3_unqualified", t,
                     f"{LOOP} {{ d[3*i] = a[3*i+2]; d[3*i+1] = a[3*i+1]; d[3*i+2] = a[3*i]; }} return 0;",
                     extent=(3, 3, 3), overlap=True)
        yield kernel("alias", "independent3", t,
                     f"{LOOP} {{ d[3*i] = a[3*i] + b[3*i+2]; d[3*i+1] = a[3*i+1]; d[3*i+2] = b[3*i]; }} return 0;",
                     extent=(3, 3, 3), overlap=True)
        yield store("indirect", "gather", t, "a[b[i] & 255]", rhs="u32", extent=(0, 1, 1), extra=(256, 0, 0))
        yield kernel("indirect", "scatter", t, f"{LOOP} d[b[i] & 255] = a[i]; return 0;", rhs="u32",
                     extent=(1, 0, 1), extra=(0, 256, 0))
        if t.startswith("u"):
            yield kernel("indirect", "histogram", t, f"{LOOP} ++d[a[i] & 255]; return 0;", dst="u32",
                         extent=(1, 0, 1), extra=(0, 256, 0))
        for length in (3, 4, 8, 16, 31, 64):
            yield kernel("fixed", f"fixed{length}", t, f"for (int i=0; i<{length}; i++) {body} return 0;", fixed=length)
        for length in (2, 4, 8, 16):
            code = " ".join(body.replace("[i]", f"[{i}]") for i in range(length))
            yield kernel("SLP", f"straight{length}", t, code + " return 0;", fixed=length)
        yield kernel("SLP", "shared", t, " ".join(f"{t} v{i} = a[{i}] + b[{i}];" for i in range(4))
                     + " " + " ".join(f"d[{i}] = v{i} + a[{i}]; d[{i+4}] = v{i} - b[{i}];" for i in range(4))
                     + " return 0;", fixed=4, extent=(1, 2, 1))
        yield kernel("memory", "volatile", t, f"{LOOP} d[i] = ((const volatile {t} *)a)[i]; return 0;")
        yield kernel("memory", "copy", t, f"{LOOP} d[i] = a[i]; return 0;")
        yield kernel("memory", "volatile_store", t, f"{LOOP} ((volatile {t} *)d)[i] = a[i]; return 0;")
        yield kernel("memory", "volatile_both", t,
                     f"{LOOP} ((volatile {t} *)d)[i] = ((volatile const {t} *)a)[i]; return 0;")
        yield kernel("memory", "fill_zero", t, f"{LOOP} d[i] = 0; return 0;")
        yield kernel("control", "masked_const", t,
                     f"{LOOP} if (a[i] < b[i]) d[i] = ({t})k; return 0;")
        yield kernel("control", "masked_calc", t,
                     f"{LOOP} if (a[i] < b[i]) d[i] = a[i] + b[i]; return 0;")
        yield kernel("control", "masked_partial", t,
                     f"{LOOP} if (a[i] < b[i]) d[2*i] = b[i]; return 0;", extent=(1, 2, 1), extra=(0, -1, 0))
        yield kernel("loop form", "by_one_or_two", t,
                     "u64 step=1+(k&1); for(u64 i=0; i<n; ++i) d[i]=a[step*i]+b[i]; return 0;",
                     extent=(2, 1, 1), extra=(-1, 0, 0))
        for step in (3, 4):
            yield kernel("loop form", f"by_one_or_{step}", t,
                         f"u64 step=(k&1) ? {step} : 1; {LOOP} d[i]=a[step*i]+b[i]; return 0;",
                         extent=(step, 1, 1), extra=(1-step, 0, 0))
        yield kernel("loop form", "variable_step", t,
                     f"u64 step=1+(k%7); {LOOP} d[i]=a[step*i]+b[i]; return 0;",
                     extent=(7, 1, 1), extra=(-6, 0, 0))
        yield kernel("loop form", "signed_step", t,
                     f"i64 step=(k&1) ? -1 : 1; i64 start=step<0 ? (i64)n-1 : 0; {LOOP} d[i]=a[start+step*(i64)i]+b[i]; return 0;")
        yield kernel("strided", "reverse_partial", t,
                     f"{LOOP} d[2*(n-i-1)] = a[i] + b[i]; return 0;", extent=(1, 2, 1), extra=(0, -1, 0))
        yield kernel("strided", "last_output", t, f"{LOOP} d[3*i+2] = a[i]; return 0;", extent=(1, 3, 1))
        yield kernel("strided", "two_outputs", t,
                     f"{LOOP} {{ d[4*i+1]=a[i]; d[4*i+3]=b[i]; }} return 0;", extent=(1, 4, 1))
        yield kernel("interleaved", "mixed_partial", t,
                     f"{LOOP} {{ d[3*i]=a[3*i+2]; d[3*i+1]=a[3*i]; }} return 0;", extent=(3, 3, 1), extra=(0, -1, 0))
        yield kernel("interleaved", "two_channels", t,
                     f"{LOOP} d[i]=a[4*i]+a[4*i+2]; return 0;", extent=(4, 1, 1), extra=(-1, 0, 0))
        yield kernel("alias", "sparse_alias", t,
                     f"{LOOP} d[3*i+1] = a[3*i] + b[3*i+2]; return 0;", extent=(3, 3, 3), overlap=True)
        for step in (2, 3, 4):
            yield kernel("interleaved", f"duplicate{step}", t,
                         LOOP + " { " + " ".join(f"d[{step}*i+{j}] = a[i];" for j in range(step)) + " } return 0;",
                         extent=(1, step, 1))
            yield kernel("interleaved", f"rotate{step}", t,
                         LOOP + " { " + " ".join(f"d[{step}*i+{j}] = a[{step}*i+{(j+1)%step}];" for j in range(step)) + " } return 0;",
                         extent=(step, step, 1))
        yield kernel("nested", "transpose", t,
                     LOOP + " for (u64 j=0; j<4; ++j) d[4*i+j] = a[j*n+i]; return 0;", extent=(4, 4, 1))
        # Multiple independent lanes across a short inner loop, and a rolling stencil.
        yield kernel("nested", "columns", t, f"{LOOP} {{ {t} s=0; for (u64 j=0; j<7; ++j) s += a[j*n+i]; d[i]=s; }} return 0;",
                     extent=(7, 1, 1))
        for fields in (5, 6, 7, 8):
            name = "rows" if fields == 7 else f"rows{fields}"
            yield kernel("nested", name, t,
                         f"{LOOP} {{ {t} s=0; for (u64 j=0; j<{fields}; ++j) s += a[i*{fields}+j]; d[i]=s; }} return 0;",
                         extent=(fields, 1, 1))

    for name, code in (
        ("two_products", "u64 p=k, q=19; "+LOOP+" { p*=a[i]; q*=b[i]; } return p+q;"),
        ("product_store", "u64 p=k; "+LOOP+" { p*=a[i]; d[i]=p; } return p;"),
        ("product_before", "u64 p=k; "+LOOP+" { d[i]=p; p*=a[i]; } return p;"),
        ("product_square", "u64 p=k; "+LOOP+" { p*=p; d[i]=p+a[i]; } return p;"),
        ("product_mixed", "u64 p=k; "+LOOP+" { p*=a[i]*b[i]; } return p;"),
        ("product_factor", "u64 p=k; "+LOOP+" { p*=p+a[i]; } return p;"),
        ("product_changing", "u64 p=k; "+LOOP+" { p*=p<99?a[i]:b[i]; } return p;"),
        ("product_scaled", "u64 p=k; "+LOOP+" { p*=a[i]; } return p*31;"),
    ):
        yield kernel("recurrence", name, "u64", code)

    # Loops with more than one idiom, drawn from common image, audio,
    # numerical and text processing tasks.
    yield kernel("image", "rgb_luma", "u8",
                 LOOP + " d[i] = (77u*a[3*i] + 150u*a[3*i+1] + 29u*a[3*i+2] + 128u) >> 8; return 0;",
                 extent=(3, 1, 1))
    yield kernel("image", "premultiply", "u8",
                 LOOP + """ {
        u32 alpha = a[4*i+3];
        d[4*i] = (a[4*i]*alpha + 127u) / 255u;
        d[4*i+1] = (a[4*i+1]*alpha + 127u) / 255u;
        d[4*i+2] = (a[4*i+2]*alpha + 127u) / 255u;
        d[4*i+3] = alpha;
    } return 0;""", extent=(4, 4, 1))
    yield store("image", "rgb565", "u8", "((a[3*i]&248u)<<8) | ((a[3*i+1]&252u)<<3) | (a[3*i+2]>>3)",
                dst="u16", extent=(3, 1, 1))
    yield store("image", "blur", "u8", "(a[i] + 2u*a[i+1] + a[i+2] + 2u) >> 2", extra=(2, 0, 0))
    yield store("image", "blend", "u8", "(a[i]*(k&255) + b[i]*(256-(k&255)) + 128u) >> 8")
    yield store("image", "paeth_gradient", "u8", "a[i] - a[i+1] + b[i+1]", extra=(1, 0, 1))
    yield kernel("audio", "stereo_mix", "i16",
                 LOOP + " d[i] = (a[2*i] + a[2*i+1] + b[i]) / 3; return 0;", extent=(2, 1, 1))
    yield kernel("audio", "gain", "i16",
                 LOOP + """ {
        i32 x = (a[i] * (i32)(k & 32767)) >> 12;
        d[i] = x > 32767 ? 32767 : x < -32768 ? -32768 : x;
    } return 0;""")
    yield reduce("energy", "i16", "u64", "s += (u32)(a[i]*a[i]);", family="audio")
    yield reduce("hamming", "u64", "u64", "s += __builtin_popcountll(a[i]^b[i]);", family="bitmap")
    yield reduce("intersection", "u8", "u64", "s += __builtin_popcount(a[i]&b[i]);", family="bitmap")
    yield store("text", "lower_ascii", "u8", "(u32)(a[i]-65) < 26 ? a[i]+32 : a[i]")
    yield reduce("digits", "u8", "u32", "s += (u32)(a[i]-48) <= 9;", family="text")
    yield kernel("text", "first_non_ascii", "u8", LOOP + " if (a[i] >= 128) return i; return n;")
    yield kernel("text", "copy_until", "u8", LOOP + " { if (a[i] == (u8)k) return i; d[i] = a[i]; } return n;", inputs="search")
    for t in ("f32", "f64"):
        yield kernel("numeric", "complex_multiply", t, LOOP + """ {
        d[2*i]   = a[2*i]*b[2*i]   - a[2*i+1]*b[2*i+1];
        d[2*i+1] = a[2*i]*b[2*i+1] + a[2*i+1]*b[2*i];
    } return 0;""", extent=(2, 2, 2))
        yield kernel("numeric", "cross_product", t, LOOP + """ {
        d[3*i]   = a[3*i+1]*b[3*i+2] - a[3*i+2]*b[3*i+1];
        d[3*i+1] = a[3*i+2]*b[3*i]   - a[3*i]*b[3*i+2];
        d[3*i+2] = a[3*i]*b[3*i+1]   - a[3*i+1]*b[3*i];
    } return 0;""", extent=(3, 3, 3))
        yield store("numeric", "distance_squared", t,
                    " + ".join(f"(a[3*i+{j}]-b[3*i+{j}])*(a[3*i+{j}]-b[3*i+{j}])" for j in range(3)),
                    extent=(3, 1, 3))
        yield kernel("numeric", "polynomial", t,
                     LOOP + " { " + t + " x = a[i]; d[i] = ((x*0.125f - 0.5f)*x + 1.5f)*x + b[i]; } return 0;")
        yield kernel("numeric", "two_sums", t,
                     t + " s=0, r=0; " + LOOP + " { s+=a[i]; r+=a[i]*b[i]; } d[0]=s; d[1]=r; return 0;",
                     extent=(1, 0, 1), extra=(0, 2, 0))


def stress_cases():
    """Cross products checked separately to keep timing weights meaningful."""
    from itertools import permutations, product

    # Parallel stores which share an input vector. Vary the distance
    # and order across the 16-, 32- and 64-byte boundaries. In the
    # overlapping cases a later write must still win, byte for byte.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        lanes = 128 // int(t[1:])
        for width in (2, 4):
            n = lanes * width
            reads = " ".join(f"{t} x{i} = a[{i}] + b[{i}];" for i in range(n))
            for order in ("forward", "reverse", "nested", "alias", "partial", "same", "variable"):
                gap = {"partial": n - 1, "same": 0, "variable": f"(k % {n+1})"}.get(order, n)
                writes = []
                for i in range(n):
                    j = n - 1 - i if order == "nested" else i
                    first = f"d[{i}] = x{i} + a[{i}];"
                    second = f"d[{gap} + {j}] = x{j} - b[{j}];"
                    writes.extend((second, first) if order == "reverse" else (first, second))
                yield Case(f"shared_stores_{width}_{order}_{t}", "SLP",
                           reads + " " + " ".join(writes) + " return 0;", t, t, t,
                           fixed=n, extent=(1, 2, 1), overlap=order == "alias")

    # Vary the destination so we exercise intermediate packs and shifts
    # on both sides of the last bit that can be discarded.
    for bits in (16, 32, 64):
        for small in (8, 16, 32):
            if small >= bits:
                continue
            for prefix in ("i", "u"):
                t, dst = f"{prefix}{bits}", f"{prefix}{small}"
                for step in (bits - small - 1, bits - small, bits - small + 1):
                    body = f"{LOOP} d[i] = (a[i] >> {step}) ^ (b[i] >> {step}); return 0;"
                    yield Case(f"truncate_{dst}_{t}_{step}", "narrowing", body, t, dst, t)
                limit = 1 << (small - (prefix == "i"))
                for diff in (-1, 0, 1):
                    top = f"{limit - 1 + diff}LL"
                    expr = f"v > {top} ? {top} : v"
                    if prefix == "i":
                        expr = f"v < -{limit}LL ? -{limit}LL : {expr}"
                    for form, val in (("source", "a[i]"), ("mix", "a[i] ^ b[i]")):
                        body = f"{LOOP} {{ {t} v = {val}; d[i] = ({dst})({expr}); }} return 0;"
                        name = f"clamped_{form}_{t}_{dst}_{diff+1}"
                        yield Case(name, "saturation", body, t, dst, t)
    for t in ("i8", "u8"):
        for form, val in (("direct", "a[i]"), ("reverse", "a[n-i-1]"),
                          ("xor", "(u64)a[i] ^ b[i]"), ("sum", "(u64)a[i] + (u64)a[i+1]"),
                          ("when", "b[i] ? (u64)a[i] : 0"), ("both", "(u64)a[i] + (u8)a[i]")):
            body = f"{LOOP} d[i] = {val}; return 0;"
            yield Case(f"quad_{t}_{form}", "widening", body, t, "u64", "u64", extra=(int(form == "sum"), 0, 0))

    # Two or more independent reductions must keep their own
    # partial values and initial seeds. Odd factors keep low bits
    # of the products live even across several complete groups.
    for t in ("u8", "u16", "u32", "u64"):
        for result in (t, "u64") if t != "u64" else (t,):
            for left, right in product(("+", "*", "^"), repeat=2):
                for same in (False, True):
                    x = "a[i]"
                    y = "a[i]" if same else "b[i]"
                    if left == "*":
                        x = "(a[i] | 1ULL)"
                    if right == "*":
                        y = f"({y} | 1ULL)"
                    names = {"+": "add", "*": "mul", "^": "xor"}
                    name = f"folds_{names[left]}_{names[right]}_{int(same)}_{t}_{result}"
                    code = (f"{result} p = k | 1u, q = 19; {LOOP} {{ p {left}= {x}; q {right}= {y}; }} "
                            "return (u64)p * 31 + q;")
                    yield Case(name, "reduction", code, t, t, t)
            for count in (3, 4, 5):
                start = ", ".join(f"p{j} = k + {2*j+1}u" for j in range(count))
                updates = " ".join(f"p{j} += (u64)a[i] * (b[i] ^ {3*j+7}u);" for j in range(count))
                total = " ^ ".join(f"(u64)p{j} * {2*j+3}u" for j in range(count))
                yield Case(f"folds_{count}_{t}_{result}", "reduction",
                           f"{result} {start}; {LOOP} {{ {updates} }} return {total};", t, t, t)

    # Probe both sides of exact binary32 integer conversion. A set
    # bit that has been truncated away cannot prove a divisor nonzero.
    for tag, t, first, den in (
        ("u24", "u32", "(a[i] & 0xffffffu)", "((b[i] & 0xffffffu) | 1u)"),
        ("u25", "u32", "(a[i] & 0x1ffffffu)", "((b[i] & 0x1ffffffu) | 1u)"),
        ("i25", "i32", "(a[i] >> 7)", "((b[i] >> 7) | 1)"),
        ("i26", "i32", "(a[i] >> 6)", "((b[i] >> 6) | 1)"),
        ("negative", "i32", "(a[i] >> 1)", "(b[i] | 0x40000001)"),
        ("branch", "i32", "(a[i] >> 1)", "(b[i] ? b[i] : -1)"),
        ("max", "u32", "a[i]", "(b[i] > 1u ? b[i] : 1u)"),
        ("masked", "u32", "a[i]", "((u8)(b[i] | 0x100u))"),
        ("same", "u32", "a[i]", "(k | 1u)"),
    ):
        for name, op in (("div", "/"), ("rem", "%")):
            expr = f"{first} {op} {den}"
            if tag == "masked":
                expr = f"{den} ? {expr} : 0u"
            body = f"{LOOP} d[i] = {expr}; return 0;"
            yield Case(f"lane_{name}_{tag}", "division", body, t, t, t)

    # Sum byte products exactly across 32-bit partial sums. A cast
    # after a negative product can require zero extension instead.
    for left, right in product(("u8", "i8"), repeat=2):
        for op, expr in (
            ("before", "(u64)a[i] * (u64)b[i]"),
            ("after", "(u64)(a[i] * b[i])"),
            ("word", "(u32)(a[i] * b[i])"),
            ("square", "((u64)a[i] - b[i]) * ((u64)a[i] - b[i])"),
            ("bias", "((u64)a[i] + 1) * (u64)b[i]"),
            ("shift", "((u64)a[i] * (u64)b[i]) >> 1"),
        ):
            yield Case(f"byte_product_{op}_{left}_{right}", "widening",
                       f"u64 s = ~(u64)k; {LOOP} s += {expr}; return s;", left, "u64", right)
        yield Case(f"byte_product_pair_{left}_{right}", "widening",
                   f"u64 x = k, y = 7; {LOOP} {{ x += (u64)a[i] * b[i]; y += (u64)b[i] * b[i]; }}"
                   " return x ^ y;", left, "u64", right)

    # Signed and unsigned word products require different extensions.
    # A mixed pair can require all 64 bits of the widened multiply.
    for left, right in product(("u16", "i16", "u32", "i32"), repeat=2):
        term = "(u64)a[i] * (u64)b[i]"
        for op, body in (
            ("store", f"{LOOP} d[i] = {term}; return 0;"),
            ("add", f"u64 s = k; {LOOP} s += {term}; return s;"),
            ("high", f"{LOOP} d[i] = ({term}) >> 32; return 0;"),
            ("bias", f"{LOOP} d[i] = ((u64)a[i] + k) * b[i]; return 0;"),
        ):
            yield Case(f"full_product_{op}_{left}_{right}", "widening",
                       body, left, "u64", right)

    # The count of trailing zeros needs the original element width,
    # even if byte counts are combined across lanes for a reduction.
    for t, acc in product(("u8", "u16", "u32", "u64"), ("u16", "u32", "u64")):
        bits = int(t[1:])
        for name, value in (("single", "a[i]"), ("mixed", "a[i] ^ b[i]"), ("bias", "(u64)a[i] + k")):
            v = f"((u64)({value}))"
            for op, expr in (("pop", f"__builtin_popcountll({v})"),
                             ("tz", f"__builtin_ctzll({v} | (1ULL << {bits - 1}))"),
                             ("full", f"__builtin_ctzll({v} | (1ULL << 63))"),
                             ("zero", f"{v} ? __builtin_ctzll({v}) : 64")):
                yield Case(f"count_sum_{op}_{name}_{t}_{acc}", "bits",
                           f"{acc} s = ({acc})~k; {LOOP} s += {expr}; return s;", t, acc, t)

    # Unsigned carries may compare the sum with either input.
    # Check also cases where the fallback is not a saturation limit,
    # and a subtraction whose threshold differs by one.
    for bits in (8, 16, 32, 64):
        t = f"u{bits}"
        top = (1 << bits) - 1
        for arg, (name, cmp), diff in product(("a", "b"), (("lt", "<"), ("le", "<=")), range(2)):
            yield Case(f"carry_{arg}_{name}_{diff}_{t}", "saturation",
                       f"{LOOP} {{ {t} x = a[i]+b[i]; d[i] = x {cmp} {arg}[i] ? {top-diff}ULL : x; }} return 0;", t, t, t)
        for arg, (name, cmp), diff in product(("b[i]", "k", "17ULL", f"{top-1}ULL", f"{top}ULL"),
                                             (("gt", ">"), ("ge", ">=")), range(2)):
            label = "input" if arg == "b[i]" else arg
            yield Case(f"borrow_{label}_{name}_{diff}_{t}", "saturation",
                       f"{LOOP} d[i] = a[i] {cmp} {arg} ? a[i] - {arg} - {diff} : 0; return 0;", t, t, t)

    # Exercise both clamp orders and both operand orders. One-sided
    # tighter limits still require a min or max after saturation.
    for bits in (8, 16, 32):
        t, wide = f"i{bits}", f"i{bits * 2}"
        for (op, sign), swap, low_first, lower, upper in product(
                (("add", "+"), ("sub", "-")), range(2), range(2), range(2), range(2)):
            lo, hi = -(1 << (bits - 1)) + lower, (1 << (bits - 1)) - 1 - upper
            a, b = ("b", "a") if swap else ("a", "b")
            less, more = f"x < {lo}LL ? {lo}LL : ", f"x > {hi}LL ? {hi}LL : "
            clamp = (less + more if low_first else more + less) + "x"
            yield Case(f"clamp_{op}_{swap}{low_first}_{lower}{upper}_{t}", "saturation",
                       f"{LOOP} {{ {wide} x = ({wide}){a}[i] {sign} {b}[i]; "
                       f"d[i] = {clamp}; }} return 0;", t, t, t)

    # A widened signed sum or difference at a lane boundary. Only
    # strict overflow and its complement can compare with a saturated
    # threshold. Exercise equality and one-off bounds as well.
    for bits in (8, 16, 32):
        t, wide = f"i{bits}", f"i{bits * 2}"
        for op, expr in (("add", "+"), ("sub", "-")):
            for edge, limit in (("hi", (1 << (bits - 1)) - 1), ("lo", -(1 << (bits - 1)))):
                for inward in (0, 1):
                    k = limit + (inward if edge == "lo" else -inward)
                    for test, cmp in (("lt", "<"), ("le", "<="), ("gt", ">"), ("ge", ">=")):
                        yield Case(f"bound_{op}_{edge}{inward}_{test}_{t}", "overflow",
                                   f"{LOOP} {{ {wide} x = ({wide})a[i] {expr} b[i]; "
                                   f"d[i] = x {cmp} {k}LL ? 37 : -19; }} return 0;", t, t, t)

    # Predicates have a different natural width from the accumulator.
    # Random initial high bits must survive OR and XOR. A mask with
    # all bits set has a different effect from a zero-extended one.
    for t in ("u8", "i16", "u32", "i64", "f32", "f64"):
        for acc in ("u8", "u16", "u32", "u64"):
            for tag, op in (("or", "|"), ("and", "&"), ("xor", "^")):
                for form, term in (("bit", "(a[i] < b[i])"), ("mask", "-(a[i] < b[i])"),
                                   ("mixed", "((a[i] < b[i]) | (k & 6))")):
                    yield Case(f"truth_{tag}_{form}_{acc}_{t}", "mask reduction",
                               f"{acc} s = 0x970fa53bdac41203ULL ^ k; "
                               f"{LOOP} s {op}= {term}; return s;", t, acc, t)

    # Windows whose starting offsets coincide with, or straddle,
    # each register boundary. The destination may alias either input.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for gap in (1, 2, 3, 4, 7, 8, 9, 15, 16, 17, 31, 32, 33, 63, 64, 65):
            for descending in (0, 1):
                at = "n - 1 - i" if descending else "i"
                code = (f"{LOOP} {{ u64 j = {at}; "
                        f"d[j] = a[j] + a[j + {gap}] + a[j + {2*gap}]; }} return 0;")
                yield Case(f"window_{gap}_{descending}_{t}", "memory", code, t, t, t,
                           overlap=True, extra=(2*gap, 0, 0))
        for i, value in enumerate((f"({t})k", "a[0]", f"({t})(k & 7)")):
            yield Case(f"splat_{i}_{t}", "memory", f"{LOOP} d[i] = {value}; return 0;",
                       t, t, t, overlap=True)

    # A do/while executes at least once. Vary the entry test, the
    # counter width, values carried out of the loop, and memory
    # overlap. A bound that changes in the loop must stay there.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for counter in ("u32", "i32", "u64", "i64"):
            signed = counter.startswith("i")
            end = f"({counter})n - ({counter})(k % 7)" if signed else f"({counter})n"
            for tag, guard, test in (
                ("once", "", "++i < end"),
                ("flip", "", "end > ++i"),
                ("guarded", "if (end > 0)", "++i < end"),
                ("two", "if (end > 0)", "(i+=2) < end"),
                ("until", "if (end > 0)", "++i != end"),
                ("extra", "if (k & 1)", "++i < end"),
            ):
                code = (f"{counter} i=0, end={end}; {t} prev=13, last=27, y=0; {guard} do {{ "
                        "prev=last; last=a[i]; y=last-b[i]; d[i]=prev+b[i]; "
                        f"}} while ({test}); d[n+1]=last; d[n+2]=prev; d[n+3]=y; return i;")
                yield Case(f"do_multi_{tag}_{counter}_{t}", "post-tested loop", code, t, t, t,
                           extra=(1, 4, 1), overlap=(tag == "guarded" and counter == "u64"))
        for name, test in (("early", "i < (b[i-1] ? n : 0)"),
                           ("vary", "i+(i>>2) < n"),
                           ("signed", "(i64)i <= (i64)n-1")):
            code = (f"u64 i=0; {t} x=0; do {{ x=a[i]; d[i]=b[i]+x; ++i; }} while ({test}); "
                    "d[n+1]=x; return i;")
            yield Case(f"do_bound_{name}_{t}", "post-tested loop", code, t, t, t, extra=(1, 2, 1))

    # Hand-unrolled operations and near misses. The original copies
    # can see earlier stores when the input and output overlap.
    for t in ("u32", "u64", "f32", "f64"):
        for step in (2, 3, 4, 5, 6, 7, 8, 12, 16):
            bound = 19 * step
            for variant in ("update", "alias", "mismatch", "reorder", "partial", "extra"):
                count = bound - (variant == "partial")
                body = []
                for j in range(step):
                    source = step - 1 - j if variant == "reorder" else j
                    op = "-" if variant == "mismatch" and j == step - 1 else "+"
                    body.append(f"d[i+{j}] {op}= ({t})(k & 15) * a[i+{source}];")
                    if variant == "extra" and j == 1:
                        body.append(f"d[i] += b[i+{j}];")
                code = f"int i; for (i=0; i<{count}; i+={step}) {{ {' '.join(body)} }} return i;"
                yield Case(f"unrolled_{variant}_{step}_{t}", "loop form", code, t, t, t,
                           fixed=bound, overlap=variant == "alias")

    # Combining operations before deinterleaving must preserve the pairing
    # of corresponding fields and the original order of every subtraction.
    # One differing field, a repeated input or another user can invalidate it.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for count in (2, 3, 4):
            left = [f"a[{count}*i+{j}]" for j in range(count)]
            right = [f"b[{count}*i+{j}]" for j in range(count)]
            for name in ("diff", "square", "sum", "other", "reverse", "rotate", "reuse", "duplicate"):
                terms = []
                cast = "(u32)" if t in ("u8", "u16") else ""
                for j, x in enumerate(left):
                    y = right[(j + 1) % count] if name == "rotate" else right[j]
                    if name == "duplicate" and j == count - 1:
                        y = right[0]
                    if name == "reverse" and j == 1:
                        x, y = y, x
                    op = "+" if name == "sum" or (name == "other" and j == 1) else "-"
                    v = f"({cast}{x} {op} {y})"
                    terms.append(f"{v} * {v}" if name == "square" else v)
                if name == "reuse":
                    terms.append(left[0])
                expr = " + ".join(terms)
                yield Case(f"fields_{name}_{count}_{t}", "interleaved",
                           f"{LOOP} d[i] = {expr}; return 0;", t, t, t,
                           extent=(count, 1, count), overlap=name in ("diff", "sum"))

    # Component products divided by full scale. Keep input reads
    # interleaved with writes for the overlap checks. Include reversed
    # products, different rounding, wrap and signed inputs.
    for count in (2, 4):
        for channel in range(count):
            for kind in ("floor", "nearest", "ceil", "cycle", "squared", "other",
                         "reverse", "mixed", "wrap", "signed", "different"):
                bias = {"floor": 0, "ceil": 254, "wrap": 255}.get(kind, 127)
                terms = []
                for i in range(count):
                    src = f"a[{count}*i+{i}]"
                    j = (i + 1) % count if kind == "cycle" else i if kind == "squared" else channel
                    rhs = f"a[{count}*i+{j}]"
                    if kind == "signed":
                        rhs = f"(i8){rhs}"
                    if kind == "different":
                        rhs = f"b[i]"
                    if kind == "other" and i == channel:
                        src = f"a[{count}*i+{(i+1)%count}]"
                    add = bias + int(kind == "mixed" and i == channel)
                    term = f"{rhs}*{src}" if kind == "reverse" else f"{src}*{rhs}"
                    expr = f"({term} + {add}u) / 255u"
                    if i == channel and kind in ("floor", "nearest", "ceil", "reverse"):
                        expr = src
                    terms.append(f"d[{count}*i+{i}] = {expr};")
                yield Case(f"scaled_{count}_{channel}_{kind}", "image",
                           LOOP + " { " + " ".join(terms) + " } return 0;",
                           "u8", "u8", "u8", extent=(count, count, 1), overlap=True)

    # A horizontal difference has an order. Check each orientation,
    # an extra use of one field, and a separate use of the sum.
    for t in ("u16", "u32"):
        for k, expr in enumerate(("x+y", "x-y", "y-x", "(x+y)^x", "(x-y)^y", "(x+y)^(x-y)")):
            yield Case(f"horizontal_{k}_{t}", "interleaved",
                       f"{LOOP} {{ {t} x=a[2*i], y=a[2*i+1]; d[i]={expr}; }} return 0;",
                       t, t, t, extent=(2, 1, 1), overlap=True)

    # Extension before a pairwise operation, extension afterwards,
    # and a separate use of one member must remain distinguishable.
    for t in ("i16", "u16"):
        for wide in ("i32", "i64"):
            for k, op in enumerate(("+", "-", "-")):
                a, b = (0, 1) if k < 2 else (1, 0)
                pair = f"({wide})a[2*i+{a}] {op} a[2*i+{b}]"
                for form, expr in enumerate((pair, f"({t})({pair})", f"({pair}) + b[i]",
                                             f"({pair}) ^ a[2*i]", f"({pair}) >> 1")):
                    yield Case(f"pair_sum_{k}_{form}_{wide}_{t}", "interleaved",
                               f"{LOOP} d[i] = {expr}; return 0;", t, wide, t, extent=(2, 1, 1))

    # A common 32-bit multiplier can be replicated in the high and
    # low words. Products need both cross terms if its high word is set.
    for form, factor in enumerate(("k", "k | 0x80000000u", "(i32)(k | 0x80000000u)",
                                   "0xf3122481ull", "0x100000001ull", "0x8000000080000001ull")):
        for side in range(2):
            term = f"a[i] * ({factor})" if side else f"({factor}) * a[i]"
            yield Case(f"factor_word_{side}_{form}", "multiply",
                       f"{LOOP} d[i] = {term}; return 0;", "u64", "u64", "u64")

    # Different orders of the same columns recur in a cross product.
    # Include repeated input fields, an identity and an exchanged pair.
    for t in ("u32", "u64", "f32", "f64"):
        for order in product(range(3), repeat=3):
            name = "".join(map(str, order))
            terms = " ".join(
                f"d[3*i+{j}]=a[3*i+{order[j]}]*b[3*i+{(j+2)%3}]"
                f"-a[3*i+{(j+2)%3}]*b[3*i+{(j+1)%3}];" for j in range(3))
            yield Case(f"cross_fields_{name}_{t}", "interleaved",
                       f"{LOOP} {{ {terms} }} return 0;", t, t, t, extent=(3, 3, 3))

    # The input records can have different field orders. Keep a noncommutative
    # operator so interchanging the streams or any pair of fields is visible.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for count in (2, 3, 4):
            for index, order in enumerate(permutations(range(count))):
                for step in (0, 1):
                    terms = " ".join(f"d[{count}*i+{j}] = a[{count}*i+{x}] - b[{count}*i+{(j+step)%count}];"
                                     for j, x in enumerate(order))
                    yield Case(f"fields_store_{count}_{index}_{step}_{t}", "interleaved",
                               f"{LOOP} {{ {terms} }} return 0;", t, t, t,
                               extent=(count, count, count), overlap=index == 1)

    # Triples cross both 16-byte and register boundaries. Include
    # every lane map, repeated fields and unused source fields.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for order in product(range(3), repeat=3):
            name = "".join(map(str, order))
            reads = " ".join(f"{t} t{j}=a[3*i+{j}];" for j in sorted(set(order)))
            writes = " ".join(f"d[3*i+{j}]=t{k};" for j, k in enumerate(order))
            yield Case(f"trio_{name}_{t}", "permutations", f"{LOOP} {{ {reads} {writes} }} return 0;",
                       t, t, t, extent=(3, 3, 1), extra=(max(order) - 2, 0, 0), overlap=True)
        # Mix a computed field with two plain copies. Vary which
        # destination receives it and the field order on both sides.
        # The source records can end just after the last field used.
        for dest in range(3):
            x, y = (dest + 1) % 3, (dest + 2) % 3
            for left, right in product(permutations(range(3)), repeat=2):
                body = (f"d[3*i+{dest}] = a[3*i+{left[0]}] - b[3*i+{right[0]}]; "
                        f"d[3*i+{x}] = a[3*i+{left[1]}]; d[3*i+{y}] = b[3*i+{right[1]}];")
                fields = f"{left[0]}{left[1]}_{right[0]}{right[1]}"
                yield Case(f"mixed_fields_{dest}_{fields}_{t}", "interleaved",
                           f"{LOOP} {{ {body} }} return 0;", t, t, t,
                           extent=(3, 3, 3), extra=(max(left[:2])-2, 0, max(right[:2])-2),
                           overlap=left[0] == dest)

        # A computed value may feed every field or just a subset.
        # Leave one different at each position to catch overmatching.
        for count in (2, 3, 4):
            for other in range(count + 1):
                writes = " ".join(f"d[{count}*i+{j}]=" + ("b[i];" if j == other else "v;")
                                  for j in reversed(range(count)))
                yield Case(f"repl_{count}_{other}_{t}", "permutations",
                           f"{LOOP} {{ {t} v=a[i]+b[i]; {writes} }} return 0;",
                           t, t, t, extent=(1, count, 1), overlap=True)

    # A four-field shuffle selects any input for each output.
    # Include repeated fields and every order of in-place loads.
    for order in product(range(4), repeat=4):
        name = "".join(map(str, order))
        reads = " ".join(f"u64 t{j}=d[4*i+{j}];" for j in range(4))
        writes = " ".join(f"d[4*i+{j}]=t{k};" for j, k in enumerate(order))
        yield Case(f"record4_{name}", "permutations", f"{LOOP} {{ {reads} {writes} }} return 0;",
                   "u64", "u64", "u64", extent=(1, 4, 1))

    # Multiple matches, no match, nonzero defaults and steps other
    # than one. A second live result must prevent early termination.
    for t in ("u8", "i8", "u16", "i16", "u32", "i32", "u64", "i64", "f32", "f64"):
        for relation, op in (("eq", "=="), ("ne", "!="), ("lt", "<"), ("ge", ">=")):
            for seed, value in (("offset", "3*i+21"), ("down", "n-i"), ("same", "i")):
                comparison = f"a[i] {op} ({t})k" if t[0] == "u" else f"a[i] {op} 0"
                code = f"u64 x=k+17ULL; {LOOP} if ({comparison}) x={value}; return x;"
                yield Case(f"match_{relation}_{seed}_{t}", "control", code, t, t, t,
                           inputs="search" if t[0] == "u" else "ordinary")
        code = f"u64 x=17, y=0; {LOOP} {{ if (a[i] != 0) x=i; y+=a[i]<1; }} return x+123*y;"
        yield Case(f"match_count_{t}", "control", code, t, t, t)
        code = f"u64 x=17; {LOOP} {{ if (a[i] != 0) x=i; d[i]=a[i]; }} return x;"
        yield Case(f"match_copy_{t}", "control", code, t, t, t)

    # Only the values read in each loop may be carried through its
    # new test. The other loop, the trailing load and the guarded
    # division are observable only after the corresponding exit.
    for t in ("u8", "u16", "u32", "u64"):
        for label,limit in (("short", "1"), ("full", "n"), ("half", "n/2+1")):
            body = (f"u64 i=0, j=0; {t} x=0, y=0; "
                    f"do {{ x=a[i]; d[i]=x+k; }} while (++i < {limit}); ")
            for name, tail in (
                ("loops", "do { y=b[j]; d[j]+=y; } while (++j < n); "
                 "return (x ^ (y*371u)) + i + j;"),
                ("loaded", "return ((x + i) ^ b[n]) + (x ^ d[i-1]);"),
                ("quotient", "return x ? (k + i) / x : 99;"),
                ("distance", "return i > 1 ? (k + x) / (i-1) : x;"),
            ):
                yield Case(f"do_exit_{label}_{name}_{t}", "post-tested loop", body + tail, t, t, t,
                           extra=(1, 1, 1), overlap=True)

    # Each stream may advance independently. Test reversing the
    # output alone and reversing either input, including aliases
    # that must fall back to the original order.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for directions in range(8):
            a, d, b = ("n-1-i" if directions & (1 << j) else "i" for j in range(3))
            yield Case(f"mixed_direction_{directions}_{t}", "direction",
                       f"{LOOP} d[{d}] = a[{a}] - b[{b}]; return 0;", t, t, t, overlap=True)
    for bits in (8, 16, 32):
        for signed in (False, True):
            sign = "i" if signed else "u"
            t, wide = f"{sign}{bits}", f"{sign}{bits * 2}"
            for k in range(4):
                # Exercise rounding with either operand receiving
                # the bias. A wrapped sum must stay wrapped.
                x, y = ("a[i]", "b[i]") if k < 2 else ("b[i]", "a[i]")
                terms = f"({wide}){x} + 1 + {y}" if k % 2 else f"({wide}){x} + {y}"
                yield Case(f"average_{k}_{t}", "halving",
                           f"{LOOP} d[i] = ({terms}) >> 1; return 0;", t, t, t)
            # The bias can be placed anywhere in an associative
            # sum. Narrowing a partial sum first changes the rounding.
            for bias in range(4):
                outer, inner = f"({wide})a[i] + a[i+2]", f"2 * ({wide})b[i]"
                for order, terms in enumerate((f"{outer} + {inner} + {bias}",
                                               f"{bias} + {inner} + a[i] + a[i+2]",
                                               f"({t})({outer}) + {inner} + {bias}")):
                    yield Case(f"quarter_{bias}_{order}_{t}", "halving",
                               f"{LOOP} d[i] = ({terms}) >> 2; return 0;", t, t, t, extra=(2, 0, 0))
            if signed:
                yield Case(f"half_reverse_{t}", "halving",
                           f"{LOOP} d[i] = (({wide})b[i] - a[i]) >> 1; return 0;", t, t, t)
            else:
                yield Case(f"average_wrap_{t}", "halving",
                           f"{LOOP} d[i] = ({t})(a[i]+b[i]+1) >> 1; return 0;", t, t, t)

    # The fallback SIMD conversion for a 64-bit counter may use a
    # signed 32-bit input only while all converted values fit.
    for t in ("f32", "f64"):
        for src in ("i64", "u64"):
            starts = (0, 3, 15, 37, (1 << 31) - 5, 1 << 31, (1 << 32) - 3)
            starts += ((-(1 << 31) + 3, -7) if src == "i64" else ((1 << 64) - 5, (1 << 63) + 3))
            for j, start in enumerate(starts):
                for step in (-3, -1, 1, 7):
                    suffix = "LL" if src == "i64" else "ULL"
                    body = (f"{src} v={start}{suffix}; for (u64 i=0; i<n; ++i) {{ "
                            f"d[i]=a[i]+({t})v; v+=({step}); }} return (u64)v;")
                    yield Case(f"convert_counter_{t}_{src}_{j}_{'m' if step < 0 else 'p'}{abs(step)}",
                               "induction", body, t, t, t)

    # The counter is itself a lane value. Exercise full-width
    # carries, non-unit steps, narrow wrap and the scalar tail.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for counter in ("u8", "u32", "u64"):
            for step in (1, -1, 3, 17):
                for reverse in (False, True):
                    i = "n-j-1" if reverse else "j"
                    body = (f"{counter} v=({counter})(k-19u); for (u64 j=0; j<n; ++j) {{ "
                            f"u64 i={i}; d[i]=a[i]+v+({counter})(v+5u); v+=({step}); }} return v;")
                    yield Case(f"counter_{t}_{counter}_{'m' if step < 0 else 'p'}{abs(step)}_{int(reverse)}",
                               "induction", body, t, t, t)

    # First-order recurrences reuse the last input in iteration
    # order. Keep the next and previous values live across the tail.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for reverse in (False, True):
            idx = "n-1-j" if reverse else "j"
            for transform in (False, True):
                x = "(a[i] + b[i])" if transform else "a[i]"
                body = (f"{t} prev=7, now=5; for (u64 j=0; j<n; ++j) {{ u64 i={idx}; "
                        f"prev=now; now={x}; d[i]=prev+b[i]; }} d[n]=prev; d[n+1]=now; return n;")
                yield Case(f"prev_{t}_{int(reverse)}_{int(transform)}", "recurrence",
                           body, t, t, t, extra=(0, 2, 0))

    # Compare the unsigned halves against neighboring open and closed
    # limits. Only one of these combinations denotes a single value.
    for bits in (8, 16, 32, 64):
        t = f"u{bits}"
        suffix = "ULL" if bits == 64 else "U"
        high = 1 << (bits - 1)
        for delta in range(-3, 4):
            for op in ("<", "<=", ">", ">="):
                for positive in (False, True):
                    for join in ("||", "&&"):
                        a = f"a[i] {'<' if positive else '>='} {high}{suffix}"
                        b = f"a[i] {op} {high + delta}{suffix}"
                        tag = f"{int(positive)}_{delta+3}_{'lt' if op[0]=='<' else 'gt'}{len(op)}_{'or' if join=='||' else 'and'}"
                        yield Case(f"boundary_{t}_{tag}", "condition",
                                   f"{LOOP} d[i] = {b} {join} {a}; return 0;", t, t, t)

    # Open, closed and inverted intervals. Include empty, singleton,
    # signed zero-crossing and high-bit-crossing unsigned ranges.
    for bits in (8, 16, 32, 64):
        for signed in (False, True):
            t = f"{'i' if signed else 'u'}{bits}"
            high = 1 << (bits - 1)
            bottom = -high if signed else 0
            top = bottom + high * 2 - 1
            mid = bottom + high

            def bound(value):
                if signed and value == -(1 << 63):
                    return "(-9223372036854775807LL - 1)"
                return f"({t})({value}{'LL' if signed else 'ULL'})"

            for index, (lo, hi) in enumerate(((bottom, bottom + 3), (mid - 7, mid + 6),
                                                (top - 3, top), (21, 21), (41, 40), (70, 71))):
                for j, (lower, upper) in enumerate(((">", "<"), (">=", "<"), (">", "<="), (">=", "<="))):
                    for exterior in (0, 1):
                        left = f"a[i] {lower} {bound(lo)}"
                        right = f"a[i] {upper} {bound(hi)}"
                        expr = f"!({left}) || !({right})" if exterior else f"{right} && {left}"
                        yield Case(f"interval_{t}_{index}_{j}_{exterior}", "condition",
                                   f"{LOOP} d[i] = ({expr}) ? b[i] : 0; return 0;", t, t, t)

    # Exercise the sign transition from the high word to the low
    # word for every constant count, both with and without narrowing.
    for count in range(1, 64):
        for dest in ("i32", "i64"):
            yield Case(f"sar_{count}_to_{dest}", "shift",
                       f"{LOOP} d[i] = a[i] >> {count}; return 0;", "i64", dest, "i64")

    # A complementary pair of shifts of promoted values can be a
    # rotate. The wrong mask, a different source, arithmetic fill
    # or a wider right input can all change a surviving bit.
    for bits in (8, 16, 32):
        t = f"u{bits}"
        for src, val in ((t, "(u64)a[i]"), (f"u{2 * bits}", "(u64)a[i]"),
                         (f"i{bits}", "(i64)a[i]")):
            for amount, count in (("each", "b[i]"), ("uniform", "k"), ("fixed", "3u")):
                for kind, other in (("neg", f"0u - {count}"), ("off", f"1u - {count}"),
                                    ("other", "0u - (u32)a[i]")):
                    left = f"((u64)a[i] << (({other}) & {bits-1}))"
                    right = f"({val} >> ({count} & {bits-1}))"
                    yield Case(f"turn_{src}_to_{t}_{amount}_{kind}", "bits",
                               f"{LOOP} d[i] = {left} | {right}; return 0;", src, t, t)

    # A widened lane shifted by its original width has no sign fill
    # left. Test every distance on both sides of that boundary.
    for bits in (8, 16, 32):
        for t in (f"u{bits}", f"i{bits}"):
            dst = f"u{bits * 2}"
            for k in range(2 * bits):
                # Convert before shifting so the C shift is unsigned.
                for form, mask in (("full", ""), ("low", f" & {(1 << bits) - 6}ULL"),
                                   ("high", f" & {(3 << bits) - 6}ULL")):
                    expr = f"(((u64)a[i]{mask}) << {k})"
                    yield Case(f"widen_shift_{t}_{k}_{form}", "widening",
                               f"{LOOP} d[i] = {expr}; return 0;", t, dst, t)

    # A complete row can be summed horizontally. The rows must stay
    # in order. Cover rearranged inputs, reused partial sums, repeated
    # columns and a missing column, including aliasing output.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        # A row boundary may split the middle vector between two
        # 64-bit rows, or between two of four 32-bit rows.
        widths = range(4, 17) if t in ("u32", "u64") else (4, 8, 16)
        for width in widths:
            fields = [f"a[{width}*i+{j}]" for j in range(width)]
            even = " + ".join(fields[::2])
            odd = " + ".join(fields[1::2])
            for form, expression in (
                ("forward", " + ".join(fields)),
                ("reverse", " + ".join(reversed(fields))),
                ("split", f"({even}) + ({odd})"),
                ("repeat", " + ".join(fields[:-1] + [fields[1]])),
                ("short", " + ".join(fields[:-1])),
                ("extra", " + ".join(fields + [fields[0]])),
            ):
                yield Case(f"field_sum_{form}_{width}_{t}", "rows",
                           f"{LOOP} d[i] = {expression}; return 0;", t, t, t,
                           extent=(width, 1, 1), overlap=form in ("forward", "extra"))
            code = (f"{LOOP} {{ {t} p = {even}; d[2*i] = p + ({odd}); "
                    f"d[2*i+1] = p; }} return 0;")
            yield Case(f"field_sum_shared_{width}_{t}", "rows", code, t, t, t, extent=(width, 2, 1))

    # Subtract alternating columns to make transpositions visible even
    # to an exact integer reduction. Include incomplete final windows.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for width in range(3, 18):
            expr = " ".join(f"{'+' if j % 2 == 0 else '-'} a[{j}*n+i]" for j in range(width))
            yield Case(f"columns_{width}_{t}", "nested",
                       f"{LOOP} d[i] = b[i] {expr}; return 0;", t, t, t,
                       extent=(width, 1, 1), overlap=(width in (7, 8)))
            if 5 <= width <= 8:
                # Distinct weights detect swaps even between columns with the
                # same sign. For 16-bit lanes each intermediate still fits int.
                expr = " + ".join(f"a[i*{width}+{j}] * {2*j + 3}" for j in reversed(range(width)))
                yield Case(f"fields_weighted_{width}_{t}", "rows",
                           f"{LOOP} d[i] = {expr}; return 0;", t, t, t,
                           extent=(width, 1, 1))
            for skip in (False, True):
                fields = [i for i in range(width) if not skip or i != width // 2]
                expr = " ".join(f"{'+' if j % 2 == 0 else '-'} a[i*{width}+{j}]" for j in fields)
                yield Case(f"fields_{width}_{int(skip)}_{t}", "rows",
                           f"{LOOP} d[i] = b[i] {expr}; return 0;", t, t, t,
                           extent=(width, 1, 1), overlap=(width in (5, 7, 8, 15, 16)))

    for t in ("u8", "u16", "u32", "u64"):
        for op, expr in (("add", "x + y"), ("sub", "x - y"), ("reverse_sub", "y - x"),
                         ("xor", "x ^ y"), ("or", "x | y"), ("and", "x & y"),
                         ("product", "(u32)x * y" if t != "u64" else "x * y"),
                         ("min", "x < y ? x : y"), ("max", "x > y ? x : y"),
                         ("min_signed", "x < y ? x : y"), ("max_signed", "x > y ? x : y")):
            element = t.replace("u", "i") if op.endswith("signed") else t
            for lag in (1, 2, 3, 4):
                for reverse in (False, True):
                    start = (f"for (u64 j=n; j>{lag}; --j) {{ u64 i=j-1-{lag};" if reverse
                             else f"for (u64 i={lag}; i<n; ++i) {{")
                    old = f"d[i{'+' if reverse else '-'}{lag}]"
                    body = f"{start} {element} x={old}, y=a[i]; d[i] = {expr}; }} return 0;"
                    yield Case(f"prefix_{op}_{lag}_{int(reverse)}_{element}", "prefix",
                               body, element, element, element,
                               overlap=(op in ("add", "xor") and lag != 3))

    # Array fields sharing an allocation. Some second stores hit the
    # carried value in this round or in a later one, some stay disjoint.
    for t in ("u8", "u32", "f32", "f64"):
        for lag in (1, 2, 4):
            for offset in (0, 1, 13, 63, 64, 65, 257):
                for step in (1, 4):
                    target = f"{offset}+{step}*i+j"
                    body = (f"for (u64 j=0; j<4; ++j) for (u64 i={lag}; i<64; ++i) {{ "
                            f"d[i] = a[i] - d[i-{lag}]; d[{target}] = d[i] + b[i]; }} return 0;")
                    yield Case(f"adjacent_array_{lag}_{step}_{offset}_{t}", "recurrence", body, t, t, t,
                               extent=(1, 9, 1), fixed=64)
        # Check the row/column identity and near misses with a wrap in
        # the narrower index, nonmatching scales and a missing low bit.
        for shift in (0, 3, 5, 6):
            for mask in (15, 31, 63):
                body = (f"{LOOP} {{ u8 j=(u8)(i+239); "
                        f"d[i] = a[((u64)(j/32)<<{shift})+(j&{mask})] + b[i]; }} return 0;")
                yield Case(f"split_subscript_{shift}_{mask}_{t}", "memory", body, t, t, t, extra=(512, 0, 0))

    for bits in (8, 16, 32, 64):
        top = 1 << (bits - 1)
        # Exercise both reciprocal forms, powers of two and the divisors one
        # away. A wider constant also tests narrowing after C promotions.
        divisors = set(range(1, 257)) if bits == 8 else {
            1, 2, 3, 5, 6, 7, 9, 10, 11, 13, 17, 19, 23, 27, 31, 37, 63, 100,
            127, 128, 129, 251, 255, 256, 257, 1000, top - 1, top, top + 1,
            top + 3, top + top // 2, top * 2 - 2, top * 2 - 1,
        }
        if bits == 64:
            # Products with distinct carries at the 32-bit boundary
            # and with large divisors near the top signed value.
            divisors.update((2**31 + 1, 2**32 - 1, 2**32 + 1, 2**32 + 3,
                             0x1999999999999999, 0x7fffffff00000001, top - 59))
        for power in range(9, bits - 1, 4):
            divisors.update((1 << power) + d for d in (-1, 0, 1))
        for signed in (False, True):
            t = ("i" if signed else "u") + str(bits)
            for d in sorted(divisors):
                for negative in (False, True) if signed else (False,):
                    if signed and (d > top or (d == top and not negative and bits >= 32)):
                        continue
                    if d == 1 and negative and bits >= 32:
                        continue  # INT_MIN / -1 is undefined.
                    suffix = ("" if signed else "U") + ("LL" if bits == 64 else "")
                    divisor = f"{d}{suffix}"
                    if negative:
                        divisor = f"(-{d-1}{suffix}-1)" if d == top else f"(-{divisor})"
                    for op, symbol in (("quotient", "/"), ("remainder", "%")):
                        name = f"{op}_{t}_{'neg' if negative else ''}{d}"
                        body = f"{LOOP} d[i] = a[i] {symbol} {divisor}; return 0;"
                        yield Case(name, "divisors", body, t, t, t)
        if bits >= 16:
            # Exact bias and off-by-one cases at every encodable narrowing
            # shift. The wider addition is explicitly modular, even for i64.
            for shift in range(1, bits // 2 + 2):
                for delta in (-1, 0, 1):
                    bias = (1 << (shift-1)) + delta
                    for prefix in ("i", "u"):
                        t = f"{prefix}{bits}"
                        dest = f"{prefix}{bits//2}"
                        expr = f"({t})((u64)a[i]+{bias}ULL) >> {shift}"
                        name = f"bias_{t}_{shift}_{bias}"
                        yield Case(name, "narrowing", f"{LOOP} d[i] = {expr}; return 0;", t, dest, t)
        for count in (2, 3, 4):
            for order in permutations(range(count)):
                name = "".join(map(str, order))
                body = " ".join(f"d[{count}*i+{j}] = a[{count}*i+{k}];" for j, k in enumerate(order))
                t = f"u{bits}"
                yield Case(f"permute_{t}_{name}", "permutations", f"{LOOP} {{ {body} }} return 0;",
                           t, t, t, extent=(count, count, count))

    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for row in (7, 16, 31, 64, 257, 256):
            body = (f"for (u64 i=0; i<32; ++i) (d+{row}*i)[i] = (a+{row}*i)[i] + b[i];"
                    " return 0;")
            yield Case(f"diagonal{row}_{t}", "strided", body, t, t, t, fixed=32,
                       extent=(row+1, row+1, 1), extra=(-row, -row, 0))
        # Read one field and update another, including a lower address.
        # End the allocated record at the last accessed element.
        for count in (2, 3, 4):
            for src in range(count):
                for dst in range(count):
                    last = max(src, dst)
                    body = (f"{LOOP} d[{count}*i+{dst}] = d[{count}*i+{src}] + a[{count}*i+{last}];"
                            " return 0;")
                    yield Case(f"update_alias_{count}_{src}_{dst}_{t}", "interleaved", body, t, t, t,
                               extent=(count,)*3, extra=(last+1-count,)*3, overlap=True)
        # A contiguous input alongside strided loads and one sparse
        # output. End each array exactly at the last scalar access.
        # The no-restrict forms also exercise both overlap directions.
        for src, dst, other in product(range(2), repeat=3):
            left = f"d[2*i+{src}]"
            right = f"b[2*i+{other}]"
            for kind, expr in (("add", f"{left} + (a[i] + {right})"),
                               ("sub", f"(a[i] - {left}) - {right}"),
                               ("copy", f"{right} + a[i]")):
                last = dst if kind == "copy" else max(src, dst)
                for alias in (False, True):
                    name = f"mixed_stride_{kind}_{src}{dst}{other}_{int(alias)}_{t}"
                    if kind == "copy" and src != 0:
                        continue
                    yield Case(name, "interleaved",
                               f"{LOOP} d[2*i+{dst}] = {expr}; return 0;", t, t, t,
                               extent=(1, 2, 2), extra=(0, last-1, other-1), overlap=alias)
        # Vary loop-carried distances, including non-divisors of the
        # unroll factor. An intervening store can invalidate a later seed.
        for lag in (1, 2, 3, 4, 5):
            for tag, after in (("carry", ""), ("replace", "d[i-1] = b[i];"),
                               ("conditional", "if (k & 1) d[i-1] = b[i];"),
                               ("other", "d[i+1] = b[i];")):
                body = f"for (u64 i={lag}; i<n; ++i) {{ d[i] = a[i]+d[i-{lag}]; {after} }} return 0;"
                yield Case(f"{tag}_{lag}_{t}", "carried", body, t, t, t, extra=(1, 1, 1), overlap=True)
            body = f"for (u64 i=n; i>{lag}; --i) d[i-1-{lag}]=d[i-1]+a[i-1]; return 0;"
            yield Case(f"backward_{lag}_{t}", "carried", body, t, t, t, overlap=True)

        # An unrolled scatter must preserve duplicate-store order and
        # may not hoist a source read across a possibly aliasing store.
        for alias in (False, True):
            for mask in (1, 7, 255):
                rhs = t if alias else "u32"
                index = f"(b[i] & {mask})" if rhs.startswith("u") else f"((k+i*3) & {mask})"
                for tag, left, right, extent, extra in (
                        ("write", index, "i", (1, 0, 1), (0, mask+1, 0)),
                        ("read", "i", index, (0, 1, 1), (mask+1, 0, 0))):
                    body = f"{LOOP} d[{left}] = a[{right}]; return 0;"
                    yield Case(f"indirect_{tag}_{int(alias)}_{mask}_{t}", "indirect", body,
                               t, t, rhs, extent=extent, extra=extra, overlap=alias)
            # Address formation can wrap before promotion. Two low
            # subscripts that differ by one need not select neighbors.
            body = " ".join(f"d[{i}] = a[(u8)(k+{i})] + b[{i}];" for i in range(8))
            yield Case(f"indexed_wrap_{int(alias)}_{t}", "indexed", body+" return 0;", t, t, t,
                       extent=(0, 1, 1), extra=(256, 0, 0), fixed=8, overlap=alias)
        for name, step in (("dynamic", "1+(k%7)"), ("choice", "(k&1) ? 1 : 4"), ("zero", "(k&1) ? 0 : 3")):
            body = f"u64 step={step}; {LOOP} d[i]=a[step*i]+b[i]; return 0;"
            yield Case(f"stride_alias_{name}_{t}", "alias", body, t, t, t, extent=(7, 7, 7), overlap=True)
        for count in (2, 4, 8, 16):
            # Arbitrary lane addresses, including duplicates, at a guarded
            # boundary. The overlap version must preserve store-to-load order.
            for alias in (False, True):
                body = " ".join(f"d[{i}]=a[(k+{i*i+3*i})&{count-1}]+b[{i}];" for i in range(count))
                yield Case(f"indexed_{count}_{int(alias)}_{t}", "indexed", body+" return 0;", t, t, t,
                           fixed=count, overlap=alias)

    # Contiguous reductions and near misses. The final input is adjacent to
    # an inaccessible page even when the sum has an odd number of terms.
    for bits in (8, 16, 32, 64):
        types = [(f"u{bits}", f"u{bits}")]
        for wide in (16, 32, 64):
            if wide > bits:
                types.extend((f"{kind}{bits}", f"u{wide}") for kind in ("i", "u"))
        for t, dst in types:
            for count in (3, 4, 5, 6, 7, 8, 9, 13, 15, 16, 17, 23, 31, 32, 33):
                for reverse in (False, True):
                    order = range(count-1, -1, -1) if reverse else range(count)
                    terms = " + ".join(f"({dst})a[{i}]" for i in order)
                    yield Case(f"row_{t}_{dst}_{count}_{int(reverse)}", "short rows",
                               f"d[{count-1}] = {terms}; return 0;", t, dst, t, fixed=count)
        u = f"u{bits}"
        for count in (5, 9, 17):
            for tag, body in (
                ("hole", " ".join(f"s += a[{i}];" for i in range(count) if i != 2)),
                ("duplicate", " ".join(f"s += a[{max(i, 1)}];" for i in range(count))),
                ("store", " ".join(f"s += a[{i}];" + (" d[1] = k;" if i == 2 else "") for i in range(count))),
                ("volatile", " ".join(f"s += ((volatile {u} *)a)[{i}];" for i in range(count))),
            ):
                yield Case(f"row_{tag}_{u}_{count}", "short rows", f"{u} s=0; {body} return s;",
                           u, u, u, fixed=count, overlap=True)

    # A lane pack starts with a scalar SIMD load. Keep its first byte
    # on the stack, including frames beyond the unscaled immediate
    # and beyond one page of scaled byte offsets.
    for size in (64, 512, 8192):
        for width in (4, 8, 16):
            picks = " ".join(f"d[{j}]=local[{(7 * j + 2) % size}];" for j in range(width))
            yield Case(f"frame_pack_{size}_{width}", "short rows",
                       f"u8 local[{size}]; for (int i=0;i<{size};++i) local[i]=a[i]^b[i]; {picks} return 0;",
                       "u8", "u8", "u8", fixed=size)

    # A store in one row supplies the next row. Exercise a second
    # counter and a running column offset along with the scaled index.
    for t in ("f32", "f64", "u32", "u64"):
        for step in (4, 17, 32, 256):
            for skip in (False, True):
                test = "if (b[j] > 0)" if skip else ""
                body = (f"for (u64 j=0, i=1; i<n; ++i, ++j) {test} "
                        f"d[i*{step}] = d[(i-1)*{step}] + b[j]*a[i*{step}]; return 0;")
                yield Case(f"row_carry_{step}_{int(skip)}_{t}", "prefix", body, t, t, t,
                           extent=(step, step, 1), extra=(1-step, 1-step, 0))
            yield Case(f"row_carry_nested_{step}_{t}", "prefix",
                       f"u64 pick=0; for (u64 col=0; col<3; ++col) {{ "
                       f"for (u64 i=1; i<n; ++i) {{ d[i*{step}+col] = d[(i-1)*{step}+col]"
                       f" + b[pick]*a[i*{step}+col]; ++pick; }} ++pick; }} return pick;",
                       t, t, t, extent=(step, step, 3), extra=(3-step, 3-step, 0))

    # Source unrolling may hide a contiguous stencil. Also vary the
    # direction of the subtraction on one lane and feed an updated
    # element into the following operation to exercise rejection.
    for t in ("u32", "u64", "f32", "f64"):
        for step in (2, 3, 4, 5, 7, 8, 16):
            for kind in ("add", "product", "subtract", "reverse", "mixed", "carry"):
                ops = []
                for j in range(step):
                    x, y = f"d[i+{j}]", f"d[i+{j+1}]"
                    op = "+" if kind == "add" else "*" if kind == "product" else "-"
                    rev = kind == "reverse" or (kind == "mixed" and j == step // 2)
                    ops.append(f"{y if kind == 'carry' else x} = {y if rev else x} {op} {x if rev else y};")
                body = f"for (u64 i=0; i<n*{step}; i+={step}) {{ {' '.join(ops)} }} return 0;"
                yield Case(f"unrolled_{kind}_{step}_{t}", "strided", body, t, t, t,
                           extent=(1, step, 1), extra=(0, 1, 0))

    # Forwards and backwards, with independent signs on the offsets.
    # Include collisions between different logical iterations when the
    # output overlaps either input. All three arrays end at a guard page.
    for t in ("u32", "u64", "f32", "f64"):
        for strides in ((17, 17, 17), (13, 15, 1), (1, 32, 52)):
            for direction in range(8):
                a, d, b = [f"{s}*(n-1-i)" if direction >> j & 1 else f"{s}*i"
                           for j, s in enumerate(strides)]
                for alias in (False, True):
                    label = "_".join(map(str, strides))
                    yield Case(f"column_{label}_{direction}_{int(alias)}_{t}", "strided",
                               f"{LOOP} d[{d}] = a[{a}] + b[{b}]; return 0;", t, t, t,
                               extent=strides, extra=tuple(1-s for s in strides), overlap=alias)

    # A minimum or maximum kept in memory can alias an input midway
    # through a group. Include both traversals, non-unit strides, and
    # a wider comparison whose result is truncated only after the test.
    for bits in (8, 16, 32, 64):
        for t in (f"u{bits}", f"i{bits}"):
            for label, op in (("min", "<"), ("max", ">=")):
                for stride in (1, 3, 17):
                    for rev in (False, True):
                        index = "n - 1 - i" if rev else "i"
                        term = f"({t})((u{bits})a[i] + (u{bits})b[{stride} * ({index})])"
                        body = f"{{ {t} x = {term}; d[0] = d[0] {op} x ? d[0] : x; }}"
                        yield Case(f"memory_{label}_{stride}_{int(rev)}_{t}", "memory reduction",
                                   f"for (u64 i=0; i<n; ++i) {body} return 0;", t, t, t,
                                   extent=(1, 1, stride), extra=(0, 0, 1-stride), overlap=True)
                yield Case(f"memory_{label}_one_{t}", "memory reduction",
                           f"for (u64 i=0; i<n; ++i) d[0]=d[0] {op} a[i]?d[0]:a[i]; return 0;",
                           t, t, t, overlap=True)
                yield Case(f"memory_{label}_revisit_{t}", "memory reduction",
                           f"for (u64 i=0; i<n; ++i) d[0]=d[0] {op} d[i]?d[0]:d[i]; return 0;",
                           t, t, t)
                if bits < 64:
                    wide = "i64" if t[0] == "i" else "u64"
                    body = f"{{ {wide} x = ({wide})a[i] + b[i]; d[0] = d[0] {op} x ? d[0] : x; }}"
                    yield Case(f"memory_{label}_wider_{t}", "memory reduction",
                               f"for (u64 i=0; i<n; ++i) {body} return 0;", t, t, t, overlap=True)

    # The trip count may be zero when the end lies below a nonzero
    # lower bound. Signed, widened, and inclusive comparisons use
    # different guards even when the loop body is identical.
    for index in ("i32", "i64", "u32", "u64"):
        for start in (0, 1, 3, 15, 64):
            for test, high, label in (("<", "n", "below"), ("<=", "n", "through"),
                                      ("<", "(i64)n-8" if index[0] == "i" else "n>>1", "short")):
                body = (f"for ({index} i={start}; i{test}({index})({high}); ++i) "
                        "d[i]=a[i]+b[i]; return 0;")
                yield Case(f"entry_{label}_{start}_{index}", "dynamic tails", body, "u32", "u32", "u32",
                           extra=(1, 1, 1) if test == "<=" else (0, 0, 0))

    # Conditional prefix sums. A false step either skips all data
    # accesses or replaces the previous value. Change the operation,
    # the direction of the test, and which arrays can overlap.
    for t in ("u8", "u16", "u32", "u64"):
        for label, op in (("add", "+"), ("or", "|"), ("xor", "^")):
            for test, decision in (("zero", "!a[i]"), ("nonzero", "a[i]"), ("low", "a[i] < 23"),
                                   ("high", "a[i] > 47"), ("negative", f"(i{t[1:]})a[i] < 0")):
                for skip in (False, True):
                    update = f"d[i-1] {op} b[i]"
                    body = (f"if ({decision}) d[i]={update};" if skip else
                            f"d[i]={decision} ? {update} : b[i];")
                    yield Case(f"segment_{label}_{test}_{int(skip)}_{t}", "segmented prefix",
                               f"for (u64 i=1; i<n; ++i) {body} return 0;", t, t, t,
                               overlap=(test == "negative" and label == "add"))
            yield Case(f"segment_edges_{label}_{t}", "segmented prefix",
                       f"for (u64 i=1; i<n; ++i) if (a[i]) d[i]=d[i-1] {op} b[i]; return 0;",
                       t, t, t, inputs="segment_edges")
            # The first d[i-1] is in the guard. The input always
            # starts with a reset, so it must never be read.
            for skip in (False, True):
                body = (f"if (a[i]) d[i]=d[i-1] {op} b[i];" if skip else
                        f"d[i]=a[i] ? d[i-1] {op} b[i] : b[i];")
                yield Case(f"segment_start_{label}_{int(skip)}_{t}", "segmented prefix",
                           f"for (i64 i=0; i<(i64)n; ++i) {body} return 0;", t, t, t, inputs="reset_first")
        lanes = 512 // int(t[1:])
        # Exercise the transition between complete and partial groups
        # even if the last live value is far short of the flag count.
        for limit in (*range(lanes + 2), *(k * lanes + j for k in (2, 3, 5) for j in (-1, 0, 1))):
            yield Case(f"segment_end_{t}_{limit}", "segmented prefix",
                       "for (u64 i=1; i<n; ++i) if (a[i]) d[i]=d[i-1]+b[i]; return 0;", t, t, t,
                       extent=(1, 0, 0), extra=(0, limit, limit), inputs="guarded_mask")
        for limit in (0, 1, lanes - 1, lanes, lanes + 1, 2 * lanes - 1, 2 * lanes, 2 * lanes + 1):
            # Padding compares true. No lane beyond n can read d or b.
            yield Case(f"segment_inverted_end_{t}_{limit}", "segmented prefix",
                       "for (u64 i=1; i<n; ++i) if (!a[i]) d[i]=d[i-1]^b[i]; return 0;", t, t, t,
                       extent=(1, 0, 0), extra=(0, limit, limit), inputs="guarded_zero")
        for label, statement in (("other", "d[i] = a[i] ? d[i-1]+b[i] : b[i+1];"),
                                 ("gap", "if (a[i]) d[i] = d[i-2]+b[i];"),
                                 ("overwrite", "if (a[i]) d[i] = d[i-1]+b[i]; d[i-1] = b[i];"),
                                 ("reverse", "d[i] = a[i] ? b[i]-d[i-1] : b[i];"),
                                 ("vary", "if (a[i] > b[i]) d[i] = d[i-1]+b[i];"),
                                 ("min", "d[i] = d[i-1] < a[i] ? d[i-1] : b[i];")):
            yield Case(f"segment_miss_{label}_{t}", "segmented prefix",
                       f"for (u64 i=2; i<n; ++i) {{ {statement} }} return 0;", t, t, t, extra=(0, 0, 1))

    # Floating point scans keep every step in the original order. The
    # predicate may be either a floating comparison or an integer flag.
    for t in ("f32", "f64"):
        u = "u" + t[1:]
        for g, decision in ((u, "a[i] != 0"), (t, "a[i] > 0"), (t, "a[i] <= -5")):
            gate = "flag" if g == u else "positive" if ">" in decision else "negative"
            for name, update in (("add", "d[i-1]+b[i]"), ("subtract", "d[i-1]-b[i]"),
                                 ("reverse", "b[i]-d[i-1]"), ("multiply", "d[i-1]*b[i]")):
                for skip in (False, True):
                    body = (f"if ({decision}) d[i]={update};" if skip else
                            f"d[i]={decision} ? {update} : b[i];")
                    start = int(g == t)
                    yield Case(f"segment_{gate}_{name}_{int(skip)}_{t}", "segmented prefix",
                               f"for (i64 i={start}; i<(i64)n; ++i) {body} return 0;", g, t, t,
                               inputs="ordinary" if start else "reset_first",
                               overlap=bool(start) and gate == "positive" and name == "subtract")

        for label, comparison in (("ne", "a[i] != 1"), ("eq", "a[i] == 0"),
                                  ("lt", "a[i] < 3"), ("ge", "a[i] >= 1"),
                                  ("not_lt", "!(a[i] < 3)"), ("not_ge", "!(a[i] >= -1)")):
            yield Case(f"segment_test_{label}_{t}", "segmented prefix",
                       f"for (u64 i=1; i<n; ++i) if ({comparison}) d[i]=d[i-1]+b[i]; return 0;",
                       t, t, t, overlap=True)

        for limit in range(2 + 512 // int(t[1:])):
            yield Case(f"segment_end_{t}_{limit}", "segmented prefix",
                       "for (u64 i=1; i<n; ++i) if (a[i]) d[i]=b[i]-d[i-1]; return 0;", u, t, t,
                       extent=(1, 0, 0), extra=(0, limit, limit), inputs="guarded_mask")

    # Straight-line groups separated by a store. An overlapping access
    # to the second group must still see the first group's write.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        lanes = 128 // int(t[1:])
        for count in (2*lanes, 4*lanes):
            for label, transform in (("adjacent", 0), ("lookback", lanes), ("reversed", -1)):
                places = list(range(count))
                if transform < 0:
                    places = places[lanes:] + places[:lanes]
                body = " ".join(f"d[{i}] = a[{max(0, i-transform) if transform > 0 else i}] + b[{i}];" for i in places)
                for alias in (False, True):
                    yield Case(f"joined_{label}_{t}_{count}_{int(alias)}", "short rows",
                               body + " return 0;", t, t, t, fixed=count, overlap=alias)

    # A partially overlapping last group must use the correct counter,
    # stop at the last writable element and never replay an update.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        width = 128 // int(t[1:])
        for length in sorted({width + 1, 2*width - 1, 2*width, 3*width + 1, 4*width - 1, 7*width + 1,
                              8*width, 8*width + 1, 16*width - 1, 16*width, 16*width + 1}):
            for tag, body in (
                ("induction", "d[i] = a[i] + i;"),
                ("in_place", "d[i] += b[i];"),
                ("alias", "d[i] = a[i] + b[i];"),
                ("live", "d[i] = b[i] - a[i];"),
                ("window", "d[i] = a[i] + a[i+1];"),
            ):
                result = "i" if tag == "live" else "0"
                code = f"int i; for (i=0; i<{length}; ++i) {{ {body} }} return {result};"
                yield Case(f"short_{tag}_{length}_{t}", "fixed loops", code, t, t, t, fixed=length,
                           overlap=tag == "alias", extra=(int(tag == "window"), 0, 0))

    # Compact stores may never touch anything past the last winner.
    # The guard can follow even the first byte of a mostly empty group.
    for bits in (8, 16, 32, 64):
        for t in (f"u{bits}", f"i{bits}"):
            for limit in range(512 // bits + 2):
                body = f"u64 j=0; {LOOP} if (a[i] > b[i]) d[j++] = a[i]; return j;"
                yield Case(f"pack_exact_{limit}_{t}", "compaction", body, t, t, t,
                           extent=(1, 0, 1), extra=(0, limit, 0), inputs="guarded_compact")
            for tag, test, value in (("lt", "a[i] < b[i]", "b[i]"), ("ge", "a[i] >= b[i]", "a[i]"),
                                     ("eq", "a[i] == b[i]", "a[i]"), ("ne", "a[i] != b[i]", "b[i]"),
                                     ("const", "a[i] > 7", "a[i]"), ("key", f"a[i] != ({t})k", "a[i]")):
                for alias in (False, True):
                    body = f"u64 j=1; {LOOP} if ({test}) d[j++] = {value}; return j;"
                    yield Case(f"pack_{tag}_{int(alias)}_{t}", "compaction", body, t, t, t,
                               overlap=alias, extra=(0, 1, 0))
            for tag, body in (
                ("twice", "if (a[i] > b[i]) { d[j]=a[i]; j+=2; }"),
                ("strided", "if (a[i] > b[i]) d[2*j++]=a[i];"),
                ("wrong_arm", "if (a[i] > b[i]) d[j]=a[i]; else ++j;"),
                ("volatile", f"if (a[i] > b[i]) ((volatile {t}*)d)[j++]=a[i];"),
            ):
                yield Case(f"pack_{tag}_{t}", "compaction", f"u64 j=0; {LOOP} {{ {body} }} return j;",
                           t, t, t, extent=(1, 2, 1))

    # Both comparison orders, which arm of the select each tested input
    # supplies, and which comparison is on the left of the conjunction.
    for bits in (8, 16, 32, 64):
        for t in (f"u{bits}", f"i{bits}"):
            for p, q in (("<", "<"), (">", "<"), ("<", ">"), (">", ">"), ("==", ">="), ("<=", "==")):
                tests = (f"a[i] {p} ({t})k", f"b[i] {q} 13")
                tag = {"<": "lt", ">": "gt", "==": "eq", "<=": "le", ">=": "ge"}
                for op, join in (("and", "&&"), ("or", "||")):
                    for order, arms in enumerate(("a[i] : b[i]", "b[i] : a[i]")):
                        name = f"choose_{tag[p]}_{op}_{tag[q]}_{order}_{t}"
                        body = f"{LOOP} d[i] = {tests[0]} {join} {tests[1]} ? {arms}; return 0;"
                        yield Case(name, "compound predicates", body, t, t, t)

    # The input immediately behind d may be on either side. A
    # second carried input must prevent the single-stream scan.
    for t in ("u8", "u16", "u32", "u64"):
        for tag, term in (("add", "a[i]+b[i]"), ("sub", "a[i]-b[i]"), ("reverse", "b[i]-a[i]"),
                          ("xor", "a[i]^b[i]"), ("or", "a[i]|b[i]"), ("and", "a[i]&b[i]"),
                          ("mul", f"({'u64' if t=='u64' else 'u32'})a[i]*b[i]"),
                          ("max", "a[i]>b[i]?a[i]:b[i]")):
            yield Case(f"distance_{tag}_{t}", "distance alias", f"{LOOP} d[i]={term}; return n;",
                       t, t, t, overlap=True)
        for gap in (0, 1, 2, 3, 4, 8, 16):
            body = f"{LOOP} d[i] = a[i] + a[i+{gap}]; return n;"
            yield Case(f"distance_two_{gap}_{t}", "distance alias", body, t, t, t, overlap=True, extra=(gap, 0, 0))
        for gap in (0, 1, 2, 4, 8):
            body = f"{LOOP} d[i] = a[i] ^ d[i+{gap}]; return n;"
            yield Case(f"distance_update_{gap}_{t}", "distance alias", body, t, t, t, overlap=True, extra=(0, gap, 0))

    # The last group of a reverse traversal ends at the low guard.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for flags in range(1, 8):
            a, b, d = ("n-i-1" if flags & bit else "i" for bit in (1, 2, 4))
            body = f"{LOOP} d[{d}] = a[{a}] + b[{b}] + ({t})i; return n;"
            yield Case(f"turn_constant_{flags}_{t}", "dynamic tails", body, t, t, t)
            body = (f"i64 s = k&1 ? -1 : 1; i64 p = s < 0 ? (i64)n-1 : 0; "
                    f"{LOOP} {{ u64 j = p + s*(i64)i; "
                    f"d[{'j' if flags&4 else 'i'}] = a[{'j' if flags&1 else 'i'}] + b[{'j' if flags&2 else 'i'}]; }} return n;")
            yield Case(f"turn_runtime_{flags}_{t}", "dynamic tails", body, t, t, t)
            yield Case(f"turn_alias_{flags}_{t}", "dynamic tails", body, t, t, t, overlap=True)
        for length in (17, 31, 33, 49, 63, 65, 95, 127):
            body = f"for (u64 i=0; i<{length}; ++i) d[{length}-i-1] = a[i] + b[{length}-i-1]; return 0;"
            yield Case(f"turn_short_{length}_{t}", "fixed loops", body, t, t, t, fixed=length)

    # Phase and direction both matter for aliases between records.
    # Include loads moved across a store of the very same iteration.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for step in (2, 3, 4):
            hi = step - 1
            for read, write in ((0, 0), (0, hi), (hi, 0), (hi, 1)):
                body = f"d[{step}*i+{write}] = a[{step}*i+{read}] + b[{step}*i+{hi-read}];"
                yield Case(f"phase_{step}_{read}_{write}_{t}", "record alias", f"{LOOP} {{ {body} }} return 0;",
                           t, t, t, extent=(step, step, step), overlap=True)
            for flip in (False, True):
                for rev in (False, True):
                    body = " ".join(f"d[{step}*i+{hi-j if flip else j}] = a[{step}*i+{hi-j if rev else j}] + b[{step}*i+{j}];"
                                    for j in range(step))
                    yield Case(f"phase_full_{step}_{int(flip)}_{int(rev)}_{t}", "record alias",
                               f"{LOOP} {{ {body} }} return 0;", t, t, t, extent=(step, step, step), overlap=True)

    # A final vector may repeat assignments only if they cannot influence
    # any of the loads. Vary the alignment, count and alias displacement.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        for tag, statement in (
            ("induction", f"d[i] = a[i] + ({t})i;"),
            ("window", "d[i] = a[i] + a[i+1];"),
            ("in_place", "d[i] += b[i];"),
            ("alias", "d[i] = a[i] + b[i];"),
            ("predicated", "d[i] = a[i] > 7 && b[i] < 11 ? a[i] : b[i];"),
            ("conditional", "if (a[i] < b[i]) d[i] += b[i];"),
            ("volatile", f"((volatile {t} *)d)[i] = a[i] + b[i];"),
        ):
            body = f"u64 i; for (i=0; i<n; ++i) {{ {statement} }} return i;"
            yield Case(f"finish_{tag}_{t}", "dynamic tails", body, t, t, t,
                       overlap=tag == "alias", extra=(int(tag == "window"), 0, 0))
        for stride in (2, 3, 4):
            # End exactly at the final store, with no trailing padding.
            # The input can share storage in either direction.
            for field in range(stride):
                # The read and write may name different fields of one
                # record. Test both directions around the vector boundary.
                src = (field + 1) % stride
                yield Case(f"update_gap_{stride}_{field}_{t}", "strided",
                           f"{LOOP} d[{stride}*i+{field}] = d[{stride}*i+{src}] + b[i]; return 0;", t, t, t,
                           extent=(1, stride, 1), extra=(0, max(field, src) + 1 - stride, 0))
                # Keep only the selected fields. Unused inputs and the last
                # gap may be right against an inaccessible page.
                j = stride - 1 - field
                ends = (field + 1 - stride, src + 1 - stride, j + 1 - stride)
                for alias in (False, True):
                    yield Case(f"same_gaps_{stride}_{field}_{int(alias)}_{t}", "strided",
                               f"{LOOP} d[{stride}*i+{src}] = a[{stride}*i+{field}] - b[{stride}*i+{j}]; return 0;",
                               t, t, t, extent=(stride, stride, stride), extra=ends, overlap=alias)
                if t in ("u32", "u64", "f32", "f64") and stride >= 3:
                    # Shift the result within the record. At a triple
                    # boundary its source may be in the previous vector.
                    for first in range(field):
                        for other in range(stride):
                            for alias in (False, True):
                                yield Case(f"shifted_field_{stride}_{first}_{field}_{other}_{int(alias)}_{t}", "strided",
                                           f"{LOOP} d[{stride}*i+{field}] = d[{stride}*i+{first}] + "
                                           f"b[{stride}*i+{other}]; return 0;", t, t, t, extent=(1, stride, stride),
                                           extra=(0, field+1-stride, other+1-stride), overlap=alias)
                yield Case(f"same_gap_update_{stride}_{field}_{t}", "strided",
                           f"{LOOP} d[{stride}*i+{field}] = (d[{stride}*i+{src}] + b[{stride}*i+{j}]) * 3; return 0;",
                           t, t, t, extent=(1, stride, stride), extra=(0, max(field, src) + 1 - stride, ends[2]))
                for alias in (False, True):
                    yield Case(f"gap_{stride}_{field}_{int(alias)}_{t}", "strided",
                               f"{LOOP} d[{stride}*i+{field}] = a[i] - b[i]; return 0;", t, t, t,
                               extent=(1, stride, 1), extra=(0, field + 1 - stride, 0), overlap=alias)
            for update in (False, True):
                fields = " ".join(f"d[{stride}*i+{j}] {'+=' if update else '='} a[{stride}*i+{stride-1-j}] + b[i];"
                                  for j in range(stride))
                yield Case(f"finish_row_{stride}_{int(update)}_{t}", "dynamic tails",
                           f"{LOOP} {{ {fields} }} return n;", t, t, t, extent=(stride, stride, 1))

    # For either order of a packed comparison, keep each input
    # live separately and then together. Include a second observable
    # use after the write and unqualified pointers with both aliases.
    for bits in (8, 16, 32, 64):
        for t in (f"i{bits}", f"u{bits}"):
            for name, op in zip(("lt", "gt", "le", "ge", "eq", "ne"), ("<", ">", "<=", ">=", "==", "!=")):
                for tag, value in (("left", "a[i]"), ("right", "b[i]"), ("constant", "19")):
                    yield Case(f"compare_store_{name}_{tag}_{t}", "predicated store",
                               f"{LOOP} if (a[i] {op} b[i]) d[i] = {value}; return 0;", t, t, t)
                for tag, use in (("stores", ""), ("value", "d[2*n+i]=x;"),
                                 ("later", "total+=x;")):
                    body = (f"u64 total=0; {LOOP} {{ int x = a[i] {op} b[i]; "
                            f"if (x) {{ d[i]=a[i]; d[n+i]=b[i]; }} {use} }} return total;")
                    yield Case(f"predicate_{name}_{tag}_{t}", "predicated store", body,
                               t, t, t, extent=(1, 3 if tag == "value" else 2, 1))
                yield Case(f"compare_store_{name}_live_{t}", "predicated store",
                           f"{LOOP} {{ if (a[i] {op} b[i]) d[i] = b[i]; d[n+i] = a[i] ^ b[i]; }} return 0;",
                           t, t, t, extent=(1, 2, 1))
                yield Case(f"compare_store_{name}_overlap_{t}", "predicated store",
                           f"{LOOP} if (a[i+1] {op} b[i]) d[i] = a[i+1]; return 0;",
                           t, t, t, extra=(1, 0, 0), overlap=True)

    # Every possible page boundary through a 512-bit vector, including
    # masks with no accessible input or output lanes at all.
    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        lanes = 512 // int(t[1:])
        for limit in range(lanes + 2):
            # A gap can straddle the guard page, including at the end
            # of a completely active group. No trailing padding is valid.
            for offset in (0, 1):
                count = 2 * limit - 1 + offset if limit else 0
                yield Case(f"masked_stride2_{offset}_{t}_{limit}", "guarded access",
                           f"{LOOP} if (a[i]) d[2*i+{offset}] = b[i]; return 0;", "u"+t[1:], t, t,
                           extent=(1, 0, 0), extra=(0, count, limit), inputs="guarded_mask")
            for tag, statement in (("read", "d[i] = a[i] ? b[i] : 13;"),
                                   ("update", "if (a[i]) d[i] += b[i];"),
                                   ("write", "if (a[i]) d[i] = k;"),
                                   ("copy", "if (a[i]) d[i] = b[i];")):
                write = tag != "read"
                yield Case(f"masked_{tag}_{t}_{limit}", "guarded access",
                           f"{LOOP} {statement} return 0;", "u"+t[1:], t, t,
                           extent=(1, int(not write), 0), extra=(0, limit if write else 0, limit),
                           inputs="guarded_mask")

    for t in ("u8", "u16", "u32", "u64", "f32", "f64"):
        # Save the final store only when earlier stores are unobservable.
        for name, body in (
            ("observe", "d[i] = d[i-1] + a[i]; d[i-1] = d[i] + b[i];"),
            ("future", "d[i] = d[i-1] + a[i]; d[i-1] = d[i+1] + b[i];"),
            ("earlier", "d[i] = d[i-1] + a[i] + d[i-2]; d[i-1] = b[i];"),
            ("conditional", "d[i] = d[i-1] + a[i]; if (a[i] > 9) d[i-1] = b[i];"),
            ("prior", "d[i-1] = b[i]; d[i] = d[i-1] + a[i];"),
            ("fixed_gap", "d[i] = d[i-2] + a[i]; d[i-1] = b[i];"),
            ("ordinary", "d[i] = d[i-1] + a[i]; d[i-1] = b[i];"),
            ("volatile", f"d[i] = d[i-1] + a[i]; ((volatile {t}*)d)[i-1] = b[i];"),
        ):
            code = f"for (u64 i=2; i<n; ++i) {{ {body} }} return 0;"
            yield Case(f"overwrite_{name}_{t}", "carried", code, t, t, t, extra=(0, 1, 0))
        code = "for (u64 i=n; i>1; --i) { d[i-2]=d[i-1]+a[i-2]; d[i-1]=b[i-2]; } return 0;"
        yield Case(f"overwrite_descending_{t}", "carried", code, t, t, t)
        # A narrow counter may wrap either before or after adding
        # the offset. Test at the sign bit and at the unsigned limit,
        # including wrap on the very first increment.
        for it, limit, offset in (("u8", 256, 0), ("i8", 128, 128)):
            for start in (0, limit - 1, limit - 21):
                for gap in (1, 3, 17):
                    code = (f"u8 i={start}; for (u32 j=0; j<99; ++j,++i) {{ "
                            f"d[{offset}+({it})(i+{gap})]=d[{offset}+({it})i]+a[j]; }} return 0;")
                    yield Case(f"wrap_index_{it}_{start}_{gap}_{t}", "carried", code, t, t, t,
                               fixed=99, extent=(1, 0, 1), extra=(0, 256, 0))
        for index in ("u32", "i32", "u64"):
            for mode, actions in (
                ("advance", "if (d[i]<8) { if (d[i+257]<8) d[i]+=a[i]; d[i+258]=a[i]+b[i]; }"),
                ("unrelated", "if (d[i]<8) d[257+i]=a[i]; if (b[i]>2) d[i]=a[i];"),
                ("both", "if (d[i]<8) { d[257+i]=a[i]; if (b[i]<8) d[i]+=a[i]; }"),
                ("after", "if (d[i]<8) { d[257+i]=a[i]; if (b[i]<8) d[i]+=a[i]; } d[i]+=b[i];"),
            ):
                yield Case(f"branch_guard_{mode}_{index}_{t}", "guarded reads",
                           f"for ({index} i=0; i<257; ++i) {{ {actions} }} return 0;",
                           t, t, t, fixed=257, extent=(1, 2, 1), extra=(0, 1, 0), overlap=True)
        # A load on a mutually exclusive path can cross an earlier
        # conditional store. Keep the original lane when nesting an
        # additional branch, and the newly stored value when reading
        # on the same path. Offset writes can affect a different lane.
        for mode, operation in (
            ("other", "if (a[i]>42) { d[i]+=b[i]; } else { d[257+i]=d[i]+a[i]; }"),
            ("nested", "if (a[i]>42) { d[i]+=b[i]; } else if (b[i]>8) { d[257+i]+=d[i]; } "
                       "else { d[i]=d[i]+a[i]; }"),
            ("reload", "if (a[i]>42) { d[i]+=b[i]; } else { d[257+i]=d[i]; } "
                       "if (b[i]>8) { d[257+i]+=d[i]; }"),
            ("offset", "if (a[i]>42) { d[i+1]+=b[i]; } else { d[257+i]+=d[i]; }"),
            ("prior", "if (a[i]>42) { d[i]+=b[i]; } else { d[257+i]+=d[i+1]; }"),
        ):
            for alias in (False, True):
                yield Case(f"branch_read_{mode}_{'overlap' if alias else 'apart'}_{t}", "guarded reads",
                           "for (u64 i=0; i<257; ++i) { " + operation + " } return 0;",
                           t, t, t, fixed=257, extent=(1, 2, 1), overlap=alias)
        for form in ("select", "blend", "readwrite"):
            choice = {"select": "d[i] = a[i] > 2 ? b[i] : 0;", "blend": "d[i] = a[i] > 2 ? b[i] : a[i];",
                      "readwrite": "if (a[i] > 2) d[i] += b[i];"}[form]
            yield Case(f"masked_overlap_{form}_{t}", "guarded reads", f"{LOOP} {choice} return 0;",
                       t, t, t, overlap=True)


@dataclass(frozen=True)
class Scenario:
    name: str
    key: int = 97
    hit: int = -1
    alias: int = 0
    distance: int = 0
    offset: bool = False
    predicate: str = "unconstrained"
    density: int = -1


def scenarios(case, expanded):
    """Exercise different paths in the very same compiled function."""
    yield Scenario("standard")
    if not expanded:
        return
    yield Scenario("offset", offset=True)
    if case.overlap:
        assert case.a == case.b == case.d
        for delta in (0, -1, 1, 16):
            yield Scenario(f"left{delta:+d}", alias=1, distance=delta)
        if case.family == "alias" and case.extent[1] > 1:
            # Distance is in elements. Probe both sides of a full
            # record boundary and the load-to-store forwarding window.
            fields = case.extent[1]
            for records in (1, 4, 8, 16, 32, 64):
                for delta in range(records * fields - 1, records * fields + 2):
                    if delta not in (0, 1, 16):
                        yield Scenario(f"left{delta:+d}", alias=1, distance=delta)
                    if delta != 1:
                        yield Scenario(f"right{delta:+d}", alias=2, distance=delta)
            for source, number in (("left", 1), ("right", 2)):
                yield Scenario(f"{source}{-fields:+d}", alias=number, distance=-fields)
        if case.name.startswith("scan_alias_"):
            # Dependences inside a register, just past a register and
            # across several registers exercise different carry paths.
            for delta in (2, 3, 4, 5, 7, 8, 9, 15, 17, 20, 24, 31, 32, 33, 48, 63, 64, 65):
                yield Scenario(f"left{delta:+d}", alias=1, distance=delta)
        yield Scenario("right+1", alias=2, distance=1)
    if case.inputs in ("equal", "search"):
        for i, where in enumerate(("first", "middle", "last")):
            yield Scenario(f"hit_{where}", hit=i)

    name = case.name.removesuffix("_" + case.a)
    if name.startswith("by_one_or_") or name in ("signed_step", "variable_step"):
        yield Scenario("step_one", key=0)
    if name == "variable_step":
        for step in range(2, 7):
            yield Scenario(f"step_{step}", key=step - 1)
    if name in ("shr_uniform", "shl_uniform", "rot_uniform"):
        yield Scenario("shift_zero", key=0)
        yield Scenario("shift_max", key=int(case.a[1:]) - 1)

    if case.inputs in ("min_number", "max_number"):
        yield Scenario("equal_values", predicate="float_ties", density=1)
        yield Scenario("occasional_ties", predicate="float_ties", density=6)
        yield Scenario("signed_zeros", predicate="float_zeros")
        yield Scenario("occasional_nan", predicate="quiet_nan", density=6)
        yield Scenario("frequent_nan", predicate="quiet_nan", density=4)
    if name == "running_max" and case.a in ("u32", "u64"):
        for i, kind in enumerate(("descending", "ascending", "alternating", "sparse")):
            yield Scenario(f"records_{kind}", predicate="new_maximum", density=i)
    predicate = None
    if name == "select":
        predicate = "below_zero" if case.a.startswith("f") else "below_key"
    if name == "range":
        predicate = "inside_interval"
    if name in ("partial_scan", "scan_or_reset"):
        predicate = "above_two"
    if name == "filter":
        predicate = "right_less"
    if name in ("masked", "masked_const", "masked_calc", "masked_partial"):
        predicate = "left_less"
    if predicate:
        patterns = ("never", "always", "alternating", "sparse", "random", "runs",
                    "rare", "quarter", "three_quarters", "dense", "clusters")
        for i, kind in enumerate(patterns):
            yield Scenario(f"branch_{kind}", predicate=predicate, density=i)
