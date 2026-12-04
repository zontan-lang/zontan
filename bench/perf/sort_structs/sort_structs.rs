use std::io::BufRead;

struct Rng {
    state: i64,
}

impl Rng {
    fn next(&mut self, bound: i64) -> i64 {
        self.state = (self.state * 1103515245 + 12345) % 2147483648;
        (self.state / 65536) % bound
    }
}

#[derive(Clone)]
struct Person {
    name: String,
    age: i64,
    score: i64,
}

fn people(count: usize) -> Vec<Person> {
    let mut rng = Rng { state: 11 };
    (0..count)
        .map(|_| {
            let name = format!("p{}", rng.next(5000));
            Person { name, age: 18 + rng.next(60), score: rng.next(1000) }
        })
        .collect()
}

fn checksum(xs: &[i64]) -> i64 {
    xs.iter().enumerate().fold(0, |acc, (i, x)| (acc + (i as i64 + 1) * x) % 1000000007)
}

fn main() {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let n: usize = line.trim().parse().unwrap();
    let everyone = people(n);
    let mut ranked = everyone.clone();
    ranked.sort_by(|a, b| a.age.cmp(&b.age).then(b.score.cmp(&a.score)));
    let mut by_name = everyone;
    by_name.sort_by(|a, b| a.name.cmp(&b.name).then(a.age.cmp(&b.age)));
    let adults: Vec<&Person> = ranked.iter().filter(|p| p.age >= 30 && p.age < 65).collect();
    let bonus: Vec<i64> = adults.iter().map(|p| p.score * 2 + p.age).collect();
    let top: Vec<i64> = by_name.iter().filter(|p| p.score > 900).map(|p| p.name.len() as i64).collect();
    let scores: Vec<i64> = ranked.iter().map(|p| p.score).collect();
    println!("{} {} {}", adults.len(), checksum(&bonus), checksum(&scores));
    println!("{} {} {} {}", top.len(), checksum(&top), by_name[0].name, by_name[n - 1].name);
}
