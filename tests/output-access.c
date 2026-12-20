#include <stdint.h>
#include <assert.h>
extern uint64_t write_and_read(uint64_t, uint64_t, uint64_t);
extern uint64_t write_other_domain(uint64_t, uint64_t, uint64_t);
int main(void) {
    uint64_t state = UINT64_C(0x412554bbfde51);
    for (int i = 0; i < 65536; i++) {
        uint64_t p = UINT64_MAX, q = 0;
        uint16_t w = state + 1;
        assert(write_and_read((uintptr_t)&p, (uintptr_t)&q, state) == w);
        assert(q == state && p == (UINT64_C(0xffffffffffff0000) | w));
        assert(write_other_domain((uintptr_t)&p, (uintptr_t)&p, state) == (uint16_t)state);
        assert(write_other_domain((uintptr_t)&p, (uintptr_t)&q, state) == 7);
        state = state * UINT64_C(6364136223846793005) + UINT64_C(1442695040888963407);
    }
}
