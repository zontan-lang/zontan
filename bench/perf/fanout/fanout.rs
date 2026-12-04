use std::io::{BufRead, Read, Write};
use std::net::TcpStream;
use std::thread;

const MODULUS: u64 = 1000000007;

fn read_number(lines: &mut impl Iterator<Item = String>) -> usize {
    lines.next().unwrap().trim().parse().unwrap()
}

fn get(port: usize, i: usize) -> (u64, usize) {
    let mut stream = TcpStream::connect(("127.0.0.1", port as u16)).unwrap();
    write!(stream, "GET /item/{} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nConnection: close\r\n\r\n", i, port).unwrap();
    let mut raw = Vec::new();
    stream.read_to_end(&mut raw).unwrap();
    let split = raw.windows(4).position(|w| w == b"\r\n\r\n").unwrap();
    let head = std::str::from_utf8(&raw[..split]).unwrap();
    let status = head.split(' ').nth(1).unwrap().parse().unwrap();
    (status, raw.len() - split - 4)
}

fn main() {
    let mut lines = std::io::stdin().lock().lines().map(|l| l.unwrap());
    let count = read_number(&mut lines);
    let port = read_number(&mut lines);
    let handles: Vec<_> = (0..count).map(|i| thread::spawn(move || get(port, i))).collect();
    let mut checksum = 0u64;
    for handle in handles {
        let (status, length) = handle.join().unwrap();
        checksum = (checksum * 31 + status + length as u64) % MODULUS;
    }
    println!("{} {}", count, checksum);
}
