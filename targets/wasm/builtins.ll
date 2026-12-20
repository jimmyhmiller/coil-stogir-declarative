define weak hidden i128 @__multi3(i128 %a, i128 %b) noinline optnone {
  %alo = trunc i128 %a to i64
  %ash = lshr i128 %a, 64
  %ahi = trunc i128 %ash to i64
  %blo = trunc i128 %b to i64
  %bsh = lshr i128 %b, 64
  %bhi = trunc i128 %bsh to i64
  %ll = call { i64, i64 } @stogir.wasm.umul64(i64 %alo, i64 %blo)
  %lo = extractvalue { i64, i64 } %ll, 0
  %llh = extractvalue { i64, i64 } %ll, 1
  %c1 = mul i64 %alo, %bhi
  %c2 = mul i64 %ahi, %blo
  %h1 = add i64 %llh, %c1
  %hi = add i64 %h1, %c2
  %r = call i128 @stogir.wasm.join(i64 %lo, i64 %hi)
  ret i128 %r
}

define weak hidden i128 @__udivti3(i128 %a, i128 %b) noinline optnone {
  %q = alloca i128
  %r = alloca i128
  call void @stogir.wasm.udivmod(i128 %a, i128 %b, ptr %q, ptr %r)
  %v = load i128, ptr %q
  ret i128 %v
}

define weak hidden i128 @__umodti3(i128 %a, i128 %b) noinline optnone {
  %q = alloca i128
  %r = alloca i128
  call void @stogir.wasm.udivmod(i128 %a, i128 %b, ptr %q, ptr %r)
  %v = load i128, ptr %r
  ret i128 %v
}

define weak hidden i128 @__divti3(i128 %a, i128 %b) noinline optnone {
  %sa = ashr i128 %a, 127
  %sb = ashr i128 %b, 127
  %xa = xor i128 %a, %sa
  %ua = sub i128 %xa, %sa
  %xb = xor i128 %b, %sb
  %ub = sub i128 %xb, %sb
  %q = alloca i128
  %r = alloca i128
  call void @stogir.wasm.udivmod(i128 %ua, i128 %ub, ptr %q, ptr %r)
  %uq = load i128, ptr %q
  %s = xor i128 %sa, %sb
  %xq = xor i128 %uq, %s
  %v = sub i128 %xq, %s
  ret i128 %v
}

define weak hidden i128 @__modti3(i128 %a, i128 %b) noinline optnone {
  %sa = ashr i128 %a, 127
  %sb = ashr i128 %b, 127
  %xa = xor i128 %a, %sa
  %ua = sub i128 %xa, %sa
  %xb = xor i128 %b, %sb
  %ub = sub i128 %xb, %sb
  %q = alloca i128
  %r = alloca i128
  call void @stogir.wasm.udivmod(i128 %ua, i128 %ub, ptr %q, ptr %r)
  %ur = load i128, ptr %r
  %xr = xor i128 %ur, %sa
  %v = sub i128 %xr, %sa
  ret i128 %v
}

define weak hidden i128 @__ashlti3(i128 %a, i32 %b) noinline optnone {
entry:
  %lo = trunc i128 %a to i64
  %ash = lshr i128 %a, 64
  %hi = trunc i128 %ash to i64
  %n = zext i32 %b to i64
  %zero = icmp eq i64 %n, 0
  br i1 %zero, label %same, label %some
same:
  ret i128 %a
some:
  %big = icmp uge i64 %n, 64
  br i1 %big, label %far, label %near
far:
  %fn = sub i64 %n, 64
  %fhi = shl i64 %lo, %fn
  %fr = call i128 @stogir.wasm.join(i64 0, i64 %fhi)
  ret i128 %fr
near:
  %nhi = shl i64 %hi, %n
  %back = sub i64 64, %n
  %carry = lshr i64 %lo, %back
  %hi2 = or i64 %nhi, %carry
  %lo2 = shl i64 %lo, %n
  %nr = call i128 @stogir.wasm.join(i64 %lo2, i64 %hi2)
  ret i128 %nr
}

