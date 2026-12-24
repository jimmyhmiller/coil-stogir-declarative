# The trace

A trace is a text file with one JSON object a line. The compiler writes it (`rt/trace.coil`, called from the code that `lang/` generates), and `explorer record` adds the disassembly and the compiler's own source files. No pass, rule or column is named in either: the first `unit` line says what there is.

For most questions the [commands](README.md#from-a-terminal-or-an-ai) are shorter than reading the lines.

```sh
DECLARATIVE_TRACE=out.jsonl DECLARATIVE_TRACE_OF=f,g stogir-cc -O2 -c x.c
```

| Variable | |
|---|---|
| `DECLARATIVE_TRACE` | The file to write, after what it already has. One thread compiles while it is set. The object code is the same as without. |
| `DECLARATIVE_TRACE_OF` | Only these functions, with commas between. |
| `DECLARATIVE_TRACE_FACTS=0` | Leave out `column` lines. |

Without optimization (`-O0`) both languages use the direct backend, which writes no trace.

## Order

Each line says what it is in `e`. A function's lines begin with `function` and end with `done`. One that is offered for inlining has two such parts, `"part":"early"` and `"part":"late"`; the numbers of its nodes may be others in the second. A program can have several modules (Coil compiles some of it to run while it compiles the rest), and then the same name and symbol can begin again: that is another function.

What a step did comes **around** its `step` line: the rules, calls and notes before it, and the graph and columns as it left them after it.

Nodes are numbered from 1; 0 is no node. A number is not used again within a part, except where `renumbered` says so.

## Lines

| `e` | Fields |
|---|---|
| `command` | `text`: the command that was recorded. First, if the explorer recorded it. |
| `run` | A compiler begins. One can start others, which add to the same file; the numbers of symbols and of `position` lines are each one's own. |
| `unit` | The tables other lines index: `name`; `machine`, the one compiled for; `operations`, with `operands` (names of each one's inputs) and `roles`; `types`; `columns`, with `keys` (what each is by: `Node`, `Block`, `Inst`, or empty for a single value) and `holds` (what it holds); `instructions`; `registers`; `tiles` (`file:line` of each selection rule). |
| `function` | `v`: the version of this format, 1. `name`, `symbol`, `part`, `at` (ns). |
| `position` | `token`, `path`, `line`, `column` (0 if not known): a place in the program. Once, before it is first used. |
| `program` | `path`, `text`: a file of the program that places are in. A second one for the same path takes the place of the first: a language may give the compiler a text with every place kept and the words blanked, and `explorer record` then adds the file's own. |
| `places` | `token`, `parent`: what an `origin` is. Origin n is the n-th of each, from 1: its position (0 for none), and the origin of the call it came in place of, or 0. After a `step` that made more of them, and the last holds for all of the function. The first are the values of `source`, in order. |
| `source` | `text`: the function as the backend was given it, in CIR. `values`: of each line of it, the origin that is its value's, or 0. |
| `plan` | `name`, `steps`, `shape`: a pipeline is about to run. |
| `rule` | A rewrite fired. `in`: its file. `kind`: `rule`, or one of those every rewrite has: `fold`, `collapse`, `same`, `branch`, `thread`. `name`. `node` became `to`; `was` and `is` are the two as nodes. |
| `call` | An inlining decision: `node`, `of` (the function called), `size`, `price`, `limit`, `inlined`, `why`. |
| `spliced` | `node` was replaced by the body of `of`, now nodes `first` up to `end`. |
| `note` | `text`: something a pass said of itself. |
| `step` | `name`, `slot` (its place in the plan), `at` and `ns` (when it was done and how long it took). |
| `graph` | What of the graph is new or changed since the last `graph`: `size`, `nodes`, `gone` (numbers). |
| `column` | `column`: its number. `is`: `[key, value, key, value, …]`, only what is new. |
| `forgot` | `column`: it was emptied. |
| `renumbered` | `why`, `to`: the new number of each old one. |
| `code` | `bytes` (hex), for source locations `at` and `from`, and `data`: where each table and the constants among the code begin and end, one after another. |
| `done` | `at`. |
| `assembly` | `of` (a function's name), `function` (its number, from 0, in the order functions begin: more than one can have the name), `at`, `text`: the disassembly. |
| `file` | `path`, `text`: a file of the compiler, as it was then. |
| `owners` | `path` (of a `program`), `functions`: for each of its lines, from line 0, which there is not, the number of the function written there, or -1. `explorer record` adds it so that opening a large trace need not look at every function. |

A node is

```
[number, operation, type, "payload in hex", origin, [inputs], [parameters], [[arguments of way 1], …]]
```

with the last two only for a block's head that has parameters. An `origin` is a number in `places`; 0 is not known. The column `came-from` has that of each instruction, and `computes` its node.
