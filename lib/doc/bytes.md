# Bytes and Chunks

`Bytes` is an immutable sequence of bytes `0..=255`: binary data, not text. `Chunks` is a stream of `Bytes` that a
`for` loop reads, with the same rules as `Lines` (a stream stays in the function that opened it).

## Literals

`b"\x89PNG\r\n"`. Escapes are `\n \t \r \0 \\ \" \$` and `\xNN` (exactly two hex digits). Other characters stand for
their UTF-8 bytes (`b"é"` is `b"\xc3\xa9"`). No interpolation: `$` and `${` are plain bytes. Byte literals cannot
span lines. `Bytes` literals are also patterns in `match`.

## Rules

- `Bytes` and `Str` never mix: `b + s` and `b == s` are type errors. Convert with `to_bytes(s)` (the UTF-8 bytes) and
  `to_text(b)` (`None` unless valid UTF-8); both copy nothing.
- `==`, `!=`, `<`, `<=`, `>`, `>=` work on `Bytes`; the order is by byte, a prefix first. `Bytes` can be `Map` keys
  and sort with `sort`, `min` and `max`.
- `for x in b { }` yields each byte as an `Int`. `b[i]` reads one byte as an `Int` and aborts out of bounds.
- `b[i] = x` replaces one byte (`b` must be `let mut` or a `mut` parameter); it aborts out of bounds or unless
  `0 <= x <= 255`. Other copies of `b` keep their bytes.
- `to_str` and interpolation show the literal form: printable ASCII except `"` and `\` as itself, `\n \t \r \0 \" \\`,
  other bytes as `\x` and two lowercase hex digits: `b"\x00ok"`.

## Functions

| Function | Meaning |
|---|---|
| `len(b) -> Int` | Number of bytes |
| `get(b, i) -> Option[Int]` | The byte at `i`, `None` out of range |
| `b + c` | Concatenation |
| `push(b, x: Int) -> Bytes` | Appends one byte; aborts unless `0 <= x <= 255` |
| `slice(b, start, end) -> Bytes` | Bytes `start..end`, copied; aborts unless `0 <= start <= end <= len(b)` |
| `starts_with(b, prefix)`, `ends_with(b, suffix)`, `contains(b, part)` | `Bool` tests on `Bytes` arguments |
| `split(b, sep) -> List[Bytes]` | Like `Str` `split`; an empty separator aborts |
| `to_bytes(s: Str) -> Bytes` | The UTF-8 bytes of `s` |
| `to_bytes(xs: List[Int]) -> Bytes` | Aborts on an item outside `0..=255` |
| `to_text(b) -> Option[Str]` | `None` unless `b` is valid UTF-8 |
| `be16(b, at)`, `be32(b, at)`, `be64(b, at)` | The big-endian integer stored at `at`; 16 and 32 bits give `0..2^n-1`, 64 the bit pattern; aborts unless `0 <= at` and `at + width <= len(b)` |
| `le16(b, at)`, `le32(b, at)`, `le64(b, at)` | The same, little-endian |
| `be16(n)`, `be32(n)`, `be64(n)`, `le16(n)`, `le32(n)`, `le64(n)` | `n` as 2, 4 or 8 bytes; aborts unless `n` fits the width as a signed or an unsigned number (`-32768 <= n <= 65535` for 16 bits) |

Input and output:

| Function | Module | Meaning |
|---|---|---|
| `read_bytes(path) -> Result[Bytes, FsError]` | `std.fs` | The whole file, unchanged |
| `write_bytes(path, data: Bytes) -> Result[Unit, FsError]` | `std.fs` | Creates or replaces the file |
| `read_chunks(path) -> Result[Chunks, FsError]` | `std.fs` | The file as a stream |
| `read_chunks() -> Chunks` | `std.io` | Standard input as a stream, sharing the buffer with `read_line` |
| `print_bytes(data: Bytes) -> Unit` | `std.io` | Writes the bytes to stdout as they are, without a newline |
| `read_bytes(conn) -> Result[Bytes, NetError]` | `std.net` | Some bytes, empty once the peer closed |
| `write_bytes(conn, data: Bytes) -> Result[Unit, NetError]` | `std.net` | Sends all the bytes |
| `http_get_bytes(url) -> Result[HttpResponseBytes, NetError]` | `std.net` | `http_get` with a `Bytes` body; every HTTP function has such a `_bytes` twin (`zontan doc std.net`) |

`read_chunks` follows the rules of `read_lines` (`zontan doc std.fs`): the file opens and its first block is read
before the call returns, a later read error aborts the loop, and the file closes when the stream is no longer used.
Each chunk holds 1 to 65,536 bytes; where a chunk ends means nothing. `Bytes` builds and runs on
wasm; a program that uses `Chunks` is a build error there.

## Cost

`Bytes` costs one byte per byte; `b = b.push(x)`, `b = b + more` and `b[i] = x` change `b` in place when no other
copy shares it, like `List` and `Str`, and
`to_bytes(s)` / `to_text(b)` copy nothing. `slice` copies the bytes it returns, so to walk a large `Bytes` keep an
index and read `b[i]` instead of slicing the rest off in a loop. `for chunk in read_chunks(path)?` holds one 64 KiB
buffer; `read_bytes` holds the whole file once.

## Example

```
module checksum

import std.io (print, print_bytes)
import std.fs (read_chunks, FsError)

fn adler32(data: Bytes, state: List[Int]) -> List[Int] {
    let mut a = state[0]
    let mut b = state[1]
    for x in data {
        a = (a + x) % 65521
        b = (b + a) % 65521
    }
    [a, b]
}

fn file_sum(path: Str) -> Result[Int, FsError] uses fs {
    let mut state = [1, 0]
    for chunk in read_chunks(path)? {
        state = adler32(chunk, state)
    }
    Ok(state[1] * 65536 + state[0])
}

fn header(width: Int) -> Bytes {
    let mut out = b"P5\n"
    out = out + to_bytes("${width} 1\n255\n")
    for x in range(0, width) {
        out = out.push(x % 256)
    }
    out
}

fn framed(payload: Bytes) -> Bytes {
    let mut out = be32(payload.len()) + payload + b"\x00"
    let mut sum = 0
    for x in payload {
        sum = band(sum + x, 255)
    }
    out[out.len() - 1] = sum
    out
}

fn main() -> Result[Unit, Str] uses io, fs {
    print_bytes(header(4))
    print(to_str(file_sum("checksum.zt").map_err(fn(e) { to_str(e) })?))
    Ok(())
}

test "adler32 of Wikipedia" {
    let state = adler32(to_bytes("Wikipedia"), [1, 0])
    assert state[1] * 65536 + state[0] == 300286872
    assert header(2) == b"P5\n2 1\n255\n\x00\x01"
    assert to_text(b"\xc3\xa9") == Some("é")
    assert to_text(b"\xff") == None
    let message = framed(b"hi")
    assert message == b"\x00\x00\x00\x02hi\xd1"
    assert be32(message, 0) == 2
    assert le16(513) == b"\x01\x02"
}
```
