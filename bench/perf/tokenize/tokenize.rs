use std::collections::HashMap;
use std::io::BufRead;

const LETTERS: &[u8] = b"abcdefghijklmnopqrstuvwxyz";
const OPERATORS: &[u8] = b"+-*/=();";

struct Rng {
    state: i64,
}

impl Rng {
    fn next(&mut self, bound: i64) -> i64 {
        self.state = (self.state * 1103515245 + 12345) % 2147483648;
        (self.state / 65536) % bound
    }
}

fn push_word(text: &mut String, mut k: i64) {
    loop {
        text.push(LETTERS[(k % 26) as usize] as char);
        k /= 26;
        if k == 0 {
            return;
        }
    }
}

fn generate(count: usize) -> String {
    let mut rng = Rng { state: 7 };
    let mut text = String::new();
    for _ in 0..count {
        let kind = rng.next(4);
        if kind < 2 {
            push_word(&mut text, rng.next(3000));
        } else if kind == 2 {
            text.push_str(&rng.next(100000).to_string());
        } else {
            text.push(OPERATORS[rng.next(8) as usize] as char);
        }
        if kind == 2 || rng.next(3) == 0 {
            text.push(' ');
        }
    }
    text
}

struct Summary<'a> {
    tokens: Vec<&'a str>,
    idents: HashMap<&'a str, i64>,
    number_sum: i64,
}

fn scan(text: &str) -> Summary<'_> {
    let bytes = text.as_bytes();
    let mut summary = Summary { tokens: Vec::new(), idents: HashMap::new(), number_sum: 0 };
    let mut i = 0;
    while i < bytes.len() {
        let c = bytes[i];
        let start = i;
        if c.is_ascii_whitespace() {
            i += 1;
            continue;
        } else if c.is_ascii_alphabetic() {
            while i < bytes.len() && bytes[i].is_ascii_alphabetic() {
                i += 1;
            }
            *summary.idents.entry(&text[start..i]).or_insert(0) += 1;
        } else if c.is_ascii_digit() {
            while i < bytes.len() && bytes[i].is_ascii_digit() {
                i += 1;
            }
            let value: i64 = text[start..i].parse().unwrap();
            summary.number_sum = (summary.number_sum + value) % 1000000007;
        } else {
            i += 1;
        }
        summary.tokens.push(&text[start..i]);
    }
    summary
}

fn main() {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let n: usize = line.trim().parse().unwrap();
    let text = generate(n);
    let summary = scan(&text);
    let weighted = summary.idents.iter().fold(0, |acc, (k, v)| (acc + v * k.len() as i64) % 1000000007);
    let longest = summary.tokens.iter().map(|t| t.len()).max().unwrap_or(0);
    println!("{} {} {} {} {}", summary.tokens.len(), summary.idents.len(), summary.number_sum, weighted, longest);
}
