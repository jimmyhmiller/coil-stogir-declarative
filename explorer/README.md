# Explorer

What the compiler did to a program, step by step: every pass that ran, every rule that fired, the graph after each, and which line of the program each node and each instruction is from. It is one program, in Coil: a Mac window, and commands that say the same in text or JSON.

```sh
explorer/compilers.sh                 # builds the compilers and out/explorer
out/explorer program.c                # record it and open the window; save it, and the window follows
```

`compilers.sh` puts this checkout's backend in the C compiler, the Coil compiler and the CIR reader, all in `out/`. Run it again after changing the backend. Nothing in the explorer lists passes, rules or columns, so a new one shows up by itself.

## The window

On the left are the functions and the steps. Each step says how many nodes it added, changed and took away; those that did nothing are left out until you choose **every step**. The strip along the top is the size of the graph after each step.

The rest is panes, side by side: open and close them along the top, drag the lines between them, and use **only** and **×** at the head of each.

| Pane | |
|---|---|
| Source | The program. Its other files (a header, a macro's file) are by its name. |
| Input | The function as the backend was given it. |
| Graph | The function after the step. Green is new, yellow is changed. **boxes** draws each value with lines from what it is made of. |
| Code | The machine code, as it is at the end. |
| Rules | Each rule that fired in this function, how often, and its text. |
| Calls | What was inlined and what was not, with the numbers that decided it. |
| Passes | How often each ran, how often it did something, and how long it took. |

### What leads to what

Every line of the program that something in the function is from has a color, and what came of it has the same one: the lines of the input, the edge of a node, the instructions. A line with a colored number and no color behind it left no instruction.

Point at anything, a line, a node or an instruction, and what it is tied to lights up in every pane; the line at the bottom says it in words. What came by way of an inlined call is fainter. Click, and the other panes go there.

**Details**, on the right, has what you chose. For a line that is its instructions, its nodes, and each step that did something to them. For a node: what it is made from, what uses it, its history, the instructions and the selection rule it ended in, and all the passes wrote down about it. With nothing chosen it has the step. Names of files open the file at that line.

An instruction without a color is one the compiler gives no line: it opens the frame, or a pass made it (the counter of a loop it rewrote, say) and did not say for what.

If it was opened with a program, the window compiles it again when one of its files is saved, and stays at the function and step it was at. If it does not compile, the window says why and keeps what it had.

Before there is a schedule a value belongs to no block. It is drawn in the block where it would do, and the line below the graph says so.

| Key | |
|---|---|
| ← → | The step before or after |
| `[` `]` | The function before or after |
| `s` `i` `g` `c` `r` `l` `p`, `d` | Open or close Source, Input, Graph, Code, Rules, Calls, Passes; Details |
| `v`, `a` | Values as boxes; every step |
| `f`, `+`, `-` | All of the graph; nearer; further. Pinch and ⌘-scroll do it too |
| a number, return | That node |
| esc | Let go of what was chosen, or close a file of the compiler |
| ⌘C | Copy the command that says the same as the window, to give to somebody else |

## From a terminal, or an AI

```sh
out/explorer record program.c --of total     # program.c.trace
out/explorer summary program.c.trace
out/explorer source  program.c.trace total
out/explorer line    program.c.trace total 12
out/explorer steps   program.c.trace total
out/explorer step    program.c.trace total 72
out/explorer node    program.c.trace total 134
```

`out/explorer --help` lists them all. With `--json` a command answers with one object. A good order of questions is `summary`, then `source` for how much is made of each line, `line` for all that came of one, `steps` for what did something, `step` for the rules and nodes of one, `node` for how one value came to be, and `code` for the instructions, each with its line. `calls` says why something was not inlined, `rules --unused` which rules never fired, and `rule NAME` and `file NAME` what the compiler itself says.

Two commands are about a whole program at once:

```sh
out/explorer find    program.c.trace 'IF(_, ULT(_, _))' --in-loop   # what is left in the last graphs
out/explorer find    program.c.trace udiv --code                    # or in the instructions
out/explorer compare before.trace after.trace                       # what a change to the backend did
out/explorer compare before.trace after.trace total                 # where one function parts, and into what
```

In a pattern `_` is anything, a name in small letters is a node (twice the same name, the same node), `CONST 8` a constant, an operation without parentheses has any inputs, and `...` at the end lets there be more. Inputs are as the graph has them: the first of a load or a branch is what it comes after. `compare` matches functions by name and leaves out what is the same.

`skill/explorer` is a skill for Claude that says all this briefly. `ln -s "$PWD/explorer/skill/explorer" ~/.claude/skills/explorer` makes it known in every project.

`explorer shot TRACE OUT.png` writes what the window would show. [TRACE.md](TRACE.md) has the format, for what the commands do not answer.

A large function is a lot to write: SQLite's `sqlite3VdbeExec` has 25,000 nodes, and with `sqlite3Select` is 92 MB. Choose functions with `--of`, or leave out the passes' columns with `--no-facts`.

A whole large program works too. The Coil compiler itself, 42,809 functions and 3.1 GB, takes about two minutes to record and four seconds to open:

```
(cd out/coil/src/compiler && $W/out/explorer record --no-facts --home $W -o $W/out/coil-trace/coil.trace -- \
  $W/out/coil/build/bin/coil-candidate build --release --backend native --stdlib $W/out/coil/src/stdlib -o $W/out/coil-trace/coil)
out/explorer out/coil-trace/coil.trace --function rewrite.lower.return-value
```

Files in the backend's and Coil's own languages (`.pass`, `.isa`, `.lower`) are shown as they were written. What a language adds of its own has no line there, and is put at the file's first.

`$W` is the top of this repository. `--backend native` is needed: `--release` uses LLVM otherwise, which tells of nothing. In the window `/` (or "find") looks for a function by any part of its name: type, up and down go through what is found, return keeps the list, escape shows all again. Functions with no code of their own, because every call of them was replaced or nothing calls them, are last in the list.

## Its parts

- `../rt/trace.coil` writes the trace. The languages in `../lang/` call it from what they generate.
- `front-ends/` has what the C and Coil compilers need so that they say which line each value is from. `compilers.sh` applies it to its own copies, never to their checkouts. The place for it is those projects; once it is there, `compilers.sh` leaves it out.
- `trace/` is a library that reads one: `links.coil` ties lines, nodes and instructions together, `story.coil` has the graph after any step, `facts.coil` the columns, `blocks.coil` the blocks, `layout.coil` where they are drawn, `record.coil` runs a compiler.
- `ask/` has the commands: `commands.coil`, `find.coil`, `compare.coil`, and `asking.coil`, which reads what was asked. It is also a program by itself, `out/explorer-ask`, for Linux, where there is no window.
- `app/` has the window (`window.coil`), compiling again (`watch.coil`), what it shows (`app.coil`) and how that is drawn (`scene.coil`, `panel.coil`, `draw.coil`).

C says lines; Coil also columns. A `.coil` program is compiled with `--no-debug`, since for a debugger its variables stay in memory and the code is other than what ships. With `-g`, C gives its places to the debugger and the trace has none.

`check.sh` tests it, on Linux all but the window.

The layout of the blocks is that of [iongraph](https://github.com/mozilla-spidermonkey/iongraph) by Ben Visness, under the Mozilla Public License 2.0; `trace/src/layout.coil` is under it too.
