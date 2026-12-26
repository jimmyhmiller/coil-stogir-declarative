# RISC-V's assembly, that of RV64GC (lang/asm.coil says how to read this), with the counts and
# sums of Zba and Zbb. Each instruction is four bytes: none is made two. What is not here is a located
# error, not a guess; tests/assembly.py asks LLVM's assembler the same of each.

comment "#"
separator ";"
ignore ".option"

names X 5 gpr = x0..x31, zero 0, ra 1, sp 2, gp 3, tp 4, t0..t2 5, s0..s1 8, fp 8, a0..a7 10, s2..s11 18, t3..t6 28
names F 5 simd = f0..f31, ft0..ft7 0, fs0..fs1 8, fa0..fa7 10, fs2..fs11 18, ft8..ft11 28
names ROUND 3 = rne 0, rtz 1, rdn 2, rup 3, rmm 4, dyn 7
names ORDER 4 = w 1, r 2, rw 3, o 4, ow 5, or 6, orw 7, i 8, iw 9, ir 10, irw 11, io 12, iow 13, ior 14, iorw 15
names CSR 12 = fflags 0x1, frm 0x2, fcsr 0x3, cycle 0xc00, time 0xc01, instret 0xc02, vl 0xc20, vtype 0xc21,
    vlenb 0xc22, sstatus 0x100, sie 0x104, stvec 0x105, scounteren 0x106, sscratch 0x140, sepc 0x141, scause 0x142,
    stval 0x143, sip 0x144, satp 0x180, mstatus 0x300, misa 0x301, medeleg 0x302, mideleg 0x303, mie 0x304,
    mtvec 0x305, mcounteren 0x306, mscratch 0x340, mepc 0x341, mcause 0x342, mtval 0x343, mip 0x344, mvendorid 0xf11,
    marchid 0xf12, mimpid 0xf13, mhartid 0xf14
zero 0

constraint r = gpr
constraint f = simd
constraint I = -2048..2047
constraint J = 0..0
constraint K = 0..31
constraint A = memory
constraint m = memory
constraint o = memory
constraint i = any symbol
constraint n = any
constraint s = symbol
constraint S = symbol
constraint g = gpr any symbol memory
constraint X = gpr any symbol memory

written gpr = X
written z gpr = X
written simd = F
memory "0({0})"
way "li {0}, {1}"
jump "j {0}"
known cc fflags frm fcsr vl vtype vxsat vxrm v0..v31

# ---- whole numbers

inst [Op h k in add 0000000 000, sub 0100000 000, sll 0000000 001, slt 0000000 010, sltu 0000000 011, xor 0000000 100, srl 0000000 101, sra 0100000 101,
        or 0000000 110, and 0000000 111, mul 0000001 000, mulh 0000001 001, mulhsu 0000001 010, mulhu 0000001 011, div 0000001 100, divu 0000001 101,
        rem 0000001 110, remu 0000001 111, sh1add 0010000 010, sh2add 0010000 100, sh3add 0010000 110, andn 0100000 111, orn 0100000 110, xnor 0100000 100,
        min 0000101 100, minu 0000101 101, max 0000101 110, maxu 0000101 111, rol 0110000 001, ror 0110000 101]
     Op d:X, n:X, m:X                        = h m n k d 0110011
inst [Op h k in addw 0000000 000, subw 0100000 000, sllw 0000000 001, srlw 0000000 101, sraw 0100000 101, mulw 0000001 000, divw 0000001 100, divuw 0000001 101,
        remw 0000001 110, remuw 0000001 111, rolw 0110000 001, rorw 0110000 101]
     Op d:X, n:X, m:X                        = h m n k d 0111011
