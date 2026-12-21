/* Included by clients/build.py --targets. Resolve before lowering the
 * input, so offsets and ABI flags describe the destination machine. */
#define CIR_HAS_TARGETS 1

typedef struct {
    const char *triple, *backend, *output, *cpu, *features, *llvm_bin, *relocation;
    CirTargetSettings settings;
} CirTargetOptions;

static inline CirTargetOptions cir_target_options(const char *triple) {
    CirTargetOptions options = {triple, "auto", "object", "", "", "", "default",
                                cir_raw_target_defaults()};
    return options;
}

/* All input strings are copied. A target can be used for many compilations. */
static inline CirTarget *cir_resolve_with_strip(CirTargetOptions options, bool strip, CirError *err) {
    CirTarget *t = cir_raw_resolve_with_strip(
        (int8_t *)options.triple, (int8_t *)options.backend, (int8_t *)options.output,
        (int8_t *)options.cpu, (int8_t *)options.features, (int8_t *)options.llvm_bin,
        (int8_t *)options.relocation, options.settings, strip);
    if (cir_copy_message((const char *)cir_raw_target_error(t), err)) {
        cir_raw_target_free(t);
        return NULL;
    }
    return t;
}

static inline CirTarget *cir_resolve(CirTargetOptions options, CirError *err) {
    return cir_resolve_with_strip(options, false, err);
}

static inline void cir_target_free(CirTarget *t) { cir_raw_target_free(t); }

typedef struct {
    const char *backend, *arch, *abi, *layout;
    int64_t pointer_bytes, pointer_align;
    bool little_endian;
    int64_t llvm_major;
    int64_t program_space; /* LLVM address space of functions, e.g. 1 on AVR. */
} CirTargetDescription;

/* Strings borrow the resolved target. */
static inline CirTargetDescription cir_target_info(CirTarget *target) {
    CirTargetInfo t = cir_raw_target_info(target);
    CirTargetDescription d = {(const char *)t.backend, (const char *)t.arch, (const char *)t.abi,
                               (const char *)t.layout, t.pointer_bytes, t.pointer_align,
                               t.little_endian, t.llvm_major, cir_raw_program_space(target)};
    return d;
}

/* Compilation borrows its inputs. An artifact owns its bytes independently. */
static inline CirArtifact *cir_compile_many(CirTarget *t, CirFunction *const *functions,
                                             size_t count, CirError *err) {
    CirArtifact *out = cir_raw_compile_for(t, (CirBuilder **)functions, (int64_t)count);
    if (cir_copy_message((const char *)cir_raw_artifact_error(out), err)) {
        cir_raw_artifact_free(out);
        return NULL;
    }
    return out;
}

static inline CirArtifact *cir_compile_for(CirFunction *fn, CirTarget *t, CirError *err) {
    return cir_compile_many(t, &fn, 1, err);
}

static inline size_t cir_artifact_size(CirArtifact *out) { return (size_t)cir_raw_artifact_size(out); }
static inline const uint8_t *cir_artifact_data(CirArtifact *out) { return cir_raw_artifact_data(out); }
static inline void cir_artifact_free(CirArtifact *out) { cir_raw_artifact_free(out); }
