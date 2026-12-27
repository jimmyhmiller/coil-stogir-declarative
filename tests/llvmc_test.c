/* Comprehensive end-to-end compatibility test for Stogir's LLVM-C interface.
 * Compiled directly against standard llvm-c headers and linked against
 * either real LLVM or Stogir's Coil-built libLLVM.a for 1:1 parity!
 * Two tests are of Stogir alone: test_jit_level, and test_orc_trackers_and_generators,
 * as a module is compiled when it is added and says then what is wrong. */
#define _GNU_SOURCE
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include <llvm-c/Analysis.h>
#include <llvm-c/BitReader.h>
#include <llvm-c/BitWriter.h>
#include <llvm-c/Core.h>
#include <llvm-c/DebugInfo.h>
#include <llvm-c/Error.h>
#include <llvm-c/ExecutionEngine.h>
#include <llvm-c/IRReader.h>
#include <llvm-c/LLJIT.h>
#include <llvm-c/Linker.h>
#include <llvm-c/Orc.h>
#include <llvm-c/Target.h>
#include <llvm-c/TargetMachine.h>
#include <llvm-c/Transforms/PassBuilder.h>

static int64_t host_callback(int64_t x, int64_t y) {
    return x * 100 + y;
}

static void test_types_and_datalayout(void) {
    LLVMContextRef ctx = LLVMContextCreate();
    LLVMModuleRef mod = LLVMModuleCreateWithNameInContext("types_test", ctx);
    LLVMSetDataLayout(mod, "e-m:o-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-n32:64-S128-Fn32");
    LLVMTargetDataRef td = LLVMGetModuleDataLayout(mod);

    LLVMTypeRef i8 = LLVMInt8TypeInContext(ctx);
    LLVMTypeRef i32 = LLVMInt32TypeInContext(ctx);
    LLVMTypeRef i64 = LLVMInt64TypeInContext(ctx);
    LLVMTypeRef f64 = LLVMDoubleTypeInContext(ctx);
    LLVMTypeRef ptr = LLVMPointerTypeInContext(ctx, 0);

    assert(LLVMGetTypeKind(i32) == LLVMIntegerTypeKind);
    assert(LLVMGetIntTypeWidth(i32) == 32);
    assert(LLVMABISizeOfType(td, i8) == 1);
    assert(LLVMABISizeOfType(td, i32) == 4);
    assert(LLVMABISizeOfType(td, i64) == 8);
    assert(LLVMABISizeOfType(td, f64) == 8);
    assert(LLVMABISizeOfType(td, ptr) == 8);

    /* Named struct { i8, i64, i32 } -> offsets 0, 8, 16; size 24 */
    LLVMTypeRef st = LLVMStructCreateNamed(ctx, "MyStruct");
    assert(LLVMIsOpaqueStruct(st) == 1);
    LLVMTypeRef fields[3] = { i8, i64, i32 };
    LLVMStructSetBody(st, fields, 3, 0);
    assert(LLVMIsOpaqueStruct(st) == 0);
    assert(LLVMCountStructElementTypes(st) == 3);
    assert(LLVMOffsetOfElement(td, st, 0) == 0);
    assert(LLVMOffsetOfElement(td, st, 1) == 8);
    assert(LLVMOffsetOfElement(td, st, 2) == 16);
    assert(LLVMABISizeOfType(td, st) == 24);
    assert(LLVMABIAlignmentOfType(td, st) == 8);

    /* Packed struct <{ i8, i64, i32 }> -> offsets 0, 1, 9; size 13 */
    LLVMTypeRef pst = LLVMStructTypeInContext(ctx, fields, 3, 1);
    assert(LLVMIsPackedStruct(pst) == 1);
    assert(LLVMOffsetOfElement(td, pst, 0) == 0);
    assert(LLVMOffsetOfElement(td, pst, 1) == 1);
    assert(LLVMOffsetOfElement(td, pst, 2) == 9);
    assert(LLVMABISizeOfType(td, pst) == 13);

    LLVMDisposeModule(mod);
    LLVMContextDispose(ctx);
    printf("  [PASS] types & datalayout\n");
}

/* Build a rich module exercising arithmetic, loops/PHI, switches, floats,
 * globals, structs, GEPs, intrinsics, indirect calls, and C library calls. */
