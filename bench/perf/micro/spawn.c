#include <inttypes.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct {
    int64_t input;
    int64_t output;
} DoublingTask;

static void *double_input(void *argument) {
    DoublingTask *task = argument;
    task->output = task->input * 2;
    return NULL;
}

static int64_t spawn_and_join(int64_t input) {
    DoublingTask task = {input, 0};
    pthread_t thread;
    if (pthread_create(&thread, NULL, double_input, &task) != 0) {
        exit(EXIT_FAILURE);
    }
    if (pthread_join(thread, NULL) != 0) {
        exit(EXIT_FAILURE);
    }
    return task.output;
}

int main(void) {
    int64_t n;
    if (scanf("%" SCNd64, &n) != 1) {
        return EXIT_FAILURE;
    }
    int64_t total = 0;
    for (int64_t i = 0; i < n; i++) {
        total += spawn_and_join(i);
    }
    printf("%" PRId64 "\n", total);
    return 0;
}
