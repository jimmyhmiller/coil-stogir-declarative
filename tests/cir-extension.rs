// Built only in the temporary project after adding TEST-WEIGHTED to cir.ops.
use cir::{Builder, Function, TestWeighted, I64};

fn build(scale: i64, constant: bool) -> cir::Result<Function> {
    let (mut f, [a]) = Builder::new("weighted", [I64], I64)?;
    let b = if constant { f.iconst(2)? } else { a };
    let v = f.test_weighted(TestWeighted::Second, a, b, scale)?;
    f.ret(v)?;
    f.finish()
}

fn main() -> cir::Result<()> {
    print!("{}", build(4, true)?.to_cir());
    assert!(build(17, true)
        .unwrap_err()
        .to_string()
        .contains("between 1 and 16"));
    assert!(build(4, false)
        .unwrap_err()
        .to_string()
        .contains("must come from a const"));
    Ok(())
}
