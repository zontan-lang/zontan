use std::io::Read;

const TAK_ROUNDS: i64 = 30;
const ACK_ROUNDS: i64 = 10;

fn fib(n: i64) -> i64 {
    if n < 2 {
        return n;
    }
    fib(n - 1) + fib(n - 2)
}

fn tak(x: i64, y: i64, z: i64) -> i64 {
    if y >= x {
        return z;
    }
    tak(tak(x - 1, y, z), tak(y - 1, z, x), tak(z - 1, x, y))
}

fn ack(m: i64, n: i64) -> i64 {
    if m == 0 {
        return n + 1;
    }
    if n == 0 {
        return ack(m - 1, 1);
    }
    ack(m - 1, ack(m, n - 1))
}

fn main() {
    let mut input = String::new();
    std::io::stdin().read_to_string(&mut input).unwrap();
    let n: i64 = input.trim().parse().unwrap();
    let mut tak_total = 0;
    for r in 0..TAK_ROUNDS {
        tak_total += tak(24 + r % 3, 16, 8);
    }
    let mut ack_total = 0;
    for r in 0..ACK_ROUNDS {
        ack_total += ack(2, 300 + r) + ack(3, 6);
    }
    println!("fib {}", fib(n));
    println!("tak {}", tak_total);
    println!("ack {}", ack_total);
}
