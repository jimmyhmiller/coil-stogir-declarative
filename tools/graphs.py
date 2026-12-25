#!/usr/bin/env python3
"""The graph of one function after each optimization step that changed it, as one HTML page.

    tools/graphs.py FUNCTION FILE.cir  [-o PAGE.html] [--cir PATH] [--target TRIPLE]
    tools/graphs.py FUNCTION FILE.coil [-o PAGE.html] [--coil PATH]
    tools/graphs.py FUNCTION --trace FILE [-o PAGE.html]

A .cir or .scir file is compiled by the cir tool (cir/README.md), one function at a time, so
nothing is put in place of calls. A .coil file is compiled as a release build by the backend
that compiler was built with, with inlining; FUNCTION is then its full name, as `module.name`.
--trace reads what DECLARATIVE_SHOW=FUNCTION DECLARATIVE_TIMES=1 printed.

Two views of each step:

  blocks   the control flow, each block with what it computes. A value that floats is in no
           block until the function is scheduled. It is shown in the one with the fewest
           loops round it of those its inputs and its uses allow, as backend/schedule.pass
           would begin by placing it, which is not always where that leaves it.
  nodes    every node and what it reads, with nothing placed.

What a step added is green, and what it changed is yellow. Steps that change nothing are left
out, but for how many there were.

The blocks are laid out by ion-layout, a Graphviz plugin, from ION_LAYOUT or the directory
`ion-layout` beside this repository. Build it with its scripts/build.sh.
"""
import argparse
import collections
import concurrent.futures
import html
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
GREEN, YELLOW, PLAIN = "#c9f0cf", "#ffe9a3", "#ffffff"
HEADS = {"start", "region", "loop", "true", "false", "case", "default"}
ENDS = {"return", "if", "switch", "trap", "tailcall"}
CHAIN = {"call", "load", "store", "copy", "fill", "update", "barrier", "reserve"}
LEAVES = {"const", "param", "symbol", "extern", "object"}

Node = collections.namedtuple("Node", "op type payload params inputs args")


def fail(message):
    sys.exit(f"graphs.py: {message}")


def roles():
    """The role of each node, as backend/nodes.ir declares it."""
    found = {}
    for line in (ROOT / "backend/nodes.ir").read_text().splitlines():
        m = re.match(r"node\s+([A-Z0-9-]+)", line)
        if m:
            role = re.search(r"\brole\s+([a-z-]+)", line.split("#")[0])
            found[m[1]] = role[1] if role else "pure"
    if not found:
        fail("no nodes were found in backend/nodes.ir")
    return found


ROLE = roles()


# ---------------------------------------------------------------- what was printed

def parse_node(line):
    """`5 LOOP ctrl ( 6 34 ) 1( 8 8 ) 23( 31 29 )`, as lang/ir.coil's `dump` writes it."""
    tokens = re.findall(r"[()]|[^\s()]+", line)
    number, op, kind = int(tokens[0]), tokens[1], tokens[2]
    if op not in ROLE:
        fail(f"backend/nodes.ir has no node {op}: was this printed by another version?")
    at, payload, params, inputs, args = 3, 0, [], [], []
    if at < len(tokens) and tokens[at].startswith("#"):
        payload = int(tokens[at][1:], 16)
        at += 1

    def group(at):
        end = tokens.index(")", at)
        return [int(t) for t in tokens[at + 1:end]], end + 1

    if at < len(tokens) and tokens[at] == "(":
        params, at = group(at)
    while at < len(tokens):
        inputs.append(int(tokens[at]))
        at += 1
        if at < len(tokens) and tokens[at] == "(":
            row, at = group(at)
            args.append(row)
    return number, Node(op, kind, payload, tuple(params), tuple(inputs), tuple(map(tuple, args)))