define weak hidden i128 @__lshrti3(i128 %a, i32 %b) noinline optnone {
entry:
  %lo = trunc i128 %a to i64
  %ash = lshr i128 %a, 64
  %hi = trunc i128 %ash to i64
  %n = zext i32 %b to i64
  %zero = icmp eq i64 %n, 0
  br i1 %zero, label %same, label %some
same:
  ret i128 %a
some:
  %big = icmp uge i64 %n, 64
  br i1 %big, label %far, label %near
far:
  %fn = sub i64 %n, 64
  %flo = lshr i64 %hi, %fn
  %fr = call i128 @stogir.wasm.join(i64 %flo, i64 0)
  ret i128 %fr
near:
  %nlo = lshr i64 %lo, %n
  %back = sub i64 64, %n
  %carry = shl i64 %hi, %back
  %lo2 = or i64 %nlo, %carry
  %hi2 = lshr i64 %hi, %n
  %nr = call i128 @stogir.wasm.join(i64 %lo2, i64 %hi2)
  ret i128 %nr
}

define weak hidden i128 @__ashrti3(i128 %a, i32 %b) noinline optnone {
entry:
  %lo = trunc i128 %a to i64
  %ash = lshr i128 %a, 64
  %hi = trunc i128 %ash to i64
  %n = zext i32 %b to i64
  %zero = icmp eq i64 %n, 0
  br i1 %zero, label %same, label %some
same:
  ret i128 %a
some:
  %big = icmp uge i64 %n, 64
  br i1 %big, label %far, label %near
far:
  %fn = sub i64 %n, 64
  %flo = ashr i64 %hi, %fn
  %sign = ashr i64 %hi, 63
  %fr = call i128 @stogir.wasm.join(i64 %flo, i64 %sign)
  ret i128 %fr
near:
  %nlo = lshr i64 %lo, %n
  %back = sub i64 64, %n
  %carry = shl i64 %hi, %back
  %lo2 = or i64 %nlo, %carry
  %hi2 = ashr i64 %hi, %n
  %nr = call i128 @stogir.wasm.join(i64 %lo2, i64 %hi2)
  ret i128 %nr
}

define weak hidden i128 @__muloti4(i128 %a, i128 %b, ptr %overflow) noinline optnone {
entry:
  store i32 0, ptr %overflow
  %p = call i128 @__multi3(i128 %a, i128 %b)
  %az = icmp eq i128 %a, 0
  br i1 %az, label %done, label %check
check:
  %min = shl i128 1, 127
  %am1 = icmp eq i128 %a, -1
  %bmin = icmp eq i128 %b, %min
  %bm1 = icmp eq i128 %b, -1
  %amin = icmp eq i128 %a, %min
  %e1 = and i1 %am1, %bmin
  %e2 = and i1 %bm1, %amin
  %edge = or i1 %e1, %e2
  br i1 %edge, label %over, label %divide
divide:
  %back = call i128 @__divti3(i128 %p, i128 %a)
  %same = icmp eq i128 %back, %b
  br i1 %same, label %done, label %over
over:
  store i32 1, ptr %overflow
  br label %done
done:
  ret i128 %p
}

define internal { i64, i64 } @stogir.wasm.umul64(i64 %x, i64 %y) noinline optnone {
  %x0 = and i64 %x, 4294967295
  %x1 = lshr i64 %x, 32
  %y0 = and i64 %y, 4294967295
  %y1 = lshr i64 %y, 32
  %p00 = mul i64 %x0, %y0
  %p01 = mul i64 %x0, %y1
  %p10 = mul i64 %x1, %y0
  %p11 = mul i64 %x1, %y1
  %p00h = lshr i64 %p00, 32
  %p01l = and i64 %p01, 4294967295
  %p10l = and i64 %p10, 4294967295
  %m1 = add i64 %p00h, %p01l
  %mid = add i64 %m1, %p10l
  %p00l = and i64 %p00, 4294967295
  %midl = shl i64 %mid, 32
  %lo = or i64 %p00l, %midl
  %p01h = lshr i64 %p01, 32
  %p10h = lshr i64 %p10, 32
  %midh = lshr i64 %mid, 32
  %h1 = add i64 %p11, %p01h
  %h2 = add i64 %h1, %p10h
  %hi = add i64 %h2, %midh
  %r1 = insertvalue { i64, i64 } undef, i64 %lo, 0
  %r = insertvalue { i64, i64 } %r1, i64 %hi, 1
  ret { i64, i64 } %r
}

define internal i128 @stogir.wasm.join(i64 %lo, i64 %hi) noinline optnone {
  %l = zext i64 %lo to i128
  %h = zext i64 %hi to i128
  %hs = shl i128 %h, 64
  %r = or i128 %hs, %l
  ret i128 %r
}

