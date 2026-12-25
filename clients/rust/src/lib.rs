//! Construct native CIR, print canonical text and compile a host object.
//! Enable the `targets` feature to resolve a destination with `TargetOptions`
//! and emit native or cross-target objects, LLVM IR or WebAssembly.
//!
//! ```
//! use cir::{Builder, Icmp, I64};
//! let (mut f, [a, b]) = Builder::new("max_signed", [I64, I64], I64)?;
//! let (done, [result]) = f.block([I64])?;
//! let gt = f.icmp(Icmp::Sgt, a, b)?;
//! f.condbr(gt, done.with([a]), done.with([b]))?;
//! f.at(done)?;
//! f.ret(result)?;
//! let function = f.finish()?;
//! assert!(function.to_cir().contains("predicate=sgt"));
//! # Ok::<(), cir::Error>(())
//! ```

use std::{
    ffi::{CStr, CString},
    fmt,
    ptr::{self, NonNull},
    slice,
};

mod ffi {
    include!(concat!(env!("OUT_DIR"), "/abi.rs"));
}

#[cfg(feature = "targets")]
mod targets;
#[cfg(feature = "targets")]
pub use ffi::CirTargetSettings as TargetSettings;
#[cfg(feature = "targets")]
pub use targets::{Artifact, Backend, Output, Target, TargetOptions};

pub use ffi::{CirBlock as Block, CirSymbol as Symbol, CirValue as Value};
include!(concat!(env!("OUT_DIR"), "/ops.rs"));

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Error(String);

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.0.fmt(f)
    }
}

impl std::error::Error for Error {}

pub type Result<T> = std::result::Result<T, Error>;

fn c_name(name: &str) -> Result<CString> {
    CString::new(name).map_err(|_| Error("symbol name contains a NUL byte".into()))
}

// Coil declares input pointers without const. Only output buffers explicitly
// passed with as_mut_ptr may be written. No borrowed input survives a call.
fn input<T>(values: &[T]) -> *mut T {
    values.as_ptr().cast_mut()
}

const NO_VALUE: Value = Value { raw: 0 };
const NO_SYMBOL: Symbol = Symbol { raw: 0 };

#[derive(Debug)]
struct Handle(NonNull<ffi::CirBuilder>);

impl Handle {
    fn ptr(&self) -> *mut ffi::CirBuilder {
        self.0.as_ptr()
    }

    fn check(&self) -> Result<()> {
        // SAFETY: the diagnostic is a NUL-terminated string owned by this handle.
        unsafe {
            let message = ffi::cir_raw_error(self.ptr());
            if message.is_null() {
                return Ok(());
            }
            Err(Error(
                CStr::from_ptr(message.cast())
                    .to_string_lossy()
                    .into_owned(),
            ))
        }
    }
}

impl Drop for Handle {
    fn drop(&mut self) {
        // SAFETY: unique ownership moves from Builder to Function at finish.
        unsafe { ffi::cir_raw_free(self.ptr()) }
    }
}

/// A function under construction. The entry block is already selected.
#[derive(Debug)]
pub struct Builder(Handle);

/// A checked native function. All returned strings and bytes borrow its storage.
#[derive(Debug)]
pub struct Function(Handle);

impl Function {
    fn text(&self, sexp: bool) -> &str {
        // SAFETY: each syntax is cached separately in the function's arena.
        let text = unsafe { ffi::cir_raw_text(self.0.ptr(), sexp) };
        assert!(!text.is_null(), "CIR printer could not allocate a string");
        unsafe { CStr::from_ptr(text.cast()) }
            .to_str()
            .expect("CIR printer emitted invalid UTF-8")
    }

    pub fn to_cir(&self) -> &str {
        self.text(false)
    }

    pub fn to_scir(&self) -> &str {
        self.text(true)
    }

    /// Compile a relocatable object for the host. No code is executed.
    pub fn compile(&self) -> Result<&[u8]> {
        let mut size = 0;
        // SAFETY: size points at a writable word. Successful output is cached
        // once and remains allocated until this function is dropped.
        let bytes = unsafe { ffi::cir_raw_object(self.0.ptr(), &mut size) };
        self.0.check()?;
        if bytes.is_null() || size <= 0 {
            return Err(Error("host backend produced an empty object".into()));
        }
        Ok(unsafe { slice::from_raw_parts(bytes, size as usize) })
    }
}

impl fmt::Display for Function {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.to_cir())
    }
}