def parse_trace(text, function):
    """Each graph printed for `function`: what it is after, the graph, and what a pass said."""
    steps, notes, graph = [], [], None
    for line in text.splitlines():
        m = re.fullmatch(r"; (?:after (\S+)|(.+) (as built|as compiled))", line)
        if m and (m[1] or m[2] == function):
            graph = {}
            steps.append((m[1] or m[3], graph, notes))
            notes = []
        elif line.startswith("; "):
            notes.append(line[2:])
            graph = None
        elif graph is not None and re.match(r"\s*\d+ [A-Z][A-Z0-9-]* \S", line):
            number, node = parse_node(line)
            graph[number] = node
        else:
            graph = None
    return [s for s in steps if s[1]]


# ---------------------------------------------------------------- what changed

def colours(graph):
    """A number for what each node is, whatever the nodes are numbered: equal for nodes that
    cannot be told apart by what they are made from and what reads them."""
    now = {n: hash((x.op, x.type, x.payload, len(x.params))) for n, x in graph.items()}
    for _ in range(12):
        readers = collections.defaultdict(list)
        for n, x in graph.items():
            for i, d in enumerate(x.inputs):
                readers[d].append((i, now[n]))
            for k, p in enumerate(x.params):
                for i, row in enumerate(x.args):
                    readers[row[k]].append((-1 - i, now.get(p, 0)))
        now = {n: hash((now[n], tuple(now.get(d, 0) for d in x.inputs),
                        tuple(tuple(now.get(d, 0) for d in row) for row in x.args),
                        tuple(now.get(p, 0) for p in x.params), tuple(sorted(readers[n]))))
               for n, x in graph.items()}
    return now


def same_but_for_numbers(a, b):
    return len(a) == len(b) and sorted(colours(a).values()) == sorted(colours(b).values())


def changes(before, after):
    """What was added, changed and removed. A constant is shown where it is read, so that one
    came or went is no change of its own: what reads it changed."""
    added = {n for n in after if n not in before or before[n].op != after[n].op}
    changed = {n for n in after if n not in added and before[n] != after[n]}
    removed = [n for n in before if n not in after or before[n].op != after[n].op]
    return ({n for n in added if role(after, n) != "const"}, {n for n in changed if role(after, n) != "const"},
            [n for n in removed if role(before, n) != "const"])


# ---------------------------------------------------------------- blocks

def role(graph, n):
    return ROLE[graph[n].op]


