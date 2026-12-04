#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#define BUFFER_BYTES 65536

static int listener;

static int listen_on(int port) {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    int yes = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof yes);
    struct sockaddr_in address = {0};
    address.sin_family = AF_INET;
    address.sin_port = htons(port);
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(fd, (struct sockaddr *)&address, sizeof address) < 0 || listen(fd, SOMAXCONN) < 0) {
        perror("listen");
        exit(1);
    }
    return fd;
}

static int write_all(int fd, const char *data, size_t size) {
    while (size > 0) {
        ssize_t written = write(fd, data, size);
        if (written < 0) {
            if (errno == EINTR) {
                continue;
            }
            return 0;
        }
        data += written;
        size -= written;
    }
    return 1;
}

static void handle(int fd) {
    int yes = 1;
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &yes, sizeof yes);
    char *buffer = malloc(BUFFER_BYTES);
    size_t held = 0;
    while (1) {
        char *end = held >= 4 ? memmem(buffer, held, "\r\n\r\n", 4) : NULL;
        if (!end) {
            if (held == BUFFER_BYTES) {
                break;
            }
            ssize_t n = read(fd, buffer + held, BUFFER_BYTES - held);
            if (n <= 0) {
                break;
            }
            held += n;
            continue;
        }
        size_t head_size = end + 4 - buffer;
        char *path = memchr(buffer, ' ', head_size);
        path = path ? path + 1 : buffer;
        char *path_end = memchr(path, ' ', buffer + head_size - path);
        size_t path_size = path_end ? (size_t)(path_end - path) : 0;
        char body[512];
        int body_size = snprintf(body, sizeof body, "{\"ok\": true, \"path\": \"%.*s\"}", (int)path_size, path);
        char response[1024];
        int size = snprintf(response, sizeof response,
                            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s", body_size, body);
        if (!write_all(fd, response, size)) {
            break;
        }
        memmove(buffer, buffer + head_size, held - head_size);
        held -= head_size;
    }
    free(buffer);
    close(fd);
}

static void worker_loop(void) {
    struct pollfd entry = {listener, POLLIN, 0};
    while (1) {
        if (poll(&entry, 1, -1) < 0) {
            continue;
        }
        int fd = accept(listener, NULL, NULL);
        if (fd < 0) {
            continue;
        }
        handle(fd);
    }
}

static void *worker_thread(void *unused) {
    (void)unused;
    worker_loop();
    return NULL;
}

static void *connection_thread(void *argument) {
    handle((int)(long)argument);
    return NULL;
}

int main(int argc, char **argv) {
    signal(SIGPIPE, SIG_IGN);
    if (argc != 2) {
        fprintf(stderr, "usage: server <prefork_proc|prefork_thread|thread_per_conn> < port connections\n");
        return 1;
    }
    int port = 0;
    int connections = 0;
    if (scanf("%d %d", &port, &connections) != 2) {
        return 1;
    }
    const char *mode = argv[1];
    listener = listen_on(port);
    int workers = connections < 1024 ? connections : 1024;
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setstacksize(&attr, 256 * 1024);
    pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
    if (strcmp(mode, "thread_per_conn") == 0) {
        while (1) {
            int fd = accept(listener, NULL, NULL);
            if (fd < 0) {
                continue;
            }
            pthread_t thread;
            pthread_create(&thread, &attr, connection_thread, (void *)(long)fd);
        }
    }
    fcntl(listener, F_SETFL, fcntl(listener, F_GETFL) | O_NONBLOCK);
    for (int i = 0; i < workers; i++) {
        if (strcmp(mode, "prefork_thread") == 0) {
            pthread_t thread;
            pthread_create(&thread, &attr, worker_thread, NULL);
        } else if (fork() == 0) {
            worker_loop();
            _exit(0);
        }
    }
    while (1) {
        pause();
    }
}
