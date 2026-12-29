# AArch64's assembly, as LLVM and GNU's assembler have it (lang/asm.coil says how to read this).
# Of the instructions, what C and Rust programs write inline: whole numbers, memory, atomics, the
# system, floating point, and the common ones for vectors. What is not here is a located error, not
# a guess; tests/assembly.py asks LLVM's assembler the same of each.

comment macho ";"
comment "//"
separator macho "%%"
separator ";"
immediate "#"
# Directives that only say what the assembler may be given.
ignore ".arch"
ignore ".arch_extension"
ignore ".cpu"

# ---- registers, by what an instruction may have where it says one

names X 5 gpr = x0..x30, xzr 31, fp 29, lr 30, ip0 16, ip1 17
names W 5 gpr = w0..w30, wzr 31
names XSP 5 gpr = x0..x30, sp 31, fp 29, lr 30
names WSP 5 gpr = w0..w30, wsp 31
# The first of a pair that `casp` compares.
names XEVEN 5 = x0 0, x2 2, x4 4, x6 6, x8 8, x10 10, x12 12, x14 14, x16 16, x18 18, x20 20, x22 22, x24 24, x26 26, x28 28
names WEVEN 5 = w0 0, w2 2, w4 4, w6 6, w8 8, w10 10, w12 12, w14 14, w16 16, w18 18, w20 20, w22 22, w24 24, w26 26, w28 28
names V 5 simd = v0..v31
names Q 5 simd = q0..q31
names D 5 simd = d0..d31
names S 5 simd = s0..s31
names H 5 simd = h0..h31
names B 5 simd = b0..b31
zero 31

names COND 4 = eq 0, ne 1, cs 2, hs 2, cc 3, lo 3, mi 4, pl 5, vs 6, vc 7, hi 8, ls 9, ge 10, lt 11, gt 12, le 13, al 14, nv 15
names SHIFT 2 = lsl 0, lsr 1, asr 2
names LOGICAL 2 = lsl 0, lsr 1, asr 2, ror 3
names EXTEND 3 = uxtb 0, uxth 1, uxtw 2, sxtb 4, sxth 5, sxtw 6
names WHOLE 3 = uxtx 3, sxtx 7, lsl 3
names NARROW 3 = uxtw 2, sxtw 6
names BARRIER 4 = oshld 1, oshst 2, osh 3, nshld 5, nshst 6, nsh 7, ishld 9, ishst 10, ish 11, ld 13, st 14, sy 15
names PREFETCH 5 = pldl1keep 0, pldl1strm 1, pldl2keep 2, pldl2strm 3, pldl3keep 4, pldl3strm 5,
    plil1keep 8, plil1strm 9, plil2keep 10, plil2strm 11, plil3keep 12, plil3strm 13,
    pstl1keep 16, pstl1strm 17, pstl2keep 18, pstl2strm 19, pstl3keep 20, pstl3strm 21
# One bit of op0, then op1, CRn, CRm and op2.
names SYSTEM 15 = nzcv 0x5a10, daif 0x5a11, fpcr 0x5a20, fpsr 0x5a21, tpidr_el0 0x5e82,
    tpidrro_el0 0x5e83, cntfrq_el0 0x5f00, pmccntr_el0 0x5ce8, sctlr_el1 0x4080, ttbr0_el1 0x4100,
    ttbr1_el1 0x4101, tcr_el1 0x4102, spsr_el1 0x4200, elr_el1 0x4201, sp_el0 0x4208,
    esr_el1 0x4290, far_el1 0x4300, mair_el1 0x4510, vbar_el1 0x4600, tpidr_el1 0x4684
# Those that are only read.
names FIXED 15 = cntpct_el0 0x5f01, cntvct_el0 0x5f02, cntvctss_el0 0x5f06, ctr_el0 0x5801, dczid_el0 0x5807,
    midr_el1 0x4000, mpidr_el1 0x4005, id_aa64pfr0_el1 0x4020, id_aa64pfr1_el1 0x4021, id_aa64isar0_el1 0x4030,
    id_aa64isar1_el1 0x4031, id_aa64mmfr0_el1 0x4038, id_aa64mmfr1_el1 0x4039, currentel 0x4212
names CACHE 14 = ivac 0x3b1, isw 0x3b2, csw 0x3d2, cisw 0x3f2, zva 0x1ba1, cvac 0x1bd1, cvau 0x1bd9, civac 0x1bf1
names CODE 14 = ialluis 0x388, iallu 0x3a8
names BUFFERS 14 = vmalle1is 0x418, vmalle1 0x438

# ---- operands

constraint r = gpr
constraint w = simd
constraint x = simd 0..15
constraint y = simd 0..7
constraint m = memory
constraint o = memory
constraint Q = memory
constraint Ump = memory
constraint i = any symbol
constraint n = any
constraint s = symbol
constraint S = symbol
constraint g = gpr any symbol memory
constraint X = gpr any symbol memory
constraint I = 0..4095
constraint J = -4095..-1
constraint K = bitmask32
constraint L = bitmask64
constraint M = any
constraint N = any
constraint Z = zero
constraint z = zero

written gpr = X
written w gpr = W
written x gpr = X
written simd = V
written b simd = B
written h simd = H
written s simd = S
written d simd = D
written q simd = Q
memory "[{0}]"

conditions COND
flag "cset {w}, {1}"
way "mov {w}, #{1}"
jump "b {0}"
# As a call does.
overwritten x30
known cc nzcv ffr p0..p15 z0..z31 vg za

# ---- whole numbers

inst [F R P in 1 X XSP, 0 W WSP; Op k in add 0, sub 1]
     Op d:P, n:P, i:u12                      = F k 0 100010 0 i n d
inst [F R P in 1 X XSP, 0 W WSP; Op k in add 0, sub 1]
     Op d:P, n:P, i:u12*4096                 = F k 0 100010 1 i n d
inst [F R P in 1 X XSP, 0 W WSP; Op k in add 0, sub 1]
     Op d:P, n:P, i:u12, lsl 12              = F k 0 100010 1 i n d
inst [F R P in 1 X XSP, 0 W WSP; Op k in adds 0, subs 1]
     Op d:R, n:P, i:u12                      = F k 1 100010 0 i n d
inst [F R P in 1 X XSP, 0 W WSP; Op k in adds 0, subs 1]
     Op d:R, n:P, i:u12*4096                 = F k 1 100010 1 i n d
