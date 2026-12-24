/* Independent peers for the target C ABI. For Wasm, link this entire file
   into the module and call check_abi from JavaScript. */
#include <stdint.h>
typedef int64_t word;
struct Big { word a, b, c; };
struct Pair { word a, b; };
typedef word (*Callback)(word);

__attribute__((noinline)) int8_t host_byte(int x) { return (int8_t)x; }
__attribute__((noinline)) struct Big host_big(word x) {
    return (struct Big){x + 10, x + 20, x + 30};
}
__attribute__((noinline)) word host_take(struct Big input) {
    word sum = input.a + input.b + input.c;
    *(volatile word *)&input.a = 999;
    return sum;
}
#ifndef STOGIR_EXTERNAL_VARARGS
#include "output-varargs.c"
#endif

extern word extended(int8_t, uint16_t);
extern int8_t inc_byte(int8_t);
extern char *advance(char *);
extern word widen_byte(word);
extern word hint_byte(word);
extern word hint_indirect(word);
extern uint16_t hint_u16(word);
extern word round_trip(word);
extern struct Big make_big(word);
extern word consume_big(struct Big);
extern word record_lent(word);
extern word lends_on(word, const word *);
extern word lends_onward(word, const word *);
extern word keeps_on(word, const word *);
extern word keeps_onward(word, const word *);
extern word keeps_inside(word, const word *);
extern word lends_hinted(word, const word *);
extern word keeps_hinted(word, const word *);
extern word lends_often(word, word);
#if defined(__x86_64__) || defined(__aarch64__)
#define DEEP 1000000
#else
#define DEEP 100
#endif
extern struct Pair make_c_pair(word, word);
extern word unpack(word);
extern word mixed_args(const word *, word);
extern word invoke(Callback, word);
extern Callback callback(void);
static word triple(word a) { return a * 3; }

#if !__STDC_HOSTED__
// A copy of a record may be a call of this, which no library gives here.
#ifndef __APPLE__  // Where a weak one is the loader's to bind.
__attribute__((weak))
#endif
void *memcpy(void *to, const void *from, __SIZE_TYPE__ n) {
    volatile char *t = to;
    for (const char *f = from; n > 0; n--) *t++ = *f++;
    return to;
}
#ifdef __hexagon__
// LLVM calls this instead for 32 bytes or more, in eights, of what is aligned to 8. A program
// for Hexagon has it from compiler-rt's builtins.
void *__hexagon_memcpy_likely_aligned_min32bytes_mult8bytes(void *to, const void *from, __SIZE_TYPE__ n) {
    return memcpy(to, from, n);
}
#endif
#endif

#if defined(__x86_64__) && defined(__LP64__) && !defined(_WIN32)
/* The records of whole-records! in output-abi.coil, given on by the CIR functions. */
#include <stdarg.h>
struct Mixed { word a; double b; };
struct Far { _Alignas(16) word a; word b; };
struct Lone { _Alignas(16) word a; };
#define FIVE word a, word b, word c, word d, word e
#define SUM5 (a + 3*b + 5*c + 7*d + 11*e)
#define PAIR(p) (13*p.a + 17*p.b)
#define EACH(F) \
  F(0, (FIVE, struct Pair p, word x, word y), SUM5 + PAIR(p) + 19*x + 23*y) \
  F(1, (FIVE, word x, word y, struct Far p, word z), SUM5 + PAIR(p) + 19*x + 23*y + 29*z) \
  F(2, (FIVE, word x, word y, struct Lone p, word z), SUM5 + 13*p.a + 19*x + 23*y + 29*z) \
  F(3, (word a, double b, double c, double d, double e, double f, double g, double h, double i, struct Mixed p, double x, word y), \
       a + 3*(word)b + 5*(word)c + 7*(word)d + 11*(word)e + 31*(word)f + 37*(word)g + 41*(word)h + 43*(word)i + 13*p.a + 17*(word)p.b + 19*(word)x + 23*y) \
  F(5, (FIVE, struct Far p, word x, struct Far q, word y), SUM5 + PAIR(p) + 19*x + 5*PAIR(q) + 23*y) \
  F(6, (FIVE, struct Pair p, word x, struct Pair q, word y), SUM5 + PAIR(p) + 19*x + 5*PAIR(q) + 23*y)
