#!/usr/bin/env python3
"""Whether the rules are the best there are: which are of no use, which say the same, which are missing.

    tools/rules.py build --client STOGIR_C          a compiler in which each rule can be left out
    tools/rules.py needed FILE… [--machine x64]     what is made without each rule of FILE, against what is made with it
    tools/rules.py missing --cc CC [--machine x64]  small expressions of every shape for which clang needs less
    tools/rules.py twice FILE…                      rules that are another over again, and those that could be one with a list
    tools/rules.py hidden FILE…                     rules nothing gets to, for one before them takes all they are for
    tools/rules.py shared [FILE…]                   what the machines' files say that is true of any machine
    tools/rules.py loose [FILE.rewrite…]            conditions without which a rule is as right as with them
    tools/rules.py derived [FILE.rewrite…]          rules without which the others come to the same

A rule is one at the margin of a file: a list (`rule [Op in …]`) is one, as it is written once.
"""
import argparse, itertools, json, os, re, shutil, subprocess, sys, tempfile, threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = ROOT / "out/rules"
WATCHED = HOME / "client/out/bin/watched"
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|0x[0-9A-Fa-f]+|[$]?[A-Za-z_][\w?!]*(?:-(?=[A-Za-z0-9_])[\w?!]+)*|\d+|=>|==|!=|<=|>=|<<|>>|\|\||&&|\.\.|\S')


# ---- the files

class Rule:
    """What stands at the margin: `words` are its tokens, `line` where it begins."""
    def __init__(self, path: Path, line: int):
        self.path, self.line, self.words, self.text = path, line, [], ""

    @property
    def kind(self) -> str:
        return self.words[0]

    def __str__(self) -> str:
        return f"{self.path.name}:{self.line}"


def read(path: Path, _included: bool = False) -> list[Rule]:
    out: list[Rule] = []
    lines = path.read_text().split("\n")
    if not _included and lines and lines[0].startswith("fragment "):
        return out
    for number, line in enumerate(lines, 1):
        code = re.sub(r'^((?:[^"#]|"(?:\\.|[^"\\])*")*)#.*$', r"\1", line).rstrip()
        if not code:
            continue
        if code.startswith('include "') and code.endswith('"'):
            out.extend(read(path.parent / code[9:-1], _included=True))
            continue
        if _included and number == 1 and code.startswith("fragment "):
            continue
        if code[0] not in " \t":
            out.append(Rule(path, number))
        out[-1].words += TOKEN.findall(code)
        out[-1].text += (" " if out[-1].text else "") + code.strip()
    return out


def key(path: Path, line: int) -> int:
    """The number of a rule, as lang/text.coil's rule-key has it."""
    h = 0
    for c in path.name.encode():
        h = (h * 31 + c) % 251
    return h * 8192 + line


def rules_of(paths: list[Path]) -> dict[int, Rule]:
    found: dict[int, Rule] = {}
    for path in paths:
        for r in read(path):
            if r.kind in ("rule", "part", "template"):
                if key(path, r.line) in found:
                    sys.exit(f"rules: {r} and {found[key(path, r.line)]} have one number: ask for one of the files at a time")
                found[key(path, r.line)] = r
    return found


# ---- a compiler in which each rule can be left out

