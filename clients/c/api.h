/* Ownership and structural operations. clients/build.py appends this
 * to the generated operation builders and native ABI declarations. */
#include <string.h>

typedef struct CirFunction CirFunction;
typedef struct { char message[512]; } CirError;

/* The first diagnostic stays on the builder. Later writes do nothing. */
static inline const char *cir_error(CirBuilder *builder) {
    return (const char *)cir_raw_error(builder);
}

static inline bool cir_copy_message(const char *msg, CirError *err) {
    if (err) {
        size_t n = msg ? strlen(msg) : 0;
        if (n >= sizeof err->message) n = sizeof err->message - 1;
        if (n) memcpy(err->message, msg, n);
        err->message[n] = '\0';
    }
    return msg != NULL;
}

static inline bool cir_copy_error(CirBuilder *builder, CirError *err) {
    return cir_copy_message(cir_error(builder), err);
}

static inline CirBuilder *cir_begin_many(const char *name, const CirType *results, size_t n, CirError *err) {
    CirBuilder *builder = cir_raw_start(CIR_SCHEMA_ID, (int8_t *)name, (int64_t *)results, (int64_t)n);
    if (cir_copy_error(builder, err)) {
        cir_raw_free(builder);
        return NULL;
    }
    return builder;
}

static inline CirBuilder *cir_begin(const char *name, CirType result, CirError *err) {
    return cir_begin_many(name, &result, result == CIR_VOID ? 0 : 1, err);
}

static inline void cir_builder_free(CirBuilder *builder) { cir_raw_free(builder); }

/* Finish consumes the builder even on failure. */
static inline CirFunction *cir_finish(CirBuilder *builder, CirError *err) {
    if (!builder) return NULL;
    cir_raw_finish(builder);
    if (cir_copy_error(builder, err)) {
        cir_raw_free(builder);
        return NULL;
    }
    return (CirFunction *)builder;
}

static inline void cir_function_free(CirFunction *fn) { cir_raw_free((CirBuilder *)fn); }

/* These results belong to fn and remain valid until cir_function_free. */
static inline const char *cir_text(CirFunction *fn) {
    return (const char *)cir_raw_text((CirBuilder *)fn, false);
}

static inline const char *cir_sexp(CirFunction *fn) {
    return (const char *)cir_raw_text((CirBuilder *)fn, true);
}

static inline const uint8_t *cir_object(CirFunction *fn, size_t *size, CirError *err) {
    int64_t n = 0;
    const uint8_t *bytes = cir_raw_object((CirBuilder *)fn, &n);
    if (size) *size = (size_t)n;
    cir_copy_error((CirBuilder *)fn, err);
    return bytes;
}

static inline void cir_configure(CirBuilder *f, CirFunctionOptions options) {
    cir_raw_configure(f, options);
}

static inline CirSymbol cir_symbol(CirBuilder *f, const char *name) {
    return cir_raw_symbol(f, (int8_t *)name);
}

static inline CirValue cir_arg_with(CirBuilder *f, CirType ty, uint32_t flags, bool sret) {
    return cir_raw_arg(f, ty, flags, sret);
}

static inline CirValue cir_arg(CirBuilder *f, CirType ty) { return cir_arg_with(f, ty, 0, false); }
static inline CirValue cir_iconst(CirBuilder *f, int64_t n) { return cir_const(f, CIR_I64, (uint64_t)n, 0); }
static inline CirBlock cir_block(CirBuilder *f) { return cir_raw_block(f); }
static inline CirValue cir_param(CirBuilder *f, CirBlock b, CirType ty) { return cir_raw_param(f, b, ty); }
static inline void cir_at(CirBuilder *f, CirBlock b) { cir_raw_at(f, b); }
static inline void cir_cold(CirBuilder *f, CirBlock b) { cir_raw_cold(f, b); }

/* Certify the preceding ordinary load or store. Bit 0 covers reads,
 * bit 1 writes. See clients/README.md for the producer's obligations. */
static inline void cir_access(CirBuilder *f, uint32_t domain, uint32_t group, uint32_t path,
                              uint32_t bytes, uint32_t grants) {
    cir_raw_access(f, domain, group, path, bytes, grants);
}

/* Promise that the address the preceding load or store touches is at a multiple of
 * as many bytes as it touches, or of a register's if that is less. */
static inline void cir_aligned(CirBuilder *f) { cir_raw_aligned(f); }

/* Edge arguments live until the branch call returns. Use cir_to for no arguments. */
static inline CirEdge cir_edge(CirBlock b, const CirValue *args, size_t n) {
    return (CirEdge){b, (CirValue *)args, (int64_t)n, 0};
}

static inline CirEdge cir_to(CirBlock b) { return cir_edge(b, NULL, 0); }
#define CIR_EDGE(target, ...) \
    cir_edge((target), (CirValue[]){__VA_ARGS__}, sizeof((CirValue[]){__VA_ARGS__}) / sizeof(CirValue))

static inline CirEdge cir_case(uint64_t key, CirEdge edge) {
    edge.key = key;
    return edge;
}

static inline void cir_br(CirBuilder *f, CirEdge dest) {
    cir_raw_branch(f, CIR_OP_BR, (CirValue){0}, dest, NULL, 0);
}

