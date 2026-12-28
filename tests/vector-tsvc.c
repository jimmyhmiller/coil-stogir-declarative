/* Observer for the clock boundaries in llvm-test-suite's TSVC. The timed
   executables link the suite's own dummy.c. The checking executable counts
   its calls and also captures the scalar carried out of each codelet. */
#include <inttypes.h>
#include <string.h>
#include "types.h"
#include "vector-counters.h"

static struct counters start;
static uint64_t calls;
static size_t bytes;

#ifdef CHECK_TSVC
extern TYPE array[LEN2*LEN2], x[LEN], temp, *xx;
extern int indx[LEN], temp_int;
extern X_TYPE X[LEN], Y[LEN], Z[LEN], U[LEN], V[LEN];
static TYPE value;
static FILE *output;

int dummy(TYPE a[LEN], TYPE b[LEN], TYPE c[LEN], TYPE d[LEN], TYPE e[LEN],
          TYPE aa[LEN2][LEN2], TYPE bb[LEN2][LEN2], TYPE cc[LEN2][LEN2], TYPE s) {
    (void)a; (void)b; (void)c; (void)d; (void)e;
    (void)aa; (void)bb; (void)cc;
    ++calls;
    value = s;
    return 0;
}

static void record(const void *data, size_t size) {
    if (fwrite(data, 1, size, output) != size) {
        perror("TSVC verification");
        exit(2);
    }
    bytes += size;
}
#define RECORD(var) record(&(var), sizeof(var))
#endif

void vector_begin(void) {
    calls = bytes = 0;
    start = sample();
}

void vector_end(const char *name, const void *globals, unsigned long long size) {
    struct counters end = sample();
#ifdef CHECK_TSVC
    if (!output && !(output = fopen("state.bin", "wb"))) {
        perror("TSVC state.bin");
        exit(2);
    }
    record(globals, (size_t)size);
    RECORD(X); RECORD(Y); RECORD(Z); RECORD(U); RECORD(V);
    RECORD(array); RECORD(x); RECORD(indx);
    RECORD(temp); RECORD(temp_int); RECORD(value);
    /* Only s421 writes a separate allocation. Other equivalencing tests
       repoint xx into one of the global arrays captured above. */
    if (!strcmp(name, "s421")) record(xx, LEN * sizeof(TYPE));
    if (fflush(output)) {
        perror("TSVC verification");
        exit(2);
    }
#else
    (void)globals; (void)size;
#endif
    fprintf(stderr, "%s %" PRIu64 " %zu %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
            name, calls, bytes, end.ns - start.ns,
            end.cycles - start.cycles, end.instructions - start.instructions);
}
