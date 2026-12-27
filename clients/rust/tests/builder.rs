use cir::{
    AddOptions, Asm, AtomicRmw, AtomicRmwOptions, Builder, CallOptions, Fixup, FunctionOptions, Icmp,
    LoadOptions, Shim, StoreOptions, SymOptions, F32, F64, I1, I128, I16, I32, I64, I8, REF, VOID,
};

#[test]
fn loop_with_back_edge() -> cir::Result<()> {
    let (mut f, [n]) = Builder::new("sum_to", [I64], I64)?;
    let (head, [i, sum]) = f.block([I64, I64])?;
    let (body, []) = f.block([])?;
    let done = f.create_block()?;
    let one = f.iconst(1)?;
    let zero = f.iconst(0)?;
    f.br(head.with([one, zero]))?;
    f.at(head)?;
    let more = f.icmp(Icmp::Sle, i, n)?;
    f.condbr(more, body, done)?;
    f.branch_profile(u64::MAX, 90, 10, 2, 1000)?;
    f.at(body)?;
    let next = f.add_with(i, one, AddOptions { fits: 32 })?;
    let total = f.add(sum, i)?;
    f.br(head.with([next, total]))?;
    f.at(done)?;
    f.ret(sum)?;
    let function = f.finish()?;
    let text = function.to_cir();
    assert!(text.contains("br b1(1, 0)"));
    assert!(text.contains("profile=(0xffffffffffffffff, 0x5a, 0xa, 0x2, 0x3e8)"));
    assert_eq!(text.matches("fits=32").count(), 1);
    assert!(function.to_scir().contains(":predicate sle"));
    let object = function.compile()?;
    assert!(!object.is_empty());
    assert_eq!(object, function.compile()?);
    assert_eq!(text, function.to_string());
    Ok(())
}

#[test]
fn aligned_accesses() -> cir::Result<()> {
    let (mut f, [p, value]) = Builder::new("aligned", [I64, I64], I64)?;
    f.store(p, value, 4)?;
    f.aligned()?;
    let v = f.load(I64, p, 4)?;
    f.aligned()?;
    let w = f.load(I64, p, 4)?;
    let sum = f.add(v, w)?;
    f.ret(sum)?;
    let body = f.finish()?;
    assert_eq!(body.to_cir().matches("aligned=true").count(), 2);
    assert!(!body.compile()?.is_empty());

    let (mut bad, [_p]) = Builder::new("wrong", [I64], I64)?;
    error(bad.aligned(), "only a load or store");
    Ok(())
}

#[test]
fn exact_accesses() -> cir::Result<()> {
    let (mut f, [p, value]) = Builder::new("field", [I64, I64], I64)?;
    f.store(p, value, 4)?;
    f.access(7, 13, 0, 4, 3)?;
    let v = f.load(I64, p, 4)?;
    f.access(7, 13, 0, 4, 3)?;
    f.ret(v)?;
    let body = f.finish()?;
    assert_eq!(body.to_cir().matches("access=(7, 13, 0, 4, 3)").count(), 2);
    assert!(body.to_scir().contains(":access [7 13 0 4 3]"));
    assert!(!body.compile()?.is_empty());

    let (mut bad, [p]) = Builder::new("wrong", [I64], I64)?;
    bad.load(I64, p, 4)?;
    error(bad.access(7, 13, 0, 8, 3), "invalid memory access");
    Ok(())
}

#[test]
fn packed_fields() -> cir::Result<()> {
    for bytes in [3, 5, 6, 7] {
        let (mut f, [p, value]) = Builder::new("field", [I64, I64], I64)?;
        f.store(p, value, bytes)?;
        let v = f.load(I64, p, bytes)?;
        f.ret(v)?;
        let body = f.finish()?;
        assert_eq!(body.to_cir().matches(&format!("bytes={bytes}")).count(), 2);
        assert!(!body.compile()?.is_empty());
        assert_eq!(body.to_scir().matches(&format!(":bytes {bytes}")).count(), 2);
    }
    Ok(())
}

