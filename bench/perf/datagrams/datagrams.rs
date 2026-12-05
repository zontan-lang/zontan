use std::io::{Read, Write};
use std::net::UdpSocket;
use std::os::unix::net::{UnixListener, UnixStream};

fn pair() -> (UdpSocket, UdpSocket) {
    let service = UdpSocket::bind("127.0.0.1:0").unwrap();
    let peer = UdpSocket::bind("127.0.0.1:0").unwrap();
    peer.connect(service.local_addr().unwrap()).unwrap();
    (service, peer)
}

fn udp_rtt(rounds: usize) -> usize {
    let (service, peer) = pair();
    let data = [0u8; 64];
    let mut buffer = vec![0u8; 65536];
    let mut ok = 0;
    for _ in 0..rounds {
        peer.send(&data).unwrap();
        let (n, from) = service.recv_from(&mut buffer).unwrap();
        service.send_to(&buffer[..n], from).unwrap();
        if peer.recv(&mut buffer).unwrap() == 64 {
            ok += 1;
        }
    }
    ok
}

fn udp_send(rounds: usize) -> usize {
    let (_service, peer) = pair();
    let data = [0u8; 64];
    (0..rounds).filter(|_| matches!(peer.send(&data), Ok(64))).count()
}

fn udp_recv(rounds: usize) -> usize {
    let (service, peer) = pair();
    let data = [0u8; 64];
    let mut buffer = vec![0u8; 65536];
    let mut bytes = 0;
    for _ in 0..rounds {
        peer.send(&data).unwrap();
        bytes += service.recv_from(&mut buffer).unwrap().0;
    }
    bytes
}

fn unix_rtt(rounds: usize) -> usize {
    let path = "/tmp/datagrams-rs.sock";
    let _ = std::fs::remove_file(path);
    let listener = UnixListener::bind(path).unwrap();
    let mut client = UnixStream::connect(path).unwrap();
    let (mut server, _) = listener.accept().unwrap();
    let data = [0u8; 64];
    let mut buffer = vec![0u8; 65536];
    let mut ok = 0;
    for _ in 0..rounds {
        client.write_all(&data).unwrap();
        let n = server.read(&mut buffer).unwrap();
        server.write_all(&buffer[..n]).unwrap();
        if client.read(&mut buffer).unwrap() == 64 {
            ok += 1;
        }
    }
    let _ = std::fs::remove_file(path);
    ok
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let rounds: usize = args[2].parse().unwrap();
    let result = match args[1].as_str() {
        "udp_rtt" => udp_rtt(rounds),
        "udp_send" => udp_send(rounds),
        "udp_recv" => udp_recv(rounds),
        _ => unix_rtt(rounds),
    };
    println!("{}", result);
}