class Blocks:
    """The blocks of a graph, by the control node each begins with, and what is in each."""

    def __init__(self, graph):
        self.graph = graph
        self.uses = collections.defaultdict(list)
        for n, x in graph.items():
            for d in dict.fromkeys(x.inputs):
                if d:
                    self.uses[d].append(n)
        self.of = {}
        self.chain = {}
        for n in graph:
            if role(graph, n) in HEADS:
                self.chain[n] = self.follow(n)
                for c in self.chain[n]:
                    self.of[c] = n
        self.succs = {h: [] for h in self.chain}
        self.preds = {h: [] for h in self.chain}
        for h in self.chain:
            for c in graph[h].inputs:
                if c not in self.of:
                    fail(f"control node {c}, which {h} follows, is in no block")
                self.preds[h].append(self.of[c])
                self.succs[self.of[c]].append(h)
        self.order()
        self.loops()
        self.place()

    def follow(self, head):
        chain, at = [head], head
        while True:
            after = [u for u in self.uses[at]
                     if role(self.graph, u) in ENDS | CHAIN and self.graph[u].inputs[0] == at]
            if not after:
                return chain
            if len(after) > 1:
                fail(f"control node {at} is followed by several: {after}")
            at = after[0]
            chain.append(at)

    def order(self):
        entry = [h for h in self.chain if role(self.graph, h) == "start"]
        if len(entry) != 1:
            fail(f"expected one START, found {len(entry)}")
        self.entry, seen, post = entry[0], {entry[0]}, []
        stack = [(self.entry, iter(self.succs[self.entry]))]
        while stack:
            b, rest = stack[-1]
            s = next((s for s in rest if s not in seen), None)
            if s is None:
                post.append(b)
                stack.pop()
            else:
                seen.add(s)
                stack.append((s, iter(self.succs[s])))
        self.rpo = post[::-1]
        self.at = {b: i for i, b in enumerate(self.rpo)}
        # Cooper, Harvey and Kennedy.
        self.idom, moved = {self.entry: self.entry}, True
        while moved:
            moved = False
            for b in self.rpo[1:]:
                new = None
                for p in self.preds[b]:
                    if p in self.idom:
                        new = p if new is None else self.meet(p, new)
                if self.idom.get(b) != new:
                    self.idom[b], moved = new, True

    def meet(self, a, b):
        while a != b:
            while self.at[a] > self.at[b]:
                a = self.idom[a]
            while self.at[b] > self.at[a]:
                b = self.idom[b]
        return a

    def dominates(self, a, b):
        while self.at[b] > self.at[a]:
            b = self.idom[b]
        return a == b

    def loops(self):
        self.depth = {b: 0 for b in self.rpo}
        self.back = set()
        bodies = collections.defaultdict(set)
        for b in self.rpo:
            for s in self.succs[b]:
                if self.dominates(s, b):
                    self.back.add((b, s))
                    body, work = bodies[s], [b]
                    body.add(s)
                    while work:
                        x = work.pop()
                        if x not in body:
                            body.add(x)
                            work.extend(p for p in self.preds[x] if p in self.at)
        for body in bodies.values():
            for b in body:
                self.depth[b] += 1

    def place(self):
        g = self.graph
        self.floating = collections.defaultdict(list)
        self.adrift = []
        where = {n: b for n, b in self.of.items() if b in self.at}
        for h in self.chain:
            if h in self.at:
                for p in g[h].params:
                    where[p] = h
        for n in g:
            if role(g, n) == "result" and g[n].inputs[0] in where:
                where[n] = where[g[n].inputs[0]]
            elif role(g, n) in LEAVES or not g[n].inputs and n not in where:
                where[n] = self.entry
        pinned = set(where)
        order, state = [], {}
        for root in g:
            stack = [root]
            while stack:
                n = stack[-1]
                if n in pinned or state.get(n) == 2:
                    stack.pop()
                elif state.get(n) == 1:
                    state[n] = 2
                    order.append(stack.pop())
                else:
                    state[n] = 1
                    stack.extend(d for d in g[n].inputs if d in g and d not in pinned and d not in state)
        early = dict(where)
        for n in order:
            best = self.entry
            for d in g[n].inputs:
                if d in early and self.at[early[d]] > self.at[best] and self.dominates(best, early[d]):
                    best = early[d]
            early[n] = best
        asked = collections.defaultdict(list)       # where a value is wanted at the end of a block
        for h in self.at:
            for p, row in zip(self.preds[h], g[h].args):
                for d in row:
                    asked[d].append(p)
        for n in reversed(order):
            wanted = [where[u] for u in self.uses[n] if u in where] + [b for b in asked[n] if b in self.at]
            if not wanted:
                self.adrift.append(n)
                continue
            late = wanted[0]
            for b in wanted[1:]:
                late = self.meet(late, b)
            best, b = late, late
            while b != early[n] and b != self.entry:
                b = self.idom[b]
                if self.depth[b] < self.depth[best]:
                    best = b
            where[n] = best
        for n in order:
            if n in where:
                self.floating[where[n]].append(n)


# ---------------------------------------------------------------- as text

def signed(value, bits):
    return value - (1 << bits) if value >> (bits - 1) else value


def constant(x):
    if x.type == "f64":
        return repr(struct.unpack("<d", struct.pack("<Q", x.payload))[0])
    if x.type == "f32":
        return repr(struct.unpack("<f", struct.pack("<I", x.payload & 0xFFFFFFFF))[0]) + "f"
    value = signed(x.payload, 64)
    return str(value) if abs(value) < 1 << 20 else hex(x.payload)


