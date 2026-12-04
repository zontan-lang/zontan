use std::collections::BTreeMap;
use std::io::{self, Read, Write};
use std::net::{TcpListener, TcpStream};

const MODULUS: i64 = 1000000007;

struct Response {
    status: i64,
    headers: BTreeMap<String, String>,
    body: String,
}

fn write_request(conn: &mut TcpStream, method: &str, url: &str, headers: &[&str], body: &str) {
    let rest = &url["http://".len()..];
    let slash = rest.find('/').unwrap_or(rest.len());
    let host = &rest[..slash];
    let path = if slash == rest.len() { "/" } else { &rest[slash..] };
    let mut text = format!("{} {} HTTP/1.1\r\nHost: {}\r\n", method, path, host);
    for header in headers {
        let colon = header.find(':').unwrap();
        text.push_str(&format!("{}: {}\r\n", &header[..colon], header[colon + 1..].trim()));
    }
    text.push_str(&format!("Content-Length: {}\r\n\r\n{}", body.len(), body));
    conn.write_all(text.as_bytes()).unwrap();
}

struct Incoming<'a> {
    conn: &'a mut TcpStream,
    buffer: Vec<u8>,
}

impl<'a> Incoming<'a> {
    fn receive(&mut self) -> bool {
        let mut chunk = [0u8; 4096];
        let n = self.conn.read(&mut chunk).unwrap();
        self.buffer.extend_from_slice(&chunk[..n]);
        n > 0
    }

    fn line(&mut self, from: usize) -> (usize, usize, usize) {
        let mut at = from;
        loop {
            while at < self.buffer.len() {
                if self.buffer[at] == b'\n' {
                    let end = if at > from && self.buffer[at - 1] == b'\r' { at - 1 } else { at };
                    return (from, end, at + 1);
                }
                at += 1;
            }
            assert!(self.receive());
        }
    }

    fn received(&mut self, end: usize) {
        while self.buffer.len() < end {
            assert!(self.receive());
        }
    }
}

fn read_response(conn: &mut TcpStream) -> Response {
    let mut incoming = Incoming { conn, buffer: Vec::with_capacity(4096) };
    let (start, end, mut next) = incoming.line(0);
    let status: i64 = std::str::from_utf8(&incoming.buffer[start + 9..start + 12]).unwrap().parse().unwrap();
    let _ = end;
    let mut headers = BTreeMap::new();
    loop {
        let (s, e, n) = incoming.line(next);
        next = n;
        if e == s {
            break;
        }
        let line = std::str::from_utf8(&incoming.buffer[s..e]).unwrap().to_string();
        let colon = line.find(':').unwrap();
        let key = line[..colon].to_ascii_lowercase();
        let value = line[colon + 1..].trim().to_string();
        let merged = match headers.get(&key) {
            Some(earlier) => format!("{}, {}", earlier, value),
            None => value,
        };
        headers.insert(key, merged);
    }
    let body_bytes = if headers.get("transfer-encoding").map_or(false, |t| t.to_ascii_lowercase().ends_with("chunked")) {
        let mut pieces = Vec::new();
        loop {
            let (s, e, n) = incoming.line(next);
            let digits = std::str::from_utf8(&incoming.buffer[s..e]).unwrap();
            let size = usize::from_str_radix(digits.split(';').next().unwrap().trim(), 16).unwrap();
            if size == 0 {
                let mut trailer = incoming.line(n);
                while trailer.1 > trailer.0 {
                    trailer = incoming.line(trailer.2);
                }
                break;
            }
            incoming.received(n + size);
            pieces.extend_from_slice(&incoming.buffer[n..n + size]);
            let ending = incoming.line(n + size);
            next = ending.2;
        }
        pieces
    } else {
        let length: usize = headers.get("content-length").unwrap().parse().unwrap();
        incoming.received(next + length);
        incoming.buffer[next..next + length].to_vec()
    };
    Response { status, headers, body: String::from_utf8(body_bytes).unwrap() }
}

struct Request {
    method: String,
    path: String,
    body: String,
}

fn head_end(text: &str) -> Option<usize> {
    text.find("\r\n\r\n").map(|at| at + 4)
}

fn content_length(head: &str) -> usize {
    let mut length = 0;
    for line in head.split("\r\n") {
        if line.to_ascii_lowercase().starts_with("content-length:") {
            length = line.split(':').nth(1).unwrap().trim().parse().unwrap_or(0);
        }
    }
    length
}

fn read_text(server: &mut TcpStream) -> String {
    let mut chunk = [0u8; 65536];
    let n = server.read(&mut chunk).unwrap();
    String::from_utf8(chunk[..n].to_vec()).unwrap()
}

fn next_request(server: &mut TcpStream) -> Request {
    let mut text = read_text(server);
    while head_end(&text).is_none() {
        text += &read_text(server);
    }
    let end = head_end(&text).unwrap();
    let wanted = end + content_length(&text[..end]);
    while text.len() < wanted {
        text += &read_text(server);
    }
    let first = text.split("\r\n").next().unwrap();
    let words: Vec<&str> = first.split(' ').collect();
    Request { method: words[0].to_string(), path: words[1].to_string(), body: text[end..wanted].to_string() }
}

fn reply(request: &Request, i: i64) -> String {
    let body = format!(
        "{{\"ok\": true, \"method\": \"{}\", \"path\": \"{}\", \"received\": {}}}",
        request.method,
        request.path,
        request.body.len()
    );
    if i % 3 == 0 {
        let half = body.len() / 2;
        let (first, second) = body.split_at(half);
        return format!(
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n{:x}\r\n{}\r\n{:x}\r\n{}\r\n0\r\n\r\n",
            first.len(),
            first,
            second.len(),
            second
        );
    }
    format!("HTTP/1.1 201 Created\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{}", body.len(), body)
}

fn run(n: i64) -> i64 {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let port = listener.local_addr().unwrap().port();
    let url = format!("http://127.0.0.1:{}/items", port);
    let mut client = TcpStream::connect(("127.0.0.1", port)).unwrap();
    client.set_nodelay(true).unwrap();
    let (mut server, _) = listener.accept().unwrap();
    server.set_nodelay(true).unwrap();
    let mut checksum = 0;
    for i in 0..n {
        let body = format!("{{\"id\": {}, \"name\": \"item {}\", \"tags\": [\"a\", \"b\"]}}", i, i);
        write_request(&mut client, "POST", &format!("{}/{}", url, i % 100), &["Content-Type: application/json", "Accept: application/json"], &body);
        let request = next_request(&mut server);
        server.write_all(reply(&request, i).as_bytes()).unwrap();
        let response = read_response(&mut client);
        let kind = response.headers.get("content-type").map_or(0, |v| v.chars().count() as i64);
        checksum = (checksum * 31 + response.status + response.body.len() as i64 + kind) % MODULUS;
    }
    checksum
}

fn main() {
    let mut line = String::new();
    io::stdin().read_line(&mut line).unwrap();
    let n: i64 = line.trim().parse().unwrap_or(0);
    println!("{}", run(n));
}
