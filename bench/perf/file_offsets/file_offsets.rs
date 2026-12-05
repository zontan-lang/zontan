use std::env;
use std::fs::{File, OpenOptions};
use std::os::unix::fs::FileExt;
use std::os::unix::io::AsRawFd;

const PAGE: u64 = 4096;
const PAGES: u64 = 262144;
const F_OFD_SETLK: i32 = 37;
const F_WRLCK: i16 = 1;
const F_UNLCK: i16 = 2;

#[repr(C)]
struct Flock {
    l_type: i16,
    l_whence: i16,
    l_start: i64,
    l_len: i64,
    l_pid: i32,
}

extern "C" {
    fn fcntl(fd: i32, cmd: i32, ...) -> i32;
}

fn next_state(state: u64) -> u64 {
    state * 48271 % 2147483647
}

fn page_of(state: u64) -> u64 {
    state % PAGES
}

fn page() -> Vec<u8> {
    (0..PAGE).map(|i| (i % 251) as u8).collect()
}

fn reads(file: &File, rounds: u64) -> u64 {
    let mut buffer = [0u8; PAGE as usize];
    let mut state = 1u64;
    let mut sum = 0u64;
    for _ in 0..rounds {
        state = next_state(state);
        let got = file.read_at(&mut buffer, page_of(state) * PAGE).expect("pread");
        sum += buffer[got - 1] as u64;
    }
    sum
}

fn writes(file: &File, rounds: u64) -> u64 {
    let data = page();
    let mut state = 1u64;
    for _ in 0..rounds {
        state = next_state(state);
        file.write_all_at(&data, page_of(state) * PAGE).expect("pwrite");
    }
    rounds
}

fn lock(file: &File, kind: i16) -> bool {
    let range = Flock { l_type: kind, l_whence: 0, l_start: 0, l_len: 0, l_pid: 0 };
    unsafe { fcntl(file.as_raw_fd(), F_OFD_SETLK, &range as *const Flock) == 0 }
}

fn locks(file: &File, rounds: u64) -> u64 {
    let mut held = 0;
    for _ in 0..rounds {
        if lock(file, F_WRLCK) {
            held += 1;
        }
        assert!(lock(file, F_UNLCK), "unlock");
    }
    held
}

fn syncs(file: &File, rounds: u64) -> u64 {
    let data = page();
    for i in 0..rounds {
        file.write_all_at(&data, (i % PAGES) * PAGE).expect("pwrite");
        file.sync_all().expect("fsync");
    }
    rounds
}

fn main() {
    let given: Vec<String> = env::args().collect();
    let file = OpenOptions::new().read(true).write(true).open(&given[2]).expect("open");
    let rounds: u64 = given[3].parse().unwrap();
    let result = match given[1].as_str() {
        "read" => reads(&file, rounds),
        "write" => writes(&file, rounds),
        "lock" => locks(&file, rounds),
        _ => syncs(&file, rounds),
    };
    println!("{}", result);
}
