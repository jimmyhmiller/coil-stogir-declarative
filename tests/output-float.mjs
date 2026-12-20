// Check 39 arithmetic, ordering, rounding and conversion results per row.
// For ordinary floating operations a quiet NaN may have any payload.
// The min/max family and bitwise negation/abs specify the exact bits.
import {readFileSync} from "node:fs";
import {float,instanceOf} from "./numeric.mjs";
import assert from "node:assert/strict";

const view = new DataView(new ArrayBuffer(8));
const word = x => BigInt.asUintN(64,x);
function encode(x,n) {
    if (n===32) { view.setFloat32(0,x); return BigInt(view.getUint32(0)); }
    view.setFloat64(0,x);
    return view.getBigUint64(0);
}
function decode(x,n) {
    if (n===32) { view.setUint32(0,Number(x)); return view.getFloat32(0); }
    view.setBigUint64(0,x);
    return view.getFloat64(0);
}
function round(x,away) {
    if (!Number.isFinite(x)) return x;
    const t = Math.trunc(x), r = Math.abs(t-x);
    if (r>0.5 || (r===0.5 && (away || t%2))) return t+Math.sign(x);
    return t;
}
function sat(x,n,signed) {
    const top = 1n << BigInt(n-(signed?1:0));
    const bottom = signed ? -top : 0n;
    if (Number.isNaN(x)) return 0n;
    if (x>=Number(top)) return top-1n;
    if (x<=Number(bottom)) return word(bottom);
    return word(BigInt(Math.trunc(x)));
}
function run(e,n) {
    const sign = 1n<<BigInt(n-1);
    const mask = sign-1n;
    const quiet = 1n<<(n===32?22n:51n);
    const inf = sign-2n*quiet;
    const fn = e["float"+n];
    const addr = typeof e.__heap_base.value==="bigint" ? 128n : 128;
    const out = new DataView(e.memory.buffer,128,39*8);
    const edge = [0n,1n,2n,2n*quiet-1n,2n*quiet,inf-1n,inf,inf+1n,inf+quiet+42n,
                  encode(0.5,n)-1n,encode(0.5,n)+1n];
    for (const x of [0.5,1,1.5,2.5,3.125,2**31,2**32,2**63,2**64,2**80]) edge.push(encode(x,n));
    edge.push(...edge.map(x=>x|sign));
    let state = 1020407n;
    const random = () => state = word(state*6364136223846793005n+1442695040888963407n);
    function check(a,b) {
        const x=decode(a,n), y=decode(b,n);
        const int = random();
        const signed = BigInt.asIntN(64,int);
        fn(addr,a,b,int);
        let i = 0;
        function exact(want) {
            const got = out.getBigUint64(8*i++,true);
            if (got!==want) {
                console.error({n,a,b,x,y,int,i,got,want});
                assert.equal(got,want);
            }
        }
        function numeric(want,bits=n) {
            if (Number.isNaN(want)) {
                const val = out.getBigUint64(8*i++,true);
                assert.ok(Number.isNaN(decode(val,bits)) && (val & (1n<<(bits===32?22n:51n)))!==0n,
                          `input=${a},${b} operation=${i} expected quiet NaN, got ${val.toString(16)}`);
            } else exact(encode(want,bits));
        }
        function minmax(min,number) {
            const nx = Number.isNaN(x), ny = Number.isNaN(y);
            if (nx && !(a&quiet)) return a|quiet;
            if (ny && !(b&quiet)) return b|quiet;
            if (nx) return number&&!ny ? b : a;
            if (ny) return number ? a : b;
            return encode(min ? Math.min(x,y) : Math.max(x,y),n);
        }
        numeric(x+y); numeric(x-y); numeric(x*y); numeric(x/y);
        for (const nm of [false,true]) {exact(minmax(true,nm)); exact(minmax(false,nm));}
        exact(a^sign); exact(a&mask); numeric(Math.sqrt(x));
        for (const r of [round(x,false),Math.ceil(x),Math.floor(x),Math.trunc(x),round(x,true)]) numeric(r);
        const u = Number.isNaN(x) || Number.isNaN(y);
        for (const test of [x===y,!u&&x!==y,x<y,x<=y,x>y,x>=y,x!==y,u||x===y,!u,u,
                            u||x<y,u||x<=y,u||x>y,u||x>=y,x<y,x<=y]) exact(BigInt(test));
        for (const bits of [32,64]) {exact(sat(x,bits,true));exact(sat(x,bits,false));}
        exact(float(signed,n)); exact(float(int,n)); numeric(x,96-n);
        assert.equal(i,39);
    }
    for (const a of edge) for (const b of edge) check(a,b);
    for (let i=0; i<4096; ++i) check(random()&(sign|mask),random()&(sign|mask));
    return (edge.length**2+4096)*39;
}
for (const path of process.argv.slice(2)) {
    const instance = await instanceOf(path,readFileSync(path));
    console.log(path, run(instance.exports,32)+run(instance.exports,64), "float results passed");
}