def operand(graph, n):
    if n == 0:
        return "none"
    if n not in graph:
        return f"?{n}"
    x = graph[n]
    kind = role(graph, n)
    if kind == "const":
        return constant(x)
    if kind == "param":
        return f"param{x.payload}"
    if kind in ("symbol", "extern"):
        return f"@{x.payload}"
    if kind == "object":
        return f"slot{n}"
    return f"v{n}"


def described(graph, n):
    """A node in a line. Its type is left out if it is the ordinary 64-bit one."""
    x = graph[n]
    kind = role(graph, n)
    of = [operand(graph, d) for d in x.inputs]
    typed = "" if x.type in ("ptr", "ctrl", "none") else f":{x.type}"
    if kind == "object":
        return f"slot{n} = SLOT of {x.payload} bytes"
    if kind in LEAVES:
        return f"{x.op} {operand(graph, n)}"
    if kind == "block-param":
        return f"v{n}{typed} = parameter of B{x.inputs[0]}"
    if kind in HEADS:
        return f"{x.op} {x.payload}" if kind == "case" else x.op
    extra = f" #{x.payload:x}" if x.payload else ""
    if kind in ENDS | CHAIN:
        of = of[1:]
        if kind == "store" and len(of) == 2:
            return f"{x.op} [{of[0]}] = {of[1]}{extra}"
        if kind == "load" and len(of) == 1:
            return f"v{n}{typed} = {x.op} [{of[0]}]{extra}"
        if kind == "call":
            return f"v{n} = {x.op} {of[0]}({', '.join(of[1:])})"
        text = f"{x.op} {', '.join(of)}{extra}".rstrip()
        return text if x.type in ("ctrl", "none") else f"v{n}{typed} = {text}"
    if kind == "result":
        return f"v{n}{typed} = {x.op} {x.payload} of {of[0]}"
    return f"v{n}{typed} = {x.op} {', '.join(of)}{extra}"


# ---------------------------------------------------------------- as Graphviz

FONT = 'fontname="Menlo", fontsize=11'


def paint(n, added, changed):
    return GREEN if n in added else YELLOW if n in changed else None


def blocks_dot(graph, added, changed):
    b = Blocks(graph)
    lines = ["digraph G {", "rankdir=TB; nodesep=0.5; ranksep=0.45;", f"node [shape=plaintext, {FONT}];",
             f'edge [{FONT}, color="#5b6472"];']

    def row(text, colour=None, bold=False):
        text = html.escape(text)
        text = f"<B>{text}</B>" if bold else text
        return f'<TR><TD ALIGN="LEFT" BGCOLOR="{colour or PLAIN}">{text}</TD></TR>'

    for h in b.rpo:
        x = graph[h]
        head = "#d6e4ff" if x.op == "LOOP" else "#e8eaee"
        title = f"B{h} {described(graph, h)}"
        if x.params:
            title += " (" + ", ".join(operand(graph, p) for p in x.params) + ")"
        rows = [row(title, paint(h, added, changed) or head, True)]
        if h == b.entry:
            rows += [row(described(graph, n), paint(n, added, changed)) for n in sorted(graph)
                     if role(graph, n) in ("param", "object")]
        # Values in the order of the chain: each where all it reads has been made.
        chain, waiting, made = b.chain[h][1:], list(b.floating[h]), set()
        inside = set(chain) | set(waiting)
        results = collections.defaultdict(list)
        for n in graph:
            if role(graph, n) == "result":
                results[graph[n].inputs[0]].append(n)
                inside.add(n)

        def ready():
            for n in list(waiting):
                if all(d not in inside or d in made for d in graph[n].inputs):
                    waiting.remove(n)
                    made.add(n)
                    rows.append(row(described(graph, n), paint(n, added, changed)))

        ready()
        for c in chain:
            made.add(c)
            if c == chain[-1] and role(graph, c) in ENDS:
                ready()
            rows.append(row(described(graph, c), paint(c, added, changed)))
            for n in results[c]:
                made.add(n)
                rows.append(row(described(graph, n), paint(n, added, changed)))
            ready()
        rows += [row(described(graph, n), paint(n, added, changed)) for n in waiting]
        for s in b.succs[h]:
            if graph[s].op in ("REGION", "LOOP"):
                i = b.preds[s].index(h)
                passed = ", ".join(operand(graph, d) for d in (graph[s].args[i] if graph[s].args else ()))
                rows.append(row(f"goto B{s}" + (f" ({passed})" if passed else ""), "#f5f6f8"))
        table = "".join(rows)
        lines.append(f'B{h} [label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="3" '
                     f'COLOR="#5b6472">{table}</TABLE>>];')
        for s in b.succs[h]:
            kind = graph[s].op
            named = {"TRUE": "true", "FALSE": "false", "DEFAULT": "default"}.get(kind)
            named = str(signed(graph[s].payload, 64)) if kind == "CASE" else named
            lines.append(f"B{h} -> B{s}" + (f' [label="{named}"]' if named else "") + ";")
    lines.append("}")
    return "\n".join(lines)


