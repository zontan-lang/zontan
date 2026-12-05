use std::io::{BufRead, BufReader, Write};
use std::process::{Command, Stdio};

fn spawn(program: &str, args: &[&str]) -> std::process::Child {
    Command::new(program).args(args).stdout(Stdio::piped()).stderr(Stdio::null()).spawn().unwrap()
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    match args[1].as_str() {
        "lines" => {
            let mut child = spawn("seq", &["1", &args[2]]);
            let mut reader = BufReader::with_capacity(65536, child.stdout.take().unwrap());
            let (mut lines, mut bytes) = (0u64, 0u64);
            let mut line = Vec::new();
            loop {
                line.clear();
                let got = reader.read_until(b'\n', &mut line).unwrap();
                if got == 0 { break; }
                lines += 1;
                bytes += got as u64;
            }
            child.wait().unwrap();
            println!("{} {}", lines, bytes);
        }
        "owned" => {
            let mut child = spawn("seq", &["1", &args[2]]);
            let reader = BufReader::with_capacity(65536, child.stdout.take().unwrap());
            let (mut lines, mut bytes) = (0u64, 0u64);
            for line in reader.lines() {
                lines += 1;
                bytes += line.unwrap().len() as u64 + 1;
            }
            child.wait().unwrap();
            println!("{} {}", lines, bytes);
        }
        "first" => {
            let mut seen = 0;
            for _ in 0..args[2].parse::<u32>().unwrap() {
                let mut child = spawn("echo", &["x"]);
                let mut reader = BufReader::new(child.stdout.take().unwrap());
                let mut line = String::new();
                if reader.read_line(&mut line).unwrap() > 0 { seen += 1; }
                drop(reader);
                child.wait().unwrap();
            }
            println!("{}", seen);
        }
        _ => {
            let mut child = spawn("sleep", &["3"]);
            println!("holding");
            std::io::stdout().flush().unwrap();
            let mut reader = BufReader::new(child.stdout.take().unwrap());
            let mut line = String::new();
            let _ = reader.read_line(&mut line);
            child.wait().unwrap();
        }
    }
}
