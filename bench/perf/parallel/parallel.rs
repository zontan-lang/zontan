use std::io::BufRead;
use std::thread;

const MODULUS: i64 = 1000000007;

fn steps(start: i64) -> i64 {
    let (mut x, mut count) = (start, 0);
    while x != 1 {
        x = if x % 2 == 0 { x / 2 } else { 3 * x + 1 };
        count += 1;
    }
    count
}

fn main() {
    let mut lines = std::io::stdin().lock().lines().map(|l| l.unwrap());
    let n: i64 = lines.next().unwrap().trim().parse().unwrap();
    let workers: i64 = lines.next().unwrap().trim().parse().unwrap();
    let mode = lines.next().unwrap().trim().to_string();
    let range = move |k: i64| (k * n / workers, (k + 1) * n / workers);
    if mode == "sum" {
        let handles: Vec<_> = (0..workers)
            .map(|k| {
                thread::spawn(move || {
                    let (low, high) = range(k);
                    (low..high).map(|i| steps(i + 1)).sum::<i64>()
                })
            })
            .collect();
        let total: i64 = handles.into_iter().map(|h| h.join().unwrap()).sum();
        println!("{}", total);
        return;
    }
    let handles: Vec<_> = (0..workers)
        .map(|k| {
            thread::spawn(move || {
                let (low, high) = range(k);
                (low..high).map(|i| steps(i + 1)).collect::<Vec<i64>>()
            })
        })
        .collect();
    let mut all: Vec<i64> = Vec::new();
    for handle in handles {
        all.extend(handle.join().unwrap());
    }
    let (mut checksum, mut longest) = (0i64, 0i64);
    for (i, c) in all.iter().enumerate() {
        checksum = (checksum + c * (i as i64 % 1000 + 1)) % MODULUS;
        longest = longest.max(*c);
    }
    println!("{} {} {}", all.len(), checksum, longest);
}
