use cir::{Builder, Function, Icmp, I64};

fn build_max() -> cir::Result<Function> {
    let (mut f, [a, b]) = Builder::new("max_signed", [I64, I64], I64)?;
    let (done, [result]) = f.block([I64])?;
    let gt = f.icmp(Icmp::Sgt, a, b)?;
    f.condbr(gt, done.with([a]), done.with([b]))?;
    f.at(done)?;
    f.ret(result)?;
    f.finish()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let function = build_max()?;
    print!("{}", function.to_cir());
    if let Some(path) = std::env::args_os().nth(1) {
        std::fs::write(path, function.compile()?)?;
    }
    Ok(())
}
