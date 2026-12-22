#!/bin/sh
# Tests the explorer, with what compilers.sh built: records a program in each language, checks
# that tracing leaves the object code as it was, asks every command of each trace, and on a Mac
# draws every view. It ends with 1 if anything is wrong.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
# Without a Mac there is no window, and so there are no pictures to draw.
case $(uname) in Darwin) e=$here/out/explorer; window=1 ;; *) e=$here/out/explorer-ask; window= ;; esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
wrong() { echo "explorer: $*" >&2; exit 1; }

(cd "$here/explorer/trace" && coil test)

cat > "$work/a.c" <<'C'
static int scale(int x, int k) { return x * k + 3; }
int total(const int *xs, int n) { int t = 0; for (int i = 0; i < n; i++) t += scale(xs[i], 12); return t; }
int bit(int c) { if (c & 32) return total(&c, 1); return 0; }
int classify(int c) { switch (c) { case 1: return 7; case 5: return 9; case 9: return total(&c, 1); default: return c & 3; } }
C
cat > "$work/b.coil" <<'C'
(module b)
(defn sum [(xs (ptr i64)) (n i64)] (-> i64)
  (let [(mut t) 0] (for [i (range 0 n)] (set! t (+ t (load (index xs i))))) t))
(defn main [] (-> i64)
  (let [(mut a) (: [1 2 3 4] (array i64 4))] (sum (cast (ptr i64) (mut a)) 4)))
C
# A sum that no formula gives, so that its loop stays.
cat > "$work/c.cir" <<'C'
fn @sum(%n: i64) -> i64 {
entry:
    br loop(1, 0)

loop(%i: i64, %total: i64):
    %more = icmp %i, %n [predicate=sle]
    condbr %more, body, exit

body:
    %next = add %i, 1
    %mixed = xor %i, 5
    %sum = add %total, %mixed
    br loop(%next, %sum)

exit:
    ret %total
}
C

cc=$here/out/c/out/bin/stogir-cc
"$cc" -O2 -c "$work/a.c" -o "$work/plain.o"
DECLARATIVE_TRACE="$work/x" "$cc" -O2 -c "$work/a.c" -o "$work/traced.o"
cmp "$work/plain.o" "$work/traced.o" || wrong "the object code is another when it is traced"
# A tail call has a place to return to, which is nothing to say of it once it is inlined: a copy
# of known size is still made in place.
cat > "$work/tail.c" <<'C'
#include <string.h>
struct P { unsigned s[33]; } a, b;
void save(void) { memcpy(&a, &b, sizeof b); }
int other(int op) { if (op == 3) save(); return op + 1; }
C
"$cc" -O2 -c "$work/tail.c" -o "$work/plain.o"
DECLARATIVE_TRACE="$work/y" "$cc" -O2 -c "$work/tail.c" -o "$work/traced.o"
cmp "$work/plain.o" "$work/traced.o" || wrong "an inlined tail call is another when it is traced"

cp "$work/c.cir" "$work/x64.cir"

# One program: record it, ask everything, draw everything.
try() {
  f=$1; t=$work/$f.trace; shift
  case $f in *.cir) line=only:1,click:500:300 ;; *) line=line:2 ;; esac
  "$e" record "$work/$f" -o "$t" "$@"
  python3 - "$e" "$t" <<'PY'
import json, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
e, t = sys.argv[1:]
def ask(*a):
    r = subprocess.run([e, *a, "--json"], capture_output=True, text=True, timeout=60)
    if r.returncode: sys.exit(f"explorer {' '.join(a)}: {r.stderr or r.returncode}")
    return json.loads(r.stdout)
s = ask("summary", t)
text = open(t).read()
if not s["functions"]: sys.exit("no functions")
for w in (["rules", t], ["rules", t, "--unused"], ["passes", t], ["calls", t], ["file", t, "simplify.rewrite"]): ask(*w)
for f in s["functions"][:4]:
    name = f["function"]
    if not 0 < float(f["ms"]) < 60000: sys.exit(f"{name} took {f['ms']} ms")
    if f.get("code bytes") and '"e":"assembly","of":%s,"function":' % json.dumps(name) not in text: sys.exit(f"{name} was not taken apart")
    for w in ("source", "input", "code", "calls", "passes", "rules"): ask(w, t, name)
    # A branch goes to an instruction of the function.
    code = ask("code", t, name)["instructions"]
    places = {int(i["at"]) for i in code}
    for i in code:
        to = re.fullmatch(r"(?:b|b\.\w+|cbn?z|tbn?z|j\w+)\s(?:.*[ ,])?(0x[0-9a-f]+)", i["instruction"])
        if to and int(to[1], 16) not in places: sys.exit(f"{name}: {i['instruction']} goes nowhere")
        if re.match("tbn?z", i["instruction"]) and i["instruction"].count(",") != 2: sys.exit(f"{name}: {i['instruction']} is not whole")
    # What is found at the end is what the last graph has, and the code has no data taken for code.
    last = ask("graph", t, name)
    branches = sum(n["operation"] == "IF" for n in last["nodes"])
    if f.get("code bytes"):
        found = [x for x in ask("find", t, "IF", name, "--top", "0")["found"] if x["function"] == name]
        if len(found) != branches: sys.exit(f"{name}: {branches} branches in the graph and {len(found)} found")
    same = ask("compare", t, t, name)
    if same["the same code"] is not True or same["rules"] or same["calls"] or same["instructions"]: sys.exit(f"{name} is not the same as itself: {same}")
    lines = ask("source", t, name)["lines"]
    if not t.endswith(".cir.trace") and not any(int(l["instructions"]) for l in lines) and f.get("code bytes"): sys.exit(f"{name}: no instruction is from any line")
    for l in lines[:6]:
        of = ask("line", t, name, f"{l['file']}:{l['line']}")["instructions"]
        if len(of) < int(l["instructions"]): sys.exit(f"{name}: line {l['line']} has {l['instructions']} instructions in source and {len(of)} in line")
    ask("steps", t, name, "--all")
    # Those that did nothing leave the graph of the one before.
    steps = [r["step"] for r in ask("steps", t, name)["steps"]]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda i: (ask("step", t, name, str(i)), ask("graph", t, name, str(i)), ask("node", t, name, "2", str(i))), steps))
