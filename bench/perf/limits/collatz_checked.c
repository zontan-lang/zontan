#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
__attribute__((noinline)) static int64_t steps(int64_t start) {
    int64_t x = start, count = 0;
    while (x != 1) {
        if (x % 2 == 0) { x = x / 2; }
        else {
            int64_t t;
            if (__builtin_mul_overflow(x, (int64_t)3, &t)) abort();
            if (__builtin_add_overflow(t, (int64_t)1, &x)) abort();
        }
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
