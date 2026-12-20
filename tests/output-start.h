/* Freestanding Linux cross test. Avoid a target sysroot and CRT. */
#if !__STDC_HOSTED__ && defined(__linux__)
#if defined(__i386__)
__attribute__((force_align_arg_pointer))
#endif
__attribute__((noreturn)) void _start(void) {
    int code = main();
#if defined(__aarch64__)
    __asm__ volatile("mov w0, %w0\n mov x8, #93\n svc #0" :: "r"(code) : "x0", "x8");
#elif defined(__arm__)
    __asm__ volatile("mov r0, %0\n mov r7, #1\n svc #0" :: "r"(code) : "r0", "r7");
#elif defined(__riscv)
    __asm__ volatile("mv a0, %0\n li a7, 93\n ecall" :: "r"(code) : "a0", "a7");
#elif defined(__i386__)
    __asm__ volatile("int $0x80" :: "a"(1), "b"(code) : "memory");
#elif defined(__arm__)
    __asm__ volatile("mov r0, %0\n mov r7, #1\n svc #0" :: "r"(code) : "r0", "r7");
#elif defined(__powerpc__)
    __asm__ volatile("mr 3, %0\n li 0, 1\n sc" :: "r"(code) : "r0", "r3");
#elif defined(__mips__)
# if __mips_n64
#  define EXIT "5058"
# elif __mips_n32
#  define EXIT "6058"
# else
#  define EXIT "4001"
# endif
    __asm__ volatile("move $4, %0\n li $2, " EXIT "\n syscall" :: "r"(code) : "$2", "$4");
#elif defined(__loongarch__)
    __asm__ volatile("move $a0, %0\n li.w $a7, 93\n syscall 0" :: "r"(code) : "$a0", "$a7");
#elif defined(__s390x__)
    __asm__ volatile("lr %%r2, %0\n svc 1" :: "r"(code) : "r2");
#elif defined(__sparc__)
# if defined(__arch64__)
#  define TRAP "0x6d"
# else
#  define TRAP "0x10"
# endif
    __asm__ volatile("mov %0, %%o0\n mov 1, %%g1\n ta " TRAP :: "r"(code) : "o0", "g1");
#elif defined(__hexagon__)
    __asm__ volatile("r0 = %0\n r6 = #93\n trap0(#1)" :: "r"(code) : "r0","r6");
#elif defined(__m68k__)
    __asm__ volatile("move.l %0, %%d1\n move.l #1, %%d0\n trap #0" :: "r"(code) : "d0","d1");
#else
#error "No Linux exit sequence for this target"
#endif
    __builtin_unreachable();
}
#endif
