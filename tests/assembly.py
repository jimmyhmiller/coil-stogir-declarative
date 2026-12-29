#!/usr/bin/env python3
"""The assembler of inline assembly (rt/assembler.coil) against LLVM's.

    tests/assembly.py ASSEMBLER [LLVM_BIN]

ASSEMBLER is tests/assembler.coil, built. It writes examples of every instruction in each machine's table
(targets/*/*.asm); both assemblers are given each, and what one makes of it the other is to: the same bytes,
or on x86-64, where many instructions can be said in two ways, bytes that are the same instruction. What this
one takes and LLVM's refuses is wrong too. Then texts of several lines, with labels, numbers and what is
between instructions, and texts that are to be refused, with what is to be said of them.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

LLVM = {
    "a64": ["--triple=aarch64-linux-gnu", "--mattr=+v8.6a,+ecv,+lse,+crc,+aes,+sha2,+sha3,+rcpc,+bti,+pauth,+fp16fml,+fullfp16"],
    "a64 macho": ["--triple=arm64-apple-macos"],
    "x64": ["--triple=x86_64-linux-gnu"],
    "riscv64": ["--triple=riscv64-linux-gnu", "--mattr=+m,+a,+f,+d,+zba,+zbb,+zihintpause,+zifencei,-c,-relax"],
}
# Names GNU's assembler has, and LLVM's does not.
GNU = re.compile(r"\bip[01]\b|@g?o?t?page")

# Several lines each, to be the same bytes.
TEXTS = [
    ("a64", "att", r"1: ldxr w8, [x0]\nadd w8, w8, #1\nstxr w9, w8, [x0]\ncbnz w9, 1b"),
    ("a64", "att", r"cbz x0, 2f\nb 1f\n2: nop\n1: b.ne 2b\n.Lout: tbz w3, #4, .Lout"),
    ("a64", "att", r"mov x0, #(1 << 12) | 3 // a comment\nadd x1, x2, #4*3+1 /* and\n another */ ; nop"),
    ("a64", "att", r"b 3f\n.word 0x12345678, 3f - .\n3: .byte 1,2,3,4\n.inst 0xd503201f\n.quad -1"),
    ("a64", "att", r"MOV X0, X1\nldr x3, [sp, #-16]!\nstp x29, x30, [sp, #-16]!\nldp x29, x30, [sp], #16\nmov sp, x3\nadd x3, sp, x4\nadd x3, sp, w4, sxtw #2"),
    ("a64", "att", r"fcmp d0, #0.0\nfmov d1, #1.0\nmov w0, #0xffffffff\nmov x0, #0xffff0000ffff0000\nmov w1, #-2\nmsr nzcv, x3"),
    ("a64 macho", "att", r"adrp x0, _outside@PAGE\nadd x0, x0, _outside@PAGEOFF\nadrp x1, _outside@GOTPAGE\nldr x1, [x1, _outside@GOTPAGEOFF]\nldr x0, [x0, _outside@PAGEOFF] ; a comment\nnop %% nop\nbl _outside"),
    ("x64", "att", r"1: lock; cmpxchgl %ecx, (%rdx)\njne 1b\npause\njmp 2f\n.skip"[:-7] + r"\n2: ret"),
    ("x64", "att", r"lock cmpxchgq %rcx, 8(%rdx,%rsi,2)\nrep movsb\nrep; nop\nxchgb %al, (%rdi)"),
    ("x64", "att", r"jmp 1f\n" + r"movabsq $0x1122334455667788, %rax\n" * 13 + r"1: jne 1b"),
    ("x64", "att", r"jmp 1f\n" + r"movabsq $0x1122334455667788, %rax\n" * 12 + r"1: jne 1b"),
    ("x64", "att", r"leaq 1f(%rip), %rax\ncmpl $1, 1f(%rip)\nnop\n1: movl $5, %eax\ncallq *%rax\ncall *(%rax)\njmp *8(%rax,%rcx,8)"),
    ("x64", "att", r"mov %rsp, %rbp\nmovb %ah, (%rax)\nmovb %sil, (%rax)\nmovw $0x1234, %r9w\nmovq %fs:0, %rax\nmovq %gs:(%rax), %rcx\nmovl 4(%esp), %eax\nmovq (%r13), %r12"),
    ("x64", "intel", r"mov rax, qword ptr [rbx + rcx*4 + 16]\nmov dword ptr [rsp], 5\nlea rdi, [rip + 1f]\n1: mov eax, fs:[0x28]\ncmp byte ptr [rdi], 3\nmov r8, [r9]\ncall rax\ncall qword ptr [rax]\nsete al"),
    ("x64", "intel", r"mov rax, [rsp+rcx]\nmov rax, [rcx+rsp]\nmov rax, [rbp]\nmov rax, [4*rcx]\nmov rax, [rcx*8 + 8 - 4]\nshl rax, 1\nshl rax, cl\nmovzx eax, byte ptr [rcx]\nmovsxd rax, ecx\npush rbx\npop r12\nmovsxd rax, [rcx]\nadd [rcx], eax\nxchg [rax], ecx\nshld [rax], ecx, 3\nsete [rax]\npush [rax]"),
    ("x64", "intel", r"mov eax, 1\n.att_syntax\nmovl $1, %eax\n.intel_syntax noprefix\nmov eax, 1"),
    ("riscv64", "att", r"1: lr.w.aq a0, (a1)\nbne a0, a2, 2f\nsc.w.rl a3, a4, (a1)\nbnez a3, 1b\n2: ret"),
    ("riscv64", "att", r"li a0, 0x7fffffff\nli a0, -5\nld a1, 8(sp) # a comment\nsd a1, -8(s0); nop\n.4byte 0x100073\nj 1f\n1: csrr t0, cycle"),
]
# To be refused: the machine, the dialect, the text, its line, and words of what is said.
REFUSED = [
    ("a64", "att", r"nop\nfrobnicate x0", 2, "no instruction is called `frobnicate`"),
    ("a64", "att", "add x0, x1, #4097", 1, "out of its range"),
    ("a64", "att", "add x0, w1, x2", 1, "takes no such operands"),
    ("a64", "att", "ldr x0, [x1, #3", 1, "takes no such operands"),
    ("a64", "att", r"1:\n.section .text", 2, "directive `.section`"),
    ("a64", "att", r".p2align 4\nnop", 1, "directive `.p2align`"),
    ("a64", "att", r"a: nop\na: nop", 2, "is there twice"),
    ("a64", "att", ".byte 1", 1, "no whole number of instructions"),
    ("a64", "att", "ld1 {v0.16b, v2.16b}, [x0]", 1, "takes no such operands"),
    ("a64", "att", "ld2 {v0.8h, v2.8h}, [x0]", 1, "takes no such operands"),
    ("a64", "att", "st4 {v0.16b, v1.16b, v3.16b, v4.16b}, [x0]", 1, "takes no such operands"),
    ("a64", "att", "shrn v0.8b, v1.8h, #0", 1, "out of its range"),
    ("a64", "att", "shrn2 v0.8h, v1.4s, #17", 1, "out of its range"),
    ("a64", "att", "ubfx w0, w1, #30, #5", 1, "takes no such operands"),
    ("a64", "att", "/* no end", 1, "a comment has no end"),
    ("a64", "att", ".word outside", 1, "no addresses"),
    ("a64", "att", "cbz x0, 1f", 1, "takes no such operands"),
    ("x64", "att", "incl %rax", 1, "takes no such operands"),
    ("x64", "att", "inc (%rax)", 1, "how wide"),
    ("x64", "att", "addq $5, 3(%rax,%rsp)", 1, "takes no such operands"),
    ("x64", "att", "movb %ah, %sil", 1, "takes no such operands"),
    ("x64", "att", "addq $0x123456789, %rax", 1, "out of its range"),
    ("x64", "att", "mov rax, rbx", 1, "takes no such operands"),
    ("x64", "att", "vaddps %ymm0, %ymm1, %ymm2", 1, "no instruction is called `vaddps`"),
    ("x64", "intel", "inc [rax]", 1, "how wide"),
    ("x64", "intel", "movzx eax, [rcx]", 1, "how wide"),
    ("x64", "intel", "crc32 eax, [rcx]", 1, "how wide"),
    ("x64", "intel", "cvtsi2sd xmm0, [rax]", 1, "how wide"),
    ("x64", "intel", "push dword ptr [rax]", 1, "takes no such operands"),
    ("x64", "intel", "mov eax, qword ptr [rbx]", 1, "takes no such operands"),
    ("riscv64", "att", "li a0, 0x7fffffff9a", 1, "out of its range"),
    ("riscv64", "att", "addi a0, a1, 2048", 1, "out of its range"),
]


def run(*command: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(part) for part in command], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)


def ours(assembler: Path, work: Path, lines: list[str]) -> list[str]:
    asked = work / "lines"
    asked.write_text("".join(line + "\n" for line in lines))
    result = run(assembler, asked)
    if result.returncode or len(found := result.stdout.splitlines()) != len(lines):
        raise SystemExit(f"assembly: FAIL: the assembler stopped:\n{result.stderr}")
    return found


def theirs(tools: Path, work: Path, machine: str, texts: list[tuple[str, str]]) -> list[str]:
    """What LLVM's makes of each text, in hexadecimal, or "" if it refuses it."""
    refused: set[int] = set()
    source, made = work / f"{machine}.s", work / f"{machine}.o"
    while True:
        out, owner = [], []
        for i, (dialect, text) in enumerate(texts):
            part = [f".globl T{i}", f"T{i}:"]
            if machine == "x64":
                part.append(".intel_syntax noprefix" if dialect == "intel" else ".att_syntax")
            if i not in refused:
                part += text.replace(r"\n", "\n").split("\n")
            out += part
            owner += [i] * len(part)
        out.append("Tend:")
        source.write_text("\n".join(out) + "\n")
        result = run(tools / "llvm-mc", *LLVM[machine], "--filetype=obj", source, "-o", made)
        if result.returncode == 0:
            break
        wrong = {owner[int(line) - 1] for line in re.findall(r"^[^:\n]+:(\d+):\d+: error", result.stderr, re.M)}
        if not wrong - refused:
            raise SystemExit(f"assembly: FAIL: llvm-mc:\n{result.stderr[:2000]}")
        refused |= wrong
    code = work / f"{machine}.bin"
    dumped = run(tools / "llvm-objcopy", f"--dump-section={'__TEXT,__text' if 'macho' in machine else '.text'}={code}", made, work / "unused")
    if dumped.returncode:
        raise SystemExit(f"assembly: FAIL: llvm-objcopy:\n{dumped.stderr}")
    raw, at = code.read_bytes(), {}
    for line in run(tools / "llvm-nm", made).stdout.splitlines():
        parts = line.split()
        if parts[-1].startswith("T"):
            at[parts[-1]] = int(parts[0], 16)
    ends = [at[f"T{i}"] for i in range(len(texts))] + [at["Tend"]]
    return ["" if i in refused else raw[ends[i]:ends[i + 1]].hex() for i in range(len(texts))]


