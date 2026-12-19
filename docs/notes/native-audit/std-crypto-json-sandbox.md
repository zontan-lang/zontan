# Verdicts: lib/std/crypto.zt, lib/std/json.zt, lib/std/sandbox.zt (branch native-audit, line numbers of afd4947)

Re-issued 2026-12-07 (memory-safety stage 3 part 2, step 5): `new_str`, `put_str`, `set_byte_len`, the `at` forms
of `sys_read` and `sys_read_bytes`, and `sys_pread` no longer exist. Every row below that cites one of them now
stands for a call of `str_with_room`, `zeroed_str`, `append_text`, `shorten`, `sys_read_more` or `sys_pread_more`
at the same site, and its verdict is "checked inside the primitive" (contract table §2 of
[native-audit](../native-audit.md)): the precondition the row argued from the caller's arithmetic is now tested by
the callee, which aborts or returns -EINVAL / -ENOBUFS instead. `put_str_word`, `sys_recvfrom`, `sys_getdents` and
`sys_readlinkat` rows likewise: bound by the length or the capacity of a writable buffer since groups B and C.
Line numbers stay those of the commit named in the title.

Re-issued 2026-12-08 (memory-safety stage 3 part 3, step 7): `raw_byte_at` no longer exists. Every row below that
cites it now stands for `byte_at(s, i)` (a `Str`) or `b[i]` (a `Bytes`) at the same site (steps 2 and 3 of part 3,
which also moved some lines), and its verdict is "checked at the read": the index is tested against the
length unless the bounds analysis proves it, so the caller arithmetic the row argued from is now a proof or a check.
Rows that cite `poke`, `str_from_bytes`, `put_le64`, `put_be64`, `put_le16` or `put_range` likewise: each is
checked since steps 4 to 6 (contract table §2 of [native-audit](../native-audit.md)), so an argument outside the
object aborts at the call instead of reading or writing outside it. Not covered by that: none of the writers tests
that its buffer is writable (§2), so a row that argued "heap, unshared" still holds only by its caller.

Re-issued 2026-12-12 (memory-safety stage 3 part 4, step 7 draft, against 3133c58b of `memsafe-s3p4`): rows that cite
`sys_write`, `sys_send`, `sys_send_bytes`, `sys_open`, a path-taking primitive (`sys_access`, `sys_stat_at`,
`sys_openat`, ..), `sys_pipe`, `sys_wait4`, `sys_poll`, `sys_accept`, `sys_getsockname`, `sys_connect`, `sys_bind`,
`sys_setsockopt`, `sys_fcntl`, `sys_prctl` or `arg_text` as "unchecked" or as safe by the caller's arguments now stand
for a checked primitive: the argument is tested by a shared routine before the system call and a refusal answers -22
(groups A, B, C and F of the contract table in [native-audit](../native-audit.md) §2). The `length`, `size` and `count`
arguments of connect, bind, setsockopt, `landlock_create_ruleset` and `seccomp_filter` no longer exist (the primitive
takes `byte_len` of the text), so a row that argued from them is moot. Rows that cite `hex_encode`, `hex_decode`,
`base64_encode`, `base64_decode`, `sys_getrandom`, a hash kernel or `equal_constant_time` keep their old verdict until
steps 5 and 6 are built (native-audit.md §2): a kernel row below now holds through its entry routine (`<kernel>: arguments outside their buffers`), an `ascii_char` row through `b <u 128` or a static refusal. Line numbers stay those of the commit
named in the title.

Verdicts take the fixed primitives as given: `raw_byte_slice` is total, `scan_byte` / `ascii_range` / `scan_escape`
clamp to [0, len] on every target since 0e7e1ec (checked again in `emit_scan_escape`: `clamp_to_length` on start and
end before the first load, wasm `clamped_scan`), allocation sizes no heap can hold abort since d491af3, and every Str
is valid UTF-8 since 4932f3f. No call in these three files resolves to a local function: no `fn` of the same name as
an imported primitive exists in any of them, and every primitive comes from the `import std.native (..)` on line 3.

