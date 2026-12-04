#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec * 1e-9;
}

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static long counter;

static char *volatile escaped;
__attribute__((noinline)) static long step_under_lock(const char *key, size_t size) {
    char *in = malloc(size);
    memcpy(in, key, size);
    escaped = in;
    pthread_mutex_lock(&lock);
    counter += in[0];
    long reply = counter;
    pthread_mutex_unlock(&lock);
    char *out = malloc(size);
    memcpy(out, in, size);
    escaped = out;
    long kept = reply + out[1];
    free(in);
    free(out);
    return kept;
}

static pthread_mutex_t box = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t asked = PTHREAD_COND_INITIALIZER;
static pthread_cond_t answered = PTHREAD_COND_INITIALIZER;
static int pending, replied, closing;

static void *owner(void *unused) {
    pthread_mutex_lock(&box);
    while (!closing) {
        while (!pending && !closing) pthread_cond_wait(&asked, &box);
        if (pending) {
            pending = 0;
            counter += 1;
            replied = 1;
            pthread_cond_signal(&answered);
        }
    }
    pthread_mutex_unlock(&box);
    return unused;
}

static void ask(void) {
    pthread_mutex_lock(&box);
    pending = 1;
    pthread_cond_signal(&asked);
    while (!replied) pthread_cond_wait(&answered, &box);
    replied = 0;
    pthread_mutex_unlock(&box);
}

static void *contender(void *rounds) {
    long n = (long)rounds;
    for (long i = 0; i < n; i++) step_under_lock("key-0123456789abcdef-0123456789ab", 32);
    return NULL;
}

int main(void) {
    long n = 20000000, sink = 0;
    double best = 1e9;
    for (int run = 0; run < 3; run++) {
        double start = now();
        for (long i = 0; i < n; i++) sink += step_under_lock("key-0123456789abcdef-0123456789ab", 32);
        double took = now() - start;
        if (took < best) best = took;
    }
    printf("lock + two 32-byte copies, one thread: %.1f ns per step\n", best / n * 1e9);

    long each = 5000000;
    best = 1e9;
    for (int run = 0; run < 3; run++) {
        pthread_t threads[4];
        double start = now();
        for (int i = 0; i < 4; i++) pthread_create(&threads[i], NULL, contender, (void *)each);
        for (int i = 0; i < 4; i++) pthread_join(threads[i], NULL);
        double took = now() - start;
        if (took < best) best = took;
    }
    printf("the same, 4 threads on one lock: %.1f ns per step (wall / total steps)\n", best / (4 * each) * 1e9);

    pthread_t thread;
    pthread_create(&thread, NULL, owner, NULL);
    long asks = 300000;
    best = 1e9;
    for (int run = 0; run < 3; run++) {
        double start = now();
        for (long i = 0; i < asks; i++) ask();
        double took = now() - start;
        if (took < best) best = took;
    }
    printf("ask an owner thread and wait for the reply: %.0f ns per ask\n", best / asks * 1e9);
    pthread_mutex_lock(&box);
    closing = 1;
    pthread_cond_signal(&asked);
    pthread_mutex_unlock(&box);
    pthread_join(thread, NULL);
    return (int)(sink & 1);
}