define internal void @stogir.wasm.udivmod(i128 %n, i128 %d, ptr %qp, ptr %rp) noinline optnone {
entry:
  br label %loop
loop:
  %i = phi i32 [0, %entry], [%i.next, %step]
  %num = phi i128 [%n, %entry], [%num.next, %step]
  %q = phi i128 [0, %entry], [%q.next, %step]
  %r = phi i128 [0, %entry], [%r.next, %step]
  %done = icmp eq i32 %i, 128
  br i1 %done, label %exit, label %body
body:
  %top = lshr i128 %num, 127
  %num.next = shl i128 %num, 1
  %r.shift = shl i128 %r, 1
  %r.in = or i128 %r.shift, %top
  %fits = icmp uge i128 %r.in, %d
  %r.sub = sub i128 %r.in, %d
  %r.next = select i1 %fits, i128 %r.sub, i128 %r.in
  %q.shift = shl i128 %q, 1
  %bit = zext i1 %fits to i128
  %q.next = or i128 %q.shift, %bit
  br label %step
step:
  %i.next = add i32 %i, 1
  br label %loop
exit:
  store i128 %q, ptr %qp
  store i128 %r, ptr %rp
  ret void
}

declare i128 @llvm.ctlz.i128(i128, i1 immarg)

define internal i64 @stogir.wasm.floatbits(i128 %x, i1 %signed, i128 %p, i64 %bias, i64 %sign) noinline optnone {
entry:
  %zero = icmp eq i128 %x, 0
  br i1 %zero, label %empty, label %convert
empty:
  ret i64 0
convert:
  ; Normalize to bit 127. Negation wraps at the signed minimum.
  %negative = icmp slt i128 %x, 0
  %negate = and i1 %negative, %signed
  %negated = sub i128 0, %x
  %magnitude = select i1 %negate, i128 %negated, i128 %x
  %leading = call i128 @llvm.ctlz.i128(i128 %magnitude, i1 true)
  %normalized = shl i128 %magnitude, %leading
  %discard = sub i128 127, %p
  %significand = lshr i128 %normalized, %discard
  %q = trunc i128 %significand to i64
  %keep = add i128 %p, 1
  %tail = shl i128 %normalized, %keep
  %more = icmp ugt i128 %tail, -170141183460469231731687303715884105728
  %tie = icmp eq i128 %tail, -170141183460469231731687303715884105728
  %odd = trunc i64 %q to i1
  %half = and i1 %tie, %odd
  %up = or i1 %more, %half
  %carry = zext i1 %up to i64
  %rounded = add i64 %q, %carry
  ; The implicit leading bit contributes one to the exponent. Adding
  ; also handles a rounding carry into the next binade, or infinity.
  %count = trunc i128 %leading to i64
  %e = sub i64 126, %count
  %biased = add i64 %e, %bias
  %fraction = trunc i128 %p to i64
  %exponent = shl i64 %biased, %fraction
  %unsigned = add i64 %exponent, %rounded
  %mask = select i1 %negate, i64 %sign, i64 0
  %bits = or i64 %unsigned, %mask
  ret i64 %bits
}

define weak hidden float @__floattisf(i128 %x) noinline optnone {
  %r = call i64 @stogir.wasm.floatbits(i128 %x, i1 true, i128 23, i64 127, i64 2147483648)
  %low = trunc i64 %r to i32
  %v = bitcast i32 %low to float
  ret float %v
}

define weak hidden double @__floattidf(i128 %x) noinline optnone {
  %r = call i64 @stogir.wasm.floatbits(i128 %x, i1 true, i128 52, i64 1023, i64 -9223372036854775808)
  %v = bitcast i64 %r to double
  ret double %v
}

define weak hidden float @__floatuntisf(i128 %x) noinline optnone {
  %r = call i64 @stogir.wasm.floatbits(i128 %x, i1 false, i128 23, i64 127, i64 2147483648)
  %low = trunc i64 %r to i32
  %v = bitcast i32 %low to float
  ret float %v
}

define weak hidden double @__floatuntidf(i128 %x) noinline optnone {
  %r = call i64 @stogir.wasm.floatbits(i128 %x, i1 false, i128 52, i64 1023, i64 -9223372036854775808)
  %v = bitcast i64 %r to double
  ret double %v
}
