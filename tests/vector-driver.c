/* vectorize.py emits a table of kernels with this ABI. Check memory as well as
   return values against separately compiled scalar C. Keep all setup, checking
   and reporting outside of the timed regions. */
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include "vector-counters.h"

typedef unsigned long long u64;
typedef unsigned int u32;
typedef u64 kernel(void *, const void *, const void *, u64, u32);

enum inputs { ordinary, positive, search, equal, guarded_mask, guarded_zero, guarded_compact, reset_first, segment_edges, min_number, max_number };
struct array {
    unsigned size, step;
    int extra;
    int floating;
};
enum predicate { unconstrained, below_zero, below_key, left_less, right_less, above_two, inside_interval, new_maximum, float_ties, float_zeros, quiet_nan };
struct scenario {
    const char *name;
    u32 key;
    int hit, alias, distance, offset;
    enum predicate predicate;
    int density;
};
struct test {
    const char *name;
    kernel *scalar, *stogir, *llvm;
    struct array a, d, b;
    unsigned fixed, overlap;
    enum inputs inputs;
    const struct scenario *scenarios;
};
#include "kernels.h"

static size_t bytes(struct array a, size_t n) {
    /* For a sparse stride the last record can stop just after the field
       actually read. No part of this record is needed at zero trips. */
    if (a.extra < 0 && !n) return 0;
    size_t count = a.step * n;
    count = a.extra < 0 ? count - (unsigned)-a.extra : count + (unsigned)a.extra;
    return count * a.size;
}

static size_t capacity(const struct test *t, size_t n, size_t distance) {
    size_t size = bytes(t->a, n);
    if (bytes(t->b, n) > size) size = bytes(t->b, n);
    if (bytes(t->d, n) > size) size = bytes(t->d, n);
    return size + distance * t->d.size;
}

static size_t page_aligned(size_t size) {
    size_t page = sysconf(_SC_PAGESIZE);
    return (size + page - 1) / page * page;
}

static unsigned char *guarded(size_t size) {
    size_t page = sysconf(_SC_PAGESIZE);
    size_t usable = page_aligned(size);
    unsigned char *p = mmap(NULL, usable + 2 * page, PROT_NONE,
                            MAP_ANON | MAP_PRIVATE, -1, 0);
    if (p == MAP_FAILED || mprotect(p + page, usable, PROT_READ | PROT_WRITE)) {
        perror("guarded allocation");
        exit(2);
    }
    return p + page;
}

static u64 random_word(u64 *state) {
    *state ^= *state << 13;
    *state ^= *state >> 7;
    *state ^= *state << 17;
    return *state;
}

static void fill(unsigned char *p, struct array type, size_t len, u64 seed,
                 enum inputs mode, u32 key, int edges) {
    const u64 boundary[] = {0, 1, ~0ULL, 2, 3, 7, 8, 15, 16, 31, 32, 63, 64,
                            127, 128, 255, 256, 32767, 32768, 65535, 65536,
                            0x7fffffff, 0x80000000, 0xffffffff, 0x100000000,
                            0x7fffffffffffffff, 0x8000000000000000};
    for (size_t i = 0; i < len; i += type.size) {
        u64 x = random_word(&seed);
        if (edges && (x & 1))
            x = boundary[(x >> 1) % (sizeof(boundary)/sizeof(*boundary))];
        if (type.floating) {
            double v = ((int)(x % 15359) - 7679) / 64.0;
            if (!edges && (x & 1)) v = ((x >> 11) * 0x1.0p-53 - 0.5) * 239.0;
            if (edges && (x % 7 == 0)) v = x % 3 ? -0.0 : 0.0;
            if (mode == positive && v < 0) v = -v;
            if (type.size == 8) memcpy(p + i, &v, 8);
            else {
                float f = (float)v;
                memcpy(p + i, &f, 4);
            }
        } else {
            if (mode == search && (unsigned char)x == (unsigned char)key) x ^= 1;
            memcpy(p + i, &x, type.size);
        }
    }
}

