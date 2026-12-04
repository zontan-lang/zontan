#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    int64_t checksum;
    int64_t max_flips;
} FannkuchResult;

static int64_t count_flips(const size_t *start, size_t *perm, size_t n) {
    memcpy(perm, start, n * sizeof *perm);
    int64_t flips = 0;
    size_t k = perm[0];
    while (k != 0) {
        for (size_t low = 0, high = k; low < high; low++, high--) {
            size_t swapped = perm[low];
            perm[low] = perm[high];
            perm[high] = swapped;
        }
        flips++;
        k = perm[0];
    }
    return flips;
}

static void rotate_left_by_one(size_t *items, size_t last) {
    size_t first = items[0];
    for (size_t i = 0; i < last; i++) {
        items[i] = items[i + 1];
    }
    items[last] = first;
}

static FannkuchResult fannkuch(size_t n) {
    size_t *perm1 = malloc(n * sizeof *perm1);
    for (size_t i = 0; i < n; i++) {
        perm1[i] = i;
    }
    size_t *perm = calloc(n, sizeof *perm);
    size_t *count = calloc(n, sizeof *count);
    int64_t max_flips = 0, checksum = 0, perm_count = 0;
    size_t r = n;
    for (;;) {
        while (r != 1) {
            count[r - 1] = r;
            r--;
        }
        int64_t flips = count_flips(perm1, perm, n);
        max_flips = flips > max_flips ? flips : max_flips;
        checksum += perm_count % 2 == 0 ? flips : -flips;
        for (;;) {
            if (r == n) {
                free(perm1);
                free(perm);
                free(count);
                FannkuchResult result = {checksum, max_flips};
                return result;
            }
            rotate_left_by_one(perm1, r);
            count[r]--;
            if (count[r] > 0) {
                break;
            }
            r++;
        }
        perm_count++;
    }
}

int main(void) {
    size_t n;
    if (scanf("%zu", &n) != 1) {
        return EXIT_FAILURE;
    }
    FannkuchResult result = fannkuch(n);
    printf("%" PRId64 "\n", result.checksum);
    printf("Pfannkuchen(%zu) = %" PRId64 "\n", n, result.max_flips);
    return 0;
}
