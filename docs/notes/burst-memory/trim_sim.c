#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>

#define REGION (64ul << 20)
#define HEADER (64ul << 10)
#define UNIT 256ul
#define LINK 8

static uint64_t *cover;
static uintptr_t first_region;

static double now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e3 + t.tv_nsec / 1e6;
}

static long rss_mb(void) {
    long pages = 0, resident = 0;
    FILE *f = fopen("/proc/self/statm", "r");
    if (fscanf(f, "%ld %ld", &pages, &resident) != 2) resident = -1;
    fclose(f);
    return resident * 4096 / (1 << 20);
}

static size_t unit_of(uintptr_t address) { return (address - first_region) / UNIT; }
static int covered(size_t unit) { return (cover[unit >> 6] >> (unit & 63)) & 1; }
static void cover_range(uintptr_t start, uintptr_t end) {
    for (size_t unit = unit_of(start); unit < unit_of(end); unit++) cover[unit >> 6] |= 1ull << (unit & 63);
}
static void uncover_units(size_t first, size_t last) {
    for (size_t unit = first; unit < last; unit++) cover[unit >> 6] &= ~(1ull << (unit & 63));
}

int main(int argc, char **argv) {
    if (argc != 5) {
        fprintf(stderr, "usage: trim_sim <blocks> <block bytes> <keep one in N, 0 = none> <release unit bytes>\n");
        return 2;
    }
    size_t count = strtoul(argv[1], 0, 10), size = strtoul(argv[2], 0, 10);
    size_t keep_every = strtoul(argv[3], 0, 10);
    uintptr_t release_unit = strtoul(argv[4], 0, 10);
    size_t regions = (count * size) / (REGION - HEADER) + 1, span = regions * REGION;
    char *mapping = mmap(0, span + REGION, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    first_region = ((uintptr_t)mapping + REGION - 1) & ~(REGION - 1);
    size_t units = span / UNIT;
    cover = calloc(units / 64, 8);
    uintptr_t *blocks = malloc(count * sizeof *blocks);
    uintptr_t region = first_region, cursor = region + HEADER, limit = region + REGION;
    for (size_t i = 0; i < count; i++) {
        if (cursor + size > limit) {
            region += REGION;
            cursor = region + HEADER;
            limit = region + REGION;
        }
        blocks[i] = cursor;
        memset((void *)cursor, 1, size);
        cursor += size;
    }
    uintptr_t head = 0;
    size_t listed = 0;
    for (size_t i = 0; i < count; i++) {
        if (keep_every && i % keep_every == 0) continue;
        *(uintptr_t *)(blocks[i] + LINK) = head;
        head = blocks[i];
        listed++;
    }
    long before = rss_mb();

    double t0 = now_ms();
    for (uintptr_t block = head; block; block = *(uintptr_t *)(block + LINK)) cover_range(block, block + size);
    cover_range(cursor, limit);

    double t1 = now_ms();
    uintptr_t *hole_start = malloc(units * sizeof *hole_start), *hole_end = malloc(units * sizeof *hole_end);
    size_t holes = 0, unit = 0;
    while (unit < units) {
        if (!covered(unit)) {
            unit++;
            continue;
        }
        size_t first = unit;
        while (unit < units && covered(unit)) unit++;
        uintptr_t start = first_region + first * UNIT, end = first_region + unit * UNIT;
        uintptr_t inner_start = (start + release_unit - 1) & ~(release_unit - 1), inner_end = end & ~(release_unit - 1);
        if (inner_end > inner_start) {
            hole_start[holes] = inner_start;
            hole_end[holes] = inner_end;
            holes++;
        } else {
            uncover_units(first, unit);
        }
    }

    double t2 = now_ms();
    size_t dropped = 0;
    for (uintptr_t *link = &head; *link;) {
        uintptr_t block = *link;
        if (covered(unit_of(block))) {
            *link = *(uintptr_t *)(block + LINK);
            dropped++;
        } else {
            link = (uintptr_t *)(block + LINK);
        }
    }

    double t3 = now_ms();
    for (size_t h = 0; h < holes; h++) madvise((void *)hole_start[h], hole_end[h] - hole_start[h], MADV_DONTNEED);
    double t4 = now_ms();

    printf("%zu x %zu B, keep 1/%zu, unit %lu KB: RSS %ld -> %ld MB, %zu holes, %zu of %zu listed blocks dropped; "
           "walk 1 %.1f ms, scan %.1f ms, walk 2 %.1f ms, madvise %.1f ms\n",
           count, size, keep_every, (unsigned long)(release_unit >> 10), before, rss_mb(), holes, dropped, listed,
           t1 - t0, t2 - t1, t3 - t2, t4 - t3);
    return 0;
}
