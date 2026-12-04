use std::process::Command;

fn main() {
    let path = std::env::args().nth(1).unwrap();
    let out = Command::new("cat").arg(path).output().unwrap();
    println!("{} {}", out.stdout.len(), out.status.code().unwrap_or(1));
}
