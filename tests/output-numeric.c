/* A second host for exactly the same bodies as the Wasm numeric tests.
 * Read four words and return the complete output buffers on each row. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>

typedef uint64_t Word;
extern void wide(void *,Word,Word,Word,Word);
extern void float32(void *,Word,Word,Word);
extern void float64(void *,Word,Word,Word);
#define LABEL_(x) #x
#define LABEL(x) LABEL_(x)
extern Word fused32(Word,Word,Word) __asm__(LABEL(__USER_LABEL_PREFIX__) "fma32");
extern Word fused64(Word,Word,Word) __asm__(LABEL(__USER_LABEL_PREFIX__) "fma64");
extern void vectors(void *);

int main(int argc, char **argv) {
    if (argc!=2) return 2;
    const int rows = atoi(argv[1]);
    Word v[4];
    for (int row=0; row<rows; ++row) {
        if (fread(v,sizeof v,1,stdin)!=1) return 3;
        _Alignas(16) unsigned char buf[624];
        wide(buf,v[0],v[1],v[2],v[3]);
        fwrite(buf,408,1,stdout);
        float32(buf,v[0],v[1],v[2]);
        fwrite(buf,312,1,stdout);
        float64(buf,v[0],v[1],v[2]);
        fwrite(buf,312,1,stdout);
        memcpy(buf,v,sizeof v);
        vectors(buf);
        fwrite(buf,624,1,stdout);
        Word results[] = {fused32(v[0],v[1],v[2]),fused64(v[0],v[1],v[2])};
        fwrite(results,sizeof results,1,stdout);
    }
    return ferror(stdout) || ferror(stdin);
}
