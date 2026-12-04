#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <errno.h>
#include <mach/mach.h>
#include <libproc.h>
#include <unistd.h>
static long footprint(void) {
    struct rusage_info_v4 ri;
    proc_pid_rusage(getpid(), RUSAGE_INFO_V4, (rusage_info_t *)&ri);
    return (long)(ri.ri_phys_footprint >> 20);
}
int main(void) {
    size_t n = 64 << 20;
    char *p = mmap(0, n, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    int r = madvise(p, n, MADV_FREE_REUSE);
    printf("REUSE on untouched pages: %d errno %d, footprint %ld MB\n", r, r ? errno : 0, footprint());
    memset(p, 7, n);
    printf("touched: footprint %ld MB\n", footprint());
    r = madvise(p, n, MADV_FREE_REUSE);
    printf("REUSE on touched, never reusable pages: %d errno %d, footprint %ld MB\n", r, r ? errno : 0, footprint());
    madvise(p, n, MADV_FREE_REUSABLE);
    printf("after REUSABLE: footprint %ld MB, first byte %d\n", footprint(), p[0]);
    memset(p, 9, n / 2);
    printf("written half without REUSE: footprint %ld MB\n", footprint());
    r = madvise(p, n, MADV_FREE_REUSE);
    printf("REUSE after: %d, footprint %ld MB, byte at 3/4: %d\n", r, footprint(), p[3 * (n / 4)]);
    madvise(p, n, MADV_FREE_REUSABLE);
    r = madvise(p, n / 2, MADV_FREE_REUSE);
    printf("REUSABLE then REUSE half: %d footprint %ld MB\n", r, footprint());
    return 0;
}
