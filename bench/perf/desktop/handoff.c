#include <ApplicationServices/ApplicationServices.h>
#include <objc/message.h>
#include <objc/runtime.h>
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define UL_COMPARE_AND_WAIT 1
#define VERDICT_NANOS 50000000ull
#define LATENCY_CRITICAL_ACTIVITY 0xff00ffffffull
#define MAX_SAMPLES 30000

int __ulock_wait(uint32_t operation, void *address, uint64_t value, uint32_t micros);
int __ulock_wake(uint32_t operation, void *address, uint64_t value);

enum mode { READS, HANDOFF, SPIN };

struct record {
    int64_t kind, code, flags;
    UniCharCount count;
    UniChar units[20];
};

static enum mode mode;
static uint64_t spin_nanos;
static unsigned answer_delay_rounds;
static struct record ring;
static _Atomic uint32_t tail;
static _Atomic uint32_t verdict;
static volatile sig_atomic_t stop_asked;

static uint64_t entered_at[MAX_SAMPLES], woke_at[MAX_SAMPLES], returned_at[MAX_SAMPLES];
static int samples;

static uint64_t now(void) {
    return clock_gettime_nsec_np(CLOCK_MONOTONIC);
}

static void read_fields(CGEventRef event, struct record *into) {
    CGEventGetIntegerValueField(event, kCGEventSourceUserData);
    into->code = CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode);
    into->flags = CGEventGetIntegerValueField(event, kCGKeyboardEventAutorepeat) != 0;
    into->flags |= CGEventGetFlags(event) & 0x1f0000;
    CGEventKeyboardGetUnicodeString(event, 20, &into->count, into->units);
}

static int wait_verdict(uint32_t expected, uint64_t deadline) {
    if (mode == SPIN) {
        uint64_t until = now() + spin_nanos;
        while (now() < until)
            if (atomic_load_explicit(&verdict, memory_order_acquire) != expected) return 1;
    }
    while (atomic_load_explicit(&verdict, memory_order_acquire) == expected) {
        uint64_t at = now();
        if (at >= deadline) return 0;
        __ulock_wait(UL_COMPARE_AND_WAIT, &verdict, expected, (uint32_t)((deadline - at) / 1000 + 1));
    }
    return 1;
}

static CGEventRef tap(CGEventTapProxy proxy, CGEventType type, CGEventRef event, void *context) {
    uint64_t entered = now();
    if (type != kCGEventKeyDown && type != kCGEventKeyUp && type != kCGEventFlagsChanged) return event;
    struct record seen = {type, 0, 0, 0, {0}};
    read_fields(event, &seen);
    if (mode == READS) return event;
    int sample = type == kCGEventKeyDown && samples < MAX_SAMPLES ? samples++ : -1;
    if (sample >= 0) entered_at[sample] = entered;
    uint32_t expected = atomic_load_explicit(&verdict, memory_order_relaxed);
    ring = seen;
    atomic_fetch_add_explicit(&tail, 1, memory_order_release);
    __ulock_wake(UL_COMPARE_AND_WAIT, &tail, 0);
    wait_verdict(expected, entered + VERDICT_NANOS);
    if (sample >= 0) returned_at[sample] = now();
    return event;
}

static void delay_answer(void) {
    for (volatile unsigned round = 0; round < answer_delay_rounds; round++) {
    }
}

static void *program(void *unused) {
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
    uint32_t seen = 0;
    for (;;) {
        uint32_t at = atomic_load_explicit(&tail, memory_order_acquire);
        if (at == seen) {
            __ulock_wait(UL_COMPARE_AND_WAIT, &tail, seen, 0);
            continue;
        }
        seen = at;
        int sample = ring.kind == kCGEventKeyDown ? samples - 1 : -1;
        if (sample >= 0) woke_at[sample] = now();
        delay_answer();
        atomic_fetch_add_explicit(&verdict, 1, memory_order_release);
        __ulock_wake(UL_COMPARE_AND_WAIT, &verdict, 0);
    }
    return NULL;
}

static int by_value(const void *a, const void *b) {
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return x < y ? -1 : x > y;
}

