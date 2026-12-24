/* Calls tests/arm-floating.cir (tools/arm.py). It has __aeabi_dsub of its own, before the library's, as
   another library may. Ends with the number of what is wrong, or 0. */
typedef unsigned long long word;
double floor(double), rounded(double), sum(double, double);
long long round_(long long) __asm__("round");
float products(float, float, float);
long long whole(float), known(float, double);
static word bits(double x) { union { double d; word w; } u = {x}; return u.w; }
static unsigned half(float x) { union { float f; unsigned w; } u = {x}; return u.w; }
double __aeabi_dsub(double a, double b) { return a; }

static int check(void) {
    if (bits(floor(-2.5)) != bits(-3.0) || bits(floor(2.5)) != bits(2.0)) return 1;
    if (round_(41) != 42) return 2;
    if (bits(rounded(2.5)) != bits(3.0) || bits(rounded(-0.25)) != bits(-0.0)) return 3;
    if (bits(sum(0.1, 0.2)) != bits(0.30000000000000004)) return 4;
    if (half(products(3, 4, 4)) != half(4)) return 5;
    if (whole(-7.75f) != -7) return 6;
    if (known(1, 2) != 0) return 7;
    return 0;
}

__attribute__((naked)) void _start(void) { __asm__("bl started\n mov r7, #1\n svc #0"); }
__attribute__((used)) int started(void) { return check(); }
