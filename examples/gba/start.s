@ The first thing in a cartridge: 192 bytes that say what it is, and what is done before the program.
@ Bytes 4 to 159 are to be a picture that the console compares with its own before it starts a
@ cartridge. It is not ours to copy, and is left out here: an emulator does not ask for it.
.syntax unified
.arm
.section .header, "ax"
.globl _start
_start:
    b begin
    .space 156
    .ascii "STOGIR BALL\0"      @ its name, 12 bytes
    .ascii "BSTE"               @ and a code
    .ascii "00"
    .byte 0x96
    .space 10
    .byte 0                     @ the check of the bytes from the name on, which tools/gba.py puts here
    .space 2
begin:
    msr cpsr_c, #0xd2           @ a stack for interrupts, then the program's own
    ldr sp, =0x03007fa0
    msr cpsr_c, #0x1f
    ldr sp, =0x03007f00
    bl main
stop:
    b stop
    .ltorg
