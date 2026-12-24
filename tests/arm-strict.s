@ Runs a program of tests/arm-run.coil on a board (QEMU's versatilepb, an ARM926) that refuses a
@ word at no multiple of its size, where the processors that code is made for read something else and
@ an emulator of Linux programs reads the word. The case that did it is reported as a wrong one.
.syntax unified
.arch armv5te
.arm
.text
.globl strict
strict:
    ldr sp, =0x7ff0000           @ of 128 MB
    adr r0, vectors
    mov r1, #0
    ldmia r0!, {r2-r9}
    stmia r1!, {r2-r9}
    ldmia r0!, {r2-r9}
    stmia r1!, {r2-r9}
    mrc p15, 0, r0, c1, c0, 0
    orr r0, r0, #2                  @ alignment faults
    mcr p15, 0, r0, c1, c0, 0
    msr cpsr_c, #0xdf               @ the program has a stack pointer of its own
    ldr sp, =0x7f00000
    b _start
vectors:
    .rept 8
    ldr pc, [pc, #24]
    .endr
    .word lost, lost, service, lost, misplaced, lost, lost, lost

@ As Linux: r7 is 4, to write r2 bytes at r1, or 1, to stop.
service:
    push {r1, r2, r3, r12, lr}
    cmp r7, #4
    bne stop
    ldr r3, =0x101f1000             @ the serial port
1:  subs r2, r2, #1
    ldrbpl r12, [r1], #1
    strbpl r12, [r3]
    bpl 1b
    ldm sp!, {r1, r2, r3, r12, pc}^
stop:
    mov r0, #0x18
    ldr r1, =0x20026
    svc #0x123456

@ Go on as if the function had returned with the caller's registers spoilt.
misplaced:
    msr cpsr_c, #0xdf
    mov r4, #0
    b returned

lost:
    mov r0, #0x18
    ldr r1, =0x20023
    svc #0x123456
.ltorg