inst [Op k in addi 000, add 000, slti 010, sltiu 011, xori 100, xor 100, ori 110, or 110, andi 111, and 111] Op d:X, n:X, i:s12 = i n k d 0010011
inst [Op in addiw, addw] Op d:X, n:X, i:s12  = i n 000 d 0011011
inst [Op h k in slli 000000 001, sll 000000 001, srli 000000 101, srl 000000 101, srai 010000 101, sra 010000 101, rori 011000 101] Op d:X, n:X, s:u6 = h s n k d 0010011
inst [Op h k in slliw 0000000 001, sllw 0000000 001, srliw 0000000 101, srlw 0000000 101, sraiw 0100000 101, sraw 0100000 101, roriw 0110000 101] Op d:X, n:X, s:u5 = h s n k d 0011011
inst [Op h k c in clz 011000000000 001 0010011, ctz 011000000001 001 0010011, cpop 011000000010 001 0010011, sext.b 011000000100 001 0010011, sext.h 011000000101 001 0010011,
        clzw 011000000000 001 0011011, ctzw 011000000001 001 0011011, cpopw 011000000010 001 0011011, rev8 011010111000 101 0010011, orc.b 001010000111 101 0010011, zext.h 000010000000 100 0111011]
     Op d:X, n:X                             = h n k d c
inst lui d:X, i:u20                          = i d 0110111
inst auipc d:X, i:u20                        = i d 0010111
inst lui d:X, "%hi" "(" s:symbol ")"         = 0{20} d 0110111 fix elf 26
inst addi d:X, n:X, "%lo" "(" s:symbol ")"   = 0{12} n 000 d 0010011 fix elf 27
inst nop                                     = 0{12} 00000 000 00000 0010011
inst mv d:X, n:X                             = 0{12} n 000 d 0010011
inst not d:X, n:X                            = 111111111111 n 100 d 0010011
inst neg d:X, m:X                            = 0100000 m 00000 000 d 0110011
inst negw d:X, m:X                           = 0100000 m 00000 000 d 0111011
inst sext.w d:X, n:X                         = 0{12} n 000 d 0011011
inst zext.b d:X, n:X                         = 000011111111 n 111 d 0010011
inst seqz d:X, n:X                           = 000000000001 n 011 d 0010011
inst snez d:X, m:X                           = 0000000 m 00000 011 d 0110011
inst sltz d:X, n:X                           = 0000000 00000 n 010 d 0110011
inst sgtz d:X, m:X                           = 0000000 m 00000 010 d 0110011
inst sgt d:X, m:X, n:X                       = 0000000 m n 010 d 0110011
inst sgtu d:X, m:X, n:X                      = 0000000 m n 011 d 0110011
# A number: twelve bits, or the high twenty and then the rest. More than 32 bits is for the program to make.
inst li d:X, i:s12                           = i 00000 000 d 0010011
inst li d:X, i:s20*4096                      = i d 0110111
inst li d:X, i:s32                           = (i + 2048)[31:12] d 0110111 then i[11:0] d 000 d 0011011

# ---- control

inst [Op k in beq 000, bne 001, blt 100, bge 101, bltu 110, bgeu 111] Op n:X, m:X, to:near12*2 = to[11:11] to[9:4] m n k to[3:0] to[10:10] 1100011
inst [Op k in bgt 100, ble 101, bgtu 110, bleu 111] Op n:X, m:X, to:near12*2 = to[11:11] to[9:4] n m k to[3:0] to[10:10] 1100011
inst [Op k in beqz 000, bnez 001, bltz 100, bgez 101] Op n:X, to:near12*2 = to[11:11] to[9:4] 00000 n k to[3:0] to[10:10] 1100011
inst [Op k in bgtz 100, blez 101] Op n:X, to:near12*2 = to[11:11] to[9:4] n 00000 k to[3:0] to[10:10] 1100011
inst jal d:X, to:near20*2                    = to[19:19] to[9:0] to[10:10] to[18:11] d 1101111
inst jal to:near20*2                         = to[19:19] to[9:0] to[10:10] to[18:11] 00001 1101111
inst j to:near20*2                           = to[19:19] to[9:0] to[10:10] to[18:11] 00000 1101111
inst jalr d:X, i:s12 (n:X)                   = i n 000 d 1100111
inst jalr d:X, n:X, i:s12                    = i n 000 d 1100111
inst jalr d:X, n:X                           = 0{12} n 000 d 1100111
inst jalr n:X                                = 0{12} n 000 00001 1100111
inst jr n:X                                  = 0{12} n 000 00000 1100111
inst ret                                     = 0{12} 00001 000 00000 1100111
# Two instructions, which the linker fills in together.
inst call s:symbol                           = 0{20} 00001 0010111 fix elf 19 then 0{12} 00001 000 00001 1100111
inst tail s:symbol                           = 0{20} 00110 0010111 fix elf 19 then 0{12} 00110 000 00000 1100111