print(f"  every command answers for {len(s['functions'])} functions")
PY
  [ -n "$window" ] || return 0
  for v in key:v only:0 only:1 only:3 only:4 only:5 only:6 view:1,view:4,at:400:300,drag:240:300 ${line},key:d step:0,click:500:300 key:s,key:c,node:2; do
    "$e" shot "$t" "$work/$f.png" --light --script "$v" || wrong "$f: no picture of $v"
    [ -s "$work/$f.png" ] || wrong "$f: an empty picture of $v"
  done
}
try a.c & one=$!
try b.coil & two=$!
try c.cir & three=$!
try x64.cir -- --target x86_64-unknown-linux-gnu & four=$!
bad=0
for p in $one $two $three $four; do wait $p || bad=1; done
[ $bad = 0 ] || wrong "FAIL"

# What is known of one program: the product in `scale` is made in `total`, by the call in line 2.
"$e" line "$work/a.c.trace" total 1 --json | python3 -c '
import json, sys
of = json.load(sys.stdin)["instructions"]
if not any("mul" in i["instruction"] or "madd" in i["instruction"] or "mla" in i["instruction"] for i in of): sys.exit("no product is from line 1")
if not any(i["inlined at"] == "a.c:2" for i in of): sys.exit("nothing of line 1 says it was inlined at line 2")
' || wrong "lines and instructions are not tied"
# So is each product by itself, those of the loop that does several rounds at once too.
"$e" code "$work/a.c.trace" total --json | python3 -c '
import json, sys
products = [i for i in json.load(sys.stdin)["instructions"] if "mul" in i["instruction"]]
if not products: sys.exit("total has no product by itself")
for i in products:
    if i["line"] != "a.c:1": sys.exit("%s is said to be from %s" % (i["instruction"], i["line"] or "no line"))
' || wrong "a product is from another line"

# Two traces that are not of the same program: what is other is said, and only that.
sed 's/, 12)/, 13)/; s/return 9/return total(\&c, 1) + 9/' "$work/a.c" > "$work/a2.c"
"$e" record "$work/a2.c" -o "$work/a2.trace"
"$e" compare "$work/a.c.trace" "$work/a2.trace" --json > "$work/all.json"
"$e" compare "$work/a.c.trace" "$work/a2.trace" classify --json > "$work/one.json"
"$e" compare "$work/a.c.trace" "$work/a.c.trace" --json > "$work/same.json"
"$e" find "$work/c.cir.trace" 'ADD(_, CONST)' --json > "$work/anywhere.json"
"$e" find "$work/c.cir.trace" 'ADD(_, CONST)' --in-loop --json > "$work/found.json"
"$e" code "$work/x64.cir.trace" sum --json > "$work/x64.json"
python3 - "$work" <<'PY' || wrong "compare or find is wrong"
import json, sys
whole, one, same, anywhere, found, x64 = (json.load(open(f"{sys.argv[1]}/{n}.json")) for n in ("all", "one", "same", "anywhere", "found", "x64"))
def need(what, why):
    if not what: sys.exit(why)
need({"total", "classify"} <= {f["function"] for f in whole["functions with other code"]}, f"compare misses a function: {whole}")
need(one["the same code"] is False and "they part at step" in one, f"compare does not say where classify parts: {one}")
need(not same["functions with other code"] and not same["rules"] and not same["calls"], "a trace is not the same as itself")
inside = [x["node"] for x in anywhere["found"] if int(x["loops around it"]) > 0]
need(0 < len(inside) < len(anywhere["found"]) and [x["node"] for x in found["found"]] == inside, f"find --in-loop: {found} of {anywhere}")
# The constants are behind the code on x86-64, and are not taken for instructions.
data = [i["instruction"].startswith(".long") for i in x64["instructions"]]
need(True in data and all(data[data.index(True):]), f"the constants of sum are taken for instructions: {x64}")
PY
for p in 'NO-SUCH(_)' 'ADD(_, ' '_' 'ADD(_)x'; do
  if "$e" find "$work/c.cir.trace" "$p" > /dev/null 2>&1; then wrong "find takes the pattern $p"; fi
done
echo "explorer: PASS"
