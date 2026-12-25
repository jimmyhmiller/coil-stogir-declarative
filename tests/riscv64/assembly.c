/* Calls each function that tests/inline-asm.coil has written, with what assembly in it is given,
   and looks at what it left: what is wanted of it, and every other value that was live across it. */
#include <stdint.h>
typedef uint64_t W;
#define X(name, given, want, what, ...) extern void name(W *);
#include "cases.h"
#undef X
#define X(name, given, want, what, ...) static const W words_##name[] = {__VA_ARGS__};
#include "cases.h"
#undef X
static const struct { void (*f)(W *); const W *words; int given, want; const char *what; } cases[] = {
#define X(name, given, want, what, ...) {name, words_##name, given, want, what},
#include "cases.h"
#undef X
};
enum { COUNT = sizeof cases / sizeof *cases, OUT = 64, KEPT = 128, INTS = 20, REALS = 20 };
static _Alignas(16) W memory[512];

static void say(const char *s) { while (*s) *(volatile char *)0x10000000 = *s++; }

int main(void) {
    int bad = 0;
    for (int i = 0; i < COUNT; i++) {
        int wrong = 0;
        for (int k = 0; k < 512; k++) memory[k] = 0;
        for (int k = 0; k < cases[i].given; k++) memory[k] = cases[i].words[k];
        for (int k = 0; k < INTS + REALS; k++) memory[KEPT + k] = 0x3ff0123400000000 + k;
        cases[i].f(memory);
        for (int k = 0; k < cases[i].want; k++) wrong |= memory[OUT + k] != cases[i].words[cases[i].given + k];
        for (int k = 0; k < INTS + REALS; k++)
            wrong |= memory[KEPT + k] != ((0x3ff0123400000000 + k) ^ (k < INTS ? ~0ull : 1ull << 63));
        if (wrong) { say(cases[i].what); say(" gives something else\n"); bad = 1; }
    }
    return bad;
}

#include "output-start.h"
