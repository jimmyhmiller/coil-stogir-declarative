/* A caller compiled independently from the CIR producer. */
#include <stdint.h>
#if __STDC_HOSTED__
#include <assert.h>
#include <stdio.h>
#else
#define assert(test) do { if (!(test)) return __LINE__; } while (0)
#endif

extern int64_t sum(int64_t, int64_t);
extern int64_t sum_alias(int64_t, int64_t);
extern int64_t triangle(int64_t);
extern int64_t update(int32_t *, int64_t);
extern struct {
    const char *text;
    int64_t (*callback)(int64_t, int64_t);
} refs;

int main(void) {
    assert((uintptr_t)refs.text % 32 == 3);
    assert(refs.text[0] == 'd' && refs.text[2] == 'f');
    assert(refs.callback == sum);
    for (int64_t x = -1024; x <= 4096; x++) {
        int32_t cell = (int32_t)(2*x - 301);
        int64_t want = 3 * (x + cell);
        assert(sum(cell, x) == want);
        assert(sum_alias(x, cell) == want);
        assert(refs.callback(x, cell) == want);
        assert(update(&cell, x) == want && cell == want);
        assert(triangle(x) == (x > 0 ? x * (x + 1) / 2 : 0));
    }
#if __STDC_HOSTED__
    puts("5121 inputs passed");
#endif
    return 0;
}

/* Freestanding Linux cross test. Avoid a target sysroot and CRT. */
#if !__STDC_HOSTED__ && defined(__linux__)
__attribute__((noreturn)) void _start(void) {
    int code = main();
#if defined(__aarch64__)
    __asm__ volatile("mov w0, %w0\n mov x8, #93\n svc #0" :: "r"(code) : "x0", "x8");
#elif defined(__riscv)
    __asm__ volatile("mv a0, %0\n li a7, 93\n ecall" :: "r"(code) : "a0", "a7");
#else
#error "No Linux exit sequence for this target"
#endif
    __builtin_unreachable();
}
#endif
