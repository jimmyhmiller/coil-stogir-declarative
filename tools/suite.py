"""Programs to time: what each is made of, how it is run, and what a run costs.

They are the C benchmarks of llvm-test-suite, and some applications: SQLite, Lua, QuickJS, zlib,
bzip2 and CoreMark.

A program is its name, its directory, its sources, the flags they need, its arguments and its input.
The suite's CMake files are read, not run: only what they set, append and include, under the
conditions that hold on this machine.
"""
import bz2
import collections
import ctypes
import os
import random
import re
import shutil
import subprocess
import sys
import time

CALL = re.compile(r'(\w+)\s*\(((?:[^()"]|"[^"]*"|\([^()]*\))*)\)', re.S)
HERE = {"ARCH": "AArch64", "TARGET_OS": "Darwin"} if sys.platform == "darwin" else {"ARCH": "x86", "TARGET_OS": "Linux"}

# `keep` is a pattern for the lines of its output that do not say how long it took; none keeps all.
Program = collections.namedtuple("Program", "name dir sources flags args input keep", defaults=(None,))
Run = collections.namedtuple("Run", "cycles instructions status output")


def words(text):
    """Quotes around a whole word are CMake's; those inside one, as in -DNAME="x", are the program's."""
    return [a or b for a, b in re.findall(r'"([^"]*)"|((?:[^\s"]|"[^"]*")+)', text)]


def holds(test):
    for word, both in (("OR", any), ("AND", all)):
        if word in test:
            at = test.index(word)
            return both(holds(part) for part in (test[:at], test[at + 1:]))
    if test and test[0] == "NOT":
        return not holds(test[1:])
    if "STREQUAL" in test or "MATCHES" in test:
        return HERE.get(test[0].strip("${}"), "") == test[2]
    return False


def settings(path, root, known):
    """`known` with what the CMake file at `path` sets."""
    known = {k: list(v) for k, v in known.items()}
    if not path.exists():
        return known

    def filled(text):
        text = text.replace("${CMAKE_CURRENT_SOURCE_DIR}", str(path.parent)).replace("${CMAKE_SOURCE_DIR}", str(root))
        return re.sub(r"\$\{(\w+)\}", lambda m: " ".join(known.get(m[1], [])), text)

    ways = []           # of each `if` we are in: whether this way is taken, and whether one was
    for call in CALL.finditer(re.sub(r"#.*", "", path.read_text(errors="replace"))):
        name, given = call[1].lower(), words(call[2])
        outside = all(taken for taken, _ in (ways if name == "if" else ways[:-1]))
        if name == "if":
            yes = holds(given)
            ways.append((outside and yes, yes))
        elif name == "elseif":
            yes = holds(given) and not ways[-1][1]
            ways[-1] = (outside and yes, yes or ways[-1][1])
        elif name == "else":
            ways[-1] = (outside and not ways[-1][1], True)
        elif name == "endif":
            ways.pop()
        elif ways and not ways[-1][0]:
            continue
        elif name == "set" and given:
            known[given[0]] = " ".join(map(filled, given[1:])).split()
        elif name == "list" and given[0] == "APPEND":
            known[given[1]] = known.get(given[1], []) + " ".join(map(filled, given[2:])).split()
        elif name == "add_definitions":
            known["CFLAGS"] = known.get("CFLAGS", []) + [filled(x) for x in given]
        elif name == "include_directories":
            known["CFLAGS"] = known.get("CFLAGS", []) + ["-I" + filled(x) for x in given if x not in ("BEFORE", "SYSTEM")]
        elif name == "llvm_multisource" and given:
            known["multisource"] = [filled(x) for x in given[1:]]
        elif name == "set_property" and "C_STANDARD" in given:
            targets = given[given.index("TARGET") + 1:given.index("PROPERTY")]
            known["standard"] = [given[given.index("C_STANDARD") + 1], *targets]
    return known


def flags(known):
    asked = known.get("CFLAGS", []) + known.get("CPPFLAGS", [])
    out = ["-std=gnu" + x for x in known.get("standard", [])[:1]]
    at = 0
    while at < len(asked):
        x = asked[at]
        if x in ("-I", "-D", "-include"):
            out += asked[at:at + 2]
            at += 1
        elif x[:2] in ("-D", "-I", "-U", "-W") or x.startswith("-std") or x in ("-fcommon", "-ffp-contract=off", "-pthread"):
            out.append(x)
        at += 1
    return [x for x in out if x != "-DPOLYBENCH_DUMP_ARRAYS"]


