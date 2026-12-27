#![cfg(feature = "targets")]

use cir::{Backend, Builder, Function, Icmp, Output, TargetOptions, I64, I8};
use std::path::PathBuf;

fn functions() -> cir::Result<(Function, Function)> {
    let (mut f, [a, b]) = Builder::new("dispatch", [I64, I64], I64)?;
    let (done, [value]) = f.block([I64])?;
    let gt = f.icmp(Icmp::Sgt, a, b)?;
    f.condbr(gt, done.with([a]), done.with([b]))?;
    f.at(done)?;
    f.symbol("unused")?;
    let helper = f.symbol("helper")?;
    let [answer] = f.call(helper, &[value], [I64])?;
    f.ret(answer)?;

    let (mut g, [x]) = Builder::new("helper", [I64], I64)?;
    let byte = g.trunc(I8, x)?;
    let seven = g.constant(I8, 7, 0)?;
    let sum = g.add(byte, seven)?;
    let wide = g.zext(sum, 8)?;
    g.ret(wide)?;
    Ok((f.finish()?, g.finish()?))
}

#[test]
fn resolve_errors() {
    let mut o = TargetOptions::new("wasm32-unknown-unknown");
    o.settings.strip = true;
    assert!(o.resolve().unwrap_err().to_string().contains("stripping requires"));
    o.settings.strip = false;
    o.backend = Backend::Native;
    assert!(o.resolve().is_err());
    o.backend = Backend::Wasm;
    o.features = "+simd128\0+atomics";
    assert!(o.resolve().unwrap_err().to_string().contains("NUL"));
    o.features = "";
    o.settings.level = -1;
    assert!(o.resolve().is_err());
}

#[test]
fn multi_function_wasm() -> cir::Result<()> {
    for (arch, size) in [("wasm32", 4), ("wasm64", 8)] {
        let (target, stripped_target) = {
            let triple = format!("{arch}-unknown-unknown");
            let mut options = TargetOptions::new(&triple);
            options.settings.level = 2;
            options.output = Output::Wasm;
            let target = options.resolve()?;
            options.settings.strip = true;
            (target, options.resolve()?)
        };
        assert_eq!(target.info().backend, "wasm");
        assert_eq!(target.info().arch, arch);
        assert_eq!(target.info().abi, "wasm");
        assert!(target.info().layout.starts_with("e-"));
        assert_eq!(target.info().pointer_bytes, size);
        assert_eq!(target.info().pointer_align, size);
        assert_eq!(target.info().program_space, 0);
        assert!(target.info().little_endian);
        assert_eq!(target.info().llvm_major, 0);
        let (artifact, stripped) = {
            let (f, g) = functions()?;
            let original = f.to_cir().to_owned();
            assert!(target.compile(&[]).is_err());
            assert!(target
                .compile(&[&f, &f])
                .unwrap_err()
                .to_string()
                .contains("duplicate"));
            let (mut wrong, []) = Builder::new("helper", [], I64)?;
            let n = wrong.iconst(3)?;
            wrong.ret(n)?;
            assert!(target.compile(&[&f, &wrong.finish()?]).is_err());
            let artifact = target.compile(&[&g, &f])?;
            let stripped = stripped_target.compile(&[&g, &f])?;
            assert!(stripped.len() < artifact.len());
            assert_eq!(f.to_cir(), original);
            assert!(g.compile_for(&target)?.starts_with(b"\0asm"));
            assert!(!f.compile()?.is_empty());
            (artifact, stripped)
        };
        drop(target);
        drop(stripped_target);
        assert!(artifact.starts_with(b"\0asm"));
        if let Some(dir) = std::env::var_os("CIR_TEST_OUTPUT") {
            let dir = PathBuf::from(dir);
            std::fs::write(dir.join(format!("rust-{arch}.wasm")), artifact).unwrap();
            std::fs::write(dir.join(format!("rust-{arch}-stripped.wasm")), stripped).unwrap();
        }
    }
    Ok(())
}

// The output gate sets CIR_TEST_OUTPUT and executes these artifacts.
// Ordinary crate tests can run on hosts without an LLVM installation.
#[test]
#[ignore = "requires LLVM tools and CIR_TEST_OUTPUT, run by tools/outputs.py"]
fn native_and_llvm() -> cir::Result<()> {
    let dir = PathBuf::from(std::env::var_os("CIR_TEST_OUTPUT").unwrap());
    let (f, g) = functions()?;
    let host = if cfg!(target_os = "macos") {
        "arm64-apple-macosx11.0.0"
    } else {
        "x86_64-unknown-linux-gnu"
    };
    let mut options = TargetOptions::new(host);
    for backend in [Backend::Native, Backend::Llvm] {
        options.backend = backend;
        let t = options.resolve()?;
        assert_eq!(t.info().llvm_major > 0, backend == Backend::Llvm);
        let obj = t.compile(&[&f, &g])?;
        std::fs::write(dir.join(format!("rust-{}.o", t.info().backend)), obj).unwrap();
    }
    options.backend = Backend::Auto;
    options.output = Output::LlvmIr;
    let target = options.resolve()?;
    assert_eq!(target.info().backend, "llvm");
    let ir = target.compile(&[&f, &g])?;
    assert!(std::str::from_utf8(&ir).unwrap().contains("dispatch"));
    std::fs::write(dir.join("rust.ll"), ir).unwrap();
    for (triple, cpu, align, space) in [
        ("avr-unknown-unknown", "atmega328p", 1, 1),
        ("msp430-unknown-elf", "", 2, 0),
    ] {
        let mut options = TargetOptions::new(triple);
        options.cpu = cpu;
        options.settings.level = 2;
        let target = options.resolve()?;
        assert_eq!(target.info().backend, "llvm");
        assert_eq!(target.info().pointer_bytes, 2);
        assert_eq!(target.info().pointer_align, align);
        assert_eq!(target.info().program_space, space);
        let object = target.compile(&[&f, &g])?;
        std::fs::write(dir.join(format!("rust-{}.o", target.info().arch)), object).unwrap();
    }
    Ok(())
}