#[derive(Default, Debug, Copy, Clone)]
pub struct FunctionOptions {
    pub trace_pc: Option<Symbol>,
    pub needs_low: u64,
    pub needs_high: u64,
    pub frame_escapes: bool,
    pub returns_twice: bool,
    pub unkept: bool,
    pub elsewhere: bool,
    pub no_routines: bool,
    pub no_contract: bool,
    pub no_lzcnt: bool,
    pub no_updates: bool,
    pub no_tzcnt: bool,
    pub no_popcnt: bool,
    pub no_rounding: bool,
    /// It takes its room for arguments with it as it returns, as LLVM's tailcc has it.
    pub pops: bool,
    /// The x86-64 this is for has the instructions of FMA.
    pub has_fma: bool,
    pub sse41: bool,
    pub avx: bool,
    pub avx2: bool,
    pub bmi2: bool,
}

impl Builder {
    /// Build a function with positional arguments and a single result, or VOID.
    pub fn new<const N: usize>(
        name: &str,
        args: [Type; N],
        result: Type,
    ) -> Result<(Self, [Value; N])> {
        let returns = [result];
        Self::with_results(name, args, if result == VOID { &[] } else { &returns })
    }

    pub fn with_results<const N: usize>(
        name: &str,
        args: [Type; N],
        results: &[Type],
    ) -> Result<(Self, [Value; N])> {
        let mut f = Self::start(name, results)?;
        let mut values = [NO_VALUE; N];
        for (v, ty) in values.iter_mut().zip(args) {
            *v = f.arg(ty)?;
        }
        Ok((f, values))
    }

    /// Start a dynamic signature. Add each argument before the first instruction.
    pub fn start(name: &str, results: &[Type]) -> Result<Self> {
        let name = c_name(name)?;
        // SAFETY: Type has i64 representation. start copies the input name and types.
        let ptr = unsafe {
            ffi::cir_raw_start(
                SCHEMA_ID,
                name.as_ptr().cast_mut().cast(),
                input(results).cast(),
                results.len() as i64,
            )
        };
        let handle = Handle(
            NonNull::new(ptr).ok_or_else(|| Error("could not allocate CIR builder".into()))?,
        );
        handle.check()?;
        Ok(Self(handle))
    }

    pub fn configure(&mut self, x: FunctionOptions) -> Result<()> {
        let options = ffi::CirFunctionOptions {
            trace_pc: x.trace_pc.unwrap_or(NO_SYMBOL),
            needs_low: x.needs_low,
            needs_high: x.needs_high,
            frame_escapes: x.frame_escapes,
            returns_twice: x.returns_twice,
            unkept: x.unkept,
            elsewhere: x.elsewhere,
            no_routines: x.no_routines,
            no_contract: x.no_contract,
            no_lzcnt: x.no_lzcnt,
            no_updates: x.no_updates,
            no_tzcnt: x.no_tzcnt,
            no_popcnt: x.no_popcnt,
            no_rounding: x.no_rounding,
            pops: x.pops,
            has_fma: x.has_fma,
            sse41: x.sse41,
            avx: x.avx,
            avx2: x.avx2,
            bmi2: x.bmi2,
        };
        unsafe { ffi::cir_raw_configure(self.0.ptr(), options) };
        self.0.check()
    }

    pub fn arg(&mut self, ty: Type) -> Result<Value> {
        self.arg_with(ty, 0, false)
    }

    pub fn arg_with(&mut self, ty: Type, flags: u32, sret: bool) -> Result<Value> {
        let value = unsafe { ffi::cir_raw_arg(self.0.ptr(), ty as i64, flags, sret) };
        self.0.check()?;
        Ok(value)
    }

    pub fn symbol(&mut self, name: &str) -> Result<Symbol> {
        let name = c_name(name)?;
        let symbol = unsafe { ffi::cir_raw_symbol(self.0.ptr(), name.as_ptr().cast_mut().cast()) };
        self.0.check()?;
        Ok(symbol)
    }

    pub fn iconst(&mut self, n: i64) -> Result<Value> {
        self.constant(I64, n as u64, 0)
    }

    fn emit(
        &mut self,
        op: Opcode,
        ty: i64,
        args: &[Value],
        fields: &[u64],
        [volatile, shown]: [bool; 2],
        reference: Option<Value>,
    ) -> Result<Value> {
        // SAFETY: the native implementation validates each function-local
        // handle and copies the borrowed slices before returning.
        let value = unsafe {
            ffi::cir_raw_emit(
                self.0.ptr(),
                op as i64,
                ty,
                input(args),
                args.len() as i64,
                input(fields),
                fields.len() as i64,
                volatile,
                shown,
                reference.unwrap_or(NO_VALUE),
            )
        };
        self.0.check()?;
        Ok(value)
    }

