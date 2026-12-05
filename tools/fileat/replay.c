#define _FILE_OFFSET_BITS 64
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum { HASH_MODULUS = 2147483647, MOST_BYTES = 1 << 24 };

static unsigned char buffer[MOST_BYTES];

static long long hash(const unsigned char *data, long long count) {
    long long h = 0;
    for (long long i = 0; i < count; i++) h = (h * 31 + data[i]) % HASH_MODULUS;
    return h;
}

static void pattern(long long count, long long salt) {
    for (long long i = 0; i < count; i++) buffer[i] = (unsigned char)((salt + i * 7) % 256);
}

static void fail(const char *what) {
    perror(what);
    exit(1);
}

static int reopen(const char *path) {
    int fd = open(path, O_RDWR);
    if (fd < 0) fail("open");
    if (lseek(fd, 0, SEEK_END) < 0) fail("lseek");
    return fd;
}

static long long file_size(int fd) {
    struct stat info;
    if (fstat(fd, &info) != 0) fail("fstat");
    return info.st_size;
}

static void write_all(int fd, long long at, long long count, int positioned) {
    long long done = 0;
    while (done < count) {
        ssize_t n = positioned ? pwrite(fd, buffer + done, count - done, at + done) : write(fd, buffer + done, count - done);
        if (n <= 0) fail("write");
        done += n;
    }
}

static long long read_at(int fd, long long at, long long count) {
    long long size = file_size(fd);
    long long wanted = at >= size ? 0 : (count < size - at ? count : size - at);
    if (wanted > MOST_BYTES) wanted = MOST_BYTES;
    long long got = 0;
    while (got < wanted) {
        ssize_t n = pread(fd, buffer + got, wanted - got, at + got);
        if (n < 0) fail("pread");
        if (n == 0) break;
        got += n;
    }
    return got;
}

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: replay <ops file> <data file>\n");
        return 2;
    }
    FILE *ops = fopen(argv[1], "r");
    if (!ops) fail("ops");
    int fd = open(argv[2], O_RDWR | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) fail("create");
    close(fd);
    fd = reopen(argv[2]);
    char line[128];
    while (fgets(line, sizeof line, ops)) {
        long long a = 0, b = 0, c = 0;
        char kind = line[0];
        sscanf(line + 1, "%lld %lld %lld", &a, &b, &c);
        if (kind == 'w') {
            pattern(b, c);
            write_all(fd, a, b, 1);
            printf("w %lld %lld ok\n", a, b);
        } else if (kind == 'a') {
            pattern(a, b);
            write_all(fd, 0, a, 0);
            printf("a %lld ok\n", a);
        } else if (kind == 'r') {
            long long got = read_at(fd, a, b);
            printf("r %lld %lld %lld %lld\n", a, b, got, hash(buffer, got));
        } else if (kind == 't') {
            if (ftruncate(fd, a) != 0) fail("ftruncate");
            printf("t %lld ok\n", a);
        } else if (kind == 's') {
            printf("s %lld\n", file_size(fd));
        } else if (kind == 'y') {
            if (fsync(fd) != 0) fail("fsync");
            printf("y ok\n");
        } else if (kind == 'o') {
            close(fd);
            fd = reopen(argv[2]);
            printf("o ok\n");
        }
    }
    long long size = file_size(fd);
    long long got = read_at(fd, 0, size);
    printf("final %lld %lld\n", got, hash(buffer, got));
    close(fd);
    return 0;
}
