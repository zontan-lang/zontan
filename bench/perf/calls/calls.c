#include <stdio.h>

#define TAK_ROUNDS 30
#define ACK_ROUNDS 10

static long fib(long n) {
    if (n < 2) {
        return n;
    }
    return fib(n - 1) + fib(n - 2);
}

static long tak(long x, long y, long z) {
    if (y >= x) {
        return z;
    }
    return tak(tak(x - 1, y, z), tak(y - 1, z, x), tak(z - 1, x, y));
}

static long ack(long m, long n) {
    if (m == 0) {
        return n + 1;
    }
    if (n == 0) {
        return ack(m - 1, 1);
    }
    return ack(m - 1, ack(m, n - 1));
}

int main(void) {
    long n = 0;
    if (scanf("%ld", &n) != 1) {
        return 1;
    }
    long tak_total = 0;
    for (long r = 0; r < TAK_ROUNDS; r++) {
        tak_total += tak(24 + r % 3, 16, 8);
    }
    long ack_total = 0;
    for (long r = 0; r < ACK_ROUNDS; r++) {
        ack_total += ack(2, 300 + r) + ack(3, 6);
    }
    printf("fib %ld\n", fib(n));
    printf("tak %ld\n", tak_total);
    printf("ack %ld\n", ack_total);
    return 0;
}