struct data { unsigned char *a, *d, *b; };

static void zero_pair(unsigned char *a, unsigned char *b, unsigned size, size_t i) {
    u64 sign = 1ULL << (8 * size - 1);
    u64 x = (i & 1) ? sign : 0, y = (i & 2) ? sign : 0;
    memcpy(a, &x, size);
    memcpy(b, &y, size);
}
static struct data buffers(size_t size) {
    return (struct data){guarded(size), guarded(size), guarded(size)};
}
static void initialize(const struct test *t, struct data p, size_t n, u32 key,
                       u64 seed, int edges, int hit) {
    size_t a = bytes(t->a, n), b = bytes(t->b, n);
    fill(p.a, t->a, a, seed + 11, t->inputs, key, edges);
    fill(p.d, t->d, bytes(t->d, n), seed + 13, ordinary, key, edges);
    fill(p.b, t->b, b, seed + 17, ordinary, key, edges);
    if (t->inputs == equal) memcpy(p.b, p.a, a);
    if (edges && (key & 1) && (t->inputs == min_number || t->inputs == max_number)) {
        /* All four zero pairs in both full vectors and the scalar tail. */
        unsigned size = t->a.size;
        for (size_t i = 0; i < n; ++i)
            zero_pair(p.a + i * size, p.b + i * size, size, i);
    }
    if (t->inputs == reset_first) {
        for (size_t i = 0; i < n; ++i) {
            u64 bit = i && (edges || (random_word(&seed) & 3));
            memcpy(p.a + i * t->a.size, &bit, t->a.size);
        }
    }
    if (t->inputs == segment_edges) {
        /* Sweep all combinations of the first, second, middle and
           last lanes. Include empty groups before active ones and
           runs that cross from the last lane to the next first. */
        unsigned lanes = (edges ? 32 : 64) / t->a.size;
        for (size_t i = 1; i < n; ++i) {
            unsigned group = (i - 1) / lanes, lane = (i - 1) % lanes;
            unsigned mask = (group + key) & 15;
            u64 take = (lane == 0 && (mask & 1)) || (lane == 1 && (mask & 2)) ||
                       (lane == lanes / 2 && (mask & 4)) || (lane + 1 == lanes && (mask & 8));
            memcpy(p.a + i * t->a.size, &take, t->a.size);
        }
    }
    if (t->inputs == guarded_compact) {
        /* Exactly as many winners as there is space in d. Include
           empty, consecutive, scattered and high-lane selections. */
        size_t remaining = bytes(t->d, n) / t->d.size;
        if (remaining > n) remaining = n;
        for (size_t i = 0; i < n; ++i) {
            int take = edges ? (remaining != 0) : (random_word(&seed) % (n - i) < remaining);
            size_t lane = (key & 1) ? n - i - 1 : i;
            u64 value = 2 + lane % 119, threshold = take ? 1 : 127;
            remaining -= take;
            memcpy(p.a + lane * t->a.size, &value, t->a.size);
            memcpy(p.b + lane * t->b.size, &threshold, t->b.size);
        }
    }
    if (t->inputs == guarded_mask || t->inputs == guarded_zero) {
        /* Only the enabled lanes have to exist. Sweep a prefix of all ones
           and irregular bits ending at the very last accessible element. */
        size_t allowed = b / t->b.size;
        for (size_t i = 0; i < n; ++i) {
            u64 bit = i < allowed && (edges || i + 1 == allowed || (random_word(&seed) & 1));
            if (t->inputs == guarded_zero) bit = !bit;
            memcpy(p.a + i * t->a.size, &bit, t->a.size);
        }
    }
    if (n && hit >= 0) {
        size_t at = (hit == 0 ? 0 : hit == 1 ? n / 2 : n - 1) * t->a.size;
        if (t->inputs == search) {
            u64 value = key;
            memcpy(p.a + at, &value, t->a.size);
        }
        if (t->inputs == equal) p.b[at] ^= 1;
    }
}

