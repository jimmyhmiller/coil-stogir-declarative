/* A whole module from C: data, linkage, pointers in data and names from elsewhere, as an object that the
 * system links (cir-module-host.c) and as code in this process, with the builders gone before either. */
#include "cir.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>

static int64_t less(int64_t x) { return x - 24; }
static int64_t less_elsewhere(int64_t x) { return x - 60; }
typedef int64_t (*Nullary)(void);
typedef int64_t (*Unary)(int64_t);

/* The byte at an offset of a symbol. */
static CirFunction *byte_of(const char *name, const char *data, int64_t offset) {
    CirError err;
    CirBuilder *f = cir_begin(name, CIR_I64, &err);
    assert(f);
    cir_ret(f, cir_load(f, CIR_I64, cir_sym(f, cir_symbol(f, data)), 1));
    if (offset) {
        cir_builder_free(f);
        f = cir_begin(name, CIR_I64, &err);
        CirValue at = cir_add(f, cir_sym(f, cir_symbol(f, data)), cir_iconst(f, offset));
        cir_ret(f, cir_load(f, CIR_I64, at, 1));
    }
    CirFunction *fn = cir_finish(f, &err);
    if (!fn) fprintf(stderr, "%s\n", err.message);
    assert(fn);
    return fn;
}

/* What `callee` says, given to `then` if there is one. */
static CirFunction *caller(const char *name, const char *callee, const char *then) {
    CirError err;
    CirBuilder *f = cir_begin(name, CIR_I64, &err);
    assert(f);
    CirValue x = cir_call(f, cir_direct(cir_symbol(f, callee), NULL, 0), CIR_I64);
    if (then) x = cir_call(f, cir_direct(cir_symbol(f, then), &x, 1), CIR_I64);
    cir_ret(f, x);
    CirFunction *fn = cir_finish(f, &err);
    assert(fn);
    return fn;
}

/* Through a table in writable data: the text that its second pointer is at, a byte in. */
static CirFunction *through_table(void) {
    CirError err;
    CirBuilder *f = cir_begin("through_table", CIR_I64, &err);
    assert(f);
    CirValue slot = cir_add(f, cir_sym(f, cir_symbol(f, "table")), cir_iconst(f, 8));
    cir_ret(f, cir_load(f, CIR_I64, cir_load(f, CIR_I64, slot, 8), 1));
    CirFunction *fn = cir_finish(f, &err);
    assert(fn);
    return fn;
}

static void add(CirModule *m, CirFunction *f, CirDefinitionOptions options) {
    cir_module_add(m, f, options);
    cir_function_free(f);
}

static CirModule *program(CirTarget *t) {
    CirError err;
    CirModule *m = cir_module(t, &err);
    assert(m && !cir_module_error(m));
    char inlining[] = "noinline", bytes[] = {'A', 0, 'B', 0}, unused[] = "nobody wants this text";
    add(m, caller("entry", "helper", "host_less"), (CirDefinitionOptions){0});
    add(m, byte_of("helper", "text", 2), (CirDefinitionOptions){0});
    add(m, byte_of("never_called", "text", 0), (CirDefinitionOptions){.linkage = CIR_LINKAGE_LOCAL});
    add(m, byte_of("hidden_one", "text", 0), (CirDefinitionOptions){.linkage = CIR_LINKAGE_HIDDEN, .inline_ = inlining});
    add(m, byte_of("weak_one", "text", 0), (CirDefinitionOptions){.linkage = CIR_LINKAGE_WEAK});
    /* These two are the module's from here on: it copies nothing, and frees them. */
    cir_module_take(m, through_table(), (CirDefinitionOptions){0});
    cir_module_take(m, byte_of("elsewhere", "host_bytes", 9), (CirDefinitionOptions){0});
    CirDataOptions own = {.linkage = CIR_LINKAGE_LOCAL, .align = 16};
    cir_module_data(m, "text", bytes, sizeof bytes, own);
    cir_module_data(m, "unused", unused, sizeof unused, own);
    /* Only the table has this one. The pointers are not said in the order of their places. */
    cir_module_data(m, "far", "xyz", 4, own);
    char table[16] = {0};
    cir_module_data(m, "table", table, sizeof table, (CirDataOptions){.align = 8, .writable = true});
    cir_module_pointer(m, "table", 8, "far", 1);
    cir_module_pointer(m, "table", 0, "helper", 0);
    cir_module_alias(m, "second_name", "helper", (CirAliasOptions){0});
    CirParameter word = {CIR_I64, 0};
    CirType result = CIR_I64;
    cir_module_import(m, "host_less", &word, 1, &result, 1, (CirImportOptions){0});
    /* It keeps nothing that is ours. */
    memset(inlining, '!', sizeof inlining - 1);
    memset(bytes, '!', sizeof bytes);
    memset(unused, '!', sizeof unused);
    if (cir_module_error(m)) fprintf(stderr, "%s\n", cir_module_error(m));
    assert(!cir_module_error(m));
    return m;
}

static bool has(CirArtifact *a, const char *text) {
    size_t n = strlen(text);
    for (size_t i = 0; i + n <= cir_artifact_size(a); i++)
        if (!memcmp(cir_artifact_data(a) + i, text, n)) return true;
    return false;
}

static Nullary nullary(CirImage *image, const char *name) {
    uintptr_t at = cir_image_find(image, name);
    assert(at);
    return (Nullary)at;
}

