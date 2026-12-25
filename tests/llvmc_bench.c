/* Compile-time benchmark comparing Stogir LLVM-C vs upstream LLVM-C on identical
 * generated workloads (both AOT object emission and MCJIT compilation). */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <llvm-c/Core.h>
#include <llvm-c/ExecutionEngine.h>
#include <llvm-c/Target.h>
#include <llvm-c/TargetMachine.h>

static double now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec * 1000.0 + (double)ts.tv_nsec / 1e6;
}

static LLVMModuleRef build_workload(LLVMContextRef ctx, int nfuncs) {
    LLVMModuleRef mod = LLVMModuleCreateWithNameInContext("bench_mod", ctx);
    LLVMBuilderRef b = LLVMCreateBuilderInContext(ctx);
    LLVMTypeRef i64 = LLVMInt64TypeInContext(ctx);
    LLVMTypeRef ps[3] = { i64, i64, i64 };
    LLVMTypeRef ft = LLVMFunctionType(i64, ps, 3, 0);

    LLVMValueRef *fns = (LLVMValueRef *)malloc((size_t)nfuncs * sizeof(LLVMValueRef));
    char name[64];
    for (int f = 0; f < nfuncs; f++) {
        snprintf(name, sizeof(name), "work_%d", f);
        fns[f] = LLVMAddFunction(mod, name, ft);
    }

    for (int f = 0; f < nfuncs; f++) {
        LLVMValueRef fn = fns[f];
        LLVMBasicBlockRef entry = LLVMAppendBasicBlockInContext(ctx, fn, "entry");
        LLVMBasicBlockRef loop = LLVMAppendBasicBlockInContext(ctx, fn, "loop");
        LLVMBasicBlockRef body = LLVMAppendBasicBlockInContext(ctx, fn, "body");
        LLVMBasicBlockRef exit_bb = LLVMAppendBasicBlockInContext(ctx, fn, "exit");

        LLVMPositionBuilderAtEnd(b, entry);
        LLVMValueRef p0 = LLVMGetParam(fn, 0);
        LLVMValueRef p1 = LLVMGetParam(fn, 1);
        LLVMValueRef p2 = LLVMGetParam(fn, 2);
        LLVMValueRef slot = LLVMBuildAlloca(b, i64, "slot");
        LLVMBuildStore(b, p0, slot);
        LLVMBuildBr(b, loop);

        LLVMPositionBuilderAtEnd(b, loop);
        LLVMValueRef phi_i = LLVMBuildPhi(b, i64, "i");
        LLVMValueRef phi_acc = LLVMBuildPhi(b, i64, "acc");
        LLVMValueRef cmp = LLVMBuildICmp(b, LLVMIntSLT, phi_i, p2, "cmp");
        LLVMBuildCondBr(b, cmp, body, exit_bb);

        LLVMPositionBuilderAtEnd(b, body);
        LLVMValueRef cur = phi_acc;
        for (int k = 0; k < 8; k++) {
            LLVMValueRef t1 = LLVMBuildAdd(b, cur, p1, "");
            LLVMValueRef t2 = LLVMBuildXor(b, t1, LLVMConstInt(i64, (uint64_t)(f * 13 + k * 7 + 1), 0), "");
            LLVMValueRef t3 = LLVMBuildMul(b, t2, LLVMConstInt(i64, 3, 0), "");
            LLVMValueRef t4 = LLVMBuildLShr(b, t3, LLVMConstInt(i64, 1, 0), "");
            cur = LLVMBuildSub(b, t3, t4, "");
        }
        LLVMValueRef ld = LLVMBuildLoad2(b, i64, slot, "");
        cur = LLVMBuildAdd(b, cur, ld, "");
        LLVMBuildStore(b, cur, slot);
        LLVMValueRef next_i = LLVMBuildAdd(b, phi_i, LLVMConstInt(i64, 1, 0), "");
        LLVMBuildBr(b, loop);

        LLVMValueRef ivs[2] = { LLVMConstInt(i64, 0, 0), next_i };
        LLVMBasicBlockRef ibs[2] = { entry, body };
        LLVMAddIncoming(phi_i, ivs, ibs, 2);
        LLVMValueRef avs[2] = { p0, cur };
        LLVMAddIncoming(phi_acc, avs, ibs, 2);

        LLVMPositionBuilderAtEnd(b, exit_bb);
        LLVMValueRef ret = phi_acc;
        if (f > 0 && (f % 5) == 0) {
            LLVMValueRef args[3] = { phi_acc, p1, LLVMConstInt(i64, 2, 0) };
            ret = LLVMBuildCall2(b, ft, fns[f - 1], args, 3, "c");
        }
        LLVMBuildRet(b, ret);
    }

    free(fns);
    LLVMDisposeBuilder(b);
    return mod;
}

