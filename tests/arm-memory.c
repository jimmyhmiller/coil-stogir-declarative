/* memcpy, memmove, memset and memcmp as adapter/bare-memory.coil gives them to a program that has no C library:
   between all places of a word, of all lengths up to some words, against the same done a byte at a time. */
void *memcpy(void *, const void *, __SIZE_TYPE__), *memmove(void *, const void *, __SIZE_TYPE__), *memset(void *, int, __SIZE_TYPE__);
int memcmp(const void *, const void *, __SIZE_TYPE__);
static unsigned char real[64] __attribute__((aligned(4))), want[64], from[64] __attribute__((aligned(4)));
static void fresh(void) { for (volatile int i = 0; i < 64; i++) { real[i] = want[i] = 200 + i; from[i] = 3 * i + 1; } }
static int same(void) { for (volatile int i = 0; i < 64; i++) if (real[i] != want[i]) return 0; return 1; }
static __attribute__((noinline)) int memory_right(void) {
  for (int to = 0; to < 8; to++) for (int at = 0; at < 8; at++) for (int n = 0; n < 22; n++) {
    unsigned char was[64];
    fresh();
    for (volatile int i = 0; i < n; i++) want[8 + to + i] = from[at + i];
    if (memcpy(real + 8 + to, from + at, n) != real + 8 + to || !same()) return 0;
    fresh();
    for (volatile int i = 0; i < 64; i++) was[i] = real[i];
    for (volatile int i = 0; i < n; i++) want[8 + to + i] = was[8 + at + i];
    if (memmove(real + 8 + to, real + 8 + at, n) != real + 8 + to || !same()) return 0;
    fresh();
    for (volatile int i = 0; i < n; i++) want[8 + to + i] = (unsigned char)(at * 37);
    if (memset(real + 8 + to, at * 37 - 256, n) != real + 8 + to || !same()) return 0;
    fresh();
    for (volatile int i = 0; i < n; i++) real[8 + to + i] = from[at + i];
    if (memcmp(real + 8 + to, from + at, n) != 0) return 0;
    if (n) {
      real[8 + to + n - 1] = 255; from[at + n - 1] = 1;
      if (memcmp(real + 8 + to, from + at, n) <= 0 || memcmp(from + at, real + 8 + to, n) >= 0) return 0;
    }
  }
  return 1;
}
