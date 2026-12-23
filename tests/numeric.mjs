// Exact integer to IEEE conversion with a single nearest-even rounding.
export function float(x, width) {
    if (!x) return 0n;
    const sign = x < 0n ? 1n<<BigInt(width-1) : 0n;
    if (sign) x = -x;
    const p = width === 64 ? 52n : 23n;
    const bias = width === 64 ? 1023n : 127n;
    const e = BigInt(x.toString(2).length-1);
    let q = x>>(e-p);
    if (e>p) {
        const half = 1n<<(e-p-1n);
        const r = x-(q<<(e-p));
        if (r>half || (r===half && (q&1n))) ++q;
    }
    return sign | (((e+bias-1n)<<p)+q);
}

// The optional LLVM objects call the target libm. Compute a*b+c as an
// exact integer times a power of two. Round once to the destination
// precision, including when the answer lies in the subnormal range.
const storage = new DataView(new ArrayBuffer(8));
function unpack(x) {
    storage.setFloat64(0, x);
    const bits = storage.getBigUint64(0);
    const exponent = Number((bits >> 52n) & 2047n);
    const leading = 1n << 52n;
    const value = (bits & (leading - 1n)) + (exponent ? leading : 0n);
    return [x < 0 ? -value : value, (exponent || 1) - 1075];
}

function fused(a, b, c, precision, minimum) {
    if (Number.isNaN(a) || Number.isNaN(b) || Number.isNaN(c)) return NaN;
    if (!Number.isFinite(a) || !Number.isFinite(b) || !a || !b) return a*b+c;
    if (!Number.isFinite(c)) return c;
    const [x, i] = unpack(a), [y, j] = unpack(b), [z, k] = unpack(c);
    const e = Math.min(i+j, k);
    const sum = ((x*y) << BigInt(i+j-e)) + (z << BigInt(k-e));
    if (!sum) return 0;
    const n = sum < 0n ? -sum : sum;
    const shift = Math.max(0, minimum-e, n.toString(2).length - precision);
    let q = n >> BigInt(shift);
    if (shift) {
        const r = n - (q << BigInt(shift));
        const half = 1n << BigInt(shift-1);
        if (r > half || (r === half && (q & 1n))) q++;
    }
    const result = Number(q) * 2 ** (e+shift);
    return sum < 0n ? -result : result;
}

function away(x) {
    if (Number.isNaN(x)) return NaN;
    const t = Math.trunc(x);
    return Math.abs(x-t) >= 0.5 ? t+Math.sign(x) : t;
}

export const libm = {
    fma: (a,b,c) => fused(a,b,c,53,-1074),
    fmaf: (a,b,c) => Math.fround(fused(a,b,c,24,-149)),
    round: away, roundf: away,
};

export async function instanceOf(path, bytes) {
    const m = await WebAssembly.compile(bytes);
    const imports = WebAssembly.Module.imports(m);
    if (imports.length && !path.endsWith("-llvm.wasm")) {
        throw new Error(path + " must be self-contained, found " + JSON.stringify(imports));
    }
    return WebAssembly.instantiate(m, {env: libm});
}
