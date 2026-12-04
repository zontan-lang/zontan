#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define MINIMUM_PUSH_CAPACITY 4

static int64_t max_of(int64_t a, int64_t b) {
    return a > b ? a : b;
}

static int64_t min_of(int64_t a, int64_t b) {
    return a < b ? a : b;
}

static int64_t *sequence(size_t length, int64_t seed) {
    int64_t *items = malloc(length * sizeof *items);
    int64_t state = seed;
    for (size_t i = 0; i < length; i++) {
        state = (state * 1103515245 + 12345) % 2147483648;
        items[i] = (state / 65536) % 4;
    }
    return items;
}

static int64_t **lcs_table(const int64_t *a, size_t a_length, const int64_t *b, size_t b_length) {
    int64_t **table = malloc((a_length + 1) * sizeof *table);
    for (size_t i = 0; i <= a_length; i++) {
        table[i] = calloc(b_length + 1, sizeof **table);
    }
    for (size_t i = 1; i <= a_length; i++) {
        for (size_t j = 1; j <= b_length; j++) {
            table[i][j] = a[i - 1] == b[j - 1]
                ? table[i - 1][j - 1] + 1
                : max_of(table[i - 1][j], table[i][j - 1]);
        }
    }
    return table;
}

static void free_table(int64_t **table, size_t row_count) {
    for (size_t i = 0; i < row_count; i++) {
        free(table[i]);
    }
    free(table);
}

typedef struct {
    int64_t *items;
    size_t length;
    size_t capacity;
} IntVec;

static void push(IntVec *vec, int64_t item) {
    if (vec->length == vec->capacity) {
        size_t doubled = vec->capacity * 2;
        vec->capacity = doubled > MINIMUM_PUSH_CAPACITY ? doubled : MINIMUM_PUSH_CAPACITY;
        vec->items = realloc(vec->items, vec->capacity * sizeof *vec->items);
    }
    vec->items[vec->length++] = item;
}

static int64_t edit_distance(const int64_t *a, size_t a_length, const int64_t *b, size_t b_length) {
    int64_t *previous = malloc((b_length + 1) * sizeof *previous);
    for (size_t j = 0; j <= b_length; j++) {
        previous[j] = (int64_t)j;
    }
    for (size_t i = 1; i <= a_length; i++) {
        IntVec current = {malloc(sizeof *current.items), 1, 1};
        current.items[0] = (int64_t)i;
        for (size_t j = 1; j <= b_length; j++) {
            int64_t substitute = previous[j - 1] + (a[i - 1] == b[j - 1] ? 0 : 1);
            push(&current, min_of(min_of(substitute, previous[j] + 1), current.items[j - 1] + 1));
        }
        free(previous);
        previous = current.items;
    }
    int64_t distance = previous[b_length];
    free(previous);
    return distance;
}

int main(void) {
    size_t n;
    if (scanf("%zu", &n) != 1) {
        return EXIT_FAILURE;
    }
    size_t a_length = n;
    size_t b_length = n + n / 10;
    int64_t *a = sequence(a_length, 3);
    int64_t *b = sequence(b_length, 5);
    int64_t **table = lcs_table(a, a_length, b, b_length);
    int64_t diagonal = 0;
    for (size_t k = 0; k <= a_length; k++) {
        diagonal = (diagonal + table[k][k * b_length / a_length]) % 1000000007;
    }
    int64_t lcs_length = table[a_length][b_length];
    int64_t distance = edit_distance(a, a_length, b, b_length);
    printf("%" PRId64 " %" PRId64 " %" PRId64 "\n", lcs_length, diagonal, distance);
    free_table(table, a_length + 1);
    free(a);
    free(b);
    return 0;
}
