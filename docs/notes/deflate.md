# std.compress: deflate, zlib and gzip

Status: done 2026-11-29 (design 2026-11-28, note session, clean room per [sources](../sources.md) §4). Gap row 3 of
[goals](../goals.md#general-purpose-coverage), scope from [shapes](../shapes.md) §5 "`deflate`": closes S15 (`.gz`,
`.zip`; `.tar` is plain records) alone and is the first item of S41 (PNG). Approved by the user 2026-11-28 (all of
"Decisions at a glance"); std API is public API ([direction](../direction.md) §6.4).

## Decisions at a glance

| Question | Decision |
|---|---|
| Module | `std.compress`, pure (no effect, nothing for the run policy to grant) |
| Formats | raw deflate (RFC 1951), zlib (RFC 1950), gzip (RFC 1952), both directions |
| Names | `gzip` / `gunzip`, `zlib_compress` / `zlib_decompress`, `deflate` / `inflate` (raw, the RFC's and zip's method 8); `crc32`, `adler32` |
| Compress input | `Bytes`, `Str` (its UTF-8 bytes) or `Chunks` (read through, never held whole) |
| Decompress input | `Bytes` or `Chunks` (v1 joins the chunks: the compressed input is held once) |
| Output | `Bytes`, whole; constant-memory output streams are a later item with a trigger (§9) |
| Level | `gzip(data, level)`, `0..=9`, default 6 (`gzip(data)`); outside `0..=9` aborts (a mistake in code, as `pbkdf2`'s count) |
| Overloads | std versions may now also differ in their number of parameters (§1.2): one compiler change, std only |
| Errors | `Result[Bytes, Str]`, message `"<function>: <problem> at byte <n>"`; never an abort on any input |
| Bombs | output limit 1 GiB by default; `gunzip(data, limit)` raises or lowers it; exceeding it is an `Err` |
| Trailing bytes | an `Err`, except zero bytes after the last gzip member (as `gzip -d`); gzip members concatenated are all decoded |
| gzip header written | no name, MTIME 0, OS 255: output depends only on the input and the level |
| Decoder | whole-buffer, 64-bit bit buffer, one table lookup per literal or length (base and extra-bit count in the entry), subtables for long codes |
| Encoder | levels 1-3 greedy over a 4-byte hash; 4-9 hash chains with lazy matching; per block the cheapest of stored, fixed and dynamic; code lengths by package-merge |
| Checksums | CRC-32 by an arm64 `CRC32X` kernel (from the Arm manual) with slicing-by-8 reference code elsewhere; Adler-32 in Zontan |
| wasm | build error, like std.crypto and every program that uses `Bytes` |
| Bars | vs Go 1.26.5 `compress/gzip` in the Linux container: time <= 1.0x per corpus file at level 6, both directions; output size <= Go's at level 6 on every file |
| Stages | 1 overload rule + checksums + decoding; 2 encoding; 3 docs, eval task, meter |

## 1. Scope and API

```
import std.compress (gzip, gunzip)

let packed = gzip(read_bytes(path)?)                    // Bytes -> Bytes, level 6
let text = to_text(gunzip(body)?).ok_or("not UTF-8")?   // Result[Bytes, Str]
```

| Function | Versions, picked by the number of arguments, then the first one's type | Result |
|---|---|---|
| `gzip`, `zlib_compress`, `deflate` | `(data: Bytes)`, `(text: Str)`, `(stream: Chunks)`, each also with `level: Int` second | `Bytes` |
| `gunzip`, `zlib_decompress`, `inflate` | `(data: Bytes)`, `(stream: Chunks)`, each also with `limit: Int` second | `Result[Bytes, Str]` |
| `crc32`, `adler32` | `(data: Bytes)`, `(text: Str)`, `(stream: Chunks)` | `Int` (`0..2^32-1`) |
| `MAX_OUTPUT` | constant `1_073_741_824` | |

Thirty-six one-line versions over eight internal functions. Every name is one an agent guesses first: Python's
`gzip.compress`/`zlib.compress` take the level second, PHP and the gzip tool use `gzip`/`gunzip`, Go and zip call the
raw format `flate`/deflate method 8.

### 1.1 Semantics

- **Data is public.** Nothing here is secret: the decoder may branch on input and use tables indexed by it.
- **Raw, zlib, gzip.** `deflate` writes a raw RFC 1951 stream (zip entries, `Content-Encoding` peers that send raw
  data); `zlib_compress` wraps it per RFC 1950 (PNG `IDAT`, HTTP `deflate`, which is zlib despite its name); `gzip` per
  RFC 1952 (`.gz`, HTTP `gzip`). The wrong decoder gets a pointed message: `inflate` on `78 9c ...` says "this is zlib
  data (RFC 1950): use zlib_decompress", on `1f 8b` "this is gzip data: use gunzip"; `gunzip` on a zlib header says
  "use zlib_decompress".
- **gzip members.** `gunzip` decodes every member of a concatenation (`cat a.gz b.gz`, as `gzip -d`, Go and Python
  do) and checks each CRC-32 and ISIZE. FEXTRA, FNAME and FCOMMENT are skipped; FHCRC is checked; a reserved flag bit
  set is an error (RFC 1952 §2.3.1.2). Zero bytes after the last member are accepted (tape padding of `.tar.gz`);
  any other trailing byte is an error.
- **zlib.** CM 8, CINFO <= 7, FCHECK must hold; FDICT set is an error ("preset dictionaries are not supported");
  Adler-32 checked. Written header: `78 01` (level 0-1), `78 5e` (2-5), `78 9c` (6), `78 da` (7-9).
- **Raw.** `inflate` stops at the block with BFINAL set; bytes after it (beyond the last byte's padding bits) are an
  error, because a caller who sliced a zip entry wrong should hear about it.
- **Limit.** `limit` counts output bytes over the whole call (all gzip members); `limit < 0` aborts. The default
  version uses `MAX_OUTPUT`. A larger output stops decoding at once with `Err("gunzip: output is larger than
  1073741824 bytes; pass a larger limit as gunzip(data, limit)")`, so a 1 MB bomb never allocates 1 GB. The rule it
  serves: never abort on input ([tls](../tls.md) §9), and running out of memory is an abort.
- **Levels.** 0 stored blocks only; 1 fastest; 6 default (Go's, zlib's); 9 smallest. The same level gives the same
  bytes on every target and run: no threads, no time, no randomness.
- **Streams.** `gzip(stream)` reads the `Chunks` stream to its end and compresses it with a 32 KiB window carried
  across chunks, so memory is the output plus the compressor state, not the input. `gunzip(stream)` joins the chunks
  first (v1): peak is input plus output, against output alone for `gunzip(read_bytes(path)?)` plus the file; the
  version exists so the two directions read alike and a later resumable decoder (§9) changes no program. Like the
  hashes, a read error after the open aborts with the path ([bytes](../bytes.md) §1).
- **`crc32`** is the ISO-HDLC CRC of gzip and zip (`crc32(b"123456789") == 0xCBF43926`); `adler32` RFC 1950 §8.2
  (`adler32(b"Wikipedia") == 0x11E60398`). Both return non-negative `Int`.

### 1.2 Overloads by count

The standard overload rule today picks a version by the first argument's type only ([bytes](../bytes.md) §5, crypto
§6), with one special case for zero arguments. `gzip(data)` and `gzip(data, 9)` share the first type, so the rule
grows one clause: **within a standard module, versions differ in their number of parameters or in the type of their
first parameter; a call picks by the number of arguments, then by the first argument's type.** User functions still
cannot overload. Old programs keep their meaning (every existing set differs by first type at one count), so SPEC
§9's sentence changes additively ([direction](../direction.md) §6.4).

Compiler work: `body.zt` `pick_overload` filters by arity before the head type and reports E0221 ("`gzip` takes 1 or
2 arguments") when no count matches; `lower.zt` `version_name` suffixes the count when two versions share a first type
(`gzip$Bytes$2`). About 30 lines and an errors fixture.

Rejected: a second name for the level (`gzip_level(data, 9)`: one more name per format to learn, and the guess
`gzip(data, 9)` fails); a required level (`gzip(data, 6)` everywhere, and agents omit it); an options struct as
std.process's `command` (three tokens of ceremony for one integer).

## 2. Sources

Read for this design, by section: RFC 1951 (all; §3.2.2 canonical codes, §3.2.5 length and distance tables, §3.2.7
code-length codes, §4 compression note), RFC 1950 (§2.2 header, §8.2 Adler-32), RFC 1952 (§2.3 member format, §8
CRC); zlib's `doc/algorithm.txt` (Gailly and Adler: hash chains, lazy evaluation, the two-level decoding tables, a
document not code); Horspool, "The Effect of Non-Greedy Parsing in Ziv-Lempel Compression Methods", DCC 1995;
Larmore and Hirschberg, "A fast algorithm for optimal length-limited Huffman codes", JACM 1990 (package-merge);
Moffat and Katajainen, "In-place calculation of minimum-redundancy codes", WADS 1995; Knuth, TAOCP vol. 3 §6.4
(multiplicative hashing); Giesen, "Reading bits in far too many ways" parts 1-3 (2018 blog: bit buffers, branchless
refill, lookahead); Kounavis and Berry, "A Systematic Approach to Building High Performance Software-based CRC
Generators", ISCC 2005 (slicing-by-8); the Arm Architecture Reference Manual (`CRC32X`); the libdeflate and zlib-ng
READMEs; Go 1.7's release notes (level 1); Alakuijala and Vandevenne, "Data compression using Zopfli" (2013).

Not opened: the source code of zlib, zlib-ng, libdeflate, Go's `compress/*` and `hash/crc32`, miniz/miniz_oxide,
zopfli, Zig's std, busybox and Apple's gzip. Implementation sessions read this note, the RFCs and the documents above,
and Zontan's own code; they never open those sources either.

## 3. Survey and choice

Black box, Linux arm64 container (`zt-perf`), best of 5, timed inside each program on the corpus of §4; zlib through
Python 3.12's `zlib` module (C zlib 1.3.2, call overhead negligible at these sizes).

| Implementation | Encoder (from its documents) | Decoder | Measured |
|---|---|---|---|
| Go 1.26.5 `compress/flate`, `gzip` | level 1 a single-hash greedy matcher (Go 1.7 notes), 2-9 hash chains with lazy matching, HuffmanOnly | resumable over an `io.Reader` | gated baseline, §4 |
| zlib 1.3.2 (C) | hash chains over 3-byte strings, greedy at 1-3, lazy at 4-9, one parameter row per level (`algorithm.txt`); block ends when the symbol buffer fills, cheapest block type chosen | resumable state machine, two-level tables (9-bit root for literals and lengths, 6-bit for distances), a fast path when input and output allow | ceiling: decode 1.4-1.5x faster than Go; encode level 6 equal on text, 1.5x faster on JSON, 1.6x slower on binary |
| libdeflate (C) | whole-buffer only; hash table at level 1, hash chains with lazy and "lazy2" at 2-9, binary trees with near-optimal parsing at 10-12 (README) | whole-buffer; literal, length base and extra bits from one lookup; 64-bit bit buffer, fast and safe loops (README) | not built here; its README reports output smaller than zlib's at equal levels and decoding about 2-3x zlib |
| zlib-ng (C) | zlib's design with faster hashing, SIMD match comparison, `deflate_quick` (level 1, static codes) and `deflate_medium` (README) | zlib's, with wider bit reads and chunked copies | not built here |
| miniz_oxide (Rust) | Rust rewrite of miniz: hash chains, greedy and lazy | table lookup with a fast path | not built (no crates fetched) |
| zopfli | iterative shortest-path parsing with re-estimated costs, block splitting (paper) | none (deflate decoders read it) | not run: the paper reports ~100x zlib -9 time for 3-8% smaller output |
| Intel ISA-L igzip | assembly, levels 0-3 | assembly | ceiling only (assembly) |
| busybox gzip (`zt-perf` image) | (sizes only) | | level 6 output: zt_source 910,681, json_log 3,310,542 |

Picked: **libdeflate's shape for Zontan's whole-buffer API.** A resumable decoder (zlib, Go) pays a state check per
symbol or per input byte so it can stop anywhere; std's API hands over the whole input, so the decoder can read 8
bytes at a time and keep one tight loop. The encoder is zlib's documented scheme (hash chains, lazy evaluation after
Horspool) with our own parameters, tuned on the corpus, because Go's level 6, the bar, is that scheme too. Code lengths
come from package-merge (optimal under the 15- and 7-bit limits, ~4,300 steps per block for 286 symbols) instead of a
fix-up of an unrestricted tree, which has no published description we read. Near-optimal parsing (libdeflate 10-12,
zopfli) is not picked: no level of the API asks for it, and the size bar is at level 6.

