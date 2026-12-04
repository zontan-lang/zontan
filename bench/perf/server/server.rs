use std::io::{BufRead, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::thread;

fn find(buffer: &[u8], needle: &[u8]) -> Option<usize> {
    buffer.windows(needle.len()).position(|w| w == needle)
}

fn read_head(conn: &mut TcpStream, buffer: &mut Vec<u8>) -> Option<String> {
    let mut chunk = [0u8; 65536];
    loop {
        if let Some(at) = find(buffer, b"\r\n\r\n") {
            let head = String::from_utf8(buffer[..at + 4].to_vec()).unwrap();
            buffer.drain(..at + 4);
            return Some(head);
        }
        let n = conn.read(&mut chunk).unwrap_or(0);
        if n == 0 {
            return None;
        }
        buffer.extend_from_slice(&chunk[..n]);
    }
}

fn handle(mut conn: TcpStream) {
    conn.set_nodelay(true).unwrap();
    let mut buffer = Vec::new();
    while let Some(head) = read_head(&mut conn, &mut buffer) {
        let path = head.split("\r\n").next().unwrap().split(' ').nth(1).unwrap().to_string();
        let body = format!("{{\"ok\": true, \"path\": \"{}\"}}", path);
        let response = format!("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{}", body.len(), body);
        if conn.write_all(response.as_bytes()).is_err() {
            return;
        }
    }
}

fn main() {
    let port: u16 = std::io::stdin().lock().lines().next().unwrap().unwrap().trim().parse().unwrap();
    let listener = TcpListener::bind(("127.0.0.1", port)).unwrap();
    for conn in listener.incoming() {
        if let Ok(conn) = conn {
            thread::spawn(move || handle(conn));
        }
    }
}
