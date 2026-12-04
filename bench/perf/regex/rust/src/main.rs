use regex::bytes::Regex;
use std::fs::File;
use std::io::{BufRead, BufReader};

const CHECKSUM_MODULUS: usize = 2147483647;
const LINEAR_REPEATS: usize = 200;

fn each_line(path: &str, mut visit: impl FnMut(&[u8])) {
    let file = File::open(path).unwrap_or_else(|error| {
        eprintln!("cannot read the corpus: {error}");
        std::process::exit(1)
    });
    let mut reader = BufReader::with_capacity(64 * 1024, file);
    let mut line = Vec::new();
    while reader.read_until(b'\n', &mut line).unwrap() > 0 {
        if line.last() == Some(&b'\n') {
            line.pop();
        }
        visit(&line);
        line.clear();
    }
}

fn ascii(pattern: &str) -> Regex {
    Regex::new(&format!("(?-u){pattern}")).unwrap()
}

fn count_matches(pattern: &str, path: &str) -> String {
    let re = ascii(pattern);
    let mut count = 0;
    each_line(path, |line| {
        if re.is_match(line) {
            count += 1;
        }
    });
    count.to_string()
}

fn words(path: &str) -> String {
    let word = ascii(r"\w+");
    let (mut count, mut length) = (0, 0);
    each_line(path, |line| {
        for found in word.find_iter(line) {
            count += 1;
            length += found.len();
        }
    });
    format!("{count} {length}")
}

fn captures(path: &str) -> String {
    let pair = ascii(r#"(\w+)=("[^"]*"|\S+)"#);
    let (mut count, mut length) = (0, 0);
    each_line(path, |line| {
        for groups in pair.captures_iter(line) {
            count += 1;
            length += groups[1].len() + groups[2].len();
        }
    });
    format!("{count} {length}")
}

fn replace(path: &str) -> String {
    let address = ascii(r"(\w+)@(\w+)\.com");
    let mut checksum = 0;
    each_line(path, |line| {
        checksum = (checksum * 31 + address.replace_all(line, &b"${2} at ${1}"[..]).len()) % CHECKSUM_MODULUS;
    });
    checksum.to_string()
}

fn split(path: &str) -> String {
    let separator = ascii(r"\s*[,;]\s*");
    let mut pieces = 0;
    each_line(path, |line| pieces += separator.split(line).count());
    pieces.to_string()
}

fn linear(kilobytes: usize) -> String {
    let nested = ascii("(x+x+)+y");
    let text = vec![b'x'; kilobytes * 1024];
    (0..LINEAR_REPEATS).filter(|_| nested.is_match(&text)).count().to_string()
}

fn run(row: &str, dir: &str) -> String {
    let log = format!("{dir}/log.txt");
    match row {
        "filter_prefix" => count_matches("ERROR [a-z]+: timeout", &log),
        "filter_inner" => count_matches(r"[a-z0-9.]+@[a-z]+\.com", &log),
        "filter_classes" => count_matches(r"\b[A-Z][a-z]+ [A-Z][a-z]+\b", &log),
        "filter_alternation" => count_matches("(GET|POST|PUT|DELETE) /api/v[0-9]+/", &log),
        "filter_case" => count_matches("(?i)fatal|panic", &log),
        "words" => words(&format!("{dir}/prose.txt")),
        "captures" => captures(&log),
        "replace" => replace(&log),
        "split" => split(&log),
        "validate" => count_matches(r"^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$", &format!("{dir}/emails.txt")),
        "linear10" => linear(10),
        "linear20" => linear(20),
        "linear40" => linear(40),
        _ => {
            eprintln!("unknown row `{row}`");
            std::process::exit(1)
        }
    }
}

fn main() {
    let given: Vec<String> = std::env::args().skip(1).collect();
    if given.len() != 2 {
        eprintln!("usage: regex ROW DIR");
        std::process::exit(1);
    }
    println!("{} {}", given[0], run(&given[0], &given[1]));
}
