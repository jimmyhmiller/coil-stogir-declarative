/* Public C API only. Each successful function also goes through the
 * independent text tool and the host system linker in tools/check.py. */
#include "cir.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>

static CirError error;
static FILE *sexp;

static void finish(CirBuilder *f, const char *path) {
    CirFunction *fn = cir_finish(f, &error);
    if (!fn) {
        fprintf(stderr, "finish failed for %s: %s\n", path, error.message);
        exit(1);
    }
    const char *text = cir_text(fn);
    static int count;
    if (count++) {
        fputc('\n', stdout);
        fputc('\n', sexp);
    }
    fputs(text, stdout);
    fputs(cir_sexp(fn), sexp);
    size_t n = 0;
    const uint8_t *bytes = cir_object(fn, &n, &error);
    if (!bytes) {
        fprintf(stderr, "object failed for %s: %s\n", path, error.message);
        exit(1);
    }
    assert(n > 0 && cir_object(fn, NULL, NULL) == bytes && cir_text(fn) == text);
    FILE *file = fopen(path, "wb");
    assert(file && fwrite(bytes, 1, n, file) == n && fclose(file) == 0);
    cir_function_free(fn);
}

static void loop(void) {
    CirBuilder *f = cir_begin("sum_to", CIR_I64, &error);
    CirValue n = cir_arg(f, CIR_I64);
    CirBlock head = cir_block(f), body = cir_block(f), done = cir_block(f);
    CirValue i = cir_param(f, head, CIR_I64);
    CirValue sum = cir_param(f, head, CIR_I64);
    CirValue one = cir_iconst(f, 1), zero = cir_iconst(f, 0);
    cir_br(f, CIR_EDGE(head, one, zero));
    cir_at(f, head);
    CirValue more = cir_icmp(f, CIR_ICMP_SLE, i, n);
    cir_condbr(f, more, cir_to(body), cir_to(done));
    cir_branch_profile(f, UINT64_MAX, 900, 100, 0, 0);
    assert(cir_terminated(f));
    cir_at(f, body);
    assert(!cir_terminated(f));
    CirValue next = cir_add_with(f, i, one, (CirAddOptions){.fits = 32});
    CirValue total = cir_add(f, sum, i);
    cir_br(f, CIR_EDGE(head, next, total));
    cir_at(f, done);
    cir_ret(f, sum);
    finish(f, "sum.o");
}

static void dispatch(void) {
    char name[] = "choose", helper[] = "bump";
    CirBuilder *f = cir_begin(name, CIR_I64, &error);
    CirSymbol bump = cir_symbol(f, helper);
    name[0] = helper[0] = 'x';
    assert(cir_symbol(f, "bump").raw == bump.raw);
    CirValue x = cir_arg(f, CIR_I64);
    CirValue neg = cir_neg(f, x), fortytwo = cir_iconst(f, 42);
    CirBlock end = cir_block(f);
    CirValue v = cir_param(f, end, CIR_I64);
    CirEdge arms[] = {cir_case(0, CIR_EDGE(end, fortytwo)), cir_case(UINT64_MAX, CIR_EDGE(end, neg))};
    cir_switch(f, x, CIR_EDGE(end, x), arms, 2);
    cir_at(f, end);
    CirValue y = cir_call(f, cir_direct(bump, &v, 1), CIR_I64);
    cir_ret(f, y);
    finish(f, "choose.o");
}

static void access_facts(void) {
    CirBuilder *f = cir_begin("access_facts", CIR_I64, &error);
    CirValue p = cir_arg(f, CIR_I64), n = cir_arg(f, CIR_I64);
    cir_store(f, p, n, 4);
    cir_aligned(f);
    cir_access(f, 1, 8, 0, 4, 3);
    CirValue v = cir_load(f, CIR_I64, p, 4);
    cir_access(f, 1, 8, 0, 4, 3);
    cir_ret(f, v);
    finish(f, "access.o");
}