inst [F P in 1 XSP, 0 WSP; Op k in cmn 0, cmp 1] Op n:P, i:u12       = F k 1 100010 0 i n 11111
inst [F P in 1 XSP, 0 WSP; Op k in cmn 0, cmp 1] Op n:P, i:u12*4096  = F k 1 100010 1 i n 11111
inst [Op k f in add 0 0, sub 1 0, adds 0 1, subs 1 1; F R in 1 X, 0 W] Op d:R, n:R, m:R  = F k f 01011 00 0 m 000000 n d
inst [Op k f in add 0 0, sub 1 0, adds 0 1, subs 1 1] Op d:X, n:X, m:X, h:SHIFT s:u6     = 1 k f 01011 h 0 m s n d
inst [Op k f in add 0 0, sub 1 0, adds 0 1, subs 1 1] Op d:W, n:W, m:W, h:SHIFT s:u5     = 0 k f 01011 h 0 m 0 s n d
inst [Op k in add 0, sub 1] Op d:XSP, n:XSP, m:X               = 1 k 0 01011 00 1 m 011 000 n d
inst [Op k in add 0, sub 1] Op d:XSP, n:XSP, m:W, e:EXTEND     = 1 k 0 01011 00 1 m e 000 n d
inst [Op k in add 0, sub 1] Op d:XSP, n:XSP, m:W, e:EXTEND s:0..4 = 1 k 0 01011 00 1 m e s[2:0] n d
inst [Op k in add 0, sub 1] Op d:XSP, n:XSP, m:X, e:WHOLE s:0..4 = 1 k 0 01011 00 1 m e s[2:0] n d
inst [Op k in add 0, sub 1] Op d:WSP, n:WSP, m:W, e:EXTEND     = 0 k 0 01011 00 1 m e 000 n d
inst [Op k in cmn 0, cmp 1; F R in 1 X, 0 W] Op n:R, m:R       = F k 1 01011 00 0 m 000000 n 11111
inst [Op k in cmn 0, cmp 1] Op n:X, m:X, h:SHIFT s:u6          = 1 k 1 01011 h 0 m s n 11111
inst [Op k in cmn 0, cmp 1] Op n:W, m:W, h:SHIFT s:u5          = 0 k 1 01011 h 0 m 0 s n 11111
inst [Op k in cmn 0, cmp 1] Op n:XSP, m:X                      = 1 k 1 01011 00 1 m 011 000 n 11111
inst [Op k in cmn 0, cmp 1] Op n:XSP, m:W, e:EXTEND            = 1 k 1 01011 00 1 m e 000 n 11111
inst [Op f in neg 0, negs 1; F R in 1 X, 0 W] Op d:R, m:R      = F 1 f 01011 00 0 m 000000 11111 d
inst [Op f in neg 0, negs 1] Op d:X, m:X, h:SHIFT s:u6         = 1 1 f 01011 h 0 m s 11111 d
inst [Op k f in adc 0 0, sbc 1 0, adcs 0 1, sbcs 1 1; F R in 1 X, 0 W] Op d:R, n:R, m:R = F k f 11010000 m 000000 n d
inst [Op f in ngc 0, ngcs 1; F R in 1 X, 0 W] Op d:R, m:R      = F 1 f 11010000 m 000000 11111 d

inst [Op k v in and 00 0, bic 00 1, orr 01 0, orn 01 1, eor 10 0, eon 10 1, ands 11 0, bics 11 1; F R in 1 X, 0 W]
     Op d:R, n:R, m:R                        = F k 01010 00 v m 000000 n d
inst [Op k v in and 00 0, bic 00 1, orr 01 0, orn 01 1, eor 10 0, eon 10 1, ands 11 0, bics 11 1]
     Op d:X, n:X, m:X, h:LOGICAL s:u6        = 1 k 01010 h v m s n d
inst [Op k v in and 00 0, bic 00 1, orr 01 0, orn 01 1, eor 10 0, eon 10 1, ands 11 0, bics 11 1]
     Op d:W, n:W, m:W, h:LOGICAL s:u5        = 0 k 01010 h v m 0 s n d
inst [Op k in and 00, orr 01, eor 10] Op d:XSP, n:X, i:bitmask64  = 1 k 100100 i n d
inst [Op k in and 00, orr 01, eor 10] Op d:WSP, n:W, i:bitmask32  = 0 k 100100 i n d
inst ands d:X, n:X, i:bitmask64              = 1 11 100100 i n d
inst ands d:W, n:W, i:bitmask32              = 0 11 100100 i n d
inst tst n:X, i:bitmask64                    = 1 11 100100 i n 11111
inst tst n:W, i:bitmask32                    = 0 11 100100 i n 11111
inst [F R in 1 X, 0 W] tst n:R, m:R          = F 11 01010 00 0 m 000000 n 11111
inst [F R in 1 X, 0 W] mvn d:R, m:R          = F 01 01010 00 1 m 000000 11111 d

inst [F R in 1 X, 0 W] mov d:R, m:R          = F 01 01010 00 0 m 000000 11111 d
inst [F P in 1 XSP, 0 WSP] mov d:P, n:P      = F 00 100010 0 000000000000 n d
inst mov d:X, i:wide64                       = 1 10 100101 i d
inst mov d:W, i:wide32                       = 0 10 100101 i d
inst mov d:X, i:wide-not64                   = 1 00 100101 i d
inst mov d:W, i:wide-not32                   = 0 00 100101 i d
inst mov d:XSP, i:bitmask64                  = 1 01 100100 i 11111 d
inst mov d:WSP, i:bitmask32                  = 0 01 100100 i 11111 d
inst [Op k in movn 00, movz 10, movk 11; F R in 1 X, 0 W] Op d:R, i:u16  = F k 100101 00 i d
inst [Op k in movn 00, movz 10, movk 11; H s in 00 0, 01 16, 10 32, 11 48] Op d:X, i:u16, lsl s = 1 k 100101 H i d
inst [Op k in movn 00, movz 10, movk 11; H s in 00 0, 01 16] Op d:W, i:u16, lsl s = 0 k 100101 H i d
inst adr d:X, to:near21                      = 0 to[1:0] 10000 to[20:2] d
inst adrp d:X, s:symbol "@PAGE"              = 1 00 10000 0{19} d fix R-PAGE21
inst adrp d:X, s:symbol "@GOTPAGE"           = 1 00 10000 0{19} d fix R-GOT-PAGE21
inst adrp d:X, ":got:" s:symbol              = 1 00 10000 0{19} d fix R-GOT-PAGE21
inst adrp d:X, s:symbol                      = 1 00 10000 0{19} d fix elf 275
inst add d:XSP, n:XSP, s:symbol "@PAGEOFF"   = 1 0 0 100010 0 0{12} n d fix R-PAGEOFF12
inst add d:XSP, n:XSP, ":lo12:" s:symbol     = 1 0 0 100010 0 0{12} n d fix elf 277

inst [Op k in lsl 00, lsr 01, asr 10, ror 11; F R in 1 X, 0 W] Op d:R, n:R, m:R = F 0 0 11010110 m 0010 k n d
inst [Op k in lslv 00, lsrv 01, asrv 10, rorv 11; F R in 1 X, 0 W] Op d:R, n:R, m:R = F 0 0 11010110 m 0010 k n d
inst lsl d:X, n:X, s:u6                      = 1 10 100110 1 (64 - s)[5:0] (63 - s)[5:0] n d
inst lsl d:W, n:W, s:u5                      = 0 10 100110 0 0 (32 - s)[4:0] 0 (31 - s)[4:0] n d
inst [Op k in lsr 10, asr 00] Op d:X, n:X, s:u6 = 1 k 100110 1 s 111111 n d
inst [Op k in lsr 10, asr 00] Op d:W, n:W, s:u5 = 0 k 100110 0 0 s 011111 n d
inst ror d:X, n:X, s:u6                      = 1 00 100111 1 0 n s n d
inst ror d:W, n:W, s:u5                      = 0 00 100111 0 0 n 0 s n d
inst extr d:X, n:X, m:X, s:u6                = 1 00 100111 1 0 m s n d
inst extr d:W, n:W, m:W, s:u5                = 0 00 100111 0 0 m 0 s n d
inst [Op k in sbfm 00, bfm 01, ubfm 10] Op d:X, n:X, r:u6, s:u6     = 1 k 100110 1 r s n d
inst [Op k in sbfm 00, bfm 01, ubfm 10] Op d:W, n:W, r:u5, s:u5     = 0 k 100110 0 0 r 0 s n d
inst [Op k in sbfx 00, bfxil 01, ubfx 10] Op d:X, n:X, l:u6, w:1..64 after l = 1 k 100110 1 l (l + w - 1)[5:0] n d
inst [Op k in sbfx 00, bfxil 01, ubfx 10] Op d:W, n:W, l:u5, w:1..32 after l = 0 k 100110 0 0 l 0 (l + w - 1)[4:0] n d
inst [Op k in sbfiz 00, bfi 01, ubfiz 10] Op d:X, n:X, l:u6, w:1..64 after l = 1 k 100110 1 (64 - l)[5:0] (w - 1)[5:0] n d
inst [Op k in sbfiz 00, bfi 01, ubfiz 10] Op d:W, n:W, l:u5, w:1..32 after l = 0 k 100110 0 0 (32 - l)[4:0] 0 (w - 1)[4:0] n d
inst [Op k s in sxtb 00 000111, sxth 00 001111, uxtb 10 000111, uxth 10 001111] Op d:W, n:W = 0 k 100110 0 000000 s n d
inst [Op s in sxtb 000111, sxth 001111, sxtw 011111] Op d:X, n:W    = 1 00 100110 1 000000 s n d
inst [Op k in rbit 000000, rev16 000001, clz 000100, cls 000101; F R in 1 X, 0 W] Op d:R, n:R = F 1 0 11010110 00000 k n d
inst rev d:X, n:X                            = 1 1 0 11010110 00000 000011 n d
inst rev d:W, n:W                            = 0 1 0 11010110 00000 000010 n d
inst rev32 d:X, n:X                          = 1 1 0 11010110 00000 000010 n d

