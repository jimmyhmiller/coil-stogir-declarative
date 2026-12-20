#include <stddef.h>
#include <stdint.h>
#if __STDC_HOSTED__
#include <assert.h>
#else
#define assert(test) do { if (!(test)) return __LINE__; } while (0)
#endif

extern int64_t dispatch(int64_t a, int64_t b);
extern int64_t helper(int64_t x);

static int64_t expected(int64_t x) {
    return (uint8_t)((uint64_t)x + 7);
}

int main(void) {
    static const int64_t values[] = {INT64_MIN, -257, -255, -1, 0, 1, 248, 249, 255, 256, INT64_MAX};
    size_t n = sizeof values / sizeof *values;
    for (size_t i = 0; i < n; ++i) {
        int64_t a = values[i];
        assert(helper(a) == expected(a));
        for (size_t j = 0; j < n; ++j) {
            int64_t b = values[j];
            assert(dispatch(a, b) == expected(a > b ? a : b));
        }
    }
    return 0;
}

#include "output-start.h"