static void in_process(CirModule *m, CirTarget *t) {
    CirError err;
    assert(!cir_module_load(m, NULL, 0, false, &err));
    assert(strstr(err.message, "'host_less'") && strstr(err.message, "'host_bytes'"));
    /* Far from any code, unlike what is linked with it. */
    char *far = malloc(1 << 24);
    assert(far);
    far[9] = 'q';
    CirBinding twice[] = {{"host_less", (uintptr_t)less}, {"host_less", (uintptr_t)less}, {"host_bytes", (uintptr_t)far}};
    assert(!cir_module_load(m, twice, 3, false, &err) && strstr(err.message, "twice"));
    CirBinding first[] = {twice[0], twice[2]}, second[] = {{"host_less", (uintptr_t)less_elsewhere}, twice[2]};
    CirImage *image = cir_module_load(m, first, 2, false, &err);
    if (!image) fprintf(stderr, "%s\n", err.message);
    /* The same module again, bound to something else. */
    CirImage *other = cir_module_load(m, second, 2, false, &err);
    assert(image && other && !err.message[0]);
    cir_module_free(m);
    cir_target_free(t);
    assert(nullary(image, "helper")() == 66 && nullary(image, "entry")() == 42);
    assert(nullary(other, "entry")() == 6);
    assert(nullary(image, "through_table")() == 'y' && nullary(image, "elsewhere")() == 'q');
    assert(nullary(image, "second_name")() == 66 && nullary(image, "weak_one")() == 'A');
    int64_t *table = (int64_t *)cir_image_find(image, "table");
    assert(table && ((Nullary)(uintptr_t)table[0])() == 66);
    table[1] += 1;
    assert(nullary(image, "through_table")() == 'z' && nullary(other, "through_table")() == 'y');
    assert(!cir_image_find(image, "unused"));
    assert(!cir_image_find(image, "absent") && !cir_image_find(image, "host_less"));
    cir_image_free(image);
    assert(nullary(other, "helper")() == 66);
    cir_image_free(other);
    free(far);
}

/* Mistakes are told, stay with their module, and hurt nothing else. */
static void mistakes(CirTarget *t) {
    CirError err;
    assert(!cir_module(NULL, &err) && err.message[0]);
    CirModule *m = cir_module(t, &err);
    assert(!cir_module_compile(m, &err) && strstr(err.message, "empty"));
    cir_module_pointer(m, "nothing", 0, "x", 0);
    assert(strstr(cir_module_error(m), "'nothing'"));
    cir_module_data(m, "x", "x", 1, (CirDataOptions){0});
    assert(strstr(cir_module_error(m), "'nothing'"));
    assert(!cir_module_load(m, NULL, 0, true, &err) && strstr(err.message, "'nothing'"));
    cir_module_free(m);
    struct { CirDataOptions options; const char *name; size_t size; } bad[] = {
        {{.align = 3}, "x", 1}, {{.linkage = 9}, "x", 1}, {{0}, "", 1}, {{0}, "\xff", 1}, {{0}, "x", (size_t)-1}};
    for (size_t i = 0; i < sizeof bad / sizeof *bad; i++) {
        m = cir_module(t, &err);
        cir_module_data(m, bad[i].name, "x", bad[i].size, bad[i].options);
        assert(!cir_module_compile(m, &err) && err.message[0]);
        assert(!cir_module_load(m, NULL, 0, false, &err) && err.message[0]);
        cir_module_free(m);
    }
    m = cir_module(t, &err);
    cir_module_data(m, "x", "x", 1, (CirDataOptions){0});
    cir_module_data(m, "x", "y", 1, (CirDataOptions){0});
    assert(strstr(cir_module_error(m), "duplicate"));
    cir_module_free(m);
    /* What the process has is only looked at if that is asked for. */
    m = cir_module(t, &err);
    add(m, caller("ask", "getpid", NULL), (CirDefinitionOptions){0});
    assert(!cir_module_load(m, NULL, 0, false, &err) && strstr(err.message, "'getpid'"));
    CirImage *image = cir_module_load(m, NULL, 0, true, &err);
    assert(image && nullary(image, "ask")() > 0);
    cir_image_free(image);
    cir_module_free(m);
    cir_module_free(NULL);
    cir_image_free(NULL);
}

int main(int argc, char **argv) {
    assert(argc == 5);
    CirError err;
    CirTargetOptions options = cir_target_options(argv[1]);
    options.backend = "native";
    options.settings.level = atoi(argv[2]);
    options.settings.threads = atoi(argv[3]);
    CirTarget *t = cir_resolve(options, &err);
    if (!t) { fprintf(stderr, "%s\n", err.message); return 1; }
    mistakes(t);
    CirModule *m = program(t);
    CirArtifact *object = cir_module_compile(m, &err);
    if (!object) { fprintf(stderr, "%s\n", err.message); return 1; }
    assert(has(object, "xyz") && has(object, "host_less") && !has(object, "nobody wants"));
    /* Level 0 compiles each function as it comes, and does not ask who wants it. */
    assert(!options.settings.level || !has(object, "never_called"));
    in_process(m, t);
    FILE *file = fopen(argv[4], "wb");
    assert(file && fwrite(cir_artifact_data(object), 1, cir_artifact_size(object), file) == cir_artifact_size(object));
    assert(fclose(file) == 0);
    cir_artifact_free(object);
    return 0;
}