static inline void cir_condbr(CirBuilder *f, CirValue cond, CirEdge yes, CirEdge no) {
    cir_raw_branch(f, CIR_OP_CONDBR, cond, yes, &no, 1);
}

/* Annotate the preceding conditional branch. The identity must be
 * nonzero. Use zero for both members of an unobserved pair. */
static inline void cir_branch_profile(CirBuilder *f, uint64_t identity, uint64_t yes, uint64_t no,
                                      uint64_t misses, uint64_t samples) {
    cir_raw_branch_profile(f, identity, yes, no, misses, samples);
}

static inline void cir_switch(CirBuilder *f, CirValue selector, CirEdge fallback, const CirEdge *cases, size_t n) {
    cir_raw_branch(f, CIR_OP_SWITCH, selector, fallback, (CirEdge *)cases, (int64_t)n);
}

static inline void cir_ret_with(CirBuilder *f, const CirValue *values, size_t n, uint64_t halves) {
    cir_raw_emit(f, CIR_OP_RET, -1, (CirValue *)values, (int64_t)n, &halves, 1, false, false, (CirValue){0});
}

static inline void cir_ret_many(CirBuilder *f, const CirValue *values, size_t n) {
    cir_ret_with(f, values, n, 0);
}

static inline void cir_ret(CirBuilder *f, CirValue result) { cir_ret_many(f, &result, 1); }
static inline void cir_ret_void(CirBuilder *f) { cir_ret_many(f, NULL, 0); }

static inline CirCall cir_direct(CirSymbol symbol, const CirValue *args, size_t n) {
    return (CirCall){.symbol = symbol, .args = (CirValue *)args, .count = (int64_t)n};
}

static inline CirCall cir_indirect(CirValue callee, const CirValue *args, size_t n) {
    return (CirCall){.callee = callee, .args = (CirValue *)args, .count = (int64_t)n};
}

/* Non-null call.flags and shim.registers have one entry per argument
 * and one entry per result respectively. The call fills n values in out. */
static inline void cir_call_many(CirBuilder *f, CirCall call, const CirType *types, size_t n, CirValue *out) {
    cir_raw_call(f, CIR_OP_CALL, call, (int64_t *)types, (int64_t)n, out, (CirShim){0});
}

static inline CirValue cir_call(CirBuilder *f, CirCall call, CirType result) {
    CirValue out = {0};
    cir_call_many(f, call, &result, result == CIR_VOID ? 0 : 1, &out);
    return out;
}

static inline void cir_tailcall(CirBuilder *f, CirCall call) {
    cir_raw_call(f, CIR_OP_TAILCALL, call, NULL, 0, NULL, (CirShim){0});
}

static inline void cir_shimcall(CirBuilder *f, CirCall call, CirShim shim, const CirType *types, size_t n, CirValue *out) {
    cir_raw_call(f, CIR_OP_SHIMCALL, call, (int64_t *)types, (int64_t)n, out, shim);
}

static inline void cir_shim_fix(CirBuilder *f, uint32_t offset, uint32_t kind, CirSymbol symbol) {
    cir_raw_fix(f, offset, kind, symbol);
}

/* Inline assembly with LLVM's templates and constraints. target is the triple
 * it is for, or NULL for this machine. args are the inputs, in the order of
 * the constraints, with how many bits of each are given; types are those of
 * the outputs that are values, with how many bits of each are wanted. NULL
 * widths or bits mean all of them. */
typedef struct {
    const char *target, *text, *constraints;
    const CirValue *args;
    const int64_t *widths;
    size_t nargs;
    const CirType *types;
    const int64_t *bits;
    size_t count;
    bool intel, throws;
} CirAsm;

/* out gets asm.count values. If it may go to other blocks (`!i`), way gets a
 * number to switch on: 0 for what follows it, 1 for the first of those blocks,
 * and so on. A mistake in it is the builder's error, with the line of the text. */
static inline void cir_asm_goto(CirBuilder *f, CirAsm it, CirValue *out, CirValue *way) {
    cir_raw_asm(f, (CirRawAsm){(int8_t *)it.target, (int8_t *)it.text, (int8_t *)it.constraints, (CirValue *)it.args,
                               (int64_t *)it.widths, (int64_t)it.nargs, (int64_t *)it.types, (int64_t *)it.bits,
                               (int64_t)it.count, it.intel, it.throws}, out, way);
}

static inline void cir_asm(CirBuilder *f, CirAsm it, CirValue *out) { cir_asm_goto(f, it, out, NULL); }

static inline void cir_location(CirBuilder *f, uint64_t loc, uint16_t marks) {
    cir_raw_location(f, loc, marks);
}

static inline void cir_said(CirBuilder *f, uint64_t what, uint64_t of) {
    cir_raw_emit(f, CIR_OP_SAID, -1, NULL, 0, (uint64_t[]){what, of}, 2, false, false, (CirValue){0});
}

static inline void cir_said_value(CirBuilder *f, uint64_t what, CirValue value, uint32_t offset) {
    cir_raw_emit(f, CIR_OP_SAID, -1, NULL, 0, (uint64_t[]){what, offset}, 2, false, false, value);
}
