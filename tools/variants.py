"""Whether the tests of an optimization would notice if it were gone.

    variants.py [NAME...]

Runs tests/optimized on copies of the tree with one optimization taken out of each (all, or those named).
Every one should have failures; one that has none is an optimization no test shows. Exits 1 then.
"""
import subprocess as sp, sys, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
N=Path(__file__).resolve().parent.parent
V={ # name: (file, what is there, what is put instead)
 'whole':('backend/bits.pass','fn whole-shorts() -> Bool {\n','fn whole-shorts() -> Bool {\n  if bits-let-go >= 0 { return false }\n'),
 'either':('backend/selects.pass','c = either-of(x, y, early is TRUE, late is TRUE)','c = none'),
 'ring':('backend/layout.pass','  last.behind = first\n  var best','  var best'),
 'jumps':('backend/layout.pass','x + x / 4','2 * x'),
 'reload':('backend/plans.pipeline','  when reload.wrote-in-loop? {','  when reload.never-wrote? {'),
 'bases':('backend/loops.pass','  bases-moved = 0\n','  bases-moved = 0\n  if bases-moved == 0 { return }\n'),
 'made-near':('backend/schedule.pass','mach.remade-sum?(n) and','n.dead and mach.remade-sum?(n) and'),
 'chosen':('targets/a64/room.pass','  if u is COND { return k > 0','  if u is COND { return k > 9'),
 'one-of-each':('backend/schedule.pass','  if cfg.on?(8) and not debugging { one-of-each() }','  if false { one-of-each() }'),
 'other':('backend/speed.rewrite','ZEXT(EQ(x, CONST 0)) when','ZEXT(EQ(x, CONST 0)) when width(x) == 99 and'),
 'hi':('targets/a64/a64.lower','u12((-k & 4294967295) >> 12)','k == 1 and u12((-k & 4294967295) >> 12)'),
 'calls-itself':('adapter/machine.coil','again (and listed (goes-round? m g own cold))','again (and listed (and false (goes-round? m g own cold)))'),
 'fused':('targets/a64/a64.lower','rule ADD(once MUL(a, b), CONST k as c) when width >= 32','rule ADD(once MUL(a, b), CONST k as c) when k == 3 and width >= 32'),
 'fused-made':('targets/a64/room.pass','if u is ADD and u.in(1 - k) is MUL','if k > 9 and u is ADD and u.in(1 - k) is MUL'),
 'ended':('backend/alloc.pass','  end-unwanted()\n  used','  used'),
 'twins':('backend/twins.pass','  if debugging { return }\n  taken-same','  if debugging or twins == 0 { return }\n  taken-same'),
 'nought':('targets/a64/a64.lower','part flags FLT(CONST k, b) when k == 0','part flags FLT(CONST k, b) when k == 3'),
 'neg-neg':('backend/simplify.rewrite','rule neg-neg  : FNEG(FNEG(x)) => x\n',''),
 'round':('backend/layout.pass','  if not cfg.tells-done?(b) and goes-round?','  if false and goes-round?'),
 'done-over':('backend/layout.pass','  if not cfg.tells-done?(b) and goes-round?','  if goes-round?'),
 'sums':('backend/forward.pass','same-sum?(x, y, 4)','same-sum?(x, y, 1)'),
 'reserved':('backend/forward.pass','fn reserved?(x: Node) -> Bool = x is RESERVE','fn reserved?(x: Node) -> Bool = x is SLOT and x is RESERVE'),
 'only-way':('backend/forward.pass','or only-way?(x)) and unrelated?(b, x)) or (y != none and (kept-nowhere?(y) or only-way?(y))',') and unrelated?(b, x)) or (y != none and (kept-nowhere?(y))'),
 'sizes':('backend/steps.pass','    if not (n.in(i) is CONST) and counted?','    if n.in(i) is CONST and counted?'),
 'abreast':('backend/rounds.pass','(vectors.adds-in-turn?(h) and','(vectors.made?(h.head) and'),
 'differences':('backend/tested.pass','if b.last is IF { test(b.last) }','if b.last is LOOP { test(b.last) }'),
 'in-two':('backend/arrivals.pass','isa.ANDS-NOT == 0 or not chooses?','isa.ANDS-NOT == 1 or not chooses?'),
 'few-rounds':('backend/layout.pass','if again > 0 {','if again < 0 {'),
 'halves-of-bits':('backend/speed.rewrite','rule half-bits [Bits in AND, OR, XOR] : Bits(SEXT(x) as a, SEXT(y) as b)\n     when width == 64','rule half-bits [Bits in AND, OR, XOR] : Bits(SEXT(x) as a, SEXT(y) as b)\n     when width == 63'),
 'read-whole':('backend/mach.pass','if not (i is LOAD) or i.float or not cfg.on?(43)','if not (i is LOAD) or i.float or cfg.on?(43)'),
 'read-on':('backend/schedule.pass','if not cfg.on?(18) or n.float or n.uses < 2','if cfg.on?(18) or n.float or n.uses < 2'),
 'bits-beside':('targets/a64/a64.lower','part flags NE(once AND(x, once SHL(y, CONST s)), CONST z) when z == 0','part flags NE(once AND(x, once SHL(y, CONST s)), CONST z) when z == 1'),
 'less-a-word':('targets/a64/a64.lower','rule SUB(x, SEXT(y)) when width == 64','rule SUB(x, SEXT(y)) when width == 63'),
 'far-apart':('backend/select.pass','if value.bits == 32 then 8 else 4','if value.bits == 32 then 4 else 4'),
 'by-counter':('backend/twins.pass','and size != 8 { return }','or size != 3 { return }'),
 'done':('backend/cfg.pass','    if b == done-at { return done-way }\n',''),
 'null':('backend/never.pass','  if not nothing-at-zero { return }','  if not nothing-at-zero or decided == 0 { return }'),
 'one-of-others':('backend/forward.pass','  if not (x is BLOCK-PARAM or x is COND) { return false }\n  let low','  if looks > -9 { return false }\n  let low'),
 'steps-met':('backend/arms.pass','      return arms-alike.len >= 2 and','      return arms-alike.len >= 99 and'),
 'own-depth':('backend/choices.pass','      var before = 0\n','      var before = 9\n'),
}
def go(k):
    f,a,b=V[k]; d=Path(where)/k
    sp.run(['rsync','-a','--delete','--exclude=/out','--exclude=.git',str(N)+'/',str(d)+'/'],check=True)
    if k=='reload': (d/'backend/reload.pass').open('a').write('\nfn never-wrote?() -> Bool = false\n')
    s=(d/f).read_text(); assert s.count(a)==1,(k,s.count(a)); (d/f).write_text(s.replace(a,b))
    e=d/'t.bin'; e.unlink(missing_ok=True)
    r=sp.run(['coil','build','optimized.coil','--release','-O1','-o',str(e)],cwd=d/'tests',capture_output=True,text=True)
    if not e.exists(): return k,'NOT BUILT '+(r.stdout+r.stderr)[-300:]
    try: o=sp.run([str(e)],capture_output=True,text=True,timeout=50)
    except sp.TimeoutExpired: return k,'did not end'
    return k,(o.stdout+o.stderr).strip()[-420:]
unseen=[]
with tempfile.TemporaryDirectory() as where, ThreadPoolExecutor(3) as ex:
    names=sys.argv[1:] or list(V)
    for k,o in ex.map(go,names):
        print('==',k,'\n'+o,flush=True)
        if o.endswith(' 0 failures') or o.startswith('NOT BUILT'): unseen.append(k)
if unseen: sys.exit('no test shows: '+', '.join(unseen))
