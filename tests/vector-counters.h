/* Process counters around an entire batch or a suite's own timed region.
   Check-only builds need no permission to open hardware counters. */
#ifndef VECTOR_COUNTERS_H
#define VECTOR_COUNTERS_H

#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
#ifdef __APPLE__
#include <libproc.h>
#include <sys/resource.h>
#elif defined(VECTOR_TIMING)
#include <linux/perf_event.h>
#include <sys/syscall.h>

/* Both events must stay scheduled. Never extrapolate multiplexed counts.
   For a compiler child start counting at exec and include its descendants. */
static int event_fd(pid_t task, uint64_t event) {
    struct perf_event_attr attr = {
        .type = PERF_TYPE_HARDWARE, .size = sizeof(attr), .config = event,
        .exclude_kernel = 1, .exclude_hv = 1, .pinned = 1,
        .disabled = task != 0, .enable_on_exec = task != 0, .inherit = task != 0
    };
    int fd = syscall(SYS_perf_event_open, &attr, task, -1, -1, PERF_FLAG_FD_CLOEXEC);
    if (fd < 0) {
        perror("perf_event_open");
        exit(2);
    }
    return fd;
}

static uint64_t event_value(int fd) {
    uint64_t value;
    ssize_t n;
    do { n = read(fd, &value, sizeof(value)); } while (n < 0 && errno == EINTR);
    if (n != sizeof(value)) {
        if (n < 0) perror("hardware counter");
        else fprintf(stderr, "hardware counter unavailable\n");
        exit(2);
    }
    return value;
}
#endif

static uint64_t elapsed_ns(void) {
    struct timespec time;
#ifdef __APPLE__
    /* CLOCK_MONOTONIC rounds short batches to whole microseconds on Darwin. */
    const clockid_t source = CLOCK_MONOTONIC_RAW;
#else
    const clockid_t source = CLOCK_MONOTONIC;
#endif
    if (clock_gettime(source, &time)) {
        perror("clock_gettime");
        exit(2);
    }
    return (uint64_t)time.tv_sec * 1000000000 + time.tv_nsec;
}

struct counters { uint64_t ns, cycles, instructions; };
static inline struct counters sample(void) {
    struct counters c = {0};
#if defined(VECTOR_TIMING) && defined(__APPLE__)
    struct rusage_info_v6 usage;
    if (proc_pid_rusage(getpid(), RUSAGE_INFO_V6, (rusage_info_t *)&usage)) {
        perror("proc_pid_rusage");
        exit(2);
    }
    c.cycles = usage.ri_cycles;
    c.instructions = usage.ri_instructions;
#elif defined(VECTOR_TIMING)
    static int cycles = -1, instructions = -1;
    if (cycles == -1) {
        cycles = event_fd(0, PERF_COUNT_HW_CPU_CYCLES);
        instructions = event_fd(0, PERF_COUNT_HW_INSTRUCTIONS);
    }
    c.cycles = event_value(cycles);
    c.instructions = event_value(instructions);
#endif
    c.ns = elapsed_ns();
    return c;
}

#endif
