#include <assert.h>
#include <stdint.h>
#include <sys/mman.h>
#include <unistd.h>

int64_t max_signed(int64_t, int64_t);
int64_t sum_to(int64_t);
int64_t choose(int64_t);
int64_t subwords(int64_t, int64_t);
int64_t swap_byte(int8_t *, int64_t);
int64_t swap_packed(uint8_t *, int64_t);
int64_t access_facts(uint32_t *, int64_t);
int64_t bump_by_hand(int64_t);
int64_t bump(int64_t x) { return x + 1; }

/* Sentinels detect overwrites. The guard also detects a widened load. */
static void packed_at_page_end(void) {
    long page = sysconf(_SC_PAGESIZE);
    assert(page > 0);
    uint8_t *mem = mmap(NULL, 2 * page, PROT_READ | PROT_WRITE,
                        MAP_PRIVATE | MAP_ANON, -1, 0);
    assert(mem != MAP_FAILED);
    assert(mprotect(mem + page, page, PROT_NONE) == 0);
    uint8_t *p = mem + page - 4;
    p[0] = 42;
    assert(swap_packed(p, 0x800001) == 0);
    assert(swap_packed(p, 0x123456789) == -8388607);
    assert(p[0] == 42 && p[1] == 0x89 && p[2] == 0x67 && p[3] == 0x45);
    assert(munmap(mem, 2 * page) == 0);
}

int main(void) {
    packed_at_page_end();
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
        assert(bump_by_hand(i) == (i ? i + 1 : -7));
        assert(sum_to(i) == (i < 0 ? 0 : i * (i + 1) / 2));
        assert(choose(i) == (i == -1 ? 2 : i == 0 ? 43 : i + 1));
    }
    uint32_t slot = 0;
    assert(access_facts(&slot, -1) == UINT32_MAX && slot == UINT32_MAX);
    int8_t bytes[] = {7, -111, 9};
    assert(swap_byte(bytes, 19) == -111);
    assert(bytes[0] == 7 && bytes[1] == 19 && bytes[2] == 9);
    uint8_t field[] = {0x77, 1, 0, 0x80, 0x99};
    assert(swap_packed(field, 0x123456789) == -8388607);
    assert(field[0] == 0x77 && field[4] == 0x99);
    assert(field[1] == 0x89 && field[2] == 0x67 && field[3] == 0x45);
}
