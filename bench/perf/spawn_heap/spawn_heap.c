#include <inttypes.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define ITEMS_PER_MEGABYTE 8000
#define PADDING_LENGTH 80
#define RECORD_BUFFER_SIZE 128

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
    size_t megabytes;
    int64_t count;
    if (scanf("%zu %" SCNd64, &megabytes, &count) != 2) {
        return EXIT_FAILURE;
    }
    char padding[PADDING_LENGTH + 1];
    memset(padding, '.', PADDING_LENGTH);
    padding[PADDING_LENGTH] = '\0';
    size_t heap_length = megabytes * ITEMS_PER_MEGABYTE;
    char **heap = malloc(heap_length * sizeof *heap);
    for (size_t i = 0; i < heap_length; i++) {
        char record[RECORD_BUFFER_SIZE];
        snprintf(record, sizeof record, "record-%zu-%s", i, padding);
        heap[i] = strdup(record);
    }
    int64_t total = 0;
    for (int64_t k = 0; k < count; k++) {
        total += spawn_and_join(k);
    }
    printf("%zu %" PRId64 "\n", heap_length, total);
    for (size_t i = 0; i < heap_length; i++) {
        free(heap[i]);
    }
    free(heap);
    return 0;
}
