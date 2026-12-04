#include <inttypes.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MODULUS 1000000007

typedef struct {
    int64_t low;
    int64_t high;
    int64_t sum;
    int64_t *steps_list;
} Worker;

typedef struct {
    int64_t *items;
    size_t length;
    size_t capacity;
} IntVec;

static int64_t steps(int64_t start) {
    int64_t x = start, count = 0;
    while (x != 1) {
        x = x % 2 == 0 ? x / 2 : 3 * x + 1;
        count++;
    }
    return count;
}

static void *sum_steps(void *argument) {
    Worker *worker = argument;
    int64_t sum = 0;
    for (int64_t i = worker->low; i < worker->high; i++) {
        sum += steps(i + 1);
    }
    worker->sum = sum;
    return NULL;
}

static void *list_steps(void *argument) {
    Worker *worker = argument;
    worker->steps_list = malloc((size_t)(worker->high - worker->low) * sizeof *worker->steps_list);
    for (int64_t i = worker->low; i < worker->high; i++) {
        worker->steps_list[i - worker->low] = steps(i + 1);
    }
    return NULL;
}

static void extend(IntVec *vec, const int64_t *items, size_t count) {
    size_t needed = vec->length + count;
    if (needed > vec->capacity) {
        size_t doubled = vec->capacity * 2;
        vec->capacity = needed > doubled ? needed : doubled;
        vec->items = realloc(vec->items, vec->capacity * sizeof *vec->items);
    }
    memcpy(vec->items + vec->length, items, count * sizeof *items);
    vec->length = needed;
}

static void start_workers(pthread_t *threads, Worker *workers, int64_t worker_count, int64_t n, void *(*body)(void *)) {
    for (int64_t k = 0; k < worker_count; k++) {
        workers[k].low = k * n / worker_count;
        workers[k].high = (k + 1) * n / worker_count;
        if (pthread_create(&threads[k], NULL, body, &workers[k]) != 0) {
            exit(EXIT_FAILURE);
        }
    }
}

static void join_worker(pthread_t thread) {
    if (pthread_join(thread, NULL) != 0) {
        exit(EXIT_FAILURE);
    }
}

int main(void) {
    int64_t n, worker_count;
    char mode[16];
    if (scanf("%" SCNd64 " %" SCNd64 " %15s", &n, &worker_count, mode) != 3) {
        return EXIT_FAILURE;
    }
    pthread_t *threads = malloc((size_t)worker_count * sizeof *threads);
    Worker *workers = calloc((size_t)worker_count, sizeof *workers);
    if (strcmp(mode, "sum") == 0) {
        start_workers(threads, workers, worker_count, n, sum_steps);
        int64_t total = 0;
        for (int64_t k = 0; k < worker_count; k++) {
            join_worker(threads[k]);
            total += workers[k].sum;
        }
        printf("%" PRId64 "\n", total);
        free(threads);
        free(workers);
        return 0;
    }
    start_workers(threads, workers, worker_count, n, list_steps);
    IntVec all = {NULL, 0, 0};
    for (int64_t k = 0; k < worker_count; k++) {
        join_worker(threads[k]);
        extend(&all, workers[k].steps_list, (size_t)(workers[k].high - workers[k].low));
        free(workers[k].steps_list);
    }
    int64_t checksum = 0, longest = 0;
    for (size_t i = 0; i < all.length; i++) {
        int64_t count = all.items[i];
        checksum = (checksum + count * ((int64_t)i % 1000 + 1)) % MODULUS;
        longest = count > longest ? count : longest;
    }
    printf("%zu %" PRId64 " %" PRId64 "\n", all.length, checksum, longest);
    free(all.items);
    free(threads);
    free(workers);
    return 0;
}