inst [Op o in madd 0, msub 1; F R in 1 X, 0 W] Op d:R, n:R, m:R, a:R  = F 00 11011 000 m o a n d
inst [Op o in mul 0, mneg 1; F R in 1 X, 0 W] Op d:R, n:R, m:R        = F 00 11011 000 m o 11111 n d
inst [Op u o in smaddl 0 0, smsubl 0 1, umaddl 1 0, umsubl 1 1] Op d:X, n:W, m:W, a:X = 1 00 11011 u 01 m o a n d
inst [Op u in smull 0, umull 1] Op d:X, n:W, m:W                      = 1 00 11011 u 01 m 0 11111 n d
inst [Op u in smulh 0, umulh 1] Op d:X, n:X, m:X                      = 1 00 11011 u 10 m 0 11111 n d
inst [Op o in udiv 0, sdiv 1; F R in 1 X, 0 W] Op d:R, n:R, m:R       = F 0 0 11010110 m 00001 o n d
inst [Op k o in csel 0 0, csinc 0 1, csinv 1 0, csneg 1 1; F R in 1 X, 0 W] Op d:R, n:R, m:R, c:COND = F k 0 11010100 m c 0 o n d
inst [Op k o in cset 0 1, csetm 1 0; F R in 1 X, 0 W] Op d:R, c:COND  = F k 0 11010100 11111 c[3:1] (1 - c)[0:0] 0 o 11111 d
inst [Op k o in cinc 0 1, cinv 1 0, cneg 1 1; F R in 1 X, 0 W] Op d:R, n:R, c:COND = F k 0 11010100 n c[3:1] (1 - c)[0:0] 0 o n d
inst [Op k in ccmn 0, ccmp 1; F R in 1 X, 0 W] Op n:R, m:R, f:u4, c:COND  = F k 1 11010010 m c 0 0 n 0 f
inst [Op k in ccmn 0, ccmp 1; F R in 1 X, 0 W] Op n:R, i:u5, f:u4, c:COND = F k 1 11010010 i c 1 0 n 0 f
inst [Op c z in crc32b 0 00, crc32h 0 01, crc32w 0 10, crc32cb 1 00, crc32ch 1 01, crc32cw 1 10] Op d:W, n:W, m:W = 0 0 0 11010110 m 010 c z n d
inst [Op c in crc32x 0, crc32cx 1] Op d:W, n:W, m:X                   = 1 0 0 11010110 m 010 c 11 n d

# ---- control

inst [Op k in b 0, bl 1] Op to:near26*4      = k 00101 to
inst [Op k in b 0, bl 1] Op s:symbol         = k 00101 0{26} fix R-BRANCH26
inst [C n in eq 0000, ne 0001, cs 0010, hs 0010, cc 0011, lo 0011, mi 0100, pl 0101, vs 0110, vc 0111, hi 1000, ls 1001, ge 1010, lt 1011, gt 1100, le 1101, al 1110]
     b.C to:near19*4                         = 01010100 to 0 n
inst [Op n in beq 0000, bne 0001, bcs 0010, bhs 0010, bcc 0011, blo 0011, bmi 0100, bpl 0101, bvs 0110, bvc 0111, bhi 1000, bls 1001, bge 1010, blt 1011, bgt 1100, ble 1101, bal 1110]
     Op to:near19*4                          = 01010100 to 0 n
inst [Op k in cbz 0, cbnz 1; F R in 1 X, 0 W] Op t:R, to:near19*4     = F 011010 k to t
inst [Op k in tbz 0, tbnz 1] Op t:X, i:u6, to:near14*4                = i[5:5] 011011 k i[4:0] to t
inst [Op k in tbz 0, tbnz 1] Op t:W, i:u5, to:near14*4                = 0 011011 k i to t
inst [Op k in br 00, blr 01, ret 10] Op n:X  = 1101011 0 0 k 11111 0000 0 0 n 00000
inst ret                                     = 1101011 0 0 10 11111 0000 0 0 11110 00000

# ---- the system

inst [Op h in nop 0000000, yield 0000001, wfe 0000010, wfi 0000011, sev 0000100, sevl 0000101, csdb 0010100,
        paciasp 0011001, pacibsp 0011011, autiasp 0011101, autibsp 0011111]
     Op                                      = 11010101000000110010 h 11111
inst hint i:u7                               = 11010101000000110010 i 11111
inst [T n in c 0100010, j 0100100, jc 0100110] bti T = 11010101000000110010 n 11111
inst bti                                     = 11010101000000110010 0100000 11111
inst [Op k in dsb 100, dmb 101] Op b:BARRIER = 11010101000000110011 b k 11111
inst [Op k in dsb 100, dmb 101, isb 110, clrex 010] Op b:u4 = 11010101000000110011 b k 11111
inst isb sy                                  = 11010101000000110011 1111 110 11111
inst [Op k in isb 110, clrex 010] Op         = 11010101000000110011 1111 k 11111
inst [K in SYSTEM, FIXED] mrs d:X, s:K        = 110101010011 s d
inst msr s:SYSTEM, t:X                       = 110101010001 s t
inst msr daifset, i:u4                       = 11010101000000110100 i 110 11111
inst msr daifclr, i:u4                       = 11010101000000110100 i 111 11111
inst dc o:CACHE, t:X                         = 1101010100001 o t
inst ic ivau, t:X                            = 1101010100001 011 0111 0101 001 t
inst ic o:CODE                               = 1101010100001 o 11111
inst tlbi o:BUFFERS                          = 1101010100001 o 11111
inst [Op k l in svc 000 01, hvc 000 10, smc 000 11, brk 001 00, hlt 010 00] Op i:u16 = 11010100 k i 000 l
inst udf i:u16                               = 0{16} i

# ---- memory: a multiple of the width, or a near byte, or the base moved, or another register added

inst [Op T Z O K L in ldr X 11 01 8 3, str X 11 00 8 3, ldr W 10 01 4 2, str W 10 00 4 2, ldrh W 01 01 2 1, strh W 01 00 2 1,
        ldrsh X 01 10 2 1, ldrsh W 01 11 2 1, ldrsw X 10 10 4 2]
     Op t:T, [n:XSP, i:u12*K]                = Z 111001 O i n t
