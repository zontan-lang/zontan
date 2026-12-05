use std::io::{self, Read, Write};
use std::os::unix::net::{UnixListener, UnixStream};
use std::thread;

const MODULUS: i64 = 1000000007;
const CLIENTS: usize = 4;
const WORKERS: usize = 4;
const PATH: &str = "http_unix.sock";

fn find(haystack: &[u8], needle: &[u8]) -> Option<usize> {
    haystack.windows(needle.len()).position(|window| window == needle)
}

fn content_length(head: &str) -> usize {
    let mut length = 0;
    for line in head.split("\r\n") {
        if line.to_lowercase().starts_with("content-length:") {
            length = line.split(':').nth(1).unwrap().trim().parse().unwrap_or(0);
        }
    }
    length
}

struct Message {
    head: String,
    body: Vec<u8>,
}

fn read_message(conn: &mut UnixStream, buffer: &mut Vec<u8>) -> Option<Message> {
    let mut chunk = [0u8; 65536];
    loop {
        if let Some(at) = find(buffer, b"\r\n\r\n") {
            let end = at + 4;
            let head = String::from_utf8(buffer[..end].to_vec()).unwrap();
            let wanted = end + content_length(&head);
            while buffer.len() < wanted {
                let n = conn.read(&mut chunk).unwrap();
                if n == 0 {
                    return None;
                }
                buffer.extend_from_slice(&chunk[..n]);
            }
            let body = buffer[end..wanted].to_vec();
            buffer.drain(..wanted);
            return Some(Message { head, body });
        }
        let n = conn.read(&mut chunk).unwrap_or(0);
        if n == 0 {
            return None;
        }
        buffer.extend_from_slice(&chunk[..n]);
    }
}

fn handle(mut conn: UnixStream) {
    let mut buffer = Vec::new();
    while let Some(request) = read_message(&mut conn, &mut buffer) {
        let path = request.head.split("\r\n").next().unwrap().split(' ').nth(1).unwrap().to_string();
        let body = format!("{{\"ok\": true, \"path\": \"{}\", \"received\": {}}}", path, request.body.len());
        let response = format!("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{}", body.len(), body);
        if conn.write_all(response.as_bytes()).is_err() {
            return;
        }
    }
}

fn client(id: usize, count: usize) -> i64 {
    let mut conn = UnixStream::connect(PATH).unwrap();
    let mut buffer = Vec::new();
    let mut checksum = 0i64;
    for i in 0..count {
        let body = format!("{{\"id\": {}, \"client\": {}}}", i, id);
        let request = format!(
            "POST /items/{} HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{}",
            i % 100, body.len(), body
        );
        conn.write_all(request.as_bytes()).unwrap();
        let response = read_message(&mut conn, &mut buffer).unwrap();
        let status: i64 = response.head.split(' ').nth(1).unwrap().parse().unwrap();
        let mut kind = 0;
        for line in response.head.split("\r\n") {
            if line.to_lowercase().starts_with("content-type:") {
                kind = line.splitn(2, ':').nth(1).unwrap().trim().chars().count() as i64;
            }
        }
        checksum = (checksum * 31 + status + response.body.len() as i64 + kind) % MODULUS;
    }
    checksum
}

fn main() {
    let mut line = String::new();
    io::stdin().read_line(&mut line).unwrap();
    let n: usize = line.trim().parse().unwrap_or(0);
    let _ = std::fs::remove_file(PATH);
    let listener = UnixListener::bind(PATH).unwrap();
    for _ in 0..WORKERS {
        let shared = listener.try_clone().unwrap();
        thread::spawn(move || {
            for conn in shared.incoming() {
                if let Ok(conn) = conn {
                    handle(conn);
                }
            }
        });
    }
    let clients: Vec<_> = (0..CLIENTS).map(|id| thread::spawn(move || client(id, n / CLIENTS))).collect();
    let mut total = 0;
    for handle in clients {
        total = (total + handle.join().unwrap()) % MODULUS;
    }
    println!("{}", total);
    std::fs::remove_file(PATH).unwrap();
}
