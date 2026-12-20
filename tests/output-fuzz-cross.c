/* Execute the same binary oracle as output-fuzz.py without a target CRT.
   The driver supplies seeds.h, one SEED(number) per generated function.
   Return the one-based index of a mismatch in a batch of at most 250. */
#include <stddef.h>
#include "output-fuzz.c"

void *memset(void *dst, int byte, size_t n) {
    unsigned char *p = dst;
    for (size_t i = 0; i < n; i++) p[i] = byte;
    return dst;
}

void *memcpy(void *dst, const void *src, size_t n) {
    unsigned char *p = dst;
    const unsigned char *q = src;
    for (size_t i = 0; i < n; i++) p[i] = q[i];
    return dst;
}

void *memmove(void *dst, const void *src, size_t n) {
    unsigned char *p = dst;
    const unsigned char *q = src;
    if ((uintptr_t)dst <= (uintptr_t)src) return memcpy(dst, src, n);
    while (n) { --n; p[n] = q[n]; }
    return dst;
}

typedef Word Test(Word, Word, Word, Word, void *, Word, Word, Word, Word, Word);
#define SEED(i) extern Test seed##i;
#include "seeds.h"
#undef SEED
#define SEED(i) seed##i,
static Test *const functions[] = {
#include "seeds.h"
};

struct record {
    Word args[10], result;
    unsigned char image[512];
};
_Static_assert(sizeof(struct record) == 600, "unexpected target record layout");
static const unsigned char rows[] = {
#embed "fuzz.o.expected"
};
_Static_assert(sizeof(rows) == 3 * sizeof(struct record) * (sizeof(functions)/sizeof(functions[0])),
               "incomplete interpreter oracle");

int main(void) {
    _Alignas(16) unsigned char bytes[512];
    for (size_t i = 0; i < sizeof(functions) / sizeof(functions[0]); i++) {
        for (size_t j = 0; j < 3; j++) {
            struct record r;
            memcpy(&r, rows + sizeof r * (3*i+j), sizeof r);
            const Word *a = r.args;
            for (int k = 0; k < 512; k++) bytes[k] = k * 37 + j * 11;
            Word value = functions[i](a[0], a[1], a[2], a[3], bytes, a[5], a[6], a[7], a[8], a[9]);
            if (value != r.result) return (int)i+1;
            for (int k = 0; k < 512; k++)
                if (bytes[k] != r.image[k]) return (int)i+1;
        }
    }
    return 0;
}
#include "output-start.h"