inst [Op T Z O in ldrb W 00 01, strb W 00 00, ldrsb X 00 10, ldrsb W 00 11] Op t:T, [n:XSP, i:u12] = Z 111001 O i n t
inst [Op T Z O in ldr X 11 01, str X 11 00, ldr W 10 01, str W 10 00, ldrh W 01 01, strh W 01 00, ldrb W 00 01, strb W 00 00,
        ldrsh X 01 10, ldrsh W 01 11, ldrsw X 10 10, ldrsb X 00 10, ldrsb W 00 11]
     Op t:T, [n:XSP]                         = Z 111001 O 0{12} n t
inst [Op T Z O in ldr X 11 01, str X 11 00, ldr W 10 01, str W 10 00, ldrh W 01 01, strh W 01 00, ldrb W 00 01, strb W 00 00,
        ldrsh X 01 10, ldrsh W 01 11, ldrsw X 10 10, ldrsb X 00 10, ldrsb W 00 11,
        ldur X 11 01, stur X 11 00, ldur W 10 01, stur W 10 00, ldurh W 01 01, sturh W 01 00, ldurb W 00 01, sturb W 00 00,
        ldursh X 01 10, ldursh W 01 11, ldursw X 10 10, ldursb X 00 10, ldursb W 00 11]
     Op t:T, [n:XSP, i:s9]                   = Z 111000 O 0 i 00 n t
inst [Op T Z O in ldr X 11 01, str X 11 00, ldr W 10 01, str W 10 00, ldrh W 01 01, strh W 01 00, ldrb W 00 01, strb W 00 00,
        ldrsh X 01 10, ldrsh W 01 11, ldrsw X 10 10, ldrsb X 00 10, ldrsb W 00 11]
     Op t:T, [n:XSP apart t, i:s9]!                  = Z 111000 O 0 i 11 n t
inst [Op T Z O in ldr X 11 01, str X 11 00, ldr W 10 01, str W 10 00, ldrh W 01 01, strh W 01 00, ldrb W 00 01, strb W 00 00,
        ldrsh X 01 10, ldrsh W 01 11, ldrsw X 10 10, ldrsb X 00 10, ldrsb W 00 11]
     Op t:T, [n:XSP apart t], i:s9                   = Z 111000 O 0 i 01 n t
inst [Op T Z O in ldr X 11 01, str X 11 00, ldr W 10 01, str W 10 00, ldrh W 01 01, strh W 01 00, ldrb W 00 01, strb W 00 00,
        ldrsh X 01 10, ldrsh W 01 11, ldrsw X 10 10, ldrsb X 00 10, ldrsb W 00 11]
     Op t:T, [n:XSP, m:X]                    = Z 111000 O 1 m 011 0 10 n t
inst [Op T Z O L in ldr X 11 01 3, str X 11 00 3, ldr W 10 01 2, str W 10 00 2, ldrh W 01 01 1, strh W 01 00 1,
        ldrsh X 01 10 1, ldrsh W 01 11 1, ldrsw X 10 10 2]
     Op t:T, [n:XSP, m:X, lsl L]             = Z 111000 O 1 m 011 1 10 n t
inst [Op T Z O in ldr X 11 01, str X 11 00, ldr W 10 01, str W 10 00, ldrh W 01 01, strh W 01 00, ldrb W 00 01, strb W 00 00,
        ldrsh X 01 10, ldrsh W 01 11, ldrsw X 10 10, ldrsb X 00 10, ldrsb W 00 11]
     Op t:T, [n:XSP, m:W, e:NARROW]          = Z 111000 O 1 m e 0 10 n t
inst [Op T Z O L in ldr X 11 01 3, str X 11 00 3, ldr W 10 01 2, str W 10 00 2, ldrh W 01 01 1, strh W 01 00 1,
        ldrsh X 01 10 1, ldrsh W 01 11 1, ldrsw X 10 10 2]
     Op t:T, [n:XSP, m:W, e:NARROW L]        = Z 111000 O 1 m e 1 10 n t
inst ldr t:X, [n:XSP, s:symbol "@PAGEOFF" ]  = 11 111001 01 0{12} n t fix R-PAGEOFF12
inst ldr t:X, [n:XSP, s:symbol "@GOTPAGEOFF" ] = 11 111001 01 0{12} n t fix R-GOT-PAGEOFF12
inst ldr t:X, [n:XSP, ":got_lo12:" s:symbol] = 11 111001 01 0{12} n t fix R-GOT-PAGEOFF12
inst [Op T Z O f in ldr X 11 01 286, str X 11 00 286, ldr W 10 01 285, str W 10 00 285, ldrh W 01 01 284, strh W 01 00 284, ldrb W 00 01 278, strb W 00 00 278]
     Op t:T, [n:XSP, ":lo12:" s:symbol]      = Z 111001 O 0{12} n t fix elf f
inst [F R in 01 X, 00 W] ldr t:R, to:near19*4 = F 011000 to t

# The same of floating registers.
inst [Op k in ldr 1, str 0; T Z q K in Q 00 1 16, D 11 0 8, S 10 0 4, H 01 0 2] Op t:T, [n:XSP, i:u12*K] = Z 111101 q k i n t
inst [Op k in ldr 1, str 0] Op t:B, [n:XSP, i:u12]                                     = 00 111101 0 k i n t
inst [Op k in ldr 1, str 0; T Z q in Q 00 1, D 11 0, S 10 0, H 01 0, B 00 0] Op t:T, [n:XSP]          = Z 111101 q k 0{12} n t
inst [Op k in ldr 1, str 0, ldur 1, stur 0; T Z q in Q 00 1, D 11 0, S 10 0, H 01 0, B 00 0] Op t:T, [n:XSP, i:s9] = Z 111100 q k 0 i 00 n t
inst [Op k in ldr 1, str 0; T Z q in Q 00 1, D 11 0, S 10 0, H 01 0, B 00 0] Op t:T, [n:XSP, i:s9]!   = Z 111100 q k 0 i 11 n t
inst [Op k in ldr 1, str 0; T Z q in Q 00 1, D 11 0, S 10 0, H 01 0, B 00 0] Op t:T, [n:XSP], i:s9    = Z 111100 q k 0 i 01 n t
inst [Op k in ldr 1, str 0; T Z q in Q 00 1, D 11 0, S 10 0, H 01 0, B 00 0] Op t:T, [n:XSP, m:X]     = Z 111100 q k 1 m 011 0 10 n t
inst [Op k in ldr 1, str 0; T Z q L in Q 00 1 4, D 11 0 3, S 10 0 2, H 01 0 1] Op t:T, [n:XSP, m:X, lsl L] = Z 111100 q k 1 m 011 1 10 n t

# Two registers at once.
inst [Op k in ldp 1, stp 0; T Z v K in X 10 0 8, W 00 0 4, Q 10 1 16, D 01 1 8, S 00 1 4] Op t:T, u:T, [n:XSP]           = Z 101 v 010 k 0{7} u n t
inst [Op k in ldp 1, stp 0; T Z v K in X 10 0 8, W 00 0 4, Q 10 1 16, D 01 1 8, S 00 1 4] Op t:T, u:T, [n:XSP, i:s7*K]   = Z 101 v 010 k i u n t
inst [Op k in ldp 1, stp 0; T Z v K in X 10 0 8, W 00 0 4] Op t:T, u:T, [n:XSP apart t u, i:s7*K]!  = Z 101 v 011 k i u n t
inst [Op k in ldp 1, stp 0; T Z v K in Q 10 1 16, D 01 1 8, S 00 1 4] Op t:T, u:T, [n:XSP, i:s7*K]!  = Z 101 v 011 k i u n t
inst [Op k in ldp 1, stp 0; T Z v K in X 10 0 8, W 00 0 4] Op t:T, u:T, [n:XSP apart t u], i:s7*K   = Z 101 v 001 k i u n t
inst [Op k in ldp 1, stp 0; T Z v K in Q 10 1 16, D 01 1 8, S 00 1 4] Op t:T, u:T, [n:XSP], i:s7*K   = Z 101 v 001 k i u n t
inst [Op k in ldnp 1, stnp 0; T Z v K in X 10 0 8, W 00 0 4, Q 10 1 16, D 01 1 8] Op t:T, u:T, [n:XSP]                   = Z 101 v 000 k 0{7} u n t
inst [Op k in ldnp 1, stnp 0; T Z v K in X 10 0 8, W 00 0 4, Q 10 1 16, D 01 1 8] Op t:T, u:T, [n:XSP, i:s7*K]           = Z 101 v 000 k i u n t
inst ldpsw t:X, u:X, [n:XSP]                 = 01 101 0 010 1 0{7} u n t
inst ldpsw t:X, u:X, [n:XSP, i:s7*4]         = 01 101 0 010 1 i u n t
inst prfm o:PREFETCH, [n:XSP]                = 11 111001 10 0{12} n o
inst prfm o:PREFETCH, [n:XSP, i:u12*8]       = 11 111001 10 i n o