static unsigned char *position(unsigned char *p, size_t size, size_t count, int end) {
    return p + (end ? size - count : 0);
}

/* With overlap, d is distance elements beyond (or behind) one of a and b.
   Check both orders. The other input stays disjoint. */
static struct data place(struct data base, size_t size, const struct test *t,
                         size_t n, int end, int alias, int distance) {
    size_t longer = (size_t)abs(distance) * t->d.size;
    struct data p = {
        position(base.a, size, bytes(t->a, n), end),
        position(base.d, size, bytes(t->d, n), end),
        position(base.b, size, bytes(t->b, n), end),
    };
    if (alias) {
        /* Place the union against the guard. Either array may be longer. */
        size_t input = bytes(alias == 1 ? t->a : t->b, n) + (distance < 0 ? longer : 0);
        size_t output = bytes(t->d, n) + (distance > 0 ? longer : 0);
        unsigned char *start = position(alias == 1 ? base.a : base.b, size,
                                        input > output ? input : output, end);
        if (alias == 1) p.a = start + (distance < 0 ? longer : 0);
        else p.b = start + (distance < 0 ? longer : 0);
        p.d = start + (distance > 0 ? longer : 0);
    }
    return p;
}

/* Misalign each stream differently but keep its C element alignment. */
static struct data layout(struct data base, size_t size, const struct test *t, size_t n,
                          int end, int alias, int distance, const struct scenario *s) {
    if (s && s->offset)
        return (struct data){base.a + t->a.size, base.d + 5 * t->d.size, base.b + 3 * t->b.size};
    return place(base, size, t, n, end, alias, distance);
}

static void set_number(unsigned char *p, struct array a, int x) {
    if (!a.floating) {
        u64 value = x;
        memcpy(p, &value, a.size);
    } else if (a.size == 8) {
        double value = x;
        memcpy(p, &value, sizeof(value));
    } else {
        float value = x;
        memcpy(p, &value, sizeof(value));
    }
}

static void prepare(const struct test *t, struct data p, size_t n, const struct scenario *s) {
    initialize(t, p, n, s->key, 431, 0, s->hit);
    if (s->predicate == unconstrained) return;
    u64 state = 0xb7906fd5f5dfc48bULL;
    int cluster = 0;
    if (s->predicate == new_maximum && n) set_number(p.d, t->d, 0);
    for (size_t i = 0; i < n; ++i) {
        int take = s->density == 1 || (s->density == 2 && (i & 1)) ||
                   (s->density == 3 && i % 16 == 0) ||
                   (s->density == 4 && (random_word(&state) >> 63)) ||
                   (s->density == 5 && i % 11 < 6);
        /* Independent 1/64, 1/4, 3/4 and 63/64 probabilities. The last
           pattern has correlated runs of varying length, averaging 8. */
        if (s->density >= 6 && s->density <= 9) {
            static const unsigned cutoffs[] = {1, 16, 48, 63};
            take = (random_word(&state) >> 58) < cutoffs[s->density - 6];
        } else if (s->density == 10) {
            if (!(random_word(&state) >> 61)) cluster ^= 1;
            take = cluster;
        }
        if (s->predicate == float_ties || s->predicate == float_zeros || s->predicate == quiet_nan) {
            unsigned size = t->a.size;
            unsigned char *a = p.a + i * size, *b = p.b + i * size;
            if (s->predicate == float_ties && take) memcpy(b, a, size);
            if (s->predicate == float_zeros) zero_pair(a, b, size, i);
            if (s->predicate == quiet_nan && take) {
                /* Exactly one quiet NaN. The required answer is a
                   number for both compilers regardless of payload. */
                u64 nan = size == 4 ? 0x7fc00001 : 0x7ff8000000000001ULL;
                memcpy(random_word(&state) >> 63 ? a : b, &nan, size);
            }
            continue;
        }
        if (s->predicate == new_maximum) {
            /* Increasing values cross the sign bit. In descending
               order only the first input sets a new record. */
            u64 middle = 1ULL << (8 * t->a.size - 1);
            u64 rising = middle - n / 2 + i;
            u64 value = !s->density ? middle + n / 2 - i : take ? rising : 0;
            memcpy(p.a + i * t->a.size, &value, t->a.size);
            continue;
        }
        if (s->predicate == above_two) {
            set_number(p.b + i * t->b.size, t->b, take ? 3 : 2);
            continue;
        }
        if (s->predicate == inside_interval) {
            set_number(p.a + i * t->a.size, t->a, take ? 7 : 81);
            continue;
        }
        int low = s->predicate == right_less ? !take : take;
        int a = low ? (s->predicate == below_zero ? -1 : 1) : 99;
        set_number(p.a + i * t->a.size, t->a, a);
        if (s->predicate == left_less || s->predicate == right_less)
            set_number(p.b + i * t->b.size, t->b, 50);
    }
}

