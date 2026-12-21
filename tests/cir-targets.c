/* Independently built functions have independent symbol number spaces. */
#include "cir.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>

static CirFunction *dispatch(CirError *err) {
    CirBuilder *f = cir_begin("dispatch", CIR_I64, err);
    assert(f);
    CirValue a = cir_arg(f, CIR_I64);
    CirValue b = cir_arg(f, CIR_I64);
    CirBlock done = cir_block(f);
    CirValue x = cir_param(f, done, CIR_I64);
    cir_condbr(f, cir_icmp(f, CIR_ICMP_SGT, a, b), CIR_EDGE(done, a), CIR_EDGE(done, b));
    cir_branch_profile(f, 42, 970, 30, 71, 1000);
    cir_at(f, done);
    cir_symbol(f, "unused");
    cir_symbol(f, "unreferenced");
    CirSymbol helper = cir_symbol(f, "helper");
    CirValue y = cir_call(f, cir_direct(helper, &x, 1), CIR_I64);
    cir_ret(f, y);
    return cir_finish(f, err);
}

static CirFunction *helper(CirError *err) {
    CirBuilder *f = cir_begin("helper", CIR_I64, err);
    assert(f);
    CirValue x = cir_arg(f, CIR_I64);
    CirValue byte = cir_trunc(f, CIR_I8, x);
    CirValue n = cir_add(f, byte, cir_const(f, CIR_I8, 7, 0));
    cir_ret(f, cir_zext(f, n, 8));
    return cir_finish(f, err);
}

static void write_artifact(CirArtifact *out, const char *path) {
    FILE *file = fopen(path, "wb");
    assert(file);
    size_t n = cir_artifact_size(out);
    assert(n && fwrite(cir_artifact_data(out), 1, n, file) == n);
    assert(fclose(file) == 0);
}

int main(int argc, char **argv) {
    assert(argc == 6 || argc == 7);
    bool strip = argc == 7 && strcmp(argv[6], "--wasm-strip") == 0;
    bool split = argc == 7 && !strip;
    CirError err;
    CirTargetOptions opts = cir_target_options(argv[1]);
    opts.backend = argv[2];
    opts.output = argv[3];
    opts.settings.level = atoi(argv[4]);
    if (strncmp(argv[1], "riscv", 5) == 0) opts.features = "+m";
    if (strncmp(argv[1], "avr-", 4) == 0) opts.cpu = "atmega328p";
    CirTargetOptions bad = opts;
    bad.backend = "absent";
    assert(!cir_resolve(bad, &err) && err.message[0]);
    bad.cpu = "\xff";
    assert(!cir_resolve(bad, &err) && strstr(err.message, "UTF-8"));

    bad = cir_target_options("wasm32-unknown-unknown");
    assert(!cir_resolve_with_strip(bad, true, &err) && strstr(err.message, "stripping requires"));
    CirTarget *t = strip ? cir_resolve_with_strip(opts, true, &err) : cir_resolve(opts, &err);
    if (!t) { fprintf(stderr, "%s\n", err.message); return 1; }
    CirTargetDescription info = cir_target_info(t);
    assert(*info.backend && *info.arch && *info.abi && *info.layout);
    bool avr = strcmp(info.arch, "avr") == 0;
    assert(info.pointer_align == (avr ? 1 : info.pointer_bytes));
    assert(info.program_space == (avr ? 1 : 0));
    assert(info.little_endian);
    assert((info.llvm_major > 0) == (strcmp(info.backend, "llvm") == 0));
    printf("%s %s %lld\n", info.backend, info.arch, (long long)info.pointer_bytes);

    CirFunction *f = dispatch(&err), *g = helper(&err);
    assert(f && g);
    const char *text = cir_text(f);
    assert(strstr(text, "@helper("));
    CirFunction *batch[] = {f, f};
    assert(!cir_compile_many(t, batch, 2, &err) && strstr(err.message, "duplicate"));
    assert(!cir_compile_many(t, NULL, 0, &err) && err.message[0]);
    assert(!cir_compile_for(NULL, t, &err) && err.message[0]);
    assert(!cir_compile_for(g, NULL, &err) && err.message[0]);
    CirArtifact *one = cir_compile_for(g, t, &err);
    if (!one) { fprintf(stderr, "%s\n", err.message); return 1; }
    assert(cir_artifact_size(one) && !err.message[0]);
    if (split) write_artifact(one, argv[6]);
    cir_artifact_free(one);

    batch[1] = g;
    CirArtifact *out = cir_compile_many(t, batch, split ? 1 : 2, &err);
    if (!out) { fprintf(stderr, "%s\n", err.message); return 1; }
    assert(cir_text(f) == text && strstr(text, "@helper("));
    cir_function_free(f);
    cir_function_free(g);
    cir_target_free(t);

    write_artifact(out, argv[5]);
    cir_artifact_free(out);
    cir_artifact_free(NULL);
    cir_target_free(NULL);
    return 0;
}
