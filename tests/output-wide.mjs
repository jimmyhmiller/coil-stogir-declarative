// An independent BigInt model of each 128-bit operation and rounding.
import {readFileSync} from "node:fs";
import {float,instanceOf} from "./numeric.mjs";
import assert from "node:assert/strict";

const mask = n => (1n<<BigInt(n))-1n;
const unsigned = n => BigInt.asUintN(128,n);
const signed = n => BigInt.asIntN(128,n);
const low = n => BigInt.asUintN(64,n);
const high = n => unsigned(n)>>64n;

function check(fn, mem, addr, x, y) {
    const a = signed(x), b = signed(y), s = y&127n;
    fn(addr, low(x), high(x), low(y), high(y));
    let offset = 0;
    const read = () => {offset+=8; return mem.getBigUint64(offset-8,true);};
    const words = [
        x+y, x-y, x*y, x&y, x|y, x^y, x<<s, x>>s, a>>s,
        b ? a/b : 0n, y ? x/y : 0n, b ? a%b : a, y ? x%y : x,
        -x, ~x, BigInt.asIntN(43,x), x&mask(43), high(x) ? x : y, x+y,
    ];
    const tests = [x===y,x!==y,a<b,a<=b,a>b,a>=b,x<y,x<=y,x>y,x>=y];
    try {
        for (const z of words) {
            assert.equal(read() | (read()<<64n), unsigned(z));
        }
        for (const t of tests) assert.equal(read(),BigInt(t));
        for (const n of [a,x]) {
            assert.equal(BigInt(mem.getUint32(offset,true)),float(n,32));
            offset+=4;
        }
        for (const n of [a,x]) assert.equal(read(),float(n,64));
    } catch (e) {
        console.error({x,y,offset});
        throw e;
    }
}

for (const path of process.argv.slice(2)) {
    const instance = await instanceOf(path,readFileSync(path));
    const e = instance.exports;
    const addr = typeof e.__heap_base.value === "bigint" ? 128n : 128;
    const mem = new DataView(e.memory.buffer,128,408);
    const edge = [0n,1n,2n,3n,31n,32n,63n,64n,65n,126n,127n,128n,129n];
    for (const k of [23,24,43,52,53,63,64,65,96,126,127,128]) {
        const n = 1n<<BigInt(k);
        for (const d of [-1n,0n,1n]) edge.push(unsigned(n+d),unsigned(-n+d));
    }
    for (const x of edge) for (const y of edge) check(e.wide,mem,addr,x,y);
    let state = 0x22fdc7n;
    const random = () => state = unsigned(state*0x2360ed051fc65da44385df649fccf645n+0x14057b7ef767814fn);
    for (let i=0; i<10000; ++i) {
        const x = random();
        const bits = BigInt(i%128);
        const y = random()>>bits;
        check(e.wide,mem,addr,x,y);
    }
    console.log(path, edge.length**2+10000, "wide arithmetic and conversion rows passed");
}
