#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef unsigned int port;
extern void *IOServiceMatching(const char *name);
extern port IOServiceGetMatchingService(port main_port, void *matching);
extern int IOServiceOpen(port service, port owning_task, unsigned int type, port *connect);
extern int IOServiceClose(port connect);
extern int IOObjectRelease(port object);
extern int IOConnectCallStructMethod(port connection, unsigned int selector, const void *in, size_t in_count, void *out, size_t *out_count);
extern port task_self_trap(void);

static port task;

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}

static port open_smc(void) {
    port service = IOServiceGetMatchingService(0, IOServiceMatching("AppleSMC"));
    port connection = 0;
    if (IOServiceOpen(service, task, 0, &connection) != 0) { exit(2); }
    IOObjectRelease(service);
    return connection;
}

static void call(port connection, unsigned char sub, unsigned int size, unsigned char *out) {
    unsigned char in[80] = {0};
    unsigned int key = 0x62664430;
    memcpy(in, &key, 4);
    memcpy(in + 28, &size, 4);
    in[42] = sub;
    size_t out_size = 80;
    if (IOConnectCallStructMethod(connection, 2, in, 80, out, &out_size) != 0 || out[40] != 0) { exit(3); }
}

int main(int argc, char **argv) {
    int n = argc > 1 ? atoi(argv[1]) : 10000;
    unsigned char out[80];
    task = task_self_trap();
    double start = now();
    for (int i = 0; i < n; i++) {
        port c = open_smc(); call(c, 9, 0, out); IOServiceClose(c);
        c = open_smc(); call(c, 5, 4, out); IOServiceClose(c);
    }
    double per_call_open = (now() - start) / n;
    port kept = open_smc();
    start = now();
    for (int i = 0; i < n; i++) { call(kept, 9, 0, out); call(kept, 5, 4, out); }
    double kept_open = (now() - start) / n;
    IOServiceClose(kept);
    printf("read of bfD0 = %u; per read_smc_key: open per call %.1f us, connection kept %.1f us (n=%d)\n", out[48], per_call_open * 1e6, kept_open * 1e6, n);
    return 0;
}
