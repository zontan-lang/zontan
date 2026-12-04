use std::io::BufRead;

const ITEMS_PER_MEGABYTE: usize = 8000;

fn main() {
    let mut lines = std::io::stdin().lock().lines();
    let megabytes: usize = lines.next().unwrap().unwrap().trim().parse().unwrap();
    let count: i64 = lines.next().unwrap().unwrap().trim().parse().unwrap();
    let padding = ".".repeat(80);
    let heap: Vec<String> = (0..megabytes * ITEMS_PER_MEGABYTE).map(|i| format!("record-{}-{}", i, padding)).collect();
    let mut total = 0i64;
    for k in 0..count {
        total += std::thread::spawn(move || k * 2).join().unwrap();
    }
    println!("{} {}", heap.len(), total);
}