#define DEFINE(N, PARAMS, VALUE) __attribute__((noinline)) word host_records_##N PARAMS { return VALUE; } extern word records_##N PARAMS;
EACH(DEFINE)
extern word records_last(FIVE, struct Pair, word, struct Pair, word) __attribute__((weak)); /* not of LLVM before 23 */
__attribute__((noinline)) word host_records_4(word a, ...) {
    va_list v; va_start(v, a);
    word s = a;
    for (int i = 0; i < 4; i++) s = s * 3 + va_arg(v, word);
    struct Pair p = va_arg(v, struct Pair);
    s = s * 3 + PAIR(p) + va_arg(v, word);
    s = s * 3 + va_arg(v, word);
    struct Far q = va_arg(v, struct Far);
    s = s * 3 + PAIR(q) + va_arg(v, word);
    va_end(v);
    return s;
}
extern word records_4(FIVE, struct Pair, word, word, struct Far, word);
static int check_records(word n) {
    struct Pair p = {n + 6, n * 7}, q = {n - 8, n * 9}; struct Far f = {n + 10, n * 11}, g = {n - 12, n * 13};
    struct Lone l = {n * 14}; struct Mixed m = {n + 15, n * 16};
#define SAME(N, ...) if (records_##N(__VA_ARGS__) != host_records_##N(__VA_ARGS__)) return 1 + N;
    SAME(0, n, 2, n*3, 4, n*5, p, n*8, n*9)
    SAME(1, n, 2, n*3, 4, n*5, n*6, n*7, f, n*9)
    SAME(2, n, 2, n*3, 4, n*5, n*6, n*7, l, n*9)
    SAME(3, n, 2, n*3, 4, n*5, n*6, n*7, n*8, n*12, m, n*9, n*10)
    if (records_4(n, 2, n*3, 4, n*5, p, n*8, n*9, f, n*10) != host_records_4(n, (word)2, n*3, (word)4, n*5, p, n*8, n*9, f, n*10)) return 5;
    SAME(5, n, 2, n*3, 4, n*5, f, n*8, g, n*9)
    SAME(6, n, 2, n*3, 4, n*5, p, n*8, q, n*9)
    if (records_last && records_last(n, 2, n*3, 4, n*5, p, n*8, q, n*9) != host_records_6(n*5, 2, n*3, 4, n, q, n*9, p, n*8)) return 8;
    return 0;
}
#else
static int check_records(word n) { return 0; }
#endif

int check_abi(void) {
    for (word n = -3; n <= 3; n++) {
        int wrong = check_records(n);
        if (wrong) return 15 + wrong;
    }
    for (word n = -3; n <= 3; n++) {
        word sum = n;
        for (int i = 0; i < 8; i++) sum = sum * 3 + n * (i + 5);
        if (record_lent(n) != sum) return 15;
        word given = n * 7 + 1, last = given;
        for (word i = n & 15; i > 0; i--) last = last * 3 + i;
        if (lends_on(n & 15, &given) != last || given != n * 7 + 1) return 40;
        if (lends_onward(n & 15, &given) != last || given != n * 7 + 1) return 41;
        if (keeps_on(n & 15, &given) != last || given != n * 7 + 1) return 43;
        if (keeps_onward(n & 15, &given) != last || given != n * 7 + 1) return 44;
        if (keeps_inside(n & 15, &given) != last || given != n * 7 + 1) return 45;
        if (lends_hinted(n & 15, &given) != last || given != n * 7 + 1) return 46;
        if (keeps_hinted(n & 15, &given) != last || given != n * 7 + 1) return 47;
        if (lends_often(DEEP, n) != n + (word)DEEP * (DEEP + 1) / 2) return 42;
    }
    for (word x = -2048; x <= 2048; x++) {
        if (extended(x, x * 7) != (word)(int8_t)x - (uint16_t)(x * 7)) return 1;
        if (advance((char *)&x) != (char *)&x + 3) return 2;
        if (widen_byte(x) != (int8_t)x + 1) return 3;
        if (hint_byte(x) != (int8_t)x) return 12;
        if (hint_indirect(x) != (int8_t)x) return 13;
        if (hint_u16(x) != (uint16_t)(int8_t)x) return 14;
        if (round_trip(x) != x * 4 + 70) return 4;
        struct Big b = make_big(x);
        if (b.a != x + 1 || b.b != x + 2 || b.c != x + 3) return 5;
        if (consume_big(b) != x * 3 + 6 || b.a != x + 1) return 6;
        struct Pair pair = make_c_pair(x, 37);
        if (pair.a != x + 37 || pair.b != x - 37) return 7;
        if (unpack(x) != 2 * x) return 8;
        if (mixed_args(&x, x) != 2 * x + 6) return 9;
        if (invoke(triple, x) != 3 * x + 7) return 10;
        if (invoke(callback(), x) != x + 8 || callback()(x) != x + 1) return 11;
        if (inc_byte(x) != (int8_t)(x + 1)) return 12;
    }
    return 0;
}

#if !defined(__wasm__)
int main(void) { return check_abi(); }
#endif
#include "output-start.h"
