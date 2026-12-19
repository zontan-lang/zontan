#include <ApplicationServices/ApplicationServices.h>
#include <stdio.h>

static CGEventRef pass_through(CGEventTapProxy proxy, CGEventType type, CGEventRef event, void *context) {
    return event;
}

static void watch_permission(CFRunLoopTimerRef timer, void *context) {
    if (!AXIsProcessTrusted()) CFRunLoopStop(CFRunLoopGetMain());
}

int main(void) {
    CGEventMask keys_and_clicks = CGEventMaskBit(kCGEventKeyDown) | CGEventMaskBit(kCGEventKeyUp) |
        CGEventMaskBit(kCGEventFlagsChanged) | CGEventMaskBit(kCGEventLeftMouseDown) |
        CGEventMaskBit(kCGEventRightMouseDown) | CGEventMaskBit(kCGEventOtherMouseDown);
    CFMachPortRef tap = CGEventTapCreate(kCGSessionEventTap, kCGHeadInsertEventTap, kCGEventTapOptionDefault,
        keys_and_clicks, pass_through, NULL);
    if (!tap) return 1;
    CFRunLoopAddSource(CFRunLoopGetMain(), CFMachPortCreateRunLoopSource(NULL, tap, 0), kCFRunLoopCommonModes);
    CFRunLoopAddTimer(CFRunLoopGetMain(),
        CFRunLoopTimerCreate(NULL, CFAbsoluteTimeGetCurrent() + 0.1, 0.1, 0, 0, watch_permission, NULL),
        kCFRunLoopCommonModes);
    fputs("ready\n", stderr);
    CFRunLoopRun();
    return 0;
}