static LLVMModuleRef build_test_module(LLVMContextRef ctx) {
    LLVMModuleRef mod = LLVMModuleCreateWithNameInContext("stogir_compat_test", ctx);
    LLVMBuilderRef b = LLVMCreateBuilderInContext(ctx);

    LLVMTypeRef i1 = LLVMInt1TypeInContext(ctx);
    LLVMTypeRef i8 = LLVMInt8TypeInContext(ctx);
    LLVMTypeRef i32 = LLVMInt32TypeInContext(ctx);
    LLVMTypeRef i64 = LLVMInt64TypeInContext(ctx);
    LLVMTypeRef f64 = LLVMDoubleTypeInContext(ctx);
    LLVMTypeRef ptr = LLVMPointerTypeInContext(ctx, 0);
    LLVMTypeRef void_ty = LLVMVoidTypeInContext(ctx);

    /* 1. sum_i64(a, b) = a + b * 3 - (a ^ b) */
    {
        LLVMTypeRef ps[2] = { i64, i64 };
        LLVMTypeRef ft = LLVMFunctionType(i64, ps, 2, 0);
        LLVMValueRef fn = LLVMAddFunction(mod, "arith_test", ft);
        LLVMBasicBlockRef entry = LLVMAppendBasicBlockInContext(ctx, fn, "entry");
        LLVMPositionBuilderAtEnd(b, entry);
        LLVMValueRef a = LLVMGetParam(fn, 0);
        LLVMValueRef bv = LLVMGetParam(fn, 1);
        LLVMValueRef m = LLVMBuildMul(b, bv, LLVMConstInt(i64, 3, 0), "m");
        LLVMValueRef s = LLVMBuildAdd(b, a, m, "s");
        LLVMValueRef x = LLVMBuildXor(b, a, bv, "x");
        LLVMValueRef r = LLVMBuildSub(b, s, x, "r");
        LLVMBuildRet(b, r);
    }

    /* 2. fib_iter(n) using PHI nodes in a loop */
    {
        LLVMTypeRef ps[1] = { i64 };
        LLVMTypeRef ft = LLVMFunctionType(i64, ps, 1, 0);
        LLVMValueRef fn = LLVMAddFunction(mod, "fib_iter", ft);
        LLVMBasicBlockRef entry = LLVMAppendBasicBlockInContext(ctx, fn, "entry");
        LLVMBasicBlockRef loop = LLVMAppendBasicBlockInContext(ctx, fn, "loop");
        LLVMBasicBlockRef exit_bb = LLVMAppendBasicBlockInContext(ctx, fn, "exit");

        LLVMPositionBuilderAtEnd(b, entry);
        LLVMValueRef n = LLVMGetParam(fn, 0);
        LLVMBuildBr(b, loop);

        LLVMPositionBuilderAtEnd(b, loop);
        LLVMValueRef phi_i = LLVMBuildPhi(b, i64, "i");
        LLVMValueRef phi_a = LLVMBuildPhi(b, i64, "a");
        LLVMValueRef phi_b = LLVMBuildPhi(b, i64, "b");
        LLVMValueRef done = LLVMBuildICmp(b, LLVMIntSGE, phi_i, n, "done");
        LLVMBasicBlockRef body = LLVMAppendBasicBlockInContext(ctx, fn, "body");
        LLVMBuildCondBr(b, done, exit_bb, body);

        LLVMPositionBuilderAtEnd(b, body);
        LLVMValueRef next_i = LLVMBuildAdd(b, phi_i, LLVMConstInt(i64, 1, 0), "ni");
        LLVMValueRef next_b = LLVMBuildAdd(b, phi_a, phi_b, "nb");
        LLVMBuildBr(b, loop);

        LLVMValueRef i_vals[2] = { LLVMConstInt(i64, 0, 0), next_i };
        LLVMBasicBlockRef i_bbs[2] = { entry, body };
        LLVMAddIncoming(phi_i, i_vals, i_bbs, 2);

        LLVMValueRef a_vals[2] = { LLVMConstInt(i64, 0, 0), phi_b };
        LLVMAddIncoming(phi_a, a_vals, i_bbs, 2);

        LLVMValueRef b_vals[2] = { LLVMConstInt(i64, 1, 0), next_b };
        LLVMAddIncoming(phi_b, b_vals, i_bbs, 2);

        LLVMPositionBuilderAtEnd(b, exit_bb);
        LLVMBuildRet(b, phi_a);
    }

    /* 3. switch_test(x) */
    {
        LLVMTypeRef ps[1] = { i32 };
        LLVMTypeRef ft = LLVMFunctionType(i32, ps, 1, 0);
        LLVMValueRef fn = LLVMAddFunction(mod, "switch_test", ft);
        LLVMBasicBlockRef entry = LLVMAppendBasicBlockInContext(ctx, fn, "entry");
        LLVMBasicBlockRef c0 = LLVMAppendBasicBlockInContext(ctx, fn, "c0");
        LLVMBasicBlockRef c1 = LLVMAppendBasicBlockInContext(ctx, fn, "c1");
        LLVMBasicBlockRef c2 = LLVMAppendBasicBlockInContext(ctx, fn, "c2");
        LLVMBasicBlockRef def = LLVMAppendBasicBlockInContext(ctx, fn, "def");
        LLVMBasicBlockRef join = LLVMAppendBasicBlockInContext(ctx, fn, "join");

        LLVMPositionBuilderAtEnd(b, entry);
        LLVMValueRef sw = LLVMBuildSwitch(b, LLVMGetParam(fn, 0), def, 3);
        LLVMAddCase(sw, LLVMConstInt(i32, 10, 0), c0);
        LLVMAddCase(sw, LLVMConstInt(i32, 20, 0), c1);
        LLVMAddCase(sw, LLVMConstInt(i32, 30, 0), c2);

        LLVMPositionBuilderAtEnd(b, c0); LLVMBuildBr(b, join);
        LLVMPositionBuilderAtEnd(b, c1); LLVMBuildBr(b, join);
        LLVMPositionBuilderAtEnd(b, c2); LLVMBuildBr(b, join);
        LLVMPositionBuilderAtEnd(b, def); LLVMBuildBr(b, join);

        LLVMPositionBuilderAtEnd(b, join);
        LLVMValueRef res = LLVMBuildPhi(b, i32, "res");
        LLVMValueRef vals[4] = { LLVMConstInt(i32, 111, 0), LLVMConstInt(i32, 222, 0),
                                 LLVMConstInt(i32, 333, 0), LLVMConstInt(i32, -1, 1) };
        LLVMBasicBlockRef bbs[4] = { c0, c1, c2, def };
        LLVMAddIncoming(res, vals, bbs, 4);
        LLVMBuildRet(b, res);
    }

    /* 4. float_test(a, b) = sqrt(a*a + b*b) */
    {
        LLVMTypeRef ps[2] = { f64, f64 };
        LLVMTypeRef ft = LLVMFunctionType(f64, ps, 2, 0);
        LLVMValueRef fn = LLVMAddFunction(mod, "hypot_test", ft);
        LLVMBasicBlockRef entry = LLVMAppendBasicBlockInContext(ctx, fn, "entry");
        LLVMPositionBuilderAtEnd(b, entry);
        LLVMValueRef x = LLVMGetParam(fn, 0);
        LLVMValueRef y = LLVMGetParam(fn, 1);
        LLVMValueRef sum = LLVMBuildFAdd(b, LLVMBuildFMul(b, x, x, "x2"), LLVMBuildFMul(b, y, y, "y2"), "s");
        unsigned sqrt_id = LLVMLookupIntrinsicID("llvm.sqrt", 9);
        LLVMTypeRef ovs[1] = { f64 };
        LLVMValueRef sqrt_fn = LLVMGetIntrinsicDeclaration(mod, sqrt_id, ovs, 1);
        LLVMTypeRef sqrt_ft = LLVMIntrinsicGetType(ctx, sqrt_id, ovs, 1);
        LLVMValueRef args[1] = { sum };
        LLVMValueRef r = LLVMBuildCall2(b, sqrt_ft, sqrt_fn, args, 1, "r");
        LLVMBuildRet(b, r);
    }

    /* 5. Globals + GEP + struct + pointer relocation */
    {
        LLVMTypeRef pair_fields[2] = { i64, i64 };
        LLVMTypeRef pair_ty = LLVMStructTypeInContext(ctx, pair_fields, 2, 0);
        LLVMValueRef g_pair = LLVMAddGlobal(mod, pair_ty, "g_pair");
        LLVMValueRef init_elems[2] = { LLVMConstInt(i64, 40, 0), LLVMConstInt(i64, 2, 0) };
        LLVMSetInitializer(g_pair, LLVMConstStructInContext(ctx, init_elems, 2, 0));

        LLVMValueRef g_ptr = LLVMAddGlobal(mod, ptr, "g_pair_ptr");
        LLVMSetInitializer(g_ptr, g_pair);

        LLVMTypeRef ft = LLVMFunctionType(i64, NULL, 0, 0);
        LLVMValueRef fn = LLVMAddFunction(mod, "global_struct_test", ft);
        LLVMBasicBlockRef entry = LLVMAppendBasicBlockInContext(ctx, fn, "entry");
        LLVMPositionBuilderAtEnd(b, entry);
        LLVMValueRef p = LLVMBuildLoad2(b, ptr, g_ptr, "p");
        LLVMValueRef p0 = LLVMBuildStructGEP2(b, pair_ty, p, 0, "p0");
        LLVMValueRef p1 = LLVMBuildStructGEP2(b, pair_ty, p, 1, "p1");
        LLVMValueRef v0 = LLVMBuildLoad2(b, i64, p0, "v0");
        LLVMValueRef v1 = LLVMBuildLoad2(b, i64, p1, "v1");
        LLVMBuildRet(b, LLVMBuildAdd(b, v0, v1, "sum"));
    }

    /* 6. First-class aggregates + overflow intrinsic */
    {
        LLVMTypeRef ps[2] = { i64, i64 };
        LLVMTypeRef ft = LLVMFunctionType(i64, ps, 2, 0);
        LLVMValueRef fn = LLVMAddFunction(mod, "sadd_overflow_test", ft);
        LLVMBasicBlockRef entry = LLVMAppendBasicBlockInContext(ctx, fn, "entry");
        LLVMPositionBuilderAtEnd(b, entry);
        unsigned id = LLVMLookupIntrinsicID("llvm.sadd.with.overflow", 23);
        LLVMTypeRef ovs[1] = { i64 };
        LLVMValueRef intr = LLVMGetIntrinsicDeclaration(mod, id, ovs, 1);
        LLVMTypeRef intr_ft = LLVMIntrinsicGetType(ctx, id, ovs, 1);
        LLVMValueRef args[2] = { LLVMGetParam(fn, 0), LLVMGetParam(fn, 1) };
        LLVMValueRef tup = LLVMBuildCall2(b, intr_ft, intr, args, 2, "tup");
        LLVMValueRef val = LLVMBuildExtractValue(b, tup, 0, "val");
        LLVMValueRef ov = LLVMBuildExtractValue(b, tup, 1, "ov");
        LLVMValueRef res = LLVMBuildSelect(b, ov, LLVMConstInt(i64, -999, 1), val, "res");
        LLVMBuildRet(b, res);
    }

    /* 7. External C callback (bound via LLVMAddGlobalMapping in JIT) + libc strlen */
    {
        LLVMTypeRef cb_ps[2] = { i64, i64 };
        LLVMTypeRef cb_ft = LLVMFunctionType(i64, cb_ps, 2, 0);
        LLVMValueRef cb_fn = LLVMAddFunction(mod, "host_callback", cb_ft);

        LLVMTypeRef sl_ps[1] = { ptr };
        LLVMTypeRef sl_ft = LLVMFunctionType(i64, sl_ps, 1, 0);
        LLVMValueRef strlen_fn = LLVMAddFunction(mod, "strlen", sl_ft);

        LLVMTypeRef ft = LLVMFunctionType(i64, cb_ps, 2, 0);
        LLVMValueRef fn = LLVMAddFunction(mod, "extern_call_test", ft);
        LLVMBasicBlockRef entry = LLVMAppendBasicBlockInContext(ctx, fn, "entry");
        LLVMPositionBuilderAtEnd(b, entry);
        LLVMValueRef msg = LLVMBuildGlobalStringPtr(b, "hello stogir", "msg");
        LLVMValueRef sl_args[1] = { msg };
        LLVMValueRef sl = LLVMBuildCall2(b, sl_ft, strlen_fn, sl_args, 1, "sl");
        LLVMValueRef cb_args[2] = { LLVMGetParam(fn, 0), LLVMGetParam(fn, 1) };
        LLVMValueRef cb = LLVMBuildCall2(b, cb_ft, cb_fn, cb_args, 2, "cb");
        LLVMBuildRet(b, LLVMBuildAdd(b, sl, cb, "tot"));
    }

    /* 8. Alloca + array indexing loop */
    {
        LLVMTypeRef ps[1] = { i64 };
        LLVMTypeRef ft = LLVMFunctionType(i64, ps, 1, 0);
        LLVMValueRef fn = LLVMAddFunction(mod, "alloca_sum", ft);
        LLVMBasicBlockRef entry = LLVMAppendBasicBlockInContext(ctx, fn, "entry");
        LLVMBasicBlockRef loop = LLVMAppendBasicBlockInContext(ctx, fn, "loop");
        LLVMBasicBlockRef body = LLVMAppendBasicBlockInContext(ctx, fn, "body");
        LLVMBasicBlockRef done = LLVMAppendBasicBlockInContext(ctx, fn, "done");

        LLVMPositionBuilderAtEnd(b, entry);
        LLVMValueRef acc_ptr = LLVMBuildAlloca(b, i64, "acc");
        LLVMBuildStore(b, LLVMConstInt(i64, 0, 0), acc_ptr);
        LLVMValueRef i_ptr = LLVMBuildAlloca(b, i64, "idx");
        LLVMBuildStore(b, LLVMConstInt(i64, 1, 0), i_ptr);
        LLVMBuildBr(b, loop);

        LLVMPositionBuilderAtEnd(b, loop);
        LLVMValueRef cur_i = LLVMBuildLoad2(b, i64, i_ptr, "ci");
        LLVMValueRef cmp = LLVMBuildICmp(b, LLVMIntSLE, cur_i, LLVMGetParam(fn, 0), "cmp");
        LLVMBuildCondBr(b, cmp, body, done);

        LLVMPositionBuilderAtEnd(b, body);
        LLVMValueRef cur_acc = LLVMBuildLoad2(b, i64, acc_ptr, "ca");
        LLVMBuildStore(b, LLVMBuildAdd(b, cur_acc, cur_i, "na"), acc_ptr);
        LLVMBuildStore(b, LLVMBuildAdd(b, cur_i, LLVMConstInt(i64, 1, 0), "ni"), i_ptr);
        LLVMBuildBr(b, loop);

        LLVMPositionBuilderAtEnd(b, done);
        LLVMBuildRet(b, LLVMBuildLoad2(b, i64, acc_ptr, "final"));
    }

    (void)i1; (void)i8; (void)void_ty;
    LLVMDisposeBuilder(b);
    return mod;
}

