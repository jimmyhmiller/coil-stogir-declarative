/* Compare Stogir's platform pointer and TLS objects with the host's. */
#include <stdint.h>

extern void *our_thread(void);
extern void *our_frame(void);

#if defined(_WIN32)
int main(void) {
    void *p;
    __asm__("movq %%gs:0x30, %0" : "=r"(p));
    return p == 0 || our_thread() != p || our_frame() == 0;
}
#else
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdlib.h>

#if defined(__linux__)
struct state { uint64_t value; const char *p; };
extern _Thread_local struct state thread_state;
_Thread_local uint64_t host_local = 0x1234;
extern const char thread_text[];
extern struct state *get_state(void);
extern uint64_t *get_host(void);
extern uint64_t bump_tls(uint64_t increment);
#endif

enum { COUNT = 8 };
static atomic_uint arrived;
static void *threads[COUNT];

static void *worker(void *arg) {
    unsigned n = (unsigned)(uintptr_t)arg;
#if defined(__APPLE__)
    uintptr_t tsd;
    __asm__("mrs %0, tpidrro_el0" : "=r"(tsd));
    void *tp = (void *)(tsd & ~(uintptr_t)7);
#else
    void *tp = __builtin_thread_pointer();
#endif
    if (!tp || our_thread() != tp || !our_frame()) abort();
    threads[n] = tp;
    atomic_fetch_add(&arrived, 1);
    while (atomic_load(&arrived) < COUNT) sched_yield();
    for (unsigned i = 0; i != COUNT; ++i)
        if (i != n && threads[i] == tp) abort();
#if defined(__linux__)
    if (get_state() != &thread_state || get_host() != &host_local ||
        (uintptr_t)&thread_state % 32 != 0 || thread_state.p != thread_text + 3 ||
        thread_state.p[0] != 'd' || thread_state.value != 65 || host_local != 0x1234) abort();
    uint64_t x = 65, y = 0x1234;
    for (unsigned i = 0; i < 4096; ++i) {
        x += i + 3 * n;
        y += x;
        if (our_thread() != tp || bump_tls(i + 3 * n) != y ||
            host_local != y || thread_state.value != x) abort();
    }
#endif
    return NULL;
}

int main(void) {
    pthread_t workers[COUNT];
    for (uintptr_t i = 0; i < COUNT; ++i)
        if (pthread_create(workers + i, NULL, worker, (void *)i)) abort();
    for (unsigned i = 0; i < COUNT; ++i)
        if (pthread_join(workers[i], NULL)) abort();
#if defined(__linux__)
    if (thread_state.value != 65 || host_local != 0x1234) abort();
#endif
    return 0;
}
#endif
