use std::time::Instant;

const CHARACTERS: usize = 1_000_000;
const PASSES: usize = 20;
const MIXED_BASES: [u32; 10] = [0x61, 0x3B1, 0x430, 0x5D0, 0x915, 0x3042, 0x4E00, 0xAC00, 0x2010, 0x1F600];

fn code_for(kind: &str, i: usize) -> u32 {
    let i32_ = i as u32;
    match kind {
        "ascii" => 0x61 + i32_ % 26,
        "latin" => if i % 4 == 3 { 0xC0 + (i32_ * 7) % 0x190 } else { 0x61 + i32_ % 26 },
        _ => MIXED_BASES[i % 10] + ((i * 7) % 20) as u32,
    }
}

fn text_of(kind: &str) -> String {
    (0..CHARACTERS).map(|i| char::from_u32(code_for(kind, i)).unwrap()).collect()
}

fn decode_sum(s: &str) -> u64 {
    s.chars().map(|c| c as u64).sum()
}

fn main() {
    for kind in ["ascii", "latin", "mixed"] {
        let text = text_of(kind);
        let mut best = f64::MAX;
        let mut sum = 0;
        for _ in 0..PASSES {
            let start = Instant::now();
            sum = std::hint::black_box(decode_sum(std::hint::black_box(&text)));
            best = best.min(start.elapsed().as_secs_f64() * 1000.0);
        }
        println!("{} {:.2} ms {}", kind, best, sum);
    }
}