static void test_mcjit(void) {
    LLVMContextRef ctx = LLVMContextCreate();
    LLVMModuleRef mod = build_test_module(ctx);

    char *err = NULL;
    assert(LLVMVerifyModule(mod, LLVMReturnStatusAction, &err) == 0);
    LLVMDisposeMessage(err);

    char *ir_str = LLVMPrintModuleToString(mod);
    assert(ir_str != NULL && strstr(ir_str, "fib_iter") != NULL);
    LLVMDisposeMessage(ir_str);

    LLVMExecutionEngineRef ee = NULL;
    struct LLVMMCJITCompilerOptions opts;
    LLVMInitializeMCJITCompilerOptions(&opts, sizeof(opts));
    opts.OptLevel = 2;
    assert(LLVMCreateMCJITCompilerForModule(&ee, mod, &opts, sizeof(opts), &err) == 0);

    LLVMValueRef cb_fn = LLVMGetNamedFunction(mod, "host_callback");
    assert(cb_fn != NULL);
    LLVMAddGlobalMapping(ee, cb_fn, (void *)host_callback);

    typedef int64_t (*fn_i64_i64_i64)(int64_t, int64_t);
    typedef int64_t (*fn_i64_i64)(int64_t);
    typedef int32_t (*fn_i32_i32)(int32_t);
    typedef double (*fn_f64_f64_f64)(double, double);
    typedef int64_t (*fn_i64_void)(void);

    fn_i64_i64_i64 arith = (fn_i64_i64_i64)LLVMGetFunctionAddress(ee, "arith_test");
    assert(arith != NULL);
    assert(arith(10, 7) == (10 + 7 * 3 - (10 ^ 7)));

    fn_i64_i64 fib = (fn_i64_i64)LLVMGetFunctionAddress(ee, "fib_iter");
    assert(fib != NULL);
    assert(fib(0) == 0);
    assert(fib(1) == 1);
    assert(fib(10) == 55);
    assert(fib(20) == 6765);

    fn_i32_i32 sw = (fn_i32_i32)LLVMGetFunctionAddress(ee, "switch_test");
    assert(sw(10) == 111);
    assert(sw(20) == 222);
    assert(sw(30) == 333);
    assert(sw(99) == -1);

    fn_f64_f64_f64 hyp = (fn_f64_f64_f64)LLVMGetFunctionAddress(ee, "hypot_test");
    assert(fabs(hyp(3.0, 4.0) - 5.0) < 1e-9);

    fn_i64_void gs = (fn_i64_void)LLVMGetFunctionAddress(ee, "global_struct_test");
    assert(gs() == 42);

    fn_i64_i64_i64 ov = (fn_i64_i64_i64)LLVMGetFunctionAddress(ee, "sadd_overflow_test");
    assert(ov(100, 200) == 300);
    assert(ov(INT64_MAX, 1) == -999);

    fn_i64_i64_i64 ec = (fn_i64_i64_i64)LLVMGetFunctionAddress(ee, "extern_call_test");
    assert(ec(5, 7) == 12 + 507); /* strlen("hello stogir")=12 + host_callback(5,7)=507 */

    fn_i64_i64 asum = (fn_i64_i64)LLVMGetFunctionAddress(ee, "alloca_sum");
    assert(asum(100) == 5050);

    /* Also test LLVMRunFunction with GenericValues */
    LLVMValueRef fib_val = LLVMGetNamedFunction(mod, "fib_iter");
    LLVMGenericValueRef gv_arg = LLVMCreateGenericValueOfInt(LLVMInt64TypeInContext(ctx), 15, 0);
    LLVMGenericValueRef gv_res = LLVMRunFunction(ee, fib_val, 1, &gv_arg);
    assert(LLVMGenericValueToInt(gv_res, 0) == 610);
    LLVMDisposeGenericValue(gv_arg);
    LLVMDisposeGenericValue(gv_res);

    LLVMDisposeExecutionEngine(ee);
    LLVMContextDispose(ctx);
    printf("  [PASS] MCJIT ExecutionEngine (arith, PHI fib, switch, float/sqrt, globals+reloc, overflow, extern+libc, alloca, RunFunction)\n");
}

static void test_orc_lljit(void) {
    LLVMOrcLLJITRef jit = NULL;
    LLVMErrorRef err = LLVMOrcCreateLLJIT(&jit, NULL);
    assert(err == LLVMErrorSuccess);

    LLVMContextRef ctx = LLVMContextCreate();
    LLVMOrcThreadSafeContextRef tsctx = LLVMOrcCreateNewThreadSafeContextFromLLVMContext(ctx);
    LLVMModuleRef mod = LLVMModuleCreateWithNameInContext("orc_mod", ctx);
    LLVMBuilderRef b = LLVMCreateBuilderInContext(ctx);
    LLVMTypeRef i64 = LLVMInt64TypeInContext(ctx);
    LLVMTypeRef ps[2] = { i64, i64 };
    LLVMTypeRef ft = LLVMFunctionType(i64, ps, 2, 0);
    LLVMValueRef fn = LLVMAddFunction(mod, "orc_mul_add", ft);
    LLVMBasicBlockRef bb = LLVMAppendBasicBlockInContext(ctx, fn, "entry");
    LLVMPositionBuilderAtEnd(b, bb);
    LLVMBuildRet(b, LLVMBuildAdd(b, LLVMBuildMul(b, LLVMGetParam(fn, 0), LLVMGetParam(fn, 1), "m"), LLVMConstInt(i64, 7, 0), "r"));
    LLVMDisposeBuilder(b);

    LLVMOrcThreadSafeModuleRef tsm = LLVMOrcCreateNewThreadSafeModule(mod, tsctx);
    LLVMOrcJITDylibRef jd = LLVMOrcLLJITGetMainJITDylib(jit);
    err = LLVMOrcLLJITAddLLVMIRModule(jit, jd, tsm);
    assert(err == LLVMErrorSuccess);

    LLVMOrcExecutorAddress addr = 0;
    err = LLVMOrcLLJITLookup(jit, &addr, "orc_mul_add");
    assert(err == LLVMErrorSuccess && addr != 0);

    typedef int64_t (*fn_t)(int64_t, int64_t);
    fn_t f = (fn_t)addr;
    assert(f(6, 7) == 49);

    LLVMOrcDisposeLLJIT(jit);
    LLVMOrcDisposeThreadSafeContext(tsctx);
    printf("  [PASS] ORC v2 LLJIT\n");
}

