#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#ifndef F_OFD_SETLK
#ifdef __APPLE__
#define F_OFD_SETLK 90
#else
#define F_OFD_SETLK 37
#endif
#endif

static const long ranges[][2] = {{0, 0}, {0, 4}, {1073741824, 1}, {1073741825, 1}, {1073741826, 510}};

static int try_lock(int fd, short type, long offset, long length, int command) {
    struct flock lock;
    memset(&lock, 0, sizeof lock);
    lock.l_type = type;
    lock.l_whence = SEEK_SET;
    lock.l_start = offset;
    lock.l_len = length;
    return fcntl(fd, command, &lock);
}

static int opened(const char *path, int flags) {
    int fd = open(path, flags, 0644);
    if (fd < 0) {
        perror(path);
        exit(2);
    }
    return fd;
}

static void mark(const char *path) {
    char name[4096];
    snprintf(name, sizeof name, "%s.held", path);
    close(opened(name, O_WRONLY | O_CREAT | O_TRUNC));
}

static void show(const char *path) {
    int fd = opened(path, O_RDONLY);
    unsigned char chunk[3];
    long at = 0;
    printf("bytes ");
    for (;;) {
        ssize_t n = pread(fd, chunk, sizeof chunk, at);
        if (n <= 0) break;
        for (ssize_t i = 0; i < n; i++) printf("%02x", chunk[i]);
        at += n;
    }
    printf(" size %ld\n", at);
}

static void write_pattern(const char *path) {
    int fd = opened(path, O_RDWR | O_CREAT | O_TRUNC);
    if (pwrite(fd, "hello", 5, 0) != 5 || pwrite(fd, "page", 4, 8) != 4 || pwrite(fd, "EL", 2, 1) != 2) exit(3);
    close(fd);
}

static void probe(const char *path) {
    int fd = opened(path, O_RDWR);
    for (size_t i = 0; i < sizeof ranges / sizeof ranges[0]; i++) {
        int taken = try_lock(fd, F_WRLCK, ranges[i][0], ranges[i][1], F_OFD_SETLK) == 0;
        if (taken) try_lock(fd, F_UNLCK, ranges[i][0], ranges[i][1], F_OFD_SETLK);
        printf("%ld+%ld %s\n", ranges[i][0], ranges[i][1], taken ? "taken" : "busy");
    }
}

static void hold(const char *path, const char *kind, long offset, long length, int seconds, int command) {
    int fd = opened(path, O_RDWR);
    short type = strcmp(kind, "shared") == 0 ? F_RDLCK : F_WRLCK;
    if (try_lock(fd, type, offset, length, command) != 0) {
        perror("hold");
        exit(4);
    }
    mark(path);
    sleep(seconds);
}

int main(int argc, char **argv) {
    if (argc == 3 && strcmp(argv[1], "write") == 0) write_pattern(argv[2]);
    else if (argc == 3 && strcmp(argv[1], "read") == 0) show(argv[2]);
    else if (argc == 3 && strcmp(argv[1], "probe") == 0) probe(argv[2]);
    else if (argc == 8 && strcmp(argv[1], "hold") == 0)
        hold(argv[2], argv[3], atol(argv[4]), atol(argv[5]), atoi(argv[6]), strcmp(argv[7], "posix") == 0 ? F_SETLK : F_OFD_SETLK);
    else {
        fprintf(stderr, "usage: oracle write|read|probe <path> | oracle hold <path> shared|exclusive <offset> <length> <seconds> ofd|posix\n");
        return 2;
    }
    return 0;
}
