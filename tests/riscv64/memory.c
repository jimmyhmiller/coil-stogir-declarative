/* What a C library has for memory, for programs with no library. */
#include <stddef.h>
#include <stdint.h>
void *memcpy(void *to, const void *from, size_t n) {
    char *p = to;
    const char *q = from;
    while (n--) *p++ = *q++;
    return to;
}

void *memmove(void *to, const void *from, size_t n) {
    if ((uintptr_t)to <= (uintptr_t)from) return memcpy(to, from, n);
    while (n--) ((char *)to)[n] = ((const char *)from)[n];
    return to;
}

void *memset(void *to, int byte, size_t n) {
    char *p = to;
    while (n--) *p++ = byte;
    return to;
}

int memcmp(const void *x, const void *y, size_t n) {
    const unsigned char *p = x, *q = y;
    for (; n; n--, p++, q++)
        if (*p != *q) return *p - *q;
    return 0;
}
