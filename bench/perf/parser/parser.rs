use std::io::Read;

const MODULUS: i64 = 1000003;
const MAX_DEPTH: i64 = 8;
const ROUNDS: i64 = 4;

struct Rng {
    state: i64,
}

struct Parser<'a> {
    src: &'a [u8],
    pos: usize,
}

fn next(rng: &mut Rng, bound: i64) -> i64 {
    rng.state = (rng.state * 1103515245 + 12345) % 2147483648;
    (rng.state / 65536) % bound
}

fn generate(depth: i64, rng: &mut Rng, out: &mut Vec<u8>) {
    let kind = next(rng, 5);
    if depth == 0 || kind < 2 {
        out.extend_from_slice(next(rng, 10000).to_string().as_bytes());
        return;
    }
    if kind == 4 {
        out.push(b'(');
        generate(depth - 1, rng, out);
        out.push(b')');
        return;
    }
    generate(depth - 1, rng, out);
    let spaced = next(rng, 2) == 0;
    let operator = match next(rng, 3) {
        0 => b'+',
        1 => b'-',
        _ => b'*',
    };
    if spaced {
        out.extend_from_slice(&[b' ', operator, b' ']);
    } else {
        out.push(operator);
    }
    generate(depth - 1, rng, out);
}

fn source(statements: i64) -> Vec<u8> {
    let mut rng = Rng { state: 7 };
    let mut out = Vec::new();
    for _ in 0..statements {
        generate(MAX_DEPTH, &mut rng, &mut out);
        out.push(b';');
    }
    out
}

fn skip_spaces(p: &mut Parser) {
    while p.pos < p.src.len() && p.src[p.pos] == b' ' {
        p.pos += 1;
    }
}

fn parse_number(p: &mut Parser) -> i64 {
    let mut value = 0;
    while p.pos < p.src.len() && p.src[p.pos] >= b'0' && p.src[p.pos] <= b'9' {
        value = value * 10 + (p.src[p.pos] - b'0') as i64;
        p.pos += 1;
    }
    value
}

fn parse_factor(p: &mut Parser) -> i64 {
    skip_spaces(p);
    if p.src[p.pos] == b'(' {
        p.pos += 1;
        let value = parse_sum(p);
        skip_spaces(p);
        p.pos += 1;
        return value;
    }
    parse_number(p)
}

fn parse_product(p: &mut Parser) -> i64 {
    let mut value = parse_factor(p);
    skip_spaces(p);
    while p.src[p.pos] == b'*' {
        p.pos += 1;
        value = value * parse_factor(p) % MODULUS;
        skip_spaces(p);
    }
    value
}

fn parse_sum(p: &mut Parser) -> i64 {
    let mut value = parse_product(p);
    while p.src[p.pos] == b'+' || p.src[p.pos] == b'-' {
        let plus = p.src[p.pos] == b'+';
        p.pos += 1;
        let right = parse_product(p);
        value = if plus { (value + right) % MODULUS } else { (value + MODULUS - right) % MODULUS };
    }
    value
}

fn parse_all(src: &[u8]) -> (i64, i64) {
    let mut p = Parser { src, pos: 0 };
    let mut checksum = 0;
    let mut count = 0;
    while p.pos < p.src.len() {
        let value = parse_sum(&mut p);
        p.pos += 1;
        checksum = (checksum * 31 + value) % MODULUS;
        count += 1;
    }
    (checksum, count)
}

fn main() {
    let mut input = String::new();
    std::io::stdin().read_to_string(&mut input).unwrap();
    let n: i64 = input.trim().parse().unwrap();
    let src = source(n);
    let mut checksum = 0;
    let mut count = 0;
    for _ in 0..ROUNDS {
        let (round_checksum, round_count) = parse_all(&src);
        checksum = (checksum * 31 + round_checksum) % MODULUS;
        count += round_count;
    }
    println!("bytes {}", src.len());
    println!("statements {}", count);
    println!("checksum {}", checksum);
}
