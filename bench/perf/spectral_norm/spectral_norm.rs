use std::io::BufRead;

fn matrix_at(i: usize, j: usize) -> f64 {
    1.0 / ((i + j) * (i + j + 1) / 2 + i + 1) as f64
}

fn times(v: &[f64]) -> Vec<f64> {
    (0..v.len())
        .map(|i| v.iter().enumerate().map(|(j, x)| matrix_at(i, j) * x).sum())
        .collect()
}

fn times_transposed(v: &[f64]) -> Vec<f64> {
    (0..v.len())
        .map(|i| v.iter().enumerate().map(|(j, x)| matrix_at(j, i) * x).sum())
        .collect()
}

fn main() {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let n: usize = line.trim().parse().unwrap();
    let mut u = vec![1.0; n];
    let mut v = u.clone();
    for _ in 0..10 {
        v = times_transposed(&times(&u));
        u = times_transposed(&times(&v));
    }
    let vbv: f64 = u.iter().zip(&v).map(|(a, b)| a * b).sum();
    let vv: f64 = v.iter().map(|b| b * b).sum();
    println!("{}", (vbv / vv).sqrt());
}
