use std::io::Write;

#[repr(C)]
struct SigSet([u64; 16]);

extern "C" {
    fn sigemptyset(set: *mut SigSet) -> i32;
    fn sigaddset(set: *mut SigSet, signal: i32) -> i32;
    fn sigprocmask(how: i32, set: *const SigSet, old: *mut SigSet) -> i32;
    fn sigwaitinfo(set: *const SigSet, info: *mut u8) -> i32;
}

const SIGUSR1: i32 = 10;
const SIGTERM: i32 = 15;
const SIG_BLOCK: i32 = 0;

fn main() {
    let mut set = SigSet([0; 16]);
    let mut err = std::io::stderr();
    unsafe {
        sigemptyset(&mut set);
        sigaddset(&mut set, SIGUSR1);
        sigaddset(&mut set, SIGTERM);
        sigprocmask(SIG_BLOCK, &set, std::ptr::null_mut());
    }
    err.write_all(b"r\n").unwrap();
    while unsafe { sigwaitinfo(&set, std::ptr::null_mut()) } == SIGUSR1 {
        err.write_all(b".\n").unwrap();
    }
}
