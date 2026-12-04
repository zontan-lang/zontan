#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define SHARED_BIT (1ULL << 55)
#define CLASS_SHIFT 56
#define RECORD_BYTES 112

static double now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e3 + t.tv_nsec / 1e6;
}

static uint64_t *build_records(long count, char *arena) {
    uint64_t *list = malloc(count * sizeof *list);
    for (long i = 0; i < count; i++) {
        uint64_t *record = (uint64_t *)(arena + i * RECORD_BYTES);
        record[0] = (7ULL << CLASS_SHIFT) | 1;
        record[1] = 90;
        snprintf((char *)(record + 2), RECORD_BYTES - 16, "record-%ld-....................................................................", i);
        list[i] = (uint64_t)record;
    }
    return list;
}

static long mark_shared(uint64_t *list, long count) {
    long marked = 0;
    for (long i = 0; i < count; i++) {
        uint64_t *record = (uint64_t *)list[i];
        uint64_t header = record[0];
        if (!(header & SHARED_BIT)) {
            record[0] = header | SHARED_BIT;
            marked++;
        }
    }
    return marked;
}

static long count_foreign(uint64_t *list, long count, char *arena, long arena_bytes) {
    long foreign = 0;
    for (long i = 0; i < count; i++) {
        uint64_t *record = (uint64_t *)list[i];
        if ((record[0] & SHARED_BIT) && ((char *)record < arena || (char *)record >= arena + arena_bytes)) {
            record[0] += 1;
            foreign++;
        }
    }
    return foreign;
}

static uint64_t *deep_copy(uint64_t *list, long count, char *target) {
    uint64_t *copy = malloc(count * sizeof *copy);
    for (long i = 0; i < count; i++) {
        memcpy(target + i * RECORD_BYTES, (char *)list[i], RECORD_BYTES);
        copy[i] = (uint64_t)(target + i * RECORD_BYTES);
    }
    return copy;
}

int main(int argc, char **argv) {
    long count = argc > 1 ? atol(argv[1]) : 1600000;
    long bytes = count * RECORD_BYTES;
    char *arena = malloc(bytes);
    char *other = malloc(bytes);
    memset(other, 0, bytes);
    uint64_t *list = build_records(count, arena);
    double t0 = now_ms();
    long marked = mark_shared(list, count);
    double t1 = now_ms();
    long again = mark_shared(list, count);
    double t2 = now_ms();
    long foreign = count_foreign(list, count, other, bytes);
    double t3 = now_ms();
    uint64_t *copy = deep_copy(list, count, other);
    double t4 = now_ms();
    printf("items=%ld mark_first_ms=%.2f (%.1f ns/item, %ld) mark_again_ms=%.2f (%ld) result_walk_ms=%.2f (%ld) deep_copy_ms=%.2f (%p)\n",
           count, t1 - t0, (t1 - t0) * 1e6 / count, marked, t2 - t1, again, t3 - t2, foreign, t4 - t3, (void *)copy[count - 1]);
    return 0;
}
