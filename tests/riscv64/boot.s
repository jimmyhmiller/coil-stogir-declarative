# The start of a program with no system under it, on QEMU's `virt` machine: a stack, floating
# point turned on and a thread pointer, then `_start`. The `exit` system call ends the machine
# with that code; any other trap ends it with 200 and what the trap was.
.section .text.boot, "ax"
.globl boot
boot:
    la sp, stack_top
    li t0, 0x6000
    csrs mstatus, t0
    la t0, trap
    csrw mtvec, t0
    la tp, __tdata
    j _start
.balign 4
trap:
    csrr t0, mcause
    li t1, 11
    beq t0, t1, 1f
    addi a0, t0, 200
1:  slli a0, a0, 16
    li t1, 0x3333
    or a0, a0, t1
    li t0, 0x100000
    sw a0, 0(t0)
2:  j 2b