# ---- atomics

inst [Op Z T in ldxrb 00 W, ldxrh 01 W, ldxr 10 W, ldxr 11 X] Op t:T, [n:XSP]        = Z 001000 010 11111 0 11111 n t
inst [Op Z T in ldaxrb 00 W, ldaxrh 01 W, ldaxr 10 W, ldaxr 11 X] Op t:T, [n:XSP]    = Z 001000 010 11111 1 11111 n t
inst [Op Z T in stxrb 00 W, stxrh 01 W, stxr 10 W, stxr 11 X] Op s:W, t:T apart s, [n:XSP apart s]   = Z 001000 000 s 0 11111 n t
inst [Op Z T in stlxrb 00 W, stlxrh 01 W, stlxr 10 W, stlxr 11 X] Op s:W, t:T apart s, [n:XSP apart s] = Z 001000 000 s 1 11111 n t
inst [Op Z T in ldarb 00 W, ldarh 01 W, ldar 10 W, ldar 11 X] Op t:T, [n:XSP]        = Z 001000 110 11111 1 11111 n t
inst [Op Z T in stlrb 00 W, stlrh 01 W, stlr 10 W, stlr 11 X] Op t:T, [n:XSP]        = Z 001000 100 11111 1 11111 n t
inst [Op Z T in ldaprb 00 W, ldaprh 01 W, ldapr 10 W, ldapr 11 X] Op t:T, [n:XSP]    = Z 111000101 11111 110000 n t
inst [Op o in ldxp 0, ldaxp 1; z T in 0 W, 1 X] Op t:T, u:T, [n:XSP]                 = 1 z 001000 011 11111 o u n t
inst [Op o in stxp 0, stlxp 1; z T in 0 W, 1 X] Op s:W, t:T apart s, u:T apart s, [n:XSP apart s]            = 1 z 001000 001 s o u n t
inst [Op A R in cas 0 0, casa 1 0, casl 0 1, casal 1 1; Z T in 10 W, 11 X] Op s:T, t:T, [n:XSP] = Z 0010001 A 1 s R 11111 n t
inst [Op A R in casb 0 0, casab 1 0, caslb 0 1, casalb 1 1] Op s:W, t:W, [n:XSP]     = 00 0010001 A 1 s R 11111 n t
inst [Op A R in cash 0 0, casah 1 0, caslh 0 1, casalh 1 1] Op s:W, t:W, [n:XSP]     = 01 0010001 A 1 s R 11111 n t
inst [Op A R in casp 0 0, caspa 1 0, caspl 0 1, caspal 1 1; z E T in 0 WEVEN W, 1 XEVEN X]
     Op s:E, a:T after s, t:E, b:T after t, [n:XSP]                                  = 0 z 0010000 A 1 s R 11111 n t
inst [Op o k in ldadd 0 000, ldclr 0 001, ldeor 0 010, ldset 0 011, ldsmax 0 100, ldsmin 0 101, ldumax 0 110, ldumin 0 111, swp 1 000; Z T in 10 W, 11 X]
     Op s:T, t:T, [n:XSP]                    = Z 111000 0 0 1 s o k 00 n t
inst [Op o k in ldaddb 0 000, ldclrb 0 001, ldeorb 0 010, ldsetb 0 011, ldsmaxb 0 100, ldsminb 0 101, ldumaxb 0 110, lduminb 0 111, swpb 1 000]
     Op s:W, t:W, [n:XSP]                    = 00 111000 0 0 1 s o k 00 n t
inst [Op o k in ldaddh 0 000, ldclrh 0 001, ldeorh 0 010, ldseth 0 011, ldsmaxh 0 100, ldsminh 0 101, ldumaxh 0 110, lduminh 0 111, swph 1 000]
     Op s:W, t:W, [n:XSP]                    = 01 111000 0 0 1 s o k 00 n t
inst [Op o k in ldadda 0 000, ldclra 0 001, ldeora 0 010, ldseta 0 011, ldsmaxa 0 100, ldsmina 0 101, ldumaxa 0 110, ldumina 0 111, swpa 1 000; Z T in 10 W, 11 X]
     Op s:T, t:T, [n:XSP]                    = Z 111000 1 0 1 s o k 00 n t
inst [Op o k in ldaddab 0 000, ldclrab 0 001, ldeorab 0 010, ldsetab 0 011, ldsmaxab 0 100, ldsminab 0 101, ldumaxab 0 110, lduminab 0 111, swpab 1 000]
     Op s:W, t:W, [n:XSP]                    = 00 111000 1 0 1 s o k 00 n t
inst [Op o k in ldaddah 0 000, ldclrah 0 001, ldeorah 0 010, ldsetah 0 011, ldsmaxah 0 100, ldsminah 0 101, ldumaxah 0 110, lduminah 0 111, swpah 1 000]
     Op s:W, t:W, [n:XSP]                    = 01 111000 1 0 1 s o k 00 n t
inst [Op o k in ldaddl 0 000, ldclrl 0 001, ldeorl 0 010, ldsetl 0 011, ldsmaxl 0 100, ldsminl 0 101, ldumaxl 0 110, lduminl 0 111, swpl 1 000; Z T in 10 W, 11 X]
     Op s:T, t:T, [n:XSP]                    = Z 111000 0 1 1 s o k 00 n t
inst [Op o k in ldaddlb 0 000, ldclrlb 0 001, ldeorlb 0 010, ldsetlb 0 011, ldsmaxlb 0 100, ldsminlb 0 101, ldumaxlb 0 110, lduminlb 0 111, swplb 1 000]
     Op s:W, t:W, [n:XSP]                    = 00 111000 0 1 1 s o k 00 n t
inst [Op o k in ldaddlh 0 000, ldclrlh 0 001, ldeorlh 0 010, ldsetlh 0 011, ldsmaxlh 0 100, ldsminlh 0 101, ldumaxlh 0 110, lduminlh 0 111, swplh 1 000]
     Op s:W, t:W, [n:XSP]                    = 01 111000 0 1 1 s o k 00 n t
inst [Op o k in ldaddal 0 000, ldclral 0 001, ldeoral 0 010, ldsetal 0 011, ldsmaxal 0 100, ldsminal 0 101, ldumaxal 0 110, lduminal 0 111, swpal 1 000; Z T in 10 W, 11 X]
     Op s:T, t:T, [n:XSP]                    = Z 111000 1 1 1 s o k 00 n t
inst [Op o k in ldaddalb 0 000, ldclralb 0 001, ldeoralb 0 010, ldsetalb 0 011, ldsmaxalb 0 100, ldsminalb 0 101, ldumaxalb 0 110, lduminalb 0 111, swpalb 1 000]
     Op s:W, t:W, [n:XSP]                    = 00 111000 1 1 1 s o k 00 n t
