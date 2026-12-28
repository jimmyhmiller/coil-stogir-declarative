/* Link this once-built observer to each compiler's PolyBench object.
   The program controls the measurement boundaries through its normal hooks.
   Initialization, printing and validation happen outside that interval. */
#include <inttypes.h>
#include "vector-counters.h"

static struct counters start;

void vector_start(void) {
    start = sample();
}

void vector_stop(void) {
    struct counters end = sample();
    printf("%" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
           end.ns - start.ns, end.cycles - start.cycles,
           end.instructions - start.instructions);
}

int vector_check(void) {
    return getenv("VECTOR_DUMP") != NULL;
}

/* Record each value directly and leave an empty string for the row's
   fputs. Some suite versions drop every high nibble in print_element,
   and a few programs truncate a row after N instead of 16*N bytes. */
void vector_element(double value, int pos, char *row) {
    if (pos == 0) row[0] = 0;
    if (fwrite(&value, sizeof(value), 1, stdout) != 1) {
        perror("output value");
        exit(2);
    }
}
