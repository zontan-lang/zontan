use std::collections::HashMap;
use std::io::BufRead;

const LETTERS: &[u8] = b"abcdefghijklmnopqrstuvwxyz";

fn word_for(mut k: u64) -> String {
    let mut word = String::new();
    loop {
        word.push(LETTERS[(k % 26) as usize] as char);
        k /= 26;
        if k == 0 {
            return word;
        }
    }
}

fn main() {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let n: usize = line.trim().parse().unwrap();
    let mut seed: u64 = 42;
    let mut words = Vec::with_capacity(n);
    for _ in 0..n {
        seed = (seed * 1103515245 + 12345) % 2147483648;
        words.push(word_for(seed % 20000));
    }
    let text = words.join(" ");
    let mut counts: HashMap<&str, u64> = HashMap::new();
    for word in text.split(' ') {
        *counts.entry(word).or_insert(0) += 1;
    }
    println!("{}", counts.len());
    let mut ranked: Vec<(&str, u64)> = counts.into_iter().collect();
    ranked.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(b.0)));
    for (word, count) in ranked.iter().take(5) {
        println!("{} {}", word, count);
    }
}
