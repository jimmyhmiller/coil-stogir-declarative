//! Targets, modules, artifacts and images. All that is public here is made from cir/module.client.
use super::{ffi, input, text, Builder, Error, Function, Keep, Result, Type};
use std::{
    ffi::CStr,
    mem::ManuallyDrop,
    ops::Deref,
    ptr::{self, NonNull},
    slice,
};

/// SAFETY: a NUL-terminated text that lives as long as what it is said to belong to.
unsafe fn lent<'a>(value: *mut i8) -> &'a str {
    unsafe { CStr::from_ptr(value.cast()) }.to_str().expect("the library's texts are UTF-8")
}

/// A mistake that is ours to free.
fn told(why: *mut i8) -> Error {
    if why.is_null() {
        return Error("the library gave nothing and no reason".into());
    }
    // SAFETY: the entry point gave a text of its own, which nothing uses after this.
    unsafe {
        let error = Error(CStr::from_ptr(why.cast()).to_string_lossy().into_owned());
        ffi::cir_raw_error_free(why);
        error
    }
}

/// SAFETY: null, or a mistake that its handle keeps.
unsafe fn kept(why: *mut i8) -> Result<()> {
    if why.is_null() {
        return Ok(());
    }
    Err(Error(unsafe { CStr::from_ptr(why.cast()) }.to_string_lossy().into_owned()))
}

include!(concat!(env!("OUT_DIR"), "/module.rs"));