/* A module of `name`, which gives what `callee` does and `more`, or only `more`. */
static LLVMOrcThreadSafeModuleRef orc_module(LLVMOrcThreadSafeContextRef tsctx, LLVMContextRef ctx, const char *name,
                                             const char *callee, int64_t more) {
    LLVMModuleRef mod = LLVMModuleCreateWithNameInContext(name, ctx);
    LLVMBuilderRef b = LLVMCreateBuilderInContext(ctx);
    LLVMTypeRef i64 = LLVMInt64TypeInContext(ctx), ft = LLVMFunctionType(i64, NULL, 0, 0);
    LLVMPositionBuilderAtEnd(b, LLVMAppendBasicBlockInContext(ctx, LLVMAddFunction(mod, name, ft), "entry"));
    /* Nobody asks for what is there, so it is not read. */
    LLVMBuildLoad2(b, i64, LLVMConstNull(LLVMPointerTypeInContext(ctx, 0)), "dead");
    LLVMValueRef sum = LLVMConstInt(i64, (uint64_t)more, 1);
    if (callee) sum = LLVMBuildAdd(b, LLVMBuildCall2(b, ft, LLVMAddFunction(mod, callee, ft), NULL, 0, "c"), sum, "s");
    LLVMBuildRet(b, sum);
    LLVMDisposeBuilder(b);
    return LLVMOrcCreateNewThreadSafeModule(mod, tsctx);
}

/* What the symbol gives, -1 if there is none. */
static int64_t orc_ask(LLVMOrcLLJITRef jit, const char *name) {
    LLVMOrcExecutorAddress at = 0;
    LLVMErrorRef err = LLVMOrcLLJITLookup(jit, &at, name);
    if (err) { LLVMConsumeError(err); return -1; }
    return ((int64_t (*)(void))at)();
}

static int64_t from_host(void) { return 400; }
typedef struct { int asked, disposed; } Asked;

static LLVMErrorRef orc_generate(LLVMOrcDefinitionGeneratorRef g, void *ctx, LLVMOrcLookupStateRef *state, LLVMOrcLookupKind kind,
                                 LLVMOrcJITDylibRef jd, LLVMOrcJITDylibLookupFlags flags, LLVMOrcCLookupSet set, size_t n) {
    ((Asked *)ctx)->asked++;
    for (size_t i = 0; i < n; i++) {
        const char *name = LLVMOrcSymbolStringPoolEntryStr(set[i].Name);
        if (strstr(name, "refused_name")) return LLVMCreateStringError("the host refuses");
        if (!strstr(name, "only_the_host_has")) continue;
        LLVMOrcRetainSymbolStringPoolEntry(set[i].Name);
        LLVMOrcCSymbolMapPair pair = { set[i].Name, { (LLVMOrcExecutorAddress)from_host, { LLVMJITSymbolGenericFlagsExported, 0 } } };
        LLVMErrorRef err = LLVMOrcJITDylibDefine(jd, LLVMOrcAbsoluteSymbols(&pair, 1));
        if (err) return err;
    }
    return LLVMErrorSuccess;
}
static void orc_disposed(void *ctx) { ((Asked *)ctx)->disposed++; }

/* STOGIR_JIT_LEVEL is the level whatever the program asks for, and what is no level is refused. */
static void test_jit_level(void) {
    const char *levels[] = { "0", "1", "2", "fast" };
    const char *before = getenv("STOGIR_JIT_LEVEL");
    char *kept = before ? strdup(before) : NULL;
    for (int i = 0; i < 4; i++) {
        setenv("STOGIR_JIT_LEVEL", levels[i], 1);
        LLVMContextRef ctx = LLVMContextCreate();
        LLVMTypeRef i64 = LLVMInt64TypeInContext(ctx);
        LLVMModuleRef mod = LLVMModuleCreateWithNameInContext("level", ctx);
        LLVMBuilderRef b = LLVMCreateBuilderInContext(ctx);
        LLVMPositionBuilderAtEnd(b, LLVMAppendBasicBlockInContext(ctx, LLVMAddFunction(mod, "level_fn", LLVMFunctionType(i64, NULL, 0, 0)), "entry"));
        LLVMBuildRet(b, LLVMConstInt(i64, 11, 0));
        LLVMDisposeBuilder(b);
        LLVMExecutionEngineRef ee = NULL;
        char *message = NULL;
        int bad = LLVMCreateExecutionEngineForModule(&ee, mod, &message);
        if (i < 3) {
            assert(!bad && ((int64_t (*)(void))LLVMGetFunctionAddress(ee, "level_fn"))() == 11);
            LLVMDisposeExecutionEngine(ee);
        } else {
            assert(bad && strstr(message, "STOGIR_JIT_LEVEL must be 0, 1 or 2"));
            LLVMDisposeMessage(message);
        }
        LLVMContextDispose(ctx);
    }
    if (kept) setenv("STOGIR_JIT_LEVEL", kept, 1); else unsetenv("STOGIR_JIT_LEVEL");
    free(kept);
    printf("  [PASS] STOGIR_JIT_LEVEL\n");
}

