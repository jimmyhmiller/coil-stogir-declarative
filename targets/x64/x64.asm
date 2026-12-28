# x86-64's assembly, as AT&T and Intel write it (lang/asm.coil says how to read this). The operands
# are in Intel's order; AT&T's are those turned about. Of the instructions, what C and Rust programs
# write inline: whole numbers, memory, atomics, the system, and SSE. What is not here (AVX and the
# x87's arithmetic, say) is a located error, not a guess; tests/assembly.py asks LLVM's assembler the
# same of each.

comment "#"
separator ";"
register att "%"
immediate att "$"

# ---- registers. Of a byte's: 16 more is one that can only be named with a REX byte, 32 more one
# that cannot be with one.

names R64 4 gpr = rax 0, rcx 1, rdx 2, rbx 3, rsp 4, rbp 5, rsi 6, rdi 7, r8..r15
names R32 4 gpr = eax 0, ecx 1, edx 2, ebx 3, esp 4, ebp 5, esi 6, edi 7,
    r8d 8, r9d 9, r10d 10, r11d 11, r12d 12, r13d 13, r14d 14, r15d 15
names R16 4 gpr = ax 0, cx 1, dx 2, bx 3, sp 4, bp 5, si 6, di 7,
    r8w 8, r9w 9, r10w 10, r11w 11, r12w 12, r13w 13, r14w 14, r15w 15
names R8 4 gpr = al 0, cl 1, dl 2, bl 3, spl 20, bpl 21, sil 22, dil 23,
    r8b 8, r9b 9, r10b 10, r11b 11, r12b 12, r13b 13, r14b 14, r15b 15, ah 36, ch 37, dh 38, bh 39
names HIGH 4 gpr = ah 0, ch 1, dh 2, bh 3
names XMM 4 simd = xmm0..xmm15
names YMM 4 simd = ymm0..ymm15
names ZMM 4 simd = zmm0..zmm15
names XMM-HIGH 5 simd clobber = xmm16..xmm31
names YMM-HIGH 5 simd clobber = ymm16..ymm31
names ZMM-HIGH 5 simd clobber = zmm16..zmm31
# The byte that is before an instruction for each.
names SEGMENT 8 = es 0x26, cs 0x2e, ss 0x36, ds 0x3e, fs 0x64, gs 0x65
names CONTROL 4 = cr0 0, cr2 2, cr3 3, cr4 4, cr8 8
names COND 4 = o 0, no 1, b 2, c 2, nae 2, ae 3, nb 3, nc 3, e 4, z 4, ne 5, nz 5, be 6, na 6, a 7, nbe 7,
    s 8, ns 9, p 10, pe 10, np 11, po 11, l 12, nge 12, ge 13, nl 13, le 14, ng 14, g 15, nle 15

# ---- operands

constraint r = gpr
constraint q = gpr
constraint R = rax rcx rdx rbx rsi rdi
constraint l = gpr
constraint Q = rax rcx rdx rbx
constraint a = rax
constraint b = rbx
constraint c = rcx
constraint d = rdx
constraint S = rsi
constraint D = rdi
constraint x = simd
constraint v = simd
constraint Yz = xmm0
constraint m = memory
constraint o = memory
constraint i = any symbol
constraint n = any
constraint s = symbol
constraint g = gpr any symbol memory
constraint X = gpr any symbol memory
constraint I = 0..31
constraint J = 0..63
constraint K = -128..127
constraint L = 255..255 65535..65535 4294967295..4294967295
constraint M = 0..3
constraint N = 0..255
constraint O = 0..127
constraint e = -2147483648..2147483647 symbol
constraint Z = 0..4294967295 symbol

written gpr 8 = R8
written gpr 16 = R16
written gpr 32 = R32
written gpr = R64
written b gpr = R8
written h gpr = HIGH
written w gpr = R16
written k gpr = R32
written q gpr = R64
written simd 256 = YMM
written simd 512 = ZMM
written simd = XMM
written x simd = XMM
written t simd = YMM
written g simd = ZMM
memory att "({0})"
memory intel "[{0}]"
symbol att "${0}"
place att "{0}(%rip)"
place intel "[rip + {0}]"

conditions COND
flag "set{1} {b}"
way att "movl ${1}, {k}"
way intel "mov {k}, {1}"
jump "jmp {0}"
known cc flags eflags rflags dirflag fpsr fpcr mxcsr st "st(0)" "st(1)" "st(2)" "st(3)" "st(4)" "st(5)" "st(6)" "st(7)"
    mm0..mm7 k0..k7 tmm0..tmm7

prefix lock 0xf0
prefix rep 0xf3
prefix repe 0xf3
prefix repz 0xf3
prefix repne 0xf2
prefix repnz 0xf2

# ---- whole numbers