## Kernel contracts (replace the "see §3" cells of the note's contract table)

S = state size, B = block size. "Capacity" = class bytes - 16. An inline (bit 63) Str / Bytes argument that a kernel
reads is copied into a scratch box first (`box_inline`: `box_b` for data / text, `box_a` and `box_b` for
`equal_constant_time`); every buffer a kernel writes is a heap object from `new_str` (never inline). All kernels are
arm64 code in compiler/rt.zt (`emit_hex_encode` ..) or compiler/hash_kernels.zt; x86-64 is the same instruction
stream through compiler/x64_translate.zt, except the hash kernels, which x86-64 never runs (`crypto_kernels()`
returns 0 there, `compress` / `digest_rest` take the reference path, `hash_kernel_code` is an abort stub). wasm:
`std.crypto` is refused at build time (`wasm backend does not support Bytes`), so no kernel exists there.

| Kernel | Reads | Writes | Own checks | Caller must guarantee |
|---|---|---|---|---|
| `hex_encode(out, data)` | `data[0, len(data))`: 8-byte loads while 8 bytes remain, then single bytes | `out[0, 2 * len(data))`: two 8-byte stores per 8 data bytes (16 chars), then 2 byte stores per tail byte | none; never reads out's length word | `capacity(out) >= 2 * len(data)` |
| `hex_decode(out, text) -> Int` | `text[0, len(text))`: two 8-byte loads per 16 chars, then pairs; **an odd length makes the last pair read `text[len]`, one byte past the end, and write (len + 1) / 2 bytes** | `out[0, len(text) / 2)`: one 8-byte store per 16-char block (exactly 8 bytes), one byte per pair; on a bad digit stops with the earlier whole blocks / pairs written | non-hex bytes (any byte >= 0x80, '=', space ...) stop it; returns -1 on success, else the index (0 <= i < len) of the first bad byte | `len(text)` even and `capacity(out) >= len(text) / 2` |
| `base64_encode(out, data, url)` | `data[0, len(data))`: 8-byte loads (6 bytes consumed per 8-byte load), then 3-byte groups, then the 1 or 2 byte rest | `out[0, E)` with E = `(n + 2) / 3 * 4` when url = 0 (pads `=` written by the kernel), E = `n / 3 * 4 + [0, 2, 3][n % 3]` when url = 1; 8 chars per 6 bytes, 4 per 3, 2 or 3 for the rest | none; `url` selects table offset `url << 6`, so it must be 0 or 1 (a Bool) | `capacity(out) >= E` |
| `base64_decode(out, text, end) -> Int` | `text[0, end)`; **`end` is the argument, not the length word**: 8-byte loads while 16 chars remain (8 looked up, 8 left), then groups of 4, then a last group of 2 or 3 chars; 256-entry value table indexed by the byte | `out[0, decoded_size(end))` with `decoded_size = end / 4 * 3 + [0, 0, 1, 2][end % 4]`; the word loop stores 8 bytes for 6 meaningful ones, and the 2 spill bytes always lie inside decoded_size because the loop runs only while >= 16 chars remain (>= 6 more output bytes follow); **a last group of exactly 1 char (end % 4 == 1) would write 1 byte past decoded_size** | any byte outside both alphabets (including '=') stops it; the scan for its index starts at the failing word / group and ends at the first invalid byte, which is inside [0, end) because that is how it was detected; returns -1 or the index | `0 <= end <= len(text)`, `end % 4 != 1`, `capacity(out) >= decoded_size(end)` |
| `equal_constant_time(a, b)` | `a[0, len(a))` and `b[0, len(a))` (8-byte loads, then bytes) | nothing | none; no length compare | `len(b) >= len(a)` |
| `sys_getrandom(b, at, n)` | nothing | kernel writes n bytes at `b` data + at (macOS getentropy, Linux getrandom with flags 0) | none | `0 <= at`, `at + n <= capacity(b)`; n <= 256 so neither syscall returns a short count |
| `md5_blocks` / `sha1_blocks` / `sha256_blocks` / `sha512_blocks (out, state, data, at, count)` | `state[0, S)` (S = 16 / 20 / 32 / 64); `data[at, at + count * B)` (B = 64 / 64 / 64 / 128) | `out[0, S)` | none; the block loop is do-while (`subs count, 1; b.ne`): **count 0 or negative loops 2^64 times** | `at >= 0`, `count >= 1`, `at + count * B <= len(data)`, `len(state) >= S`, `capacity(out) >= S` |
| `md5_final` / `sha1_final` / `sha256_final` / `sha512_final (out, state, data, total)` | `state[0, S)`; all `len(data)` bytes of `data`: `len / B` whole blocks through the block body, then the `< B` tail copied to a 2 * B stack buffer (stack frame B * 2 + 16) | `out[0, S)`; the 0x80 byte at tail, the bit length of `total` in the last 8 (sha512: 16) bytes of the last block, all inside the stack buffer (tail <= B - 1, one block when tail <= B - 1 - B/8, else two) | none | `len(state) >= S`, `capacity(out) >= S`; `total` only changes the length field |

