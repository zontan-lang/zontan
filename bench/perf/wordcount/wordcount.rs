use std::collections::HashMap;
use std::io::BufRead;

fn main() {
    let mut counts: HashMap<String, i64> = HashMap::new();
    let mut total = 0i64;
    for line in std::io::stdin().lock().lines() {
        for word in line.unwrap().split_whitespace() {
            match counts.get_mut(word) {
                Some(count) => *count += 1,
                None => {
                    counts.insert(word.to_string(), 1);
                }
            }
            total += 1;
        }
    }
    println!("{} {}", total, counts.len());
    let mut entries: Vec<(&String, &i64)> = counts.iter().collect();
    entries.sort_by(|a, b| b.1.cmp(a.1).then(a.0.cmp(b.0)));
    for (word, count) in entries.into_iter().take(5) {
        println!("{} {}", word, count);
    }
}
