---
name: explorer
description: See what the declarative native backend (Stogir, coil-stogir-declarative) did to a C, Coil or CIR program - every pass and rewrite rule that fired, the graph after each step, inlining decisions, and which source line each node and instruction is from. Use when asked why generated code looks as it does, which optimization is missing or did something, why a function was not inlined, what a backend change did to real programs, or to find code of some shape across a whole program.
---

# Explorer

`explorer` records a compile and answers questions about the recording. Ask it before reading pass sources or adding print statements: it says what happened, not what should have.

The project is `~/Documents/Code/projects/coil-stogir-declarative`. The program is `out/explorer` in the checkout that has a folder `explorer/`: the project's own, or its worktree `.worktrees/explorer`. This file is in that checkout, so follow the link of this skill's folder to find it. Without a window (Linux), it is `out/explorer-ask`, with the same commands.

`explorer --help` lists everything. Add `--json` to any command for one object. `explorer/README.md` explains more, and `explorer/TRACE.md` has the file format for what no command answers.

## Record

```sh
explorer record program.c --of hot        # program.c.trace; also .coil, .cir, .scir
explorer record -o t.trace -- COMMAND …   # any compiler built with this backend
```

- Record with `--of F,G` when only some functions matter. Add `--no-facts` for whole large programs.
- The recorders come from `explorer/compilers.sh cir c coil`. Build them again after changing the backend, or the trace shows the old one (`record` warns).
- Only optimized native code is traced: `-O0` and `--backend llvm` say nothing.

## Ask, from wide to narrow

| Question | Command |
|---|---|
| What is there, how large | `summary T [TEXT]` |
| How much came of each line | `source T F` |
| All that came of one line | `line T F N` |
| Which steps did something | `steps T F` |
| What one step did, and by which rules | `step T F N` |
| The graph then | `graph T F [N]` |
| How one value came to be | `node T F NODE` |
| The instructions, each with its line | `code T F` |
| Why a call was not inlined | `calls T F` |
| Which rules fired, or never do | `rules T [F] [--unused]` |
| What a rule or pass says | `rule T NAME`, `file T NAME` |

For "why is this not optimized": `code` for the instruction, `node` for its history, then `steps` and `step` around where it should have changed, and `file` for what the pass requires.

## Find what is left

```sh
explorer find T 'IF(_, ULT(_, _))' --in-loop    # a comparison and branch still in a loop
explorer find T 'ADD(x, x)'                     # one node twice
explorer find T udiv --code                     # by a word of an instruction
```

A pattern is over the last graph. `_` is anything, a small letter names a node, `CONST 8` is that constant, an operation without parentheses has any inputs, and `...` last allows more. Inputs are in the graph's order, and a node in a chain (a load, a branch) has what it comes after first, so look at `graph T F` first and copy a line's shape. An unknown operation is an error; no result means there is none.

## Compare two compiles

```sh
explorer compare before.trace after.trace       # functions, rules and calls that came out otherwise
explorer compare before.trace after.trace F     # the first step at which F parts, and the instructions
```

To see what a backend change did, record the same program with the compiler from before and from after. Functions are matched by name. It counts bytes and rules, not speed: measure a claim about speed.

## What misleads

- An instruction with no line is one the compiler gives none, such as the frame's or a counter some pass made. That is not an error.
- Before there is a schedule, a value is in no block; the graph shows where it would do.
- A function whose calls were all inlined has no code. `find` leaves it out.
- The whole Coil compiler is a 3 GB trace: seconds for a question, about 15 for `find` in the graphs, 30 for `compare`.

To show somebody: `explorer T --function F` opens the window (macOS), and `explorer shot T OUT.png` draws it to a file.