static void copy_buffers(struct data to, struct data from, size_t size) {
    memcpy(to.a, from.a, size);
    memcpy(to.d, from.d, size);
    memcpy(to.b, from.b, size);
}

/* Scalar clang on x86 can choose an operand on an opposite-signed
   zero tie. Stogir specifies -0 below +0 in rt/bits.coil. Check exactly
   that result, including its sign. Only override the scalar reference
   for this pair and only after checking LLVM against the original. */
static size_t zero_differences;
static void zero_ties(const struct test *t, struct data p, size_t n) {
    unsigned size = t->a.size;
    u64 sign = 1ULL << (8 * size - 1);
    for (size_t i = 0; i < n; ++i) {
        u64 x = 0, y = 0, scalar = 0;
        memcpy(&x, p.a + i * size, size);
        memcpy(&y, p.b + i * size, size);
        if ((x | y) & ~sign) continue;
        u64 expected = t->inputs == min_number ? x | y : x & y;
        memcpy(&scalar, p.d + i * size, size);
        if (scalar != x && scalar != y) {
            fprintf(stderr, "%s invalid scalar result for a zero pair at %zu\n", t->name, i);
            exit(1);
        }
        if (scalar != expected) {
            ++zero_differences;
            memcpy(p.d + i * size, &expected, size);
        }
    }
}

static int check(const struct test *t, struct data source, struct data ref,
                 struct data actual, size_t size, size_t n, unsigned trial,
                 int alias, int distance, int exhaustive, const struct scenario *s) {
    static const u32 keys[] = {0, 1, 0xffffffff, 97, 8, 16, 32, 63, 0x80000000};
    u32 key = s ? s->key : keys[trial % (sizeof(keys)/sizeof(*keys))];
    int end = trial & 1;
    struct data p = layout(source, size, t, n, end, alias, distance, s);
    if (s) prepare(t, p, n, s);
    else initialize(t, p, n, key, 10009ULL * trial + 3, (trial & 2) != 0, (int)((trial / 2 + end) % 4) - 1);
    if (exhaustive && t->a.size == 1) {
        /* Every possible pair of byte operands, including signed endpoints. */
        for (size_t i = 0; i < n; ++i) {
            p.a[i] = (unsigned char)(i >> 8);
            p.b[i] = (unsigned char)i;
        }
    } else if (exhaustive) {
        /* Every 16-bit value in each input. The odd multiplier permutes
           the second input so the two operands are usually different. */
        for (size_t i = 0; i < n; ++i) {
            uint16_t a = (uint16_t)i, b = (uint16_t)(40503 * i + 37);
            memcpy(p.a + 2 * i, &a, 2);
            memcpy(p.b + 2 * i, &b, 2);
        }
    }
    copy_buffers(ref, source, size);
    p = layout(ref, size, t, n, end, alias, distance, s);
    u64 expected = t->scalar(p.d, p.a, p.b, n, key);
    for (int arm = 1; arm >= 0; --arm) {
        if (!arm && (t->inputs == min_number || t->inputs == max_number))
            zero_ties(t, layout(ref, size, t, n, end, alias, distance, s), n);
        copy_buffers(actual, source, size);
        p = layout(actual, size, t, n, end, alias, distance, s);
        u64 got = (arm ? t->llvm : t->stogir)(p.d, p.a, p.b, n, key);
        if (got != expected || memcmp(ref.a, actual.a, size) ||
            memcmp(ref.d, actual.d, size) || memcmp(ref.b, actual.b, size)) {
            fprintf(stderr, "%s %s n=%zu trial=%u key=%u alias=%d distance=%d return=%llu expected=%llu\n",
                    arm ? "LLVM" : "Stogir", t->name, n, trial, key, alias, distance, got, expected);
            struct data gold = layout(ref, size, t, n, end, alias, distance, s);
            for (size_t j = 0; j < bytes(t->d, n); ++j) {
                if (gold.d[j] == p.d[j]) continue;
                fprintf(stderr, "  byte %zu of output is %02x, expected %02x\n", j, p.d[j], gold.d[j]);
                break;
            }
            return 1;
        }
    }
    return 0;
}

