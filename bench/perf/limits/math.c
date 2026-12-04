#include <math.h>
#include <stdio.h>
#include <stdlib.h>

static long read_number(void) {
    char line[64];
    if (!fgets(line, sizeof line, stdin)) return 0;
    return strtol(line, NULL, 10);
}

int main(void) {
    long n = read_number();
    long which = read_number();
    double acc = 0.0;
    for (long i = 0; i < n; i++) {
        double x = (double)(i % 10000) * 0.00123 + 0.001;
        switch (which) {
        case 0: acc = acc + exp(x); break;
        case 1: acc = acc + sin(x); break;
        case 2: acc = acc + cos(x); break;
        case 3: acc = acc + log(x); break;
        case 4: acc = acc + atan2(x, 1.5); break;
        default: acc = acc + exp(x) + sin(x) + cos(x) + log(x) + atan2(x, 1.5); break;
        }
    }
    printf("%.17g\n", acc);
    return 0;
}