static void print_split(const char *name, uint64_t *from, uint64_t *to) {
    static uint64_t spans[MAX_SAMPLES];
    if (samples == 0) return;
    for (int i = 0; i < samples; i++) spans[i] = to[i] - from[i];
    qsort(spans, samples, sizeof spans[0], by_value);
    printf("%s: p50 %.1f us, p90 %.1f us, p99 %.1f us (%d keys)\n", name, spans[samples / 2] / 1e3,
        spans[samples * 9 / 10] / 1e3, spans[samples * 99 / 100] / 1e3, samples);
}

static int app_loop;
static void finish(void);

static void watch(CFRunLoopTimerRef timer, void *context) {
    if (!AXIsProcessTrusted() || stop_asked) {
        if (app_loop) {
            finish();
            exit(0);
        }
        CFRunLoopStop(CFRunLoopGetMain());
    }
}

static void ask_stop(int signal) {
    stop_asked = 1;
}

static void begin_latency_critical_activity(void) {
    id info = ((id (*)(Class, SEL))objc_msgSend)(objc_getClass("NSProcessInfo"), sel_registerName("processInfo"));
    id reason = ((id (*)(Class, SEL, const char *))objc_msgSend)(objc_getClass("NSString"),
        sel_registerName("stringWithUTF8String:"), "key verdicts");
    id activity = ((id (*)(id, SEL, uint64_t, id))objc_msgSend)(info,
        sel_registerName("beginActivityWithOptions:reason:"), LATENCY_CRITICAL_ACTIVITY, reason);
    ((id (*)(id, SEL))objc_msgSend)(activity, sel_registerName("retain"));
}

static void finish(void) {
    print_split("tap entry to program awake", entered_at, woke_at);
    print_split("program awake to tap return", woke_at, returned_at);
    print_split("tap entry to tap return", entered_at, returned_at);
}

static void run_app(void) {
    id app = ((id (*)(Class, SEL))objc_msgSend)(objc_getClass("NSApplication"), sel_registerName("sharedApplication"));
    ((void (*)(id, SEL, long))objc_msgSend)(app, sel_registerName("setActivationPolicy:"), 1);
    ((void (*)(id, SEL))objc_msgSend)(app, sel_registerName("run"));
}

int main(int argc, char **argv) {
    if (argc < 2 || (strcmp(argv[1], "reads") && strcmp(argv[1], "handoff") && strcmp(argv[1], "app") && strcmp(argv[1], "spin"))) {
        fputs("usage: handoff reads|handoff|app [answer delay rounds]|spin <micros>\n", stderr);
        return 2;
    }
    app_loop = !strcmp(argv[1], "app");
    mode = !strcmp(argv[1], "reads") ? READS : !strcmp(argv[1], "spin") ? SPIN : HANDOFF;
    spin_nanos = mode == SPIN && argc > 2 ? strtoull(argv[2], NULL, 10) * 1000 : 0;
    answer_delay_rounds = app_loop && argc > 2 ? (unsigned)strtoul(argv[2], NULL, 10) : 0;
    signal(SIGTERM, ask_stop);
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
    if (mode != READS) begin_latency_critical_activity();
    pthread_t thread;
    if (mode != READS) pthread_create(&thread, NULL, program, NULL);
    CGEventMask keys_and_clicks = CGEventMaskBit(kCGEventKeyDown) | CGEventMaskBit(kCGEventKeyUp) |
        CGEventMaskBit(kCGEventFlagsChanged) | CGEventMaskBit(kCGEventLeftMouseDown) |
        CGEventMaskBit(kCGEventRightMouseDown) | CGEventMaskBit(kCGEventOtherMouseDown);
    CFMachPortRef port = CGEventTapCreate(kCGSessionEventTap, kCGHeadInsertEventTap, kCGEventTapOptionDefault,
        keys_and_clicks, tap, NULL);
    if (!port) return 1;
    CFRunLoopAddSource(CFRunLoopGetMain(), CFMachPortCreateRunLoopSource(NULL, port, 0), kCFRunLoopCommonModes);
    CFRunLoopAddTimer(CFRunLoopGetMain(),
        CFRunLoopTimerCreate(NULL, CFAbsoluteTimeGetCurrent() + 0.1, 0.1, 0, 0, watch, NULL), kCFRunLoopCommonModes);
    fputs("ready\n", stderr);
    if (app_loop) run_app();
    else CFRunLoopRun();
    finish();
    return 0;
}