def nodes_dot(graph, added, changed):
    lines = ["digraph G {", "rankdir=TB; nodesep=0.3; ranksep=0.4; nslimit=2;", f"node [{FONT}, style=filled];",
             f"edge [{FONT}, arrowsize=0.7];"]
    inline = {n for n in graph if role(graph, n) in ("const", "symbol", "extern")}
    for n in graph:
        if n in inline:
            continue
        x, kind = graph[n], role(graph, n)
        control = kind in HEADS | ENDS | CHAIN
        shape = "box" if control else "hexagon" if kind == "block-param" else "ellipse"
        fill = paint(n, added, changed) or ("#ffd97a" if kind in HEADS | ENDS else "#ffc9a8" if control else
                                            "#d6e4ff" if kind == "block-param" else "#ffffff")
        inner = [operand(graph, d) for d in x.inputs if d in inline]
        name = {"param": f"PARAM {x.payload}", "object": f"SLOT {x.payload}"}.get(kind, x.op)
        text = f"{n} {name}" + (f"\\n{', '.join(inner)}" if inner else "")
        pen = 3 if n in added | changed else 1
        edge = "#1f9d3a" if n in added else "#c48a00" if n in changed else "#5b6472"
        lines.append(f'n{n} [label="{text}", shape={shape}, fillcolor="{fill}", color="{edge}", penwidth={pen}];')
    for n, x in graph.items():
        control = role(graph, n) in HEADS | ENDS | CHAIN
        for i, d in enumerate(x.inputs):
            if d not in graph or d in inline:
                continue
            if i > 0 and x.op == "LOOP":
                look = 'color="#c0392b", penwidth=2, constraint=false'
            elif role(graph, n) == "block-param":
                look = 'color="#8a93a3", style=dotted, arrowhead=none'
            elif control and (i == 0 or role(graph, n) in HEADS):
                look = 'color="#c0392b", penwidth=2'
            else:
                look = 'color="#5b6472"'
            lines.append(f"n{d} -> n{n} [{look}];")
        for i, row in enumerate(x.args):
            for p, d in zip(x.params, row):
                if p not in graph or d not in graph:
                    continue
                again = i > 0 and x.op == "LOOP"
                if d in inline:
                    lines.append(f'c{p}_{i} [label="{operand(graph, d)}", shape=plaintext, style="", fontsize=10];')
                source = f"c{p}_{i}" if d in inline else f"n{d}"
                lines.append(f'{source} -> n{p} [style=dashed, color="#2f6fdb"'
                             f'{", constraint=false" if again else ""}, headlabel="from {x.inputs[i]}", fontsize=9, labeldistance=2.2];')
    lines.append("}")
    return "\n".join(lines)