#[test]
fn narrow_values_on_edges() -> cir::Result<()> {
    let (mut f, [x]) = Builder::new("wrap", [I64], I64)?;
    let (end, [value]) = f.block([I16])?;
    let byte = f.trunc(I8, x)?;
    let one = f.constant(I8, 1, 0)?;
    let sum = f.add(byte, one)?;
    let signed = f.sext_as(I16, sum, 8)?;
    let unsigned = f.zext_as(I16, sum, 8)?;
    let flag = f.trunc(I1, byte)?;
    f.condbr(flag, end.with([signed]), end.with([unsigned]))?;
    f.at(end)?;
    let half = f.zext_as(I32, value, 16)?;
    let result = f.zext(half, 32)?;
    f.ret(result)?;
    let function = f.finish()?;
    let text = function.to_cir();
    assert!(text.contains(": i8 = trunc"));
    assert!(text.contains(": i1 = trunc"));
    assert!(text.contains(": i32 = zext"));
    assert!(!function.compile()?.is_empty());
    assert_eq!(text, function.to_cir());
    Ok(())
}

#[test]
fn choices_and_calls() -> cir::Result<()> {
    let (mut f, [x]) = Builder::new("choose", [I64], I64)?;
    let bump = f.symbol(&String::from("bump"))?;
    assert_eq!(bump, f.symbol("bump")?);
    let neg = f.neg(x)?;
    let answer = f.iconst(42)?;
    let (end, [p]) = f.block([I64])?;
    f.switch(
        x,
        end.with([x]),
        &[(0, end.with([answer])), (u64::MAX, end.with([neg]))],
    )?;
    f.at(end)?;
    let [y] = f.call(bump, &[p], [I64])?;
    f.ret(y)?;
    let function = f.finish()?;
    assert!(function.to_cir().contains("0: b1(42), -1: b1("));
    assert!(function.to_cir().contains("call @bump("));
    assert!(!function.compile()?.is_empty());
    Ok(())
}

#[test]
fn signature_fields_and_metadata() -> cir::Result<()> {
    let mut f = Builder::start("x \"y\"", &[I64, I64])?;
    let trace = f.symbol("coverage")?;
    f.configure(FunctionOptions {
        no_contract: true,
        ..Default::default()
    })?;
    f.trace_pc(trace)?;
    assert!(!f.terminated()?);
    let a = f.arg_with(I64, 16, true)?;
    let p = f.arg(I64)?;
    let ptr = f.ptradd(p, a, 4, -8)?;
    let v = f.load_with(
        I64,
        ptr,
        4,
        LoadOptions {
            signed: true,
            volatile: true,
            offset: -2,
            kind: 21,
        },
    )?;
    let slot = f.alloca(32, 16)?;
    f.store_with(
        slot,
        v,
        8,
        StoreOptions {
            shown: true,
            ..Default::default()
        },
    )?;
    let extended = f.zext_as(I128, v, 32)?;
    let high = f.hi(extended)?;
    let n = f.constant(I128, u64::MAX, 1 << 63)?;
    let low = f.lo(n)?;
    let sum = f.add(high, low)?;
    let written = f.atomic_rmw_with(
        AtomicRmw::Exchange,
        ptr,
        sum,
        4,
        AtomicRmwOptions { lacks: 2 },
    )?;
    f.location(0x112, 2)?;
    f.said_value(65, written, 4)?;
    f.location(0, 0)?;
    f.ret_with(&[v, written], 2)?;
    let function = f.finish()?;
    let text = function.to_cir();
    for expected in [
        r#"@"x \"y\"""#,
        "trace-pc=@coverage",
        "no-contract=true",
        "flags=0x10",
        "sret=true",
        "scale=4, offset=-8",
        "offset=-2, bytes=4, signed=true, kind=21, volatile=true",
        "bytes=8, shown=true",
        "size=32, align=16",
        "i128 = zext",
        "low=0xffffffffffffffff, high=0x8000000000000000",
        "how=exchange, lacks=2, bytes=4",
        "of=%v",
        "!4",
        "marks=2",
        "halves=2",
    ] {
        assert!(text.contains(expected), "missing {expected} in {text}");
    }
    assert!(function
        .compile()
        .unwrap_err()
        .to_string()
        .contains("coverage"));
    assert_eq!(function.to_cir(), text);
    Ok(())
}

