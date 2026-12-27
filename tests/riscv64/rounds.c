/* The loops of tests/endings.coil, `rounds`: come to with the counter known they go round once,
   and until the tenth round if the next count is not 0; come to with it read, not at all. */
#include <stdint.h>

int64_t rounds0(int64_t *, int64_t), rounds1(int64_t *, int64_t), rounds2(int64_t *, int64_t),
        rounds3(int64_t *, int64_t), rounds4(int64_t *, int64_t), rounds5(int64_t *, int64_t);

int main(void) {
    int64_t (*const loops[])(int64_t *, int64_t) = {rounds0, rounds1, rounds2, rounds3, rounds4, rounds5};
    for (int which = 0; which < 6; which++) {
        for (int known = 0; known < 2; known++) {
            for (int next = 0; next < 2; next++) {
                int64_t words[8] = {[5] = next};
                if (loops[which](words, known) != (!known ? 0 : next ? -1 : 1)) return 1 + which * 4 + known * 2 + next;
            }
        }
    }
    return 0;
}
#include "output-start.h"
