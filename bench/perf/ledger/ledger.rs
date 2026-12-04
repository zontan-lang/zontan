use std::collections::HashMap;
use std::io::BufRead;

const ACCOUNTS: i64 = 20000;

struct Rng {
    state: i64,
}

impl Rng {
    fn next(&mut self, bound: i64) -> i64 {
        self.state = (self.state * 1103515245 + 12345) % 2147483648;
        (self.state / 65536) % bound
    }
}

struct Txn {
    from: String,
    to: String,
    kind: i64,
    amount: i64,
}

#[derive(Default)]
struct Account {
    balance: i64,
    deposits: i64,
    withdrawals: i64,
    transfers: i64,
}

struct Row<'a> {
    name: &'a str,
    balance: i64,
    activity: i64,
}

fn generate(count: usize) -> Vec<Txn> {
    let mut rng = Rng { state: 3 };
    (0..count)
        .map(|_| {
            let kind = rng.next(3);
            let from = format!("acct-{}", rng.next(ACCOUNTS));
            let to = format!("acct-{}", rng.next(ACCOUNTS));
            let amount = 1 + rng.next(500);
            Txn { from, to, kind, amount }
        })
        .collect()
}

fn apply(accounts: &mut HashMap<String, Account>, rejected: &mut i64, t: &Txn) {
    if t.kind == 0 {
        let a = accounts.entry(t.from.clone()).or_default();
        a.balance += t.amount;
        a.deposits += 1;
        return;
    }
    let a = match accounts.get_mut(&t.from) {
        Some(a) if a.balance >= t.amount => a,
        _ => {
            *rejected += 1;
            return;
        }
    };
    a.balance -= t.amount;
    if t.kind == 1 {
        a.withdrawals += 1;
        return;
    }
    a.transfers += 1;
    accounts.entry(t.to.clone()).or_default().balance += t.amount;
}

fn main() {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let n: usize = line.trim().parse().unwrap();
    let txns = generate(n);
    let mut accounts: HashMap<String, Account> = HashMap::new();
    let mut rejected = 0;
    for t in &txns {
        apply(&mut accounts, &mut rejected, t);
    }
    let rows: Vec<Row> = accounts
        .iter()
        .map(|(name, a)| Row { name, balance: a.balance, activity: a.deposits + a.withdrawals + a.transfers })
        .collect();
    let mut active: Vec<&Row> = rows.iter().filter(|r| r.activity >= 40).collect();
    active.sort_by(|a, b| b.balance.cmp(&a.balance).then(a.name.cmp(b.name)));
    let total: i64 = rows.iter().map(|r| r.balance).sum();
    let busiest = rows.iter().map(|r| r.activity).max().unwrap_or(0);
    let requested: i64 = txns.iter().filter(|t| t.kind == 1).map(|t| t.amount).sum();
    let top: Vec<String> = active.iter().take(3).map(|r| format!("{}={}", r.name, r.balance)).collect();
    println!("{} {} {} {} {} {} {}", accounts.len(), rejected, total, requested, active.len(), busiest, top.join(","));
}