## Call sites

Call sites (one row per occurrence, 75 rows): crypto.zt 27 (new_str 10, hex_decode 2, base64_encode 2, base64_decode 2,
hex_encode 1, sys_getrandom 1, equal_constant_time 1, md5 / sha1 / sha256 / sha512 `_blocks` 1 each, `_final` 1
each), json.zt 26 (raw_byte_slice 7, scan_escape 5, scan_byte 4, ascii_range 3, str_from_bytes 2, put_str 2, new_str
2, set_byte_len 1), sandbox.zt 22 (raw_byte_at 17, str_from_bytes 5). 32 of the rows sit inside `test` blocks
(compiled only by `zontan test`, never into a user program): json.zt raw_byte_slice 7, scan_byte 4, ascii_range 3 and
scan_escape 2 of 5, sandbox.zt raw_byte_at 16 of 17.

Memory-free calls in the three files, no row: fail 3 (crypto.zt 109, 117, 218), crypto_kernels 2 (310, 339).

Result: no memory hole. Every row is safe by a loop guard, by a length checked in the same function, by a size
formula that equals the kernel's write size, or by a clamped primitive; the four kernel preconditions that the kernels
do not check (even hex length, `end % 4 != 1` and `end <= len` for base64, `len(b) >= len(a)`, `count >= 1` for the
hash blocks) are each enforced by the caller on the line before the call. One finding that is not memory (N1 below:
`parse_json` aborts on some inputs where it promises `Err`). Both the decoders' and the hash kernels' results were
compared with independent references (Python), not only with `--no-opt` (macOS arm64 only: Linux and x86-64 were
not run here; x86-64 never runs the hash kernels and runs the translated hex / base64 / compare kernels).

Probes (all in docs/notes/native-audit/probes/, run with `ZONTAN_CACHE=$HOME/.cache/zontan-audit-cj bin/zontan run`,
optimized and `--no-opt`, exit 0 and byte-identical output both ways):

- cj_encoders.zt (checked by `python3 -I cj_encoders_model.py <saved output>`): hex / base64 / base64_url of 0..139 bytes and their round trips (every output compared with Python
  `bytes.hex`, `base64`: 0 diffs); all 3 * 140 decoded buffers and encoded texts kept alive and re-verified at the end
  (`corrupted=0`: no neighbour overwritten); for 22 sizes (0..90) x 4 texts (hex, base64, base64_url, unpadded) every
  prefix, every suffix and 17 substituted + 17 inserted junk strings ('*', '=', ' ', '\n', "é", "€", "😀", '-', '_',
  '+', '/', 'g' ..) at every position through `from_hex` / `from_base64`: 88 summary lines equal to a Python model of
  both decoders; 37 hand shapes ("", "=", "====", "A", "AA==", 16-, 17-, 19-char texts, '=' in the middle ..);
  `constant_time_equal` with equal, shorter and longer inputs.
