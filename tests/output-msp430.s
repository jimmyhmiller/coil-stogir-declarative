/* Unsigned low 64 bits of a 64x64 product. LLVM's MSP430 builtin
   convention passes two words in r8..r11 and r12..r15, low limb first.
   Supply this compiler runtime operation for the freestanding test. */
.text
.global __mspabi_mpyll
.type __mspabi_mpyll,@function
__mspabi_mpyll:
    push r4
    push r5
    push r6
    push r7
    push r8
    push r9
    push r10
    push r11
    clr r4
    clr r5
    clr r6
    clr r7
.Lmore:
    clrc
    rrc r15
    rrc r14
    rrc r13
    rrc r12
    jnc .Lnext
    add r8,r4
    addc r9,r5
    addc r10,r6
    addc r11,r7
.Lnext:
    rla r8
    rlc r9
    rlc r10
    rlc r11
    tst r12
    jne .Lmore
    tst r13
    jne .Lmore
    tst r14
    jne .Lmore
    tst r15
    jne .Lmore
    mov r4,r12
    mov r5,r13
    mov r6,r14
    mov r7,r15
    pop r11
    pop r10
    pop r9
    pop r8
    pop r7
    pop r6
    pop r5
    pop r4
    ret
.size __mspabi_mpyll, .-__mspabi_mpyll