def meanings(tools: Path, codes: list[str]) -> list[str]:
    """x86-64 bytes as instructions, to know two ways to say one."""
    given = "".join("".join(f"0x{code[k:k + 2]} " for k in range(0, len(code), 2)) + "0x90 0xf4\n" for code in codes)
    result = subprocess.run([tools / "llvm-mc", "--disassemble", "--triple=x86_64", "--output-asm-variant=1"], input=given, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
    parts = re.split(r"\n\tnop\n\thlt", "\n" + result.stdout)
    return [part.strip() for part in parts]


def main() -> None:
    assembler = Path(sys.argv[1]).resolve()
    tools = Path(sys.argv[2] if len(sys.argv) > 2 else "/opt/homebrew/opt/llvm/bin")
    bad = 0
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        for machine in LLVM:
            lines = [] if " " in machine else [line for line in dict.fromkeys(run(assembler, "--examples", machine).stdout.splitlines()) if not GNU.search(line)]
            texts = [(line.split("|", 1)[0], r"1:\n" + line.split("|", 1)[1]) for line in lines]
            texts += [(dialect, text) for of, dialect, text in TEXTS if of == machine]
            mine = [found.split(" ")[0] if not found.startswith("!") else found
                    for found in ours(assembler, work, [f"{machine if ' ' in machine else machine + ' elf'} {dialect}|{text}" for dialect, text in texts])]
            llvm = theirs(tools, work, machine, texts)
            apart = [i for i in range(len(texts)) if mine[i] != llvm[i] and not (mine[i].startswith("!") and not llvm[i])]
            if machine == "x64":
                both = [i for i in apart if llvm[i] and not mine[i].startswith("!")]
                said = meanings(tools, [code for i in both for code in (mine[i], llvm[i])])
                if len(said) >= 2 * len(both):
                    same = {i for k, i in enumerate(both) if said[2 * k] == said[2 * k + 1]}
                    apart = [i for i in apart if i not in same]
            taken = sum(1 for found in mine if not found.startswith("!"))
            print(f"{machine}: {len(texts)} texts, {taken} assembled, {len(apart)} not as LLVM's")
            for i in apart[:int(sys.argv[3]) if len(sys.argv) > 3 else 25]:
                print(f"  {texts[i][0]} {texts[i][1]}\n    here {mine[i]}\n    LLVM {llvm[i] or 'refuses it'}")
            bad += len(apart)
        found = ours(assembler, work, [f"{machine} elf {dialect}|{text}" for machine, dialect, text, _, _ in REFUSED])
        for (machine, dialect, text, line, words), said in zip(REFUSED, found):
            if not said.startswith(f"! {line}: ") or words not in said:
                print(f"  {machine} {dialect} {text}\n    was to be refused on line {line} ({words}), and is: {said}")
                bad += 1
    if bad:
        raise SystemExit(f"assembly: FAIL: {bad}")
    print("assembly: ok")


if __name__ == "__main__":
    main()