inst [Op O A in add 0 0x04, or 1 0x0c, adc 2 0x14, sbb 3 0x1c, and 4 0x24, sub 5 0x2c, xor 6 0x34, cmp 7 0x3c] Op al, i:-128..255 = size 8 A bytes(i, 1)
inst [Op O in add 0, or 1, adc 2, sbb 3, and 4, sub 5, xor 6, cmp 7] Op m:R8/8, i:-128..255 = size 8 0x80 rm(m, O) bytes(i, 1)
inst [Op O in add 0x00, or 0x08, adc 0x10, sbb 0x18, and 0x20, sub 0x28, xor 0x30, cmp 0x38] Op m:R8/8, r:R8 = size 8 O rm(m, r)
inst [Op O in add 0x02, or 0x0a, adc 0x12, sbb 0x1a, and 0x22, sub 0x2a, xor 0x32, cmp 0x3a] Op r:R8, m:R8/8 = size 8 O rm(m, r)
inst [Op O in add 0, or 1, adc 2, sbb 3, and 4, sub 5, xor 6, cmp 7; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z, i:s8 = size Z 0x83 rm(m, O) bytes(i, 1)
# What is the same number of so many bits as one with a sign.
inst [Op O in add 0, or 1, adc 2, sbb 3, and 4, sub 5, xor 6, cmp 7; Z G A B in 16 R16 65408 65535, 32 R32 4294967168 4294967295] Op m:G/Z, i:A..B = size Z 0x83 rm(m, O) bytes(i, 1)
inst [Op A in add 0x05, or 0x0d, adc 0x15, sbb 0x1d, and 0x25, sub 0x2d, xor 0x35, cmp 0x3d] Op ax, i:-32768..65535 = size 16 A bytes(i, 2)
inst [Op O in add 0, or 1, adc 2, sbb 3, and 4, sub 5, xor 6, cmp 7] Op m:R16/16, i:-32768..65535 = size 16 0x81 rm(m, O) bytes(i, 2)
inst [Op A in add 0x05, or 0x0d, adc 0x15, sbb 0x1d, and 0x25, sub 0x2d, xor 0x35, cmp 0x3d] Op eax, i:-2147483648..4294967295 = size 32 A bytes(i, 4)
inst [Op O in add 0, or 1, adc 2, sbb 3, and 4, sub 5, xor 6, cmp 7] Op m:R32/32, i:-2147483648..4294967295 = size 32 0x81 rm(m, O) bytes(i, 4)
inst [Op A in add 0x05, or 0x0d, adc 0x15, sbb 0x1d, and 0x25, sub 0x2d, xor 0x35, cmp 0x3d] Op rax, i:s32 = size 64 A bytes(i, 4)
inst [Op O in add 0, or 1, adc 2, sbb 3, and 4, sub 5, xor 6, cmp 7] Op m:R64/64, i:s32 = size 64 0x81 rm(m, O) bytes(i, 4)
inst [Op O in add 0x01, or 0x09, adc 0x11, sbb 0x19, and 0x21, sub 0x29, xor 0x31, cmp 0x39; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z, r:G = size Z O rm(m, r)
inst [Op O in add 0x03, or 0x0b, adc 0x13, sbb 0x1b, and 0x23, sub 0x2b, xor 0x33, cmp 0x3b; Z G in 16 R16, 32 R32, 64 R64] Op r:G, m:G/Z = size Z O rm(m, r)

inst mov d:R64, c:CONTROL                    = 0x0f 0x20 rm(d, c)
inst mov c:CONTROL, s:R64                    = 0x0f 0x22 rm(s, c)
inst mov m:R8/8, r:R8                        = size 8 0x88 rm(m, r)
inst mov r:R8, m:R8/8                        = size 8 0x8a rm(m, r)
inst [Z G in 16 R16, 32 R32, 64 R64] mov m:G/Z, r:G = size Z 0x89 rm(m, r)
inst [Z G in 16 R16, 32 R32, 64 R64] mov r:G, m:G/Z = size Z 0x8b rm(m, r)
inst mov r:R8, i:-128..255                   = size 8 low(0xb0, r) bytes(i, 1)
inst mov m:/8, i:-128..255                   = size 8 0xc6 rm(m, 0) bytes(i, 1)
inst mov r:R16, i:-32768..65535              = size 16 low(0xb8, r) bytes(i, 2)
inst mov m:/16, i:-32768..65535              = size 16 0xc7 rm(m, 0) bytes(i, 2)
inst mov r:R32, i:-2147483648..4294967295    = size 32 low(0xb8, r) bytes(i, 4)
inst mov m:/32, i:-2147483648..4294967295    = size 32 0xc7 rm(m, 0) bytes(i, 4)
inst mov m:R64/64, i:s32                     = size 64 0xc7 rm(m, 0) bytes(i, 4)
inst [Op in mov, movabs] Op r:R64, i:s64     = size 64 low(0xb8, r) bytes(i, 8)
inst [Op O in movzx 0xb6, movsx 0xbe; Z G in 16 R16, 32 R32, 64 R64] intel Op r:G, m:R8/8 = size Z 0x0f O rm(m, r)
inst [Op O in movzx 0xb7, movsx 0xbf; Z G in 32 R32, 64 R64] intel Op r:G, m:R16/16 = size Z 0x0f O rm(m, r)
inst intel movsxd r:R64, m:R32/32            = size 64 0x63 rm(m, r)
inst [Op O Z G in movzbw 0xb6 16 R16, movzbl 0xb6 32 R32, movzbq 0xb6 64 R64, movsbw 0xbe 16 R16, movsbl 0xbe 32 R32, movsbq 0xbe 64 R64]
     att Op r:G, m:R8/0                      = size Z 0x0f O rm(m, r)
inst [Op O Z G in movzwl 0xb7 32 R32, movzwq 0xb7 64 R64, movswl 0xbf 32 R32, movswq 0xbf 64 R64]
     att Op r:G, m:R16/0                     = size Z 0x0f O rm(m, r)
inst att movslq r:R64, m:R32/0               = size 64 0x63 rm(m, r)
inst [Z G in 16 R16, 32 R32, 64 R64] lea r:G, m:/0 = size Z 0x8d rm(m, r)
inst xchg r:R8, m:R8/8                       = size 8 0x86 rm(m, r)
inst xchg m:/8, r:R8                         = size 8 0x86 rm(m, r)
inst [Z G in 16 R16, 32 R32, 64 R64] xchg r:G, m:G/Z = size Z 0x87 rm(m, r)
inst [Z G in 16 R16, 32 R32, 64 R64] xchg m:/Z, r:G = size Z 0x87 rm(m, r)
inst [Op O in xadd 0xc0, cmpxchg 0xb0] Op m:R8/8, r:R8 = size 8 0x0f O rm(m, r)
inst [Op O in xadd 0xc1, cmpxchg 0xb1; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z, r:G = size Z 0x0f O rm(m, r)
inst cmpxchg8b m:/0                          = 0x0f 0xc7 rm(m, 1)
inst cmpxchg16b m:/0                         = wide 0x0f 0xc7 rm(m, 1)
inst [Op d in inc 0, dec 1] Op m:R8/8        = size 8 0xfe rm(m, d)
inst [Op d in inc 0, dec 1; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z = size Z 0xff rm(m, d)
inst [Op d in not 2, neg 3, mul 4, imul 5, div 6, idiv 7] Op m:R8/8 = size 8 0xf6 rm(m, d)
inst [Op d in not 2, neg 3, mul 4, imul 5, div 6, idiv 7; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z = size Z 0xf7 rm(m, d)
inst [Z G in 16 R16, 32 R32, 64 R64] imul r:G, m:G/Z = size Z 0x0f 0xaf rm(m, r)
inst [Z G in 16 R16, 32 R32, 64 R64] imul r:G, m:G/Z, i:s8 = size Z 0x6b rm(m, r) bytes(i, 1)
inst [Z G in 16 R16, 32 R32, 64 R64] imul r:G, i:s8 = size Z 0x6b rm(r, r) bytes(i, 1)
inst imul r:R32, m:R32/32, i:4294967168..4294967295 = size 32 0x6b rm(m, r) bytes(i, 1)
inst imul r:R32, i:4294967168..4294967295    = size 32 0x6b rm(r, r) bytes(i, 1)
inst imul r:R32, m:R32/32, i:-2147483648..4294967295 = size 32 0x69 rm(m, r) bytes(i, 4)
inst imul r:R64, m:R64/64, i:s32             = size 64 0x69 rm(m, r) bytes(i, 4)
inst imul r:R32, i:-2147483648..4294967295   = size 32 0x69 rm(r, r) bytes(i, 4)
inst imul r:R64, i:s32                       = size 64 0x69 rm(r, r) bytes(i, 4)
inst test al, i:-128..255                    = size 8 0xa8 bytes(i, 1)
inst test m:R8/8, i:-128..255                = size 8 0xf6 rm(m, 0) bytes(i, 1)
inst test ax, i:-32768..65535                = size 16 0xa9 bytes(i, 2)
inst test m:R16/16, i:-32768..65535          = size 16 0xf7 rm(m, 0) bytes(i, 2)
inst test eax, i:-2147483648..4294967295     = size 32 0xa9 bytes(i, 4)
inst test m:R32/32, i:-2147483648..4294967295 = size 32 0xf7 rm(m, 0) bytes(i, 4)
inst test rax, i:s32                         = size 64 0xa9 bytes(i, 4)
inst test m:R64/64, i:s32                    = size 64 0xf7 rm(m, 0) bytes(i, 4)
inst test m:R8/8, r:R8                       = size 8 0x84 rm(m, r)
inst test r:R8, m:/8                         = size 8 0x84 rm(m, r)
inst [Z G in 16 R16, 32 R32, 64 R64] test m:G/Z, r:G = size Z 0x85 rm(m, r)
inst [Z G in 16 R16, 32 R32, 64 R64] test r:G, m:/Z = size Z 0x85 rm(m, r)

inst [Op d in rol 0, ror 1, rcl 2, rcr 3, shl 4, sal 4, shr 5, sar 7] Op m:R8/8 = size 8 0xd0 rm(m, d)
inst [Op d in rol 0, ror 1, rcl 2, rcr 3, shl 4, sal 4, shr 5, sar 7; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z = size Z 0xd1 rm(m, d)
inst [Op d in rol 0, ror 1, rcl 2, rcr 3, shl 4, sal 4, shr 5, sar 7] Op m:R8/8, 1 = size 8 0xd0 rm(m, d)
inst [Op d in rol 0, ror 1, rcl 2, rcr 3, shl 4, sal 4, shr 5, sar 7; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z, 1 = size Z 0xd1 rm(m, d)
inst [Op d in rol 0, ror 1, rcl 2, rcr 3, shl 4, sal 4, shr 5, sar 7] Op m:R8/8, cl = size 8 0xd2 rm(m, d)
inst [Op d in rol 0, ror 1, rcl 2, rcr 3, shl 4, sal 4, shr 5, sar 7; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z, cl = size Z 0xd3 rm(m, d)
inst [Op d in rol 0, ror 1, rcl 2, rcr 3, shl 4, sal 4, shr 5, sar 7] Op m:R8/8, i:u8 = size 8 0xc0 rm(m, d) bytes(i, 1)
inst [Op d in rol 0, ror 1, rcl 2, rcr 3, shl 4, sal 4, shr 5, sar 7; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z, i:u8 = size Z 0xc1 rm(m, d) bytes(i, 1)
inst [Op O in shld 0xa4, shrd 0xac; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z, r:G, i:u8 = size Z 0x0f O rm(m, r) bytes(i, 1)
inst [Op O in shld 0xa5, shrd 0xad; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z, r:G, cl = size Z 0x0f O rm(m, r)
inst [Op O in bt 0xa3, bts 0xab, btr 0xb3, btc 0xbb; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z, r:G = size Z 0x0f O rm(m, r)
inst [Op d in bt 4, bts 5, btr 6, btc 7; Z G in 16 R16, 32 R32, 64 R64] Op m:G/Z, i:u8 = size Z 0x0f 0xba rm(m, d) bytes(i, 1)
inst [Op O in bsf 0xbc, bsr 0xbd; Z G in 16 R16, 32 R32, 64 R64] Op r:G, m:G/Z = size Z 0x0f O rm(m, r)
inst [Op O in tzcnt 0xbc, lzcnt 0xbd, popcnt 0xb8; Z G in 32 R32, 64 R64] Op r:G, m:G/Z = 0xf3 size Z 0x0f O rm(m, r)
inst [Z G in 32 R32, 64 R64] bswap r:G       = size Z 0x0f low(0xc8, r)
inst [Op P in adcx 0x66, adox 0xf3; Z G in 32 R32, 64 R64] Op r:G, m:G/Z = P size Z 0x0f 0x38 0xf6 rm(m, r)
inst crc32 r:R32, m:R8/8                     = 0xf2 size 8 0x0f 0x38 0xf0 rm(m, r)
inst crc32 r:R32, m:R32/32                   = 0xf2 size 32 0x0f 0x38 0xf1 rm(m, r)
inst crc32 r:R64, m:R64/64                   = 0xf2 size 64 0x0f 0x38 0xf1 rm(m, r)
inst [Op d in rdrand 6, rdseed 7; Z G in 16 R16, 32 R32, 64 R64] Op r:G = size Z 0x0f 0xc7 rm(r, d)
inst [Op O in cmovo 0x40, cmovno 0x41, cmovb 0x42, cmovc 0x42, cmovnae 0x42, cmovae 0x43, cmovnb 0x43, cmovnc 0x43, cmove 0x44, cmovz 0x44, cmovne 0x45, cmovnz 0x45,
        cmovbe 0x46, cmovna 0x46, cmova 0x47, cmovnbe 0x47, cmovs 0x48, cmovns 0x49, cmovp 0x4a, cmovpe 0x4a, cmovnp 0x4b, cmovpo 0x4b, cmovl 0x4c, cmovnge 0x4c,
        cmovge 0x4d, cmovnl 0x4d, cmovle 0x4e, cmovng 0x4e, cmovg 0x4f, cmovnle 0x4f;
      Z G in 16 R16, 32 R32, 64 R64] Op r:G, m:G/Z = size Z 0x0f O rm(m, r)
inst [Op O in seto 0x90, setno 0x91, setb 0x92, setc 0x92, setnae 0x92, setae 0x93, setnb 0x93, setnc 0x93, sete 0x94, setz 0x94, setne 0x95, setnz 0x95,
        setbe 0x96, setna 0x96, seta 0x97, setnbe 0x97, sets 0x98, setns 0x99, setp 0x9a, setpe 0x9a, setnp 0x9b, setpo 0x9b, setl 0x9c, setnge 0x9c,
        setge 0x9d, setnl 0x9d, setle 0x9e, setng 0x9e, setg 0x9f, setnle 0x9f] Op m:R8/0 = 0x0f O rm(m, 0)

# ---- control: near first, and further if that does not reach

inst [Op O in jo 0x70, jno 0x71, jb 0x72, jc 0x72, jnae 0x72, jae 0x73, jnb 0x73, jnc 0x73, je 0x74, jz 0x74, jne 0x75, jnz 0x75,
        jbe 0x76, jna 0x76, ja 0x77, jnbe 0x77, js 0x78, jns 0x79, jp 0x7a, jpe 0x7a, jnp 0x7b, jpo 0x7b, jl 0x7c, jnge 0x7c,
        jge 0x7d, jnl 0x7d, jle 0x7e, jng 0x7e, jg 0x7f, jnle 0x7f] Op to:near8 = O bytes(to, 1)
inst [Op O in jo 0x80, jno 0x81, jb 0x82, jc 0x82, jnae 0x82, jae 0x83, jnb 0x83, jnc 0x83, je 0x84, jz 0x84, jne 0x85, jnz 0x85,
        jbe 0x86, jna 0x86, ja 0x87, jnbe 0x87, js 0x88, jns 0x89, jp 0x8a, jpe 0x8a, jnp 0x8b, jpo 0x8b, jl 0x8c, jnge 0x8c,
        jge 0x8d, jnl 0x8d, jle 0x8e, jng 0x8e, jg 0x8f, jnle 0x8f] Op to:near32 = 0x0f O bytes(to, 4)
inst [Op O in jo 0x80, jno 0x81, jb 0x82, jc 0x82, jnae 0x82, jae 0x83, jnb 0x83, jnc 0x83, je 0x84, jz 0x84, jne 0x85, jnz 0x85,
        jbe 0x86, jna 0x86, ja 0x87, jnbe 0x87, js 0x88, jns 0x89, jp 0x8a, jpe 0x8a, jnp 0x8b, jpo 0x8b, jl 0x8c, jnge 0x8c,
        jge 0x8d, jnl 0x8d, jle 0x8e, jng 0x8e, jg 0x8f, jnle 0x8f] Op s:symbol = 0x0f O bytes(s, 4)
inst jmp to:near8                         = 0xeb bytes(to, 1)
inst jmp to:near32                        = 0xe9 bytes(to, 4)
inst jmp s:symbol "@" plt = 0xe9 bytes(s, 4)
inst jmp s:symbol = 0xe9 bytes(s, 4)
inst [Op in jmp, jmpq] att Op "*" m:R64/0 = 0xff rm(m, 4)
inst intel jmp m:R64/64 = 0xff rm(m, 4)
inst call to:near32                       = 0xe8 bytes(to, 4)
inst call s:symbol "@" plt = 0xe8 bytes(s, 4)
inst call s:symbol = 0xe8 bytes(s, 4)
inst att callq to:near32 = 0xe8 bytes(to, 4)
inst att callq s:symbol "@" plt = 0xe8 bytes(s, 4)
inst att callq s:symbol = 0xe8 bytes(s, 4)
inst [Op in call, callq] att Op "*" m:R64/0 = 0xff rm(m, 2)
inst intel call m:R64/64 = 0xff rm(m, 2)
inst ret                    = 0xc3
inst att retq                    = 0xc3
inst ret i:u16              = 0xc2 bytes(i, 2)
inst att retq i:u16              = 0xc2 bytes(i, 2)
inst push r:R64            = low(0x50, r)
inst att pushq r:R64            = low(0x50, r)
inst push i:s8             = 0x6a bytes(i, 1)
inst att pushq i:s8             = 0x6a bytes(i, 1)
inst push i:s32            = 0x68 bytes(i, 4)
inst att pushq i:s32            = 0x68 bytes(i, 4)
inst push m:/64            = 0xff rm(m, 6)
inst att pushq m:/64            = 0xff rm(m, 6)
inst pop r:R64              = low(0x58, r)
inst att popq r:R64              = low(0x58, r)
inst pop m:/64              = 0x8f rm(m, 0)
inst att popq m:/64              = 0x8f rm(m, 0)
inst int i:u8                                = 0xcd bytes(i, 1)

# ---- those with nothing after them

inst [Op O in pushf 0x9c, pushfq 0x9c, popf 0x9d, popfq 0x9d, nop 0x90, hlt 0xf4, cli 0xfa, sti 0xfb, cld 0xfc, std 0xfd, clc 0xf8, stc 0xf9, cmc 0xf5, leave 0xc9, int3 0xcc, sahf 0x9e, lahf 0x9f, cdq 0x99, cwde 0x98, movsb 0xa4, movsd 0xa5, cmpsb 0xa6, stosb 0xaa, lodsb 0xac, scasb 0xae] Op = O
inst [Op O in cltd 0x99, cwtl 0x98, movsl 0xa5, cmpsl 0xa7, stosl 0xab, lodsl 0xad, scasl 0xaf] att Op = O
inst [Op O in cmpsd 0xa7, stosd 0xab, lodsd 0xad, scasd 0xaf] intel Op = O
inst [Op O in cqo 0x99, cdqe 0x98, movsq 0xa5, cmpsq 0xa7, stosq 0xab, lodsq 0xad, scasq 0xaf, iretq 0xcf] Op = size 64 O
inst [Op O in cqto 0x99, cltq 0x98] att Op = size 64 O
inst [Op O in cwd 0x99, cbw 0x98, movsw 0xa5, cmpsw 0xa7, stosw 0xab, lodsw 0xad, scasw 0xaf] Op = size 16 O
inst [Op O in cwtd 0x99, cbtw 0x98] att Op = size 16 O
inst [Op O in syscall 0x05, sysret 0x07, clts 0x06, invd 0x08, wbinvd 0x09, ud2 0x0b, wrmsr 0x30, rdtsc 0x31, rdmsr 0x32, rdpmc 0x33, cpuid 0xa2, emms 0x77] Op = 0x0f O
inst [Op O in xgetbv 0xd0, xsetbv 0xd1, rdtscp 0xf9, swapgs 0xf8, monitor 0xc8, mwait 0xc9, xend 0xd5, xtest 0xd6] Op = 0x0f 0x01 O
inst [Op O in lfence 0xe8, mfence 0xf0, sfence 0xf8] Op = 0x0f 0xae O
inst pause                                   = 0xf3 0x90
inst endbr64                                 = 0xf3 0x0f 0x1e 0xfa
inst vzeroupper                              = 0xc5 0xf8 0x77
inst vzeroall                                = 0xc5 0xfc 0x77
inst [Z G in 16 R16, 32 R32] nop m:G/Z       = size Z 0x0f 0x1f rm(m, 0)

inst [Op O in pushfw 0x9c, popfw 0x9d] Op    = size 16 O
# (AT&T has the two of this in the order Intel does.)
inst intel enter n:u16, l:u8                 = 0xc8 bytes(n, 2) bytes(l, 1)
inst att enter l:u8, n:u16                   = 0xc8 bytes(n, 2) bytes(l, 1)

# ---- the system

inst in al, dx                               = size 8 0xec
inst in ax, dx                               = size 16 0xed
inst in eax, dx                              = size 32 0xed
inst out dx, al                              = size 8 0xee
inst out dx, ax                              = size 16 0xef
inst out dx, eax                             = size 32 0xef
inst [N in in, inb] att N al, (dx)                         = size 8 0xec
inst [N in in, inw] att N ax, (dx)                         = size 16 0xed
inst [N in in, inl] att N eax, (dx)                        = size 32 0xed
inst [N in out, outb] att N (dx), al                        = size 8 0xee
inst [N in out, outw] att N (dx), ax                        = size 16 0xef
inst [N in out, outl] att N (dx), eax                       = size 32 0xef
inst in al, i:u8                             = size 8 0xe4 bytes(i, 1)
inst in eax, i:u8                            = size 32 0xe5 bytes(i, 1)
inst out i:u8, al                            = size 8 0xe6 bytes(i, 1)
inst out i:u8, eax                           = size 32 0xe7 bytes(i, 1)
inst [Op d in rdfsbase 0, rdgsbase 1, wrfsbase 2, wrgsbase 3; Z G in 32 R32, 64 R64] Op r:G = 0xf3 size Z 0x0f 0xae rm(r, d)
inst [Op d in sgdt 0, sidt 1, lgdt 2, lidt 3, invlpg 7] Op m:/0 = 0x0f 0x01 rm(m, d)
inst [Op d in fxsave 0, fxrstor 1, ldmxcsr 2, stmxcsr 3, xsave 4, xrstor 5, clflush 7] Op m:/0 = 0x0f 0xae rm(m, d)
inst [Op d in fxsave64 0, fxrstor64 1, xsave64 4, xrstor64 5] Op m:/0 = wide 0x0f 0xae rm(m, d)
inst [Op d in clwb 6, clflushopt 7] Op m:/0  = 0x66 0x0f 0xae rm(m, d)
inst [Op d in prefetchnta 0, prefetcht0 1, prefetcht1 2, prefetcht2 3] Op m:/0 = 0x0f 0x18 rm(m, d)
inst prefetchw m:/0                          = 0x0f 0x0d rm(m, 1)
inst [Z G in 32 R32, 64 R64] movnti m:/Z, r:G = size Z 0x0f 0xc3 rm(m, r)
# The x87's words that say how it rounds, and its registers of 80 bits.
inst [Op O d in fldcw 0xd9 5, fnstcw 0xd9 7, fldenv 0xd9 4, fnstenv 0xd9 6, fldt 0xdb 5, fstpt 0xdb 7, flds 0xd9 0, fldl 0xdd 0, fsts 0xd9 2, fstps 0xd9 3, fstl 0xdd 2, fstpl 0xdd 3,
        fildl 0xdb 0, fildll 0xdf 5, fistpl 0xdb 3, fistpll 0xdf 7] att Op m:/0 = O rm(m, d)
inst [Op O d in fldcw 0xd9 5, fnstcw 0xd9 7, fldenv 0xd9 4, fnstenv 0xd9 6] intel Op m:/0 = O rm(m, d)
inst [Op O X in fninit 0xdb 0xe3, fnclex 0xdb 0xe2, fld1 0xd9 0xe8, fldz 0xd9 0xee, fabs 0xd9 0xe1, fchs 0xd9 0xe0, fsqrt 0xd9 0xfa, frndint 0xd9 0xfc] Op = O X
inst [Op O d in filds 0xdf 0, fists 0xdf 2, fistl 0xdb 2, fistps 0xdf 3, fisttps 0xdf 1, fisttpl 0xdb 1, fisttpll 0xdd 1, fbld 0xdf 4, fbstp 0xdf 6] att Op m:/0 = O rm(m, d)
inst [Op d in fadds 0, fmuls 1, fcoms 2, fcomps 3, fsubs 4, fsubrs 5, fdivs 6, fdivrs 7] att Op m:/0 = 0xd8 rm(m, d)
inst [Op d in faddl 0, fmull 1, fcoml 2, fcompl 3, fsubl 4, fsubrl 5, fdivl 6, fdivrl 7] att Op m:/0 = 0xdc rm(m, d)
inst [Op d in fiadds 0, fimuls 1, ficoms 2, ficomps 3, fisubs 4, fisubrs 5, fidivs 6, fidivrs 7] att Op m:/0 = 0xde rm(m, d)
inst [Op d in fiaddl 0, fimull 1, ficoml 2, ficompl 3, fisubl 4, fisubrl 5, fidivl 6, fidivrl 7] att Op m:/0 = 0xda rm(m, d)
inst [Op d in fld 0, fst 2, fstp 3; Z O in 32 0xd9, 64 0xdd] intel Op m:/Z = O rm(m, d)
inst [Op d in fadd 0, fmul 1, fcom 2, fcomp 3, fsub 4, fsubr 5, fdiv 6, fdivr 7; Z O in 32 0xd8, 64 0xdc] intel Op m:/Z = O rm(m, d)
inst [Op X in faddp 0xc1, fmulp 0xc9, fsubp 0xe1, fsubrp 0xe9, fdivp 0xf1, fdivrp 0xf9, fcompp 0xd9] att Op = 0xde X
inst [Op X in faddp 0xc1, fmulp 0xc9, fsubp 0xe9, fsubrp 0xe1, fdivp 0xf9, fdivrp 0xf1, fcompp 0xd9] intel Op = 0xde X
inst fnstsw ax                               = 0xdf 0xe0

# ---- SSE: four floats, two doubles, one of either

inst [Op O in addps 0x58, mulps 0x59, subps 0x5c, minps 0x5d, divps 0x5e, maxps 0x5f, sqrtps 0x51] Op d:XMM, m:XMM/128 = 0x0f O rm(m, d)
inst [Op O in addpd 0x58, mulpd 0x59, subpd 0x5c, minpd 0x5d, divpd 0x5e, maxpd 0x5f, sqrtpd 0x51] Op d:XMM, m:XMM/128 = 0x66 0x0f O rm(m, d)
inst [Op O in addss 0x58, mulss 0x59, subss 0x5c, minss 0x5d, divss 0x5e, maxss 0x5f, sqrtss 0x51] Op d:XMM, m:XMM/32 = 0xf3 0x0f O rm(m, d)
inst [Op O in addsd 0x58, mulsd 0x59, subsd 0x5c, minsd 0x5d, divsd 0x5e, maxsd 0x5f, sqrtsd 0x51] Op d:XMM, m:XMM/64 = 0xf2 0x0f O rm(m, d)
inst [Op O in andps 0x54, andnps 0x55, orps 0x56, xorps 0x57, unpcklps 0x14, unpckhps 0x15] Op d:XMM, m:XMM/128 = 0x0f O rm(m, d)
inst [Op O in andpd 0x54, andnpd 0x55, orpd 0x56, xorpd 0x57, unpcklpd 0x14, unpckhpd 0x15] Op d:XMM, m:XMM/128 = 0x66 0x0f O rm(m, d)
inst [Op O in ucomiss 0x2e, comiss 0x2f] Op d:XMM, m:XMM/32 = 0x0f O rm(m, d)
inst [Op O in ucomisd 0x2e, comisd 0x2f] Op d:XMM, m:XMM/64 = 0x66 0x0f O rm(m, d)
inst [Op L in movaps 0x28, movups 0x10] Op d:XMM, m:XMM/128 = 0x0f L rm(m, d)
inst [Op L in movaps 0x29, movups 0x11, movntps 0x2b] Op m:/128, s:XMM = 0x0f L rm(m, s)
inst [Op L in movapd 0x28, movupd 0x10, movdqa 0x6f] Op d:XMM, m:XMM/128 = 0x66 0x0f L rm(m, d)
inst [Op L in movapd 0x29, movupd 0x11, movdqa 0x7f, movntdq 0xe7, movntpd 0x2b] Op m:/128, s:XMM = 0x66 0x0f L rm(m, s)
inst movdqu d:XMM, m:XMM/128                 = 0xf3 0x0f 0x6f rm(m, d)
inst movdqu m:/128, s:XMM                    = 0xf3 0x0f 0x7f rm(m, s)
inst movss d:XMM, m:XMM/32                   = 0xf3 0x0f 0x10 rm(m, d)
inst movss m:/32, s:XMM                      = 0xf3 0x0f 0x11 rm(m, s)
inst movsd d:XMM, m:XMM/64                   = 0xf2 0x0f 0x10 rm(m, d)
inst movsd m:/64, s:XMM                      = 0xf2 0x0f 0x11 rm(m, s)
inst movd d:XMM, m:R32/32                    = 0x66 0x0f 0x6e rm(m, d)
inst movd m:R32/32, s:XMM                    = 0x66 0x0f 0x7e rm(m, s)
inst movq d:XMM, m:XMM/64                    = 0xf3 0x0f 0x7e rm(m, d)
inst movq m:/64, s:XMM                       = 0x66 0x0f 0xd6 rm(m, s)
inst [Op in movq, movd] Op d:XMM, r:R64      = 0x66 wide 0x0f 0x6e rm(r, d)
inst [Op in movq, movd] Op r:R64, s:XMM      = 0x66 wide 0x0f 0x7e rm(r, s)
inst [Op P in cvtsi2ss 0xf3, cvtsi2sd 0xf2; Z G in 32 R32, 64 R64] Op d:XMM, r:G = P size Z 0x0f 0x2a rm(r, d)
inst [Op P Z in cvtsi2ssl 0xf3 32, cvtsi2ssq 0xf3 64, cvtsi2sdl 0xf2 32, cvtsi2sdq 0xf2 64] att Op d:XMM, m:/0 = P size Z 0x0f 0x2a rm(m, d)
inst [Op P Z in cvtsi2ss 0xf3 32, cvtsi2ss 0xf3 64, cvtsi2sd 0xf2 32, cvtsi2sd 0xf2 64] intel Op d:XMM, m:/Z = P size Z 0x0f 0x2a rm(m, d)
inst [Op P O k in cvttss2si 0xf3 0x2c 32, cvtss2si 0xf3 0x2d 32, cvttsd2si 0xf2 0x2c 64, cvtsd2si 0xf2 0x2d 64; Z G in 32 R32, 64 R64] Op r:G, m:XMM/k = P size Z 0x0f O rm(m, r)
inst cvtss2sd d:XMM, m:XMM/32                = 0xf3 0x0f 0x5a rm(m, d)
inst cvtsd2ss d:XMM, m:XMM/64                = 0xf2 0x0f 0x5a rm(m, d)
inst cvtdq2ps d:XMM, m:XMM/128               = 0x0f 0x5b rm(m, d)
inst cvttps2dq d:XMM, m:XMM/128              = 0xf3 0x0f 0x5b rm(m, d)
inst shufps d:XMM, m:XMM/128, i:u8           = 0x0f 0xc6 rm(m, d) bytes(i, 1)
inst shufpd d:XMM, m:XMM/128, i:u8           = 0x66 0x0f 0xc6 rm(m, d) bytes(i, 1)
inst movmskps r:R32, s:XMM                   = 0x0f 0x50 rm(s, r)
inst movmskpd r:R32, s:XMM                   = 0x66 0x0f 0x50 rm(s, r)

# ---- SSE: whole numbers

inst [Op O in pxor 0xef, por 0xeb, pand 0xdb, pandn 0xdf, paddb 0xfc, paddw 0xfd, paddd 0xfe, paddq 0xd4, psubb 0xf8, psubw 0xf9, psubd 0xfa, psubq 0xfb,
        pmuludq 0xf4, pmullw 0xd5, pmulhw 0xe5, pmulhuw 0xe4, pmaddwd 0xf5, psadbw 0xf6, pcmpeqb 0x74, pcmpeqw 0x75, pcmpeqd 0x76, pcmpgtb 0x64, pcmpgtw 0x65, pcmpgtd 0x66,
        punpcklbw 0x60, punpcklwd 0x61, punpckldq 0x62, punpcklqdq 0x6c, punpckhbw 0x68, punpckhwd 0x69, punpckhdq 0x6a, punpckhqdq 0x6d,
        packuswb 0x67, packsswb 0x63, packssdw 0x6b, pminub 0xda, pmaxub 0xde, pminsw 0xea, pmaxsw 0xee, pavgb 0xe0, pavgw 0xe3,
        psllw 0xf1, pslld 0xf2, psllq 0xf3, psrlw 0xd1, psrld 0xd2, psrlq 0xd3, psraw 0xe1, psrad 0xe2]
     Op d:XMM, m:XMM/128                     = 0x66 0x0f O rm(m, d)
inst [Op O n in psllw 0x71 6, pslld 0x72 6, psllq 0x73 6, psrlw 0x71 2, psrld 0x72 2, psrlq 0x73 2, psraw 0x71 4, psrad 0x72 4, pslldq 0x73 7, psrldq 0x73 3]
     Op d:XMM, i:u8                          = 0x66 0x0f O rm(d, n) bytes(i, 1)
inst [Op O in pshufb 0x00, pmulld 0x40, ptest 0x17, pcmpeqq 0x29, pcmpgtq 0x37, pminsd 0x39, pminud 0x3b, pmaxsd 0x3d, pmaxud 0x3f,
        aesimc 0xdb, aesenc 0xdc, aesenclast 0xdd, aesdec 0xde, aesdeclast 0xdf]
     Op d:XMM, m:XMM/128                     = 0x66 0x0f 0x38 O rm(m, d)
inst [Op P in pshufd 0x66, pshuflw 0xf2, pshufhw 0xf3] Op d:XMM, m:XMM/128, i:u8 = P 0x0f 0x70 rm(m, d) bytes(i, 1)
inst [Op O in palignr 0x0f, pclmulqdq 0x44, aeskeygenassist 0xdf, pblendw 0x0e, roundps 0x08, roundpd 0x09] Op d:XMM, m:XMM/128, i:u8 = 0x66 0x0f 0x3a O rm(m, d) bytes(i, 1)
inst [Op O k in roundss 0x0a 32, roundsd 0x0b 64] Op d:XMM, m:XMM/k, i:u8 = 0x66 0x0f 0x3a O rm(m, d) bytes(i, 1)
inst [Op O in pextrb 0x14, pextrw 0x15] Op m:/0, s:XMM, i:u8 = 0x66 0x0f 0x3a O rm(m, s) bytes(i, 1)
inst [Z G in 32 R32, 64 R64] pextrb r:G, s:XMM, i:u8 = 0x66 0x0f 0x3a 0x14 rm(r, s) bytes(i, 1)
inst [Z G in 32 R32, 64 R64] pextrw r:G, s:XMM, i:u8 = 0x66 0x0f 0xc5 rm(s, r) bytes(i, 1)
inst [Z G in 32 R32, 64 R64] pinsrb d:XMM, r:G, i:u8 = 0x66 0x0f 0x3a 0x20 rm(r, d) bytes(i, 1)
inst pinsrb d:XMM, m:/8, i:u8                = 0x66 0x0f 0x3a 0x20 rm(m, d) bytes(i, 1)
inst [Z G in 32 R32, 64 R64] pinsrw d:XMM, r:G, i:u8 = 0x66 0x0f 0xc4 rm(r, d) bytes(i, 1)
inst pinsrw d:XMM, m:/16, i:u8               = 0x66 0x0f 0xc4 rm(m, d) bytes(i, 1)
inst pextrd m:R32/32, s:XMM, i:u8            = 0x66 0x0f 0x3a 0x16 rm(m, s) bytes(i, 1)
inst pextrq m:R64/64, s:XMM, i:u8            = 0x66 wide 0x0f 0x3a 0x16 rm(m, s) bytes(i, 1)
inst pinsrd d:XMM, m:R32/32, i:u8            = 0x66 0x0f 0x3a 0x22 rm(m, d) bytes(i, 1)
inst pinsrq d:XMM, m:R64/64, i:u8            = 0x66 wide 0x0f 0x3a 0x22 rm(m, d) bytes(i, 1)
inst pmovmskb r:R32, s:XMM                   = 0x66 0x0f 0xd7 rm(s, r)
inst [Op O in sha256rnds2 0xcb, sha256msg1 0xcc, sha256msg2 0xcd] Op d:XMM, m:XMM/128 = 0x0f 0x38 O rm(m, d)
inst sha256rnds2 d:XMM, m:XMM/128, xmm0      = 0x0f 0x38 0xcb rm(m, d)
