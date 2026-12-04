# Bytes, bit operations and streaming I/O

Agents write programs that read big inputs, speak binary protocols, hash and pack data, and (soon) talk TLS. Three
gaps block that today:

- **No streaming file input.** `read_line` streams standard input in constant memory (12 MB at 2 GB of input, same as
  Rust and Go), but a file can only be read whole: `read_file` of 2 GB peaks at 3.8 GB (the buffer grows by doubling and
  is then copied into the result), and it is the call an agent writes first (`bench/perf/wordcount/wordcount_file.zt`).
- **No byte type.** Binary data is `List[Int]` (8 bytes per byte: `read_bytes` of 2 GB would need 16 GB), `read(conn)`
  rejects bytes that are not UTF-8, and TLS, crypto, compression and file formats all need bytes.
- **Thin bit operations.** `band`, `bor`, `bxor`, `shl`, `shr` exist, but no hex literals, no logical shift, no
  wrapping arithmetic and no bit counts, and `shl` aborts when a bit falls off the top, which every hash and mask
  needs.

This document settles all three, plus the shared rule they need (overloads across standard modules), and stages the
work. Nothing here needs lifetimes, ownership annotations, a close that leaks when forgotten or async colouring. One
restriction is new: a stream stays in the function that opened it (§1), checked by the compiler with a message that
says what to write instead.

## Decisions at a glance

| Question | Decision |
|---|---|
| Line-by-line file input | `for line in read_lines(path)? { }`: a stream read by a `for` loop, closed when no longer used |
| Standard input | `for line in read_lines() { }`, `read_all()`; `read_line()` stays and shares the same buffer |
| Invalid UTF-8 | an error where the text arrives in a `Result` (`read_file`, `read(conn)`); U+FFFD where it does not (stream lines, `read_line()`, `read_all()`) |
| Where streams may go | anywhere in the function that opened them; never into a signature, a struct field, an enum payload, a user function's argument or a lambda's captures |
| Byte type | `Bytes`: a value like `Str` (same object layout, ≤ 7 bytes inline), COW updates, no separate builder |
| Byte literal | `b"GET / HTTP/1.1\r\n"`, `b"\x89PNG"`; printed the same way |
| Str ↔ Bytes | `to_bytes(s)` and `to_text(b) -> Option[Str]`, both without copying |
| Bit operators | still functions, no operators; add `bnot`, `ushr`, `wrapping_add/sub/mul`, `count_ones`, `leading_zeros`, `trailing_zeros` |
| `shl` | drops the bits shifted out (was: abort); a shift amount outside `0..=63` still aborts |
| Int literals | add `0xFF`, `0b1010` (64-bit patterns: `0xFFFF_FFFF_FFFF_FFFF` is `-1`) |
| Fixed-width integers in bytes | `be32(data, at) -> Int` reads, `be32(n) -> Bytes` writes; `be16`, `be64`, `le16`, `le32`, `le64` alike |
| Writing files piece by piece | `create(path)`, `write(file, text)`, `write_bytes(file, data)`, `close(file)`; `append_file(path, text)` |
| Same verb, several sources | overloads by first argument extend from the prelude to all standard modules (`read_bytes(path)`, `read_bytes(conn)`) |
| Effects | unchanged: `fs`, `io`, `net` |
| wasm | frozen: every new type and function is a build error there, like `std.net` |
| Order | 1 line streams, 2 `Bytes`, 3 bit operations and binary integers, 4 file writers |

## 1. Streaming input

### Surface

```
import std.fs (read_lines)        // file
import std.io (read_lines)        // standard input

pub fn read_lines(path: Str) -> Result[Lines, FsError] uses fs     // std.fs
pub fn read_lines() -> Lines uses io                                // std.io
pub fn read_all() -> Str uses io                                    // std.io: the rest of standard input
pub fn read_line() -> Option[Str] uses io                           // std.io: unchanged signature
```

`Lines` is a built-in type: a stream of `Str` lines that a `for` loop reads.

```
for line in read_lines(path)? {
    ...
}
```

Stage 2 adds `read_chunks(path) -> Result[Chunks, FsError]` and `read_chunks() -> Chunks` (stream of `Bytes`).

### Semantics

