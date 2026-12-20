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
