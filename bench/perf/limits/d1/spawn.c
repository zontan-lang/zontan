#define _GNU_SOURCE
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#ifdef __linux__
#include <linux/futex.h>
#include <sys/syscall.h>
#endif

#define ITEMS_PER_MEGABYTE 8000
#define TASK_HEAP_BYTES (64L << 20)
#define TASK_STACK_BYTES (8L << 20)
#define SIZE_CLASSES_TOUCHED 8
#define ALLOCATOR_PAGE 65536

static double now_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e6 + t.tv_nsec / 1e3;
}

static char **build_heap(long megabytes) {
    long count = megabytes * ITEMS_PER_MEGABYTE;
    char **heap = malloc((count + 1) * sizeof *heap);
    char record[128];
    for (long i = 0; i < count; i++) {
        snprintf(record, sizeof record, "record-%ld-................................................................................", i);
        heap[i] = strdup(record);
    }
    heap[count] = NULL;
    return heap;
}

static int64_t fork_task(int64_t input) {
    int ends[2];
    if (pipe(ends) != 0) {
        exit(2);
    }
    pid_t pid = fork();
    if (pid == 0) {
        int64_t output = input * 2;
        ssize_t written = write(ends[1], &output, sizeof output);
        _exit(written == sizeof output ? 0 : 1);
    }
    close(ends[1]);
    int64_t output = 0;
    ssize_t got = read(ends[0], &output, sizeof output);
    close(ends[0]);
    int status;
    waitpid(pid, &status, 0);
    return got == sizeof output ? output : -1;
}

typedef struct {
    int64_t input;
    int64_t output;
} Job;

static void *double_job(void *argument) {
    Job *job = argument;
    job->output = job->input * 2;
    return NULL;
}

static int64_t pthread_task(int64_t input, size_t stack_bytes) {
    Job job = {input, 0};
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    if (stack_bytes) {
        pthread_attr_setstacksize(&attr, stack_bytes);
    }
    pthread_t thread;
    if (pthread_create(&thread, &attr, double_job, &job) != 0) {
        exit(3);
    }
    pthread_join(thread, NULL);
    pthread_attr_destroy(&attr);
    return job.output;
}

