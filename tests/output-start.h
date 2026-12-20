/* Freestanding Linux cross test. Avoid a target sysroot and CRT. */
#if !__STDC_HOSTED__ && defined(__linux__)
__attribute__((noreturn)) void _start(void) {
    int code = main();
#if defined(__aarch64__)
    __asm__ volatile("mov w0, %w0\n mov x8, #93\n svc #0" :: "r"(code) : "x0", "x8");
#elif defined(__arm__)
    __asm__ volatile("mov r0, %0\n mov r7, #1\n svc #0" :: "r"(code) : "r0", "r7");
#elif defined(__riscv)
    __asm__ volatile("mv a0, %0\n li a7, 93\n ecall" :: "r"(code) : "a0", "a7");
#else
#error "No Linux exit sequence for this target"
#endif
    __builtin_unreachable();
}
#endif
