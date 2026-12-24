import {instanceOf} from "./numeric.mjs";
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";

const lanes = (x,w) => Array.from({length:128/w},(_,i) => BigInt.asUintN(w,x>>BigInt(i*w)));
function pack(xs,w) {
    return xs.reduceRight((v,lane)=>(v<<BigInt(w)) | BigInt.asUintN(w,lane),0n);
}
const low = n => BigInt.asUintN(64,n);
let state = 0x118844n;
const random = () => state = BigInt.asUintN(128,state*0x2360ed051fc65da44385df649fccf645n+0x14057b7ef767814fn);
function check(e,x,y) {
    const mem = new DataView(e.memory.buffer,128,640);
    let offset = 0;
    const put = n => {mem.setBigUint64(offset,n,true); offset+=8;};
    put(low(x)); put(x>>64n); put(low(y)); put(y>>64n);
    e.vectors(typeof e.__heap_base.value==="bigint" ? 128n : 128);
    function exact(n) {
        const got = mem.getBigUint64(offset,true);
        offset+=8;
        assert.equal(got,low(n),"word at "+(offset-8));
    }
    function vec(n) { exact(n); exact(n>>64n); }
    function binary(w,op) {
        const right = lanes(y,w);
        vec(pack(lanes(x,w).map((a,i)=>op(a,right[i])),w));
    }
    for (const op of [(a,b)=>a+b,(a,b)=>a-b]) for (const w of [8,16,32,64]) binary(w,op);
    for (const w of [16,32]) binary(w,(a,b)=>a*b);
    for (const w of [8,16,32]) binary(w,(a,b)=>a===b ? -1n : 0n);
    for (const w of [8,16,32]) binary(w,(a,b)=>BigInt.asIntN(w,a)>BigInt.asIntN(w,b) ? -1n : 0n);
    vec(x&y); vec(x|y); vec(x^y); vec((~x)&y);
    for (let start=0; start<16; start+=8) {
        let sum=0;
        for (let i=start; i<start+8; ++i) sum+=Math.abs(mem.getUint8(i)-mem.getUint8(i+16));
        exact(BigInt(sum));
    }
    for (const w of [32,64]) {
        const read = off => w===32 ? mem.getFloat32(off,true) : mem.getFloat64(off,true);
        const rounded = w===32 ? Math.fround : Number;
        for (const op of [(a,b)=>a+b,(a,b)=>a-b,(a,b)=>a*b,(a,b)=>a/b]) {
            for (let i=0; i<16; i+=w/8) {
                assert.equal(read(offset+i),rounded(op(read(i),read(i+16))));
            }
            offset+=16;
        }
    }
    binary(32,a=>a<<11n); binary(32,a=>a>>11n);
    vec(pack([x,x,x,x],32)); vec(pack([x,x],64)); vec(pack([x,y],64)); vec(y);
    exact(x); exact(x>>64n); exact(x);
    exact(pack(lanes(x,8).map(v=>v>>7n),1));
    vec(pack(Array.from({length:16},(_,i)=>(x>>BigInt(i))&1n ? 255n : 0n),8));
    assert.equal(offset,640);
}
for (const path of process.argv.slice(2)) {
    const instance = await instanceOf(path,readFileSync(path));
    const e = instance.exports;
    for (const x of [0n,(1n<<128n)-1n,0x80000000800000008000000080000000n]) {
        check(e,x,0n); check(e,x,x);
    }
    for (let i=0; i<2048; ++i) check(e,random(),random());
    console.log(path, "2054 SIMD rows passed");
}