static void memory(void) {
    CirBuilder *f = cir_begin("swap_byte", CIR_I64, &error);
    CirValue p = cir_arg(f, CIR_I64), value = cir_arg(f, CIR_I64);
    CirValue old = cir_load_with(f, CIR_I64, p, 1, (CirLoadOptions){
        .offset = 1, .is_signed = true, .is_volatile = true, .kind = 2});
    cir_store_with(f, p, value, 1, (CirStoreOptions){.offset = 1, .shown = true});
    cir_ret(f, old);
    finish(f, "swap.o");

    f = cir_begin("swap_packed", CIR_I64, &error);
    p = cir_arg(f, CIR_I64);
    value = cir_arg(f, CIR_I64);
    old = cir_load_with(f, CIR_I64, p, 3, (CirLoadOptions){
        .offset = 1, .is_signed = true, .is_volatile = true});
    cir_store_with(f, p, value, 3, (CirStoreOptions){.offset = 1, .is_volatile = true});
    cir_ret(f, old);
    finish(f, "packed.o");
}

static void subwords(void) {
    CirBuilder *f = cir_begin("subwords", CIR_I64, &error);
    CirValue x = cir_arg(f, CIR_I64), y = cir_arg(f, CIR_I64);
    CirValue a = cir_trunc(f, CIR_I8, x), b = cir_trunc(f, CIR_I8, y);
    CirValue sum = cir_add(f, a, b);
    CirValue sign = cir_sext_as(f, CIR_I16, sum, 8);
    CirValue result = cir_zext_as(f, CIR_I32, sign, 16);
    CirBlock end = cir_block(f);
    CirValue v = cir_param(f, end, CIR_I32);
    CirValue odd = cir_trunc(f, CIR_I1, sum);
    CirValue even = cir_const(f, CIR_I32, 0x100000002ULL, 0);
    cir_condbr(f, odd, CIR_EDGE(end, result), CIR_EDGE(end, even));
    cir_at(f, end);
    cir_ret(f, cir_zext(f, v, 32));
    finish(f, "widths.o");
}

/* bump(x) called by assembly, or -7 by way of its other block if x is 0. */
#ifdef __aarch64__
#define BUMP "cbz $1, ${3:l}\nmov x0, $1\nbl $2\nmov $0, x0"
#define WRITTEN "={x19},{x20},S,!i,~{memory},~{cc},~{lr},~{x0},~{x1},~{x2},~{x3},~{x4},~{x5},~{x6},~{x7}," \
    "~{x8},~{x9},~{x10},~{x11},~{x12},~{x13},~{x14},~{x15},~{x16},~{x17}"
#else
#define BUMP "testq $1, $1\njz ${3:l}\nmovq $1, %rdi\ncall ${2:P}\nmovq %rax, $0"
#define WRITTEN "={rbx},{r12},i,!i,~{memory},~{cc},~{rax},~{rcx},~{rdx},~{rsi},~{rdi},~{r8},~{r9},~{r10},~{r11}"
#endif
static void assembly(void) {
    CirBuilder *f = cir_begin("bump_by_hand", CIR_I64, &error);
    CirValue x = cir_arg(f, CIR_I64), args[] = {x, cir_sym(f, cir_symbol(f, "bump"))};
    CirType types[] = {CIR_I64};
    CirBlock on = cir_block(f), away = cir_block(f);
    CirValue y, way;
    cir_asm_goto(f, (CirAsm){.text = BUMP, .constraints = WRITTEN, .args = args, .nargs = 2,
                             .types = types, .count = 1}, &y, &way);
    CirEdge arms[] = {cir_case(1, cir_to(away))};
    cir_switch(f, way, cir_to(on), arms, 1);
    cir_at(f, on);
    cir_ret(f, y);
    cir_at(f, away);
    cir_ret(f, cir_iconst(f, -7));
    finish(f, "asm.o");
}

static void invalid(CirBuilder *f, const char *why) {
    assert(!cir_finish(f, &error));
    if (!strstr(error.message, why)) {
        fprintf(stderr, "expected '%s' in '%s'\n", why, error.message);
        exit(1);
    }
}

