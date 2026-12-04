#define _GNU_SOURCE
#include <arpa/inet.h>
#include <linux/futex.h>
#include <netinet/in.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <unistd.h>

enum { LOG_LIMIT = 256, LOG_SPAN = 2 * LOG_LIMIT + 1, MAX_CLIENTS = 4096, LINE_BYTES = 4096 };

struct line {
    int from;
    int length;
    char *text;
};

struct writer {
    int id;
    int fd;
    long cursor;
    int ready;
    int waiting;
    int gone;
    struct writer *next_waiting;
};

static pthread_mutex_t hub_lock = PTHREAD_MUTEX_INITIALIZER;
static struct line lines[LOG_SPAN];
static long first_line;
static long end_line;
static struct writer *waiting_writers;
static int next_id = 1;

static void futex_wait(int *word, int expected) {
    syscall(SYS_futex, word, FUTEX_WAIT_PRIVATE, expected, NULL, NULL, 0);
}

static void futex_wake(int *word) {
    syscall(SYS_futex, word, FUTEX_WAKE_PRIVATE, 1, NULL, NULL, 0);
}

static struct line *slot(long index) {
    return &lines[index % LOG_SPAN];
}

static void say(int from, const char *text, int length) {
    char *copy = malloc(length);
    memcpy(copy, text, length);
    pthread_mutex_lock(&hub_lock);
    struct line *added = slot(end_line);
    added->from = from;
    added->length = length;
    added->text = copy;
    end_line += 1;
    if (end_line - first_line > 2 * LOG_LIMIT) {
        for (long index = first_line; index < first_line + LOG_LIMIT; index++) {
            free(slot(index)->text);
        }
        first_line += LOG_LIMIT;
    }
    struct writer *woken = waiting_writers;
    for (struct writer *w = woken; w; w = w->next_waiting) {
        w->waiting = 0;
    }
    waiting_writers = NULL;
    pthread_mutex_unlock(&hub_lock);
    while (woken) {
        struct writer *next = woken->next_waiting;
        __atomic_store_n(&woken->ready, 1, __ATOMIC_RELEASE);
        futex_wake(&woken->ready);
        woken = next;
    }
}

static int take_lines(struct writer *w, struct line *out) {
    int count = 0;
    pthread_mutex_lock(&hub_lock);
    while (!w->gone && w->cursor >= end_line) {
        w->ready = 0;
        w->waiting = 1;
        w->next_waiting = waiting_writers;
        waiting_writers = w;
        pthread_mutex_unlock(&hub_lock);
        while (!__atomic_load_n(&w->ready, __ATOMIC_ACQUIRE)) {
            futex_wait(&w->ready, 0);
        }
        pthread_mutex_lock(&hub_lock);
    }
    if (w->cursor < first_line) {
        w->cursor = first_line;
    }
    for (; w->cursor < end_line; w->cursor++) {
        struct line *line = slot(w->cursor);
        if (line->from == w->id) {
            continue;
        }
        out[count].length = line->length;
        out[count].text = malloc(line->length);
        memcpy(out[count].text, line->text, line->length);
        count++;
    }
    pthread_mutex_unlock(&hub_lock);
    return w->gone ? -1 : count;
}

static void *deliver(void *argument) {
    struct writer *w = argument;
    struct line *taken = malloc(sizeof(struct line) * LOG_SPAN);
    for (;;) {
        int count = take_lines(w, taken);
        if (count < 0) {
            break;
        }
        int failed = 0;
        for (int index = 0; index < count; index++) {
            if (!failed && write(w->fd, taken[index].text, taken[index].length) < 0) {
                failed = 1;
            }
            free(taken[index].text);
        }
        if (failed) {
            break;
        }
    }
    free(taken);
    return NULL;
}

static void leave(struct writer *w) {
    pthread_mutex_lock(&hub_lock);
    w->gone = 1;
    struct writer **link = &waiting_writers;
    while (*link && *link != w) {
        link = &(*link)->next_waiting;
    }
    if (*link) {
        *link = w->next_waiting;
    }
    pthread_mutex_unlock(&hub_lock);
    __atomic_store_n(&w->ready, 1, __ATOMIC_RELEASE);
    futex_wake(&w->ready);
}

static void *handle(void *argument) {
    struct writer *w = argument;
    pthread_mutex_lock(&hub_lock);
    w->id = next_id++;
    w->cursor = end_line;
    pthread_mutex_unlock(&hub_lock);
    pthread_attr_t small;
    pthread_attr_init(&small);
    pthread_attr_setstacksize(&small, 64 * 1024);
    pthread_t writer_thread;
    pthread_create(&writer_thread, &small, deliver, w);
    char buffer[LINE_BYTES];
    for (;;) {
        ssize_t got = read(w->fd, buffer, sizeof buffer);
        if (got <= 0) {
            break;
        }
        say(w->id, buffer, (int)got);
    }
    leave(w);
    pthread_join(writer_thread, NULL);
    close(w->fd);
    return NULL;
}

int main(void) {
    int port = 0;
    int connections = 0;
    if (scanf("%d %d", &port, &connections) != 2) {
        return 1;
    }
    int listener = socket(AF_INET, SOCK_STREAM, 0);
    int on = 1;
    setsockopt(listener, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
    struct sockaddr_in address = {.sin_family = AF_INET, .sin_port = htons(port)};
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(listener, (struct sockaddr *)&address, sizeof address) < 0 || listen(listener, 4096) < 0) {
        perror("listen");
        return 1;
    }
    pthread_attr_t small;
    pthread_attr_init(&small);
    pthread_attr_setstacksize(&small, 64 * 1024);
    pthread_attr_setdetachstate(&small, PTHREAD_CREATE_DETACHED);
    for (;;) {
        int fd = accept(listener, NULL, NULL);
        if (fd < 0) {
            continue;
        }
        struct writer *w = calloc(1, sizeof *w);
        w->fd = fd;
        pthread_t reader;
        pthread_create(&reader, &small, handle, w);
    }
}