static int exhaustive_inputs(const struct test *t) {
    return !t->fixed && t->inputs == ordinary &&
        t->a.size <= 2 && t->a.step == 1 && t->a.extra == 0 &&
        t->b.size == t->a.size && t->b.step == 1 && t->b.extra == 0;
}

/* Keep both guards and compare all accessible bytes. Reuse separate
   mappings by size so a long record in one kernel doesn't impose a
   megabyte of initialization on every short test in the suite. */
struct comparison {
    size_t size;
    struct data source, ref, actual;
};

static struct comparison *space_for(size_t need) {
    static struct comparison fixtures[8 * sizeof(size_t)];
    static size_t page;
    if (!page) page = page_aligned(1);
    size_t size = page;
    unsigned slot = 0;
    while (size < need) { size *= 2; ++slot; }
    struct comparison *c = &fixtures[slot];
    if (!c->size) {
        *c = (struct comparison){size, buffers(size), buffers(size), buffers(size)};
        memset(c->source.a, 0xa3, size);
        memset(c->source.b, 0xb5, size);
        memset(c->source.d, 0xd7, size);
    }
    return c;
}

static int verify(unsigned *checked) {
    const int distances[] = {0, 1, -1, 2, -3, 7, -8, 15, -16, 31, -32, 64};
    const int longer[] = {95, 96, 97, 127, 128, 129, 191, 192, 193, 255, 256, 257, 511, 512, 513, 1021};
    int bad = 0;
    for (const struct test *t = tests; t->name; ++t) {
        if (getenv("VECTOR_TRACE")) fprintf(stderr, "%s\n", t->name);
        int wrong = 0;
        unsigned last = t->fixed ? 16 : 66 + sizeof(longer)/sizeof(*longer);
        for (unsigned i = 0; i < last && !wrong; ++i) {
            size_t n = t->fixed ? t->fixed : i < 66 ? i : (unsigned)longer[i - 66];
            struct comparison *c = space_for(capacity(t, n, t->overlap ? 64 : 0));
            for (unsigned side = 0; side < 2 && !wrong; ++side) {
                unsigned trial = i * 2 + side;
                wrong = check(t, c->source, c->ref, c->actual, c->size, n, trial, 0, 0, 0, NULL);
                ++*checked;
                for (int alias = 1; t->overlap && alias <= 2 && !wrong; ++alias) {
                    for (unsigned j = 0; j < sizeof(distances)/sizeof(*distances) && !wrong; ++j) {
                        wrong = check(t, c->source, c->ref, c->actual, c->size, n, trial, alias, distances[j], 0, NULL);
                        ++*checked;
                    }
                }
            }
        }
        if (exhaustive_inputs(t) && !wrong) {
            struct comparison *c = space_for(capacity(t, 65536, 0));
            wrong = check(t, c->source, c->ref, c->actual, c->size, 65536, 17, 0, 0, 1, NULL);
            ++*checked;
        }
        bad += wrong;
    }
    return bad;
}

