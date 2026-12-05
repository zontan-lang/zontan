#include <signal.h>
#include <unistd.h>

int main(void) {
    sigset_t set;
    sigemptyset(&set);
    sigaddset(&set, SIGUSR1);
    sigaddset(&set, SIGTERM);
    sigprocmask(SIG_BLOCK, &set, 0);
    if (write(2, "r\n", 2) != 2) return 1;
    for (;;) {
        if (sigwaitinfo(&set, 0) != SIGUSR1) return 0;
        if (write(2, ".\n", 2) != 2) return 1;
    }
}
