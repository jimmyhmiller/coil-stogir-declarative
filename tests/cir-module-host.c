/* What the object of cir-module.c and of the crate's module test is linked with. */
#include <stdint.h>
char host_bytes[16] = {[9] = 'q'};
int64_t entry(void), helper(void), elsewhere(void), through_table(void), second_name(void), weak_one(void);
extern int64_t table[2];
int64_t host_less(int64_t x) { return x - 24; }
/* Ours is the one that counts, wherever it was put. */
int64_t weak_one(void) { return 7; }
int main(void) {
    return !(entry() == 42 && helper() == 66 && through_table() == 'y' && second_name() == 66 && weak_one() == 7 &&
             elsewhere() == 'q' && ((int64_t (*)(void))table[0])() == 66);
}
