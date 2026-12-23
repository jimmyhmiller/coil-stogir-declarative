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
#endif

int check_abi(void) {
    for (word n = -3; n <= 3; n++) {
        word sum = n;
        for (int i = 0; i < 8; i++) sum = sum * 3 + n * (i + 5);
        if (record_lent(n) != sum) return 15;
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