- cj_digests.zt (checked by `python3 -I cj_digests_model.py <saved output>`): md5 / sha1 / sha256 / sha384 / sha512 of data(0..299) and of the literal texts "" .. "abcdefgh"
  (inline layouts), hmac of 4 algorithms for 12 key sizes (0, 1, .., 128, 129, 200) x 13 message sizes (0, .., 55, 56,
  63, 64, 65, 111, 112, 127, 128, 200), pbkdf2_sha256 for 8 lengths x 3 iteration counts: 500 lines, all equal to
  Python `hashlib` / `hmac`.
- cj_stream.zt (driven by cj_stream_run.py and cj_feed.py: `bin/zontan build` the probe with and without `--no-opt`
  to `stream_opt` / `stream_noopt` in one directory, then `python3 -I cj_stream_run.py <dir>`): `md5(stream)` .. `sha512(stream)` over a pipe whose chunks arrive as
  [63, 1], [64], [65], [127, 1], [129, 127, 2], [100, 28, 128, 3, 125], 20 x 7, [100000, 5] and 12 more patterns:
  180 runs (5 algorithms x 18 patterns x optimized and `--no-opt` binaries), 0 differences from `hashlib`.
- cj_random.zt: `random_bytes` of 0, 1, 7, 8, 255, 256, 257, 511, 512, 513, 1000, 4096, 70000 bytes after the heap
  was dirtied with 0xff: lengths right, the count of 0xff bytes is about n / 256, so no byte is left unwritten.
- cj_json.zt: 50 hand-made truncated / malformed texts (`"abc`, `"\`, `"\u12`, lone `\`, `[`, `{"a":`, lone and
  half surrogates ..), every character prefix of a document with é, €, 😀, escapes and \u0000 (`prefixes ok=1`),
  1276 accepted mutations of 14 junk strings substituted / inserted at every position, the same for a document of
  null / true / false, writer strings of 0..329 control characters and of 0..329 NULs (output 2 + 6n bytes, the
  buffer doubles 256 -> 2048), 260 lists, nesting 1..600 with `json_pretty`: round trips equal, kept outputs intact
  (`corrupted=0`).
- cj_json_word.zt: N1 below.
- cj_json_deep.zt: a Json nested 100000 / 1000000 / 3000000 deep: building and dropping it is fine; `json_text` /
  `json_pretty` of it ends with `json.zt:534:5: stack overflow: more than 10000 nested calls` (exit 1, the language's
  recursion limit, not a crash).
- cj_sandbox_read.zt: macOS seatbelt profile built from `--allow-read` values with `"`, `\`, é, 😀 in the name (the
  read of the file under it works), a 4500-byte value of `é"\` repeated, 300 comma-separated paths, an empty item
  (rejected with exit 2): no crash.
- `zontan test std.json` 2 passed, `std.crypto` 9 passed, `std.sandbox` 13 passed (macOS arm64).

### N1 (not memory): `parse_json` aborts where the docs promise `Err` (json.zt 189, `read_word`)

`read_word` slices `byte_slice(r.text, r.at, r.at + byte_len(word))` to compare with `true` / `false` / `null`. When
the end of that slice (4 bytes, 5 for `false`) falls inside a multi-byte character, the checked `byte_slice` aborts
with `splits a multi-byte character` instead of the `Err("expected a value")` of every other bad value. Input:
`parse_json("n😀l")` (any text starting with `t`, `f` or `n` whose word-length-th byte is inside a character, e.g. a
remote body `[n😀ll]`). Probe: cj_json_word.zt prints `json.zt:189:34: byte_slice(0, 4) splits a multi-byte
character` and exits 1, optimized and `--no-opt`. A remote JSON body can stop a program that handles `Err` (DoS, no
memory effect). Fix: compare the bytes (a loop with `byte_at`) or check `byte_at` of each word byte before slicing.