def ion_directory():
    home = pathlib.Path(os.environ.get("ION_LAYOUT", ROOT.parent / "ion-layout"))
    plugins = home / "target/graphviz"
    if not list(plugins.glob("libgvplugin_ion*")):
        fail(f"ion-layout is not built in {home}: run its scripts/build.sh, or set ION_LAYOUT")
    return plugins


def draw(dot, engine, plugins):
    env = dict(os.environ, GVBINDIR=str(plugins)) if engine == "ion" else None
    try:
        done = subprocess.run(["dot", f"-K{engine}", "-Tsvg"], input=dot, text=True, capture_output=True,
                              env=env, timeout=120)
    except subprocess.TimeoutExpired:
        fail(f"{engine} took more than two minutes to lay out one graph")
    if done.returncode or "<svg" not in done.stdout:
        fail(f"{engine} could not lay out a graph:\n{done.stderr[:2000]}")
    return done.stdout[done.stdout.index("<svg"):]


# ---------------------------------------------------------------- the page

def run_compiler(a):
    env = dict(os.environ, DECLARATIVE_SHOW=a.function, DECLARATIVE_TIMES="1")
    source = pathlib.Path(a.file)
    with tempfile.TemporaryDirectory() as scratch:
        out = str(pathlib.Path(scratch) / "out")
        if source.suffix == ".coil":
            command = [a.coil, "build", str(source), "--release", "--backend", "native", "-o", out]
        elif source.suffix in (".cir", ".scir"):
            if not pathlib.Path(a.cir).exists():
                fail(f"no cir tool at {a.cir}: coil build adapter/cir-cli.coil --release -O1 -o out/cir")
            command = [a.cir, "--target", a.target, "--backend", "native", "-O2", "-o", out, str(source)]
        else:
            fail(f"{source} is neither .cir, .scir nor .coil")
        done = subprocess.run(command, env=env, capture_output=True, text=True, errors="replace")
    if done.returncode:
        fail(f"{' '.join(command)} failed:\n{done.stderr.strip()[-3000:]}")
    return done.stdout


def label(name, previous):
    # What is put in place of calls is put there before the first step of `early`.
    if name == "never.part" and previous is not None:
        return "inlining, then never.part"
    return name