## 4. Bars and baselines

Corpus (`go run bench/perf/deflate/deflate.go corpus <dir> <repo>`, nothing third-party committed; built from our own
sources and the local Go toolchain at test time, [sources](../sources.md) §8): `zt_source` (compiler/*.zt at
fa662c8, 4.8 MB), `go_source` (GOROOT/src `.go` files, sorted, first 16 MiB), `json_log` (generated log records,
16 MiB), `go_binary` (GOROOT/bin/go, first 16 MiB: 14.5 MB), `random` (8 MiB, seeded). `zt_source`
follows the checkout, so every stage re-runs Go on the same files and gates on ratios; the numbers below are from
fa662c8.

Go 1.26.5, container, level 6 (the gate):

| File | Go gzip bytes | Go gzip ms | Go gunzip ms | zlib bytes | zlib ms | zlib -d ms |
|---|---|---|---|---|---|---|
| zt_source | 912,421 | 64.5 | 10.9 | 909,404 | 59.8 | 7.2 |
| go_source | 2,177,827 | 158.9 | 27.3 | 2,170,590 | 156.0 | 19.9 |
| json_log | 3,095,360 | 323.2 | 36.1 | 3,312,454 | 210.2 | 24.6 |
| go_binary | 5,771,946 | 256.5 | 58.2 | 5,620,566 | 404.5 | 38.0 |
| random | 8,391,191 | 76.2 | 1.7 | | | |
| 1 KiB of zt_source, per call | 445 | 0.0581 | 0.0081 | | | |
| 64 KiB of zt_source, per call | 12,175 | 0.649 | 0.122 | | | |

Recorded, not gated: Go level 1 (zt_source 1,182,234 bytes in 20.2 ms, json_log 4,593,708 in 78.5 ms) and level 9
(902,472 in 183 ms; 2,971,348 in 696 ms); macOS (M4 Pro) runs 5-10% faster than the container for both (`bench/perf/
deflate/README` in stage 2 keeps both tables). Raw `flate` times equal gzip's within 3%: Go's CRC-32 uses the arm64
CRC instructions, so the checksum is free for it and must be nearly free for us (§5.4).

| Bar | Gate |
|---|---|
| Time | <= 1.0x Go per row above, compress and decompress, container; macOS recorded |
| Size | <= Go's bytes at level 6 on every file; levels 1 and 9 recorded |
| Peak memory | <= Go's on the whole-file rows; `gzip(stream)` flat in the input size |
| Code | std.compress in a stripped arm64 binary that calls `gzip` and `gunzip`: <= 64 KiB code and tables (budget, new module) |
| Build | `zontan build std.compress --test` <= 0.3 s on macOS (budget) |

The hard rows: `json_log` size (Go's level 6 beats zlib's by 6.6%: block boundaries and parameters matter there) and
`go_binary` decode (literal-heavy, 250 MB/s for Go: the per-symbol cost decides it). Small calls are easy: Go spends
most of 58 us zeroing about 1 MB of writer state; ours is sized to the input.

## 5. Design

### 5.1 Decoder

- Input `Bytes`, read position `pos`, a 64-bit bit buffer `bits` with `count` valid bits, low bits first (RFC 1951
  §3.1.1 packs from the least significant bit). Refill when `count < 32` and `pos + 8 <= len`: `bits |= le64(data,
  pos) << count`, `pos += (63 - count) >> 3`, `count |= 56` (Giesen's variant 4); `le64` is one inline load
  (`codegen.zt` `word_read_code`). Near the end a byte-at-a-time refill reads zeros past the end and records how many
  bits were invented; consuming one of them is "unexpected end of data".
- Tables are `List[Int]` built per dynamic block (fixed tables built once per call, cheap): literal/length root 11
  bits (2,048 entries), distance root 8 bits, subtables after the root for longer codes. One entry packs code length,
  kind (literal, length, end of block, subtable link, invalid), base value and extra-bit count, so a literal or a
  length costs one lookup and one shift. Over-subscribed or incomplete codes are rejected while building (RFC 1951
  §3.2.2 counts), except the cases decoders accept by convention: a distance code with a single code of length 1, and no
  distance codes at all when the block has no matches. As built the incomplete-code rule covers all three alphabets
  (literal/length, distance, code-length), with the same two exceptions, plus a literal/length code holding only the
  end-of-block symbol at length 1; the sweep (§7) pins the exact verdicts to Go's.
- Fast loop while `pos + 8 <= len` and 258 + 8 bytes of output room are free: decode, copy, repeat, no other checks.
  Safe loop otherwise, with every check. Output is a `Bytes` presized by `new_str` + `set_byte_len` (std.native) to
  ISIZE for single-member gzip when ISIZE <= limit, else to 4x the input, growing by doubling and capped by the limit.
- Copies: distance >= 8 copies 8 bytes per step through `le64`/`put_le64` (writing up to 7 bytes past the match end,
  inside the reserved room); distance 1 fills a run; 2-7 byte by byte. A distance beyond the output so far is an error
  ("distance 4000 reaches before the start of the data at byte 1234"). For gzip, each member's output starts a new
  window.
- Stored blocks: LEN/NLEN check, then `put_range` copies the bytes in one call.

### 5.2 Encoder

- **Matcher (as built).** `head` is a `List[Int]` of 2^b entries, b = clamp(ceil(log2(n)), 10, 17) for a whole input
  and 17 for streams, each entry the position + 32,768 so a zeroed table reads as out of window. `prev` is `Bytes` of
  2 x w + 8 bytes, w = min(32,768, 2^ceil(log2(n))), holding at `2 * (pos & mask)` the doubled distance to the
  previous position with the same hash, `2 * min(pos - first, 32_767)` (`put_le16`); a clamped distance leaves the
  window for every later search, and only linked positions are read, so the table is not zeroed. The walk runs on
  doubled positions, `d = d - le16(prev, band(d, 2 * mask))` with the window test `2 * at - d < 65_536`, so a hop's
  dependent chain is `and; ldrh; sub` (§10.3). Hash: multiplicative (64-bit Knuth
  constant, top b bits) over 4 bytes on every level (an `le64` read masked to 4 bytes; `le32` only in the last 8
  bytes, since `le32` is a runtime call and `le64` inlines). A length-4 match farther than 4,096 bytes is dropped on
  levels 2-9 (row field `far_four`); a length-3 match farther than 4,096 is dropped too, reachable only through rows
  with a 3-byte key. The chain walk is two loops: `next_candidate` carries only the candidate and the depth left and
  stops at the first candidate whose 8 bytes ending at `best` equal ours (the tail filter), then `match_length`
  compares 8 bytes at a time (`bxor` of two `le64`, `trailing_zeros / 8`), up to 258; under 8 bytes left a byte
  loop (`short_match`). The codegen keeps every loop-carried value in a stack slot, so the scan loop carries two.
- **Parsing (as built).** Level 1 greedy, chain 1, no hashes inserted inside a match; levels 2-3 greedy with every
  position inserted; levels 4-9 lazy: after a match at `p`, look at `p + 1` with the chain cut to a quarter when the
  pending match is at least `good`; take the later one if longer, else emit the first. After 256 positions in a row
  without a match the parser skips ahead (misses - 256) / 16 positions, at most 32, as literals without a search;
  the skip is bounded by the input end, never by the chunk limit, so a stream encodes byte for byte like the whole
  input. Rows (shortest, chain, good, nice, lazy, insert limit, symbol budget, far_four), tuned by a grid on the
  corpus (§10.2), none copied from any implementation:

  | Level | Row |
  |---|---|
  | 0 | stored blocks |
  | 1 | 4, 1, 0, 258, 0, 0, 16384, 32768 |
  | 2 | 4, 4, 0, 258, 0, 258, 16384, 4096 |
  | 3 | 4, 8, 0, 258, 0, 258, 16384, 4096 |
  | 4 | 4, 16, 8, 32, 8, 258, 16384, 4096 |
  | 5 | 4, 32, 8, 64, 16, 258, 16384, 4096 |
  | 6 | 4, 128, 8, 128, 32, 258, 16384, 4096 |
  | 7 | 4, 256, 16, 258, 64, 258, 16384, 4096 |
  | 8 | 4, 1024, 32, 258, 258, 258, 16384, 4096 |
  | 9 | 4, 4096, 32, 258, 258, 258, 16384, 4096 |

- **Blocks.** Symbols (a literal, or a length and distance) go into a block buffer; at a symbol budget (16,384, tuned
  from 16K-64K) or the end of input the block's exact sizes as stored, fixed and dynamic are computed from its counts
  and the cheapest is written (RFC 1951 §3.2.4-§3.2.7). A dynamic header writes code-length codes with the
  run-length symbols 16, 17, 18 chosen greedily. Incompressible input (random) ends up in stored blocks, searched only until the literal skip takes over.
- **Huffman.** Counts to lengths by package-merge with limit 15 (literal/length, distance) and 7 (code-length codes);
  lengths to codes by RFC 1951 §3.2.2's algorithm; codes stored bit-reversed so the writer ORs them in directly.
- **Bit writer.** 64-bit accumulator; when 32 or more bits are pending, `put_le64` at the output end and advance by
  whole bytes. Output presized to input/2 + 1 KiB, grown by doubling.
- **Level 0** writes stored blocks of up to 65,535 bytes.
- **Streams.** `gzip(stream)` keeps a buffer of at least 256 KiB holding the last 32 KiB plus the current chunk;
  `head` positions are rebased when the buffer slides (in whole 32 KiB steps); `prev` holds distances and is kept as
  is.

### 5.3 The Zontan shape

State is a struct passed `mut` (decoder: data, pos, bits, count, output, length; encoder: tables, block buffer, bit
writer), updated in place; no struct returned per symbol; the hot loops inline their helpers (`MAX_INLINED_INSTS`).
Tables are built from the RFC's base and extra-bit tables written as literals (facts of the specification) and the
CRC table from the polynomial by our generator (`tools/crcgen.zt` writes a `Bytes` literal of 8 x 256 x 4 bytes; a test
recomputes it). One error path per function: problems are a status code and a byte offset, and the message is built
once at the top. Bounds checks stay (no unchecked access in std); the fast loop's margins make them predictable.

### 5.4 Checksums

CRC-32 as built: two inline builtins, `CRC32X` over 8 bytes per step and `CRC32B` over the tail (Arm ARM, polynomial
0x04C11DB7 reflected, the gzip CRC), not a `hash_kernels.zt` kernel; the slicing-by-8 Zontan code is the `--no-opt`
and x86-64 path, compared against the builtins by a test on generated inputs. Adler-32: sums in `Int`, reduced modulo
65,521 every 2^20 bytes (our bound: no overflow below 2^62 for that run length). Fixed tables are built once per call.

### 5.5 wasm and x86-64

`Bytes` is a build error on wasm, so is every program that imports std.compress; the error names wasm as std.crypto's
does (golden fixture in stage 1). x86-64 runs the translated arm64 code with the reference CRC; the x86-64 golden
covers the module's tests, and no x86-64 speed claim is made ([x86_64](../x86_64.md)).

## 6. Edge cases and bug classes

- BTYPE 11; stored LEN/NLEN mismatch or past the end; HLIT > 286, HDIST > 30; literal/length symbols 286-287 and
  distance symbols 30-31 in data; repeat code 16 first; a repeat past HLIT + HDIST; end-of-block code of length 0;
  over-subscribed and incomplete codes; length symbol 284 with extra bits 31 (258 by arithmetic; Go accepts it and so do we, as 284+30 and 285, pinned
  by the sweep); distance before the start of output; truncation at
  every byte offset of a valid stream.
- gzip: magic, CM 8, reserved flags, FEXTRA longer than the data, FNAME/FCOMMENT without their NUL, FHCRC, CRC-32 and
  ISIZE mismatch, an empty member, many members, zero padding, garbage after the last member.
- zlib: FCHECK, CINFO > 7, FDICT, Adler-32 mismatch.
- Output limit hit inside a long match and inside a stored block; limit 0 with empty output (allowed).
- Encoder: empty input (a valid stream: one final fixed block with only end-of-block), 1 byte, exactly 258-byte
  runs, input of 32 KiB +- 1 (window edge), 65,535 and 65,536 (stored block edge), all 256 byte values, one symbol
  only (a single-code tree), a symbol budget hit inside a run.

## 7. Test plan

| Check | What | Where |
|---|---|---|
| Hand-built streams | stored, fixed and dynamic blocks; every length 3-258 and distance 1-32,768 edge of RFC 1951 §3.2.5; a match reaching into the previous block; each §6 error | `test` blocks of `std.compress` |
| Round trips | random and structured inputs at levels 0-9, `Bytes`, `Str` and `Chunks` versions agree | `test` blocks |
| Go differential | `tests/compress/sweep` (our `main.go`, local GOROOT): Go compresses generated inputs at levels -2..9 and we decode; we compress at 0-9 and Go decodes; mutated streams (bit flips, truncations, insertions; 100,000 per run) give the same verdict and the same bytes when both accept; never an abort | every verify (like `tests/tls/sweep`) |
| Host gzip | our `gzip` output through `gzip -d` and `gzip -1..-9` output (with `-N` names) through `gunzip`, multi-member files: Apple gzip on macOS, busybox in the container | golden |
| Checksums | `crc32`/`adler32` check values (§1.1), kernel against reference on generated inputs and at every tail length 0-15 | `test` blocks, x86-64 golden |
| Mutation adequacy | every single-operation mutant of the table builder, the bit reader and the CRC/Adler code fails the suite | before merge of each stage |
| Compiler oracles | `--no-opt` and x86-64 run the module tests | golden, `zt-x64-golden` |
| Overload rule | `gzip(data)`, `gzip(data, 9)`, a wrong count (E0221), a user module still refused | `tests/errors`, `tests/modules` |
| wasm | importing std.compress with `--target wasm` is a build error naming wasm | `tests/errors` |
| Bench | `bench/perf/deflate` Zontan program with the Go program's CLI and output; resources.zt scenario `deflate` | stage 2 |

Expected cost (estimates, checked in §8): decoding ~2-3 ns per literal or match on the M4 (Go ~4 on `go_binary`),
encoding at level 6 bounded by chain walks, ~15-20 ns per input byte on text like Go's.

## 8. Stages

| Stage | Scope | Routing |
|---|---|---|
| 1 | overload by count (§1.2); module skeleton, `crc32` (kernel + reference + `tools/crcgen.zt`), `adler32`; decoder and the three unwrappers on `Bytes` and `Chunks` with the limit; the error messages; tests of §7 for decoding; the Go sweep's decode side; decode bench rows | large high |
| 2 | encoder levels 0-9, the `Str` and `Chunks` versions, parameter tuning; sweep encode side; all bench rows and the bars; results in §10 | large high |
| 3 | SPEC §9 row and the overload sentence, `zontan doc std.compress`, E0204 for `std.gzip`, `std.zlib`, `std.flate`, `std.deflate`, `std.zip`, `std.compression` and aliases (`compress`, `decompress`, `ungzip`, `gzip_compress`, `gzip_decompress`); eval task (a `.gz` log summary written in Zontan, Go and Python); goals.md row 3 done, shapes S15 probe, the meter; merge | mid medium |

Each stage on branch `deflate` (or a child branch), verified in Docker, `--mac` and the x86-64 golden before merge.

## 9. Out of scope

- **Constant-memory output** (`for line in` a 10 GB `.gz`, `gunzip` straight into a `File`). Needs a stream that std
  code produces from another stream, a runtime mechanism of its own (today only the runtime makes `Lines` and
  `Chunks`), and a resumable decoder beside the whole-buffer one. Trigger: a shape or eval task whose output does
  not fit in memory. The v1 names stay and gain stream results then.
- zip and tar archive readers and writers: plain records over `inflate`/`deflate`, `crc32` and `le16`/`le32`, which the
  program writes; a std archive module if the eval shows agents failing at it.
- Preset dictionaries, `Z_SYNC_FLUSH`-style partial flushes, deflate64, levels above 9, zstd and brotli.

## 10. Results

Added by the last implementation session: each bar met or missed and classified ([sources](../sources.md) §7.2),
the tuned level rows, expected against measured cost.

### 10.1 Stage 1 (decoder, checksums)

Decode bars (gate <= 1.0x Go, §4), best of 5, same container (arm64 alpine, zt-perf image), Go 1.x built for
linux-arm64, bench `bench/perf/deflate` (Go side makes the packed inputs with `deflate pack`; Zontan has no encoder
yet, so only decode columns exist):

| input (levels 1/6/9) | gunzip vs Go | inflate vs Go |
|---|---|---|
| zt_source (4906688 bytes) | 0.49-0.52x | 0.49-0.51x |
| go_source 16 MB | 0.52-0.53x | 0.50-0.52x |
| json_log 16 MB | 0.46-0.48x | 0.43-0.48x |
| go_binary 16 MB | 0.46-0.47x | 0.46-0.47x |
| random 8 MB (stored) | 0.50x | 0.14-0.17x |
| 1 KiB per call | 0.54x (4.6 vs 8.5 us) | |
| 64 KiB per call | 0.39x (53 vs 137 us) | |

All decode bars are met with a wide margin. macOS host, same program against Go: 0.49-0.53x on text rows, 0.45-0.5x on
go_binary, 0.75x on random gunzip; 1 KiB 4.6 us vs Go 6.5, 64 KiB 53 vs 111 us.
Missed bars: none at stage 1. The encoder rows are stage 2.

Sweep (`tests/compress/sweep`, Go as a black box, macOS verify only because the alpine verify container has no Go):
102,240 cases (60 seeded inputs x levels -2..9 x raw/zlib/gzip, 47 pinned streams, 100,000 mutants) agree with Go on
verdict and output digest. One normalisation: Go accepts gzip reserved flag bits (0xe0), we reject them (§1.1, RFC
1952 §2.3.1.2), so the harness rejects them on the Go side too. Changing the one-code rule makes 3 cases differ, so the
sweep sees that rule. Pinned verdicts equal to Go's: incomplete literal/length code rejected; only end-of-block at
length 1 accepted, at length 2 rejected; no end-of-block code rejected; no distance codes accepted without a match and
rejected with one; one distance code of length 1 accepted, of length 2 rejected; incomplete distance and code-length
codes rejected; length 284 + extra 31 accepted (258), as 284+30 and 285; literal/length 286-287 and distance 30-31 in
fixed blocks rejected; 100,000 empty fixed blocks accepted; a second gzip member's match into the first rejected;
zero padding accepted, padding then garbage rejected.

Verified at stage 1: Docker `verify --quick` (golden 778/0, busybox gzip took `-1`..`-9`), `--mac --quick` (786/0,
compress sweep included), x86-64 golden (1162/0).

### 10.2 Stage 2 (encoder)

Container gate (zt-perf, Go and Zontan interleaved in one container under the Docker lock,
`zt-deflate-bench/run.sh`, best of rounds). Two locked runs: A, 3 rounds on 6c1b5ec (output
identical to the head); B, 5 rounds on 63e2b94 while another session ran a macOS verify on the same cores, so B is the
noisier one. Times are best-of milliseconds in run B; ratios are Zontan / Go.

| Level 6 | Zontan bytes | Go bytes | gzip ms (B) Zontan / Go | gzip ratio A / B | gunzip ratio B |
|---|---|---|---|---|---|
| zt_source | 932,369 | 936,009 | 69.1 / 65.5 | 1.00x / 1.05x | 0.53x |
| go_source | 2,170,019 | 2,177,827 | 172.7 / 159.0 | **1.06x / 1.09x** | 0.52x |
| json_log | 3,086,110 | 3,095,360 | 307.9 / 320.0 | 0.93x / 0.96x | 0.50x |
| go_binary | 5,770,692 | 5,771,946 | 270.0 / 260.0 | **1.04x / 1.04x** | 0.49x |
| random | 8,391,188 | 8,391,191 | 33.7 / 73.4 | 0.47x / 0.46x | 0.64x |
| 1 KiB per call | 441 | 445 | 0.0195 / 0.0557 | 0.37x / 0.35x | 0.58x |
| 64 KiB per call | 12,092 | 12,181 | 0.656 / 0.594 | **1.02x / 1.10x** | 0.44x |

Raw deflate follows gzip within 2% on every row (the CRC kernel is nearly free, §5.4). macOS, same programs
(`go-mac.tsv` / `zt-mac-enc.tsv` in the bench cache): level 6 gzip 0.98x zt_source, 1.04x go_source, 0.89x json_log,
1.00x go_binary, 0.47x random, 0.68x at 1 KiB, 1.19x at 64 KiB; gunzip 0.49-0.53x on the text and binary files.

Recorded, not gated (run B): level 1 sizes are larger than Go's on zt_source (+2.3%), go_source (+1.8%) and random
(+1.9 KB), and gzip takes 1.04-1.26x on text and binary and 3.4x on random (Go's level 1 is a separate fast path; ours is
the level 6 machinery with chain 1). Level 9 sizes equal Go's within 0.01% on the text files and are 5 KB larger on
go_binary; level 9 time 0.99-1.05x.

| Bar | Result |
|---|---|
| Size, level 6 | **met** on every file (go_binary margin 0.02%) |
| Time, gzip level 6 | met on zt_source (A), json_log, random, 1 KiB; **missed** on go_source 1.06-1.09x, go_binary 1.04x, 64 KiB 1.02-1.10x |
| Time, gunzip | met everywhere, 0.44-0.64x |
| Peak memory | **met**: max RSS (`/usr/bin/time -v`, container) gzip 7.4-25.6 MB vs Go 9.9-33.1 MB (0.64-0.82x), gunzip 0.43-0.52x of Go; `gzip(stream)` 4.3-11.2 MB on the text and binary files, 18.8 MB on random |
| Code | **missed**: a stripped linux-arm64 program calling `gzip` and `gunzip` has 209,742 B of text against 66,142 B without, about 140 KiB against the 64 KiB budget; largest functions dynamic_block 11 KB, decode_huffman 11 KB, flush_block 8.8 KB |
| Build | met: `zontan build std.compress --test` 0.25 s on macOS |

Misses classified ([sources](../sources.md) §7.2):
- **gzip time, go_source / go_binary / 64 KiB: table latency, not codegen of the hop loop.** Reclassified by the
  follow-up (§10.3): with all checks off the time drops only 2.8%, the hop loop already keeps its loop-carried values
  in registers, and no level 6 knob trades hops for time without losing a size bar. What remains is about 3.2 ns per
  hop, most of it the L2 latency of the 256 KiB `prev` table on the dependent chain, over a per-search floor of about
  half the time. The lever is a 64 KiB `prev` with a chain of `and; ldrh; sub` (§10.3).
- **Code size: codegen density** (spills and checks in the large block and Huffman functions); the same compiler
  follow-up shrinks it. The 64 KiB budget stays as the target.

Tuning grid (`tune/grid1.tsv`, macOS, 24 rows over chain 64/96/128 x good 8/16 x nice 128/258 x lazy 16/32 at level
6): every chain-64 row and every chain-96 good-8 row loses json_log size to Go (3,112,271-3,189,941 > 3,095,360). Of the
rows with all four sizes <= Go, `4, 128, 8, 128, 32` is the fastest (good 16 costs 7-20% time for 0.1-1% size), so it
is level 6. The other levels interpolate chain and lazy around it.

Encode sweep (`tests/compress/sweep`): we compress 65 inputs (60 seeded + 5 of 300 KB) at levels 0-9 as raw, zlib and
gzip, and Go decodes all 1,950 streams to the input; a corrupted byte is caught. The decode sweep still gives 102,240
agree.

Verified at stage 2 (head 63e2b94 code, c9c3dc7 note): Docker `verify` (golden 800/0 native and no-opt, wasm 364/0,
fuzz 1,000 with 0 mismatched), `--mac` (the same counts, compress sweep included), x86-64 golden (1197/0).

### 10.3 Follow-up: the chain table (design, 2026-11-29)

The user OK'd a follow-up on the time rows. Measurements on macOS (M4 Pro, best of 3, base and variant interleaved,
output bytes equal unless said):

- **Cost model.** go_source at level 6 with only the chain swept: chain 128 168 ms / 28.5M hops, 32 124.5 ms / 15.1M,
  8 97.6 ms / 6.7M, 1 88.7 ms / 1.6M. So about 3.2 ns per hop over a floor of 88.7 ms (53%); at chain 1 the profile is
  longest_match 29%, insert_run 27%, parse_lazy 21%, write_symbols 11%, flush_block 7%.
- **Not codegen of the hop loop.** All bounds, overflow and depth checks off: -2.8%. The hop loop's loop-carried values
  already live in registers; the invariants reloaded from stack slots are off the dependent chain.
- **Not parameters.** 75-90% of hops come after the last improvement and 44-57% of searches find nothing, yet every
  stop rule or knob tried loses a size bar to Go: stop 32 hops after an improvement (json_log +2.0%), reach 16,384
  after a match (+2.7%), insert limit 64 (go_source +1.8%), chain 112 (json_log +0.05%), good 6 (go_binary +0.03%).
  Level 6 sits on the Pareto edge of these knobs. A second, 4-byte nearest-position table beside a 5-byte-key chain
  improves every size (a margin source) but not time (+2..+15% on three rows).
- **Table latency.** A dependent `c = next[band(c, mask)]` chase costs 1.2 ns per hop up to 128 KiB, 4.2 ns at 256 KiB
  (our `prev`: 32,768 x 8 B) and 5.5-6 ns at 512 KiB-1 MiB; at 64 KiB with one random write into a 1 MiB table per hop
  it costs 1.6 ns. A smaller table pays only while the chain stays `and; load; sub`: four 16-bit deltas per `Int` (+4
  dependent ops, read-modify-write inserts) +11-16 ms; 32-bit entries with an extra `lsl` +5-8%; smaller head tables
  are slower (collisions: 2^15 entries +15% on go_binary).

**Design.**
- std: `prev` becomes `Bytes` of 2 x window + 8 bytes holding, per position, the doubled distance to the previous
  position with the same hash, `2 * min(p - first, 32_767)`. A distance of 32,767 or more leaves the window for every
  later search (each candidate is at least one byte behind `at`), so the clamp changes no parse. The walk runs on doubled
  positions: `d = d - le16(prev, band(d, 2 * mask))`, window test `2 * at - d < 65_536`, and the candidate
  `ushr(d, 1)` only feeds the tail filter, off the chain. Per hop the chain is `and; ldrh; sub`. The deltas are relative,
  so `slide` no longer rebases `prev`. Inserts write `put_le16(prev, 2 * band(p, mask), 2 * min(p - first, 32_767))`.
  `short_match` and the outer loop of `longest_match` read the same table as `ushr(le16(..), 1)`.
- compiler: `le16` inlines on arm64 the way `le64` does (abort unless `0 <= at <= len - 2`, then
  `ldrh w, [base + 16, at]`); new std.native `put_le16(out, at, value)`, one `strh`, unchecked like `put_le64` (the
  caller's offsets stay below 2 x window by construction). New arm64 helpers `ldrh_idx` and `strh`; the x86-64
  translator learns both halfword forms (`movzx r32, word` and a 0x66-prefixed `mov word`). wasm: no change (Bytes is a
  wasm build error, §5.5). `be16`, `le32` and `be32` stay runtime calls: a 32-bit `head` with inline `le32` /
  `put_le32` was neutral on the large files and 8.7% slower at 64 KiB (its zeroing loop), so it is not part of this.

**Probe** (branch `gzip-probe`, never merged; output bytes equal to the baseline on all four files, every output
gunzips to its input):

| Level 6, macOS | base | 16-bit `prev`, chain `and; lsl; ldrh; sub` | doubled walk, chain `and; ldrh; sub` |
|---|---|---|---|
| zt_source | 66.1-66.7 ms | -2.1..-3.7% | -9.5..-10.3% |
| go_source | 165.0-167.5 ms | -5.0..-6.1% | -10.0..-12.2% |
| json_log | 295-300 ms | -18.5..-19.7% | -25.6..-26.2% |
| go_binary | 255.9-260.8 ms | +0.1..+0.8% | -4.3..-6.4% |
| 64 KiB per call | 0.649-0.671 ms | -4.0..+1.5% | -8.2..-8.5% |

Hop slope on go_source (chain 128 against chain 32): 3.2 ns base, 2.6 ns with the `lsl`, 2.2 ns with the doubled
walk. Applied to the stage 2 container ratios this predicts go_source about 0.95-0.98x, go_binary about 0.98-1.00x (the
tight row) and 64 KiB about 0.94-1.01x; the container run decides.

**Build plan** (branch `gzip-codegen`): (1) compiler: helpers, `le16` inline, `put_le16` in std.native
(compiler/stdlib.zt, lib/native.zt) and in the builtin lists that name `put_le64` (inline builtins, buffer writers,
cse), x86-64 decoder and translator; (2) std: lib/std/compress.zt as above, compiler/stdlib.zt regenerated by
tools/embed.zt, §5.2 updated to the new tables; (3) verify: std.compress tests (also `--no-opt`), golden, x86-64
golden, Docker and `--mac` verify, run vs `--no-opt` fuzz, the compress sweep; (4) container bench, two locked runs,
then §10.2 and the goals.md missed-bars row. The code-size row is separate (shared out-of-line abort stubs).

### 10.4 Result of the chain table (0e9ab09, 2026-11-29)

Container gate, two locked runs of 5 rounds (`zt-deflate-bench/run.sh`, host load 7-10 from other sessions, so ratios
differ by up to 0.06 between runs). Level 6 gzip ratios Zontan / Go, run 1 / run 2:

| Level 6 | gzip | gunzip |
|---|---|---|
| zt_source | 0.92x / 0.90x | 0.53x |
| go_source | 0.92x / 0.92x | 0.52x |
| json_log | 0.67x / 0.69x | 0.51x |
| go_binary | 0.96x / 0.96x | 0.49x |
| random | 0.47x / 0.45x | 0.61x |
| 1 KiB per call | 0.36x / 0.39x | 0.60x |
| 64 KiB per call | 0.86x / 0.92x | 0.43x |

Level 6 sizes are unchanged (go_binary 5,770,692 against Go 5,771,946). Level 1 stays 1.03-1.30x on text and binary
(unchanged, not gated); level 9 is 0.74-0.86x. Every level 6 time bar is **met**; the time miss of §10.2 is closed.
Verified at 0e9ab09: Docker `verify` (golden 805/0 native and no-opt, wasm 367/0, fuzz 1-5 with 0 mismatched), `--mac`
(813/0), x86-64 golden (1203/0). The code-size miss stays open.