## Verdicts: lib/std/crypto.zt (27 rows)

| line | enclosing fn | primitive | verdict |
|---|---|---|---|
| 42 | hex | new_str | safe: n = 2 * data.len() >= 0 (checked multiply); the next line's hex_encode writes all n bytes before `out` is returned |
| 43 | hex | hex_encode | safe: out from line 42 has capacity >= 2 * len(data), exactly the kernel's write size; reads only data[0, len); empty data writes nothing; probe cj_encoders sizes 0..139 (outputs equal to Python) |
| 54 | from_hex | new_str | safe: size = byte_len(text) >= 0 and size % 2 == 0 (line 53), so size / 2 is exact; written fully by hex_decode when it returns -1, dropped otherwise |
| 55 | from_hex | hex_decode | safe: even length (line 53) so the odd-tail over-read cannot happen; capacity(out) >= size / 2 = the kernel's total write; a bad byte returns its index >= 0 and `out` is dropped (line 59 takes the slow path); probe: every prefix / suffix / junk position in 88 texts, odd and even, empty, whitespace |
| 63 | base64 | new_str | safe: (len + 2) / 3 * 4 = E for url = 0, exact padded size; written fully by line 64 |
| 64 | base64 | base64_encode | safe: capacity(out) >= E = the kernel's write size for url = false (4 chars per started 3 bytes, pads written by the kernel); reads data[0, len); empty gives E = 0 |
| 73 | base64_url | new_str | safe: unpadded_size(n) = n / 3 * 4 + [0, 2, 3][n % 3] (line 690), the index n % 3 is in 0..2 because n >= 0, value = E for url = 1 |
| 74 | base64_url | base64_encode | safe: url = true writes exactly unpadded_size(n) bytes (no pad stores), capacity from line 73 |
| 91 | from_base64 | new_str | safe: end = byte_len(text) minus at most two trailing '=' (guards `end > 0` lines 84, 87), so end >= 0; `end % 4 != 1` (line 90) keeps the index of `decoded_size` (line 694) in 0..3 and the value >= 0 |
| 92 | from_base64 | base64_decode | safe: 0 <= end <= byte_len(text) (only ever decreased from it), end % 4 != 1 (line 90), capacity(out) >= decoded_size(end) = the kernel's write size including the last 2- or 3-char group and the word loop's 2 spill bytes; a byte outside both alphabets (middle '=', space, é ..) returns its index and the slow path runs; probe: all junk positions, 37 shapes, 16- and 17-char texts |
| 100 | constant_time_equal | equal_constant_time | safe: `a.len() == b.len() &&` short-circuits, so the kernel reads len(a) bytes of two buffers of that length; inline arguments are boxed first |
| 111 | random_bytes | new_str | safe: n >= 0 (line 108 fails first); every byte of [0, n) is written by the loop below before `out` returns (probe cj_random: heap dirtied with 0xff, 0 stale bytes) |
| 115 | random_bytes | sys_getrandom | safe: at < n (line 113) and count = min(n - at, 256) so at + count <= n <= capacity; count <= 256 so getentropy / getrandom neither fail for size nor return short; a negative result fails (line 117) before the buffer escapes |
| 313 | compress | new_str | safe: state.len() = 16 / 20 / 32 / 64 (initial_state, or an earlier out of the same size); the block kernel writes exactly S bytes |
| 315 | compress | md5_blocks | safe: S = 16, B = 64; count != 0 (line 307 returns first, the kernel loop is do-while); callers: keyed_state line 419 (at 0, count 1, masked is `padded_key` = exactly block bytes), digest_stream line 399 (tail is exactly block bytes) and line 402 (whole = (len - start) / block, start <= chunk.len() by the `min` on line 394, so at + count * B <= len) |
| 317 | compress | sha1_blocks | safe: S = 20 (16-byte vector + 4-byte word, both read and written), B = 64; same count / at facts as line 315 |
| 319 | compress | sha256_blocks | safe: S = 32, B = 64; same count / at facts as line 315 |
| 321 | compress | sha512_blocks | safe: S = 64, B = 128 (also the SHA-384 path: its IV is 64 bytes and `block_size` is 128); same count / at facts as line 315 |
| 344 | digest_rest | new_str | safe: state.len() = S as for line 313; the final kernel writes exactly S bytes |
| 346 | digest_rest | md5_final | safe: reads all len(data) bytes of the message / tail (whole blocks, then the < 64 tail through a 128-byte stack buffer: 0x80 at tail <= 63, bit length at bytes 56..63 of the last block, one or two blocks), S = 16 from state, writes 16; `total` only feeds the length field; probe cj_digests 0..299 bytes and 180 stream runs |
| 348 | digest_rest | sha1_final | safe: same as line 346 with S = 20, big-endian length |
| 350 | digest_rest | sha256_final | safe: same as line 346 with S = 32, big-endian length |
| 352 | digest_rest | sha512_final | safe: same with B = 128 (256-byte stack buffer, 16-byte length at the end), S = 64; SHA-384 slices 48 of the 64 afterwards |
| 732 | from_hex_slowly | new_str | safe: kept.len() even (line 729), so kept.len() / 2 >= 0 is exact; written fully by line 733 |
| 733 | from_hex_slowly | hex_decode | safe: `kept.join("")` has kept.len() bytes (each element passed `is_ascii_char`, one byte) so len(text) = 2 * size(out); every char is a hex digit so the kernel returns -1 and the `>= 0` branch is unreachable |
| 771 | from_base64_slowly | new_str | safe: kept.len() % 4 != 1 (line 768), so decoded_size is evaluated with an index 0..3 and gives a value >= 0 |
| 772 | from_base64_slowly | base64_decode | safe: end = kept.len() = byte_len(kept.join("")) (one ASCII char each), end % 4 != 1 (line 768), capacity from line 771; every kept char is in one of the two alphabets so the kernel returns -1 |