static void touch_task_heap(void) {
    char *heap = mmap(NULL, TASK_HEAP_BYTES, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    if (heap == MAP_FAILED) {
        exit(4);
    }
    for (int c = 0; c < SIZE_CLASSES_TOUCHED; c++) {
        heap[(long)c * ALLOCATOR_PAGE] = 1;
    }
    munmap(heap, TASK_HEAP_BYTES);
}

static void *heap_job(void *argument) {
    touch_task_heap();
    return double_job(argument);
}

static int64_t pthread_heap_task(int64_t input) {
    Job job = {input, 0};
    pthread_t thread;
    if (pthread_create(&thread, NULL, heap_job, &job) != 0) {
        exit(3);
    }
    pthread_join(thread, NULL);
    return job.output;
}

#ifdef __linux__
typedef struct {
    Job job;
    volatile int tid;
} CloneTask;

static int clone_entry(void *argument) {
    CloneTask *task = argument;
    task->job.output = task->job.input * 2;
    return 0;
}

static void futex_wait_zero(volatile int *word) {
    int seen;
    while ((seen = *word) != 0) {
        syscall(SYS_futex, word, FUTEX_WAIT, seen, NULL, NULL, 0);
    }
}

static char *cached_stack;

static int64_t clone_task(int64_t input, int reuse_stack) {
    char *stack = cached_stack;
    if (!reuse_stack || !stack) {
        stack = mmap(NULL, TASK_STACK_BYTES, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE | MAP_STACK, -1, 0);
        if (stack == MAP_FAILED) {
            exit(5);
        }
    }
    CloneTask task = {{input, 0}, 0};
    int flags = CLONE_VM | CLONE_FS | CLONE_FILES | CLONE_SIGHAND | CLONE_THREAD | CLONE_SYSVSEM | CLONE_PARENT_SETTID | CLONE_CHILD_CLEARTID;
    int tid = clone(clone_entry, stack + TASK_STACK_BYTES, flags, &task, &task.tid, NULL, &task.tid);
    if (tid < 0) {
        exit(6);
    }
    futex_wait_zero(&task.tid);
    if (reuse_stack) {
        cached_stack = stack;
    } else {
        munmap(stack, TASK_STACK_BYTES);
    }
    return task.job.output;
}

static volatile int pool_request;
static volatile int pool_done;
static Job pool_job;

static void futex_wake(volatile int *word) {
    syscall(SYS_futex, word, FUTEX_WAKE, 1, NULL, NULL, 0);
}

static void futex_wait_value(volatile int *word, int value) {
    while (*word == value) {
        syscall(SYS_futex, word, FUTEX_WAIT, value, NULL, NULL, 0);
    }
}

static void *pool_worker(void *unused) {
    (void)unused;
    int served = 0;
    while (1) {
        futex_wait_value(&pool_request, served);
        served = pool_request;
        pool_job.output = pool_job.input * 2;
        __atomic_store_n(&pool_done, served, __ATOMIC_RELEASE);
        futex_wake(&pool_done);
    }
    return NULL;
}

static int64_t pool_task(int64_t input) {
    pool_job.input = input;
    int next = pool_request + 1;
    __atomic_store_n(&pool_request, next, __ATOMIC_RELEASE);
    futex_wake(&pool_request);
    futex_wait_value(&pool_done, next - 1);
    return pool_job.output;
}
#else
static pthread_mutex_t pool_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t pool_changed = PTHREAD_COND_INITIALIZER;
static long pool_request;
static long pool_done;
static Job pool_job;

static void *pool_worker(void *unused) {
    (void)unused;
    long served = 0;
    pthread_mutex_lock(&pool_lock);
    while (1) {
        while (pool_request == served) {
            pthread_cond_wait(&pool_changed, &pool_lock);
        }
        served = pool_request;
        pool_job.output = pool_job.input * 2;
        pool_done = served;
        pthread_cond_broadcast(&pool_changed);
    }
    return NULL;
}

static int64_t pool_task(int64_t input) {
    pthread_mutex_lock(&pool_lock);
    pool_job.input = input;
    long next = pool_request + 1;
    pool_request = next;
    pthread_cond_broadcast(&pool_changed);
    while (pool_done != next) {
        pthread_cond_wait(&pool_changed, &pool_lock);
    }
    int64_t output = pool_job.output;
    pthread_mutex_unlock(&pool_lock);
    return output;
}
#endif

static int64_t run_mode(const char *mode, int64_t k) {
    if (strcmp(mode, "fork") == 0) {
        return fork_task(k);
    }
    if (strcmp(mode, "pthread") == 0) {
        return pthread_task(k, 0);
    }
    if (strcmp(mode, "pthread_64k") == 0) {
        return pthread_task(k, 65536);
    }
    if (strcmp(mode, "pthread_heap") == 0) {
        return pthread_heap_task(k);
    }
    if (strcmp(mode, "pool") == 0) {
        return pool_task(k);
    }
#ifdef __linux__
    if (strcmp(mode, "clone") == 0) {
        return clone_task(k, 0);
    }
    if (strcmp(mode, "clone_cached") == 0) {
        return clone_task(k, 1);
    }
#endif
    fprintf(stderr, "unknown mode %s\n", mode);
    exit(7);
}

int main(int argc, char **argv) {
    if (argc != 4) {
        fprintf(stderr, "usage: spawn <mode> <heap megabytes> <count>\n");
        return 1;
    }
    const char *mode = argv[1];
    long megabytes = atol(argv[2]);
    long count = atol(argv[3]);
    char **heap = build_heap(megabytes);
    if (strcmp(mode, "pool") == 0) {
        pthread_t worker;
        pthread_create(&worker, NULL, pool_worker, NULL);
    }
    for (int k = 0; k < 20; k++) {
        run_mode(mode, k);
    }
    int64_t total = 0;
    double started = now_us();
    for (long k = 0; k < count; k++) {
        total += run_mode(mode, k);
    }
    double per_task = (now_us() - started) / count;
    long items = 0;
    while (heap[items]) {
        items++;
    }
    printf("%s heap=%ldMB items=%ld total=%lld per_task_us=%.2f\n", mode, megabytes, items, (long long)total, per_task);
    return 0;
}
