#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/wait.h>

static pid_t spawn_reader(char *const argv[], int *read_end) {
    int fds[2];
    if (pipe(fds) != 0) exit(1);
    pid_t pid = fork();
    if (pid == 0) {
        dup2(fds[1], 1);
        close(fds[0]);
        close(fds[1]);
        execvp(argv[0], argv);
        _exit(127);
    }
    close(fds[1]);
    *read_end = fds[0];
    return pid;
}

static void count_lines(const char *total) {
    char *argv[] = {"seq", "1", (char *)total, NULL};
    int fd;
    pid_t pid = spawn_reader(argv, &fd);
    static char buffer[65536];
    long lines = 0, bytes = 0;
    ssize_t got;
    while ((got = read(fd, buffer, sizeof buffer)) > 0) {
        bytes += got;
        for (char *at = buffer, *end = buffer + got; (at = memchr(at, '\n', end - at)); at++) lines++;
    }
    close(fd);
    waitpid(pid, NULL, 0);
    printf("%ld %ld\n", lines, bytes);
}

static void owned_lines(const char *total) {
    char *argv[] = {"seq", "1", (char *)total, NULL};
    int fd;
    pid_t pid = spawn_reader(argv, &fd);
    static char buffer[65536];
    size_t kept = 0;
    long lines = 0, bytes = 0;
    ssize_t got;
    while ((got = read(fd, buffer + kept, sizeof buffer - kept)) > 0) {
        char *at = buffer, *end = buffer + kept + got, *newline;
        while ((newline = memchr(at, '\n', end - at))) {
            size_t length = newline - at;
            char *line = malloc(length + 1);
            memcpy(line, at, length);
            line[length] = 0;
            lines++;
            bytes += strlen(line) + 1;
            free(line);
            at = newline + 1;
        }
        kept = end - at;
        memmove(buffer, at, kept);
    }
    close(fd);
    waitpid(pid, NULL, 0);
    printf("%ld %ld\n", lines, bytes);
}

static void first_lines(int rounds) {
    int seen = 0;
    for (int i = 0; i < rounds; i++) {
        char *argv[] = {"echo", "x", NULL};
        int fd;
        pid_t pid = spawn_reader(argv, &fd);
        char buffer[64];
        if (read(fd, buffer, sizeof buffer) > 0) seen++;
        close(fd);
        waitpid(pid, NULL, 0);
    }
    printf("%d\n", seen);
}

static void hold(void) {
    char *argv[] = {"sleep", "3", NULL};
    int fd;
    pid_t pid = spawn_reader(argv, &fd);
    puts("holding");
    fflush(stdout);
    char buffer[64];
    read(fd, buffer, sizeof buffer);
    waitpid(pid, NULL, 0);
}

int main(int argc, char **argv) {
    if (argc < 2) return 1;
    if (strcmp(argv[1], "lines") == 0) count_lines(argv[2]);
    else if (strcmp(argv[1], "owned") == 0) owned_lines(argv[2]);
    else if (strcmp(argv[1], "first") == 0) first_lines(atoi(argv[2]));
    else hold();
    return 0;
}
