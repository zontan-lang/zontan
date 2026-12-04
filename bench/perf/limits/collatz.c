#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
__attribute__((noinline)) static int64_t steps(int64_t start) {
    int64_t x = start, count = 0;
    while (x != 1) {
        x = x % 2 == 0 ? x / 2 : 3 * x + 1;
        count++;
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