- **Lines.** A line ends at `\n`; a `\r` right before it is dropped, and so is a `\r` that ends the input (as
  `read_line` does today). The last line need not end with `\n`. Empty input has no lines; `"a\n"` has one line,
  `"a\n\n"` has `a` and `""`. This differs from `read_file(p)?.split("\n")`, which yields a trailing `""`. A line may be
  any length: there is no buffer limit to raise (Go's `bufio.Scanner` stops at 64 KiB unless told otherwise).
- **Invalid UTF-8.** Text that arrives inside a `Result` reports invalid UTF-8 through it: `read_file` as `Other`,
  `read` and `read_all` on a `Conn` as `NetOther` (unchanged). Text that arrives without one is decoded lossily: each
  maximal invalid sequence becomes U+FFFD (Unicode's "substitution of maximal subparts", as in Rust's
  `from_utf8_lossy` and every WHATWG decoder). That covers each line of a stream (the `Result` of `read_lines(path)`
  is about opening the file, before any line is read), `read_line()` and `read_all()` on standard input. The rule an
  agent learns: *if the text comes in a `Result`, bad bytes are its error; otherwise they become U+FFFD*. Binary input
  is read as `Bytes` (stage 2).
- **Errors.** `read_lines(path)` opens the file and reads its first block before it returns, so every failure an
  agent can act on is an `FsError` value from that call: `NotFound`, `PermissionDenied`, a directory or a path with a
  NUL byte (`Other`, as `read_file` reports them). A read that fails after that (an I/O fault in the middle of a file)
  aborts with `<path>: <reason>` at the loop: it is as unrecoverable as running out of memory, and ending the loop
  quietly would hand the program a silently truncated file. On standard input a read error ends the input, as
  `read_line` does today.
- **A stream is a position in its input.** A second loop over the same stream (or over a copy of it) continues where
  the previous one stopped; a stream at its end yields nothing. So a header is read with one loop that `break`s, and
  the body with a second loop. `read_line()`, `read_lines()` and `read_all()` share one standard input buffer, so they
  can be mixed: read a count with `read_line()`, then loop over the rest.
- **Closing.** The file is closed when the stream is no longer used: after the last loop over it, or when the function
  returns, `break`s out or leaves through `?`. Standard input is never closed. A loop that opens 100,000 files one
  after another never runs out of descriptors. There is no `close` to forget.
- **The stream rule.** A stream stays in the function that opened it. The checker rejects a stream type (`Lines`,
  `Chunks`, alone or inside another type) in a function's declared parameter or result types, in a struct field or
  enum payload, in an argument to a user function (which catches generic ones: `id(lines)`) and in what a lambda
  captures. Inside the function it is an ordinary value: it can be bound with `let`, put in an `Option`, matched,
  given to prelude functions (`Some(lines)`, `unwrap_or`). The diagnostic says what to write instead: pass the path
  and call `read_lines` in the callee or in the task, or pass each line.
- **Effects** stay where they are: `read_lines(path)` needs `fs`, `read_lines()` and `read_all()` need `io`, and the
  loop needs nothing more. The stream rule is what makes that sound: a stream never reaches a function that did not
  pay for opening it.
- A stream has no text form and no equality: `==`, `to_str` and interpolation reject it like a function.
- **Tasks.** A task cannot capture a stream (`spawn` takes a lambda): a forked copy would repeat the lines already
  buffered and then split the rest of the file with its parent. A task opens its own stream from a path. Standard
  input keeps its rule from docs/concurrency.md: read it before spawning.

### Cost model

`for line in read_lines(path)?` holds one buffer (64 KiB) plus the current line, whatever the file size. A line of
at most 7 bytes costs no allocation (inline string). `read_file` holds the whole file once: after stage 1 it sizes its
buffer from the file length (`lseek` to the end) and reads into it without the final copy, so 2 GB costs about 2 GB,
not 3.8 GB. `read_bytes` shares that code but keeps building a `List[Int]` (8 bytes per byte) until it returns
`Bytes` in stage 2.

Targets for stage 1, measured with `bench/perf/inside.py` like the other resource scenarios: `wordcount_file` written
with `read_lines` peaks within 1 MB of the stdin version (12 MB at 2 GB) and runs no slower than it (7.5 s at 2 GB;
Rust 10.2 s, Go 12.4 s); the stdin `read_line` loop gets no slower from the lossy decoding (ASCII words take an
8-byte fast path); `read_file` of 2 GB peaks at ≤ 2.1 GB.

### Approaches considered

1. **A `for` loop over a stream (chosen).** One line for the common case, the shape agents already know from Python
   (`for line in open(p)`) and Rust (`for line in reader.lines()`), constant memory, closed by reference counting on
   every exit path. Costs: a new built-in type, one checker rule, and the lossy-decoding choice below.
2. **File handles with explicit reads** (`let f = open(p)?; while ... read_line(f) ...`). General, but every loop
   becomes a `while` with a `match` on `Result[Option[Str], FsError]`: today's stdin loop already takes five lines
   and an `unwrap_or` (§6), and Go's Scanner takes five plus a buffer trap. Kept for writing (§4), where the
   calls are explicit anyway.
3. **Callbacks** (`each_line(path, fn(line) { ... })`). A lambda cannot change the enclosing function's variables, so
   every accumulation becomes a `fold` with a state struct. Rejected.
4. **Fusing `read_file(p)?.split("\n")` into a stream in the optimizer.** No new surface, but the errors move: an
   invalid byte near the end of the file would surface after the body already printed output. Semantics would depend
   on the optimizer. Rejected.

Error semantics inside a stream:

1. **Lossy (chosen).** The loop variable is a `Str` and the loop cannot fail after the open, so the signature tells
   the whole story and the loop stays one line. Matches Go (bytes pass through string handling) and Node; differs from
   `read_file`, which is fine because the two promise different things.
2. **Each item a `Result`** (`for line in read_lines(p)? { let line = line? ... }`, Rust). Strict and uniform, but
   every loop gains a line, and in `main` (error type `Str`) both the open and each item need
   `.map_err(fn(e) { "${e}" })`.
3. **Abort on invalid UTF-8.** Short, but SPEC §6 keeps aborts for bugs, and bad bytes in a log are data, not a bug.
4. **Stop the loop and report at the end** (Go's `scanner.Err()`). Silent truncation when the check is forgotten.

Where a stream may go:

1. **Never out of the function that opened it (chosen).** One sentence, checked on declared types, call arguments
   and lambda captures; it keeps the effect system sound without new effect rules, and keeps forked tasks away from a
   shared buffer.
2. **Only as the head of a `for`.** Simpler to check, but rejects `let rows = read_lines(p)?` followed by a loop, which
   agents write, and makes "header, then body" impossible.
3. **First-class everywhere.** Then iterating a stream received as a parameter would read a file inside a pure
   function; making the loop require the source's effect would need the effect in the type (`Lines` from a file vs
   from stdin).

## 2. Bytes

### Surface

`Bytes` joins the built-in types (§3): an immutable sequence of bytes `0..=255` with value semantics.

```
let magic = b"\x89PNG\r\n\x1a\n"
let request = b"GET / HTTP/1.1\r\nHost: example.com\r\n\r\n"
```

Prelude (pure), extending existing names where the meaning is the same:

| Function | Meaning |
|---|---|
| `len(b)` | number of bytes |
| `b[i]`, `get(b, i) -> Option[Int]` | the byte at `i` as an `Int` in `0..=255`; `b[i]` aborts out of bounds |
| `b + c` | concatenation |
| `push(b, x) -> Bytes` | append one byte; aborts unless `0 <= x <= 255` |
| `slice(b, start, end) -> Bytes` | bytes `start..end` (copied); aborts unless `0 <= start <= end <= len(b)` |
| `starts_with`, `ends_with`, `contains` | on `Bytes` parts |
| `split(b, sep) -> List[Bytes]` | as for `Str`; an empty separator aborts |
| `to_bytes(s: Str) -> Bytes` | the UTF-8 bytes of `s` |
| `to_bytes(xs: List[Int]) -> Bytes` | aborts on an item outside `0..=255` |
| `to_text(b) -> Option[Str]` | `None` unless `b` is valid UTF-8 |
| `for x in b` | visits each byte as an `Int` |

`const MAGIC: Bytes = b"\x89PNG"` and `Bytes` literal patterns in `match` (`b"GET" => ...`, not exhaustive, like
`Str` literals) work as they do for `Str`. Stage 3 adds `b[i] = x` and the binary integer functions (§3).

Standard modules:

```
std.fs:  read_bytes(path) -> Result[Bytes, FsError] uses fs                 // was List[Int]
         write_bytes(path, data: Bytes) -> Result[Unit, FsError] uses fs    // was List[Int]
         read_chunks(path) -> Result[Chunks, FsError] uses fs
std.io:  read_chunks() -> Chunks uses io
         print_bytes(data: Bytes) -> Unit uses io                            // raw bytes to stdout, no newline
std.net: read_bytes(conn) -> Result[Bytes, NetError] uses net               // some bytes; empty once the peer closed
         write_bytes(conn, data: Bytes) -> Result[Unit, NetError] uses net
```

`Chunks` is a stream of `Bytes` under the same rules as `Lines`. Each chunk holds 1 to 65,536 bytes and its
boundaries mean nothing (a pipe delivers what it has).

### Semantics

- **Value semantics, updates in place when unique.** `b = b.push(x)`, `b = b + more` and (stage 3) `b[i] = x` copy
  nothing when `b` is the only reference, exactly like `List` and `Str` (§12). There is no separate builder type: a
  `Bytes` that is being built is just a `Bytes` with spare capacity.
- **Literal.** `b"..."` takes the escapes `\n \t \r \0 \\ \" \xNN` (exactly two hex digits; `\$` is accepted and is
  `$`). Other characters stand for their UTF-8 bytes, so `b"é"` is `b"\xc3\xa9"`. There is no interpolation: `$` and
  `${` are plain bytes. Like `Str` literals it cannot span lines.
- **Printing.** `to_str`, interpolation, `assert` reports and test JSON show a `Bytes` as the literal that produces it:
  printable ASCII except `"` and `\` as itself, `\n \t \r \0 \" \\`, every other byte as `\x` and two lowercase hex
  digits. `to_str(to_bytes("é"))` is `b"\xc3\xa9"`.
- **Comparison.** `==` compares bytes; `<`, `<=`, `>`, `>=`, `sort`, `min` and `max` order by bytes (shorter prefix
  first), as for `Str`. `Bytes` can be a `Map` key (§3: `K` is `Int`, `Str` or `Bytes`); maps iterate in byte order.
- **Conversions copy nothing.** `to_bytes(s)` and `to_text(b)` return the same object under the other type (`to_text`
  scans it first). Later changes to either value copy as usual.
- **No mixing.** `Bytes + Str` and `Bytes == Str` are type errors whose message names `to_bytes` / `to_text`. `Str`
  keeps `byte_len`, `byte_at` and `byte_slice` for byte-level work on text.
- A task result (`std.task`) may contain `Bytes`.

### Layout

`Bytes` uses the `Str` object layout on every target: header word (reference count, size class in the top byte),
length at +8, bytes from +16; on arm64 and x86-64 a value of at most 7 bytes lives inline in the pointer word (bit 63
tag). Concatenation, equality, ordering, hashing, slicing, writing and the allocator's size classes are the existing
`Str` routines; a new type in the checker and IR keeps the places where the two differ apart:

| Differs | `Str` | `Bytes` |
|---|---|---|
| `len` | characters (scan) | bytes (O(1)) |
| `to_str` / show | the text | `b"..."` literal form |
| indexing, `for`, `push`, item assignment | not allowed | bytes as `Int` |
| `chars`, `trim`, `lower`, ... | yes | no |
| invariant | valid UTF-8 | none |

The runtime already treats `Str` as a byte buffer internally (`new_str`, `sys_read` into a `Str`,
`raw_byte_slice`); those calls become plain `Bytes` code in `lib/runtime.zt` over time.

### Approaches considered

1. **`Bytes` sharing `Str`'s layout (chosen).** Smallest runtime change (most routines exist and are tuned:
   inline small strings, SWAR equality, prefix-keyed sort, hashing), 1 byte per byte, zero-copy conversions, works on
   wasm with the routines it already has.