#[test]
fn calls_with_results_flags_and_shims() -> cir::Result<()> {
    let (mut f, [x]) = Builder::with_results("invoke", [I64], &[I64, F64])?;
    let helper = f.symbol("helper")?;
    let [value, real] = f.call_with(
        helper,
        &[x],
        [I64, F64],
        CallOptions {
            flags: &[0x200],
            action: 8,
        },
    )?;
    f.caught(value)?;
    let address = f.sym_with(helper, SymOptions { addend: -10 })?;
    let indirect = f.call_many(address, &[value], &[I64], CallOptions::default())?;
    let fix = Fixup {
        offset: 0,
        kind: 3,
        symbol: helper,
    };
    let [first, _second] = f.shimcall(
        Shim {
            flags: &[7],
            clobbers: 31,
            code: &[0xff, 0xab, 0xcc, 0xff],
            fixes: &[fix],
            throws: true,
            ..Default::default()
        },
        &indirect,
        [(I64, 1), (I64, 2)],
    )?;
    f.ret_many(&[first, real])?;
    let function = f.finish()?;
    let text = function.to_cir();
    for expected in [
        "call @helper(%v0!0x200) -> (i64, f64) [action=8]",
        "addend=-10",
        "call %v",
        "shimcall -1(",
        "clobbers=0x1f",
        "result=1",
        "registers=(2)",
        "code=\"ffabccff\"",
        "fixes=(0, 3, @helper)",
        "throws=true",
    ] {
        assert!(text.contains(expected), "missing {expected} in {text}");
    }
    // The code and its fix are AArch64's.
    if cfg!(target_arch = "aarch64") {
        assert!(!function.compile()?.is_empty());
    } else {
        error(function.compile(), "unsupported host object relocation");
    }
    let (mut g, [ptr, arg]) = Builder::new("forward", [I64, I64], I64)?;
    g.tailcall(ptr, &[arg])?;
    let function = g.finish()?;
    assert!(function.to_cir().contains("tailcall %v0(%v1) -> i64"));
    assert!(!function.compile()?.is_empty());
    Ok(())
}

#[test]
fn same_target_is_not_a_single_edge() -> cir::Result<()> {
    let (mut f, [a, b]) = Builder::new("max_signed", [I64, I64], I64)?;
    let (done, [result]) = f.block([I64])?;
    let gt = f.icmp(Icmp::Sgt, a, b)?;
    f.condbr(gt, done.with([a]), done.with([b]))?;
    f.at(done)?;
    f.ret(result)?;
    let function = f.finish()?;
    assert!(function.to_cir().contains("b1(%v0), b1(%v1)"));
    assert!(function.to_scir().contains("(b1 v0) (b1 v1)"));
    Ok(())
}

fn error<T: std::fmt::Debug>(result: cir::Result<T>, why: &str) {
    let message = result.unwrap_err().to_string();
    assert!(message.contains(why), "expected {why} in {message}");
}

#[test]
fn assembly() -> cir::Result<()> {
    let (mut f, [x, y]) = Builder::new("sum", [I64, I64], I64)?;
    let sum = Asm {
        target: Some("aarch64-unknown-linux-gnu"),
        template: "add ${0:w}, ${1:w}, ${2:w}\ncbz ${0:w}, ${3:l}",
        constraints: "=&r,r,r,!i",
        widths: &[32, 32],
        outputs: &[(I64, 32)],
        ..Default::default()
    };
    let (out, way) = f.asm(sum, &[x, y])?;
    let (away, []) = f.block([])?;
    let (on, []) = f.block([])?;
    f.condbr(way.expect("it may go elsewhere"), away, on)?;
    f.at(away)?;
    f.ret(x)?;
    f.at(on)?;
    f.ret(out[0])?;
    assert!(f.finish()?.to_cir().contains("shimcall -1("));

    let (mut f, []) = Builder::new("wrong", [], VOID)?;
    let wrong = Asm {
        target: Some("x86_64-unknown-linux-gnu"),
        template: "nop\n\nmovq %rax",
        ..Default::default()
    };
    error(f.asm(wrong, &[]), "line 3");
    Ok(())
}

#[test]
fn stale_and_foreign_handles() -> cir::Result<()> {
    let (mut first, [x]) = Builder::new("first", [I64], VOID)?;
    let target = first.create_block()?;
    let name = first.symbol("foo")?;
    drop(first);
    for _ in 0..64 {
        let (mut f, [y]) = Builder::new("other", [I64], I64)?;
        error(f.add(x, y), "another function");
        error(f.finish(), "another function");
    }
    let (mut f, []) = Builder::new("second", [], VOID)?;
    f.create_block()?;
    error(f.br(target), "another function");
    let (mut f, []) = Builder::new("third", [], VOID)?;
    f.symbol("foo")?;
    error(f.sym(name), "another function");
    Ok(())
}