# ---- the system

inst [Op h in ecall 000000000000, ebreak 000000000001, sret 000100000010, wfi 000100000101, mret 001100000010] Op = h 00000 000 00000 1110011
inst sfence.vma                              = 0001001 00000 00000 000 00000 1110011
inst sfence.vma n:X, m:X                     = 0001001 m n 000 00000 1110011
inst fence                                   = 0000 1111 1111 00000 000 00000 0001111
inst fence p:ORDER, s:ORDER                  = 0000 p s 00000 000 00000 0001111
inst fence.tso                               = 1000 0011 0011 00000 000 00000 0001111
inst fence.i                                 = 0{12} 00000 001 00000 0001111
inst pause                                   = 0000 0001 0000 00000 000 00000 0001111
inst unimp                                   = 110000000000 00000 001 00000 1110011
inst [Op k in csrrw 001, csrrs 010, csrrc 011; K in CSR, u12] Op d:X, c:K, n:X = c n k d 1110011
inst [Op k in csrrwi 101, csrrsi 110, csrrci 111, csrrw 101, csrrs 110, csrrc 111; K in CSR, u12] Op d:X, c:K, i:u5 = c i k d 1110011
inst [K in CSR, u12] csrr d:X, c:K           = c 00000 010 d 1110011
inst [Op k in csrw 001, csrs 010, csrc 011; K in CSR, u12] Op c:K, n:X = c n k 00000 1110011
inst [Op k in csrwi 101, csrsi 110, csrci 111, csrw 101, csrs 110, csrc 111; K in CSR, u12] Op c:K, i:u5 = c i k 00000 1110011
inst [Op c in rdcycle 110000000000, rdtime 110000000001, rdinstret 110000000010, frcsr 000000000011, frrm 000000000010, frflags 000000000001] Op d:X = c 00000 010 d 1110011
inst [Op c in fscsr 000000000011, fsrm 000000000010, fsflags 000000000001] Op n:X = c n 001 00000 1110011
inst [Op c in fscsr 000000000011, fsrm 000000000010, fsflags 000000000001] Op d:X, n:X = c n 001 d 1110011

# ---- memory

inst [Op k in lb 000, lh 001, lw 010, ld 011, lbu 100, lhu 101, lwu 110] Op d:X, i:s12 (n:X) = i n k d 0000011
inst [Op k in lb 000, lh 001, lw 010, ld 011, lbu 100, lhu 101, lwu 110] Op d:X, (n:X)       = 0{12} n k d 0000011
inst [Op k in lb 000, lh 001, lw 010, ld 011, lbu 100, lhu 101, lwu 110] Op d:X, "%lo" "(" s:symbol ")" (n:X) = 0{12} n k d 0000011 fix elf 27
inst [Op k in sb 000, sh 001, sw 010, sd 011] Op m:X, i:s12 (n:X) = i[11:5] m n k i[4:0] 0100011
inst [Op k in sb 000, sh 001, sw 010, sd 011] Op m:X, (n:X)       = 0{7} m n k 00000 0100011
inst [Op k in flw 010, fld 011] Op d:F, i:s12 (n:X)  = i n k d 0000111
inst [Op k in flw 010, fld 011] Op d:F, (n:X)        = 0{12} n k d 0000111
inst [Op k in fsw 010, fsd 011] Op m:F, i:s12 (n:X)  = i[11:5] m n k i[4:0] 0100111
inst [Op k in fsw 010, fsd 011] Op m:F, (n:X)        = 0{7} m n k 00000 0100111

# ---- atomics: with an address in a register, and `0` before it or not

