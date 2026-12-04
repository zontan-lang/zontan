use std::io::BufRead;

fn read_number(lines: &mut impl Iterator<Item = std::io::Result<String>>) -> i64 {
    lines.next().and_then(|l| l.ok()).and_then(|l| l.trim().parse().ok()).unwrap_or(0)
}

fn main() {
    let stdin = std::io::stdin();
    let mut lines = stdin.lock().lines();
    let n = read_number(&mut lines);
    let which = read_number(&mut lines);
    let mut acc = 0.0f64;
    for i in 0..n {
        let x = (i % 10000) as f64 * 0.00123 + 0.001;
        acc = match which {
            0 => acc + x.exp(),
            1 => acc + x.sin(),
            2 => acc + x.cos(),
            3 => acc + x.ln(),
            4 => acc + x.atan2(1.5),
            _ => acc + x.exp() + x.sin() + x.cos() + x.ln() + x.atan2(1.5),
        };
    }
    println!("{}", acc);
}
