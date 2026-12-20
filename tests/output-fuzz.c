/* Helpers with the same C ABI and bit operations as tests.cir-fuzz. */
#include <stdint.h>
typedef uint64_t Word;

Word helper1(Word a) { return a*7 + 3; }
Word helper3(Word a, Word b, Word c) { return (a - b*5) ^ (c >> 3); }
Word helper12(Word a, Word b, Word c, Word d, Word e, Word f, Word g, Word h,
              Word i, Word j, Word k, Word l) {
    return (a + d*3 + h*5) ^ (i*7 + j*11 + k*13 - l);
}
