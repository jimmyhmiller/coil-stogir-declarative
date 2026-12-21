/* The CIR function receives a word address even on 32-bit targets. */
#include <stdint.h>

typedef uint64_t field(uint64_t, uint64_t);
extern field packed3, packed5, packed6, packed7;

static int check(field *op, uint64_t x, unsigned n, uint64_t mask, uint64_t sign) {
    _Alignas(8) unsigned char p[16];
    const unsigned char *src = (const unsigned char *)&x;
#if __BYTE_ORDER__ == __ORDER_BIG_ENDIAN__
    src += sizeof(x) - n;
#endif
    p[0] = 0x55;
    p[n+1] = 0xaa;
    uint64_t actual = op((uint64_t)(uintptr_t)p, x);
    if (actual != (((x & mask) ^ sign) - sign)) return 1;
    if (p[0] != 0x55 || p[n+1] != 0xaa) return 2;
    for (unsigned i = 0; i < n; ++i)
        if (p[i+1] != src[i]) return 3;
    return 0;
}

int main(void) {
    uint64_t x = 7;
    for (int i = 0; i < 1024; ++i) {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        if (check(packed3, x, 3, 0xffffff, 0)) return 3;
        if (check(packed5, x, 5, 0xffffffffffULL, 1ULL << 39)) return 5;
        if (check(packed6, x, 6, 0xffffffffffffULL, 0)) return 6;
        if (check(packed7, x, 7, 0xffffffffffffffULL, 1ULL << 55)) return 7;
    }
    return 0;
}

#include "output-start.h"