static void test_orc_trackers_and_generators(void) {
    LLVMOrcLLJITRef jit = NULL;
    assert(!LLVMOrcCreateLLJIT(&jit, NULL));
    LLVMContextRef ctx = LLVMContextCreate();
    LLVMOrcThreadSafeContextRef tsctx = LLVMOrcCreateNewThreadSafeContextFromLLVMContext(ctx);
    LLVMOrcJITDylibRef jd = LLVMOrcLLJITGetMainJITDylib(jit);

    /* What was loaded for one tracker goes with it, and nothing else does. */
    LLVMOrcResourceTrackerRef one = LLVMOrcJITDylibCreateResourceTracker(jd), two = LLVMOrcJITDylibCreateResourceTracker(jd);
    assert(!LLVMOrcLLJITAddLLVMIRModuleWithRT(jit, one, orc_module(tsctx, ctx, "tracked_a", NULL, 10)));
    assert(!LLVMOrcLLJITAddLLVMIRModuleWithRT(jit, two, orc_module(tsctx, ctx, "tracked_b", NULL, 20)));
    assert(!LLVMOrcLLJITAddLLVMIRModule(jit, jd, orc_module(tsctx, ctx, "tracked_c", NULL, 30)));
    assert(orc_ask(jit, "tracked_a") == 10 && orc_ask(jit, "tracked_b") == 20 && orc_ask(jit, "tracked_c") == 30);
    assert(!LLVMOrcResourceTrackerRemove(one));
    assert(orc_ask(jit, "tracked_a") == -1 && orc_ask(jit, "tracked_b") == 20 && orc_ask(jit, "tracked_c") == 30);
    assert(!LLVMOrcLLJITAddLLVMIRModuleWithRT(jit, one, orc_module(tsctx, ctx, "tracked_a", "tracked_b", 1)));
    assert(orc_ask(jit, "tracked_a") == 21);

    /* What is handed over goes with the other, and what the dylib itself has with its own. */
    LLVMOrcResourceTrackerTransferTo(one, two);
    assert(!LLVMOrcResourceTrackerRemove(one));
    assert(orc_ask(jit, "tracked_a") == 21);
    assert(!LLVMOrcResourceTrackerRemove(two));
    assert(orc_ask(jit, "tracked_a") == -1 && orc_ask(jit, "tracked_b") == -1 && orc_ask(jit, "tracked_c") == 30);
    LLVMOrcResourceTrackerRef own = LLVMOrcJITDylibGetDefaultResourceTracker(jd);
    assert(!LLVMOrcResourceTrackerRemove(own));
    assert(orc_ask(jit, "tracked_c") == -1);
    LLVMOrcReleaseResourceTracker(one);
    LLVMOrcReleaseResourceTracker(two);
    LLVMOrcReleaseResourceTracker(own);

    /* The program is asked for what nothing has, and what it says is wrong is in the error. */
    Asked asked = { 0, 0 }, unused = { 0, 0 };
    LLVMOrcDisposeDefinitionGenerator(LLVMOrcCreateCustomCAPIDefinitionGenerator(orc_generate, &unused, orc_disposed));
    assert(unused.disposed == 1);
    LLVMOrcJITDylibAddGenerator(jd, LLVMOrcCreateCustomCAPIDefinitionGenerator(orc_generate, &asked, orc_disposed));
    assert(!LLVMOrcLLJITAddLLVMIRModule(jit, jd, orc_module(tsctx, ctx, "asks_host", "only_the_host_has", 5)));
    assert(asked.asked == 1 && orc_ask(jit, "asks_host") == 405);
    assert(orc_ask(jit, "only_the_host_has") == 400 && asked.asked == 1);
    LLVMErrorRef err = LLVMOrcLLJITAddLLVMIRModule(jit, jd, orc_module(tsctx, ctx, "asks_too_much", "refused_name", 0));
    assert(err);
    char *message = LLVMGetErrorMessage(err);
    assert(strstr(message, "refused_name") && strstr(message, "the host refuses"));
    LLVMDisposeErrorMessage(message);
    LLVMOrcExecutorAddress at = 0;
    err = LLVMOrcLLJITLookup(jit, &at, "refused_name");
    assert(err);
    message = LLVMGetErrorMessage(err);
    assert(strstr(message, "refused_name") && strstr(message, "the host refuses"));
    LLVMDisposeErrorMessage(message);
    err = LLVMOrcLLJITAddLLVMIRModule(jit, jd, orc_module(tsctx, ctx, "asks_nobody", "nobody_has_this", 0));
    assert(err);
    message = LLVMGetErrorMessage(err);
    assert(strstr(message, "nobody_has_this") && !strstr(message, "the host refuses"));
    LLVMDisposeErrorMessage(message);

    assert(asked.disposed == 0);
    LLVMOrcDisposeLLJIT(jit);
    assert(asked.disposed == 1);
    LLVMOrcDisposeThreadSafeContext(tsctx);
    printf("  [PASS] ORC resource trackers, definition generators and unused loads\n");
}

/* A thread's own number, one more each time it is asked. */
static void add_thread_local(LLVMModuleRef mod, LLVMContextRef ctx) {
    LLVMBuilderRef b = LLVMCreateBuilderInContext(ctx);
    LLVMTypeRef word = LLVMInt64TypeInContext(ctx);
    LLVMValueRef own = LLVMAddGlobal(mod, word, "own_number");
    LLVMSetInitializer(own, LLVMConstInt(word, 40, 0));
    LLVMSetThreadLocal(own, 1);
    LLVMValueRef fn = LLVMAddFunction(mod, "thread_next", LLVMFunctionType(word, NULL, 0, 0));
    LLVMPositionBuilderAtEnd(b, LLVMAppendBasicBlockInContext(ctx, fn, "entry"));
    LLVMValueRef next = LLVMBuildAdd(b, LLVMBuildLoad2(b, word, own, ""), LLVMConstInt(word, 1, 0), "");
    LLVMBuildStore(b, next, own);
    LLVMBuildRet(b, next);
    LLVMDisposeBuilder(b);
}

static void test_aot_object_emission(const char *obj_path) {
    LLVMContextRef ctx = LLVMContextCreate();
    LLVMModuleRef mod = build_test_module(ctx);
    add_thread_local(mod, ctx);

    char *triple = LLVMGetDefaultTargetTriple();
    LLVMTargetRef target = NULL;
    char *err = NULL;
    assert(LLVMGetTargetFromTriple(triple, &target, &err) == 0);

    LLVMTargetMachineRef tm = LLVMCreateTargetMachine(
        target, triple, "generic", "",
        LLVMCodeGenLevelDefault, LLVMRelocPIC, LLVMCodeModelDefault);
    assert(tm != NULL);

    /* Run new PassBuilder pipeline */
    LLVMPassBuilderOptionsRef pb_opts = LLVMCreatePassBuilderOptions();
    LLVMErrorRef perr = LLVMRunPasses(mod, "default<O2>", tm, pb_opts);
    assert(perr == LLVMErrorSuccess);
    LLVMDisposePassBuilderOptions(pb_opts);

    /* Emit object file */
    if (LLVMTargetMachineEmitToFile(tm, mod, obj_path, LLVMObjectFile, &err) != 0) {
        fprintf(stderr, "EmitToFile failed: %s\n", err ? err : "(null)");
        abort();
    }

    /* Also emit to memory buffer and verify non-empty */
    LLVMMemoryBufferRef mb = NULL;
    assert(LLVMTargetMachineEmitToMemoryBuffer(tm, mod, LLVMObjectFile, &err, &mb) == 0);
    assert(mb != NULL && LLVMGetBufferSize(mb) > 64);
    LLVMDisposeMemoryBuffer(mb);

    LLVMDisposeTargetMachine(tm);
    LLVMDisposeMessage(triple);
    LLVMDisposeModule(mod);
    LLVMContextDispose(ctx);
    printf("  [PASS] AOT Object Emission (%s)\n", obj_path);
}

