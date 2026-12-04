#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
int main(void) {
    int64_t n, rounds, mode;
    if (scanf("%lld %lld %lld", &n, &rounds, &mode) != 3) return 1;
    int64_t *xs = malloc(n * sizeof *xs);
    double *fs = malloc(n * sizeof *fs), *gs = malloc(n * sizeof *gs), *zs = malloc(n * sizeof *zs);
    int64_t state = 12345;
    for (int64_t i = 0; i < n; i++) { state = (state * 1103515245 + 12345) % 2147483648LL; xs[i] = state % 100000; }
    for (int64_t i = 0; i < n; i++) fs[i] = (double)xs[i] * 0.001;
    for (int64_t i = 0; i < n; i++) gs[i] = fs[n - 1 - i];
    int64_t total = 0; double ftotal = 0.0;
    for (int64_t r = 0; r < rounds; r++) {
        if (mode == 0) { int64_t s = 0; for (int64_t i = 0; i < n; i++) s += xs[i]; total += s; }
        else if (mode == 1) { int64_t s = 0; for (int64_t i = 0; i < n; i++) s += xs[i] * xs[i]; total += s; }
        else if (mode == 2) { int64_t b = xs[0]; for (int64_t i = 0; i < n; i++) b = xs[i] > b ? xs[i] : b; total += b + r; }
        else if (mode == 3) { int64_t c = 0; for (int64_t i = 0; i < n; i++) c += xs[i] % 2 == 0; total += c; }
        else if (mode == 4) { double d = 0.0; for (int64_t i = 0; i < n; i++) d += fs[i] * gs[i]; ftotal += d; }
        else { double a = (double)r * 0.5; for (int64_t i = 0; i < n; i++) zs[i] = fs[i] * a + gs[i]; ftotal += zs[r % n]; }
    }
    printf("%lld %.17g\n", total, ftotal);
    return 0;
}