#[test]
fn typed_diagnostics_and_terminators() -> cir::Result<()> {
    error(Builder::new("a\0b", [], VOID), "NUL");
    error(Builder::new("bad", [VOID], VOID), "non-void");
    error(Builder::new("bad", [I1], VOID), "ABI boundary");
    let (mut f, [x]) = Builder::new("bad", [I64], I64)?;
    let byte = f.trunc(I8, x)?;
    error(f.trunc(I16, byte), "narrower");
    let (mut f, [x]) = Builder::new("bad", [I64], I64)?;
    let byte = f.trunc(I8, x)?;
    error(f.sext(byte, 32), "source width");
    let (mut f, [x, y]) = Builder::new("bad", [I64, F32], I64)?;
    error(f.add(x, y), "does not accept f32");
    error(f.ret(x), "does not accept f32");
    let (mut f, [x]) = Builder::new("ended", [I64], I64)?;
    f.ret(x)?;
    assert!(f.terminated()?);
    let next = f.create_block()?;
    f.at(next)?;
    assert!(!f.terminated()?);
    error(f.trace_pc(Builder::start("other", &[])?.symbol("x")?), "before emitting");
    let (mut f, [x]) = Builder::new("bad", [I64], I64)?;
    error(f.caught(x), "must come from a call");
    let (mut f, [x]) = Builder::new("bad", [I64], I64)?;
    error(f.atomic_load(x, 3), "power of two");
    let (mut f, [x]) = Builder::new("bad", [I64], I64)?;
    error(f.load(I64, x, 16), "word memory size");
    let (mut f, [x, y]) = Builder::new("bad", [I64, F32], VOID)?;
    error(f.store(x, y, 8), "memory width");
    let (mut f, [x]) = Builder::new("bad", [I64], VOID)?;
    error(f.load(REF, x, 4), "cannot produce ref");
    let (mut f, [x]) = Builder::new("bad", [I64], VOID)?;
    error(
        f.load_with(
            I64,
            x,
            8,
            LoadOptions {
                kind: 256,
                ..Default::default()
            },
        ),
        "8 bits",
    );
    let (mut f, [x]) = Builder::new("bad", [F64], I64)?;
    error(f.ret(x), "must be i64");
    let (mut f, []) = Builder::new("bad", [], VOID)?;
    f.ret_void()?;
    error(f.ret_void(), "after a terminator");
    let (mut f, []) = Builder::new("bad", [], VOID)?;
    f.create_block()?;
    f.ret_void()?;
    error(f.finish(), "b1 needs a terminator");
    let (mut f, [x]) = Builder::new("bad", [I64], VOID)?;
    let (done, [_]) = f.block([F32])?;
    error(f.br(done.with([x])), "must be f32");
    let (mut f, [x]) = Builder::new("bad", [I64], VOID)?;
    let b = f.create_block()?;
    error(
        f.switch(x, b, &[(3, b.into()), (3, b.into())]),
        "duplicate switch case",
    );
    Ok(())
}

#[test]
fn dominance_is_checked_after_all_edges_exist() -> cir::Result<()> {
    let (mut f, [x]) = Builder::new("bad", [I64], I64)?;
    let left = f.create_block()?;
    let right = f.create_block()?;
    let done = f.create_block()?;
    f.condbr(x, left, right)?;
    f.at(left)?;
    let y = f.neg(x)?;
    f.br(done)?;
    f.at(done)?;
    f.ret(y)?;
    f.at(right)?;
    f.br(done)?;
    error(f.finish(), "does not dominate");
    Ok(())
}

#[test]
fn switch_arguments_must_be_available_at_the_switch() -> cir::Result<()> {
    let (mut f, [x]) = Builder::new("bad_switch", [I64], I64)?;
    let (left, [only_left]) = f.block([I64])?;
    let right = f.create_block()?;
    let (done, [y]) = f.block([I64])?;
    f.condbr(x, left.with([x]), right)?;
    f.at(left)?;
    f.br(done.with([only_left]))?;
    f.at(right)?;
    f.switch(x, done.with([x]), &[(7, done.with([only_left]))])?;
    f.at(done)?;
    f.ret(y)?;
    error(f.finish(), "does not dominate");
    Ok(())
}