static void test_ir_parser(void) {
    LLVMContextRef ctx = LLVMContextCreate();
    LLVMModuleRef orig = build_test_module(ctx);

    char *ir_text = LLVMPrintModuleToString(orig);
    assert(ir_text != NULL && strlen(ir_text) > 100);
    LLVMDisposeModule(orig);

    /* Parse with LLVMParseIRInContext2 (caller retains MemBuf ownership) */
    LLVMMemoryBufferRef mb2 = LLVMCreateMemoryBufferWithMemoryRangeCopy(ir_text, strlen(ir_text), "rt2.ll");
    LLVMModuleRef mod2 = NULL;
    char *err = NULL;
    if (LLVMParseIRInContext2(ctx, mb2, &mod2, &err) != 0) {
        fprintf(stderr, "LLVMParseIRInContext2 failed: %s\n", err ? err : "(null)");
        abort();
    }
    assert(mod2 != NULL);
    LLVMDisposeMemoryBuffer(mb2);
    LLVMDisposeModule(mod2);

    /* Parse with LLVMParseIRInContext (consumes MemBuf) and execute via MCJIT */
    LLVMMemoryBufferRef mb = LLVMCreateMemoryBufferWithMemoryRangeCopy(ir_text, strlen(ir_text), "rt.ll");
    LLVMDisposeMessage(ir_text);
    LLVMModuleRef mod = NULL;
    if (LLVMParseIRInContext(ctx, mb, &mod, &err) != 0) {
        fprintf(stderr, "LLVMParseIRInContext failed: %s\n", err ? err : "(null)");
        abort();
    }
    assert(mod != NULL);

    LLVMExecutionEngineRef ee = NULL;
    struct LLVMMCJITCompilerOptions opts;
    LLVMInitializeMCJITCompilerOptions(&opts, sizeof(opts));
    opts.OptLevel = 1;
    assert(LLVMCreateMCJITCompilerForModule(&ee, mod, &opts, sizeof(opts), &err) == 0);
    LLVMValueRef cb_fn = LLVMGetNamedFunction(mod, "host_callback");
    if (cb_fn) LLVMAddGlobalMapping(ee, cb_fn, (void *)host_callback);

    typedef int64_t (*fn_i64_i64_i64)(int64_t, int64_t);
    typedef int64_t (*fn_i64_i64)(int64_t);
    typedef int32_t (*fn_i32_i32)(int32_t);
    fn_i64_i64_i64 arith = (fn_i64_i64_i64)LLVMGetFunctionAddress(ee, "arith_test");
    fn_i64_i64 fib = (fn_i64_i64)LLVMGetFunctionAddress(ee, "fib_iter");
    fn_i32_i32 sw = (fn_i32_i32)LLVMGetFunctionAddress(ee, "switch_test");
    assert(arith && fib && sw);
    assert(arith(10, 7) == (10 + 7 * 3 - (10 ^ 7)));
    assert(fib(10) == 55);
    assert(sw(20) == 222);
    assert(sw(99) == -1);
    LLVMDisposeExecutionEngine(ee);

    /* Binary LLVM bitcode (.bc): define i64 @bc_add(i64 %0, i64 %1) { add; ret } */
    static const unsigned char valid_bc[96] = {
        0x42, 0x43, 0xc0, 0xde, 0x21, 0x0c, 0x00, 0x00, 0x10, 0x00, 0x00, 0x00, 0x0b, 0x02, 0x21, 0x11,
        0x03, 0x00, 0x00, 0x00, 0x03, 0x00, 0x00, 0x00, 0x0b, 0x02, 0x61, 0x47, 0x00, 0x0a, 0xab, 0x08,
        0x00, 0x00, 0x00, 0x00, 0x43, 0x22, 0xc0, 0x08, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
        0x00, 0x00, 0x20, 0x0c, 0x03, 0x00, 0x00, 0x00, 0x03, 0x00, 0x00, 0x00, 0x0b, 0x82, 0x60, 0xc2,
        0x20, 0x04, 0xc0, 0x94, 0x20, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x5d, 0x0c, 0x00, 0x00,
        0x03, 0x00, 0x00, 0x00, 0x0b, 0x0c, 0x71, 0x18, 0x87, 0x5f, 0x08, 0x07, 0x72, 0x20, 0x07, 0x00,
    };
    LLVMMemoryBufferRef mb_bc = LLVMCreateMemoryBufferWithMemoryRangeCopy((const char *)valid_bc, sizeof(valid_bc), "ok.bc");
    LLVMModuleRef mod_bc = NULL;
    assert(LLVMParseBitcodeInContext2(ctx, mb_bc, &mod_bc) == 0 && mod_bc != NULL);
    LLVMExecutionEngineRef ee_bc = NULL;
    assert(LLVMCreateMCJITCompilerForModule(&ee_bc, mod_bc, NULL, 0, &err) == 0);
    fn_i64_i64_i64 bc_add = (fn_i64_i64_i64)LLVMGetFunctionAddress(ee_bc, "bc_add");
    assert(bc_add != NULL && bc_add(19, 23) == 42);
    LLVMDisposeExecutionEngine(ee_bc);

    /* Also verify LLVMParseIRInContext2 auto-detects binary bitcode */
    LLVMModuleRef mod_bc2 = NULL;
    char *bc_err = NULL;
    assert(LLVMParseIRInContext2(ctx, mb_bc, &mod_bc2, &bc_err) == 0 && mod_bc2 != NULL);
    LLVMDisposeModule(mod_bc2);
    LLVMDisposeMemoryBuffer(mb_bc);

    /* Invalid bitcode header returns an error */
    const unsigned char bad_bc[4] = { 'N', 'O', 'P', 'E' };
    LLVMMemoryBufferRef mb_bad = LLVMCreateMemoryBufferWithMemoryRangeCopy((const char *)bad_bc, 4, "bad.bc");
    LLVMModuleRef mod_bad = NULL;
    assert(LLVMParseBitcodeInContext(ctx, mb_bad, &mod_bad, &bc_err) != 0);
    assert(bc_err != NULL && strlen(bc_err) > 0);
    LLVMDisposeMessage(bc_err);
    LLVMDisposeMemoryBuffer(mb_bad);

    LLVMContextDispose(ctx);
    printf("  [PASS] IRReader + BitReader (textual .ll & binary .bc -> MCJIT)\n");
}

/* Lanes all shifted by one number, of every width, and what is known of vectors as they are built. */
static void test_vector_shifts(void) {
    LLVMContextRef ctx = LLVMContextCreate();
    LLVMModuleRef mod = LLVMModuleCreateWithNameInContext("shifts", ctx);
    LLVMBuilderRef b = LLVMCreateBuilderInContext(ctx);
    LLVMTypeRef ptr = LLVMPointerTypeInContext(ctx, 0);
    LLVMTypeRef params[2] = { ptr, ptr };
    static const char *kinds[3] = { "shl", "lshr", "ashr" };
    char name[32];
    for (unsigned bits = 8; bits <= 64; bits *= 2) {
        LLVMTypeRef lane = LLVMIntTypeInContext(ctx, bits), vec = LLVMVectorType(lane, 128 / bits);
        for (unsigned by = 0; by < bits; by++) for (int k = 0; k < 3; k++) {
            LLVMValueRef counts[16], most[16];
            for (unsigned i = 0; i < 128 / bits; i++) { counts[i] = LLVMConstInt(lane, by, 0); most[i] = LLVMConstInt(lane, bits - 1, 0); }
            LLVMValueRef n = LLVMConstVector(counts, 128 / bits), limit = LLVMConstVector(most, 128 / bits);
            snprintf(name, sizeof name, "%s_%u_%u", kinds[k], bits, by);
            LLVMValueRef fn = LLVMAddFunction(mod, name, LLVMFunctionType(LLVMVoidTypeInContext(ctx), params, 2, 0));
            LLVMPositionBuilderAtEnd(b, LLVMAppendBasicBlockInContext(ctx, fn, "entry"));
            LLVMValueRef x = LLVMBuildLoad2(b, vec, LLVMGetParam(fn, 1), "");
            LLVMSetAlignment(x, 1);
            LLVMValueRef r = k == 0 ? LLVMBuildShl(b, x, n, "") : k == 1 ? LLVMBuildLShr(b, x, n, "") : LLVMBuildAShr(b, x, n, "");
            LLVMValueRef fits = LLVMBuildICmp(b, LLVMIntULE, n, limit, "");
            assert(LLVMIsConstant(fits));
            LLVMValueRef all = LLVMBuildSelect(b, fits, r, x, "");
            assert(all == r && LLVMBuildSelect(b, LLVMBuildICmp(b, LLVMIntUGT, n, limit, ""), r, x, "") == x);
            LLVMSetAlignment(LLVMBuildStore(b, all, LLVMGetParam(fn, 0)), 1);
            LLVMBuildRetVoid(b);
        }
    }
    LLVMExecutionEngineRef ee;
    char *err = NULL;
    assert(LLVMCreateExecutionEngineForModule(&ee, mod, &err) == 0);
    unsigned char in[16], out[16];
    for (int i = 0; i < 16; i++) in[i] = (unsigned char)(i * 151 + 200);
    for (unsigned bits = 8; bits <= 64; bits *= 2) for (unsigned by = 0; by < bits; by++) for (int k = 0; k < 3; k++) {
        snprintf(name, sizeof name, "%s_%u_%u", kinds[k], bits, by);
        void (*f)(void *, const void *) = (void (*)(void *, const void *))LLVMGetFunctionAddress(ee, name);
        assert(f != NULL);
        f(out, in);
        uint64_t mask = bits == 64 ? ~0ull : (1ull << bits) - 1;
        for (unsigned at = 0; at < 16; at += bits / 8) {
            uint64_t x = 0, got = 0;
            memcpy(&x, in + at, bits / 8);
            memcpy(&got, out + at, bits / 8);
            uint64_t sign = x >> (bits - 1) & 1 ? ~mask : 0;
            uint64_t want = k == 0 ? x << by : x >> by;
            if (k == 2) want = (uint64_t)((int64_t)(x | sign) >> by);
            assert(got == (want & mask));
        }
    }
    LLVMDisposeExecutionEngine(ee);
    LLVMDisposeBuilder(b);
    LLVMContextDispose(ctx);
    printf("  [PASS] Vector shifts by one number, and folding of known lanes\n");
}

