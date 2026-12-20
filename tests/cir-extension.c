/* Built only in the temporary project after adding TEST-WEIGHTED to cir.ops. */
#include "cir.h"
#include <assert.h>
#include <stdio.h>

int main(void) {
    CirError err;
    for (int i = 0; i < 4; ++i) {
        CirBuilder *f = cir_begin("weighted", CIR_I64, &err);
        CirValue a = cir_arg(f, CIR_I64), two = cir_iconst(f, 2);
        CirValue v = cir_test_weighted(f, i == 3 ? (CirTestWeighted)2 : CIR_TEST_WEIGHTED_SECOND,
                                       a, i == 2 ? a : two, i == 1 ? 17 : 4);
        cir_ret(f, v);
        CirFunction *fn = cir_finish(f, &err);
        if (i == 0) {
            assert(fn);
            fputs(cir_text(fn), stdout);
            cir_function_free(fn);
        } else {
            assert(!fn);
            assert(strstr(err.message, i == 1 ? "between 1 and 16" :
                                        i == 2 ? "must come from a const" : "between 0 and 1"));
        }
    }
}
