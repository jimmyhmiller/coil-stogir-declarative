import {instanceOf} from "./numeric.mjs";
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";

const [, , oracle, width, ...modules] = process.argv;
const p = width==="32" ? 23n : 52n;
const sign = 1n<<(BigInt(width)-1n);
const inf = sign-(1n<<p);
const nan = n => (n&(sign-1n))>inf && (n&(1n<<(p-1n)))!==0n;
const rows = readFileSync(oracle);
assert.equal(rows.length%32,0);
for (const path of modules) {
    const instance = await instanceOf(path,readFileSync(path));
    const exports = instance.exports;
    const fused = exports["fma"+width] ?? exports.fused;
    for (let k=0; k<rows.length; k+=32) {
        const x = rows.readBigUInt64LE(k), y = rows.readBigUInt64LE(k+8);
        const z = rows.readBigUInt64LE(k+16), want = rows.readBigUInt64LE(k+24);
        const got = BigInt.asUintN(64,fused(x,y,z,p));
        if (got!==want && !(nan(want) && nan(got))) {
            console.error({width,path,x,y,z,got,want});
            throw new Error("incorrect fused result");
        }
    }
    console.log(path, "binary"+width, rows.length/32, "fused results passed");
}