def pages(steps):
    """The steps to show: the first graph, and each that is not the one before it."""
    shown, before, quiet, notes = [], None, [], []
    for name, graph, said in steps:
        notes += said
        if before is None:
            shown.append(dict(name=name, graph=graph, added=set(), changed=set(), removed=[], notes=[], quiet=[]))
        elif graph == before or same_but_for_numbers(before, graph):
            quiet.append(name)
        else:
            added, changed, removed = changes(before, graph)
            if added or changed or removed:
                shown.append(dict(name=label(name, before), graph=graph, added=added, changed=changed,
                                  removed=[described(before, n) for n in removed], notes=notes, quiet=quiet))
                quiet, notes = [], []
            else:
                quiet.append(name)
        before = graph
    return shown, quiet


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>@TITLE@</title>
<style>
*{box-sizing:border-box}body{margin:0;font:14px/1.45 -apple-system,system-ui,sans-serif;color:#1d232c;background:#fff;
display:grid;grid-template-columns:270px 1fr;height:100vh}
nav{border-right:1px solid #d9dde3;overflow:auto;background:#f7f8fa;padding:14px 0}
h1{font:600 15px Menlo,monospace;margin:0 14px 2px;overflow-wrap:anywhere}nav p{margin:0 14px 12px;color:#5b6472;font-size:12px}
nav button{display:block;width:100%;text-align:left;border:0;background:none;padding:6px 14px;font:13px Menlo,monospace;color:inherit;cursor:pointer}
nav button small{display:block;font:11px -apple-system,sans-serif;color:#5b6472}
nav button:hover{background:#e9ecf1}nav button[aria-current=true]{background:#d6e4ff}
nav i{display:block;font:11px -apple-system,sans-serif;color:#687181;padding:1px 14px 1px 24px}
main{display:grid;grid-template-rows:auto 1fr;min-width:0;min-height:0}
header{border-bottom:1px solid #d9dde3;padding:10px 16px;display:flex;gap:10px 16px;align-items:center;flex-wrap:wrap}
header b{font:600 15px Menlo,monospace}.sw{display:inline-block;width:12px;height:12px;border:1px solid #5b6472;margin:0 4px -1px 8px}
header button{font:inherit;padding:3px 10px;border:1px solid #b9c0ca;background:#fff;border-radius:5px;cursor:pointer}
header button[aria-pressed=true]{background:#1d4fb8;color:#fff;border-color:#1d4fb8}
button:focus-visible{outline:2px solid #1d4fb8;outline-offset:-2px}
#say{flex-basis:100%;font-size:12px;color:#3f4855;max-height:7.5em;overflow:auto}#say:empty{display:none}
#say code{font:11px Menlo,monospace;background:#fbe3e0;padding:0 4px;margin:0 4px 2px 0;display:inline-block}
#stage{overflow:auto;padding:16px}#stage svg{display:block;height:auto;transform-origin:0 0}
</style>
<nav><h1>@TITLE@</h1><p>@COUNT@<br>&larr; &rarr; step &middot; V view &middot; + &minus; zoom</p><div id="list"></div></nav>
<main><header><b id="name"></b><span><button data-view="blocks">Blocks</button> <button data-view="nodes">Nodes</button></span>
<span><button id="less" aria-label="Zoom out">&minus;</button> <button id="more" aria-label="Zoom in">+</button></span>
<span><span class="sw" style="background:#c9f0cf"></span>added<span class="sw" style="background:#ffe9a3"></span>changed</span>
<div id="say"></div></header><div id="stage"></div></main>
<script>
const steps=@STEPS@,last=@LAST@;let at=0,view="blocks",zoom=1;const $=s=>document.querySelector(s);
const el=(t,x)=>{const e=document.createElement(t);e.textContent=x;return e};
const quiet=q=>{if(q.length){const e=el("i",q.length+(q.length>1?" steps":" step")+" changed nothing");e.title=q.join("\\n");$("#list").append(e)}};
steps.forEach((s,i)=>{quiet(s.quiet);const b=el("button",s.name);
 b.append(el("small",i?`+${s.added} added, ${s.changed} changed, ${s.dropped} removed`:s.size+" nodes"));
 b.onclick=()=>{at=i;show()};$("#list").append(b)});quiet(last);
function size(){const v=$("#stage svg");if(v)v.style.width=parseFloat(v.getAttribute("width"))*1.333*zoom+"px"}
// To the highest thing that changed, or where the function starts, if it is out of sight.
function look(){const st=$("#stage"),r=st.getBoundingClientRect(),box=e=>e.getBoundingClientRect();st.scrollTo(0,0);
 let marks=[...st.querySelectorAll('.node [fill="#c9f0cf"],.node [fill="#ffe9a3"]')];
 if(!marks.length)marks=[...st.querySelectorAll(".node text")].filter(e=>/START/.test(e.textContent));
 if(!marks.length)return;const m=marks.map(box).sort((a,b)=>a.top-b.top||a.left-b.left)[0];
 if(m.bottom>r.bottom||m.right>r.right)st.scrollTo(m.left-r.left-r.width/3,m.top-r.top-r.height/4)}
function show(){const s=steps[at];$("#name").textContent=s.name;$("#stage").innerHTML=s[view];size();
 const say=$("#say");say.textContent="";s.notes.forEach(n=>say.append(el("div",n)));
 if(s.removed.length){say.append("Removed: ");s.removed.forEach(r=>say.append(el("code",r)))}
 document.querySelectorAll("#list button").forEach((b,i)=>{b.setAttribute("aria-current",i===at);if(i===at)b.scrollIntoView({block:"nearest"})});
 document.querySelectorAll("[data-view]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.view===view));location.replace("#"+at+"-"+view);look()}
const go=d=>{at=Math.max(0,Math.min(steps.length-1,at+d));show()},scale=k=>{zoom*=k;size()};
document.querySelectorAll("[data-view]").forEach(b=>b.onclick=()=>{view=b.dataset.view;show()});
$("#less").onclick=()=>scale(1/1.2);$("#more").onclick=()=>scale(1.2);
addEventListener("keydown",e=>{if(e.metaKey||e.ctrlKey||e.altKey)return;const k=e.key;
 if(k==="ArrowRight"||k==="ArrowLeft"){e.preventDefault();go(k==="ArrowRight"?1:-1)}
 else if(k==="v"){view=view==="blocks"?"nodes":"blocks";show()}else if(k==="+"||k==="=")scale(1.2);else if(k==="-")scale(1/1.2)});
const m=/^#(\\d+)-(blocks|nodes)$/.exec(location.hash);if(m&&+m[1]<steps.length){at=+m[1];view=m[2]}show();
</script></html>
"""


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("function")
    p.add_argument("file", nargs="?")
    p.add_argument("--trace")
    p.add_argument("-o", "--output")
    p.add_argument("--cir", default=str(ROOT / "out/cir"))
    p.add_argument("--coil", default="coil")
    p.add_argument("--target", default="aarch64-apple-darwin")
    p.add_argument("--dot", help="also write each graph as Graphviz into this directory")
    a = p.parse_args()
    if bool(a.file) == bool(a.trace):
        p.error("give a file to compile or --trace, and not both")
    if not shutil.which("dot"):
        fail("Graphviz's dot is not on PATH")
    plugins = ion_directory()
    text = pathlib.Path(a.trace).read_text(errors="replace") if a.trace else run_compiler(a)
    steps = parse_trace(text, a.function)
    if not steps:
        fail(f"no graph was printed for {a.function}. Is that its full name, and is it compiled at -O2?")
    shown, last = pages(steps)
    dots = []
    for s in shown:
        dots.append((blocks_dot(s["graph"], s["added"], s["changed"]), "ion"))
        dots.append((nodes_dot(s["graph"], s["added"], s["changed"]), "dot"))
    with concurrent.futures.ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        drawn = list(pool.map(lambda d: draw(*d, plugins), dots))
    if a.dot:
        folder = pathlib.Path(a.dot)
        folder.mkdir(parents=True, exist_ok=True)
        for i, (dot, engine) in enumerate(dots):
            name = re.sub(r"[^\w.]+", "-", shown[i // 2]["name"])
            (folder / f"{i // 2:02}-{name}-{'blocks' if engine == 'ion' else 'nodes'}.dot").write_text(dot)
    data = [dict(name=s["name"], size=len(s["graph"]), added=len(s["added"]), changed=len(s["changed"]),
                 dropped=len(s["removed"]), removed=s["removed"], notes=s["notes"], quiet=s["quiet"],
                 blocks=drawn[2 * i], nodes=drawn[2 * i + 1]) for i, s in enumerate(shown)]
    out = pathlib.Path(a.output or ROOT / "out/steps" / (re.sub(r"[^\w.-]+", "-", a.function) + ".html"))
    out.parent.mkdir(parents=True, exist_ok=True)
    page = PAGE.replace("@TITLE@", html.escape(a.function))
    page = page.replace("@COUNT@", f"{len(steps) - 1} steps, {len(shown) - 1} changed the graph")
    page = page.replace("@LAST@", json.dumps(last).replace("</", "<\\/"))
    out.write_text(page.replace("@STEPS@", json.dumps(data).replace("</", "<\\/")))
    print(f"{out}: {len(steps) - 1} steps, {len(shown) - 1} changed the graph")


if __name__ == "__main__":
    main()
