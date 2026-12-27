use std::{env, path::PathBuf, process::Command};

fn main() {
    assert_eq!(
        env::var_os("HOST"),
        env::var_os("TARGET"),
        "CIR builds for the host"
    );
    let out = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    let clients = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .unwrap()
        .to_owned();
    let root = clients.parent().unwrap();
    for input in [
        "Coil.toml",
        "coil",
        "cir",
        "lang",
        "native",
        "adapter",
        "backend",
        "direct",
        "rt",
        "targets",
        "clients/build.py",
        "clients/generate.py",
        "clients/interface.py",
        "clients/c/api.h",
    ] {
        println!("cargo:rerun-if-changed={}", root.join(input).display());
    }
    println!("cargo:rerun-if-env-changed=COIL");
    println!("cargo:rerun-if-env-changed=PYTHON");
    let status = Command::new(env::var_os("PYTHON").unwrap_or_else(|| "python3".into()))
        .arg(clients.join("build.py"))
        .arg("--out")
        .arg(&out)
        .args(env::var_os("CARGO_FEATURE_TARGETS").map(|_| "--targets"))
        .args(env::var_os("COIL").into_iter().flat_map(|coil| ["--coil".into(), coil]))
        .status()
        .expect("could not run the CIR client generator");
    assert!(status.success(), "building the CIR clients failed");
    println!("cargo:rustc-link-search=native={}", out.display());
    println!("cargo:rustc-link-lib=static=cir");
    println!("cargo:rustc-link-lib=m");
}
