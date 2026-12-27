#![cfg(feature = "targets")]
//! The module of tests/cir-module.c from Rust, in this process and as an object.

use cir::{
    AliasOptions, Artifact, Binding, Builder, DataOptions, DefinitionOptions, Function, Image, ImportOptions, Inlining,
    Linkage, Parameter, Target, TargetOptions, I64,
};

extern "C" fn less(x: i64) -> i64 {
    x - 24
}

fn byte_of(name: &str, data: &str, offset: i64) -> cir::Result<Function> {
    let (mut f, []) = Builder::new(name, [], I64)?;
    let symbol = f.symbol(data)?;
    let start = f.sym(symbol)?;
    let offset = f.iconst(offset)?;
    let at = f.add(start, offset)?;
    let byte = f.load(I64, at, 1)?;
    f.ret(byte)?;
    f.finish()
}

fn entry() -> cir::Result<Function> {
    let (mut f, []) = Builder::new("entry", [], I64)?;
    let (helper, host) = (f.symbol("helper")?, f.symbol("host_less")?);
    let [x] = f.call(helper, &[], [I64])?;
    let [y] = f.call(host, &[x], [I64])?;
    f.ret(y)?;
    f.finish()
}

fn through_table() -> cir::Result<Function> {
    let (mut f, []) = Builder::new("through_table", [], I64)?;
    let symbol = f.symbol("table")?;
    let (table, eight) = (f.sym(symbol)?, f.iconst(8)?);
    let slot = f.add(table, eight)?;
    let text = f.load(I64, slot, 8)?;
    let byte = f.load(I64, text, 1)?;
    f.ret(byte)?;
    f.finish()
}

fn target(level: i64, threads: i64) -> cir::Result<Target> {
    let mut options = TargetOptions::new(if cfg!(target_os = "macos") {
        "arm64-apple-macosx11.0.0"
    } else {
        "x86_64-unknown-linux-gnu"
    });
    options.settings.level = level;
    options.settings.threads = threads;
    options.resolve()
}

fn call(image: &Image, name: &str) -> i64 {
    let at = image.find(name).unwrap().unwrap();
    // SAFETY: every function of this module takes nothing and gives a word.
    unsafe { std::mem::transmute::<usize, extern "C" fn() -> i64>(at)() }
}

fn made(level: i64, threads: i64) -> cir::Result<(Artifact, Image)> {
    let mut module = target(level, threads)?.module()?;
    let own = DataOptions { linkage: Linkage::Local, align: 16, ..Default::default() };
    module.add(&entry()?, DefinitionOptions::default())?;
    module.add(&byte_of("helper", "text", 2)?, DefinitionOptions::default())?;
    module.take(through_table()?, DefinitionOptions::default())?;
    module.add(&byte_of("elsewhere", "host_bytes", 9)?, DefinitionOptions::default())?;
    module.add(
        &byte_of("weak_one", "text", 0)?,
        DefinitionOptions { linkage: Linkage::Weak, inline: Inlining::Noinline, ..Default::default() },
    )?;
    module.data("text", b"A\0B", own)?;
    module.data("unused", b"nobody wants this text", own)?;
    module.data("far", b"xyz", own)?;
    module.data("table", &[0; 16], DataOptions { align: 8, writable: true, ..Default::default() })?;
    module.pointer("table", 8, "far", 1)?;
    module.pointer("table", 0, "helper", 0)?;
    module.alias("second_name", "helper", AliasOptions::default())?;
    module.import("host_less", &[Parameter { ty: I64, flags: 0 }], &[I64], ImportOptions::default())?;
    let missing = module.load(&[], false).unwrap_err().to_string();
    assert!(missing.contains("'host_less'"), "{missing}");
    static BYTES: [u8; 16] = *b"........-q......";
    let image = module.load(
        &[
            Binding { name: "host_less", address: less as *const () as usize },
            Binding { name: "host_bytes", address: BYTES.as_ptr() as usize },
        ],
        false,
    )?;
    Ok((module.compile()?, image))
}

#[test]
fn module() -> cir::Result<()> {
    for level in [0, 2] {
        let (object, image) = made(level, 1)?;
        assert_eq!((call(&image, "helper"), call(&image, "entry")), (66, 42));
        assert_eq!((call(&image, "through_table"), call(&image, "second_name")), (i64::from(b'y'), 66));
        assert_eq!(call(&image, "elsewhere"), i64::from(b'q'));
        assert_eq!(image.find("unused")?, None);
        assert_eq!(object.bytes(), made(level, 4)?.0.bytes(), "threads change nothing");
        if let Some(dir) = std::env::var_os("CIR_TEST_OUTPUT") {
            std::fs::write(std::path::Path::new(&dir).join(format!("module-rust-{level}.o")), object).unwrap();
        }
    }
    Ok(())
}

#[test]
fn the_first_mistake_stays() -> cir::Result<()> {
    let mut module = target(0, 1)?.module()?;
    assert!(module.pointer("nothing", 0, "x", 0).is_err());
    assert!(module.take(entry()?, DefinitionOptions::default()).is_err());
    assert!(module.data("x", b"x", DataOptions::default()).unwrap_err().to_string().contains("'nothing'"));
    assert!(module.compile().unwrap_err().to_string().contains("'nothing'"));
    Ok(())
}

/// Finished for a target that is gone by then, and put in a module of the same.
#[test]
fn finished_for_a_target() -> cir::Result<()> {
    for (level, apart) in [(0, false), (2, false), (2, true)] {
        let (mut f, [n]) = Builder::new("sum", [I64], I64)?;
        f.aim(&target(level, 1)?, apart)?;
        let ((more, []), (end, [])) = (f.block([])?, f.block([])?);
        f.condbr(n, more, end)?;
        f.at(more)?;
        let (one, sum) = (f.iconst(1)?, f.symbol("sum")?);
        let less = f.sub(n, one)?;
        let [rest] = f.call(sum, &[less], [I64])?;
        let all = f.add(n, rest)?;
        f.ret(all)?;
        f.at(end)?;
        let zero = f.iconst(0)?;
        f.ret(zero)?;
        let sum = f.finish()?;
        let mut module = target(level, 1)?.module()?;
        module.add(&sum, DefinitionOptions::default())?;
        let image = module.load(&[], false)?;
        let at = image.find("sum")?.unwrap();
        // SAFETY: it takes a word and gives one.
        assert_eq!(unsafe { std::mem::transmute::<usize, extern "C" fn(i64) -> i64>(at)(100) }, 5050);
        let other = target(2 - level, 1)?.module()?.take(sum, DefinitionOptions::default());
        assert!(other.unwrap_err().to_string().contains("another target"));
    }
    Ok(())
}