inst [Op q k in lr.w 00 010, lr.w.aq 10 010, lr.w.rl 01 010, lr.w.aqrl 11 010, lr.d 00 011, lr.d.aq 10 011, lr.d.rl 01 011, lr.d.aqrl 11 011] Op d:X, (n:X) = 00010 q 00000 n k d 0101111
inst [Op q k in sc.w 00 010, sc.w.aq 10 010, sc.w.rl 01 010, sc.w.aqrl 11 010, sc.d 00 011, sc.d.aq 10 011, sc.d.rl 01 011, sc.d.aqrl 11 011] Op d:X, m:X, (n:X) = 00011 q m n k d 0101111
inst [Op q k in amoswap.w 00 010, amoswap.w.aq 10 010, amoswap.w.rl 01 010, amoswap.w.aqrl 11 010, amoswap.d 00 011, amoswap.d.aq 10 011, amoswap.d.rl 01 011, amoswap.d.aqrl 11 011] Op d:X, m:X, (n:X) = 00001 q m n k d 0101111
inst [Op q k in amoadd.w 00 010, amoadd.w.aq 10 010, amoadd.w.rl 01 010, amoadd.w.aqrl 11 010, amoadd.d 00 011, amoadd.d.aq 10 011, amoadd.d.rl 01 011, amoadd.d.aqrl 11 011] Op d:X, m:X, (n:X) = 00000 q m n k d 0101111
inst [Op q k in amoxor.w 00 010, amoxor.w.aq 10 010, amoxor.w.rl 01 010, amoxor.w.aqrl 11 010, amoxor.d 00 011, amoxor.d.aq 10 011, amoxor.d.rl 01 011, amoxor.d.aqrl 11 011] Op d:X, m:X, (n:X) = 00100 q m n k d 0101111
inst [Op q k in amoand.w 00 010, amoand.w.aq 10 010, amoand.w.rl 01 010, amoand.w.aqrl 11 010, amoand.d 00 011, amoand.d.aq 10 011, amoand.d.rl 01 011, amoand.d.aqrl 11 011] Op d:X, m:X, (n:X) = 01100 q m n k d 0101111
inst [Op q k in amoor.w 00 010, amoor.w.aq 10 010, amoor.w.rl 01 010, amoor.w.aqrl 11 010, amoor.d 00 011, amoor.d.aq 10 011, amoor.d.rl 01 011, amoor.d.aqrl 11 011] Op d:X, m:X, (n:X) = 01000 q m n k d 0101111
inst [Op q k in amomin.w 00 010, amomin.w.aq 10 010, amomin.w.rl 01 010, amomin.w.aqrl 11 010, amomin.d 00 011, amomin.d.aq 10 011, amomin.d.rl 01 011, amomin.d.aqrl 11 011] Op d:X, m:X, (n:X) = 10000 q m n k d 0101111
inst [Op q k in amomax.w 00 010, amomax.w.aq 10 010, amomax.w.rl 01 010, amomax.w.aqrl 11 010, amomax.d 00 011, amomax.d.aq 10 011, amomax.d.rl 01 011, amomax.d.aqrl 11 011] Op d:X, m:X, (n:X) = 10100 q m n k d 0101111
inst [Op q k in amominu.w 00 010, amominu.w.aq 10 010, amominu.w.rl 01 010, amominu.w.aqrl 11 010, amominu.d 00 011, amominu.d.aq 10 011, amominu.d.rl 01 011, amominu.d.aqrl 11 011] Op d:X, m:X, (n:X) = 11000 q m n k d 0101111
inst [Op q k in amomaxu.w 00 010, amomaxu.w.aq 10 010, amomaxu.w.rl 01 010, amomaxu.w.aqrl 11 010, amomaxu.d 00 011, amomaxu.d.aq 10 011, amomaxu.d.rl 01 011, amomaxu.d.aqrl 11 011] Op d:X, m:X, (n:X) = 11100 q m n k d 0101111
inst [Op q k in lr.w 00 010, lr.w.aq 10 010, lr.w.rl 01 010, lr.w.aqrl 11 010, lr.d 00 011, lr.d.aq 10 011, lr.d.rl 01 011, lr.d.aqrl 11 011] Op d:X, 0 (n:X) = 00010 q 00000 n k d 0101111
inst [Op q k in sc.w 00 010, sc.w.aq 10 010, sc.w.rl 01 010, sc.w.aqrl 11 010, sc.d 00 011, sc.d.aq 10 011, sc.d.rl 01 011, sc.d.aqrl 11 011] Op d:X, m:X, 0 (n:X) = 00011 q m n k d 0101111
inst [Op q k in amoswap.w 00 010, amoswap.w.aq 10 010, amoswap.w.rl 01 010, amoswap.w.aqrl 11 010, amoswap.d 00 011, amoswap.d.aq 10 011, amoswap.d.rl 01 011, amoswap.d.aqrl 11 011] Op d:X, m:X, 0 (n:X) = 00001 q m n k d 0101111
inst [Op q k in amoadd.w 00 010, amoadd.w.aq 10 010, amoadd.w.rl 01 010, amoadd.w.aqrl 11 010, amoadd.d 00 011, amoadd.d.aq 10 011, amoadd.d.rl 01 011, amoadd.d.aqrl 11 011] Op d:X, m:X, 0 (n:X) = 00000 q m n k d 0101111
inst [Op q k in amoxor.w 00 010, amoxor.w.aq 10 010, amoxor.w.rl 01 010, amoxor.w.aqrl 11 010, amoxor.d 00 011, amoxor.d.aq 10 011, amoxor.d.rl 01 011, amoxor.d.aqrl 11 011] Op d:X, m:X, 0 (n:X) = 00100 q m n k d 0101111
inst [Op q k in amoand.w 00 010, amoand.w.aq 10 010, amoand.w.rl 01 010, amoand.w.aqrl 11 010, amoand.d 00 011, amoand.d.aq 10 011, amoand.d.rl 01 011, amoand.d.aqrl 11 011] Op d:X, m:X, 0 (n:X) = 01100 q m n k d 0101111
inst [Op q k in amoor.w 00 010, amoor.w.aq 10 010, amoor.w.rl 01 010, amoor.w.aqrl 11 010, amoor.d 00 011, amoor.d.aq 10 011, amoor.d.rl 01 011, amoor.d.aqrl 11 011] Op d:X, m:X, 0 (n:X) = 01000 q m n k d 0101111
inst [Op q k in amomin.w 00 010, amomin.w.aq 10 010, amomin.w.rl 01 010, amomin.w.aqrl 11 010, amomin.d 00 011, amomin.d.aq 10 011, amomin.d.rl 01 011, amomin.d.aqrl 11 011] Op d:X, m:X, 0 (n:X) = 10000 q m n k d 0101111
inst [Op q k in amomax.w 00 010, amomax.w.aq 10 010, amomax.w.rl 01 010, amomax.w.aqrl 11 010, amomax.d 00 011, amomax.d.aq 10 011, amomax.d.rl 01 011, amomax.d.aqrl 11 011] Op d:X, m:X, 0 (n:X) = 10100 q m n k d 0101111
inst [Op q k in amominu.w 00 010, amominu.w.aq 10 010, amominu.w.rl 01 010, amominu.w.aqrl 11 010, amominu.d 00 011, amominu.d.aq 10 011, amominu.d.rl 01 011, amominu.d.aqrl 11 011] Op d:X, m:X, 0 (n:X) = 11000 q m n k d 0101111
inst [Op q k in amomaxu.w 00 010, amomaxu.w.aq 10 010, amomaxu.w.rl 01 010, amomaxu.w.aqrl 11 010, amomaxu.d 00 011, amomaxu.d.aq 10 011, amomaxu.d.rl 01 011, amomaxu.d.aqrl 11 011] Op d:X, m:X, 0 (n:X) = 11100 q m n k d 0101111