def program(name, where, sources, known):
    args = list(known.get("RUN_OPTIONS", []))
    given = None
    if "<" in args:
        at = args.index("<")
        given = args[at + 1]
        del args[at:at + 2]
    if ">" in args:
        del args[args.index(">"):]
    return Program(name, where, [str(where / s) for s in sources], flags(known) + [f"-I{where}"], args, given)


def programs(root):
    """Every C program under `root`, the `src` directory of the suite."""
    found = []

    def walk(where, known):
        known = settings(where / "CMakeLists.txt", root, {k: v for k, v in known.items() if k not in ("Source", "multisource", "standard")})
        names = sorted(os.listdir(where))
        mine = [n for n in names if n.endswith(".c")]
        name = str(where.relative_to(root)).replace("SingleSource/Benchmarks/", "").replace("MultiSource/Benchmarks/", "")
        if mine and "SingleSource" in where.parts:
            for n in mine:
                # Each source is a program there, and a target of its own.
                own = {n[:-2], f"{where.name}-{n[:-2]}"} & set(known.get("standard", [])[1:])
                found.append(program(f"{name}/{n[:-2]}", where, [n], known if own else {**known, "standard": []}))
        elif mine and not any(n.endswith((".cpp", ".cc", ".C")) for n in names):
            listed = [x for x in known.get("multisource") or known.get("Source") or [] if x.endswith(".c")]
            found.append(program(name, where, listed or mine, known))
        for n in names:
            if (where / n).is_dir():
                walk(where / n, known)

    for kind in ("SingleSource", "MultiSource"):
        walk(root / kind / "Benchmarks", {})
    return found


def applications(root, drivers, work):
    """The applications whose sources are under `root`. `drivers` is benchmarks/programs of stogir-c,
    `work` where to put what is made to run them."""
    def files(where, stems):
        return [str(where / f"{s}.c") for s in stems.split()]

    lua = root / "lua/src"
    found = [Program("app/lua", lua, sorted(str(p) for p in lua.glob("*.c") if p.name != "luac.c"),
                     ["-DLUA_USE_POSIX", f"-I{lua}"], [str(drivers / "work.lua")], None)]

    js = root / "quickjs"
    named = ["-D_GNU_SOURCE", f'-DCONFIG_VERSION="{(js / "VERSION").read_text().strip()}"', f"-I{js}"]
    library = files(js, "quickjs dtoa libregexp libunicode cutils quickjs-libc")
    subprocess.run(["cc", "-O1", "-w", *named, js / "qjsc.c", *library, "-lm", "-o", work / "qjsc"], check=True)
    subprocess.run([work / "qjsc", "-s", "-c", "-o", work / "repl.c", "-m", "repl.js"], cwd=js, check=True)
    found.append(Program("app/quickjs", js, [*library, str(js / "qjs.c"), str(work / "repl.c")], named,
                         [str(drivers / "work.js")], None))

    sql = root / "sqlite"
    found.append(Program("app/sqlite", sql, files(sql, "sqlite3 speedtest1"),
                         ["-DSQLITE_THREADSAFE=0", "-DSQLITE_OMIT_LOAD_EXTENSION", f"-I{sql}"],
                         ["--size", "100", "--memdb", "--verify"], None, rb"^Verification Hash:.*$"))

    zip2 = root / "bzip2"
    words = b"the quick brown fox jumps over lazy dog and runs away from a big cat while it sleeps 42 lorem ipsum".split()
    pick = random.Random(508137)
    text = b"".join(b" ".join(pick.choices(words, k=12)) + b"\n" for _ in range(240000))
    (work / "corpus.txt").write_bytes(text)
    (work / "corpus.txt.bz2").write_bytes(bz2.compress(text))
    for name, args in (("compress", ["-9", "-c", "corpus.txt"]), ("decompress", ["-d", "-c", "corpus.txt.bz2"])):
        found.append(Program(f"app/bzip2-{name}", zip2, files(zip2, "bzip2 blocksort huffman crctable randtable compress decompress bzlib"),
                             ["-D_FILE_OFFSET_BITS=64", f"-I{zip2}"], [*args[:-1], str(work / args[-1])], None))

    z = root / "zlib"
    found.append(Program("app/zlib", z, files(z, "adler32 compress crc32 deflate inflate inftrees inffast trees zutil uncompr")
                         + [str(drivers / "zbench.c")], [f"-I{z}"], [], None))

    mark = root / "coremark"
    found.append(Program("app/coremark", mark, files(mark, "core_list_join core_main core_matrix core_state core_util posix/core_portme"),
                         [f"-I{mark}", f"-I{mark / 'posix'}", "-DPERFORMANCE_RUN=1", '-DFLAGS_STR=""'], ["0", "0", "0x66", "20000"], None,
                         rb"^.*crc.*$"))
    return found


