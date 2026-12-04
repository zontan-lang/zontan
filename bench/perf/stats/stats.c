#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define ROUNDS 100

int main(void) {
    int64_t n;
    if (scanf("%lld", &n) != 1) return 1;
    int64_t *xs = malloc(n * sizeof *xs);
    double *fs = malloc(n * sizeof *fs), *gs = malloc(n * sizeof *gs);
    int64_t state = 12345;
    for (int64_t i = 0; i < n; i++) {
        state = (state * 1103515245 + 12345) % 2147483648LL;
        xs[i] = state % 100000;
    }
    for (int64_t i = 0; i < n; i++) fs[i] = (double)xs[i] * 0.001;
    for (int64_t i = 0; i < n; i++) gs[i] = fs[n - 1 - i];
    int64_t total = 0;
    double ftotal = 0.0;
    for (int64_t r = 0; r < ROUNDS; r++) {
        int64_t sum = 0;
        for (int64_t i = 0; i < n; i++) sum += xs[i];
        total += sum;
        int64_t squares = 0;
        for (int64_t i = 0; i < n; i++) squares += xs[i] * xs[i];
        total += squares;
        int64_t best = xs[0];
        for (int64_t i = 0; i < n; i++) best = xs[i] > best ? xs[i] : best;
        total += best + r;
        int64_t evens = 0;
        for (int64_t i = 0; i < n; i++) evens += xs[i] % 2 == 0;
        total += evens;
        int64_t limit = r * 997 % 90000;
        int64_t *picked = malloc(n * sizeof *picked);
        int64_t count = 0;
        for (int64_t i = 0; i < n; i++)
            if (xs[i] > limit) picked[count++] = xs[i];
        total += count + picked[r % count];
        free(picked);
        double dot = 0.0;
        for (int64_t i = 0; i < n; i++) dot += fs[i] * gs[i];
        ftotal += dot;
        double a = (double)r * 0.5;
        double *zs = malloc(n * sizeof *zs);
        for (int64_t i = 0; i < n; i++) zs[i] = fs[i] * a + gs[i];
        ftotal += zs[r % n];
        free(zs);
        double *scaled = malloc(n * sizeof *scaled);
        for (int64_t i = 0; i < n; i++) scaled[i] = fs[i] * a + 1.0;
        ftotal += scaled[(r * 7) % n];
        free(scaled);
    }
    printf("%lld %.17g\n", (long long)total, ftotal);
    return 0;
}
