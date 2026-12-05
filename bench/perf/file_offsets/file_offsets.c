#define _GNU_SOURCE
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define PAGE 4096
#define PAGES 262144

static uint64_t next_state(uint64_t state) {
    return state * 48271 % 2147483647;
}

static int64_t page_of(uint64_t state) {
    return (int64_t)(state % PAGES);
}

static void fail(const char *what) {
    perror(what);
    exit(1);
}

static long reads(int fd, long rounds) {
    unsigned char buffer[PAGE];
    uint64_t state = 1;
    long sum = 0;
    for (long i = 0; i < rounds; i++) {
        state = next_state(state);
        ssize_t got = pread(fd, buffer, PAGE, page_of(state) * PAGE);
        if (got <= 0) fail("pread");
        sum += buffer[got - 1];
    }
    return sum;
}

static void fill(unsigned char *data) {
    for (int i = 0; i < PAGE; i++) data[i] = (unsigned char)(i % 251);
}

static long writes(int fd, long rounds) {
    unsigned char data[PAGE];
    fill(data);
    uint64_t state = 1;
    for (long i = 0; i < rounds; i++) {
        state = next_state(state);
        if (pwrite(fd, data, PAGE, page_of(state) * PAGE) != PAGE) fail("pwrite");
    }
    return rounds;
}

static int lock(int fd, short type) {
    struct flock range;
    memset(&range, 0, sizeof range);
    range.l_type = type;
    range.l_whence = SEEK_SET;
    return fcntl(fd, F_OFD_SETLK, &range);
}

static long locks(int fd, long rounds) {
    long held = 0;
    for (long i = 0; i < rounds; i++) {
        if (lock(fd, F_WRLCK) == 0) held++;
        if (lock(fd, F_UNLCK) != 0) fail("unlock");
    }
    return held;
}

static long syncs(int fd, long rounds) {
    unsigned char data[PAGE];
    fill(data);
    for (long i = 0; i < rounds; i++) {
        if (pwrite(fd, data, PAGE, (i % PAGES) * PAGE) != PAGE) fail("pwrite");
        if (fsync(fd) != 0) fail("fsync");
    }
    return rounds;
}

int main(int argc, char **argv) {
    if (argc < 4) return 2;
    int fd = open(argv[2], O_RDWR);
    if (fd < 0) fail("open");
    long rounds = atol(argv[3]);
    long result;
    if (strcmp(argv[1], "read") == 0) result = reads(fd, rounds);
    else if (strcmp(argv[1], "write") == 0) result = writes(fd, rounds);
    else if (strcmp(argv[1], "lock") == 0) result = locks(fd, rounds);
    else result = syncs(fd, rounds);
    printf("%ld\n", result);
    return 0;
}
