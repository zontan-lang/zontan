#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
__attribute__((noinline)) static int64_t steps(int64_t start) {
    int64_t x = start, count = 0;
    const uint64_t K = 3074457345618258602ULL;
    while (x != 1) {
        int64_t h = x >> 1;
        int64_t t = (int64_t)(3 * (uint64_t)x + 1);
        int64_t odd = x & 1;
        if (__builtin_expect(odd & ((uint64_t)x + K > 2 * K), 0)) abort();
        x = odd ? t : h;
        if (__builtin_add_overflow(count, (int64_t)1, &count)) abort();
    }
    return count;
}
int main(void) {
    int64_t n; if (scanf("%lld", &n) != 1) return 1;
    int64_t total = 0;
    for (int64_t i = 0; i < n; i++) total += steps(i + 1);
    printf("%lld\n", total);
    return 0;
}
