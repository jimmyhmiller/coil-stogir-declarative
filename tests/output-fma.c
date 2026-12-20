/* Independent IEEE fused arithmetic oracle. Each row holds x,y,z,fma(x,y,z)
 * as four little-endian uint64_t words, even for binary32. */
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint64_t state = 0xc0ddf00d5ee1ULL;
static uint64_t random_bits(void) {
    state ^= state << 13;
    state ^= state >> 7;
    state ^= state << 17;
    return state;
}

static uint64_t fused(int single, uint64_t x, uint64_t y, uint64_t z) {
    uint64_t bits = 0;
    if (single) {
        float a,b,c;
        memcpy(&a,&x,4); memcpy(&b,&y,4); memcpy(&c,&z,4);
        const float result = fmaf(a,b,c);
        memcpy(&bits,&result,4);
    } else {
        double a,b,c;
        memcpy(&a,&x,8); memcpy(&b,&y,8); memcpy(&c,&z,8);
        const double result = fma(a,b,c);
        memcpy(&bits,&result,8);
    }
    return bits;
}

static void write_row(int single, uint64_t x, uint64_t y, uint64_t z) {
    uint64_t row[] = {x,y,z,fused(single,x,y,z)};
    if (fwrite(row,sizeof row,1,stdout)!=1) abort();
}

int main(int argc, char **argv) {
    assert(argc==3);
    const int single = atoi(argv[1]) == 32;
    const uint64_t sign = UINT64_C(1) << (single ? 31 : 63);
    const uint64_t tiny = UINT64_C(1) << (single ? 23 : 52);
    const uint64_t inf = sign-tiny, one = sign/2-tiny;
    const uint64_t edge[] = {0,1,2,tiny-1,tiny,tiny+1,one-tiny,one-1,one,one+1,
                             one+tiny,inf-1,inf,inf+7,inf+tiny/2+3};
    const size_t n = sizeof edge / sizeof edge[0];
    for (size_t i=0;i<2*n;i++)
        for (size_t j=0;j<2*n;j++)
            for (size_t k=0;k<2*n;k++)
                write_row(single,edge[i%n] | (i>=n?sign:0),edge[j%n] | (j>=n?sign:0),
                          edge[k%n] | (k>=n?sign:0));
    const uint64_t mask = (sign-1)|sign;
    const int count = atoi(argv[2]);
    for (int i=0; i<count; i++) {
        uint64_t x = random_bits()&mask, y = random_bits()&mask, z = random_bits()&mask;
        if (i%4==1) z = fused(single,x,y,0)^sign; /* expose product rounding */
        if (i%4==2) { /* nearby opposite terms, spanning every exponent */
            y = (y & (tiny-1)) | one;
            z = (x^sign) + (random_bits()&31) - 16;
        }
        if (i%4==3) { /* subnormal result or product */
            x &= (2*tiny-1)|sign;
            y = (y & ((tiny-1)|sign)) | (one-tiny);
            z &= (tiny-1)|sign;
        }
        write_row(single,x,y,z&mask);
    }
    return ferror(stdout) != 0;
}