    pub fn finish(self) -> Result<Function> {
        unsafe { ffi::cir_raw_finish(self.0.ptr()) };
        self.0.check()?;
        Ok(Function(self.0))
    }
}

/// A successor and the values to bind to its parameters on this particular path.
#[derive(Debug, Clone)]
pub struct Edge {
    target: Block,
    args: Vec<Value>,
}

impl Block {
    pub fn with(self, args: impl Into<Vec<Value>>) -> Edge {
        Edge {
            target: self,
            args: args.into(),
        }
    }
}

impl From<Block> for Edge {
    fn from(block: Block) -> Self {
        block.with([])
    }
}

impl Edge {
    fn raw(&self, key: u64) -> ffi::CirEdge {
        ffi::CirEdge {
            target: self.target,
            args: input(&self.args),
            count: self.args.len() as i64,
            key,
        }
    }
}

impl Builder {
    /// Reserve a block and all its parameters without moving the insertion point.
    pub fn block<const N: usize>(&mut self, types: [Type; N]) -> Result<(Block, [Value; N])> {
        let b = self.create_block()?;
        let mut values = [NO_VALUE; N];
        for (v, ty) in values.iter_mut().zip(types) {
            *v = self.param(b, ty)?;
        }
        Ok((b, values))
    }

    pub fn create_block(&mut self) -> Result<Block> {
        let block = unsafe { ffi::cir_raw_block(self.0.ptr()) };
        self.0.check()?;
        Ok(block)
    }

    pub fn param(&mut self, block: Block, ty: Type) -> Result<Value> {
        let value = unsafe { ffi::cir_raw_param(self.0.ptr(), block, ty as i64) };
        self.0.check()?;
        Ok(value)
    }

    pub fn at(&mut self, block: Block) -> Result<()> {
        unsafe { ffi::cir_raw_at(self.0.ptr(), block) };
        self.0.check()
    }

    pub fn cold(&mut self, block: Block) -> Result<()> {
        unsafe { ffi::cir_raw_cold(self.0.ptr(), block) };
        self.0.check()
    }

    /// Promise that the address the preceding load or store touches is at a multiple of as many bytes as it touches,
    /// or of a register's if that is less.
    pub fn aligned(&mut self) -> Result<()> {
        unsafe { ffi::cir_raw_aligned(self.0.ptr()) };
        self.0.check()
    }

    /// Certify the preceding ordinary load or store. Bit 0 covers reads,
    /// bit 1 writes. See clients/README.md for the producer's obligations.
    pub fn access(
        &mut self,
        domain: u32,
        group: u32,
        path: u32,
        bytes: u32,
        grants: u32,
    ) -> Result<()> {
        unsafe { ffi::cir_raw_access(self.0.ptr(), domain, group, path, bytes, grants) };
        self.0.check()
    }

    pub fn br(&mut self, dest: impl Into<Edge>) -> Result<()> {
        self.branch(Opcode::Br, NO_VALUE, &dest.into(), &[])
    }

    pub fn condbr(&mut self, cond: Value, yes: impl Into<Edge>, no: impl Into<Edge>) -> Result<()> {
        let no = no.into();
        self.branch(Opcode::Condbr, cond, &yes.into(), &[no.raw(0)])
    }

    /// Attach observations to the preceding conditional branch. Supply a nonzero
    /// site identity and at least one edge count or a hardware sample count.
    pub fn branch_profile(
        &mut self,
        identity: u64,
        yes: u64,
        no: u64,
        misses: u64,
        samples: u64,
    ) -> Result<()> {
        unsafe { ffi::cir_raw_branch_profile(self.0.ptr(), identity, yes, no, misses, samples) };
        self.0.check()
    }

    pub fn switch(
        &mut self,
        selector: Value,
        fallback: impl Into<Edge>,
        cases: &[(u64, Edge)],
    ) -> Result<()> {
        let arms: Vec<_> = cases.iter().map(|(k, e)| e.raw(*k)).collect();
        self.branch(Opcode::Switch, selector, &fallback.into(), &arms)
    }

    fn branch(
        &mut self,
        op: Opcode,
        selector: Value,
        first: &Edge,
        rest: &[ffi::CirEdge],
    ) -> Result<()> {
        // SAFETY: the callers above retain all backing edges through this call.
        unsafe {
            ffi::cir_raw_branch(
                self.0.ptr(),
                op as i64,
                selector,
                first.raw(0),
                input(rest),
                rest.len() as i64,
            )
        };
        self.0.check()
    }

