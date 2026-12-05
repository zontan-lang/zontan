#include <dirent.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define ARRIVALS 100000
#define IDLE_SECONDS 10

static long nanos(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000000L + t.tv_nsec;
}

static char read_byte(int fd) {
    char c = 0;
    if (read(fd, &c, 1) != 1) {
        fputs("driver: receiver closed its stderr\n", stderr);
        exit(1);
    }
    return c;
}

static void read_rest_of_line(int fd) {
    while (read_byte(fd) != '\n') {
    }
}

static long status_field(pid_t pid, const char *name) {
    char path[64], line[256];
    snprintf(path, sizeof path, "/proc/%d/status", pid);
    FILE *f = fopen(path, "r");
    long value = -1;
    while (f && fgets(line, sizeof line, f))
        if (!strncmp(line, name, strlen(name))) value = atol(line + strlen(name));
    if (f) fclose(f);
    return value;
}

static long cpu_nanos(pid_t pid) {
    clockid_t clock;
    struct timespec t;
    if (clock_getcpuclockid(pid, &clock) || clock_gettime(clock, &t)) return -1;
    return t.tv_sec * 1000000000L + t.tv_nsec;
}

static int descriptors(pid_t pid) {
    char path[64];
    snprintf(path, sizeof path, "/proc/%d/fd", pid);
    DIR *d = opendir(path);
    int count = 0;
    while (d && readdir(d)) count++;
    if (d) closedir(d);
    return count - 2;
}

static int ascending(const void *a, const void *b) {
    long x = *(const long *)a, y = *(const long *)b;
    return (x > y) - (x < y);
}

int main(int argc, char **argv) {
    int pipes[2];
    if (argc != 2 || pipe(pipes)) return 1;
    pid_t pid = fork();
    if (pid == 0) {
        dup2(pipes[1], 2);
        close(pipes[0]);
        close(pipes[1]);
        execl(argv[1], argv[1], (char *)0);
        _exit(127);
    }
    close(pipes[1]);
    read_rest_of_line(pipes[0]);
    static long took[ARRIVALS];
    for (int i = 0; i < ARRIVALS; i++) {
        long start = nanos();
        kill(pid, SIGUSR1);
        read_byte(pipes[0]);
        took[i] = nanos() - start;
        read_rest_of_line(pipes[0]);
    }
    sleep(1);
    long before = cpu_nanos(pid);
    long switches = status_field(pid, "voluntary_ctxt_switches:");
    sleep(IDLE_SECONDS);
    long idle = cpu_nanos(pid) - before;
    switches = status_field(pid, "voluntary_ctxt_switches:") - switches;
    long threads = status_field(pid, "Threads:");
    long peak = status_field(pid, "VmHWM:");
    int open_descriptors = descriptors(pid);
    kill(pid, SIGTERM);
    int status = 0;
    waitpid(pid, &status, 0);
    qsort(took, ARRIVALS, sizeof *took, ascending);
    printf("median_ns %ld p99_ns %ld threads %ld fds %d peak_kb %ld idle_cpu_ns %ld idle_switches %ld exit %d\n",
           took[ARRIVALS / 2], took[ARRIVALS * 99 / 100], threads, open_descriptors, peak, idle, switches,
           WIFEXITED(status) ? WEXITSTATUS(status) : -1);
    return 0;
}
