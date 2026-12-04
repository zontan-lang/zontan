use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Instant;

fn main() {
    let args: Vec<usize> = std::env::args().skip(1).map(|a| a.parse().unwrap()).collect();
    let (tasks, steps) = (args[0], args[1]);
    let total = Arc::new(Mutex::new(0usize));
    let start = Instant::now();
    let handles: Vec<_> = (0..tasks).map(|_| {
        let total = Arc::clone(&total);
        thread::spawn(move || { for i in 0..steps { *total.lock().unwrap() += i % 7; } })
    }).collect();
    for h in handles { h.join().unwrap(); }
    println!("tasks {} steps {} ns_per_step {}", tasks, steps, start.elapsed().as_nanos() / (tasks * steps) as u128);
}
