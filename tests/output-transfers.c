/* No sysroot or libc. Exercise both CIR operations taking raw words and
 * the weak C definitions taking the target's own pointer and size_t. */
#include <stddef.h>
#include <stdint.h>

extern void copy(uint64_t, uint64_t, uint64_t);
extern void move(uint64_t, uint64_t, uint64_t);
extern void fill(uint64_t, uint64_t, uint64_t);
extern void *memcpy(void *, const void *, size_t);
extern void *memmove(void *, const void *, size_t);
extern void *memset(void *, int, size_t);
extern int memcmp(const void *, const void *, size_t);

int main(void) {
    unsigned char src[521], dst[521];
    uintptr_t d = (uintptr_t)dst, s = (uintptr_t)src;
    for (size_t i = 0; i < sizeof src; ++i) src[i] = (unsigned char)(i * 29 + 193);
    for (size_t n = 0; n <= 512; ++n) {
        if (memset(dst, 0x153, sizeof dst) != dst) return 1;
        copy(d + 1, s, n);
        if (dst[0] != 83 || dst[n+1] != 83 || memcmp(dst+1, src, n)) return 2;
        move(d + 3, d + 1, n);
        if (memcmp(dst+3, src, n) || dst[n+3] != 83) return 3;
        if (memmove(dst, dst+3, n) != dst || memcmp(dst, src, n)) return 4;
        fill(d + 1, 0x1fe, n);
        for (size_t i = 0; i < n; ++i)
            if (dst[i+1] != 254) return 5;
        if (memcpy(dst, src, n) != dst) return 6;
        for (size_t i = 0; i < n; ++i)
            if (dst[i] != src[i]) return 7;
        if (n) {
            dst[n-1] ^= 128;
            int result = memcmp(dst, src, n);
            if (!result || (result < 0) != (dst[n-1] < src[n-1])) return 8;
        }
    }
    return 0;
}

#include "output-start.h"
