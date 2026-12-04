use std::collections::BTreeMap;
use std::io::BufRead;

const MODULUS: i64 = 1000000007;
const LETTERS: &[u8] = b"abcdefghijklmnopqrstuvwxyz";
const CATEGORIES: [&str; 8] = ["tools", "garden", "kitchen", "toys", "books", "audio", "office", "sports"];

struct Rng {
    state: i64,
}

impl Rng {
    fn next(&mut self, bound: i64) -> i64 {
        self.state = (self.state * 1103515245 + 12345) % 2147483648;
        (self.state / 65536) % bound
    }
}

struct Item {
    name: String,
    category: &'static str,
    qty: i64,
    cents: i64,
}

fn word(mut k: i64) -> String {
    let mut text = String::new();
    loop {
        text.push(LETTERS[(k % 26) as usize] as char);
        k /= 26;
        if k == 0 {
            return text;
        }
    }
}

fn generate(count: usize) -> Vec<Item> {
    let mut rng = Rng { state: 5 };
    (0..count)
        .map(|_| {
            let name = word(rng.next(50000));
            let category = CATEGORIES[rng.next(CATEGORIES.len() as i64) as usize];
            let qty = 1 + rng.next(1000);
            let cents = 100 + rng.next(100000);
            Item { name, category, qty, cents }
        })
        .collect()
}

fn money(cents: i64) -> String {
    format!("{}.{:02}", cents / 100, cents % 100)
}

fn format_line(item: &Item) -> String {
    let share = item.qty as f64 / 8.0;
    format!(
        "{:<6} {:<8}{:>6}{:>10}{:>12} {:?}",
        item.name,
        item.category,
        item.qty,
        money(item.cents),
        money(item.qty * item.cents),
        share
    )
}

#[derive(Default)]
struct Totals {
    rows: i64,
    qty: i64,
    cents: i64,
}

fn parse_csv(csv: &str) -> Result<BTreeMap<&str, Totals>, String> {
    let mut totals: BTreeMap<&str, Totals> = BTreeMap::new();
    for line in csv.split('\n') {
        let fields: Vec<&str> = line.split(',').collect();
        if fields.len() != 4 {
            return Err(format!("bad line: {}", line));
        }
        let qty: i64 = fields[2].parse().map_err(|_| format!("bad qty: {}", line))?;
        let cents: i64 = fields[3].parse().map_err(|_| format!("bad cents: {}", line))?;
        let t = totals.entry(fields[1]).or_default();
        t.rows += 1;
        t.qty += qty;
        t.cents += qty * cents;
    }
    Ok(totals)
}

fn main() -> Result<(), String> {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let n: usize = line.trim().parse().unwrap();
    let items = generate(n);
    let lines: Vec<String> = items.iter().map(format_line).collect();
    let text = lines.join("\n");
    let checksum = lines.iter().fold(0, |acc, l| (acc * 31 + l.chars().count() as i64) % MODULUS);
    let csv: Vec<String> =
        items.iter().map(|i| format!("{},{},{},{}", i.name, i.category, i.qty, i.cents)).collect();
    let csv = csv.join("\n");
    let totals = parse_csv(&csv)?;
    let summary: Vec<String> =
        totals.iter().map(|(k, t)| format!("{}:{}:{}:{}", k, t.rows, t.qty, money(t.cents))).collect();
    println!("{} {} {}", text.len(), checksum, lines[0]);
    println!("{}", summary.join(" "));
    Ok(())
}