inst [Op o k in ldaddalh 0 000, ldclralh 0 001, ldeoralh 0 010, ldsetalh 0 011, ldsmaxalh 0 100, ldsminalh 0 101, ldumaxalh 0 110, lduminalh 0 111, swpalh 1 000]
     Op s:W, t:W, [n:XSP]                    = 01 111000 1 1 1 s o k 00 n t
inst [Op o k R in stadd 0 000 0, staddl 0 000 1, stclr 0 001 0, stclrl 0 001 1, steor 0 010 0, steorl 0 010 1, stset 0 011 0, stsetl 0 011 1, stsmax 0 100 0, stsmaxl 0 100 1, stsmin 0 101 0, stsminl 0 101 1, stumax 0 110 0, stumaxl 0 110 1, stumin 0 111 0, stuminl 0 111 1; Z T in 10 W, 11 X]
     Op s:T, [n:XSP]                         = Z 111000 0 R 1 s o k 00 n 11111

# ---- floating point

inst [Op k in fmul 0000, fdiv 0001, fadd 0010, fsub 0011, fmax 0100, fmin 0101, fmaxnm 0110, fminnm 0111, fnmul 1000; T y in S 00, D 01, H 11]
     Op d:T, n:T, m:T                        = 00011110 y 1 m k 10 n d
inst [Op k in fmov 000000, fabs 000001, fneg 000010, fsqrt 000011, frintn 001000, frintp 001001, frintm 001010, frintz 001011, frinta 001100, frintx 001110, frinti 001111;
      T y in S 00, D 01, H 11]
     Op d:T, n:T                             = 00011110 y 1 k 10000 n d
inst [U T y k in D S 00 000101, H S 00 000111, S D 01 000100, H D 01 000111, S H 11 000100, D H 11 000101] fcvt d:U, n:T = 00011110 y 1 k 10000 n d
inst [Op e in fcmp 0, fcmpe 1; T y in S 00, D 01, H 11] Op n:T, m:T   = 00011110 y 1 m 001000 n e 0000
inst [Op e in fcmp 0, fcmpe 1; T y in S 00, D 01, H 11] Op n:T, 0.0    = 00011110 y 1 00000 001000 n e 1000
inst [T y in S 00, D 01, H 11] fcsel d:T, n:T, m:T, c:COND            = 00011110 y 1 m c 11 n d
inst [Op o p in fmadd 0 0, fmsub 0 1, fnmadd 1 0, fnmsub 1 1; T y in S 00, D 01, H 11] Op d:T, n:T, m:T, a:T = 00011111 y o m p a n d
inst [Op k in fcvtns 00000, fcvtnu 00001, fcvtas 00100, fcvtau 00101, fcvtps 01000, fcvtpu 01001, fcvtms 10000, fcvtmu 10001, fcvtzs 11000, fcvtzu 11001;
      F R in 1 X, 0 W; T y in S 00, D 01]
     Op d:R, n:T                             = F 0011110 y 1 k 000000 n d
inst [Op k in scvtf 00010, ucvtf 00011; F R in 1 X, 0 W; T y in S 00, D 01] Op d:T, n:R = F 0011110 y 1 k 000000 n d
inst fmov d:W, n:S                           = 0 0011110 00 1 00110 000000 n d
inst fmov d:S, n:W                           = 0 0011110 00 1 00111 000000 n d
inst fmov d:X, n:D                           = 1 0011110 01 1 00110 000000 n d
inst fmov d:D, n:X                           = 1 0011110 01 1 00111 000000 n d
inst [T y in S 00, D 01] fmov d:T, i:float8  = 00011110 y 1 i 10000000 d

# ---- vectors

inst [Op U C in add 0 10000, sub 1 10000, cmeq 1 10001, cmgt 0 00110, cmge 0 00111, cmhi 1 00110, cmhs 1 00111, addp 0 10111, sshl 0 01000, ushl 1 01000, sqadd 0 00001, uqadd 1 00001, sqsub 0 00101, uqsub 1 00101, cmtst 0 10001; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] Op d:V.T, n:V.T, m:V.T = 0 Q U 01110 Z 1 m C 1 n d
inst [Op U C in mul 0 10011, mla 0 10010, mls 1 10010, smax 0 01100, smin 0 01101, umax 1 01100, umin 1 01101, sabd 0 01110, uabd 1 01110; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10] Op d:V.T, n:V.T, m:V.T = 0 Q U 01110 Z 1 m C 1 n d
inst [Op U Z in and 0 00, bic 0 01, orr 0 10, orn 0 11, eor 1 00, bsl 1 01, bit 1 10, bif 1 11; T Q in 8b 0, 16b 1]
     Op d:V.T, n:V.T, m:V.T                  = 0 Q U 01110 Z 1 m 00011 1 n d
inst [T Q in 8b 0, 16b 1] mov d:V.T, n:V.T       = 0 Q 0 01110 10 1 n 00011 1 n d
inst [Op U a C in fadd 0 0 11010, fsub 0 1 11010, fmul 1 0 11011, fdiv 1 0 11111, fmla 0 0 11001, fmls 0 1 11001, fmax 0 0 11110, fmin 0 1 11110,
        fcmeq 0 0 11100, fcmge 1 0 11100, fcmgt 1 1 11100, faddp 1 0 11010; T Q z in 2s 0 0, 4s 1 0, 2d 1 1]
     Op d:V.T, n:V.T, m:V.T                  = 0 Q U 01110 a z 1 m C 1 n d
inst [Op U a C in fabs 0 1 01111, fneg 1 1 01111, fsqrt 1 1 11111, scvtf 0 0 11101, ucvtf 1 0 11101, fcvtzs 0 1 11011, fcvtzu 1 1 11011; T Q z in 2s 0 0, 4s 1 0, 2d 1 1]
     Op d:V.T, n:V.T                         = 0 Q U 01110 a z 10000 C 10 n d
inst [Op U C in abs 0 01011, neg 1 01011; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] Op d:V.T, n:V.T             = 0 Q U 01110 Z 10000 C 10 n d
inst [Op U C in cmeq 0 01001, cmgt 0 01000, cmlt 0 01010, cmge 1 01000, cmle 1 01001; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] Op d:V.T, n:V.T, 0 = 0 Q U 01110 Z 10000 C 10 n d
inst [Op U Z C in cnt 0 00 00101, mvn 1 00 00101, not 1 00 00101, rbit 1 01 00101, rev16 0 00 00001; T Q in 8b 0, 16b 1] Op d:V.T, n:V.T = 0 Q U 01110 Z 10000 C 10 n d
inst [T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01] rev32 d:V.T, n:V.T = 0 Q 1 01110 Z 10000 00000 10 n d
inst [T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10] rev64 d:V.T, n:V.T     = 0 Q 0 01110 Z 10000 00000 10 n d
inst [Op U C in addv 0 11011, smaxv 0 01010, sminv 0 11010, umaxv 1 01010, uminv 1 11010; D T Q Z in B 8b 0 00, B 16b 1 00, H 4h 0 01, H 8h 1 01, S 4s 1 10]
     Op d:D, n:V.T                           = 0 Q U 01110 Z 11000 C 10 n d
