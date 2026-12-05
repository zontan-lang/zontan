#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MODULUS 1000003
#define MAX_DEPTH 8
#define ROUNDS 4

typedef struct {
    long state;
} Rng;

typedef struct {
    uint8_t *data;
    size_t len;
    size_t cap;
} Buffer;

typedef struct {
    const uint8_t *src;
    size_t len;
    size_t pos;
} Parser;

static long next(Rng *rng, long bound) {
    rng->state = (rng->state * 1103515245 + 12345) % 2147483648;
    return (rng->state / 65536) % bound;
}

static void push(Buffer *b, uint8_t byte) {
    if (b->len == b->cap) {
        b->cap = b->cap ? b->cap * 2 : 1024;
        b->data = realloc(b->data, b->cap);
    }
    b->data[b->len++] = byte;
}

static void push_number(Buffer *b, long value) {
    char digits[24];
    int count = snprintf(digits, sizeof digits, "%ld", value);
    for (int i = 0; i < count; i++) {
        push(b, (uint8_t)digits[i]);
    }
}

static void generate(int depth, Rng *rng, Buffer *out) {
    long kind = next(rng, 5);
    if (depth == 0 || kind < 2) {
        push_number(out, next(rng, 10000));
        return;
    }
    if (kind == 4) {
        push(out, '(');
        generate(depth - 1, rng, out);
        push(out, ')');
        return;
    }
    generate(depth - 1, rng, out);
    int spaced = next(rng, 2) == 0;
    long pick = next(rng, 3);
    uint8_t operator = pick == 0 ? '+' : pick == 1 ? '-' : '*';
    if (spaced) {
        push(out, ' ');
        push(out, operator);
        push(out, ' ');
    } else {
        push(out, operator);
    }
    generate(depth - 1, rng, out);
}

static Buffer source(long statements) {
    Rng rng = {7};
    Buffer out = {0, 0, 0};
    for (long i = 0; i < statements; i++) {
        generate(MAX_DEPTH, &rng, &out);
        push(&out, ';');
    }
    return out;
}

static void skip_spaces(Parser *p) {
    while (p->pos < p->len && p->src[p->pos] == ' ') {
        p->pos++;
    }
}

static long parse_number(Parser *p) {
    long value = 0;
    while (p->pos < p->len && p->src[p->pos] >= '0' && p->src[p->pos] <= '9') {
        value = value * 10 + (p->src[p->pos] - '0');
        p->pos++;
    }
    return value;
}

static long parse_sum(Parser *p);

static long parse_factor(Parser *p) {
    skip_spaces(p);
    if (p->src[p->pos] == '(') {
        p->pos++;
        long value = parse_sum(p);
        skip_spaces(p);
        p->pos++;
        return value;
    }
    return parse_number(p);
}

static long parse_product(Parser *p) {
    long value = parse_factor(p);
    skip_spaces(p);
    while (p->src[p->pos] == '*') {
        p->pos++;
        value = value * parse_factor(p) % MODULUS;
        skip_spaces(p);
    }
    return value;
}

static long parse_sum(Parser *p) {
    long value = parse_product(p);
    while (p->src[p->pos] == '+' || p->src[p->pos] == '-') {
        int plus = p->src[p->pos] == '+';
        p->pos++;
        long right = parse_product(p);
        value = plus ? (value + right) % MODULUS : (value + MODULUS - right) % MODULUS;
    }
    return value;
}

static void parse_all(const uint8_t *src, size_t len, long *checksum, long *count) {
    Parser p = {src, len, 0};
    *checksum = 0;
    *count = 0;
    while (p.pos < p.len) {
        long value = parse_sum(&p);
        p.pos++;
        *checksum = (*checksum * 31 + value) % MODULUS;
        (*count)++;
    }
}

int main(void) {
    long n = 0;
    if (scanf("%ld", &n) != 1) {
        return 1;
    }
    Buffer src = source(n);
    long checksum = 0;
    long count = 0;
    for (int i = 0; i < ROUNDS; i++) {
        long round_checksum, round_count;
        parse_all(src.data, src.len, &round_checksum, &round_count);
        checksum = (checksum * 31 + round_checksum) % MODULUS;
        count += round_count;
    }
    printf("bytes %zu\n", src.len);
    printf("statements %ld\n", count);
    printf("checksum %ld\n", checksum);
    free(src.data);
    return 0;
}
