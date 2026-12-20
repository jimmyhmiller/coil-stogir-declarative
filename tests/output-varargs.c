/* Normally included by the C peer. The m68k test compiles this unit
   separately to check LLVM calls against GCC's variadic reader. */
#include <stdarg.h>
#include <stdint.h>

__attribute__((noinline)) int64_t host_mix(int count, ...) {
    if (count == 0) return 11;
    va_list arguments;
    va_start(arguments, count);
    int small = va_arg(arguments, int);
    double number = va_arg(arguments, double);
    const int64_t *p = va_arg(arguments, const int64_t *);
    int64_t value = va_arg(arguments, int64_t);
    va_end(arguments);
    union { double d; uint64_t u; } bits = {.d = number};
    if (bits.u != UINT64_C(0x400c000000000000)) return -1;
    return small + 7 + *p + value;
}
