use std::io::BufRead;

fn sequence(length: usize, seed: i64) -> Vec<i64> {
    let mut state = seed;
    (0..length)
        .map(|_| {
            state = (state * 1103515245 + 12345) % 2147483648;
            (state / 65536) % 4
        })
        .collect()
}

fn lcs_table(a: &[i64], b: &[i64]) -> Vec<Vec<i64>> {
    let mut table = vec![vec![0i64; b.len() + 1]; a.len() + 1];
    for i in 1..=a.len() {
        for j in 1..=b.len() {
            table[i][j] = if a[i - 1] == b[j - 1] {
                table[i - 1][j - 1] + 1
            } else {
                table[i - 1][j].max(table[i][j - 1])
            };
        }
    }
    table
}

fn edit_distance(a: &[i64], b: &[i64]) -> i64 {
    let mut previous: Vec<i64> = (0..=b.len() as i64).collect();
    for i in 1..=a.len() {
        let mut current = vec![i as i64];
        for j in 1..=b.len() {
            let substitute = previous[j - 1] + if a[i - 1] == b[j - 1] { 0 } else { 1 };
            current.push(substitute.min(previous[j] + 1).min(current[j - 1] + 1));
        }
        previous = current;
    }
    previous[b.len()]
}

fn main() {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let n: usize = line.trim().parse().unwrap();
    let a = sequence(n, 3);
    let b = sequence(n + n / 10, 5);
    let table = lcs_table(&a, &b);
    let mut diagonal = 0;
    for k in 0..=a.len() {
        diagonal = (diagonal + table[k][k * b.len() / a.len()]) % 1000000007;
    }
    println!("{} {} {}", table[a.len()][b.len()], diagonal, edit_distance(&a, &b));
}
