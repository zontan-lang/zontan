#include <libproc.h>
#include <mach/mach_time.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>

static uint64_t ticks_to_nanos(uint64_t ticks) {
    mach_timebase_info_data_t base;
    mach_timebase_info(&base);
    return ticks * base.numer / base.denom;
}

enum { PROC_PIDLISTTHREADIDS = 28, PROC_PIDTHREADCOUNTS = 34, MOST_CORE_LEVELS = 4 };

struct thread_counts_on_level {
    uint64_t instructions;
    uint64_t cycles;
    uint64_t user_time_mach;
    uint64_t system_time_mach;
    uint64_t energy_nj;
};

struct thread_counts {
    uint16_t levels;
    uint16_t reserved0;
    uint32_t reserved1;
    struct thread_counts_on_level on_level[MOST_CORE_LEVELS];
};

static int read_thread_instructions(int pid, uint64_t id, uint64_t *instructions) {
    struct thread_counts counts = {0};
    if (proc_pidinfo(pid, PROC_PIDTHREADCOUNTS, id, &counts, sizeof counts) <= 0) return 0;
    *instructions = 0;
    for (int level = 0; level < counts.levels && level < MOST_CORE_LEVELS; level++)
        *instructions += counts.on_level[level].instructions;
    return 1;
}

static void print_threads(int pid) {
    uint64_t ids[64];
    int bytes = proc_pidinfo(pid, PROC_PIDLISTTHREADIDS, 0, ids, sizeof ids);
    if (bytes == (int)sizeof ids) fputs("taskinfo: thread list full, later threads not shown\n", stderr);
    for (int i = 0; i < bytes / (int)sizeof ids[0]; i++) {
        struct proc_threadinfo thread;
        uint64_t instructions;
        if (proc_pidinfo(pid, PROC_PIDTHREADID64INFO, ids[i], &thread, sizeof thread) <= 0) continue;
        if (!read_thread_instructions(pid, ids[i], &instructions)) continue;
        printf(" thread%llu_user_ns %llu thread%llu_sys_ns %llu thread%llu_instructions %llu", ids[i],
            thread.pth_user_time, ids[i], thread.pth_system_time, ids[i], instructions);
    }
}

int main(int argc, char **argv) {
    if (argc != 2) {
        fputs("usage: taskinfo <pid>\n", stderr);
        return 2;
    }
    int pid = atoi(argv[1]);
    struct proc_taskinfo task;
    struct rusage_info_v6 usage;
    if (proc_pidinfo(pid, PROC_PIDTASKINFO, 0, &task, sizeof task) <= 0 ||
        proc_pid_rusage(pid, RUSAGE_INFO_V6, (rusage_info_t *)&usage) != 0) {
        perror("taskinfo");
        return 1;
    }
    printf("user_ns %llu sys_ns %llu csw %d mach_calls %d unix_calls %d instructions %llu cycles %llu"
           " p_instructions %llu p_cycles %llu interrupt_wakeups %llu idle_wakeups %llu",
        ticks_to_nanos(task.pti_total_user), ticks_to_nanos(task.pti_total_system), task.pti_csw,
        task.pti_syscalls_mach, task.pti_syscalls_unix, usage.ri_instructions, usage.ri_cycles,
        usage.ri_pinstructions, usage.ri_pcycles, usage.ri_interrupt_wkups, usage.ri_pkg_idle_wkups);
    print_threads(pid);
    putchar('\n');
    return 0;
}
