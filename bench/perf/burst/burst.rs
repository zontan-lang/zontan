use std::collections::HashMap;
use std::io::BufRead;

const MODULUS: usize = 1000000007;

fn round_checksum(n: usize, round: usize) -> usize {
    let names: Vec<String> = (0..n).map(|i| format!("customer-{}-{}-account", i, round)).collect();
    let mut index: HashMap<&str, usize> = HashMap::new();
    for (i, name) in names.iter().enumerate() {
        index.insert(name, i);
    }
    let mut checksum = index.len();
    for name in &names {
        checksum = (checksum + name.len() + index[name.as_str()]) % MODULUS;
    }
    checksum
}

fn piece_of(i: usize, round: usize, piece: usize) -> String {
    let label = format!("{}-{}", i, round);
    let mut text = String::with_capacity(piece.max(label.len()));
    text.extend(std::iter::repeat('x').take(piece.saturating_sub(label.len())));
    text.push_str(&label);
    text
}

fn main() {
    let mut lines = std::io::stdin().lock().lines();
    let mut next = || -> usize { lines.next().and_then(|l| l.ok()).and_then(|l| l.trim().parse().ok()).unwrap_or(0) };
    let n = next();
    let rounds = next();
    let piece = next();
    let keep_one_in = next();
    let mut checksum = 0;
    let mut kept: Vec<String> = Vec::new();
    for round in 0..rounds {
        if piece == 0 {
            checksum = (checksum + round_checksum(n, round)) % MODULUS;
            continue;
        }
        let pieces: Vec<String> = (0..n).map(|i| piece_of(i, round, piece)).collect();
        for (i, text) in pieces.iter().enumerate() {
            checksum = (checksum + text.len() + text.as_bytes()[piece - 1] as usize) % MODULUS;
            if keep_one_in > 0 && i % keep_one_in == 0 {
                kept.push(text.clone());
            }
        }
    }
    eprintln!("ready");
    let resumed = lines.next().is_some();
    println!("{} {}", (checksum + kept.len()) % MODULUS, resumed);
}