inst addp d:D, n:V.2d                        = 01 0 11110 11 11000 11011 10 n d
inst [Op C in uzp1 001, trn1 010, zip1 011, uzp2 101, trn2 110, zip2 111; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] Op d:V.T, n:V.T, m:V.T = 0 Q 0 01110 Z 0 m 0 C 10 n d
inst ext d:V.8b, n:V.8b, m:V.8b, i:u3        = 0 0 101110 00 0 m 0 0 i 0 n d
inst ext d:V.16b, n:V.16b, m:V.16b, i:u4     = 0 1 101110 00 0 m 0 i 0 n d
inst [T Q in 8b 0, 16b 1; Op x in tbl 0, tbx 1] Op d:V.T, "{" n:V.16b "}", m:V.T = 0 Q 001110 00 0 m 0 00 x 00 n d
inst [T Q in 8b 0, 16b 1; Op x in tbl 0, tbx 1] Op d:V.T, "{" n:V.16b, o:V.16b after n "}", m:V.T = 0 Q 001110 00 0 m 0 01 x 00 n d
inst [Op U C in sshr 0 00000, ushr 1 00000, ssra 0 00010, usra 1 00010, sri 1 01000; T Q in 8b 0, 16b 1] Op d:V.T, n:V.T, s:1..8 = 0 Q U 011110 (16 - s)[6:0] C 1 n d
inst [Op U C in shl 0 01010, sli 1 01010, sqshl 0 01110, uqshl 1 01110; T Q in 8b 0, 16b 1] Op d:V.T, n:V.T, s:0..7 = 0 Q U 011110 (s + 8)[6:0] C 1 n d
inst [Op U C in sshr 0 00000, ushr 1 00000, ssra 0 00010, usra 1 00010, sri 1 01000; T Q in 4h 0, 8h 1] Op d:V.T, n:V.T, s:1..16 = 0 Q U 011110 (32 - s)[6:0] C 1 n d
inst [Op U C in shl 0 01010, sli 1 01010, sqshl 0 01110, uqshl 1 01110; T Q in 4h 0, 8h 1] Op d:V.T, n:V.T, s:0..15 = 0 Q U 011110 (s + 16)[6:0] C 1 n d
inst [Op U C in sshr 0 00000, ushr 1 00000, ssra 0 00010, usra 1 00010, sri 1 01000; T Q in 2s 0, 4s 1] Op d:V.T, n:V.T, s:1..32 = 0 Q U 011110 (64 - s)[6:0] C 1 n d
inst [Op U C in shl 0 01010, sli 1 01010, sqshl 0 01110, uqshl 1 01110; T Q in 2s 0, 4s 1] Op d:V.T, n:V.T, s:0..31 = 0 Q U 011110 (s + 32)[6:0] C 1 n d
inst [Op U C in sshr 0 00000, ushr 1 00000, ssra 0 00010, usra 1 00010, sri 1 01000; T Q in 2d 1] Op d:V.T, n:V.T, s:1..64 = 0 Q U 011110 (128 - s)[6:0] C 1 n d
inst [Op U C in shl 0 01010, sli 1 01010, sqshl 0 01110, uqshl 1 01110; T Q in 2d 1] Op d:V.T, n:V.T, s:0..63 = 0 Q U 011110 (s + 64)[6:0] C 1 n d
# Right shifts that narrow to the low or high half of the result.
inst [Op Q T R in shrn 0 8b 0, shrn2 1 16b 0, rshrn 0 8b 1, rshrn2 1 16b 1] Op d:V.T, n:V.8h, s:1..8 = 0 Q 0 011110 (16 - s)[6:0] 1000 R 1 n d
inst [Op Q T R in shrn 0 4h 0, shrn2 1 8h 0, rshrn 0 4h 1, rshrn2 1 8h 1] Op d:V.T, n:V.4s, s:1..16 = 0 Q 0 011110 (32 - s)[6:0] 1000 R 1 n d
inst [Op Q T R in shrn 0 2s 0, shrn2 1 4s 0, rshrn 0 2s 1, rshrn2 1 4s 1] Op d:V.T, n:V.2d, s:1..32 = 0 Q 0 011110 (64 - s)[6:0] 1000 R 1 n d
inst [Op Q T U Z in xtn 0 8b 8h 00, xtn2 1 16b 8h 00, xtn 0 4h 4s 01, xtn2 1 8h 4s 01, xtn 0 2s 2d 10, xtn2 1 4s 2d 10] Op d:V.T, n:V.U = 0 Q 0 01110 Z 10000 10010 10 n d
inst [Op Q T U h in uxtl 0 8h 8b 0001, uxtl2 1 8h 16b 0001, uxtl 0 4s 4h 0010, uxtl2 1 4s 8h 0010, uxtl 0 2d 2s 0100, uxtl2 1 2d 4s 0100] Op d:V.T, n:V.U = 0 Q 1 011110 h 000 10100 1 n d
inst [Op Q T U h in sxtl 0 8h 8b 0001, sxtl2 1 8h 16b 0001, sxtl 0 4s 4h 0010, sxtl2 1 4s 8h 0010, sxtl 0 2d 2s 0100, sxtl2 1 2d 4s 0100] Op d:V.T, n:V.U = 0 Q 0 011110 h 000 10100 1 n d
inst [Op Q W U Z in smull 0 8h 8b 00, smull2 1 8h 16b 00, smull 0 4s 4h 01, smull2 1 4s 8h 01, smull 0 2d 2s 10, smull2 1 2d 4s 10] Op d:V.W, n:V.U, m:V.U = 0 Q 0 01110 Z 1 m 1100 00 n d
inst [Op Q W U Z in umull 0 8h 8b 00, umull2 1 8h 16b 00, umull 0 4s 4h 01, umull2 1 4s 8h 01, umull 0 2d 2s 10, umull2 1 2d 4s 10] Op d:V.W, n:V.U, m:V.U = 0 Q 1 01110 Z 1 m 1100 00 n d
# Widening pairs, mixed-width add and multiply-accumulate.
inst [Op U C in saddlp 0 00010, uaddlp 1 00010, sadalp 0 00110, uadalp 1 00110; W T Q Z in 4h 8b 0 00, 8h 16b 1 00, 2s 4h 0 01, 4s 8h 1 01, 1d 2s 0 10, 2d 4s 1 10] Op d:V.W, n:V.T = 0 Q U 01110 Z 10000 C 10 n d
inst [Op U in saddw 0, uaddw 1; W T Z in 8h 8b 00, 4s 4h 01, 2d 2s 10] Op d:V.W, n:V.W, m:V.T = 0 0 U 01110 Z 1 m 0001 00 n d
inst [Op U in saddw2 0, uaddw2 1; W T Z in 8h 16b 00, 4s 8h 01, 2d 4s 10] Op d:V.W, n:V.W, m:V.T = 0 1 U 01110 Z 1 m 0001 00 n d
inst [Op U C in smlal 0 1000, umlal 1 1000, smlsl 0 1010, umlsl 1 1010; W T Z in 8h 8b 00, 4s 4h 01, 2d 2s 10] Op d:V.W, n:V.T, m:V.T = 0 0 U 01110 Z 1 m C 00 n d
inst [Op U C in smlal2 0 1000, umlal2 1 1000, smlsl2 0 1010, umlsl2 1 1010; W T Z in 8h 16b 00, 4s 8h 01, 2d 4s 10] Op d:V.W, n:V.T, m:V.T = 0 1 U 01110 Z 1 m C 00 n d
inst [Op U in sdot 0, udot 1; W T Q in 2s 8b 0, 4s 16b 1] Op d:V.W, n:V.T, m:V.T = 0 Q U 01110 10 0 m 100101 n d
inst pmull d:V.1q, n:V.1d, m:V.1d            = 0 0 0 01110 11 1 m 1110 00 n d
inst pmull2 d:V.1q, n:V.2d, m:V.2d           = 0 1 0 01110 11 1 m 1110 00 n d