## Verdicts: lib/std/json.zt (26 rows)

| line | enclosing fn | primitive | verdict |
|---|---|---|---|
| 70 | written | new_str | safe: the constant 256 >= 0; the 256 uninitialised bytes never escape as text: line 72 shortens the length to out.at before `out.buffer` is returned |
| 72 | written | set_byte_len | safe: out.at <= byte_len(out.buffer) <= capacity because every `put` grows the buffer first (line 78) and `at` only advances by put_str's return; bytes 0..at were all written by put_str; the call only shrinks. Probe cj_json: NUL runs of 0..329 (output 2 + 6n bytes, three doublings), 260-item lists, depth-499 pretty output: round trips and neighbours intact |
| 79 | put | new_str | safe: max(end, 2 * byte_len(buffer)) >= end = out.at + byte_len(text) >= 0; the escapes that expand (\u0000 is 6 bytes) are counted because `put` receives the escaped piece, not the source text |
| 80 | put | put_str | safe: at 0, text is the old buffer of length L < end <= length(bigger) <= capacity(bigger) |
| 83 | put | put_str | safe: after the guard on line 78 out.at + byte_len(text) <= byte_len(out.buffer) <= capacity; an inline text stores 8 bytes only when at + 8 <= capacity (checked by the primitive) and otherwise copies exactly len bytes; the 8-byte store lands beyond the bytes written so far, which are all below `at` |
| 334 | read_str | scan_escape | safe: clamped primitive; start = r.at + 1 with r.at < len (read_value saw `"`, read_map checked QUOTE), end = byte_len(text); result in [start, end]; `r.at == end` returns Err (line 335) so byte_at on line 338 only runs with r.at < end. Truncated `"`, `"abc`, `"\`, `"\u12`, lone `\`: all Err (probe cj_json: 50 hand texts, every prefix, 1276 mutations) |
| 396 | byte_text | str_from_bytes | safe: `[b]` has one item, 0 <= 0 <= 1 <= 1; callers pass the constants 8 and 12 |
| 456 | utf8_text | str_from_bytes | safe: 0 and bytes.len() of the 1..4 item list built on the lines above, items 0..255 (code <= 0x10FFFF: a pair gives at most 65536 + 1023 * 1024 + 1023); no branch emits a surrogate (lone low surrogate and high without low are errors in read_unicode_escape), so the Str stays valid UTF-8 |
| 586 | write_quoted | scan_escape | safe: start 0, end = byte_len(text), clamped |
| 595 | write_quoted | scan_escape | safe: segment = at + 1 <= end because the loop guard on line 591 has at < end; clamped; the byte_slice cuts are at escape bytes, which are ASCII, so on character boundaries |
| 622 | test "raw_byte_slice outside the text is empty" | raw_byte_slice | safe: test block, total primitive; (0, 2) is inside both texts (>= 4 bytes) |
| 623 | test "raw_byte_slice outside the text is empty" | raw_byte_slice | safe: total primitive: end < start gives "" |
| 624 | test "raw_byte_slice outside the text is empty" | raw_byte_slice | safe: total primitive: end = n + 1 > len gives "" |
| 625 | test "raw_byte_slice outside the text is empty" | raw_byte_slice | safe: total primitive: start < 0 gives "" (unsigned compare) |
| 626 | test "raw_byte_slice outside the text is empty" | raw_byte_slice | safe: total primitive: end < 0 gives "" |
| 627 | test "raw_byte_slice outside the text is empty" | raw_byte_slice | safe: total primitive: (n, n) is the empty slice at the end |
| 628 | test "raw_byte_slice outside the text is empty" | raw_byte_slice | safe: total primitive: (0, n) is the whole text |
| 635 | test "scans clamp their bounds to the text" | scan_byte | safe: test block; (0, n) is inside |
| 636 | test "scans clamp their bounds to the text" | scan_byte | safe: clamped primitive: start -8 becomes 0, end n + 64 becomes n |
| 637 | test "scans clamp their bounds to the text" | scan_byte | safe: clamped primitive: byte 0 is absent, returns n |
| 638 | test "scans clamp their bounds to the text" | scan_byte | safe: clamped primitive: start after the quote, nothing found, returns n |
| 639 | test "scans clamp their bounds to the text" | ascii_range | safe: clamped primitive: (-8, n + 4096) is [0, n] |
| 640 | test "scans clamp their bounds to the text" | ascii_range | safe: clamped primitive: false because of the é, clamped to [0, 3] |
| 641 | test "scans clamp their bounds to the text" | ascii_range | safe: clamped primitive: end -1 becomes 0, an empty range is true without a read |
| 642 | test "scans clamp their bounds to the text" | scan_escape | safe: clamped primitive: start -8 becomes 0, end n + 64 becomes n |
| 643 | test "scans clamp their bounds to the text" | scan_escape | safe: clamped primitive: start after the quote, returns n |

