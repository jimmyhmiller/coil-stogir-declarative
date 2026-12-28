/* Measure one Linux compiler invocation. Attach counters while the child
   waits and start them on exec. Exclude creation of this helper itself. */
#define VECTOR_TIMING
#include "vector-counters.h"
#include <inttypes.h>
#include <sys/resource.h>
#include <sys/wait.h>

static uint64_t cpu_ns(struct timeval t) {
    return (uint64_t)t.tv_sec * 1000000000 + (uint64_t)t.tv_usec * 1000;
}

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    int gate[2];
    if (pipe(gate)) { perror("pipe"); return 2; }
    pid_t child = fork();
    if (child < 0) { perror("fork"); return 2; }
    if (child == 0) {
        char ch;
        close(gate[1]);
        if (read(gate[0], &ch, 1) != 1) _exit(2);
        close(gate[0]);
        execv(argv[1], argv + 1);
        perror(argv[1]);
        _exit(2);
    }
    close(gate[0]);
    int cycles = event_fd(child, PERF_COUNT_HW_CPU_CYCLES);
    int instructions = event_fd(child, PERF_COUNT_HW_INSTRUCTIONS);
    uint64_t start = elapsed_ns();
    if (write(gate[1], "x", 1) != 1) { perror("write"); return 2; }
    close(gate[1]);
    struct rusage usage;
    int status;
    pid_t finished;
    do { finished = wait4(child, &status, 0, &usage); } while (finished < 0 && errno == EINTR);
    uint64_t ns = elapsed_ns() - start;
    if (finished != child) { perror("wait4"); return 2; }
    if (!WIFEXITED(status) || WEXITSTATUS(status)) {
        fprintf(stderr, "%s exited with wait status %d\n", argv[1], status);
        return 2;
    }
    printf("%" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
           ns, cpu_ns(usage.ru_utime) + cpu_ns(usage.ru_stime),
           event_value(cycles), event_value(instructions), (uint64_t)usage.ru_maxrss * 1024);
    return 0;
}
