// The driver borrows a lane on each job, and a lane can move between threads.
// Keep only the CIR builder and compiler scratch here. No procedure, source
// pointer, symbol name or emitted fragment is retained across jobs.
#include <pthread.h>
#include <stddef.h>

extern void *rcir_make(void);
extern void rcir_release(void *);

static pthread_key_t key;
static int key_error;
static pthread_once_t once = PTHREAD_ONCE_INIT;

static void make_key(void) {
    key_error = pthread_key_create(&key, rcir_release);
}

void *rcir_worker(void) {
    if (pthread_once(&once, make_key) || key_error)
        return NULL;

    void *unit = pthread_getspecific(key);
    if (!unit) {
        unit = rcir_make();
        if (unit && pthread_setspecific(key, unit)) {
            rcir_release(unit);
            return NULL;
        }
    }
    return unit;
}