static void bench_aot(const char *label, int nfuncs, LLVMCodeGenOptLevel opt) {
    char *triple = LLVMGetDefaultTargetTriple();
    LLVMTargetRef target = NULL;
    char *err = NULL;
    assert(LLVMGetTargetFromTriple(triple, &target, &err) == 0);
    LLVMTargetMachineRef tm = LLVMCreateTargetMachine(
        target, triple, "", "", opt, LLVMRelocDefault, LLVMCodeModelDefault);

    LLVMContextRef ctx = LLVMContextCreate();
    double t0 = now_ms();
    LLVMModuleRef mod = build_workload(ctx, nfuncs);
    double t1 = now_ms();
    LLVMMemoryBufferRef mb = NULL;
    if (LLVMTargetMachineEmitToMemoryBuffer(tm, mod, LLVMObjectFile, &err, &mb) != 0) {
        fprintf(stderr, "Emit failed: %s\n", err ? err : "(null)");
        abort();
    }
    double t2 = now_ms();
    size_t sz = LLVMGetBufferSize(mb);
    printf("  %-18s | build: %6.2f ms | codegen: %7.2f ms | total: %7.2f ms | obj: %zu bytes\n",
           label, t1 - t0, t2 - t1, t2 - t0, sz);

    LLVMDisposeMemoryBuffer(mb);
    LLVMDisposeModule(mod);
    LLVMContextDispose(ctx);
    LLVMDisposeTargetMachine(tm);
    LLVMDisposeMessage(triple);
}

static void bench_jit(const char *label, int nfuncs, unsigned opt) {
    LLVMContextRef ctx = LLVMContextCreate();
    double t0 = now_ms();
    LLVMModuleRef mod = build_workload(ctx, nfuncs);
    double t1 = now_ms();
    LLVMExecutionEngineRef ee = NULL;
    struct LLVMMCJITCompilerOptions opts;
    LLVMInitializeMCJITCompilerOptions(&opts, sizeof(opts));
    opts.OptLevel = opt;
    char *err = NULL;
    assert(LLVMCreateMCJITCompilerForModule(&ee, mod, &opts, sizeof(opts), &err) == 0);
    typedef int64_t (*work_fn)(int64_t, int64_t, int64_t);
    work_fn f = (work_fn)LLVMGetFunctionAddress(ee, "work_0");
    double t2 = now_ms();
    assert(f != NULL);
    int64_t r = f(1, 2, 5);
    printf("  %-18s | build: %6.2f ms | jit:     %7.2f ms | total: %7.2f ms | work_0(1,2,5)=%lld\n",
           label, t1 - t0, t2 - t1, t2 - t0, (long long)r);
    LLVMDisposeExecutionEngine(ee);
    LLVMContextDispose(ctx);
}

int main(int argc, char **argv) {
    int nfuncs = argc > 1 ? atoi(argv[1]) : 200;
    LLVMInitializeNativeTarget();
    LLVMInitializeNativeAsmPrinter();
    LLVMLinkInMCJIT();
    printf("Benchmarking %d functions (~%d LLVM IR instructions):\n", nfuncs, nfuncs * 50);
    bench_aot("AOT -O0", nfuncs, LLVMCodeGenLevelNone);
    bench_aot("AOT -O1", nfuncs, LLVMCodeGenLevelLess);
    bench_aot("AOT -O2", nfuncs, LLVMCodeGenLevelDefault);
    bench_jit("MCJIT -O0", nfuncs, 0);
    bench_jit("MCJIT -O2", nfuncs, 2);
    return 0;
}
