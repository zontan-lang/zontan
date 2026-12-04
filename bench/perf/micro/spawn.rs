use std::io::BufRead;

fn main() {
    let line = std::io::stdin().lock().lines().next().unwrap().unwrap();
    let n: i64 = line.trim().parse().unwrap();
    let mut total = 0i64;
    for i in 0..n {
        total += std::thread::spawn(move || i * 2).join().unwrap();
    }
    println!("{}", total);
}
