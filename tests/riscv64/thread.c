/* The thread pointer, the frame and thread-local variables, as output-thread.c has them,
   for the one thread of a program with no system under it. */
#include <stdint.h>
struct state { uint64_t value; const char *p; };
extern _Thread_local struct state thread_state;
_Thread_local uint64_t host_local = 0x1234;
extern const char thread_text[];
extern void *our_thread(void);
extern void *our_frame(void);
extern struct state *get_state(void);
extern uint64_t *get_host(void);
extern uint64_t bump_tls(uint64_t increment);

int main(void) {
    if (our_thread() != __builtin_thread_pointer() || !our_frame()) return 1;
    if (get_state() != &thread_state || get_host() != &host_local) return 2;
    if ((uintptr_t)&thread_state % 32 || thread_state.p != thread_text + 3) return 3;
    uint64_t before = thread_state.value;
    bump_tls(5);
    if (thread_state.value == before) return 4;
    return 0;
}
#include "output-start.h"
