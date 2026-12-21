/* Two independent C ABIs with 16-bit pointers. QEMU observes one
   byte through the ATmega328P UART. MSPDebug stops at finished. */
#include <stdint.h>
#include <stddef.h>

typedef int64_t Word;
typedef Word (*Callback)(Word);
struct Reference { const char *bytes; Word (*run)(Word, Word); };
_Static_assert(sizeof(void *) == 2 && sizeof(Callback) == 2, "pointer model");
extern struct Reference refs;
extern const struct Reference fixed_refs;
extern Word sum(Word, Word), sum_alias(Word, Word);
extern Word dispatch(Word, Word), helper(Word);
extern Word triangle(Word), update(int32_t *, Word);
extern Word extended(int8_t, uint16_t), widen_byte(Word);
extern Word hint_byte(Word), hint_indirect(Word);
extern uint16_t hint_u16(Word);
extern char *advance(char *);
extern Word invoke(Callback, Word);
extern Callback callback(void);
extern void *memcpy(void *, const void *, size_t);
extern void *memmove(void *, const void *, size_t);
extern void *memset(void *, int, size_t);
extern int memcmp(const void *, const void *, size_t);

int8_t host_byte(int32_t x) { return (int8_t)x; }
static Word subtract(Word x) { return x - 6; }

static uint8_t run(void) {
    if (*refs.bytes != 'd' || *fixed_refs.bytes != 'b') return 1;
    if (refs.run != sum || fixed_refs.run != sum) return 2;
    if (advance((char *)&refs) != (char *)&refs + 3) return 3;
    for (int16_t i = -37; i <= 143; i++) {
        Word x = i, expect = 3 * (x - 19);
        int32_t cell = -19;
        if (sum(x, -19) != expect || sum_alias(-19, x) != expect) return 4;
        if (refs.run(-19, x) != expect || fixed_refs.run(x, -19) != expect) return 5;
        if (update(&cell, x) != expect) return 6;
        if (cell != expect) return 7;
        if (triangle(x) != (x > 0 ? x * (x + 1) / 2 : 0)) return 8;
        if (extended(i, (uint16_t)i) != (Word)(int8_t)i - (uint16_t)i) return 9;
        if (widen_byte(x) != (int8_t)i + 1) return 10;
        if (hint_byte(x) != (int8_t)i || hint_indirect(x) != (int8_t)i) return 11;
        if (hint_u16(x) != (uint16_t)(int8_t)i) return 12;
        if (invoke(subtract, x) != x + 1) return 13;
        if (callback()(x) != x + 1 || invoke(callback(), x) != x + 8) return 14;
    }
    uint8_t bytes[12];
    if (memset(bytes, 0x1fe, sizeof bytes) != bytes) return 15;
    if (memcpy(bytes + 1, refs.bytes, 3) != bytes + 1) return 16;
    if (memmove(bytes + 2, bytes + 1, 9) != bytes + 2) return 17;
    if (memcmp(bytes + 2, refs.bytes, 3) || memcmp(bytes, bytes + 2, 3) <= 0) return 18;
    if (memmove(bytes, bytes + 2, 8) != bytes || bytes[3] != 0xfe) return 19;
    if (memcmp(bytes, refs.bytes, 3) || memcmp(bytes + 2, bytes + 3, 1) >= 0) return 20;
    /* Text, C and Rust clients all define the same signed maximum with
       two edges to one block, followed by an 8-bit wrapping addition. */
    for (unsigned i = 0; i < 256; ++i) {
        Word lo = -0x7fffffffffffff00LL + i, hi = 0x7fffffffffffffffLL - i;
        Word a = (uint8_t)(i + 7), b = (uint8_t)(6 - i);
        if (helper(lo) != a || helper(hi) != b) return 21;
        if (dispatch(lo, hi) != b || dispatch(hi, lo) != b) return 22;
        if (dispatch(lo, lo) != a || dispatch(hi, hi) != b) return 23;
        if (dispatch(lo, lo + 1) != (uint8_t)(i + 8) || dispatch(hi, hi - 1) != b) return 24;
    }
    return 0;
}

#if defined(__AVR__)
int main(void) {
    uint8_t value = 'A' + run();
    *(volatile uint8_t *)0xc1 = 8;
    *(volatile uint8_t *)0xc6 = value;
    for (;;) {}
}
#elif defined(__MSP430__)
volatile uint16_t verdict;
__attribute__((noinline,noreturn)) void finished(void) {
    for (;;) __asm__ volatile("nop");
}
int main(void) {
    extern uint8_t __data_start[], __romdatastart[], _edata[];
    uint16_t size = (uintptr_t)_edata - (uintptr_t)__data_start;
    for (uint16_t i = 0; i < size; ++i)
        ((volatile uint8_t *)__data_start)[i] = __romdatastart[i];
    verdict = 0x5100u + run();
    finished();
}
#else
#error Test needs an AVR or MSP430
#endif