/* The sum, the least and the most of a register's lanes, of each width, against a loop over them. */
static void test_vector_reductions(void) {
    LLVMContextRef ctx = LLVMContextCreate();
    LLVMModuleRef mod = LLVMModuleCreateWithNameInContext("reductions", ctx);
    LLVMBuilderRef b = LLVMCreateBuilderInContext(ctx);
    LLVMTypeRef ptr = LLVMPointerTypeInContext(ctx, 0);
    static const char *const kinds[] = {"add", "umin", "umax", "smin", "smax"};
    char name[64];
    for (unsigned bits = 8; bits <= 64; bits *= 2) for (int k = 0; k < 5; k++) {
        LLVMTypeRef el = LLVMIntTypeInContext(ctx, bits), vec = LLVMVectorType(el, 128 / bits);
        LLVMTypeRef fty = LLVMFunctionType(el, &ptr, 1, 0), rty = LLVMFunctionType(el, &vec, 1, 0);
        snprintf(name, sizeof name, "llvm.vector.reduce.%s.v%ui%u", kinds[k], 128 / bits, bits);
        LLVMValueRef reduce = LLVMAddFunction(mod, name, rty);
        snprintf(name, sizeof name, "%s_%u", kinds[k], bits);
        LLVMValueRef f = LLVMAddFunction(mod, name, fty);
        LLVMPositionBuilderAtEnd(b, LLVMAppendBasicBlockInContext(ctx, f, "entry"));
        LLVMValueRef x = LLVMBuildLoad2(b, vec, LLVMGetParam(f, 0), "x");
        LLVMSetAlignment(x, 1);
        LLVMBuildRet(b, LLVMBuildCall2(b, rty, reduce, &x, 1, "r"));
    }
    LLVMExecutionEngineRef ee = NULL;
    char *err = NULL;
    assert(LLVMCreateExecutionEngineForModule(&ee, mod, &err) == 0);
    uint64_t state = 88172645463325252ull;
    for (unsigned bits = 8; bits <= 64; bits *= 2) for (int k = 0; k < 5; k++) {
        snprintf(name, sizeof name, "%s_%u", kinds[k], bits);
        uint64_t (*f)(const void *) = (uint64_t (*)(const void *))LLVMGetFunctionAddress(ee, name);
        assert(f != NULL);
        uint64_t mask = bits == 64 ? ~0ull : (1ull << bits) - 1, top = 1ull << (bits - 1);
        for (int round = 0; round < 200; round++) {
            uint64_t in[2];
            for (int i = 0; i < 2; i++) { state ^= state << 13; state ^= state >> 7; state ^= state << 17; in[i] = state; }
            uint64_t want = 0;
            for (unsigned at = 0; at < 16; at += bits / 8) {
                uint64_t x = 0;
                memcpy(&x, (const char *)in + at, bits / 8);
                /* (With its top bit flipped, a number with a sign is in the order of those without.) */
                uint64_t flip = k >= 3 ? top : 0, a = x ^ flip, w = want ^ flip;
                if (at == 0) want = x;
                else if (k == 0) want = (want + x) & mask;
                else if (k % 2 ? a < w : a > w) want = x;
            }
            assert((f(in) & mask) == want);
        }
    }
    LLVMDisposeExecutionEngine(ee);
    LLVMDisposeBuilder(b);
    LLVMContextDispose(ctx);
    printf("  [PASS] Vector reductions\n");
}

/* Intrinsics that do to each lane what they do to a number; lanes of constants; records of floats across a call. */
static double weighed(double *at) { return at[0] + 10 * at[1] + 100 * at[2]; }
typedef struct { double x, y, z; } Three;
static Three host_three(Three v) { Three r = { weighed(&v.x), v.z, v.x }; return r; }
static void test_lane_wise(void) {
    LLVMContextRef ctx = LLVMContextCreate();
    LLVMModuleRef mod = LLVMModuleCreateWithNameInContext("lanes", ctx);
    LLVMBuilderRef b = LLVMCreateBuilderInContext(ctx);
    LLVMTypeRef ptr = LLVMPointerTypeInContext(ctx, 0), none = LLVMVoidTypeInContext(ctx), i1 = LLVMInt1TypeInContext(ctx);
    LLVMTypeRef params[3] = { ptr, ptr, ptr };
    static const char *const kinds[] = {"umin", "umax", "smin", "smax", "abs", "uadd.sat", "ctpop", "usub.sat", "sadd.sat", "ssub.sat"};
    char name[64];
    for (unsigned bits = 8; bits <= 64; bits *= 2) for (int k = 0; k < 10; k++) {
        LLVMTypeRef vec = LLVMVectorType(LLVMIntTypeInContext(ctx, bits), 128 / bits), two[2] = { vec, k == 4 ? i1 : vec };
        LLVMTypeRef fty = LLVMFunctionType(vec, two, k == 6 ? 1 : 2, 0);
        snprintf(name, sizeof name, "llvm.%s.v%ui%u", kinds[k], 128 / bits, bits);
        LLVMValueRef op = LLVMAddFunction(mod, name, fty);
        snprintf(name, sizeof name, "%s_%u", kinds[k], bits);
        LLVMValueRef f = LLVMAddFunction(mod, name, LLVMFunctionType(none, params, 3, 0));
        LLVMPositionBuilderAtEnd(b, LLVMAppendBasicBlockInContext(ctx, f, "entry"));
        LLVMValueRef x = LLVMBuildLoad2(b, vec, LLVMGetParam(f, 1), ""), y = LLVMBuildLoad2(b, vec, LLVMGetParam(f, 2), "");
        LLVMSetAlignment(x, 1); LLVMSetAlignment(y, 1);
        LLVMValueRef args[2] = { x, k == 4 ? LLVMConstInt(i1, 0, 0) : y };
        LLVMSetAlignment(LLVMBuildStore(b, LLVMBuildCall2(b, fty, op, args, k == 6 ? 1 : 2, ""), LLVMGetParam(f, 0)), 1);
        LLVMBuildRetVoid(b);
    }
    /* [3 x double] in and out, to a function of C that takes a record of three. */
    LLVMTypeRef three = LLVMArrayType2(LLVMDoubleTypeInContext(ctx), 3), tty = LLVMFunctionType(three, &three, 1, 0);
    LLVMValueRef host = LLVMAddFunction(mod, "host_three", tty), f = LLVMAddFunction(mod, "through", LLVMFunctionType(none, params, 2, 0));
    LLVMPositionBuilderAtEnd(b, LLVMAppendBasicBlockInContext(ctx, f, "entry"));
    LLVMValueRef v = LLVMBuildLoad2(b, three, LLVMGetParam(f, 1), "");
    LLVMBuildStore(b, LLVMBuildCall2(b, tty, host, &v, 1, ""), LLVMGetParam(f, 0));
    LLVMBuildRetVoid(b);
    /* Constants: a lane spread by a shuffle, one put in, one taken out, and those of nothing and of no number. */
    LLVMTypeRef i32 = LLVMInt32TypeInContext(ctx);
    LLVMValueRef seven = LLVMConstInt(i32, 7, 0), one = LLVMConstVector(&seven, 1), zeros = LLVMConstNull(LLVMVectorType(i32, 4));
    LLVMValueRef all = LLVMConstShuffleVector(one, LLVMGetPoison(LLVMTypeOf(one)), zeros);
    for (unsigned i = 0; i < 4; i++) assert(LLVMConstIntGetZExtValue(LLVMGetAggregateElement(all, i)) == 7);
    assert(LLVMGetAggregateElement(all, 4) == NULL);
    assert(LLVMConstIntGetZExtValue(LLVMGetAggregateElement(zeros, 3)) == 0 && LLVMIsPoison(LLVMGetAggregateElement(LLVMGetPoison(LLVMTypeOf(all)), 1)));
    LLVMBool lost;
    LLVMValueRef minus = LLVMBuildFNeg(b, LLVMConstReal(LLVMDoubleTypeInContext(ctx), 0.0), "");
    assert(signbit(LLVMConstRealGetDouble(minus, &lost)));
    LLVMExecutionEngineRef ee = NULL;
    char *err = NULL;
    assert(LLVMCreateExecutionEngineForModule(&ee, mod, &err) == 0);
    LLVMAddGlobalMapping(ee, host, (void *)host_three);
    uint64_t state = 88172645463325252ull;
    for (unsigned bits = 8; bits <= 64; bits *= 2) for (int k = 0; k < 10; k++) {
        snprintf(name, sizeof name, "%s_%u", kinds[k], bits);
        void (*g)(void *, const void *, const void *) = (void (*)(void *, const void *, const void *))LLVMGetFunctionAddress(ee, name);
        assert(g != NULL);
        uint64_t mask = bits == 64 ? ~0ull : (1ull << bits) - 1, top = 1ull << (bits - 1);
        for (int round = 0; round < 100; round++) {
            uint64_t in[4], out[2];
            for (int i = 0; i < 4; i++) { state ^= state << 13; state ^= state >> 7; state ^= state << 17; in[i] = state; }
            if (round == 0) in[0] = in[1] = 0x8080808080808080ull;
            g(out, in, in + 2);
            for (unsigned at = 0; at < 16; at += bits / 8) {
                uint64_t x = 0, y = 0, got = 0, want;
                memcpy(&x, (char *)in + at, bits / 8); memcpy(&y, (char *)(in + 2) + at, bits / 8); memcpy(&got, (char *)out + at, bits / 8);
                switch (k) {
                case 0: want = x < y ? x : y; break;
                case 1: want = x > y ? x : y; break;
                case 2: want = (x ^ top) < (y ^ top) ? x : y; break;
                case 3: want = (x ^ top) > (y ^ top) ? x : y; break;
                case 4: want = x & top ? (0 - x) & mask : x; break;
                case 5: want = x > mask - y ? mask : x + y; break;
                case 6: want = (uint64_t)__builtin_popcountll(x); break;
                case 7: want = x < y ? 0 : x - y; break;
                default: {
                    uint64_t r = (k == 8 ? x + y : x - y) & mask;
                    /* It is too large if its sign is not what those of the two say. */
                    int over = k == 8 ? ((x ^ r) & (y ^ r) & top) != 0 : ((x ^ y) & (x ^ r) & top) != 0;
                    want = over ? (x & top ? top : top - 1) : r;
                    break;
                }
                }
                assert(got == want);
            }
        }
    }
    void (*through)(double *, const double *) = (void (*)(double *, const double *))LLVMGetFunctionAddress(ee, "through");
    double given[3] = { 1, 2, 3 }, back[3];
    through(back, given);
    assert(back[0] == 321 && back[1] == 3 && back[2] == 1);
    LLVMDisposeExecutionEngine(ee);
    LLVMDisposeBuilder(b);
    LLVMContextDispose(ctx);
    printf("  [PASS] Lane-wise intrinsics, lanes of constants, and records of floats across a call\n");
}

