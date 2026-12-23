/* What every function of operations.py gives, for values from a list. With HOST, print a sum
   for each function and first argument; without, compare them with those, in want.h, and
   write the names of the functions that differ to the serial port. */
#include <stdint.h>
typedef uint64_t W;
#define X(name, gives) extern W name(W, W, W);
#include "operations.h"
#undef X
static const struct { W (*f)(W, W, W); char gives; } functions[] = {
#define X(name, gives) {name, gives},
#include "operations.h"
#undef X
};
static const W v[] = {
    0, 1, 2, 3, 7, 31, 32, 63, 64, 65, 127, 128, 255, 256, 32767, 32768, 65535, 65536, 100000, -3, -128, -32768,
    0x7fffffff, 0x80000000, 0xffffffff, 0x100000000, 0x7fffffffffffffff, 0x8000000000000000, 0xffffffffffffffff,
    0xfffffffffffffffe, 0xffffffff80000000, 0xffffffff7fffffff, 0x123456789abcdef0, 0xfedcba9876543210,
    /* As doubles: 1, -1, 0.5, 1.5, 2.5, -2.5, infinities, NaNs, */
    0x3ff0000000000000, 0xbff0000000000000, 0x3fe0000000000000, 0x3ff8000000000000, 0x4004000000000000,
    0xc004000000000000, 0x7ff0000000000000, 0xfff0000000000000, 0x7ff8000000000000, 0xfff8000000000001,
    /* the ends of the integers, the least and the greatest single, and either side of a half. */
    0x41e0000000000000, 0xc1e0000000200000, 0x43e0000000000000, 0x43f0000000000000, 0x4330000000000001,
    0x36a0000000000000, 0x47efffffe0000000, 0x3fdfffffffffffff, 0xbfdfffffffffffff, 0x40091eb851eb851f,
    0x41effffffff00000, 0xbfb999999999999a,
};
enum { VALUES = sizeof v / sizeof *v, COUNT = sizeof functions / sizeof *functions };

static W one(int i, W a, W b, W c) {
    W r = functions[i].f(a, b, c);
    if (functions[i].gives == 'd' && (r & ~(1ull << 63)) > 0x7ff0000000000000) r = 0x7ff8000000000000;
    if (functions[i].gives == 's') {
        r &= 0xffffffff;
        if ((r & 0x7fffffff) > 0x7f800000) r = 0x7fc00000;
    }
    return r;
}

static W sum(int i, int a) {
    W h = 1469598103934665603ull;
    for (int b = 0; b < VALUES; b++)
        for (int c = 0; c < 2; c++) h = (h ^ one(i, v[a], v[b], v[(a * 7 + b * 3 + c * 11 + 5) % VALUES])) * 1099511628211ull;
    return h;
}

#ifdef HOST
#include <stdio.h>
int main(void) {
    for (int i = 0; i < COUNT; i++)
        for (int a = 0; a < VALUES; a++) printf("%lluu,\n", (unsigned long long)sum(i, a));
    return 0;
}
#else
static const W want[] = {
#include "want.h"
};
_Static_assert(sizeof want / sizeof *want == COUNT * VALUES, "a sum for every function and first argument");
static const char *const names[] = {
#define X(name, gives) #name,
#include "operations.h"
#undef X
};
int main(void) {
    int bad = 0;
    for (int i = 0; i < COUNT; i++)
        for (int a = 0; a < VALUES; a++)
            if (sum(i, a) != want[i * VALUES + a]) {
                bad = 1;
                for (const char *s = names[i]; *s; s++) *(volatile char *)0x10000000 = *s;
                *(volatile char *)0x10000000 = '\n';
                break;
            }
    return bad;
}

typedef unsigned __int128 U;
typedef __int128 I;
static U divide(U a, U b, U *rest) {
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
#include "output-start.h"
#endif