static void errors(void) {
    assert(!cir_begin("", CIR_I64, &error) && strstr(error.message, "nonempty"));
    assert(!cir_begin("invalid", -7, &error) && strstr(error.message, "type"));
    assert(!cir_begin_many("invalid", NULL, 1, NULL));
    CirBuilder *f = cir_begin("invalid", CIR_VOID, &error);
    assert(!error.message[0] && !cir_error(f));
    CirValue a = cir_arg(f, CIR_I64);
    CirValue b = cir_arg(f, CIR_F32);
    cir_add(f, a, b);
    assert(strstr(cir_error(f), "does not accept f32"));
    cir_ret(f, a);
    invalid(f, "does not accept f32");

    assert(!cir_begin("narrow", CIR_I8, &error) && strstr(error.message, "ABI boundary"));
    f = cir_begin("wrong_width", CIR_I64, NULL);
    CirValue byte = cir_trunc(f, CIR_I8, cir_arg(f, CIR_I64));
    cir_zext(f, byte, 16);
    invalid(f, "source width");

    f = cir_begin("wide_word", CIR_VOID, NULL);
    cir_load(f, CIR_I64, cir_arg(f, CIR_I64), 16);
    invalid(f, "word memory size");

    f = cir_begin("short_double", CIR_VOID, NULL);
    a = cir_arg(f, CIR_I64);
    b = cir_arg(f, CIR_F64);
    cir_store(f, a, b, 4);
    invalid(f, "memory width");

    f = cir_begin("no_branch", CIR_VOID, NULL);
    cir_branch_profile(f, 1, 0, 0, 1, 100);
    invalid(f, "invalid branch profile");

    f = cir_begin("not_aligned", CIR_VOID, NULL);
    cir_aligned(f);
    invalid(f, "only a load or store");

    f = cir_begin("no_access", CIR_VOID, NULL);
    cir_access(f, 1, 1, 0, 4, 3);
    invalid(f, "invalid memory access");

    f = cir_begin("duplicate_access", CIR_VOID, NULL);
    cir_load(f, CIR_I64, cir_arg(f, CIR_I64), 4);
    cir_access(f, 1, 1, 0, 4, 3);
    cir_access(f, 1, 1, 0, 4, 3);
    invalid(f, "invalid memory access");

    CirValue out;
    f = cir_begin("no_instruction", CIR_VOID, NULL);
    cir_asm(f, (CirAsm){.target = "aarch64-linux-gnu", .text = "nop\nfrob x0", .constraints = ""}, NULL);
    invalid(f, "inline assembly, line 2: ");

    f = cir_begin("no_machine", CIR_VOID, NULL);
    cir_asm(f, (CirAsm){.target = "vax-dec-vms", .text = "nop", .constraints = ""}, NULL);
    invalid(f, "no machine is called vax");

    f = cir_begin("no_way", CIR_VOID, NULL);
    cir_asm(f, (CirAsm){.text = "", .constraints = "!i"}, NULL);
    invalid(f, "nothing is to say which");

    f = cir_begin("no_output", CIR_VOID, NULL);
    cir_asm(f, (CirAsm){.text = "nop", .constraints = "", .types = (CirType[]){CIR_I64}, .count = 1}, &out);
    invalid(f, "inline assembly: ");

    f = cir_begin("foreign", CIR_I64, NULL);
    cir_arg(f, CIR_I64);
    cir_ret(f, a);
    invalid(f, "another function");

    f = cir_begin("missing", CIR_VOID, NULL);
    CirBlock done = cir_block(f);
    cir_param(f, done, CIR_I64);
    cir_br(f, cir_to(done));
    invalid(f, "expects 1 argument");

    f = cir_begin("bad_list", CIR_VOID, NULL);
    cir_ret_many(f, NULL, 1);
    invalid(f, "invalid list");

    f = cir_begin("late", CIR_VOID, NULL);
    done = cir_block(f);
    cir_br(f, cir_to(done));
    cir_param(f, done, CIR_I64);
    invalid(f, "declare block parameters");

    f = cir_begin("sibling_edge", CIR_I64, NULL);
    CirValue cond = cir_arg(f, CIR_I64);
    CirBlock left = cir_block(f), right = cir_block(f);
    done = cir_block(f);
    CirValue result = cir_param(f, done, CIR_I64);
    cir_condbr(f, cond, cir_to(left), cir_to(right));
    cir_at(f, left);
    CirValue local = cir_neg(f, cond);
    cir_br(f, CIR_EDGE(done, local));
    cir_at(f, right);
    cir_br(f, CIR_EDGE(done, local));
    cir_at(f, done);
    cir_ret(f, result);
    invalid(f, "does not dominate");

    for (int i = 0; i < 128; ++i) {
        f = cir_begin("unfinished", CIR_VOID, NULL);
        cir_arg(f, CIR_I64);
        if (i % 2) cir_builder_free(f);
        else invalid(f, "terminator");
    }
    cir_builder_free(NULL);
    cir_function_free(NULL);
}

int main(void) {
    errors();
    sexp = fopen("client.scir", "w");
    assert(sexp);
    loop();
    dispatch();
    memory();
    access_facts();
    subwords();
    assembly();
    assert(fclose(sexp) == 0);
    return 0;
}
