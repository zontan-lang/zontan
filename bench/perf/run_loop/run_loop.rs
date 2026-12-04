use std::io::BufRead;
use std::process::Command;

const ITEMS_PER_MEGABYTE: usize = 8000;

fn main() {
    let mut lines = std::io::stdin().lock().lines();
    let megabytes: usize = lines.next().unwrap().unwrap().trim().parse().unwrap();
    let count: i64 = lines.next().unwrap().unwrap().trim().parse().unwrap();
    let padding = ".".repeat(80);
    let heap: Vec<String> = (0..megabytes * ITEMS_PER_MEGABYTE).map(|i| format!("record-{}-{}", i, padding)).collect();
    let mut succeeded = 0;
    for _ in 0..count {
        if Command::new("true").output().map(|o| o.status.success()).unwrap_or(false) {
            succeeded += 1;
        }
    }
    println!("{} {}", heap.len(), succeeded);
}
