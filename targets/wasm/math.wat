(module
  ;; Long division of magnitudes. Flags request signed arithmetic (1) and
  ;; remainder (2). A zero divisor leaves the dividend and zero quotient.
  ;; Negating the most negative integer wraps, including MIN / -1.
  (func $divmod (param $x i64) (param $xh i64) (param $y i64) (param $yh i64)
                (param $flags i64) (result i64 i64)
    (local $q i64) (local $qh i64) (local $negative i64)
    (local $n i64)

    local.get $flags i64.const 1 i64.and i32.wrap_i64
    if
      local.get $xh i64.const 0 i64.lt_s
      if
        i64.const 1 local.set $negative
        local.get $xh i64.const -1 i64.xor
        local.get $x i64.eqz i64.extend_i32_u i64.add local.set $xh
        i64.const 0 local.get $x i64.sub local.set $x
      end
      local.get $yh i64.const 0 i64.lt_s
      if
        local.get $flags i64.const 2 i64.and i64.eqz
        if local.get $negative i64.const 1 i64.xor local.set $negative end
        local.get $yh i64.const -1 i64.xor
        local.get $y i64.eqz i64.extend_i32_u i64.add local.set $yh
        i64.const 0 local.get $y i64.sub local.set $y
      end
    end

    block $done
      local.get $y local.get $yh i64.or i64.eqz br_if $done
      local.get $xh local.get $yh i64.or i64.eqz
      if
        local.get $x local.get $y i64.div_u local.set $q
        local.get $x local.get $y i64.rem_u local.set $x
        br $done
      end
      ;; Align the highest divisor bit with that of the dividend.
      local.get $y i64.clz i64.const 64 i64.add
      local.get $yh i64.clz local.get $yh i64.eqz select
      local.get $x i64.clz i64.const 64 i64.add
      local.get $xh i64.clz local.get $xh i64.eqz select
      i64.sub local.tee $n i64.const 0 i64.lt_s br_if $done
      local.get $n i64.const 64 i64.ge_u
      if
        local.get $y local.get $n i64.shl local.set $yh
        i64.const 0 local.set $y
      else
        local.get $n i64.eqz i32.eqz
        if
          local.get $yh local.get $n i64.shl
          local.get $y i64.const 64 local.get $n i64.sub i64.shr_u i64.or local.set $yh
          local.get $y local.get $n i64.shl local.set $y
        end
      end
      loop $bit
        local.get $qh i64.const 1 i64.shl
        local.get $q i64.const 63 i64.shr_u i64.or local.set $qh
        local.get $q i64.const 1 i64.shl local.set $q
        local.get $xh local.get $yh i64.gt_u
        local.get $xh local.get $yh i64.eq local.get $x local.get $y i64.ge_u i32.and i32.or
        if
          local.get $xh local.get $yh i64.sub
          local.get $x local.get $y i64.lt_u i64.extend_i32_u i64.sub local.set $xh
          local.get $x local.get $y i64.sub local.set $x
          local.get $q i64.const 1 i64.or local.set $q
        end
        local.get $y i64.const 1 i64.shr_u
        local.get $yh i64.const 63 i64.shl i64.or local.set $y
        local.get $yh i64.const 1 i64.shr_u local.set $yh
        local.get $n i64.const 1 i64.sub local.tee $n i64.const 0 i64.ge_s br_if $bit
      end
    end
    local.get $flags i64.const 2 i64.and i32.wrap_i64
    if local.get $x local.set $q local.get $xh local.set $qh end
    local.get $negative i32.wrap_i64
    if
      local.get $qh i64.const -1 i64.xor
      local.get $q i64.eqz i64.extend_i32_u i64.add local.set $qh
      i64.const 0 local.get $q i64.sub local.set $q
    end
    local.get $q local.get $qh)

  ;; A 128-bit integer to the bits of binary32 or binary64. Normalize
  ;; once, jamming every discarded bit into the bottom bit. A single
  ;; round-to-nearest-even step handles both carry and f32 overflow.
  (func $integer (param $x i64) (param $h i64) (param $signed i64)
                 (param $p i64) (result i64)
    (local $sign i64) (local $bias i64) (local $exponent i64)
    (local $top i64) (local $tail i64) (local $q i64) (local $k i64)
    i64.const 127 i64.const 1023 local.get $p i64.const 23 i64.eq select local.set $bias
    block $done
      local.get $x local.get $h i64.or i64.eqz br_if $done
      local.get $signed i32.wrap_i64 local.get $h i64.const 0 i64.lt_s i32.and
      if
        i64.const 0x80000000 i64.const 0x8000000000000000
        local.get $p i64.const 23 i64.eq select local.set $sign
        local.get $h i64.const -1 i64.xor
        local.get $x i64.eqz i64.extend_i32_u i64.add local.set $h
        i64.const 0 local.get $x i64.sub local.set $x
      end
      local.get $h i64.eqz
      if
        local.get $x i64.clz local.set $k
        local.get $x local.get $k i64.shl local.set $top
        i64.const 63 local.get $k i64.sub local.set $exponent
      else
        local.get $h i64.clz local.set $k
        local.get $h local.get $k i64.shl
        local.get $x i64.const 1 i64.shr_u i64.const 63 local.get $k i64.sub i64.shr_u i64.or
        local.get $x local.get $k i64.shl i64.eqz i32.eqz i64.extend_i32_u i64.or local.set $top
        i64.const 127 local.get $k i64.sub local.set $exponent
      end
      local.get $top i64.const 63 local.get $p i64.sub i64.shr_u local.set $q
      local.get $top local.get $p i64.const 1 i64.add i64.shl local.set $tail
      local.get $q
      local.get $tail i64.const 0x8000000000000000 i64.gt_u
      local.get $tail i64.const 0x8000000000000000 i64.eq
      local.get $q i64.const 1 i64.and i32.wrap_i64 i32.and i32.or
      i64.extend_i32_u i64.add
      local.get $exponent local.get $bias i64.add i64.const 1 i64.sub
      local.get $p i64.shl i64.add local.get $sign i64.or local.set $q
    end
    local.get $q)

  ;; Fused a*b+c for binary32 (p=23) and binary64 (p=52), using the
  ;; encodings as integers. The exact product needs at most 106 bits.
  ;; Normalize each term to bit 126 of a two-word accumulator. This leaves
  ;; a carry bit and at least 21 trailing zeros, so cancellation is exact.
  (func $fused (param $a i64) (param $b i64) (param $c i64) (param $p i64) (result i64)
    (local $sign i64) (local $unit i64) (local $quiet i64)
    (local $inf i64) (local $bias i64) (local $shift i64)
    (local $x i64) (local $y i64) (local $z i64)
    (local $ex i64) (local $ey i64) (local $ep i64) (local $ez i64)
    (local $sx i64) (local $sz i64)
    (local $l i64) (local $h i64) (local $sl i64) (local $sh i64)
    (local $t i64) (local $k i64) (local $lost i64) (local $q i64)
    i64.const 0x80000000 i64.const 0x8000000000000000
    local.get $p i64.const 23 i64.eq select local.set $sign
    i64.const 127 i64.const 1023 local.get $p i64.const 23 i64.eq select local.set $bias
    i64.const 1 local.get $p i64.shl local.tee $unit i64.const 1 i64.shr_u local.set $quiet
    local.get $sign local.get $unit i64.sub local.set $inf
    i64.const 63 local.get $p i64.sub local.set $shift
    local.get $a local.get $b i64.xor local.get $sign i64.and local.set $sx
    local.get $c local.get $sign i64.and local.set $sz
    local.get $sign i64.const 1 i64.sub local.set $t
    local.get $a local.get $t i64.and local.set $x
    local.get $b local.get $t i64.and local.set $y
    local.get $c local.get $t i64.and local.set $z
    block $done
      ;; Quiet input NaNs before checking invalid operations.
      local.get $x local.get $inf i64.gt_u
      if local.get $a local.get $quiet i64.or local.set $q br $done end
      local.get $y local.get $inf i64.gt_u
      if local.get $b local.get $quiet i64.or local.set $q br $done end
      local.get $z local.get $inf i64.gt_u
      if local.get $c local.get $quiet i64.or local.set $q br $done end
      local.get $x local.get $inf i64.eq local.get $y local.get $inf i64.eq i32.or
      if
        local.get $inf local.get $quiet i64.or local.set $q
        local.get $x i64.eqz local.get $y i64.eqz i32.or br_if $done
        local.get $z local.get $inf i64.eq local.get $sx local.get $sz i64.ne i32.and br_if $done
        local.get $inf local.get $sx i64.or local.set $q br $done
      end
      local.get $z local.get $inf i64.eq
      if local.get $c local.set $q br $done end
      local.get $x i64.eqz local.get $y i64.eqz i32.or
      if
        local.get $sx local.get $sz i64.and local.get $c local.get $z i64.eqz select
        local.set $q br $done
      end

      ;; Decode to unbiased exponents and explicit leading bits at 63.
      local.get $x local.get $unit i64.lt_u
      if
        local.get $x local.get $x i64.clz local.tee $k i64.shl local.set $x
        i64.const 1 local.get $bias i64.sub local.get $shift i64.add local.get $k i64.sub local.set $ex
      else
        local.get $x local.get $p i64.shr_u local.get $bias i64.sub local.set $ex
        local.get $x local.get $unit i64.or local.get $shift i64.shl local.set $x
      end
      local.get $y local.get $unit i64.lt_u
      if
        local.get $y local.get $y i64.clz local.tee $k i64.shl local.set $y
        i64.const 1 local.get $bias i64.sub local.get $shift i64.add local.get $k i64.sub local.set $ey
      else
        local.get $y local.get $p i64.shr_u local.get $bias i64.sub local.set $ey
        local.get $y local.get $unit i64.or local.get $shift i64.shl local.set $y
      end
      local.get $ex local.get $ey i64.add local.set $ep

      ;; Exact product from four unsigned half-word products.
      local.get $x local.get $y i64.mul local.set $l
      local.get $x i64.const 32 i64.shr_u local.set $ex
      local.get $y i64.const 32 i64.shr_u local.set $ey
      local.get $x i64.const 0xffffffff i64.and local.set $x
      local.get $y i64.const 0xffffffff i64.and local.set $y
      local.get $ex local.get $y i64.mul
      local.get $x local.get $y i64.mul i64.const 32 i64.shr_u i64.add local.set $t
      local.get $ex local.get $ey i64.mul local.get $t i64.const 32 i64.shr_u i64.add
      local.get $x local.get $ey i64.mul local.get $t i64.const 0xffffffff i64.and i64.add
      i64.const 32 i64.shr_u i64.add local.set $h
      local.get $h i64.const 0 i64.lt_s
      if
        local.get $l i64.const 1 i64.shr_u local.get $h i64.const 63 i64.shl i64.or local.set $l
        local.get $h i64.const 1 i64.shr_u local.set $h
        local.get $ep i64.const 1 i64.add local.set $ep
      end

      local.get $z i64.eqz
      if
        local.get $ep local.set $ez
      else
        local.get $z local.get $unit i64.lt_u
        if
          local.get $z local.get $z i64.clz local.tee $k i64.shl local.set $sh
          i64.const 1 local.get $bias i64.sub local.get $shift i64.add local.get $k i64.sub local.set $ez
        else
          local.get $z local.get $p i64.shr_u local.get $bias i64.sub local.set $ez
          local.get $z local.get $unit i64.or local.get $shift i64.shl local.set $sh
        end
        local.get $sh i64.const 1 i64.shr_u local.set $sh
      end

      ;; Put the larger magnitude first. The addend's low word is zero.
      local.get $ep local.get $ez i64.lt_s
      local.get $ep local.get $ez i64.eq local.get $h local.get $sh i64.lt_u i32.and i32.or
      if
        local.get $l local.set $sl i64.const 0 local.set $l
        local.get $h local.get $sh local.set $h local.set $sh
        local.get $ep local.get $ez local.set $ep local.set $ez
        local.get $sx local.get $sz local.set $sx local.set $sz
      end

      ;; Align the smaller term. A sticky bit is needed only for terms
      ;; too far apart to cancel more than one leading bit.
      local.get $ep local.get $ez i64.sub local.tee $k i64.const 128 i64.ge_u
      if
        i64.const 0 local.set $sh i64.const 1 local.set $sl
      else
        local.get $k i64.const 64 i64.ge_u
        if
          local.get $sl i64.eqz i32.eqz i64.extend_i32_u local.set $lost
          local.get $sh local.set $sl i64.const 0 local.set $sh
          local.get $k i64.const 64 i64.sub local.set $k
        end
        local.get $k i64.eqz i32.eqz
        if
          i64.const 64 local.get $k i64.sub local.set $t
          local.get $sl local.get $t i64.shl i64.eqz i32.eqz i64.extend_i32_u
          local.get $lost i64.or local.set $lost
          local.get $sl local.get $k i64.shr_u local.get $sh local.get $t i64.shl i64.or local.set $sl
          local.get $sh local.get $k i64.shr_u local.set $sh
        end
        local.get $sl local.get $lost i64.or local.set $sl
      end
      local.get $sx local.get $sz i64.eq
      if
        local.get $h local.get $sh i64.add
        local.get $l local.get $sl i64.add local.tee $l local.get $sl i64.lt_u
        i64.extend_i32_u i64.add local.set $h
      else
        local.get $h local.get $sh i64.sub
        local.get $l local.get $sl i64.lt_u i64.extend_i32_u i64.sub local.set $h
        local.get $l local.get $sl i64.sub local.set $l
        local.get $h local.get $l i64.or i64.eqz br_if $done
      end

      ;; Normalize the sum to bit 63 and jam the low word. EP now
      ;; denotes the exponent of that leading bit.
      local.get $h i64.eqz
      if
        local.get $l local.get $l i64.clz local.tee $k i64.shl local.set $h
        local.get $k i64.const 64 i64.add local.set $k
      else
        local.get $h i64.clz local.tee $k i64.eqz i32.eqz
        if
          local.get $h local.get $k i64.shl
          local.get $l i64.const 64 local.get $k i64.sub i64.shr_u i64.or local.set $h
          local.get $l local.get $k i64.shl local.set $l
        end
        local.get $h local.get $l i64.eqz i32.eqz i64.extend_i32_u i64.or local.set $h
      end
      local.get $ep i64.const 1 i64.add local.get $k i64.sub local.tee $ep
      local.get $bias i64.gt_s
      if local.get $sx local.get $inf i64.or local.set $q br $done end

      ;; Include the subnormal right shift in the one rounding step.
      local.get $ep local.get $bias i64.add i64.const 1 i64.sub local.tee $ep
      i64.const 0 i64.lt_s
      if
        local.get $shift local.get $ep i64.sub local.tee $shift i64.const 64 i64.ge_u
        if
          local.get $shift i64.const 64 i64.eq
          local.get $h i64.const 0x8000000000000000 i64.gt_u i32.and
          i64.extend_i32_u local.get $sx i64.or local.set $q br $done
        end
        i64.const 0 local.set $ep
      end
      local.get $h local.get $shift i64.shr_u local.set $q
      local.get $h i64.const 64 local.get $shift i64.sub i64.shl local.set $t
      local.get $q
      local.get $t i64.const 0x8000000000000000 i64.gt_u
      local.get $t i64.const 0x8000000000000000 i64.eq
      local.get $q i64.const 1 i64.and i32.wrap_i64 i32.and i32.or
      i64.extend_i32_u i64.add
      local.get $ep local.get $p i64.shl i64.add
      local.get $sx i64.or local.set $q
    end
    local.get $q)

  ;; Minimum/maximum with CIR's exact NaN propagation. Flags select
  ;; maximum (1) and the number variant (2). Compare IEEE encodings so
  ;; even the sign of a zero and the payload of a NaN are deterministic.
  (func $minimum (param $x i64) (param $y i64) (param $p i64) (param $flags i64) (result i64)
    (local $sign i64) (local $inf i64) (local $quiet i64)
    (local $a i64) (local $b i64) (local $nm i64) (local $q i64)
    i64.const 0x80000000 i64.const 0x8000000000000000
    local.get $p i64.const 23 i64.eq select local.set $sign
    local.get $sign i64.const 1 local.get $p i64.shl i64.sub local.set $inf
    i64.const 1 local.get $p i64.shl i64.const 1 i64.shr_u local.set $quiet
    local.get $x local.get $sign i64.const 1 i64.sub i64.and local.set $a
    local.get $y local.get $sign i64.const 1 i64.sub i64.and local.set $b
    local.get $flags i64.const 1 i64.shr_u local.set $nm
    block $done
      local.get $a local.get $inf i64.gt_u local.get $a local.get $quiet i64.and i64.eqz i32.and
      if local.get $x local.get $quiet i64.or local.set $q br $done end
      local.get $b local.get $inf i64.gt_u local.get $b local.get $quiet i64.and i64.eqz i32.and
      if local.get $y local.get $quiet i64.or local.set $q br $done end
      local.get $a local.get $inf i64.gt_u
      if
        local.get $y local.get $x local.get $nm i32.wrap_i64
        local.get $b local.get $inf i64.le_u i32.and select local.set $q br $done
      end
      local.get $b local.get $inf i64.gt_u
      if local.get $x local.get $y local.get $nm i32.wrap_i64 select local.set $q br $done end
      local.get $x local.get $y
      local.get $x local.get $sign i64.ge_u local.get $x local.get $y i64.gt_u i32.and
      local.get $y local.get $sign i64.lt_u local.get $x local.get $y i64.lt_u i32.and i32.or
      local.get $flags i64.const 1 i64.and i32.wrap_i64 i32.xor
      select local.set $q
    end
    local.get $q)
)