    pub fn ret(&mut self, value: Value) -> Result<()> {
        self.ret_many(&[value])
    }

    pub fn ret_void(&mut self) -> Result<()> {
        self.ret_many(&[])
    }

    pub fn ret_many(&mut self, values: &[Value]) -> Result<()> {
        self.ret_with(values, 0)
    }

    pub fn ret_with(&mut self, values: &[Value], halves: u64) -> Result<()> {
        self.emit(Opcode::Ret, -1, values, &[halves], [false; 2], None)?;
        Ok(())
    }

    /// Set the current source location and mark the next instruction.
    pub fn location(&mut self, loc: u64, marks: u16) -> Result<()> {
        unsafe { ffi::cir_raw_location(self.0.ptr(), loc, marks) };
        self.0.check()
    }

    pub fn said(&mut self, what: u64, of: u64) -> Result<()> {
        self.emit(Opcode::Said, -1, &[], &[what, of], [false; 2], None)?;
        Ok(())
    }

    pub fn said_value(&mut self, what: u64, value: Value, offset: u32) -> Result<()> {
        self.emit(
            Opcode::Said,
            -1,
            &[],
            &[what, offset.into()],
            [false; 2],
            Some(value),
        )?;
        Ok(())
    }
}

/// Either a named symbol or a function pointer held in an i64 value.
#[derive(Debug, Copy, Clone)]
pub enum Callee {
    Direct(Symbol),
    Indirect(Value),
}

impl From<Symbol> for Callee {
    fn from(symbol: Symbol) -> Self {
        Self::Direct(symbol)
    }
}

impl From<Value> for Callee {
    fn from(value: Value) -> Self {
        Self::Indirect(value)
    }
}

#[derive(Default, Debug, Copy, Clone)]
pub struct CallOptions<'a> {
    /// Empty for default passing, otherwise one ABI flag word per argument.
    pub flags: &'a [u32],
    pub action: i64,
}

#[derive(Debug, Copy, Clone)]
pub struct Fixup {
    pub offset: u32,
    pub kind: u32,
    pub symbol: Symbol,
}

#[derive(Default, Debug, Copy, Clone)]
pub struct Shim<'a> {
    pub symbol: Option<Symbol>,
    pub flags: &'a [u32],
    pub clobbers: u64,
    pub code: &'a [u8],
    pub fixes: &'a [Fixup],
    pub throws: bool,
}

/// Inline assembly as LLVM's `call asm` has it.
#[derive(Default, Debug, Copy, Clone)]
pub struct Asm<'a> {
    /// The triple it is for, or this machine.
    pub target: Option<&'a str>,
    pub template: &'a str,
    pub constraints: &'a str,
    /// How many bits of each input are given; empty for all of each.
    pub widths: &'a [u32],
    /// The type of each output that is a value, and how many of its bits are wanted.
    pub outputs: &'a [(Type, u32)],
    /// Intel's syntax, on x86.
    pub intel: bool,
    pub throws: bool,
}

impl Builder {
    pub fn call<const N: usize>(
        &mut self,
        callee: impl Into<Callee>,
        args: &[Value],
        types: [Type; N],
    ) -> Result<[Value; N]> {
        self.call_with(callee, args, types, CallOptions::default())
    }

    pub fn call_with<const N: usize>(
        &mut self,
        callee: impl Into<Callee>,
        args: &[Value],
        types: [Type; N],
        options: CallOptions<'_>,
    ) -> Result<[Value; N]> {
        let mut results = [NO_VALUE; N];
        self.invoke(
            Opcode::Call,
            Some(callee.into()),
            args,
            options,
            (&types, &mut results),
            None,
        )?;
        Ok(results)
    }

    pub fn call_many(
        &mut self,
        callee: impl Into<Callee>,
        args: &[Value],
        types: &[Type],
        options: CallOptions<'_>,
    ) -> Result<Vec<Value>> {
        let mut results = vec![NO_VALUE; types.len()];
        self.invoke(
            Opcode::Call,
            Some(callee.into()),
            args,
            options,
            (types, &mut results),
            None,
        )?;
        Ok(results)
    }

    pub fn tailcall(&mut self, callee: impl Into<Callee>, args: &[Value]) -> Result<()> {
        self.tailcall_with(callee, args, CallOptions::default())
    }

    pub fn tailcall_with(
        &mut self,
        callee: impl Into<Callee>,
        args: &[Value],
        options: CallOptions<'_>,
    ) -> Result<()> {
        self.invoke(
            Opcode::Tailcall,
            Some(callee.into()),
            args,
            options,
            (&[], &mut []),
            None,
        )
    }

