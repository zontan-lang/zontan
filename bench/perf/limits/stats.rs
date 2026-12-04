use std::io::Read;
fn main() {
    let mut s = String::new();
    std::io::stdin().read_to_string(&mut s).unwrap();
    let v: Vec<i64> = s.split_whitespace().map(|t| t.parse().unwrap()).collect();
    let (n, rounds, mode) = (v[0] as usize, v[1], v[2]);
    let mut state: i64 = 12345;
    let xs: Vec<i64> = (0..n).map(|_| { state = (state * 1103515245 + 12345) % 2147483648; state % 100000 }).collect();
    let fs: Vec<f64> = xs.iter().map(|&x| x as f64 * 0.001).collect();
    let gs: Vec<f64> = fs.iter().rev().copied().collect();
    let (mut total, mut ftotal) = (0i64, 0.0f64);
    for r in 0..rounds {
        match mode {
            0 => total += xs.iter().sum::<i64>(),
            1 => total += xs.iter().map(|x| x * x).sum::<i64>(),
            2 => total += xs.iter().copied().max().unwrap() + r,
            3 => total += xs.iter().filter(|&&x| x % 2 == 0).count() as i64,
            4 => ftotal += fs.iter().zip(&gs).map(|(a, b)| a * b).sum::<f64>(),
            _ => { let a = r as f64 * 0.5; let zs: Vec<f64> = fs.iter().zip(&gs).map(|(f, g)| f * a + g).collect(); ftotal += zs[r as usize % n]; }
        }
    }
    println!("{} {:.17e}", total, ftotal);
}
