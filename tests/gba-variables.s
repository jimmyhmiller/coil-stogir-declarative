@ A program for a cartridge that looks at its variables (examples/gba/start.s, cartridge.ld): the screen is green if
@ they are what they are to be when it starts, and red if not. An emulator's memory is zeros at first, so
@ it spoils them and starts itself again, and looks at them then too (tools/arm.py).
.syntax unified
.arm
.section .text.main, "ax"
.globl main
main:
    ldr r0, =first
    ldr r1, =zeros
    ldr r2, =constant
    ldr r5, =0x03e0             @ green
    ldr r3, [r0]
    ldr r4, =0x12345678
    cmp r3, r4
    ldrbeq r3, [r0, #4]
    cmpeq r3, #0x9a
    ldreq r3, [r0, #8]          @ an address among them
    cmpeq r3, r2
    ldreq r3, [r2]
    ldreq r4, =0xcafe
    cmpeq r3, r4
    movne r5, #0x1f             @ red
    mov r4, #0
1:  ldr r3, [r1, r4]
    cmp r3, #0
    movne r5, #0x1f
    add r4, r4, #4
    cmp r4, #400
    blo 1b
    ldr r6, =0x03006ff0         @ above the variables and below the stack: whether it has been here
    ldr r7, =0x600dbeef
    ldr r3, [r6]
    cmp r3, r7
    beq show
    cmp r5, #0x1f
    beq show
    str r7, [r6]
    mvn r3, #0
    str r3, [r0]
    str r3, [r0, #4]
    str r3, [r0, #8]
    mov r4, #0
2:  str r3, [r1, r4]
    add r4, r4, #4
    cmp r4, #400
    blo 2b
    ldr r3, =_start
    bx r3
show:
    mov r3, #0x05000000
    strh r5, [r3]
    mov r3, #0x04000000
    mov r4, #0
    strh r4, [r3]
3:  b 3b
    .ltorg

.section .rodata.constant, "a"
.balign 4
constant: .word 0xcafe
.section .data.first, "aw"
.balign 4
first: .word 0x12345678
    .byte 0x9a
    .balign 4
    .word constant
.section .bss.zeros, "aw", %nobits
.balign 4
zeros: .space 397               @ which the last of 100 words goes past