    pub fn shimcall<const N: usize>(
        &mut self,
        shim: Shim<'_>,
        args: &[Value],
        returns: [(Type, u8); N],
    ) -> Result<[Value; N]> {
        let mut results = [NO_VALUE; N];
        let types = returns.map(|(ty, _)| ty);
        let registers = returns.map(|(_, reg)| reg);
        let options = CallOptions {
            flags: shim.flags,
            action: 0,
        };
        self.invoke(
            Opcode::Shimcall,
            shim.symbol.map(Callee::Direct),
            args,
            options,
            (&types, &mut results),
            Some((shim, &registers)),
        )?;
        for fix in shim.fixes {
            unsafe { ffi::cir_raw_fix(self.0.ptr(), fix.offset, fix.kind, fix.symbol) };
            self.0.check()?;
        }
        Ok(results)
    }

    /// Inline assembly with LLVM's templates and constraints. Gives the outputs and,
    /// if it may go to other blocks (`!i`), a number to switch on: 0 for what
    /// follows it, 1 for the first of those blocks, and so on.
    pub fn asm(&mut self, asm: Asm<'_>, args: &[Value]) -> Result<(Vec<Value>, Option<Value>)> {
        if !asm.widths.is_empty() && asm.widths.len() != args.len() {
            return Err(Error("expected one width per input of the assembly".into()));
        }
        let text = |s: &str| CString::new(s).map_err(|_| Error("assembly contains a zero byte".into()));
        let target = asm.target.map(text).transpose()?;
        let (template, constraints) = (text(asm.template)?, text(asm.constraints)?);
        let types: Vec<i64> = asm.outputs.iter().map(|&(ty, _)| ty as i64).collect();
        let bits: Vec<i64> = asm.outputs.iter().map(|&(_, bits)| bits.into()).collect();
        let widths: Vec<i64> = asm.widths.iter().map(|&bits| bits.into()).collect();
        let raw = ffi::CirRawAsm {
            target: target.as_ref().map_or(ptr::null_mut(), |t| t.as_ptr().cast_mut().cast()),
            text: template.as_ptr().cast_mut().cast(),
            constraints: constraints.as_ptr().cast_mut().cast(),
            args: input(args),
            widths: if widths.is_empty() { ptr::null_mut() } else { input(&widths) },
            nargs: args.len() as i64,
            types: input(&types),
            bits: input(&bits),
            count: types.len() as i64,
            intel: asm.intel,
            throws: asm.throws,
        };
        let mut out = vec![NO_VALUE; types.len()];
        let mut way = NO_VALUE;
        // SAFETY: the texts and lists live through the call, with their lengths, and
        // there is one writable output per type.
        unsafe { ffi::cir_raw_asm(self.0.ptr(), raw, out.as_mut_ptr(), &mut way) };
        self.0.check()?;
        Ok((out, (way != NO_VALUE).then_some(way)))
    }

    fn invoke(
        &mut self,
        op: Opcode,
        callee: Option<Callee>,
        args: &[Value],
        options: CallOptions<'_>,
        (types, out): (&[Type], &mut [Value]),
        inline: Option<(Shim<'_>, &[u8])>,
    ) -> Result<()> {
        let (symbol, callee) = match callee {
            Some(Callee::Direct(s)) => (s, NO_VALUE),
            Some(Callee::Indirect(v)) => (NO_SYMBOL, v),
            None => (NO_SYMBOL, NO_VALUE),
        };
        let flags = if options.flags.is_empty() {
            ptr::null_mut()
        } else if options.flags.len() == args.len() {
            input(options.flags)
        } else {
            return Err(Error("expected one ABI flag word per call argument".into()));
        };
        let call = ffi::CirCall {
            symbol,
            callee,
            args: input(args),
            count: args.len() as i64,
            flags,
            action: options.action,
        };
        let (shim, registers) = inline.unwrap_or_default();
        assert_eq!(out.len(), types.len());
        if matches!(op, Opcode::Shimcall) {
            assert_eq!(registers.len(), types.len());
        }
        let raw = ffi::CirShim {
            code: input(shim.code),
            length: shim.code.len() as i64,
            registers: input(registers),
            clobbers: shim.clobbers,
            throws: shim.throws,
        };
        // SAFETY: each input is live, the parallel lengths were checked above,
        // and the caller provided one writable output per result type.
        unsafe {
            ffi::cir_raw_call(
                self.0.ptr(),
                op as i64,
                call,
                input(types).cast(),
                types.len() as i64,
                out.as_mut_ptr(),
                raw,
            )
        };
        self.0.check()
    }
}
