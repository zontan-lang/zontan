#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static double matrix_at(size_t i, size_t j) {
    return 1.0 / (double)((i + j) * (i + j + 1) / 2 + i + 1);
}

static double *times(const double *v, size_t n) {
    double *result = malloc(n * sizeof *result);
    for (size_t i = 0; i < n; i++) {
        double sum = 0.0;
        for (size_t j = 0; j < n; j++) {
            sum += matrix_at(i, j) * v[j];
        }
        result[i] = sum;
    }
    return result;
}

static double *times_transposed(const double *v, size_t n) {
    double *result = malloc(n * sizeof *result);
    for (size_t i = 0; i < n; i++) {
        double sum = 0.0;
        for (size_t j = 0; j < n; j++) {
            sum += matrix_at(j, i) * v[j];
        }
        result[i] = sum;
    }
    return result;
}

static double *times_then_times_transposed(const double *v, size_t n) {
    double *middle = times(v, n);
    double *result = times_transposed(middle, n);
    free(middle);
    return result;
}

static void print_shortest(double value) {
    char scientific[40];
    int digits = 1;
    for (; digits < 17; digits++) {
        snprintf(scientific, sizeof scientific, "%.*e", digits - 1, value);
        if (strtod(scientific, NULL) == value) {
            break;
        }
    }
    snprintf(scientific, sizeof scientific, "%.*e", digits - 1, value);
    int exponent = atoi(strchr(scientific, 'e') + 1);
    int decimals = digits - 1 - exponent;
    printf("%.*f\n", decimals > 0 ? decimals : 0, value);
}

int main(void) {
    size_t n;
    if (scanf("%zu", &n) != 1) {
        return EXIT_FAILURE;
    }
    double *u = malloc(n * sizeof *u);
    for (size_t i = 0; i < n; i++) {
        u[i] = 1.0;
    }
    double *v = malloc(n * sizeof *v);
    memcpy(v, u, n * sizeof *v);
    for (int round = 0; round < 10; round++) {
        double *next_v = times_then_times_transposed(u, n);
        free(v);
        v = next_v;
        double *next_u = times_then_times_transposed(v, n);
        free(u);
        u = next_u;
    }
    double vbv = 0.0, vv = 0.0;
    for (size_t i = 0; i < n; i++) {
        vbv += u[i] * v[i];
    }
    for (size_t i = 0; i < n; i++) {
        vv += v[i] * v[i];
    }
    print_shortest(sqrt(vbv / vv));
    free(u);
    free(v);
    return 0;
}