# ---------------------------------------------------------------- running

class Usage(ctypes.Structure):          # rusage_info_v6 of macOS
    _fields_ = [("uuid", ctypes.c_uint8 * 16), ("before", ctypes.c_uint64 * 29), ("instructions", ctypes.c_uint64),
                ("cycles", ctypes.c_uint64), ("after", ctypes.c_uint64 * 32)]


LIBC = ctypes.CDLL(None, use_errno=True)


def run(program, exe, scratch, seconds=60):
    """One run of `exe`; None if it takes longer than `seconds`, or its input is not there.

    For about a second after a file is new, writing it costs the program that does a good deal more (for
    the 26 MB of adpcm, a quarter of all its instructions), and what is run first in a folder of its own
    would seem slower than what has been there before. So the first run in a folder does not count."""
    if not (scratch / "output").exists():
        if once(program, exe, scratch, seconds) is None:
            return None
        if (scratch / "output").stat().st_size > 1 << 20:
            time.sleep(1.5)
    return once(program, exe, scratch, seconds)


def once(program, exe, scratch, seconds):
    """One run of `exe`; None if it takes longer than `seconds`, or its input is not there."""
    scratch.mkdir(parents=True, exist_ok=True)
    where = scratch / "files"
    if not where.exists():
        shutil.copytree(program.dir, where, ignore=shutil.ignore_patterns("*.c", "*.h"))
    given = subprocess.DEVNULL
    if program.input:
        places = [where / program.input, program.dir.parent / "data" / program.input, program.dir / "data" / program.input]
        there = next((p for p in places if p.exists()), None)
        if there is None:
            return None
        given = open(there, "rb")
    output = scratch / "output"
    try:
        if sys.platform == "linux":
            counted = counted_by_perf(program, exe, given, output, scratch / "counts", where, seconds)
            if counted is None:
                return None
            cycles, instructions, status = counted
            return Run(cycles, instructions, status, said_by(program, output))
        with open(output, "wb") as out:
            p = subprocess.Popen([exe, *program.args], stdin=given, stdout=out, stderr=subprocess.DEVNULL, cwd=where)
            info = (ctypes.c_uint8 * 256)()
            end = time.time() + seconds
            while True:
                # P_PID, and WEXITED | WNOWAIT | WNOHANG: once it ends it stays, to be asked what it cost
                ctypes.memset(info, 0, 256)
                if LIBC.waitid(1, p.pid, info, 4 | 0x20 | 1) == 0 and any(info[:32]):
                    break
                if time.time() > end:
                    p.kill()
                    p.wait()
                    return None
                time.sleep(0.002)
            usage = Usage()
            failed = LIBC.proc_pid_rusage(p.pid, 6, ctypes.byref(usage))
            status = p.wait()
    finally:
        if program.input:
            given.close()
    if failed:
        raise OSError(ctypes.get_errno(), "proc_pid_rusage")
    return Run(usage.cycles, usage.instructions, status, said_by(program, output))


def counted_by_perf(program, exe, given, output, counts, where, seconds):
    """The cycles and instructions of a run on Linux, those of the program and not of the system, and how it
    ended; None if it takes longer than `seconds`."""
    with open(output, "wb") as out:
        try:
            status = subprocess.run(["perf", "stat", "-x", ",", "-e", "cycles:u,instructions:u", "-o", counts, "--", exe, *program.args],
                                    stdin=given, stdout=out, stderr=subprocess.DEVNULL, cwd=where, timeout=seconds).returncode
        except subprocess.TimeoutExpired:
            return None
    found = {name: int(line[0]) for line in (l.split(",") for l in counts.read_text().splitlines())
             for name in ("cycles", "instructions") if len(line) > 2 and line[2].startswith(name) and line[0].isdigit()}
    if len(found) != 2:
        raise OSError(f"perf counted nothing: {counts.read_text()}")
    return found["cycles"], found["instructions"], status


def said_by(program, output):
    said = output.read_bytes()
    if program.keep:
        said = b"\n".join(re.findall(program.keep, said, re.M))
        if not said:
            raise ValueError(f"{program.name} did not say {program.keep!r}")
    return said
