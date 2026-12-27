/* Link harness to verify the Mach-O / ELF object emitted by Stogir's LLVM-C TargetMachine. */
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <pthread.h>

extern int64_t arith_test(int64_t a, int64_t b);
extern int64_t fib_iter(int64_t n);
extern int32_t switch_test(int32_t x);
extern double hypot_test(double a, double b);
extern int64_t global_struct_test(void);
extern int64_t sadd_overflow_test(int64_t a, int64_t b);
extern int64_t extern_call_test(int64_t a, int64_t b);
extern int64_t alloca_sum(int64_t n);

int64_t host_callback(int64_t x, int64_t y) {
    return x * 100 + y;
}

extern int64_t thread_next(void);

static void *in_another(void *unused) {
    (void)unused;
    assert(thread_next() == 41);
    assert(thread_next() == 42);
    return NULL;
}

int main(void) {
    pthread_t other;
    assert(thread_next() == 41);
    assert(pthread_create(&other, NULL, in_another, NULL) == 0 && pthread_join(other, NULL) == 0);
    assert(thread_next() == 42);
    assert(arith_test(10, 7) == (10 + 7 * 3 - (10 ^ 7)));
    assert(fib_iter(0) == 0);
    assert(fib_iter(1) == 1);
    assert(fib_iter(10) == 55);
    assert(fib_iter(25) == 75025);
    assert(switch_test(10) == 111);
    assert(switch_test(20) == 222);
    assert(switch_test(30) == 333);
    assert(switch_test(42) == -1);
    assert(fabs(hypot_test(3.0, 4.0) - 5.0) < 1e-9);
    assert(global_struct_test() == 42);
    assert(sadd_overflow_test(100, 200) == 300);
    assert(sadd_overflow_test(INT64_MAX, 1) == -999);
    assert(extern_call_test(5, 7) == 12 + 507);
    assert(alloca_sum(100) == 5050);
    printf("  [PASS] AOT linked object execution verified!\n");
    return 0;
}
