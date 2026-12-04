use std::io::Read;

const ROUNDS: i64 = 100;

fn main() {
    let mut input = String::new();
    std::io::stdin().read_to_string(&mut input).unwrap();
    let n: usize = input.trim().parse().unwrap();
    let mut state: i64 = 12345;
    let xs: Vec<i64> = (0..n)
        .map(|_| {
            state = (state * 1103515245 + 12345) % 2147483648;
            state % 100000
        })
        .collect();
    let fs: Vec<f64> = xs.iter().map(|&x| x as f64 * 0.001).collect();
    let gs: Vec<f64> = fs.iter().rev().copied().collect();
    let mut total: i64 = 0;
    let mut ftotal: f64 = 0.0;
    for r in 0..ROUNDS {
        total += xs.iter().sum::<i64>();
        total += xs.iter().map(|x| x * x).sum::<i64>();
        total += xs.iter().copied().max().unwrap() + r;
        total += xs.iter().filter(|&&x| x % 2 == 0).count() as i64;
        let limit = r * 997 % 90000;
        let picked: Vec<i64> = xs.iter().copied().filter(|&x| x > limit).collect();
        total += picked.len() as i64 + picked[r as usize % picked.len()];
        ftotal += fs.iter().zip(&gs).map(|(f, g)| f * g).sum::<f64>();
        let a = r as f64 * 0.5;
        let zs: Vec<f64> = fs.iter().zip(&gs).map(|(f, g)| f * a + g).collect();
        ftotal += zs[r as usize % zs.len()];
        let scaled: Vec<f64> = fs.iter().map(|f| f * a + 1.0).collect();
        ftotal += scaled[(r as usize * 7) % scaled.len()];
    }
    println!("{} {:.17e}", total, ftotal);
}
