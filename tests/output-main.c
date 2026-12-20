/* A caller compiled independently from the CIR producer. */
#include <stdint.h>
#if __STDC_HOSTED__
#include <assert.h>
#include <stdio.h>
#else
#define assert(test) do { if (!(test)) return __LINE__; } while (0)
#endif

extern int64_t sum(int64_t, int64_t);
extern int64_t sum_alias(int64_t, int64_t);
extern int64_t triangle(int64_t);
extern int64_t update(int32_t *, int64_t);
struct references {
    const char *text;
    int64_t (*callback)(int64_t, int64_t);
};
extern struct references refs;
extern const struct references fixed_refs;

int main(void) {
    assert((uintptr_t)refs.text % 32 == 3);
    assert(refs.text[0] == 'd' && refs.text[2] == 'f');
    assert(refs.callback == sum);
    assert((uintptr_t)&fixed_refs % 64 == 0);
    assert(fixed_refs.text + 2 == refs.text && fixed_refs.callback == sum);
    refs.text = fixed_refs.text;
    assert(*refs.text == 'b');
    for (int64_t x = -1024; x <= 4096; x++) {
        int32_t cell = (int32_t)(2*x - 301);
        int64_t want = 3 * (x + cell);
        assert(sum(cell, x) == want);
        assert(sum_alias(x, cell) == want);
        assert(refs.callback(x, cell) == want);
        assert(update(&cell, x) == want && cell == want);
        assert(triangle(x) == (x > 0 ? x * (x + 1) / 2 : 0));
    }
#if __STDC_HOSTED__
    puts("5121 inputs passed");
#endif
    return 0;
}

#include "output-start.h"
