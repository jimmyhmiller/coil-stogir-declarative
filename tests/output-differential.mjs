// Compare every byte written by the same numeric CIR on two targets.
// Use finite nonzero operands so platform-dependent NaN payloads cannot
// mask a discrepancy. output-float and output-fma test exceptional inputs.
import {closeSync,mkdtempSync,openSync,readFileSync,rmSync,writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {spawnSync} from "node:child_process";
import assert from "node:assert/strict";

const [, , module, ...executables] = process.argv;
const {instance} = await WebAssembly.instantiate(readFileSync(module));
const e = instance.exports;
const addr = typeof e.__heap_base.value==="bigint" ? 128n : 128;
const buf = Buffer.from(e.memory.buffer,128,640);
const count = 4096, size = 1688;
const input = Buffer.alloc(count*32), expected = Buffer.alloc(count*size);
let state = 0x10907n;
const random = () => state = BigInt.asUintN(64, state*6364136223846793005n+1442695040888963407n);
for (let i=0; i<count; ++i) {
    const part = input.subarray(i*32,i*32+32);
    for (let j=0; j<4; ++j) {
        // Keep f32 and f64 exponents finite. Avoid negative square roots.
        part.writeBigUInt64LE((random()&0x7fefffff7f7fffffn)|0x0010000000800000n,j*8);
    }
    const words = [0,8,16,24].map(k=>part.readBigUInt64LE(k));
    let p = i*size;
    e.wide(addr,...words);
    p+=buf.copy(expected,p,0,408);
    e.float32(addr,...words);
    p+=buf.copy(expected,p,0,312);
    e.float64(addr,...words);
    p+=buf.copy(expected,p,0,312);
    part.copy(buf);
    e.vectors(addr);
    p+=buf.copy(expected,p);
    expected.writeBigInt64LE(e.fma32(...words),p);
    expected.writeBigInt64LE(e.fma64(...words),p+8);
}
function compare(executable,dir) {
    const stdin = openSync(join(dir,"input"),"r"), result = openSync(join(dir,"result"),"w");
    try {
        const {status,error} = spawnSync(executable,[String(count)],{
            stdio:[stdin,result,"inherit"],timeout:30000,
        });
        if (error) throw error;
        assert.equal(status,0);
    } finally {
        closeSync(stdin); closeSync(result);
    }
    const stdout = readFileSync(join(dir,"result"));
    assert.equal(stdout.length,expected.length);
    if (!stdout.equals(expected)) {
        const i = stdout.findIndex((v,i)=>v!==expected[i]);
        const j = Math.floor(i/size);
        console.error({executable,row:j,byte:i%size,input:input.subarray(j*32,j*32+32).toString("hex")});
        assert.equal(stdout[i],expected[i]);
    }
    console.log(executable,"and",module,"matched",expected.length,"numeric output bytes");
}
const dir = mkdtempSync(join(tmpdir(),"stogir-numeric-"));
try {
    writeFileSync(join(dir,"input"),input);
    for (const executable of executables) compare(executable,dir);
} finally {
    rmSync(dir,{recursive:true});
}