# Lanes, and one value in every lane.
inst [T Q z R in 8b 0 00001 W, 16b 1 00001 W, 4h 0 00010 W, 8h 1 00010 W, 2s 0 00100 W, 4s 1 00100 W, 2d 1 01000 X] dup d:V.T, n:R = 0 Q 0 01110000 z 0 0001 1 n d
inst [T Q in 8b 0, 16b 1] dup d:V.T, n:V.b [i:u4] = 0 Q 0 01110000 i 1 0 0000 1 n d
inst [T Q in 4h 0, 8h 1] dup d:V.T, n:V.h [i:u3] = 0 Q 0 01110000 i 10 0 0000 1 n d
inst [T Q in 2s 0, 4s 1] dup d:V.T, n:V.s [i:u2] = 0 Q 0 01110000 i 100 0 0000 1 n d
inst dup d:V.2d, n:V.d [i:u1]                = 0 1 0 01110000 i 1000 0 0000 1 n d
inst umov d:W, n:V.b [i:u4]                  = 0 0 0 01110000 i 1 0 0111 1 n d
inst umov d:W, n:V.h [i:u3]                  = 0 0 0 01110000 i 10 0 0111 1 n d
inst [Op in umov, mov] Op d:W, n:V.s [i:u2]  = 0 0 0 01110000 i 100 0 0111 1 n d
inst [Op in umov, mov] Op d:X, n:V.d [i:u1]  = 0 1 0 01110000 i 1000 0 0111 1 n d
inst smov d:X, n:V.s [i:u2]                  = 0 1 0 01110000 i 100 0 0101 1 n d
inst [Op in ins, mov] Op d:V.b [i:u4], n:W   = 0 1 0 01110000 i 1 0 0011 1 n d
inst [Op in ins, mov] Op d:V.h [i:u3], n:W   = 0 1 0 01110000 i 10 0 0011 1 n d
inst [Op in ins, mov] Op d:V.s [i:u2], n:W   = 0 1 0 01110000 i 100 0 0011 1 n d
inst [Op in ins, mov] Op d:V.d [i:u1], n:X   = 0 1 0 01110000 i 1000 0 0011 1 n d
inst [Op in ins, mov] Op d:V.s [i:u2], n:V.s [j:u2] = 0 1 1 01110000 i 100 0 j 00 1 n d
inst [Op in ins, mov] Op d:V.d [i:u1], n:V.d [j:u1] = 0 1 1 01110000 i 1000 0 j 000 1 n d
inst [T Q in 8b 0, 16b 1] movi d:V.T, i:u8       = 0 Q 0 0111100000 i[7:5] 1110 01 i[4:0] d
inst [T Q in 2s 0, 4s 1] movi d:V.T, i:u8    = 0 Q 0 0111100000 i[7:5] 0000 01 i[4:0] d
inst [T Q in 4h 0, 8h 1] movi d:V.T, i:u8    = 0 Q 0 0111100000 i[7:5] 1000 01 i[4:0] d
inst movi d:V.2d, 0                          = 0 1 1 0111100000 000 1110 01 00000 d

# Whole registers to and from memory, one after another.
inst [Op k in ld1 1, st1 0; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] Op "{" t:V.T "}", [n:XSP] = 0 Q 0011000 k 0 00000 0111 Z n t
inst [Op k in ld1 1, st1 0; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] Op "{" t:V.T, u:V.T after t "}", [n:XSP] = 0 Q 0011000 k 0 00000 1010 Z n t
inst [Op k in ld1 1, st1 0; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] Op "{" t:V.T, u:V.T after t, v:V.T after u "}", [n:XSP] = 0 Q 0011000 k 0 00000 0110 Z n t
inst [Op k in ld1 1, st1 0; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] Op "{" t:V.T, u:V.T after t, v:V.T after u, w:V.T after v "}", [n:XSP] = 0 Q 0011000 k 0 00000 0010 Z n t
inst [Op k in ld1 1, st1 0; T Q Z K in 8b 0 00 8, 16b 1 00 16, 4h 0 01 8, 8h 1 01 16, 2s 0 10 8, 4s 1 10 16, 2d 1 11 16] Op "{" t:V.T "}", [n:XSP], K = 0 Q 0011001 k 0 11111 0111 Z n t
inst [Op k in ld1 1, st1 0; T Q Z K in 8b 0 00 16, 16b 1 00 32, 4h 0 01 16, 8h 1 01 32, 2s 0 10 16, 4s 1 10 32, 2d 1 11 32] Op "{" t:V.T, u:V.T after t "}", [n:XSP], K = 0 Q 0011001 k 0 11111 1010 Z n t
inst [Op k in ld1 1, st1 0; T Q Z K in 8b 0 00 32, 16b 1 00 64, 4h 0 01 32, 8h 1 01 64, 2s 0 10 32, 4s 1 10 64, 2d 1 11 64] Op "{" t:V.T, u:V.T after t, v:V.T after u, w:V.T after v "}", [n:XSP], K = 0 Q 0011001 k 0 11111 0010 Z n t
# Interleaved fields run through successive SIMD registers.
inst [Op k in ld2 1, st2 0; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] Op "{" t:V.T, u:V.T after t "}", [n:XSP] = 0 Q 0011000 k 0 00000 1000 Z n t
inst [Op k in ld3 1, st3 0; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] Op "{" t:V.T, u:V.T after t, v:V.T after u "}", [n:XSP] = 0 Q 0011000 k 0 00000 0100 Z n t
inst [Op k in ld4 1, st4 0; T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] Op "{" t:V.T, u:V.T after t, v:V.T after u, w:V.T after v "}", [n:XSP] = 0 Q 0011000 k 0 00000 0000 Z n t
inst [Op k in ld2 1, st2 0; T Q Z K in 8b 0 00 16, 16b 1 00 32, 4h 0 01 16, 8h 1 01 32, 2s 0 10 16, 4s 1 10 32, 2d 1 11 32] Op "{" t:V.T, u:V.T after t "}", [n:XSP], K = 0 Q 0011001 k 0 11111 1000 Z n t
inst [Op k in ld3 1, st3 0; T Q Z K in 8b 0 00 24, 16b 1 00 48, 4h 0 01 24, 8h 1 01 48, 2s 0 10 24, 4s 1 10 48, 2d 1 11 48] Op "{" t:V.T, u:V.T after t, v:V.T after u "}", [n:XSP], K = 0 Q 0011001 k 0 11111 0100 Z n t
inst [Op k in ld4 1, st4 0; T Q Z K in 8b 0 00 32, 16b 1 00 64, 4h 0 01 32, 8h 1 01 64, 2s 0 10 32, 4s 1 10 64, 2d 1 11 64] Op "{" t:V.T, u:V.T after t, v:V.T after u, w:V.T after v "}", [n:XSP], K = 0 Q 0011001 k 0 11111 0000 Z n t
inst [T Q Z in 8b 0 00, 16b 1 00, 4h 0 01, 8h 1 01, 2s 0 10, 4s 1 10, 2d 1 11] ld1r "{" t:V.T "}", [n:XSP] = 0 Q 0011010 1 0 00000 1100 Z n t

# Ciphers and digests.
inst [Op k in aese 00100, aesd 00101, aesmc 00110, aesimc 00111] Op d:V.16b, n:V.16b = 01001110 00 10100 k 10 n d
inst [Op k in sha256h 100, sha256h2 101] Op d:Q, n:Q, m:V.4s = 01011110 00 0 m 0 k 00 n d
inst sha256su1 d:V.4s, n:V.4s, m:V.4s        = 01011110 00 0 m 0 110 00 n d
inst sha256su0 d:V.4s, n:V.4s                = 01011110 00 10100 00010 10 n d
inst eor3 d:V.16b, n:V.16b, m:V.16b, a:V.16b = 11001110 00 0 m 0 a n d
