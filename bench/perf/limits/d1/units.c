#define _GNU_SOURCE
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define ALLOCATOR_PAGE 65536
#define TASK_HEAP_BYTES (64L << 20)

static int gate[2];
static int ready[2];
static long heap_pages;
static long stack_kb;

static double now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e3 + t.tv_nsec / 1e6;
}

static void touch_stack(long kilobytes) {
    volatile char frame[1024];
    memset((char *)frame, 1, sizeof frame);
    if (kilobytes > 1) {
        touch_stack(kilobytes - 1);
    }
}

static void unit_body(void) {
    if (heap_pages > 0) {
        char *heap = mmap(NULL, TASK_HEAP_BYTES, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
        for (long p = 0; p < heap_pages; p++) {
            heap[p * ALLOCATOR_PAGE] = 1;
        }
    }
    touch_stack(stack_kb);
    char byte = 1;
    if (write(ready[1], &byte, 1) != 1) {
        exit(2);
    }
    if (read(gate[0], &byte, 1) < 0) {
        exit(3);
    }
}

static void *thread_unit(void *unused) {
    (void)unused;
    unit_body();
    return NULL;
}

int main(int argc, char **argv) {
    if (argc != 6) {
        fprintf(stderr, "usage: units <thread|fork> <count> <heap pages> <stack KB> <thread stack bytes>\n");
        return 1;
    }
    const char *mode = argv[1];
    long count = atol(argv[2]);
    heap_pages = atol(argv[3]);
    stack_kb = atol(argv[4]);
    size_t thread_stack = (size_t)atol(argv[5]);
    if (pipe(gate) != 0 || pipe(ready) != 0) {
        return 1;
    }
    double started = now_ms();
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    if (thread_stack) {
        pthread_attr_setstacksize(&attr, thread_stack);
    }
    for (long i = 0; i < count; i++) {
        if (strcmp(mode, "thread") == 0) {
            pthread_t thread;
            if (pthread_create(&thread, &attr, thread_unit, NULL) != 0) {
                fprintf(stderr, "pthread_create failed at %ld\n", i);
                return 1;
            }
        } else if (fork() == 0) {
            close(gate[1]);
            close(ready[0]);
            unit_body();
            _exit(0);
        }
    }
    char byte;
    for (long i = 0; i < count; i++) {
        if (read(ready[0], &byte, 1) != 1) {
            return 1;
        }
    }
    printf("ready %s count=%ld start_ms=%.1f\n", mode, count, now_ms() - started);
    fflush(stdout);
    if (read(0, &byte, 1) < 0) {
        return 1;
    }
    close(gate[1]);
    if (strcmp(mode, "fork") == 0) {
        while (wait(NULL) > 0) {
        }
    }
    return 0;
}
