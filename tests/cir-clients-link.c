#include <assert.h>
#include <stdint.h>

int64_t max_signed(int64_t, int64_t);
int64_t sum_to(int64_t);
int64_t choose(int64_t);
int64_t subwords(int64_t, int64_t);
int64_t swap_byte(int8_t *, int64_t);
int64_t access_facts(uint32_t *, int64_t);
int64_t bump(int64_t x) { return x + 1; }

int main(void) {
    const int64_t xs[] = {INT64_MIN, -42, -1, 0, 1, 42, INT64_MAX};
    for (int i = 0; i < 7; ++i) {
        for (int j = 0; j < 7; ++j) {
            int64_t a = xs[i], b = xs[j];
            assert(max_signed(a, b) == (a > b ? a : b));
            uint8_t sum = (uint8_t)a + (uint8_t)b;
            assert(subwords(a, b) == ((sum & 1) ? (uint16_t)(int8_t)sum : 2));
        }
    }
    for (int64_t i = -10; i < 100; ++i) {
        assert(sum_to(i) == (i < 0 ? 0 : i * (i + 1) / 2));
        assert(choose(i) == (i == -1 ? 2 : i == 0 ? 43 : i + 1));
    }
    uint32_t slot = 0;
    assert(access_facts(&slot, -1) == UINT32_MAX && slot == UINT32_MAX);
    int8_t bytes[] = {7, -111, 9};
    assert(swap_byte(bytes, 19) == -111);
    assert(bytes[0] == 7 && bytes[1] == 19 && bytes[2] == 9);
}