# ---- floating point: rounded as the program has it set, or as is said

inst [Op h in fadd.s 00000, fsub.s 00001, fmul.s 00010, fdiv.s 00011] Op d:F, n:F, m:F = h 00 m n 111 d 1010011
inst [Op h in fadd.s 00000, fsub.s 00001, fmul.s 00010, fdiv.s 00011] Op d:F, n:F, m:F, r:ROUND = h 00 m n r d 1010011
inst fsqrt.s d:F, n:F                         = 01011 00 00000 n 111 d 1010011
inst [Op k in fsgnj.s 000, fsgnjn.s 001, fsgnjx.s 010] Op d:F, n:F, m:F = 00100 00 m n k d 1010011
inst [Op k in fmv.s 000, fneg.s 001, fabs.s 010] Op d:F, n:F = 00100 00 n n k d 1010011
inst [Op k in fmin.s 000, fmax.s 001] Op d:F, n:F, m:F = 00101 00 m n k d 1010011
inst [Op k in fle.s 000, flt.s 001, feq.s 010] Op d:X, n:F, m:F = 10100 00 m n k d 1010011
inst fclass.s d:X, n:F                        = 11100 00 00000 n 001 d 1010011
inst [Op c in fmadd.s 1000011, fmsub.s 1000111, fnmsub.s 1001011, fnmadd.s 1001111] Op d:F, n:F, m:F, a:F = a 00 m n 111 d c
inst [Op k in fcvt.w.s 00000, fcvt.wu.s 00001, fcvt.l.s 00010, fcvt.lu.s 00011] Op d:X, n:F, r:ROUND = 11000 00 k n r d 1010011
inst [Op k in fcvt.w.s 00000, fcvt.wu.s 00001, fcvt.l.s 00010, fcvt.lu.s 00011] Op d:X, n:F = 11000 00 k n 111 d 1010011
inst [Op k in fcvt.s.w 00000, fcvt.s.wu 00001, fcvt.s.l 00010, fcvt.s.lu 00011] Op d:F, n:X = 11010 00 k n 111 d 1010011
inst [Op h in fadd.d 00000, fsub.d 00001, fmul.d 00010, fdiv.d 00011] Op d:F, n:F, m:F = h 01 m n 111 d 1010011
inst [Op h in fadd.d 00000, fsub.d 00001, fmul.d 00010, fdiv.d 00011] Op d:F, n:F, m:F, r:ROUND = h 01 m n r d 1010011
inst fsqrt.d d:F, n:F                         = 01011 01 00000 n 111 d 1010011
inst [Op k in fsgnj.d 000, fsgnjn.d 001, fsgnjx.d 010] Op d:F, n:F, m:F = 00100 01 m n k d 1010011
inst [Op k in fmv.d 000, fneg.d 001, fabs.d 010] Op d:F, n:F = 00100 01 n n k d 1010011
inst [Op k in fmin.d 000, fmax.d 001] Op d:F, n:F, m:F = 00101 01 m n k d 1010011
inst [Op k in fle.d 000, flt.d 001, feq.d 010] Op d:X, n:F, m:F = 10100 01 m n k d 1010011
inst fclass.d d:X, n:F                        = 11100 01 00000 n 001 d 1010011
inst [Op c in fmadd.d 1000011, fmsub.d 1000111, fnmsub.d 1001011, fnmadd.d 1001111] Op d:F, n:F, m:F, a:F = a 01 m n 111 d c
inst [Op k in fcvt.w.d 00000, fcvt.wu.d 00001, fcvt.l.d 00010, fcvt.lu.d 00011] Op d:X, n:F, r:ROUND = 11000 01 k n r d 1010011
inst [Op k in fcvt.w.d 00000, fcvt.wu.d 00001, fcvt.l.d 00010, fcvt.lu.d 00011] Op d:X, n:F = 11000 01 k n 111 d 1010011
inst [Op k r in fcvt.d.w 00000 000, fcvt.d.wu 00001 000, fcvt.d.l 00010 111, fcvt.d.lu 00011 111] Op d:F, n:X = 11010 01 k n r d 1010011
inst fcvt.s.d d:F, n:F                       = 01000 00 00001 n 111 d 1010011
inst fcvt.d.s d:F, n:F                       = 01000 01 00000 n 000 d 1010011
inst [Op in fmv.x.w, fmv.x.s] Op d:X, n:F    = 11100 00 00000 n 000 d 1010011
inst [Op in fmv.w.x, fmv.s.x] Op d:F, n:X    = 11110 00 00000 n 000 d 1010011
inst fmv.x.d d:X, n:F                        = 11100 01 00000 n 000 d 1010011
inst fmv.d.x d:F, n:X                        = 11110 01 00000 n 000 d 1010011
