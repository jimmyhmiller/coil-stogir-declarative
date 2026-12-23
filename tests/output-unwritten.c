/* tests/cir-text/unwritten.cir against the same functions in C. */
#include <stdint.h>
extern int64_t field(int64_t, const int64_t *), copied(int64_t, const int64_t *), tagged(int64_t, const int64_t *),
    parts(int64_t, const int64_t *), search(int64_t, const int64_t *), early(int64_t, const int64_t *),
    never(int64_t, const int64_t *);

int main(void) {
    static int64_t table[32];
    static const int64_t given[] = {0, 1, 2, 5, 7, 31, 32, 0x4142, 1234567, -1, INT64_MIN};
    for (int i = 0; i < 32; i++) table[i] = i * 100;
    for (unsigned i = 0; i < sizeof given / sizeof *given; i++) {
        int64_t x = given[i], f = x & 31, a = (uint8_t)x, b = (uint32_t)x, h = (uint16_t)x;
        if (field(x, table) != (f ? 1000 / f + table[f] : 1000)) return 1;
        if (copied(x, table) != (a == 7 ? b : a + b)) return 2;
        if (tagged(x, table) != (x == 5 ? 55 : x & 1 ? x : 0)) return 3;
        if (parts(x, table) != (h | h << 16) / (h | 1)) return 4;
        if (search(x, table) != (!(x & 255) ? 0 : !(x >> 8 & 255) ? 1 : 2)) return 5;
        if (early(x, table) != (x & 1 ? (int64_t)(1000 / (uint64_t)x) + 1000 / x : 77)) return 6;
        if (never(x, table) != x) return 7;
    }
    return 0;
}