static volatile u64 sink;
static struct counters batch(kernel *f, struct data p, size_t n, u32 key, unsigned reps) {
    u64 total = 0;
    struct counters start = sample();
    for (unsigned i = 0; i < reps; ++i) total += f(p.d, p.a, p.b, n, key);
    struct counters end = sample();
    sink = total;
    return (struct counters){end.ns - start.ns, end.cycles - start.cycles,
                             end.instructions - start.instructions};
}

static void benchmark(const struct test *t, struct data p, size_t n, const struct scenario *s,
                      unsigned rounds, unsigned us) {
    unsigned reps = 1;
    /* Calibrate both arms with the same call count. */
    for (;;) {
        prepare(t, p, n, s);
        uint64_t a = batch(t->stogir, p, n, s->key, reps).ns;
        prepare(t, p, n, s);
        uint64_t b = batch(t->llvm, p, n, s->key, reps).ns;
        uint64_t dt = a < b ? a : b;
        if (dt >= us * 1000ULL || reps >= (1u << 24)) break;
        reps *= dt < us * 100ULL ? 8 : 2;
    }
    for (unsigned j = 0; j < rounds; ++j) {
        for (unsigned arm = 0; arm < 2; ++arm) {
            int llvm = (j + arm) & 1;
            prepare(t, p, n, s);
            struct counters c = batch(llvm ? t->llvm : t->stogir, p, n, s->key, reps);
            printf("%s,%zu,%u,%s,%u,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%s\n",
                   t->name, n, j, llvm ? "LLVM" : "Stogir", reps,
                   c.ns, c.cycles, c.instructions, s->name);
        }
    }
}

static int exercise(size_t count, unsigned rounds, unsigned us, unsigned *checked) {
    for (const struct test *t = tests; t->name; ++t) {
        if ((t->fixed != 0) != (count == 0)) continue;
        size_t n = t->fixed ? t->fixed : count;
        size_t distance = 0;
        for (const struct scenario *s = t->scenarios; s->name; ++s) {
            size_t span = (size_t)abs(s->distance);
            if (span > distance) distance = span;
        }
        struct comparison *c = space_for(capacity(t, n, distance) + 5 * 8);
        for (const struct scenario *s = t->scenarios; s->name; ++s) {
            /* Check the exact timing inputs too, including the selected
               path, data distribution, alignment, alias and trip count. */
            if (check(t, c->source, c->ref, c->actual, c->size, n, 0, s->alias, s->distance, 0, s)) {
                fprintf(stderr, "failed timing input %s\n", s->name);
                return 1;
            }
            ++*checked;
            if (rounds) {
                struct data p = layout(c->actual, c->size, t, n, 0, s->alias, s->distance, s);
                benchmark(t, p, n, s, rounds, us);
            }
        }
    }
    return 0;
}

int main(int argc, char **argv) {
    unsigned checked = 0;
    int bad = verify(&checked);
    if (!bad && argc >= 4) {
        unsigned rounds = atoi(argv[1]), us = atoi(argv[2]);
        if (rounds) printf("kernel,n,round,compiler,calls,ns,cycles,instructions,scenario\n");
        bad = exercise(0, rounds, us, &checked);
        for (int i = 3; i < argc && !bad; ++i)
            bad = exercise(strtoul(argv[i], NULL, 10), rounds, us, &checked);
    }
    if (zero_differences)
        fprintf(stderr, "%zu min/max signed zero ties differ from scalar clang, checked against rt/bits.coil\n",
                zero_differences);
    fprintf(stderr, "%u comparisons, %d failing kernels\n", checked, bad);
    return bad != 0;
}
