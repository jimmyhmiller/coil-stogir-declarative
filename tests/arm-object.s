@ Calls what tests/output.coil makes for ARM, linked by a linker, and reads its data
@ (tools/arm.py). It ends with 0, or with the number of the first of these that is wrong.
@ A number of 64 bits is in two registers, the low half first.
.syntax unified
.arch armv4t
.arm
.text
.globl _start

.macro is reg, value, number
  ldr r12, =\value
  cmp \reg, r12
  movne r0, #\number
  bne out
.endm

_start:
  mov r0, #40
  mov r1, #0
  mov r2, #2
  mov r3, #0
  bl sum                      @ by its name
  is r0, 126, 1            @ (a + b) * 3
  is r1, 0, 2
  mov r0, #0xF0000000         @ its carry
  mov r1, #1
  mov r2, #0x20000000
  mov r3, #1
  bl sum_alias                @ by an alias
  is r0, 0x30000000, 3
  is r1, 9, 4
  mov r0, #10
  mov r1, #0
  bl triangle
  is r0, 55, 5
  ldr r5, =refs               @ pointers in data that may be written, with what is added to them
  ldr r4, [r5]
  ldrb r4, [r4]
  is r4, 'd', 6
  mov r0, #5
  mov r1, #0
  mov r2, #6
  mov r3, #0
  ldr r12, [r5, #4]
  mov lr, pc
  bx r12
  is r0, 33, 7
  ldr r5, =fixed_refs         @ and in data that may not
  tst r5, #63
  movne r0, #8
  bne out
  ldr r4, [r5]
  ldrb r4, [r4]
  is r4, 'b', 9
  ldr r4, [r5, #4]
  ldr r5, =sum
  cmp r4, r5
  movne r0, #10
  bne out
  ldr r0, =cell               @ a call from one of its functions to another
  mov r1, #0
  mov r2, #9
  mov r3, #0
  bl update
  is r0, 18, 11
  ldr r4, =cell
  ldr r4, [r4]
  is r4, 18, 12
  mov r0, #0
out:
  mov r7, #1
  svc #0
.ltorg
.data
cell: .word -3