2. **`List[Int]` with compiler-recognized byte lists.** No new type, but 8 bytes per element unless the optimizer proves
   every value fits, and every list operation would need a byte-packed variant. The type would not tell the reader that
   the data are bytes.
3. **`Str` that may hold invalid UTF-8** (Go's model). One type fewer, but every character operation would need a
   defined result for broken text, and the guarantee agents rely on (`chars`, `len`, `slice` are well defined) would go.
4. **Immutable `Bytes` plus a `BytesBuilder`.** Two types and a conversion where value semantics with COW already
   gives linear building (the same argument that keeps `List` single).

Views (slices that share the parent) were considered and left out: they need an offset and a base pointer in every
value or a second representation, and the agent pattern that would need them (`rest = rest.slice(n, rest.len())` in a
loop) has a linear alternative (keep an index and read at it, §14's Cursor pattern). `slice` copies, and §12 says so.

## 3. Bit operations and binary integers

### Surface

Prelude, on `Int` as a 64-bit two's complement pattern:

| Function | Meaning |
|---|---|
| `band`, `bor`, `bxor` | unchanged |
| `bnot(x)` | flips every bit |
| `shl(x, n)` | shifts left, **dropping the bits shifted out** (`shl(1, 63)` is the most negative `Int`) |
| `shr(x, n)` | arithmetic shift right (copies the sign bit), unchanged |
| `ushr(x, n)` | logical shift right (fills with zeros) |
| `wrapping_add`, `wrapping_sub`, `wrapping_mul` | arithmetic modulo 2^64, never aborts |
| `count_ones(x)` | number of set bits (`count_ones(-1)` is 64) |
| `leading_zeros(x)`, `trailing_zeros(x)` | zero bits above the highest / below the lowest set bit; 64 for `0` |

A shift amount outside `0..=63` aborts, for all three shifts.

Literals: `0x` followed by hex digits (either case) and `0b` followed by binary digits, `_` between digits allowed.
They denote 64-bit patterns: up to 16 hex or 64 binary digits, and a pattern with the top bit set is a negative `Int`
(`0xFFFF_FFFF_FFFF_FFFF == -1`, `0x8000_0000_0000_0000` is the most negative `Int`). Decimal literals keep their range
check. `to_str` prints decimal.

Binary integers in `Bytes` (prelude, two versions each, the first argument picks):

| Function | Meaning |
|---|---|
| `be16(b, at)`, `be32(b, at)`, `be64(b, at)` | big-endian integer stored at `at`; 16 and 32 give `0..2^n-1`, 64 the bit pattern |
| `le16(b, at)`, `le32(b, at)`, `le64(b, at)` | little-endian alike |
| `be16(n)`, `be32(n)`, `be64(n)`, `le16(n)`, ... | `n` as 2, 4 or 8 bytes |

A read aborts unless `0 <= at` and `at + width <= len(b)`. A write aborts unless `n` fits the width as a signed or an
unsigned number (`-32768 <= n <= 65535` for 16 bits); 64 bits take any `Int`.

Item assignment `b[i] = x` on a `Bytes` (aborts out of bounds or unless `0 <= x <= 255`) arrives in this stage too:
in-place algorithms (checksums over a buffer, crypto state) need it, and it uses the same uniqueness check as
`xs[i] = e` on a `List`.

### Semantics notes

- `wrapping_*` and the bit counts never abort, and `shl` aborts only on a shift amount outside `0..=63`; `+`, `-`,
  `*` keep aborting on overflow (§6). The overflow rule is for arithmetic; bit manipulation is the place where agents
  expect bits to fall off, in every language they know.
- `shl` changes meaning: programs that relied on the abort (only `tests/native/abort_shift.zt` and one expected
  failure in `tests/test/runtime.zt`) are updated.
- Parser messages for `&`, `|`, `^`, `~`, `<<`, `>>` point to the functions: "Zontan has no bitwise operators: write
  `band(a, b)`" (and `&&` / `||` for logic, as today). `suggest.zt` aliases: `popcount`, `popcnt`, `bit_count` →
  `count_ones`; `clz` → `leading_zeros`; `ctz` → `trailing_zeros`; `lshr`, `urshift` → `ushr`; `wrapping_shl` → `shl`;
  `decode`, `from_utf8` → `to_text`; `encode`, `as_bytes` → `to_bytes`.

### Approaches considered

1. **Functions (chosen, unchanged).** The 015-assembler ablation (`bench/README.md`) gave Small the five function names
   in the spec: all 8 solutions used `band`/`bor`/`bxor` in place of `% 2` loops, passed as often as without them
   and thought no longer (shifts by one stayed `* 2` and `/ 2`). Functions keep the grammar and precedence table as
   they are and cost a few tokens per use; agents rarely write dense bit code (crypto lives in the std library).
2. **Operators `& | ^ ~ << >>`.** Shorter, the reflex of C-family writers, but C, Go and Rust disagree on their
   precedence relative to `+` and `==`, so either Zontan picks one table and some agents misread it, or it demands
   parentheses (a rule to plan around). Not worth it for the code agents write.
3. **Unsigned or fixed-width integer types (`U32`, `U64`).** What crypto code wants, at the price of conversions
   everywhere and a second integer story. `Int` plus wrapping functions and masks (`band(a + b, 0xFFFF_FFFF)`) cover
   32-bit algorithms; 64-bit ones use `wrapping_*`.
4. **Rotations, 32-bit lanes, `mul_hi`.** Left out of the prelude: `bor(shl(x, n), ushr(x, 64 - n))` rotates now that
   `shl` drops bits, and the code that needs them at speed (ChaCha20, SHA-2, X25519) lives in a future std module, which
   can import fast `std.native` intrinsics that user code cannot. Decide them with the crypto design.
5. **Keep the `shl` abort and add `wrapping_shl`.** Two left shifts, and the checked one protects only "multiply by
   shifting", which agents write as `*`.

## 4. Writing files piece by piece

```
std.fs:
pub fn create(path: Str) -> Result[File, FsError] uses fs                   // create or truncate
pub fn write(file: File, text: Str) -> Result[Unit, FsError] uses fs
pub fn write_bytes(file: File, data: Bytes) -> Result[Unit, FsError] uses fs
pub fn close(file: File) -> Result[Unit, FsError] uses fs
pub fn append_file(path: Str, text: Str) -> Result[Unit, FsError] uses fs  // open, append, close
```

- `File` is a built-in type naming an open file. Unlike a stream it is an ordinary value: functions that receive one
  declare `fs` because every operation on it is a call that needs `fs`. A struct may hold one (a log sink). Copies name
  the same open file and share its buffer, as two copies of a `Conn` share a socket today.
- Writes go through a 64 KiB buffer. A failed flush is reported by the `write` that triggered it or by `close`.
- `close` flushes, closes and reports the result; later writes are `Other("<path>: file is closed")`. `close` returns
  a `Result`, so an expression statement `close(f)` is rejected (§5) and the agent writes `close(f)?`.
- A `File` that is dropped without `close` (last copy gone, or the program ends) is flushed and closed then; if that
  flush fails the program aborts naming the path and pointing to `close`. Data is never lost silently, and the program
  that wants the error as a value calls `close`.
- Open files are listed in a runtime table, like `task_slots` (docs/concurrency.md). Every process flushes its listed
  files on every way out (`main` returning, `exit`, abort), because `exit_drops` removes the drops at the end of
  `main`. `spawn` and `serve` flush them before starting a task, as they flush stdout, so a task starts with empty buffers. A
  task that writes to a captured `File` writes to the same open file and flushes when it ends: concurrent writers
  interleave in whole buffers, as stdout does.
- `append_file` is the one-call form for logs: no handle, an error value per call, no buffering across calls.

Approaches: implicit close only (Rust's `BufWriter` drops errors) hides `ENOSPC`; explicit close only (Go) leaks the
descriptor and the buffer when forgotten; unbuffered writes (one system call per `write`) make line-by-line output 10x
slower, which would push agents to batch by hand. Buffered writes with an optional, checked `close` and a loud
implicit close avoid all three.

Reading through a `File` (`open(path)`, `read_lines(file)`) is left out until a task needs two inputs read in
lockstep; `read_lines(path)` covers single inputs.

## 5. Overloads across standard modules

The prelude already gives some names several versions (`len`, `get`, `contains`, ...), picked by the type of the first
argument. That rule now covers the standard modules, and a call without arguments picks the version without
parameters:

- `read_lines(path)` (std.fs) and `read_lines()` (std.io); `read_chunks` alike.
- `read_bytes(path)` and `write_bytes(path, data)` (std.fs), `read_bytes(conn)` and `write_bytes(conn, data)`
  (std.net), `write_bytes(file, data)` (std.fs, stage 4).
- `read_all(conn)` (std.net) and `read_all()` (std.io).
- `write(conn, text)` / `write(file, text)`, `close(conn)` / `close(file)` (stage 4).

Importing the same name from two standard modules imports both versions; each version keeps its own effect. User
functions still cannot overload anything. A call that finds no version for its argument says which modules have one
("`read_lines()` without a path reads standard input: import `read_lines` from `std.io`").

Without this rule, two standard modules could not export the same verb (there are no import aliases, §1), and the
reader/writer vocabulary would split into `read_conn_bytes`, `read_input_lines` and similar names to memorize.

## 6. What an agent writes

Word count over a file (`bench/perf/wordcount/wordcount_file.zt`), the loop head before and after:

```
let text = read_file(path).map_err(fn(error) { "${error}" })?      // 3.8 GB at 2 GB of input
for line in text.split("\n") {

for line in read_lines(path).map_err(fn(error) { "${error}" })? {  // 12 MB
```

Standard input (`bench/perf/wordcount/wordcount.zt`, before and after):

```
while true {
    let line = read_line()
    if is_none(line) {
        break
    }
    for word in line.unwrap_or("").split(" ") {

for line in read_lines() {
    for word in line.split(" ") {
```

Go needs `bufio.NewScanner(os.Stdin)`, `scanner.Buffer(...)` for lines over 64 KiB and a `scanner.Err()` check.

A PNG's size:

```
let data = read_bytes(path).map_err(fn(error) { "${error}" })?
if !data.starts_with(b"\x89PNG\r\n\x1a\n") || data.len() < 24 {
    return Err("${path}: not a PNG")
}
print("${be32(data, 16)}x${be32(data, 20)}")
```

FNV-1a of a large file in constant memory:

```
let mut hash = 0xcbf2_9ce4_8422_2325
for chunk in read_chunks(path).map_err(fn(error) { "${error}" })? {
    for byte in chunk {
        hash = wrapping_mul(bxor(hash, byte), 0x100_0000_01b3)
    }
}
```

A length-prefixed message:

```
write_bytes(conn, be32(payload.len()) + payload)?
let header = read_bytes(conn)?
```

Transforming a big file (stage 4):

```
let out = create(target)?
for line in read_lines(source)? {
    write(out, convert(line) + "\n")?
}
close(out)?
```

## 7. Implementation notes

Shared by all stages:

- **Checker.** `declare.zt` `define` merges function symbols whose origin is built in (prelude or a standard module),
  in a standard module and on import, instead of reporting a duplicate; user symbols never merge. `exports_of` keeps
  every version of a name in a standard module (today a second `fn` of the same name overwrites the first: stage 4
  puts two `write_bytes` in std.fs). `body.zt` `call_named`, which reports E0221 for an overload set called without
  arguments, picks the zero-parameter version instead. New built-in types go next to `List`/`Map` in `types.zt`
  (reserved names), with their constraints: `Bytes` is ordered, comparable, a key type and addable; `Lines`/`Chunks`
  are none of these.
- **Dispatch.** Std builtins reach codegen as `OBuiltin { name }` and are mapped by name (`net_runtime`, and
  `fs_env_routine` in `ir.zt`, keyed by name only). Overloaded std names are mapped by name plus argument count or
  first argument type, the way `runtime_routine` already tests `first == TyStr`.
- **wasm stays frozen.** Every new type and function (`Lines`, `Chunks`, `Bytes`, `File` and whatever makes or takes
  them) is a build error on wasm, reported the way `wasm_codegen.zt` reports `std.net` names today. Nothing runs
  programs built with `--target wasm`, so support there would be untested code. The
  compiler uses none of them; the later step that moves the compiler's byte buffers to `Bytes` must add wasm support
  with a run test, because the wasm seed compiles the compiler. `read_line` on wasm stays as it is.
- **x86-64 and macOS** come from the arm64 code as usual; new system calls (`lseek`: Linux arm64 62, x86-64 8,
  libSystem `lseek`) join the translator table and the Darwin shim list. `lib/runtime.zt` is shared with the wasm
  seed, so the new `sys_lseek` intrinsic needs a wasm answer: an error (`-29`, ESPIPE), which sends `read_raw` down
  its growth path there; `lib/host.mjs` does not change.

Streams (stage 1):

- A stream is a runtime object (header, fd, buffer, start, end, flags: standard input / end reached, path for
  messages), allocated by `read_lines`, read by a `next_line` builtin that returns `Option[Str]`, and released through
  a drop routine that closes the descriptor (never fd 0) and frees the buffer. Because it is reference counted, the
  existing RC pass places the close on every exit path (`break`, `return`, `?`); `exit_drops` skips drops at the end
  of `main`, where the process exit closes the descriptor. Copies share the object and its position, so its fields
  are read and written through intrinsics, never as a Zontan struct (copy-on-write would split the position).
- Standard input is one static stream object (static header, like static strings and `task_slots`, so reference
  counting never frees it) whose buffer replaces `in_buf`/`in_state` in `rt.zt`. `read_line()`, `read_lines()` and
  `read_all()` all use it; `read_lines()` returns it.
- `lower.zt` `for_loop` gets a third shape beside index loops: call `next_line`, branch on `Some`/`None`.
- One line splitter serves standard input and files: `next_line` is Zontan code in `lib/runtime.zt`, with two asm
  intrinsics for the hot scans (find a byte, 8 bytes per step; check that a range is ASCII) and the U+FFFD
  replacement in plain Zontan for the rare invalid input. Lines longer than the buffer are accumulated. Move more into
  asm only if a profile shows the stage 1 time target missed. `read_line()` becomes `next_line` on the standard-input
  stream, which also fixes today's gap: it builds a `Str` without checking UTF-8.
- `read_all()` drains the shared buffer and reads to the end.
- `read_raw` (behind `read_file` and `read_bytes`) asks the size with `sys_lseek` (to the end, then back to 0),
  allocates size + 1 bytes when the answer is positive, reads to the end of the file, grows only if the file grew or
  the answer was not positive (pipes, `/proc`), and returns the buffer with its length set instead of copying it.
  `valid_utf8` gets the same 8-byte ASCII fast path.

`Bytes` (stage 2):

- `TyBytes` beside `TyStr`. A helper (`text_layout(ty)`: `Str` or `Bytes`) replaces `== TyStr` where layout, RC, drop,
  equality, hashing, ordering, sort keys, map keys and closure captures are concerned (about 120 sites in 16 files:
  `closures.zt`, `legalize.zt`, `tasks.zt`, `codegen.zt`, `wasm_codegen.zt`, `maps.zt`, `rc.zt`, `sort_keys.zt`, ...);
  `chars`, `joined.zt` and `char_views.zt` stay `Str`-only.
- Lexer: `b"` after no other name character starts a byte literal. The compiler cannot hold invalid UTF-8 in a `Str`
  (its constants are `OStr(Str)`, and `codegen.zt` `str_const` takes a `Str`), so a byte literal becomes a new IR
  constant `OBytes(List[Int])`, emitted in the `static_str` layout (inline when at most 7 bytes).
- `const` of type `Bytes` and `Bytes` literal patterns follow the `Str` paths (a literal pattern is an equality test).
- Show (`OShow`, `legalize.zt`): a runtime `bytes_text` routine renders the literal form.
- Task results encode `Bytes` like `Str` with a length prefix (`tasks.zt`).

Bit operations (stage 3):

- Single instructions where the targets have them: arm64 `lsl/lsr/asr` (register forms, after the range check),
  `mvn`, `clz`, `rbit`+`clz`; x86-64 through the translator (`popcnt`, `lzcnt`, `tzcnt`); wasm `i64.popcnt`,
  `i64.clz`, `i64.ctz`, `i64.shr_u`. `count_ones` on arm64 without a scalar popcount uses NEON `cnt` or SWAR, decided
  by measurement. `be32(b, at)` is one unaligned load and a byte reverse.
- The lexer turns `0x...` / `0b...` into the same `Int` token as decimals.

## 8. Stages

Each stage is its own branch from `main` in a worktree, verified (`tools/verify.sh`, x86-64 only through `zt-x64-golden`, one
heavy suite at a time under `nice -n 10`) and merged before the next. None of them needs new bootstrap seeds: the
seeds are refreshed only when `compiler/*.zt` starts using a new feature (bootstrap/README.md), and no stage does.
Using hex literals or `Bytes` inside the compiler (`sha256.zt`, `elf.zt`, the byte emitters) is a later, optional step
with its own seed refresh.

### Stage 1: line streams (unblocks streaming files)

Scope: overloads across standard modules; `Lines`; `read_lines(path)`, `read_lines()`, `read_all()`; lossy
`read_line`; the sized buffer in `read_raw` (`read_file` meets its 2 GB target now, `read_bytes` in stage 2); the
stream rule; build errors for the new names on wasm. SPEC: §3 (types table), §5 (`for` over a
stream), §9 (overload rule, std.io/std.fs rows, stream semantics), §12 (streams cost one buffer). Bench:
`wordcount_file.zt` switches to `read_lines`, numbers recorded against the targets above.

Tests: `tests/native` fixtures for files (CRLF, missing final newline, empty file, empty lines, a line over 64 KiB,
invalid UTF-8 becoming U+FFFD, a directory, a missing file, a second loop continuing after `break`, 5,000 opens in a
loop with early `break` to prove descriptors are closed) and for standard input (the golden harness already feeds
`a\r\nb\n\n` + a 70,000-byte line + `last\r`: mix `read_line`, `read_lines()` and `read_all()`); `tests/errors` for
the stream rule (parameter, return, field, payload, argument to a user function, lambda capture, `spawn`) and for
`for` over a `Result[Lines, _]` (fix: add `?`); a
`tests/modules` case importing `read_lines` from both modules. Fuzzer: unchanged (streams do I/O). Golden counts
grow; nothing existing changes except `read_line` on invalid input, which no fixture feeds.

### Stage 2: `Bytes`

Done 2026-11-20 on branch `bytes2`: all verifies green (Linux, Mac, x64 golden); `read_bytes` of 2 GB peaks at 1907 MB in 0.41 s. Known gap: a missing key in a `Map[Bytes, _]` aborts with the key shown as `"..."` because `maps.zt missing_key_message` runs after `erase_bytes`.

Scope: the type, literal, printing, prelude functions, `for` over `Bytes`, map keys and ordering, conversions;
`read_bytes`/`write_bytes` on paths switch to `Bytes` (tests `fs_env`, `stage_a_files`, `abort_write_bytes` follow);
`std.net` `read_bytes`/`write_bytes`; `Chunks`, `read_chunks(path)`, `read_chunks()`; `print_bytes`; `const` and
`match` patterns of type `Bytes`; build errors on wasm. SPEC §2 (literal), §3, §5 (patterns), §9, §12. Bench:
`read_bytes` of 2 GB peaks at ≤ 2.1 GB.

Bootstrap: `compiler/zontan.zt` writes the `.wasm` module with `write_bytes(out, binary)` on a `List[Int]`. The seed
compiles `compiler/` against its own embedded std, stage 1 against the new one, so the call must type-check under
both: it switches to `write_executable` (internal, still `List[Int]`; the only difference is mode 0755 on the
`.wasm` file). Moving the compiler's byte buffers to `Bytes` is the later, seed-refreshing step.

Tests: `tests/native/bytes_*.zt` (inline boundary at 7/8 bytes, COW after copy, printing every escape, map keys,
sort, a `const` and literal patterns, conversions both ways, `to_text` of invalid input, chunks of a 200 KB file,
binary socket echo in `tests/net`);
`tests/test` pure cases; error fixtures for mixing with `Str`. Fuzzer: add `Bytes` expressions to `tools/fuzz.zt`
(pure, deterministic: optimized against `--no-opt` and the x86-64 oracle). wasm-hosted golden must stay green.

### Stage 3: bit operations and binary integers

Done 2026-11-20 on branch `bytes3`: all verifies green (Linux golden 277 + `--no-opt` + fuzz 1..5 x 200, Mac golden
277 + wasm-hosted 250, x86-64 golden 448 + fuzz seed 1 x 100). `count_ones` is SWAR on arm64 (no NEON), and
`trailing_zeros` is `64 - clz(bnot(x) & (x - 1))`; wasm uses `i64.popcnt/clz/ctz`. `b[i] = x` writes in place when
the `Bytes` is a unique heap object and otherwise copies once through `bytes_unshared`. Known gap: `be*`/`le*` are two
runtime calls (bounds check, then the value), about 3.5 ns per `be32` read against 2x faster hand-written byte
composition; the single unaligned load plus byte reverse is still to do.

Scope: hex and binary literals, the `shl` change, `bnot`, `ushr`, `wrapping_*`, bit counts, `be*`/`le*`, `b[i] = x`,
parser messages and aliases. SPEC §2, §6 (aborts), §9. New prelude names are reserved in every module (§1), and
`compiler/codegen.zt` defines its own `trailing_zeros`: rename it in the same commit (the seed compiles the renamed
code too, so no seed refresh). No other module in `compiler/`, `lib/`, `tools/`, `tests/` or `bench/perf/` defines
one of the new names. Tests: edge cases (shift 0 and 63, amount 64 and -1 abort,
`INT_MIN`, wrapping at both ends, counts of 0 and -1, literal limits and lexer errors), `abort_shift` and the
`runtime.zt` expectation updated, FNV and CRC-32 fixtures checked against known vectors. Fuzzer: bit operations in
`tools/fuzz.zt`.

### Stage 4: file writers

Done 2026-11-20 on branch `bytes4`: all verifies green (Linux golden 283 + `--no-opt` + fuzz 1..5 x 200, Mac golden
279 + wasm-hosted 251, x86-64 golden 458 + fuzz seed 1 x 100). `File` is declared in std.fs (not the prelude, so user
programs keep the name) with hidden fields: a state list (fd, bytes buffered, a pending error, table slot), a 64 KiB
buffer and the path. Its drop routine calls `file_dropped` in `lib/runtime.zt`; the open-file table is a context-block list of
`File` addresses (8,191 at once) that `rt.flush_files` flushes on main return, `exit`, `exec`, abort and before every
fork. Like every value, a `File` is dropped after its last use, so an unclosed file is flushed there, not at the end of
the scope. Line-by-line copy of 2 GB: 2.44 s against Rust `BufWriter` 3.76 s and Go `bufio.Writer` 1.77 s (1.38x
Go, target 1.1x missed): the time is in reading lines and in two copies per line (`raw_byte_slice`, the buffer put; the `+ "\n"` concatenation
already happens in place) plus `map_err` callback overhead, which goal 4 gap 6 removed
([optimizations](optimizations.md) "Known callbacks, fast paths, side cloning, inline stream status"). Two runtime changes came with the bench: `rt.copy_bytes` copies 8 bytes per step (read_file 2 GB 0.72 ->
0.42 s) and line streams check ASCII once per 64 KiB buffer instead of once per line (wordcount_file 7.10 -> 6.85 s).

Scope: `File`, `create`, `write`, `write_bytes(file, ...)`, `close`, `append_file`, flush at drop, the open-file
table flushed on every way out and before `spawn`/`serve` fork (§4). Tests: round trips, `close` twice, write after
close, `/dev/full` on Linux for `ENOSPC` through `write`, `close` and the implicit close (abort), descriptor reuse
across 5,000 files, a struct that holds a `File`, unflushed writes before `spawn` printed once, a task writing to a
captured `File`, writes left unclosed at the end of `main` and before `exit`. Bench: a line-by-line copy of 2 GB
against Rust `BufWriter` and Go `bufio.Writer` (target 1.1x).

## 9. Out of scope

- `?` converting any error to `Str` when the function returns `Result[_, Str]`: it would remove most
  `.map_err(fn(e) { "${e}" })` calls agents write, streams included. A language change of its own; measure first with
  the agent eval.
- Lossy decoding of `args()` and `getenv` (both build a `Str` without checking today).
- Buffered reads on a `Conn` (`read_line(conn)`, pipelining, binary HTTP bodies): with HTTP connection reuse.
- Hex and base64 encodings, `std.crypto`, rotations and wide multiplies as `std.native` intrinsics: the crypto design.
- Concurrency memory and spawn cost: separate design.
