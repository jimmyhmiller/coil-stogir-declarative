#include "cir.h"
#include <stdio.h>

CirFunction *build_max(CirError *err) {
    CirBuilder *f = cir_begin("max_signed", CIR_I64, err);
    if (!f) return NULL;
    CirValue a = cir_arg(f, CIR_I64);
    CirValue b = cir_arg(f, CIR_I64);
    CirBlock done = cir_block(f);
    CirValue result = cir_param(f, done, CIR_I64);
    CirValue gt = cir_icmp(f, CIR_ICMP_SGT, a, b);
    cir_condbr(f, gt, CIR_EDGE(done, a), CIR_EDGE(done, b));
    cir_at(f, done);
    cir_ret(f, result);
    return cir_finish(f, err);
}

static int write_object(CirFunction *fn, const char *path, CirError *err) {
    size_t size;
    const uint8_t *bytes = cir_object(fn, &size, err);
    if (!bytes) {
        fprintf(stderr, "%s\n", err->message);
        return 1;
    }
    FILE *file = fopen(path, "wb");
    if (!file) {
        perror(path);
        return 1;
    }
    size_t written = fwrite(bytes, 1, size, file);
    if (fclose(file) != 0 || written != size) {
        fprintf(stderr, "could not write %s\n", path);
        return 1;
    }
    return 0;
}

int main(int argc, char **argv) {
    CirError err;
    CirFunction *fn = build_max(&err);
    if (!fn) {
        fprintf(stderr, "%s\n", err.message);
        return 1;
    }
    fputs(cir_text(fn), stdout);
    int status = argc > 1 ? write_object(fn, argv[1], &err) : 0;
    cir_function_free(fn);
    return status;
}