/* Assembly is done, and not left out: one result, two of them, memory, and the system called. */
static void test_assembly(void) {
#if defined(__x86_64__)
    const char *less = "leaq -1($1,$2), $0", *both = "leaq ($2,$3), $0\n\tmovq $2, $1", *put = "movq $1, $0";
    const char *in = "=r,r,r,~{dirflag},~{fpsr},~{flags}", *two = "=&r,=&r,r,r,~{dirflag},~{fpsr},~{flags}", *mem = "=*m,r,~{memory}";
#else
    const char *less = "add $0, $1, $2\n\tsub $0, $0, #1", *both = "add $0, $2, $3\n\tmov $1, $2", *put = "str $1, $0";
    const char *in = "=&r,r,r", *two = "=&r,=&r,r,r", *mem = "=*m,r,~{memory}";
#endif
    LLVMContextRef ctx = LLVMContextCreate();
    LLVMModuleRef mod = LLVMModuleCreateWithNameInContext("assembly", ctx);
    LLVMBuilderRef b = LLVMCreateBuilderInContext(ctx);
    LLVMTypeRef word = LLVMInt64TypeInContext(ctx), words[2] = { word, word }, ptr = LLVMPointerTypeInContext(ctx, 0);
    LLVMTypeRef takes = LLVMFunctionType(word, words, 2, 0), pair = LLVMStructTypeInContext(ctx, words, 2, 0), gives = LLVMFunctionType(pair, words, 2, 0);
    LLVMValueRef fn = LLVMAddFunction(mod, "less_one", takes), args[2] = { LLVMGetParam(fn, 0), LLVMGetParam(fn, 1) };
    LLVMPositionBuilderAtEnd(b, LLVMAppendBasicBlockInContext(ctx, fn, "entry"));
    LLVMBuildRet(b, LLVMBuildCall2(b, takes, LLVMGetInlineAsm(takes, less, strlen(less), in, strlen(in), 1, 0, LLVMInlineAsmDialectATT, 0), args, 2, ""));
    fn = LLVMAddFunction(mod, "sum_and_first", takes);
    args[0] = LLVMGetParam(fn, 0); args[1] = LLVMGetParam(fn, 1);
    LLVMPositionBuilderAtEnd(b, LLVMAppendBasicBlockInContext(ctx, fn, "entry"));
    LLVMValueRef r = LLVMBuildCall2(b, gives, LLVMGetInlineAsm(gives, both, strlen(both), two, strlen(two), 1, 0, LLVMInlineAsmDialectATT, 0), args, 2, "");
    LLVMBuildRet(b, LLVMBuildAdd(b, LLVMBuildMul(b, LLVMBuildExtractValue(b, r, 0, ""), LLVMConstInt(word, 1000, 0), ""), LLVMBuildExtractValue(b, r, 1, ""), ""));
    LLVMTypeRef to[2] = { ptr, word }, writes = LLVMFunctionType(LLVMVoidTypeInContext(ctx), to, 2, 0);
    fn = LLVMAddFunction(mod, "put", writes);
    args[0] = LLVMGetParam(fn, 0); args[1] = LLVMGetParam(fn, 1);
    LLVMPositionBuilderAtEnd(b, LLVMAppendBasicBlockInContext(ctx, fn, "entry"));
    LLVMValueRef call = LLVMBuildCall2(b, writes, LLVMGetInlineAsm(writes, put, strlen(put), mem, strlen(mem), 1, 0, LLVMInlineAsmDialectATT, 0), args, 2, "");
    LLVMAddCallSiteAttribute(call, 1, LLVMCreateTypeAttribute(ctx, LLVMGetEnumAttributeKindForName("elementtype", 11), word));
    LLVMBuildRetVoid(b);
#if defined(__linux__) && defined(__x86_64__)
    const char *enter = "syscall", *kept = "={rax},{rax},~{rcx},~{r11},~{memory}";
    LLVMTypeRef one = LLVMFunctionType(word, words, 1, 0);
    fn = LLVMAddFunction(mod, "enter", one);
    args[0] = LLVMGetParam(fn, 0);
    LLVMPositionBuilderAtEnd(b, LLVMAppendBasicBlockInContext(ctx, fn, "entry"));
    LLVMBuildRet(b, LLVMBuildCall2(b, one, LLVMGetInlineAsm(one, enter, strlen(enter), kept, strlen(kept), 1, 0, LLVMInlineAsmDialectATT, 0), args, 1, ""));
#endif
    LLVMExecutionEngineRef ee;
    char *err = NULL;
    assert(LLVMCreateExecutionEngineForModule(&ee, mod, &err) == 0);
    int64_t at = 0;
    assert(((int64_t (*)(int64_t, int64_t))LLVMGetFunctionAddress(ee, "less_one"))(30, 13) == 42);
    assert(((int64_t (*)(int64_t, int64_t))LLVMGetFunctionAddress(ee, "sum_and_first"))(30, 13) == 43030);
    ((void (*)(int64_t *, int64_t))LLVMGetFunctionAddress(ee, "put"))(&at, 77);
    assert(at == 77);
#if defined(__linux__) && defined(__x86_64__)
    assert(((int64_t (*)(int64_t))LLVMGetFunctionAddress(ee, "enter"))(39) == getpid());
#endif
    LLVMDisposeExecutionEngine(ee);
    LLVMDisposeBuilder(b);
    LLVMContextDispose(ctx);
    printf("  [PASS] Assembly, with one result, two, memory and a call of the system\n");
}

int main(int argc, char **argv) {
    LLVMInitializeNativeTarget();
    LLVMInitializeNativeAsmPrinter();
    LLVMInitializeNativeAsmParser();
    LLVMLinkInMCJIT();

    printf("Running Stogir LLVM-C Compatibility Suite...\n");
    test_types_and_datalayout();
    test_mcjit();
    test_orc_lljit();
    test_orc_trackers_and_generators();
    test_jit_level();
    test_ir_parser();
    test_vector_shifts();
    test_vector_reductions();
    test_lane_wise();
    test_assembly();
    if (argc > 1) {
        test_aot_object_emission(argv[1]);
    }
    printf("ALL TESTS PASSED!\n");
    return 0;
}
