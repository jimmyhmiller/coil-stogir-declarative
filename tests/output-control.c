/* Link the same unmodified caller against each target's object. */
#include <stdint.h>

extern int64_t rotate_three(int64_t, int64_t, int64_t, int64_t);
extern int64_t rooms(int64_t, int64_t);
extern int64_t sparse(int64_t);
extern int64_t dense(int64_t);
extern int64_t countdown(int64_t, int64_t);
extern int64_t reuse_slot(int64_t);

int check_control(void) {
    const int64_t hi = INT64_MAX, lo = INT64_MIN;
    const int64_t keys[] = {hi, lo, 0, 1, -1, -128, 2147483648LL, -2147483648LL, 262145, lo+1};
    const int64_t near[] = {hi,hi-3,hi-1,hi-5,hi-4,hi-8};
    for (int i = 0; i < 10; i++) {
        if (sparse(keys[i]) != (i % 2 ? 37 : 12)) return 1;
    }
    for (int i = 0; i < 6; i++) {
        if (dense(near[i]) != (i % 2 ? 37 : 12)) return 2;
        if (dense(near[i] - (1LL<<32)) != 93) return 3;
    }
    if (dense(lo) != 93 || dense(hi-2) != 93 || sparse(129) != 93) return 4;
    for (int i = 0; i <= 2048; i++) {
        if (rotate_three(i % 59, 31, 32, 33) != 31 + (i%59)%3) return 5;
        if (rooms(i + 16, i) != 4*i + 16) return 6;
        if (reuse_slot(i) != i*2 + 23) return 8;
    }
    /* Neither a Wasm nor an ordinary machine stack can hold this many calls. */
    if (countdown(1000000, 42) != 500000500042LL) return 7;
    return 0;
}

#ifndef __wasm__
int main(void) { return check_control(); }
#include "output-start.h"
#endif
