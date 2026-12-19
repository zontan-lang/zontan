# std.compress

```
import std.compress (gzip, gunzip, zlib_compress, zlib_decompress, deflate, inflate, crc32, adler32)
```

Compression of binary data in memory: gzip (RFC 1952, `.gz`, HTTP `gzip`), zlib (RFC 1950, PNG, HTTP `deflate`) and raw
deflate (RFC 1951, zip entries), both directions, and the checksums CRC-32 and Adler-32. Pure: no effect, nothing to
grant. Data is `Bytes`. On `--target wasm` the checksums build and run; compressing and decompressing do not build there
yet (the error names the builtin the wasm backend lacks).

| Item | Meaning |
|---|---|
| `gzip(data: Bytes) -> Bytes`, `(text: Str)`, `(stream: Chunks)` | a gzip member at level 6; a `Str` stands for its UTF-8 bytes; a `Chunks` stream (from `read_chunks`) is read to its end without holding the input whole |
| `gzip(data, level: Int) -> Bytes` | the same at level `0..=9` (0 stored, 1 fastest, 9 smallest); a level outside `0..=9` aborts |
| `gunzip(data: Bytes) -> Result[Bytes, Str]`, `(stream: Chunks)` | every member of the input, each CRC-32 and size checked; output limit 1 GiB |
| `gunzip(data, limit: Int) -> Result[Bytes, Str]` | the same with the output limit in bytes; a larger output is an `Err`, so a bomb never allocates; `limit < 0` aborts |
| `zlib_compress`, `zlib_decompress` | the same eight versions for zlib; Adler-32 checked; a preset dictionary is an `Err` |
| `deflate`, `inflate` | the same for raw deflate; `inflate` stops at the final block and an extra byte after it is an `Err` |
| `crc32(x) -> Int`, `adler32(x) -> Int` | `x` is `Bytes`, `Str` or `Chunks`; the checksum as `0..2^32-1` |
| `MAX_OUTPUT` | the default limit, `1_073_741_824` |

- A call picks its version by the number of arguments, then by the type of the first: `gzip(data)` and `gzip(data, 9)`.
- The same input and level give the same bytes on every target and run: the gzip header has no name, MTIME 0 and OS 255.
- Decoders never abort on input. A bad stream is `Err("<function>: <problem> at byte <n>")`; the wrong decoder for
  the data is named (`gunzip` on zlib data says `use zlib_decompress`). `?` passes the message on in a function that
  returns `Result[_, Str]`.
- Zero bytes after the last gzip member are accepted, as `gzip -d` does for a padded `.tar.gz`; any other trailing
  byte is an `Err`.
- Level 6 gives output the size of Go's `compress/gzip` or smaller. Decoding is faster than Go's; encoding at level 6
  is within 1.1x of Go's time.
- The compressed input of `gunzip(stream)` is joined first, so peak memory is input plus output.

Not in std.compress: zip and tar archives (`std.archive`; a zip entry is raw deflate: `inflate`), bzip2, xz, zstd, brotli, preset
dictionaries, a stream that decodes or encodes in constant memory, and a compressed `Str` return (decoded bytes may not
be UTF-8: use `to_text` from the prelude).

## Example

```
module logsummary

import std.io (print)
import std.env (args)
import std.fs (read_bytes, FsError)
import std.compress (gunzip, gzip)

fn level_counts(log: Str) -> Map[Str, Int] {
    let mut counts: Map[Str, Int] = empty_map()
    for line in log.split("\n") {
        let level = line.split(" ").get(0).unwrap_or("")
        if level != "" {
            counts[level] = counts.get(level).unwrap_or(0) + 1
        }
    }
    counts
}

fn summary(packed: Bytes) -> Result[Str, Str] {
    let text = to_text(gunzip(packed)?).ok_or("the log is not UTF-8")?
    let counts = level_counts(text)
    Ok(counts.keys().sort().map(fn(level) { "${level} ${counts[level]}" }).join("\n"))
}

fn main() -> Result[Unit, Str] uses io, env, fs {
    let path = args().get(0).ok_or("usage: logsummary <file.log.gz>")?
    print(summary(read_bytes(path).map_err(fn(e) { "${path}: cannot read" })?)?)
    Ok(())
}

test "a gzipped log is summarised, a bad file is an error" {
    let log = "INFO start\nWARN slow\nINFO done\nERROR boom"
    assert summary(gzip(log)) == Ok("ERROR 1\nINFO 2\nWARN 1")
    assert summary(to_bytes("not gzip")).is_err()
}
```
