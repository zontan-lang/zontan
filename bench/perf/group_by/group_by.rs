use std::collections::HashMap;
use std::io::BufRead;

const SERVICES: i64 = 50;

struct Rng {
    state: i64,
}

impl Rng {
    fn next(&mut self, bound: i64) -> i64 {
        self.state = (self.state * 1103515245 + 12345) % 2147483648;
        (self.state / 65536) % bound
    }
}

#[derive(Default)]
struct Stats {
    millis: Vec<i64>,
    errors: i64,
}

fn generate(count: usize) -> Vec<String> {
    let mut rng = Rng { state: 7 };
    (0..count)
        .map(|_| {
            let service = format!("svc-{}", rng.next(SERVICES));
            let level = if rng.next(10) == 0 { "ERROR" } else { "INFO" };
            let millis = 1 + rng.next(1000);
            format!("{} {} {}", service, level, millis)
        })
        .collect()
}

fn main() {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let n: usize = line.trim().parse().unwrap();
    let lines = generate(n);
    let mut groups: HashMap<String, Stats> = HashMap::new();
    for line in &lines {
        let parts: Vec<&str> = line.split(' ').collect();
        let millis: i64 = parts[2].parse().unwrap_or(0);
        let s = groups.entry(parts[0].to_string()).or_default();
        if parts[1] == "ERROR" {
            s.errors += 1;
        }
        s.millis.push(millis);
    }
    let mut names: Vec<&String> = groups.keys().collect();
    names.sort();
    let mut checksum = 0;
    for name in names {
        let s = &groups[name];
        let mut sorted = s.millis.clone();
        sorted.sort();
        let count = sorted.len();
        let p50 = sorted[count / 2];
        let p95 = sorted[std::cmp::min(count - 1, count * 95 / 100)];
        checksum += p50 * 7 + p95 * 3 + s.errors;
        if name == "svc-0" || name == "svc-49" {
            println!("{} {} {} {} {}", name, count, s.errors, p50, p95);
        }
    }
    println!("{} {}", groups.len(), checksum);
}
