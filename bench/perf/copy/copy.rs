use std::fs::File;
use std::io::{BufRead, BufReader, BufWriter, Write};

fn main() -> std::io::Result<()> {
    let paths: Vec<String> = std::env::args().skip(1).collect();
    let input = BufReader::new(File::open(&paths[0])?);
    let mut out = BufWriter::new(File::create(&paths[1])?);
    let mut count = 0u64;
    for line in input.lines() {
        let line = line?;
        out.write_all(line.as_bytes())?;
        out.write_all(b"\n")?;
        count += 1;
    }
    out.flush()?;
    println!("{}", count);
    Ok(())
}