## Verdicts: lib/std/sandbox.zt (22 rows)

Where the bytes come from: `std.sandbox` is an internal module (`is_internal_std`, compiler/program.zt:248), imported
only by lib/runtime.zt (lines 15-16), so user code cannot call it. The texts reaching `sbpl_string` are the paths
of the run policy (`--allow-read` / `--allow-write` / `--allow-run` values of whoever launches the program, or the
manifest `zontan build` embedded from those flags), the kernel's `F_GETPATH` answer through `canonical_path`
(runtime.zt ~6263; on a foreign file system it may hold bytes that are not UTF-8), and constants (service names, the
mDNSResponder socket, `localhost:port`). None comes from data the running program reads. The binary Strs of
`str_from_bytes` (ruleset attr, path rule, port rule, BPF program) are not valid UTF-8 by design; they are only
passed to the landlock / seccomp syscalls (runtime.zt 6102-6163) and dropped, never to a char decoder.

| line | enclosing fn | primitive | verdict |
|---|---|---|---|
| 101 | ruleset_attr | str_from_bytes | safe: (0, bytes.len()) of the list built by the loop above, items from `le_bytes` are 0..255 |
| 106 | path_rule | str_from_bytes | safe: the list is `le_bytes(rights, 8) + le_bytes(fd, 4)` = 12 items = PATH_RULE_BYTES, so 0 <= 0 <= 12 <= len |
| 111 | port_rule | str_from_bytes | safe: (0, bytes.len()) of `le_bytes(.., 8) + le_bytes(port, 8)` |
| 197 | sbpl_string | raw_byte_at | safe: loop guard `i in range(0, byte_len(text))` (an inline text is a register shift); the bytes are policy paths / constants as described above and the loop does not care about their encoding. Probe cj_sandbox_read: `--allow-read` values with `"`, `\`, é, 😀, a 4500-byte value and 300 paths under the macOS seatbelt layer, run and `--no-opt`: sandbox applied, no crash |
| 204 | sbpl_string | str_from_bytes | safe: (0, bytes.len()) of the list the loop built (opening quote, each byte of text with a `\` inserted before `"` and `\`, closing quote); the inserted bytes are ASCII placed before ASCII bytes, so a valid text stays valid UTF-8 |
| 357 | program_bytes | str_from_bytes | safe: (0, bytes.len()) of the list built per filter (2 + 2 + 4 bytes each) |
| 455 | test "seccomp program bytes are classic BPF instructions" | raw_byte_at | safe: test block; index 0 < byte_len = 8 * program.len() asserted on line 454, and the arm64 net program has 25 filters (200 bytes) |
| 456 | test "seccomp program bytes are classic BPF instructions" | raw_byte_at | safe: index 4 < 200 (same assert, line 454) |
| 457 | test "seccomp program bytes are classic BPF instructions" | raw_byte_at | safe: index 8 < 200 |
| 458 | test "seccomp program bytes are classic BPF instructions" | raw_byte_at | safe: index 10 < 200 |
| 459 | test "seccomp program bytes are classic BPF instructions" | raw_byte_at | safe: index 12 < 200 |
| 460 | test "seccomp program bytes are classic BPF instructions" | raw_byte_at | safe: index 15 < 200 |
| 461 | test "seccomp program bytes are classic BPF instructions" | raw_byte_at | safe: byte_len(bytes) - 2 = 198, inside because byte_len >= 2 (200) |
| 462 | test "seccomp program bytes are classic BPF instructions" | raw_byte_at | safe: byte_len(bytes) - 1 = 199, inside |
| 483 | test "landlock ruleset sizes follow the kernel ABI" | raw_byte_at | safe: ruleset_attr(4, true) is 16 bytes (asserted on line 481 for the same pure call), index 8 |
| 484 | test "landlock ruleset sizes follow the kernel ABI" | raw_byte_at | safe: ruleset_attr(4, false) has the same word count (the abi alone decides the length), 16 bytes, index 8 |
| 485 | test "landlock ruleset sizes follow the kernel ABI" | raw_byte_at | safe: ruleset_attr(6, false) is 24 bytes (asserted on line 482), index 16 |
| 491 | test "landlock rules are packed" | raw_byte_at | safe: path_rule(13, 7) is 12 bytes (asserted on line 490), index 0 |
| 492 | test "landlock rules are packed" | raw_byte_at | safe: same rule, index 8 < 12 |
| 495 | test "landlock rules are packed" | raw_byte_at | safe: port_rule(8080) is 16 bytes (asserted on line 494), index 0 |
| 496 | test "landlock rules are packed" | raw_byte_at | safe: same rule, index 8 < 16 |
| 497 | test "landlock rules are packed" | raw_byte_at | safe: same rule, index 9 < 16 |
