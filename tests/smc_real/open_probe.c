#include <stdio.h>

typedef unsigned int port;
extern void *IOServiceMatching(const char *name);
extern port IOServiceGetMatchingService(port main_port, void *matching);
extern int IOServiceOpen(port service, port owning_task, unsigned int type, port *connect);
extern int IOServiceClose(port connect);
extern int IOObjectRelease(port object);
extern port task_self_trap(void);

int main(void) {
    port service = IOServiceGetMatchingService(0, IOServiceMatching("AppleSMC"));
    if (service == 0) {
        printf("no-service\n");
        return 0;
    }
    port connection = 0;
    unsigned int code = (unsigned int)IOServiceOpen(service, task_self_trap(), 0, &connection);
    IOObjectRelease(service);
    if (code == 0) {
        IOServiceClose(connection);
    }
    printf("open 0x%x\n", code);
    return 0;
}
