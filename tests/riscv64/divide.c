// Division of 128-bit numbers, which the compiler calls the runtime library for, and
// never by zero, which each library does something else of.
typedef unsigned __int128 U;
typedef __int128 I;
static U divide(U a, U b, U *rest) {
    if (b == 0) __builtin_trap();
    U q = 0, m = 0;
    for (int i = 127; i >= 0; i--) {
        int over = m >> 127;
        m = m << 1 | (a >> i & 1);
        if (over || m >= b) {
            m -= b;
            q |= (U)1 << i;
        }
    }
    *rest = m;
    return q;
}
static U size(I a) { return a < 0 ? -(U)a : (U)a; }
U __udivti3(U a, U b) { U r; return divide(a, b, &r); }
U __umodti3(U a, U b) { U r; divide(a, b, &r); return r; }
I __divti3(I a, I b) { U r, q = divide(size(a), size(b), &r); return (a < 0) != (b < 0) ? -q : q; }
I __modti3(I a, I b) { U r; divide(size(a), size(b), &r); return a < 0 ? -r : r; }