def build(client: Path) -> None:
    """The backend and its client copied, with the one constant of lang/text.coil the other way."""
    HOME.mkdir(parents=True, exist_ok=True)
    for name in ("client", "coil-stogir-declarative"):
        shutil.rmtree(HOME / name, ignore_errors=True)
    leave = shutil.ignore_patterns("out", ".git", ".worktrees", "build")
    shutil.copytree(ROOT, HOME / "coil-stogir-declarative", ignore=leave)
    shutil.copytree(client.resolve(), HOME / "client", ignore=leave)
    text = HOME / "coil-stogir-declarative/lang/text.coil"
    was = text.read_text()
    if was.count("(const WATCHED false)") != 1:
        sys.exit("rules: lang/text.coil has no WATCHED to turn on")
    text.write_text(was.replace("(const WATCHED false)", "(const WATCHED true)"))
    WATCHED.parent.mkdir(parents=True)
    ran = subprocess.run(["coil", "build", ".", "--meta-opt=2", "--release", "--backend", "llvm", "-o", str(WATCHED)],
                         cwd=HOME / "client", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if ran.returncode:
        sys.exit("rules: the compiler was not built:\n" + ran.stdout[-3000:])
    print(f"built {WATCHED.relative_to(ROOT)}")


# ---- programs

TARGETS = {"x64": ["-target", "x86_64-unknown-linux-gnu"], "a64": ["-target", "arm64-apple-darwin"]}


def programs(catalogue: Path) -> list[tuple[Path, list[str]]]:
    """Real programs, the client's tests and benchmarks, and llvm-test-suite's."""
    out = []
    for d in ["sqlite", "lua/src", "zlib", "bzip2", "quickjs", "coremark"]:
        flags = ["-Isimple", '-DCOMPILER_FLAGS="x"', "-DITERATIONS=1"] if d == "coremark" else []
        out += [(f, flags) for f in sorted((catalogue / "catalogue/progs" / d).glob("*.c"))]
    for d in ["tests", "benchmarks/small"]:
        out += [(f, []) for f in sorted((HOME / "client" / d).glob("*.c"))]
    suite = catalogue / "suite/src"
    for d in ["SingleSource/Benchmarks", *(f"MultiSource/Benchmarks/{n}" for n in ("TSVC", "Olden", "MiBench", "Ptrdist"))]:
        out += [(f, ["-DSMALL_PROBLEM_SIZE"]) for f in sorted((suite / d).rglob("*.c"))]
    return out


class Compiles:
    def __init__(self, machine: str, level: str):
        self.at, self.machine, self.level = tempfile.mkdtemp(prefix="rules-"), machine, level
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()
        self.flags = [*TARGETS[machine], level, "-w", "-I.", "-I.."] + ([] if machine == "a64" else ["-isystem", sdk + "/usr/include"])

    def one(self, program: tuple, without: int | None = None, used: Path | None = None) -> tuple[str, object]:
        """("made", object), ("no", why) or ("slow", "")."""
        source, flags = program
        to = Path(f"{self.at}/{threading.get_ident()}.o")
        env = dict(os.environ)
        if without is not None:
            env["DECLARATIVE_WITHOUT"] = str(without)
        if used:
            env["DECLARATIVE_USED"] = str(used)
        try:
            ran = subprocess.run([WATCHED, *self.flags, *flags, "-c", source.name, "-o", to], cwd=source.parent, env=env, capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            return "slow", ""
        return ("no", ran.stderr[-300:].decode(errors="replace")) if ran.returncode else ("made", to.read_bytes())


def code_size(object_file: bytes) -> int:
    """The bytes of instructions in an object: ELF's executable sections, or Mach-O's __text."""
    if object_file[:4] == b"\x7fELF":
        word = lambda at, n: int.from_bytes(object_file[at:at + n], "little")
        head, each, count = word(0x28, 8), word(0x3A, 2), word(0x3C, 2)
        return sum(word(head + k * each + 0x20, 8) for k in range(count) if word(head + k * each + 8, 8) & 4)
    if object_file[:4] == b"\xcf\xfa\xed\xfe":
        at = object_file.index(b"__text\0")
        return int.from_bytes(object_file[at + 40:at + 48], "little")
    sys.exit("rules: neither ELF nor Mach-O")


def needed(paths: list[Path], machine: str, level: str, catalogue: Path, each: int, jobs: int) -> None:
    rules, make, all_programs = rules_of(paths), Compiles(machine, level), programs(catalogue)

    def uses(program: tuple) -> tuple:
        with tempfile.NamedTemporaryFile(dir=make.at) as said:
            how, made = make.one(program, used=Path(said.name))
            return program, made if how == "made" else None, {int(n) for n in said.read().split()} & rules.keys()
    where: dict[int, list] = defaultdict(list)
    whole: dict = {}
    with ThreadPoolExecutor(jobs) as pool:
        for program, made, keys in pool.map(uses, all_programs):
            if made is not None:
                whole[program[0]] = made
                for k in keys:
                    where[k].append(program)
    if len(whole) < 100:
        sys.exit(f"rules: only {len(whole)} of {len(all_programs)} programs compiled for {machine} at {level}, which says nothing of the rules; "
                 f"the last failed with: {make.one(all_programs[-1])[1]!r}"[:900])
    print(f"{len(whole)} of {len(all_programs)} programs compiled for {machine} at {level}; {len(where)} of {len(rules)} rules matched in some")

    def without(job: tuple) -> tuple:
        k, program = job
        how, made = make.one(program, without=k)
        return k, program, how, made
    # Of the programs a rule matches in, the smallest: they are as good and sooner compiled. And one that is large.
    work = []
    for k, some in where.items():
        some = sorted(some, key=lambda p: p[0].stat().st_size)
        work += [(k, p) for p in dict.fromkeys((q[0], tuple(q[1])) for q in some[:each - 1] + some[-1:])]
    found: dict[int, list] = defaultdict(list)
    with ThreadPoolExecutor(jobs) as pool:
        for k, program, how, made in pool.map(without, work):
            was = whole[program[0]]
            found[k].append(("cannot", 0) if how != "made" else ("same", 0) if made == was else ("other", code_size(made) - code_size(was)))
    said = {k: ("never" if k not in where else "same" if all(h == "same" for h, _ in found[k]) else
                "must" if any(h == "cannot" for h, _ in found[k]) else "gain" if sum(n for _, n in found[k]) > 0 else
                "even" if sum(n for _, n in found[k]) == 0 else "loss") for k in rules}
    means = {"never": "matched in no program", "same": "matched, and the code is the same without it",
             "loss": "the code is smaller without it", "even": "other code of the same size without it",
             "gain": "the code is larger without it", "must": "some program cannot be compiled without it"}
    for path in paths:
        mine = {k: r for k, r in rules.items() if r.path == path}
        print(f"\n{path.relative_to(ROOT)}")
        for what, text in means.items():
            print(f"  {sum(said[k] == what for k in mine):5} {text}")
        for what in ("same", "loss", "even", "never"):
            for k, r in mine.items():
                if said[k] == what:
                    print(f"  {what:5} {sum(n for _, n in found[k]):+6} in {len(where[k]):4}  {r.line}: {r.text[:150]}")
    HOME.joinpath(f"needed-{machine}{level}.json").write_text(json.dumps(
        {str(rules[k]): [said[k], len(where[k]), sum(n for _, n in found[k])] for k in rules}, indent=0))
    shutil.rmtree(make.at)


# ---- what is said twice

def commutative() -> set[str]:
    return set(re.findall(r"^node ([A-Z0-9-]+)\(.*\bcommutative\b", (ROOT / "backend/nodes.ir").read_text(), re.M))


def written_out(rule: Rule) -> list[tuple[str, ...]]:
    """The rule as each of those its lists stand for."""
    words = rule.words
    # (`part name[…]` is asked with that: a list comes before a part's name.)
    at = words.index("[") if "[" in words[:3] and rule.kind in ("rule", "part", "template") else 0
    if rule.kind == "part" and at != 1:
        at = 0
    if not at:
        return [tuple(words)]
    end = words.index("]")
    ways: list[dict[str, str]] = [{}]
    # (A number may have a sign, which is a word of its own.)
    for one in re.sub(r" - (?=\d)", " -", " ".join(words[at + 1:end])).split(" ; "):
        names, rows = one.split(" in ", 1)
        ways = [{**w, **dict(zip(names.split(), row.split()))} for w in ways for row in rows.split(" , ")]
    put = lambda word, by: "-".join(by.get(piece, piece) for piece in word.split("-"))
    return [tuple([*words[:at], *(put(w, by) for w in words[end + 1:])]) for by in ways]


def renamed(words: tuple[str, ...]) -> tuple[str, ...]:
    """With the names a rule gives called by their order, so that two that differ only in them are one."""
    names: dict[str, str] = {}
    out, head = [], True
    for n, w in enumerate(words):
        if head and re.fullmatch(r"[a-z][\w-]*", w) and w not in ("rule", "part", "template", "once", "as", "when", "in", "is") and not (n + 1 < len(words) and re.fullmatch(r"[a-z][\w-]*", words[n + 1]) and words[n + 1] not in ("as", "when")):
            names.setdefault(w, f"v{len(names)}")
        if w in ("when", "=>"):
            head = False
        out.append(names.get(w, w))
    return tuple(out)


def operands(words: list[str], both: set[str]) -> list[tuple[int, int, int]]:
    """Where the two operands of each commutative node begin and end: `(first, comma, end)`. Not of one with a constant on
    the right, which is where the graph keeps those."""
    out = []
    for n, w in enumerate(words[:-1]):
        if w in both and words[n + 1] == "(":
            deep, commas = 0, []
            for m in range(n + 1, len(words)):
                deep += (words[m] == "(") - (words[m] == ")")
                if words[m] == "," and deep == 1:
                    commas.append(m)
                if deep == 0:
                    if len(commas) == 1 and [x for x in words[commas[0] + 1:m] if x != "once"][:1] not in (["CONST"], ["number"]):
                        out.append((n + 2, commas[0], m))
                    break
    return out


def in_one_order(words: tuple[str, ...], both: set[str]) -> tuple[str, ...]:
    """A rule in the one of its ways that is first by its words, for the reader tries them all: any commutative node's
    operands changed about, the names it gives called by their order, and what `when` asks in one order."""
    words = list(words)
    if ":" in words and "=>" in words and words.index(":") < words.index("=>"):
        words = [words[0], *words[words.index(":") + 1:]]   # a rewrite rule, without its name
    ways, seen = [words], {tuple(words)}
    for way in ways:
        for first, comma, end in operands(way, both):
            other = [*way[:first], *way[comma + 1:end], ",", *way[first:comma], *way[end:]]
            if tuple(other) not in seen and len(seen) < 4096:
                seen.add(tuple(other))
                ways.append(other)
    def told(way: list[str]) -> tuple[str, ...]:
        way = list(renamed(tuple(way)))
        if "when" in way and "=>" in way and way.index("when") < way.index("=>"):
            a, b = way.index("when"), way.index("=>")
            asked, deep = [[]], 0
            for w in way[a + 1:b]:
                deep += (w == "(") - (w == ")")
                if w == "and" and deep == 0:
                    asked.append([])
                else:
                    asked[-1].append(w)
            way = [*way[:a + 1], *(w for one in sorted(asked) for w in (*one, "and")), *way[b:]]
        return tuple(way)
    return min(map(told, ways))


def repeated(path: Path) -> list[tuple[Rule, Rule]]:
    """Each rule or case that an earlier one is already, some way round, and that one."""
    both, first, out = commutative(), {}, []
    for r in read(path):
        if r.kind in ("rule", "part"):
            mine = [in_one_order(w, both) for w in written_out(r)]
            if all(m in first for m in mine):
                out.append((r, first[mine[0]]))
            for m in mine:
                first.setdefault(m, r)
    return out


def drop(path: Path, rules: list[Rule]) -> None:
    """Take rules out of their file: with what they go on to, and a comment that was of them alone."""
    lines, gone = path.read_text().split("\n"), set()
    for r in rules:
        n = r.line - 1
        gone.add(n)
        while n + 1 < len(lines) and lines[n + 1][:1] in (" ", "\t") and lines[n + 1].strip():
            n += 1
            gone.add(n)
    for n in sorted(gone):
        if n - 1 not in gone and lines[n - 1].startswith("#"):
            after = next((m for m in range(n, len(lines)) if m not in gone), None)
            if after is None or not lines[after].strip() or lines[after].startswith("#"):
                m = n - 1
                while m >= 0 and lines[m].startswith("#"):
                    gone.add(m)
                    m -= 1
    path.write_text("\n".join(line for n, line in enumerate(lines) if n not in gone))


def twice(paths: list[Path], show: int, write: bool) -> int:
    """Rules that are another over again, some way round, which have no use; and families that could be one rule with a list."""
    found = 0
    for path in paths:
        again = repeated(path)
        found += len(again)
        rules = [r for r in read(path) if r.kind in ("rule", "part", "template")]
        whole = {r.line for r, _ in again}
        flat = [(r, w) for r in rules for w in written_out(r)]
        print(f"\n{path.relative_to(ROOT)}: {len(rules)} rules, parts and templates; {len(again)} are another over again" + (", now gone" if write and again else ""))
        for r, before in again[:show]:
            print(f"  {r.line} is {before.line}: {r.text[:150]}")
        if write:
            drop(path, [r for r, _ in again])
            continue
        # What two rules differ in, where that is names of operations, instructions and numbers only.
        families = defaultdict(list)
        for r, w in flat:
            if r.line in whole:
                continue
            w = renamed(w)
            to = w.index("=>") if "=>" in w else w.index("=") if "=" in w else 0
            form = tuple("·" if re.fullmatch(r"[A-Z][A-Z0-9-]*|\d+|0x[0-9A-Fa-f]+", x) or (n > to and re.fullmatch(r"[a-z][\w-]*", x) and not re.fullmatch(r"v\d+|out|sf|and|or", x))
                         else x for n, x in enumerate(w))
            families[form].append((r, w))
        big = []
        for some in families.values():
            lines = list(dict.fromkeys(r for r, _ in some))
            if len(lines) > 1 and lines[0].kind != "template":
                differ = [n for n in range(len(some[0][1])) if len({w[n] for _, w in some}) > 1]
                kinds = len({tuple(w[n] for _, w in some) for n in differ})
                big.append(((len(lines) - 1) * len(some[0][1]) - kinds * len(some), kinds, lines))
        big = sorted((b for b in big if b[0] > 0), key=lambda b: -b[0])
        print(f"  {len(big)} families of rules could each be one with a list; they are {sum(len(b[2]) for b in big)} rules")
        for saved, kinds, lines in big[:show]:
            print(f"    {len(lines)} rules that differ in {kinds}: {', '.join(str(r.line) for r in lines[:12])}: {lines[0].text[:130]}")
    return found


# ---- what can never be reached

NAME = r"[a-z][\w-]*"


class Shape:
    """A pattern in full: `op` is a node, a part with what it is asked, or "" for anything; `name` is what it is called."""
    def __init__(self, op: str, kids: list["Shape"], name: str, payload: str, once: bool, type: str = ""):
        self.op, self.kids, self.name, self.payload, self.once, self.type = op, kids, name, payload, once, type


def shape_of(words: list[str]) -> Shape:
    at = 0
    def one() -> Shape:
        nonlocal at
        once = words[at] == "once"
        at += once
        word, op, name, payload, kids = words[at], "", "", "", []
        at += 1
        named = lambda: at < len(words) and re.fullmatch(NAME, words[at]) and words[at] not in ("as", "when")
        if re.fullmatch(r"[A-Z][A-Z0-9-]*", word):
            op = word
            if named() or (op == "CONST" and at < len(words) and re.fullmatch(r"-|\d+|0x[0-9A-Fa-f]+", words[at])):
                while at < len(words) and words[at] not in (",", ")", "as", "when", ":"):
                    payload, at = payload + words[at], at + 1
            if at < len(words) and words[at] == "(":
                at += 1
                while words[at] != ")":
                    kids.append(one())
                    at += words[at] == ","
                at += 1
        elif at < len(words) and words[at] == "[":
            end = words.index("]", at)
            op, name, at = " ".join(words[at - 1:end + 1]), words[end + 1], end + 2
        elif named():
            op, name, at = word, words[at], at + 1
        elif word != "_":
            name = word
        type = ""
        while at < len(words) and words[at] in ("as", ":", "first", "fits"):
            if words[at] in ("first", "fits"):   # what a rewrite asks of a node besides
                type, at = type + words[at], at + 1
                continue
            if words[at] == "as":
                name = words[at + 1]
            else:
                type = words[at + 1]
            at += 2
        if kids and named():                     # `ADD(x, y) fits`: what it says of itself, by a name
            payload, at = words[at], at + 1
        return Shape(op, kids, name, payload, once, type)
    found = one()
    if at != len(words):
        raise ValueError(f"a pattern that is not understood: {' '.join(words)}")
    return found


def asked(words: list[str]) -> list[tuple[str, ...]]:
    """What has to hold, each part of it; all of it as one where `or` is not within brackets."""
    out, deep = [[]], 0
    for w in words:
        deep += (w == "(") - (w == ")")
        if w == "or" and deep == 0:
            return [tuple(words)]
        if w == "and" and deep == 0:
            out.append([])
        else:
            out[-1].append(w)
    return [tuple(o) for o in out if o]


def within(a: Shape, b: Shape, names: dict[str, str], both: set[str], parts: dict[str, list["Case"]] = {}) -> list[dict[str, str]]:
    """The ways in which whatever is `b` is `a` too: what the names of `a` are called in `b`. A part takes what any
    of its cases (`parts`) does that asks for nothing besides."""
    if a.once and not b.once:
        return []
    if a.op != b.op and any(not c.holds and within(c.shape, b, {}, both, parts) for c in parts.get(a.op.split(" ")[0], ())):
        names = dict(names)
        if a.name and names.setdefault(a.name, b.name or f"(unnamed {id(b)})") != (b.name or f"(unnamed {id(b)})"):
            return []
        return [names]
    if (a.op and a.op != b.op) or (a.type and a.type != b.type):
        return []
    if a.payload and not re.fullmatch(NAME, a.payload) and a.payload != b.payload:
        return []   # one number, and the other another or any
    names = dict(names)
    for x, y in ((a.name, b.name or f"(unnamed {id(b)})"), (a.payload, b.payload or f"(unnamed {id(b)} payload)")):
        if x and names.setdefault(x, y) != y:
            return []
    if not a.kids:
        return [names]
    if len(a.kids) != len(b.kids):
        return []
    ways = []
    for order in ([b.kids, b.kids[::-1]] if a.op in both and len(b.kids) == 2 else [b.kids]):
        some = [names]
        for x, y in zip(a.kids, order):
            some = [n for s in some for n in within(x, y, s, both, parts)]
        ways += some
    return ways


class Case:
    """One rule, case or template with its list written out: what it is one of, its pattern, and what has to hold."""
    def __init__(self, rule: Rule, words: tuple[str, ...]):
        self.rule, words = rule, list(words)
        arrow = next((n for n, w in enumerate(words) if w == "=>" or (w == "=" and rule.kind == "template")), len(words))
        head = words[1:arrow]
        if rule.kind == "rule" and head[1:2] == [":"]:
            head = head[2:]   # a rewrite rule's name
        cut = head.index("when") if "when" in head else len(head)
        self.of, self.holds, head = "rule", asked(head[cut + 1:]), head[:cut]
        if rule.kind == "template":
            self.of, self.shape = "template " + head[0], Shape("", [Shape("", [], w, "", False) for w in head[1:] if re.fullmatch(NAME, w)], "", "", False)
            return
        if rule.kind == "part":
            self.of, at = "part " + head[0], 1
            for opened, closed in ("[]", "()"):
                if at < len(head) and head[at] == opened:
                    at = head.index(closed, at) + 1
            head = head[at:]
        self.shape = shape_of(head)
        if rule.path.name == "wasm.lower" and head[-2:] == ["as", "i32"]:
            self.of = "rule as i32"   # what a node is made by where a half of it is wanted

    def hides(self, other: "Case", both: set[str], parts: dict[str, list["Case"]]) -> bool:
        """Whether whatever `other` is for is taken by this one, before it."""
        if self.of != other.of:
            return False
        theirs = set(other.holds)
        return any(all(tuple(n.get(w, w) for w in one) in theirs for one in self.holds)
                   for n in within(self.shape, other.shape, {}, both, parts))


def hidden(paths: list[Path], show: int) -> int:
    """Rules that nothing gets to, for one before them takes all they are for: that they are there says they were to be first."""
    found, both = 0, commutative()
    for path in paths:
        before, out = defaultdict(list), []
        rules = read(path)
        parts = defaultdict(list)
        for r in rules:
            if r.kind == "part":
                for w in written_out(r):
                    case = Case(r, w)
                    parts[case.of.split(" ")[1]].append(case)
        for r in rules:
            if r.kind not in ("rule", "part", "template"):
                continue
            mine = [Case(r, w) for w in written_out(r)]
            for case in mine:
                key = (case.of, case.shape.op)
                by = next((b for k in [key, *(k for k in list(before) if k[0] == case.of and k != key and not k[1][:1].isupper())]
                           for b in before[k] if b.hides(case, both, parts)), None)
                if by and by.rule is not r:
                    out.append((r, by.rule))
                before[key].append(case)
        out = list(dict.fromkeys(out))
        found += len(out)
        print(f"{path.relative_to(ROOT)}: {len(out)} rules have cases nothing gets to")
        for r, by in out[:show]:
            print(f"  {r.line}, for {by.line} is before it: {r.text[:150]}")
    return found


# ---- what the machines' files say that is true of any machine

class Pattern:
    """A node with what it is of, a part, or a variable (`op` is "" then)."""
    def __init__(self, op: str, kids: list, name: str = ""):
        self.op, self.kids, self.name = op, kids, name

    def size(self) -> int:
        return bool(self.op) + sum(k.size() for k in self.kids)

    def ops(self) -> set[str]:
        return {self.op} - {""} | {o for k in self.kids for o in k.ops()}

    def shape(self, both: set[str]) -> str:
        """Without names, and with the operands of what may be turned round in one order."""
        if not self.op:
            return "_"
        kids = [k.shape(both) for k in self.kids]
        return self.op + (f"({', '.join(sorted(kids, reverse=True) if self.op in both else kids)})" if kids else "")


def pattern_of(words: list[str], numbers: set[str]) -> Pattern | None:
    """The pattern at the front of `words`; `numbers` are the parts that only constants are."""
    at = 0
    def one() -> Pattern:
        nonlocal at
        while words[at] == "once":
            at += 1
        word = words[at]
        at += 1
        kids, op, name = [], "", ""
        if re.fullmatch(r"[A-Z][A-Z0-9-]*", word):
            op = word
            if at < len(words) and words[at] == "(":
                at += 1
                while words[at] != ")":
                    kids.append(one())
                    if words[at] == ",":
                        at += 1
                at += 1
            elif at < len(words) and re.fullmatch(r"[a-z][\w-]*|\d+", words[at]) and words[at] not in ("as", "when"):
                name = words[at]
                at += 1
        elif at < len(words) and re.fullmatch(r"[a-z][\w-]*", words[at]) and words[at] not in ("as", "when"):
            op, name = "CONST" if word in numbers else word, words[at]
            at += 1
        elif at < len(words) and words[at] == "[" and "]" in words[at:]:
            at = words.index("]", at) + 1   # what a part is asked with
            op, name = word, words[at]
            at += 1
        else:
            name = word
        while at < len(words) and words[at] not in (",", ")"):
            at += 1   # `as` and what may follow it
        return Pattern(op, kids, name)
    try:
        return one()
    except IndexError:
        return None


class Selected:
    """One rule of a `.lower`, its lists written out: a pattern, when it holds, and the calls it is made by."""
    def __init__(self, rule: Rule, words: tuple[str, ...], numbers: set[str]):
        self.rule = rule
        arrow = words.index("=>")
        head = list(words[1:arrow])
        cut = head.index("when") if "when" in head else len(head)
        self.pattern, self.guard = pattern_of(head[:cut], numbers), head[cut + 1:]
        self.text = " ".join(head[:cut])
        self.calls = calls_of(list(words[arrow + 1:]))
        self.constants = {k.name for k in every(self.pattern) if k.op == "CONST"} if self.pattern else set()
        self.width = next((int(self.guard[n + 2]) for n in range(len(self.guard) - 2)
                           if self.guard[n:n + 2] == ["width", "=="] and self.guard[n + 2].isdigit()), 0)


def every(p: Pattern) -> list[Pattern]:
    return [p] + [q for k in p.kids for q in every(k)]


def calls_of(words: list[str]) -> list[tuple[str, list[list[str]]]]:
    """`f(a, b + 1) ; g(c)` as names with the words of each argument."""
    out, at = [], 0
    while at < len(words):
        name, args = words[at], []
        at += 1
        if at < len(words) and words[at] == "(":
            deep, now = 1, []
            at += 1
            while at < len(words) and deep:
                w = words[at]
                deep += (w == "(") - (w == ")")
                if deep == 1 and w == ",":
                    args.append(now)
                    now = []
                elif deep:
                    now.append(w)
                at += 1
            args.append(now)
        out.append((name, args))
        while at < len(words) and words[at] == ";":
            at += 1
    return out


def number_text(words: list[str], width: int) -> str | None:
    """An argument as Python, if it is arithmetic of numbers alone."""
    known = {"width": str(width), "log2": "log2", "~": "~"}
    out = [known.get(w, w) for w in words]
    return " ".join(out) if all(re.fullmatch(r"[a-z][\w]*|\d+|0x[0-9A-Fa-f]+|[-+*/%&|^()~]|<<|>>", w) for w in out) else None


def alike(small: Selected, large: Selected) -> dict[str, str] | None:
    """What the names of `small` are to be for it to be made by the very calls of `large`; None if by none."""
    if [c[0] for c in small.calls] != [c[0] for c in large.calls] or not small.calls:
        return None
    # What is only the register of an operand (`=> x`), or nothing at all, is no instruction to compare.
    if all(not args for _, args in small.calls):
        return None
    of: dict[str, tuple[str, ...]] = {}
    free = {k.name for k in every(small.pattern)} | {w for _, args in small.calls for a in args for w in a if w == "$"}
    words = lambda a: re.findall(r"\$ ?[\w-]+|\S+", " ".join(a))
    waiting = []
    def bind(name: str, to: list[str]) -> bool:
        return of.setdefault(name, tuple(to)) == tuple(to)
    for (_, ours), (_, theirs) in zip(small.calls, large.calls):
        if len(ours) != len(theirs):
            return None
        for a, b in zip(ours, theirs):
            a, b = words(a), words(b)
            if len(a) == 1 and (a[0] in free or a[0].startswith("$")):
                if a[0].startswith("$") and not b[0].startswith("$") or not bind(a[0], b):
                    return None
            elif a == ["sf"] and (b in (["sf"], ["0"], ["1"])):
                # Of 32 bits or of 64, which is to be the same all through.
                if b != ["sf"] and small.width and (small.width == 64) != (b == ["1"]) or not bind("sf", b):
                    return None
            elif a != b:
                waiting.append((a, b))
    for a, b in waiting:
        # Not in the same words: the same number for every constant there may be?
        wide = 32 if of.get("sf") == ("0",) else 64
        if len(a) == len(b) and all(x == y or x in free and bind(x, [y]) for x, y in zip(a, b)):
            continue
        ours, theirs = number_text(a, wide), number_text(b, wide)
        mine, its = [w for w in dict.fromkeys(a) if w in small.constants], [w for w in dict.fromkeys(b) if w in large.constants]
        if ours is None or theirs is None or len(mine) != 1 or len(its) != 1:
            return None
        def value(text: str, name: str, k: int) -> int | None:
            try:
                return eval(text, {"__builtins__": {}}, {name: k, "log2": lambda v: v.bit_length() - 1})
            except (NameError, SyntaxError, TypeError, ValueError, ZeroDivisionError):
                return None
        got = [(value(ours, mine[0], k), value(theirs, its[0], k)) for k in range(1, wide)]
        if any(x is None or x != y for x, y in got) or not bind(mine[0], [its[0]]):
            return None
    return {k: " ".join(v) for k, v in of.items()}


CAUSES = {
    "width": "only the width differs: extended, cut or masked around the same operation",
    "zero": "an operand is zero, which has a register of its own",
    "memory": "with something in memory: look whether it is what the machine's loads do",
    "other": "another way to write the same number",
}


def cause(large: Selected, small: Selected, of: dict[str, str]) -> str:
    """Why a rule is made as a smaller one is, by what its pattern has more of."""
    more = Counter(k.op for k in every(large.pattern) if k.op) - Counter(k.op for k in every(small.pattern) if k.op)
    if set(more) & {"LOAD", "STORE", "memory", "place"} or small.pattern.op == "LOAD" != large.pattern.op:
        return "memory"
    if any(v in ("zr", "zero") for v in of.values()):
        return "zero"
    if set(more) & {"ZEXT", "SEXT", "TRUNC", "AND"} and set(more) <= {"ZEXT", "SEXT", "TRUNC", "AND", "CONST"}:
        return "width"
    return "other"


def shared(paths: list[Path], show: int) -> int:
    """Two kinds of rule that are not of one machine: one made by the calls that a smaller pattern is made by, which says
    only that the two patterns are the same number; and a pattern that several machines' files have."""
    both = commutative()
    machines = [p for p in paths if p.suffix == ".lower"] or sorted(p for p in (ROOT / "targets").glob("*/*.lower"))
    rewrites = sorted((ROOT / "backend").glob("*.rewrite"))
    said = defaultdict(list)
    for path in rewrites:
        for r in read(path):
            if r.kind == "rule":
                for w in written_out(r):
                    if ":" in w and "=>" in w:
                        head = list(w[w.index(":") + 1:w.index("=>")])
                        p = pattern_of(head[:head.index("when")] if "when" in head else head, set())
                        if p and p.size() > 1:
                            said[p.shape(both)].append(r)
    shapes: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    unread = []
    for path in machines:
        rules = read(path)
        cases = defaultdict(set)
        for r in rules:
            if r.kind == "part":
                for w in written_out(r):
                    cases[w[1]].add(w[2])
        numbers = {name for name, ops in cases.items() if ops == {"CONST"}}
        mine = []
        for r in rules:
            if r.kind == "rule":
                for w in written_out(r):
                    one = Selected(r, w, numbers) if "=>" in w else None
                    if one and one.pattern:
                        mine.append(one)
                    else:
                        unread.append(r)
        if not mine:
            print(f"{path.name}: no rules of patterns, passed over")
        by = defaultdict(list)
        for one in mine:
            by[tuple(c[0] for c in one.calls)].append(one)
        for large in mine:
            n = large.pattern.size()
            if n < 2:
                continue
            found = None
            for small in sorted(by[tuple(c[0] for c in large.calls)], key=lambda s: s.pattern.size()):
                if small.pattern.size() >= n:
                    break
                if small.rule is not large.rule and (of := alike(small, large)) is not None:
                    found = small, of
                    break
            shapes[large.pattern.shape(both)][path.stem].append((large, found))
    if unread:
        print(f"{len(unread)} rules could not be read: {', '.join(map(str, unread[:8]))}")
    facts = {s: m for s, m in shapes.items() if any(f for some in m.values() for _, f in some)}
    why: dict[str, dict[Rule, tuple]] = defaultdict(dict)
    for shape, by_machine in facts.items():
        for some in by_machine.values():
            for large, f in some:
                if f and all(large.rule not in w for w in why.values()):
                    why[cause(large, *f)][large.rule] = (large, *f, shape)
    print(f"\n{sum(len(w) for w in why.values())} rules are made by the very calls a smaller pattern is made by. They say that two patterns are the same "
          "number,\nwhich a shared rule can say once if it is so for every machine:")
    for name, text in CAUSES.items():
        if not why[name]:
            continue
        of_each = Counter(r.path.stem for r in why[name])
        print(f"  {len(why[name]):4}  {text}   ({', '.join(f'{k} {n}' for k, n in sorted(of_each.items()))})")
    for name, text in CAUSES.items():
        if not why[name]:
            continue
        # First what most machines have.
        some = sorted(why[name].items(), key=lambda x: (-len(facts[x[1][3]]), x[1][3], x[0].path.stem, x[0].line))
        print(f"\n{text}")
        last = ""
        for rule, (large, small, of, shape) in some[:show]:
            if shape != last:
                print(f"  {shape}   [{', '.join(facts[shape])}]" + (f"   shared rules have this pattern: {', '.join(dict.fromkeys(map(str, said[shape])))}" if shape in said else ""))
                last = shape
            where = ", ".join(f"{k} = {v}" for k, v in of.items() if not k.startswith("$") and k not in ("_", v))
            print(f"    {rule}: {large.text}\n        as {small.rule}: {small.text}" + (f", with {where}" if where else ""))
        if len(some) > show:
            print(f"  … and {len(some) - show} more rules (--show)")
    both_have = sorted((s, m) for s, m in shapes.items() if len(m) > 1 and s not in facts)
    print(f"\n{len(both_have)} other patterns that several machines have, of which the instruction may be each machine's own:")
    for shape, by_machine in both_have[:show]:
        print(f"    {shape}   " + "; ".join(f"{k} {', '.join(str(n) for n in dict.fromkeys(o.rule.line for o, _ in v))}" for k, v in by_machine.items()))
    return len(facts)


# ---- what is missing: every small expression, against clang

BINARY = {"add": "+", "sub": "-", "mul": "*", "and": "&", "or": "|", "xor": "^", "shl": "<<", "shr": ">>",
          "eq": "==", "ne": "!=", "lt": "<", "le": "<="}
COMPARES = ("eq", "ne", "lt", "le")
WIDTHS = {"i32": ("int", 32), "u32": ("unsigned", 32), "i64": ("long", 64), "u64": ("unsigned long", 64),
          "u8": ("unsigned char", 8), "i16": ("short", 16)}


def expressions(ty: str) -> dict[str, tuple[str, str]]:
    """By name, the shape and the C of a function: of one operation, and of two, one in the other, with a parameter, a
    number or what is in memory for each operand; its answer returned, branched on, chosen by or stored."""
    c, bits = WIDTHS[ty]
    un = "unsigned long" if bits == 64 else "unsigned"
    leaves = {"a": "a", "b": "b", "1": f"({c})1", "7": f"({c})7", "mask": f"({c})0x{'f' * (bits // 8)}", "mem": "*p", "elem": "q[i]"}
    def apply(op: str, x: str, y: str) -> str:
        if op in ("shl", "shr"):
            return f"({c})(({x}) {BINARY[op]} (({y}) & {bits - 1}))" if op == "shr" else f"({c})(({un})({x}) << (({y}) & {bits - 1}))"
        if op in COMPARES:
            return f"({x}) {BINARY[op]} ({y})"
        return f"({c})(({un})({x}) {BINARY[op]} ({un})({y}))"
    values: dict[str, tuple[str, bool]] = {}
    ones = {}
    for op in BINARY:
        for x, y in [("a", "b"), ("a", "1"), ("a", "7"), ("a", "mask"), ("a", "mem"), ("a", "elem"), ("mem", "a"), ("1", "a")]:
            ones[f"{op}({x},{y})"] = (apply(op, leaves[x], leaves[y]), op in COMPARES)
    values.update(ones)
    for op in BINARY:
        for name, (inner, _) in ones.items():
            for z in ("d", "1", "0", "7", "mem2"):
                leaf = {"d": "d", "mem2": "*r", "0": f"({c})0"}.get(z) or leaves[z]
                values[f"{op}({name},{z})"] = (apply(op, inner, leaf), op in COMPARES)
            if op in ("sub", "shl", "shr", "lt", "le"):
                values[f"{op}(d,{name})"] = (apply(op, "d", inner), op in COMPARES)
    for one in ("~", "-"):
        for name, (inner, _) in ones.items():
            values[f"{'not' if one == '~' else 'neg'}({name})"] = (f"({c})({one}({un})({inner}))", False)
    sign = f"{c} a, {c} b, {c} d, {c} *p, {c} *q, long i, {c} *r"
    out = {}
    for name, (text, truth) in values.items():
        out[f"{ty} {name}"] = f"{'int' if truth else c} @({sign}) {{ return {text}; }}"
        if truth or name.count("(") == 1:
            out[f"{ty} if {name}"] = f"void @({sign}) {{ if ({text}) yes(); else no(); }}"
            out[f"{ty} choose {name}"] = f"{c} @({sign}) {{ return ({text}) ? b : d; }}"
        if not truth:
            out[f"{ty} store {name}"] = f"void @({sign}) {{ *r = {text}; }}"
    return out


def disassembled(command: list[str], source: Path, to: Path) -> dict[str, list[str]]:
    ran = subprocess.run([*command, "-c", source, "-o", to], capture_output=True, text=True)
    if ran.returncode:
        sys.exit(f"rules: {command[0]} does not compile what was made:\n{ran.stderr[-2000:]}")
    tool = shutil.which("llvm-objdump") or next(map(str, Path("/opt/homebrew/opt").glob("llvm*/bin/llvm-objdump")), "")
    if not tool:
        sys.exit("rules: there is no llvm-objdump")
    text = subprocess.run([tool, "-d", "--no-show-raw-insn", "--no-leading-addr", "-M", "intel", to] if "x86" in " ".join(command) else
                          [tool, "-d", "--no-show-raw-insn", "--no-leading-addr", to], capture_output=True, text=True, check=True).stdout
    out: dict[str, list[str]] = {}
    for line in text.split("\n"):
        if m := re.match(r"<_?(\w+)>:", line):
            now = out.setdefault(m[1], [])
        elif line[:1] in " \t" and line.strip() and not re.match(r"\s*(nop|int3|udf|brk)", line):
            now.append(re.sub(r"\s+", " ", line.strip()))
    return out


def missing(cc: Path, machine: str, level: str, flags: list[str], show: int, types: list[str], match: str) -> None:
    at = Path(tempfile.mkdtemp(prefix="rules-"))
    def one(ty: str) -> list[tuple]:
        some = expressions(ty)
        names = {f"f{n}": name for n, name in enumerate(some)}
        source = at / f"{ty}.c"
        source.write_text("void yes(void); void no(void);\n" + "\n".join(some[name].replace("@", f, 1) for f, name in names.items()) + "\n")
        ours = disassembled([str(cc), *TARGETS[machine], level, "-w", *flags], source, at / f"{ty}-ours.o")
        theirs = disassembled(["clang", *TARGETS[machine], level, "-w", "-fomit-frame-pointer", *flags], source, at / f"{ty}-theirs.o")
        return [(name, some[name], ours[f], theirs[f]) for f, name in names.items()]
    with ThreadPoolExecutor(6) as pool:
        rows = [r for some in pool.map(one, types) for r in some]
    # A copy of a register costs nothing where the machine renames it, or runs it as one with what works on the copy.
    count = lambda code: sum(not re.match(r"(ret|jmp)|mov [a-z]\w*, [a-z]\w*$", i) for i in code)
    less = [r for r in rows if count(r[2]) < count(r[3])]
    more = [r for r in rows if count(r[2]) > count(r[3])]
    total = lambda k: sum(count(r[k]) for r in rows)
    print(f"{len(rows)} expressions for {machine} at {level}: {total(2)} instructions, clang {total(3)} ({100 * (total(2) / total(3) - 1):+.1f}%). "
          f"Fewer than clang in {len(less)}, more in {len(more)}")
    # What is alike is put together: by what is there too much, and what clang has for it.
    groups = defaultdict(list)
    word = lambda i: "copy" if re.match(r"mov [a-z]\w*, [a-z]\w*$", i) else i.split()[0] + ("[]" if "[" in i else "")
    for r in more:
        a, b = Counter(map(word, r[2])), Counter(map(word, r[3]))
        groups[" ".join(sorted((a - b).elements())) + "  for  " + " ".join(sorted((b - a).elements()))].append(r)
    for what, some in sorted(groups.items(), key=lambda g: -sum(count(r[2]) - count(r[3]) for r in g[1])):
        if match and not any(match in r[0] for r in some):
            continue
        if show <= 0:
            break
        show -= 1
        name, text, ours, theirs = min(some, key=lambda r: len(r[2]))
        print(f"\n{len(some)} times {what}\n  {', '.join(r[0] for r in some[:4])}\n    {text}\n    ours:  {' ; '.join(ours)}\n    clang: {' ; '.join(theirs)}")
    shutil.rmtree(at)


# ---- conditions that are not needed

def conditions(rule: Rule) -> tuple[str, list[str], str] | None:
    """What is before `when`, the conditions one by one, and what is after them; or None if they are not simply all asked."""
    if rule.words.count("when") != 1:
        return None
    asked, depth, start, end = [], 0, None, len(rule.text)
    for m in TOKEN.finditer(rule.text):
        w = m[0]
        depth += (w in "([") - (w in ")]")
        if w == "when":
            front, start = rule.text[:m.start()], m.end()
        elif start is not None and depth == 0:
            if w == "or":
                return None
            if w == "and":
                asked.append(rule.text[start:m.start()].strip())
                start = m.end()
            if w == "=>":
                end = m.start()
                break
    asked.append(rule.text[start:end].strip())
    return front, asked, rule.text[end:]


ONLY = """(module native-backend.rt.without)
(import "coil.var" :use [var-static])
;;; The one rule that is in force.
(def only (var-static i64 0))
(defn in-force? [(key i64)] (-> bool) (= key (get only)))
"""


def watched_copy(name: str, without: str) -> Path:
    """This project once more, where what WITHOUT says decides which rules are in force."""
    home = HOME / name
    shutil.rmtree(home, ignore_errors=True)
    shutil.copytree(ROOT, home, ignore=shutil.ignore_patterns("out", ".git", ".worktrees", "build"))
    text = home / "lang/text.coil"
    was = text.read_text()
    if was.count("(const WATCHED false)") != 1:
        sys.exit("rules: lang/text.coil has no WATCHED to turn on")
    text.write_text(was.replace("(const WATCHED false)", "(const WATCHED true)"))
    (home / "rt/without.coil").write_text(without)
    return home


def loose_check(names: list[str]) -> str:
    """A program that checks each rule of the files `names` alone, as if there were no other: a rule is named by its line."""
    imports = "\n".join(f'(import "native-backend.backend.{n}.rewrite" :as {n})' for n in names)
    each = "\n".join(f"""  (for [i (range 1 (+ {n}/RULES 1))]
    (when (and (= (% i of) part) (>= (+ at i) from))
      (let [line (match (parse-int (sub ({n}/rule-name i) 1 5)) (Some [v] v) (None [] (panic "no line in {{}}" ({n}/rule-name i))))]
        (println "at {{}} {n} {{}}" (+ at i) line)
        (set without/only (+ {{{n}}} line))
        (println "bad {{}}" ({n}/check-some (mut cx) 3000 i (+ {n}/RULES 1))))))
  (set! at (+ at {n}/RULES))""" for n in names)
    for n in names:
        each = each.replace(f"{{{n}}}", str(key(Path(n + ".rewrite"), 0)))
    return f"""(module tests.loose)
(import "coil.alloc" :use [malloc-allocator])
(import "coil.primitive" :as prim)
(import "coil.string" :as str)
(import "coil.var" :use [var-static])
(import "native-backend.rt.graph" :as graph)
(import "native-backend.rt.without" :as without)
(import "native-backend.target" :as target)
(import "native-backend.backend.optimizer.unit" :as st)
(target/machine-import "native-backend.targets.{{}}.{{}}.lower" :as opt)
{imports}
(defn number [(argv (ptr (ptr i8))) (i i64)] (-> i64)
  (match (parse-int (str/from-cstr (prim/load (prim/index argv i)))) (Some [v] v) (None [] (panic "usage: loose PART OF FROM"))))
(defn main [(argc i32) (argv (ptr (ptr i8)))] (-> i64)
  (let [part (number argv 1) of (number argv 2) from (number argv 3) (mut at) 0
        (mut cx) (st/create (opt/Here) (graph/create (malloc-allocator)) (malloc-allocator))]
{each}
  0))
"""


def loose(paths: list[Path], jobs: int) -> None:
    """Conditions a rule is as right without: each rule once more for each, without it, and checked alone."""
    paths = paths or sorted((ROOT / "backend").glob("*.rewrite"))
    home = watched_copy("loose", ONLY)
    asked: dict[tuple[str, int], tuple[Rule, str]] = {}
    kept = 0
    for path in paths:
        lines = [r.text for r in read(path) if r.kind != "rule"]
        for r in read(path):
            parts = conditions(r) if r.kind == "rule" else None
            if not parts:
                continue
            before, all_asked, after = parts
            for i, one in enumerate(all_asked):
                # How often something is used, or what is turned on, is no matter of being right.
                if re.search(r"\b(uses|enabled)\(", one):
                    kept += 1
                    continue
                rest = " and ".join(c for j, c in enumerate(all_asked) if j != i)
                line = len(lines) + 1
                named = re.sub(r"^rule\s*[\w-]*", f"rule L{line:04}", before)
                asked[path.stem, line] = r, one
                lines.append(f"{named.rstrip()}{' when ' + rest if rest else ''} {after}")
        (home / "backend" / path.name).write_text("\n".join(lines) + "\n")
    names = [p.stem for p in paths]
    (home / "tests/loose.coil").write_text(loose_check(names))
    ran = subprocess.run(["coil", "build", "loose.coil", "--release", "-o", str(home / "check")], cwd=home / "tests",
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if ran.returncode:
        sys.exit("rules: the check was not built:\n" + ran.stdout[-3000:])

    wrong: dict[tuple[str, int], str] = {}

    def part(k: int) -> None:
        start, here = 0, None
        while True:
            ran = subprocess.Popen([home / "check", str(k), str(jobs), str(start)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            # Without its condition a rule may undo what it did, for ever.
            slow = threading.Timer(15, ran.kill)
            slow.start()
            for line in ran.stdout:
                w = line.split()
                if w[:1] == ["at"]:
                    here, start = (w[2], int(w[3])), int(w[1]) + 1
                    slow.cancel()
                    slow = threading.Timer(15, ran.kill)
                    slow.start()
                elif here and (w[:1] == ["WRONG"] or line.startswith("  never") or line.startswith("  not checked")):
                    wrong.setdefault(here, line.strip())
            slow.cancel()
            if ran.wait() == 0:
                return
            if here is None:
                sys.exit("rules: the check does not run")
            wrong.setdefault(here, "the check does not come to an end")

    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(part, range(jobs)))
    free = [k for k in asked if k not in wrong]
    odd = [k for k, why in wrong.items() if not why.startswith("WRONG")]
    print(f"{len(asked)} conditions, {len(free)} of which their rules are as right without "
          f"({len(odd)} could not be told; {kept} more ask how often something is used)")
    for k in free:
        r, one = asked[k]
        print(f"  {r}: {r.words[1] if r.words[1] != '[' else ''}: {one}")
    for k in odd:
        print(f"  not told: {asked[k][0]}: {asked[k][1]}: {wrong[k][:100]}")


# ---- rules that follow from the others

ALL_BUT = ONLY.replace("The one rule that is in force.", "The one rule that is not in force.").replace("(= key (get only))", "(!= key (get only))")


def derived_check(paths: list[Path]) -> str:
    """A program that makes examples of each rule, and simplifies them all the way with it and without."""
    names = [p.stem for p in paths]
    imports = "\n".join(f'(import "native-backend.backend.{n}.rewrite" :as {n})' for n in names)
    solve = {p.stem: "(facts/solve (mut cx))" if re.search(r"^facts ", p.read_text(), re.M) else "" for p in paths}
    each = "\n".join(f"""  (when (= file "{n}")
    (when (= which 0) (println "{{}}" {n}/RULES))
    (when (> which 0)
      (let [i which line (line-of ({n}/rule-name i)) rule (+ {key(Path(n + ".rewrite"), 0)} line)
            (mut seen) 0 (mut same) 0]
        (for [seed (range 1 40000)]
          (when (< seen 60)
            (set without/only 0)
            (let [(mut rnd) ({n}/first-roll (primitive/imul (cast u64 seed) (: 0x9E3779B97F4A7C15 u64)))
                  trial ({n}/trial! (mut cx) (mut rnd) i)]
              (unless (.buildable trial) (set! seen 1000))
              (when (and (!= (.root trial) 0) (= (line-of ({n}/rule-name (.fired trial))) line))
                (let [with (let [end (rooted! (mut cx) (.root trial))] {solve[n]} ({n}/run (mut cx)) (written! (mut cx) end))]
                  (set without/only rule)
                  (let [(mut again) ({n}/first-roll (primitive/imul (cast u64 seed) (: 0x9E3779B97F4A7C15 u64)))
                        _ ({n}/trial! (mut cx) (mut again) i)   ; (the same graph: the root is where it was)
                        less (let [end (rooted! (mut cx) (.root trial))] {solve[n]} ({n}/run (mut cx)) (written! (mut cx) end))]
                    (set! seen (+ seen 1))
                    (when (= less with) (set! same (+ same 1)))
                    (when (and shown (!= less with) (= seen (+ same 1))) (eprintln "{n} {{}}\n  with    {{}}\n  without {{}}" ({n}/rule-name i) with less))))))))
        (println "{n} {{}} {{}} {{}} {{}}" line ({n}/rule-name i) same (if (= seen 1000) 0 seen)))))""" for n in names)
    return f"""(module tests.derived)
(import "coil.alloc" :use [malloc-allocator])
(import "coil.primitive" :as primitive)
(import "coil.string" :as str)
(import "native-backend.rt.graph" :as graph)
(import "native-backend.rt.without" :as without)
(import "native-backend.target" :as target)
(import "native-backend.backend.nodes.ir" :as ir)
(import "native-backend.backend.optimizer.unit" :as st)
(import "native-backend.backend.facts.flow" :as facts)
(target/machine-import "native-backend.targets.{{}}.{{}}.lower" :as opt)
{imports}
(defn number [(argv (ptr (ptr i8))) (i i64)] (-> i64)
  (match (parse-int (str/from-cstr (primitive/load (primitive/index argv i)))) (Some [v] v) (None [] (panic "usage: check FILE RULE [shown]"))))
(defn line-of [(name String)] (-> i64)
  (match (parse-int (sub name 1 5)) (Some [v] v) (None [] (panic "no line in {{}}" name))))
;;; ROOT is what the function returns.
(defn rooted! [(cx (mut (st/State opt/Here))) (root i32)] (-> i32)
  (let [start (ir/start! (mut (.g cx))) end (ir/return! (mut (.g cx)) start 1)]
    (graph/set-input! (mut (.g cx)) end 1 root)
    (st/begin! (mut cx))
    ; (Another graph than the last, all of which is still to be looked at.)
    (set! (.rested cx) 0)
    end))
;;; What value N is, written out: its operation, type and number, and its inputs.
(defn write! [(cx (mut (st/State opt/Here))) (n i32) (o (mut str/StringBuilder))] (-> void)
  (let [g (.g cx)]
    (str/format! (mut o) "{{}}:{{}}:{{}}" (graph/op g n) (graph/ty g n) (graph/payload g n))
    (when (> (graph/arity g n) 0)
      (push-str! (mut o) "(")
      (for [k (range 0 (graph/arity g n))]
        (when (> k 0) (push-str! (mut o) " "))
        (write! (mut cx) (graph/input g n k) (mut o)))
      (push-str! (mut o) ")"))))
(defn written! [(cx (mut (st/State opt/Here))) (end i32)] (-> String)
  (let [(mut o) (str/StringBuilder::new (malloc-allocator))]
    (write! (mut cx) (graph/input (.g cx) end 1) (mut o))
    (finish! (mut o))))
(defn main [(argc i32) (argv (ptr (ptr i8)))] (-> i64)
  (let [file (str/from-cstr (primitive/load (primitive/index argv 1))) which (number argv 2) shown (> argc 3)
        (mut cx) (st/create (opt/Here) (graph/create (malloc-allocator)) (malloc-allocator))]
{each}
  0))
"""


def derived(paths: list[Path], jobs: int) -> None:
    """Rules without which the rules of the same file come to the same expression, on every example of them. (An
    example has few values around it: what a rule is for may be what other rules see before they are done. And what is known of a value
    is only ever that it is small, not that it is a small number less than zero: compile programs without the rule too.)"""
    paths = paths or sorted((ROOT / "backend").glob("*.rewrite"))
    home = watched_copy("derived", ALL_BUT)
    for path in paths:
        lines = path.read_text().split("\n")
        for r in read(path):
            if r.kind == "rule":
                lines[r.line - 1] = re.sub(r"^rule\s*[\w-]*", f"rule L{r.line:04}", lines[r.line - 1])
        (home / "backend" / path.name).write_text("\n".join(lines))
    (home / "tests/derived.coil").write_text(derived_check(paths))
    ran = subprocess.run(["coil", "build", "derived.coil", "--release", "-o", str(home / "check")], cwd=home / "tests",
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if ran.returncode:
        sys.exit("rules: the check was not built:\n" + ran.stdout[-3000:])
    def one(which: tuple[str, int]) -> tuple[str, str | None]:
        try:
            ran = subprocess.run([home / "check", which[0], str(which[1])], capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            return "", f"{which[0]} rule {which[1]}: takes too long without it"
        if ran.returncode and "rewriting does not end" not in ran.stderr + ran.stdout:
            sys.exit("rules: the check stopped:\n" + (ran.stdout + ran.stderr)[-2000:])
        return ran.stdout if ran.returncode == 0 else "", None if ran.returncode == 0 else f"{which[0]} rule {which[1]}"
    count = {p.stem: int(subprocess.run([home / "check", p.stem, "0"], capture_output=True, text=True, check=True).stdout) for p in paths}
    with ThreadPoolExecutor(jobs) as pool:
        done = list(pool.map(one, [(n, i) for n in count for i in range(1, count[n] + 1)]))
    cases = defaultdict(list)
    for line in "\n".join(said for said, _ in done).split("\n"):
        if line:
            name, at, case, *counts = line.split()
            cases[name, int(at)].append((case, *map(int, counts)))
    of = {(p.stem, r.line): r for p in paths for r in read(p) if r.kind == "rule"}
    never = sorted(k for k, c in cases.items() if not any(seen for _, _, seen in c))
    whole = sorted(k for k, c in cases.items() if k not in never and all(same == seen for _, same, seen in c))
    print(f"{len(cases)} rules; without {len(whole)} of them every example comes to the same; {len(never)} never applied")
    for k in whole:
        print(f"  {of[k]}: {sum(c[2] for c in cases[k])} examples: {of[k].text[:200]}")
    some = [(k, c) for k, all_of in sorted(cases.items()) if k not in whole for c in all_of if len(all_of) > 1 and c[2] and c[1] == c[2]]
    print(f"{len(some)} cases of a list likewise")
    for k, c in some:
        print(f"  {of[k]}: {of[k].words[1]}{c[0][5:]}: {c[2]} examples")
    endless = [e for _, e in done if e]
    print(f"{len(endless)} without which the others go on for ever: {', '.join(endless)}")
    if never:
        print("never applied: " + ", ".join(str(of[k]) for k in never))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["build", "needed", "missing", "twice", "hidden", "shared", "loose", "derived"])
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--client", type=Path, help="stogir-c's sources")
    parser.add_argument("--catalogue", type=Path, help="where the programs are", default=ROOT / "out")
    parser.add_argument("--machine", choices=TARGETS, default="x64")
    parser.add_argument("--level", default="-O2")
    parser.add_argument("--each", type=int, default=4, help="programs to compile without each rule")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) - 4))
    parser.add_argument("--cc", type=Path, help="the compiler to ask")
    parser.add_argument("--types", default="i32,u32,i64,u64,u8,i16")
    parser.add_argument("--show", type=int, default=25, help="how many kinds of difference to show")
    parser.add_argument("--write", action="store_true", help="twice: take the rules that are another over again out of the files")
    parser.add_argument("--match", default="", help="only those with this in an expression's name")
    a = parser.parse_args()
    if a.what == "build":
        if not a.client:
            parser.error("build needs --client")
        build(a.client)
    elif a.what == "twice":
        return bool(twice([f.resolve() for f in a.files], a.show, a.write))
    elif a.what == "hidden":
        return bool(hidden([f.resolve() for f in a.files], a.show))
    elif a.what == "shared":
        shared([f.resolve() for f in a.files], a.show)
    elif a.what == "loose":
        loose([f.resolve() for f in a.files], a.jobs)
    elif a.what == "derived":
        derived([f.resolve() for f in a.files], a.jobs)
    elif a.what == "missing":
        if not a.cc:
            parser.error("missing needs --cc")
        missing(a.cc.resolve(), a.machine, a.level, [], a.show, a.types.split(","), a.match)
    else:
        needed([f.resolve() for f in a.files], a.machine, a.level, a.catalogue.resolve(), a.each, a.jobs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
