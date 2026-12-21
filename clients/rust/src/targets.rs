//! Optional target-aware output for one or more finished functions.
use super::{ffi, Error, Function, Result, TargetSettings};
use std::{
    ffi::{CStr, CString},
    ops::Deref,
    ptr::NonNull,
    slice,
};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Backend {
    Auto,
    Native,
    Llvm,
    Wasm,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Output {
    Object,
    Wasm,
    LlvmIr,
}

/// Select a destination before laying out the program. All strings are copied
/// during resolution. The optional LLVM tools run only for the LLVM route.
#[derive(Clone, Debug)]
pub struct TargetOptions<'a> {
    pub triple: &'a str,
    pub backend: Backend,
    pub output: Output,
    pub cpu: &'a str,
    pub features: &'a str,
    pub llvm_bin: &'a str,
    pub relocation: &'a str,
    pub settings: TargetSettings,
}

impl<'a> TargetOptions<'a> {
    /// Automatic backend selection and a relocatable object, with the same
    /// optimization, memory and timeout defaults as the module API.
    pub fn new(triple: &'a str) -> Self {
        Self {
            triple,
            backend: Backend::Auto,
            output: Output::Object,
            cpu: "",
            features: "",
            llvm_bin: "",
            relocation: "default",
            // SAFETY: a pure constructor returning scalar settings by value.
            settings: unsafe { ffi::cir_raw_target_defaults() },
        }
    }

    pub fn resolve(&self) -> Result<Target> {
        self.resolve_with_strip(false)
    }

    /// Strip private names and fully expanded bodies from standalone Wasm.
    /// Requesting stripping for an object or LLVM IR returns an error.
    pub fn resolve_with_strip(&self, strip: bool) -> Result<Target> {
        let backend = match self.backend {
            Backend::Auto => "auto",
            Backend::Native => "native",
            Backend::Llvm => "llvm",
            Backend::Wasm => "wasm",
        };
        let output = match self.output {
            Output::Object => "object",
            Output::Wasm => "wasm",
            Output::LlvmIr => "llvm-ir",
        };
        let options = [
            self.triple,
            backend,
            output,
            self.cpu,
            self.features,
            self.llvm_bin,
            self.relocation,
        ];
        let strings = options
            .map(CString::new)
            .into_iter()
            .collect::<std::result::Result<Vec<_>, _>>()
            .map_err(|_| Error("target option contains a NUL byte".into()))?;
        let arg = |index: usize| strings[index].as_ptr().cast_mut().cast();
        // SAFETY: the strings live through resolve and the callee copies them.
        // The handle owns the result on both the success and diagnostic paths.
        unsafe {
            let raw = ffi::cir_raw_resolve_with_strip(
                arg(0),
                arg(1),
                arg(2),
                arg(3),
                arg(4),
                arg(5),
                arg(6),
                self.settings,
                strip,
            );
            let target = Target(NonNull::new(raw).ok_or_else(|| Error("missing target".into()))?);
            check(ffi::cir_raw_target_error(raw))?;
            Ok(target)
        }
    }
}

// SAFETY: the pointer must be null or a diagnostic owned by a live handle.
unsafe fn check(message: *mut i8) -> Result<()> {
    if message.is_null() {
        Ok(())
    } else {
        let text = unsafe { CStr::from_ptr(message.cast()) };
        Err(Error(text.to_string_lossy().into_owned()))
    }
}

/// A resolved target can be reused across compilations.
#[derive(Debug)]
pub struct Target(NonNull<ffi::CirTarget>);

impl Drop for Target {
    fn drop(&mut self) {
        // SAFETY: the handle is uniquely owned.
        unsafe { ffi::cir_raw_target_free(self.0.as_ptr()) }
    }
}

impl Target {
    fn info(&self) -> ffi::CirTargetInfo {
        // SAFETY: self owns the handle and the returned strings.
        unsafe { ffi::cir_raw_target_info(self.0.as_ptr()) }
    }

    fn text(&self, field: fn(ffi::CirTargetInfo) -> *mut i8) -> &str {
        // SAFETY: all four text fields refer to NUL-terminated UTF-8 strings
        // in the target's arena. The result borrows self, not the record copy.
        unsafe { CStr::from_ptr(field(self.info()).cast()) }
            .to_str()
            .expect("target metadata is UTF-8")
    }

    pub fn backend(&self) -> &str {
        self.text(|t| t.backend)
    }

    pub fn arch(&self) -> &str {
        self.text(|t| t.arch)
    }

    pub fn abi(&self) -> &str {
        self.text(|t| t.abi)
    }

    pub fn layout(&self) -> &str {
        self.text(|t| t.layout)
    }

    pub fn pointer_bytes(&self) -> usize {
        self.info().pointer_bytes as usize
    }

    pub fn pointer_align(&self) -> usize {
        self.info().pointer_align as usize
    }

    /// LLVM address space of functions. AVR uses 1 for program memory.
    pub fn program_space(&self) -> i64 {
        // SAFETY: self owns the live target. This query only reads its layout.
        unsafe { ffi::cir_raw_program_space(self.0.as_ptr()) }
    }

    pub fn little_endian(&self) -> bool {
        self.info().little_endian
    }

    pub fn llvm_major(&self) -> Option<i64> {
        let major = self.info().llvm_major;
        (major != 0).then_some(major)
    }

    /// Compile a module. Definitions and references are matched by name,
    /// regardless of the order in which each builder interned its symbols.
    pub fn compile(&self, functions: &[&Function]) -> Result<Artifact> {
        let mut handles: Vec<_> = functions.iter().map(|f| f.0.ptr()).collect();
        // SAFETY: every function and the pointer array live across the call.
        // The independently owned artifact copies the result before returning.
        unsafe {
            let raw = ffi::cir_raw_compile_for(
                self.0.as_ptr(),
                handles.as_mut_ptr(),
                handles.len() as i64,
            );
            let artifact =
                Artifact(NonNull::new(raw).ok_or_else(|| Error("missing artifact".into()))?);
            check(ffi::cir_raw_artifact_error(raw))?;
            Ok(artifact)
        }
    }
}

impl Function {
    pub fn compile_for(&self, target: &Target) -> Result<Artifact> {
        target.compile(&[self])
    }
}

/// Owned object, LLVM IR or WebAssembly module. The functions and target may
/// be dropped as soon as compilation returns.
#[derive(Debug)]
pub struct Artifact(NonNull<ffi::CirArtifact>);

impl Drop for Artifact {
    fn drop(&mut self) {
        // SAFETY: the handle is uniquely owned.
        unsafe { ffi::cir_raw_artifact_free(self.0.as_ptr()) }
    }
}

impl Deref for Artifact {
    type Target = [u8];

    fn deref(&self) -> &[u8] {
        // SAFETY: a successful compilation produced a nonempty immutable
        // buffer owned by the artifact, with a length measured in bytes.
        unsafe {
            let handle = self.0.as_ptr();
            slice::from_raw_parts(
                ffi::cir_raw_artifact_data(handle),
                ffi::cir_raw_artifact_size(handle) as usize,
            )
        }
    }
}

impl AsRef<[u8]> for Artifact {
    fn as_ref(&self) -> &[u8] {
        self
    }
}
