/* Link the same unmodified caller against each target's object. */
#include <stdint.h>

extern int64_t rotate_three(int64_t, int64_t, int64_t, int64_t);
extern int64_t edge_order(int64_t, int64_t, int64_t);
extern int64_t edge_address(int64_t, int64_t, int64_t);
extern int64_t rooms(int64_t, int64_t);
extern int64_t sparse(int64_t);
extern int64_t closed_pair(int64_t);
extern int64_t closed_table(int64_t);
extern int64_t closed_sparse(int64_t);
extern int64_t guard_pair(int64_t);
extern int64_t shared_pair(int64_t);
extern int64_t dense(int64_t);
extern int64_t countdown(int64_t, int64_t);
extern int64_t reuse_slot(int64_t);
extern int64_t lent(int64_t, int64_t);
#if !defined __wasm__ && (defined __x86_64__ || defined __AARCH64EL__)
#define TAIL_CONVENTION
extern int64_t grows(int64_t, int64_t);
#endif

#ifdef __wasm__
extern int64_t at_zero(int64_t);
#endif
extern _Bool whole_0(int64_t, int64_t);
extern int8_t whole_1(int64_t, int64_t);
extern uint16_t whole_2(int64_t, int64_t);

int check_control(void) {
#ifdef __wasm__
    int64_t before = at_zero(0);
    if (at_zero(5) != before + 5 || at_zero(7) != before + 17 || at_zero(-12) != before + 12) return 13;
#endif
    const int64_t hi = INT64_MAX, lo = INT64_MIN;
    const int64_t keys[] = {hi, lo, 0, 1, -1, -128, 2147483648LL, -2147483648LL, 262145, lo+1};
    const int64_t near[] = {hi,hi-3,hi-1,hi-5,hi-4,hi-8};
    for (int i = 0; i < 4; i++) {
        int expect = i % 2 ? 37 : 12;
        if (closed_table(i) != expect) return 9;
        if (i < 2 && (closed_pair(i) != expect || guard_pair(i) != expect ||
                      shared_pair(i) != expect)) return 10;
    }
    if (closed_sparse(hi) != 12 || closed_sparse(7) != 37 || closed_sparse(lo+1) != 12) return 11;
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
    const int64_t expected[] = {17, 6, 34, 23, 15};
    for (int i = 0; i < 5; ++i) {
        if (edge_order(i, 17, 6) != (i ? 16 : -16)) return 8;
        if (edge_address(i, 17, 6) != expected[i]) return 9;
    }
    if (edge_order(1LL << 43, 17, 6) != 16 || edge_address(1LL << 42, 17, 6) != 15) return 10;
    /* Neither a Wasm nor an ordinary machine stack can hold this many calls. */
    if (countdown(1000000, 42) != 500000500042LL) return 7;
    for (int i = 0; i < 9; i++)
        if (lent(i, 42) != 1042 + i * (i + 1) / 2) return 11;
    if (lent(1000000, 42) != 500000501042LL) return 12;
    /* Said to be whole, a narrow result needs nothing done after the call. */
#ifdef DEEP
    const int64_t rounds = 10000001;
#else
    const int64_t rounds = 3;
#endif
    if (whole_0(rounds, 70001) != 1 || whole_1(rounds, 200) != -56 || whole_2(rounds, 70001) != 4465) return 15;
#ifdef TAIL_CONVENTION
    /* Each round adds itself and 1 to 12. */
    if (grows(1000000, 42) != 42 + 500000500000LL + 78000000LL + 42 + 1 + 78) return 14;
#endif
    return 0;
}

#ifndef __wasm__
int main(void) { return check_control(); }
#include "output-start.h"
#endif
