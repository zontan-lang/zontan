# Verdicts: lib/std/tls_crypto.zt (branch native-audit, line numbers of the tree at HEAD afd4947)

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

## Kernel contracts (replace the "see §3" cells of the note's contract table)

Re-issued 2026-12-12 (memory-safety stage 3 part 4, step 7 draft, written against 3133c58b of branch
`memsafe-s3p4`, step 5 still open): `gcm_aes_init`, `gcm_aes_data`, `gcm_aes_enc`, `gcm_aes_dec`, `gcm_aes_finish`,
`expand_key_asm` and `encrypt_block_asm` no longer exist. compiler/gcm_kernels.zt emits `gcm_kernel_seal`,
`gcm_kernel_open`, `gcm_kernel_check` and the two appending forms `gcm_kernel_seal_append` and `gcm_kernel_open_append`
(lib/native.zt, called from lib/std/tls_cipher.zt). Every call site row below that names a deleted kernel stands for
one of the new kernels at the same site (the key schedule, the product table, the counter block, the tag and the data
passes are inside `gcm_kernel_seal` / `gcm_kernel_open` now; `gcm_kernel_check` serves the tests), and its verdict is
"checked at the kernel entry": each call first runs an entry routine (compiler/rt.zt `emit_kernel_entry`, one per
kernel, `gcm_seal_entry`, `gcm_open_entry`, `gcm_seal_append_entry`, `gcm_open_append_entry`, `gcm_check_entry`) that
refuses before the kernel touches memory, so the argument the row derived from the caller's arithmetic is tested by
the callee. Line numbers stay those of the commit named in the title. The entries are final (step 5, 2026-12-12): each
kernel is preceded by an entry routine in compiler/rt.zt (`gcm_seal_entry`, `gcm_open_entry`, `gcm_check_entry`, `gcm_seal_append_entry`, `gcm_open_append_entry`); mutation results are in native-audit.md §7.

Source: compiler/gcm_kernels.zt (arm64 code) and the entries in compiler/rt.zt `gcm_entry`, `gcm_append_entry`,
`gcm_check_entry`. "Object" means the heap block of a `Bytes`; offsets are from the first data byte (object + 16); a
length word is the 8 bytes at object + 8. An inline argument is refused unless the kernel boxes it
(`gcm_inline_arguments`: `aad` and `src` for seal, `aad` for open, `a` and `b` for check); the key, the nonce, the
source of an open and every destination must be heap objects, and the entries test `INLINE_BIT` before they read a
length word. Not re-checked in this re-issue: the x86-64 and wasm statements of the original audit (no kernel on
x86-64, `crypto_kernels()` 0 there, `std.net` a build error on wasm).

| Kernel | Reads | Writes | Refused by the entry unless (a refusal aborts with a message, nothing is read or written) |
|---|---|---|---|
| `gcm_kernel_seal(key, nonce, aad, src, src_at, len, dst, dst_at)` | `key[0..16)` or `[0..32)`; `nonce[0..12)`; `aad` over its whole length (inline boxed); `src[src_at..src_at + len)` (inline boxed) | `dst[dst_at..dst_at + len + 16)`: the ciphertext and the tag; the schedule, the product table and the counter live in the kernel's own 640-byte frame | key length 16 or 32; nonce heap with length >= 12; 0 <= src_at <= length(src) and len <=u length(src) - src_at (a negative len is refused by the unsigned compare); dst writable (heap, not shared, text-kind bits cleared), dst_at <=u length(dst) and len + 16 <=u length(dst) - dst_at |
| `gcm_kernel_open(..)`, same arguments, returns 1 when the tag matches, 0 otherwise | `key`, `nonce`, `aad` as for seal; `src[src_at..src_at + len + 16)` (the ciphertext and the tag; `src` is not boxed) | `dst[dst_at..dst_at + len)` | key and nonce as for seal; `src` heap, src_at <=u length(src), length(src) - src_at >= 16 and len <=u length(src) - src_at - 16; dst writable, dst_at <=u length(dst) and len <=u length(dst) - dst_at |
| `gcm_kernel_seal_append(key, nonce, aad, src, src_at, len, dst)` | as seal | `dst[length(dst)..length(dst) + len + 16)`, then the length word becomes length + len + 16 | key, nonce and `src` as for seal; dst writable and len + 16 <=u capacity(dst) - length(dst) (`appended_room`): the entry sets dst_at to the length and raises the length before the kernel runs, so every byte below the new length is written |
| `gcm_kernel_open_append(..)`, same arguments, returns 1 or 0 | as open | `dst[length(dst)..length(dst) + len)`, the length raised as for seal_append | key, nonce and `src` as for open; dst writable and len <=u capacity(dst) - length(dst). A failed tag leaves the raised length over bytes the kernel wrote; the one call site, `gcm_open` in tls_cipher.zt, drops `out` and returns `None` on 0 (any other caller must do the same; in the step 5 tree `gcm_open` is the only caller in lib/std) |
| `gcm_kernel_check(op, key, a, b, out)`, returns an Int | by op: 0 expand the key (`key` only), 1 encrypt one block (`a[0..16)`), 2 natural product (`a[0..16)`, `b[0..16)`), 3 GCM product, 4 RBIT (`a[0..16)`), 5 lengths (the length words of `a` and `b`) | `out`: the schedule 176 (16-byte key) or 240 bytes (32-byte key) for op 0, 16 bytes for ops 1 to 4, for op 5 at most length(a) + length(b) bytes of `out` (the sum the entry bounds) | op in 0..5 (unsigned); key length 16 or 32; for ops 1 to 4 `a` heap with length >= 16 and, except RBIT and the encrypt op, `b` too; `out` writable with length >= the size above (op 5: out writable, length(a) <=u length(out), length(b) <=u length(out) - length(a)). Used only in `test` blocks and the test helper `checked_kernel` of tls_cipher.zt |

`put_le64(b, at, v)` stores 8 bytes at `b` + 16 + `at` (no length word touched); `put_range(dst, at, src, from, n)`
copies `n` bytes from `src` + 16 + `from` to `dst` + 16 + `at`, boxing an inline `src` into `box_a` first (`dst` is never
boxed, `new_str` always returns a heap block). `put_be64` is not called in this file.

## Header

Call sites (one row per occurrence, 44 rows): new_str 15, put_le64 11, put_range 7, encrypt_block_asm 3,
gcm_aes_finish 2, gcm_aes_data 2, expand_key_asm 1, gcm_aes_init 1, gcm_aes_enc 1, gcm_aes_dec 1, put_be64 0.
All 44 resolve to the `std.native` import (L3): the file declares no function or parameter named like any of them.
Of the rows, 11 are in test blocks and test helpers (L2486-L2550, L3107); the other 33 are reachable from the
TLS record layer or from the RSA signature verification code. Memory-free calls in the file, no row: fail 20,
crypto_kernels 2, mul_high 1, set_dit 1, clear_dit 1.

Result: no hole. Every row is safe by a loop guard or a length checked in the same function, by a caller fact named in
the row, or by a fixed size. `std.crypto` exposes no AEAD (it has no `aes_gcm` / `chacha` function, and `std.tls_crypto`
is internal: E0204), so the only public route into these sites is `std.net` `connect_tls` / `https` (tls.zt record
layer), and the peer-controlled lengths are all bounded before a kernel runs:

- The record length `n` is 0..16640 (TLS 1.3) or 0..18432 (TLS 1.2) (tls.zt L1421) and the whole record is in
  `raw` (`read_from_until`, L1425) before `decrypt` (L1432).
- A ciphertext shorter than the tag never reaches a kernel: `chacha20_poly1305_open` returns None for sealed.len() < 16
  (L142), `aes_gcm_open` (L165) and `aes_gcm_open_range` (L176) the same, `open_tls12` for sealed_len < 16 (tls.zt L1265,
  after taking off the 5-byte header and the 8-byte explicit nonce). A ciphertext of exactly 16 bytes has `end = 0`: the
  decrypt kernel is skipped (L1573) and `new_str(0)` is returned.
- The AAD is built by tls.zt from fixed parts (5 bytes TLS 1.3, 13 bytes TLS 1.2) and `gcm_aes_data` reads its own length
  word, so any AAD length is in bounds; the nonce is 12 bytes (`check_aes_gcm_sizes` / `check_aead_sizes` at the top of
  every pub entry) and the key 16 or 32.
- The write side: `write_record_locked` (tls.zt L1556) cuts at most 16384 bytes with `from + count <= data.len()` and
  `count >= 1`, and `sealed_record_tls12` / `sealed_record_tls13` / `seal_record` allocate exactly header + body + 16.

Two kernel facts the old contract text missed and that these call sites rely on: `gcm_aes_enc` stores a full last
block (up to 15 zero bytes past `dst_at + len`, inside the 16 tag bytes that always follow) and `gcm_aes_dec` loads a
full last block (up to 15 bytes past `src_at + len`, inside the tag). An interface that calls them with no tag room
after the text would over-write / over-read; the only callers here keep the tag there. The pub entries
`aes_gcm_seal_in_place` and `aes_gcm_open_range` do not check `at` / `len` against the buffer themselves (the open path
does through the checked tag slice L1563, the in-place seal does not); their safety is the construction of the two
callers in tls.zt (L1286, L1307, L289, L1270). That is an internal-API note, not a user-reachable case.

Paths not run on this host: the generic AES-GCM branch (`supports_aes_gcm()` false: x86-64, arm64 without AES/PMULL;
rows 1388 and 1527) is read, not run; `gcm_seal_generic` is the reference the tests compare the kernel against for
3 key sizes x 21 lengths x 8 AAD lengths (L2554), and the same put_range shape runs in the always-generic ChaCha
path (tls.zt L1281).

Probes (macOS arm64, kernel path, `ZONTAN_CACHE=$HOME/.cache/zontan-audit-tlsc`, run and `--no-opt`, no `std.native` import):

- `probes/tls_sizes.zt` against the Go fixture of tests/tls (built with fixture/build.sh into the audit cache): 116
  sizes (0..79, 111-114, 127-130, 143-146, 255-258, 271-274, 511-514, 4095-4098, 16383-16386, 1000, 5000, 16400, 33000)
  echoed through `echo.localhost` (TLS 1.3, `write_bytes` / `read_bytes`) and POSTed through `tls12`, `tls12-aes256`,
  `tls12-chacha` (TLS 1.2 GCM-128, GCM-256, ChaCha20): 0 of 116 differ on every host, exit 0, identical on `--no-opt`.
  This runs `gcm_aes_enc` / `gcm_aes_dec` / `gcm_aes_data` / `gcm_aes_finish` over every residue mod 16 and the 128-byte
  group boundary, both ways (the client seals the request, the server seals the response).
- `probes/tls_junk.zt` with `probes/tls_junk_server.py` (Python 3.13 / OpenSSL 3 server; it completes the handshake, then
  writes one raw application_data record of `n` random bytes with `socket.socket.sendall` below the TLS layer): TLS 1.3
  (client offers AES-128-GCM first) n = 0, 1, 2, 15, 16, 17, 18, 31, 32, 33, 63, 64, 65, 100, 127, 128, 129, 144, 145,
  159, 160, 161, 255, 256, 257, 1000, 16639, 16640: all 28 give `BadResponse(... TLS record failed authentication)`;
  16641, 18432, 18433 give `TLS record of N bytes is over the limit`. TLS 1.2 with ECDHE-ECDSA-AES128-GCM-SHA256,
  -AES256-GCM-SHA384 and -CHACHA20-POLY1305, n = 0, 1, 7, 8, 9, 15, 16, 17, 23, 24, 25, 26, 31, 39, 40, 41, 42, 135, 136,
  137, 152, 153, 168, 169, 170, 264, 265, 1000, 16639, 16640, 18432: all 31 fail authentication, 18433 is over the limit.
  Exit 0 and identical output on `--no-opt` for every run; the server log stayed empty.
- `zontan test std.tls_crypto` (23 tests, includes the AES kernel / in-place guard-byte / open-range tests): 23 passed.

| line | enclosing fn | primitive | verdict |
|---|---|---|---|
| 794 | xor_key_stream_blocks_generic | new_str | safe: `end` is `full` = end - end % 64 (L763) or 64 (L769), the only two callers (L764, L769); end >= 0 because it comes from plaintext.len(), sealed.len() - 16 (open rejects len < 16 at L142) or 32; the loop L797-L875 writes every byte of [0, end) (eight `put_le64` per 64-byte block), so no uninitialised byte escapes |
| 865 | xor_key_stream_blocks_generic | put_le64 | safe: loop guard `at < end` (L797) with end a multiple of 64 gives at + 64 <= end; this store is at at + 0..8 of dst = new_str(end) (L794) |
| 866 | xor_key_stream_blocks_generic | put_le64 | safe: as L865, at + 8..16 |
| 867 | xor_key_stream_blocks_generic | put_le64 | safe: as L865, at + 16..24 |
| 868 | xor_key_stream_blocks_generic | put_le64 | safe: as L865, at + 24..32 |
| 869 | xor_key_stream_blocks_generic | put_le64 | safe: as L865, at + 32..40 |
| 870 | xor_key_stream_blocks_generic | put_le64 | safe: as L865, at + 40..48 |
| 871 | xor_key_stream_blocks_generic | put_le64 | safe: as L865, at + 48..56 |
| 872 | xor_key_stream_blocks_generic | put_le64 | safe: as L865, at + 56..64 <= end |
| 1369 | aes_ct64_ctr_run | new_str | safe: len is 16 (L1592, L1593, L1599, L1600, test L2446), plaintext.len() (L1594) or end = sealed.len() - 16 (L1606; `gcm_open_generic` is reached from `gcm_open` L1550 after aes_gcm_open's L165 check and from `gcm_open_range` L1557 after L176), all >= 0; the loop L1372-L1397 writes all len bytes (`put_le64` for whole 64-byte blocks, checked `out[i]` stores for the tail) |
| 1388 | aes_ct64_ctr_run | put_le64 | safe: only under `len - at >= 64` (L1386), so at + 8 * i + 8 <= at + 64 <= len for i in 0..8, and out = new_str(len) (L1369) |
| 1504 | encryption_key_schedule | new_str | safe: 16 * (rounds + 1) with rounds in {10, 12, 14} from `aes_rounds` (L1499) is 176 / 208 / 240, and `expand_key_asm` (L1505) writes exactly that many bytes |
| 1505 | encryption_key_schedule | expand_key_asm | safe: rounds = `aes_rounds(key)` is 10 for a 16-byte key, 12 for 24, 14 otherwise; every pub entry that reaches here (`aes_gcm_seal` L148, `aes_gcm_seal_in_place` L156, `aes_gcm_open` L163, `aes_gcm_open_range` L174) runs `check_aes_gcm_sizes` first, so len(key) is 16 or 32 (the tests also pass 24): the kernel's 16 / 24 / 32-byte read of `key` and 176 / 208 / 240-byte write of `enc` (L1504, same rounds) are in bounds |
| 1510 | init_gcm | new_str | safe: constant 256; `gcm_aes_init` (L1511) writes exactly [0, 256) |
| 1511 | init_gcm | gcm_aes_init | safe: `product_table` is the 256-byte block of L1510 and `ks` is `enc` from `encryption_key_schedule`, 176 / 208 / 240 bytes long, so the length-word-selected read (176 / 208 / 240) is exactly len(enc); init_gcm is called only with that `enc` (L1531, L1560) |
| 1519 | gcm_seal | new_str | safe: plaintext.len() + 16 >= 16; `gcm_seal_into` (L1520) writes [0, 16 * ceil(len / 16)) with `gcm_aes_enc` (guard L1540) and [len, len + 16) with the two `put_le64` of L1544-L1545, so every byte is written before `out` is returned |
| 1527 | gcm_seal_into | put_range | safe (read, not run: generic path only on targets without the AES kernels): `sealed` = `gcm_seal_generic(..)` has length len + 16 (ciphertext + tag), from = 0 and n = sealed.len(); the destination room dst_at + len + 16 <= dst.len() is the caller fact named at L1541; the `src.slice(src_at, src_at + len)` at L1526 is a checked slice |
| 1534 | gcm_seal_into | new_str | safe: constant 16; `encrypt_block_asm` (L1535) writes all 16 |
| 1535 | gcm_seal_into | encrypt_block_asm | safe: rounds = `aes_rounds(key)` and `enc` = `encryption_key_schedule(key)` agree (176 / 208 / 240 bytes for 10 / 12 / 14); `src` = `counter` = nonce + 4 bytes = 16 bytes (the nonce is 12 by `check_aes_gcm_sizes`; the tests pass 12 too); `dst` = tag_mask is 16 bytes (L1534); all three are heap blocks (>= 16 bytes) |
| 1537 | gcm_seal_into | new_str | safe: constant 16; `gcm_aes_data` (L1538) writes all 16 (zeros for an empty AAD) |
| 1538 | gcm_seal_into | gcm_aes_data | safe: the kernel reads exactly len(data) bytes from the length word, so any AAD is in bounds (an inline AAD such as the 5-byte TLS 1.3 header is boxed by codegen); `product_table` 256 bytes (init_gcm), `tag_out` 16 bytes (L1537) |
| 1541 | gcm_seal_into | gcm_aes_enc | safe: guard `len > 0` (L1540); reads src[src_at, src_at + len) and writes dst[dst_at, dst_at + 16 * ceil(len / 16)), which is below dst_at + len + 16 <= dst.len(): callers are `gcm_seal` (dst = new_str(len + 16), at 0, src = plaintext, len = plaintext.len()), `aes_gcm_seal_in_place` from tls.zt `sealed_record_tls12` L1286 (record = new_str(body_at + count + 16), at = body_at, len = count, body written by put_range L1285) and `seal_record` L1307 (record = new_str(5 + inner + 16), at 5, len = inner, body written by L1294-L1295); ctr = counter (16 bytes), tag = tag_out (16), ks = enc, table 256; probes tls_sizes.zt (all residues, both directions) agree |
| 1543 | gcm_seal_into | gcm_aes_finish | safe: `product_table` 256 bytes, `tag_mask` and `tag_out` 16 bytes each (L1534, L1537); plen / dlen are numbers |
| 1544 | gcm_seal_into | put_le64 | safe: dst_at + len + 8 <= dst_at + len + 16 <= dst.len() (same caller fact as L1541: the 16 tag bytes follow the text in every dst); `le64(tag_out, 0)` is a checked read of 16 bytes |
| 1545 | gcm_seal_into | put_le64 | safe: dst_at + len + 16 <= dst.len() (as L1544); `le64(tag_out, 8)` checked |
| 1566 | gcm_open_range | new_str | safe: constant 16; `encrypt_block_asm` (L1567) writes all 16 |
| 1567 | gcm_open_range | encrypt_block_asm | safe: as L1535 (same `enc`, same `counter`, 16-byte `tag_mask`) |
| 1569 | gcm_open_range | new_str | safe: constant 16; `gcm_aes_data` (L1570) writes all 16 |
| 1570 | gcm_open_range | gcm_aes_data | safe: as L1538 (any AAD length, `table` 256, `expected_tag` 16) |
| 1572 | gcm_open_range | new_str | safe: end = len - 16 >= 0 because both entries check len >= 16 first (`aes_gcm_open` L165 with len = ciphertext.len(), `aes_gcm_open_range` L176); `gcm_aes_dec` writes all of [0, end) when end > 0 (guard L1573); end = 0 allocates an empty block with nothing to fill |
| 1574 | gcm_open_range | gcm_aes_dec | safe: guard `end > 0` (L1573); reads src[at, at + 16 * ceil(end / 16)), at most at + end + 15 < at + len, and the checked tag slice at L1563 proves at + len <= ciphertext.len() (the tag follows the last partial block) and at + end >= 0; `out` is exactly end bytes and the kernel writes exactly end bytes at dst_at 0; `ciphertext` has len >= 17 so it is a heap block (dec does not box src); callers pass `raw` with raw.len() >= 5 + n (tls.zt L1425 before decrypt L1432) and at = 5 (L1225) or 13 (`open_tls12` L1270), len = n or n - 8 >= 16, so at >= 0; probes tls_junk.zt (n = 17..16640, TLS 1.3 and 1.2, 3 suites) and tls_sizes.zt (valid records) agree |
| 1576 | gcm_open_range | gcm_aes_finish | safe: as L1543 (`product_table` 256, `tag_mask` and `expected_tag` 16) |
| 1667 | zero_bytes | new_str | safe: count >= 0 (callers: `nat_bytes` L1719 with `modulus_size` = (bit_len + 7) / 8, `pkcs1v15_construct_em` L2133 with k checked >= prefix.len() + hashed.len() + 11 at L2130, constants 4 (L2182) and 8 (L2260), test sizes); the loop L1668 writes every byte (`out[i] = 0`, checked) before return; the size is at most the peer certificate's RSA modulus length, bounded by the handshake message |
| 2486 | test "AES kernels FIPS 197 appendix C.1 to C.3" | new_str | safe: constant 16; written entirely by `encrypt_block_asm` (L2487) |
| 2487 | test "AES kernels FIPS 197 appendix C.1 to C.3" | encrypt_block_asm | safe: key = key32.slice(0, 16 + 8 * k) for k in 0..3 (16 / 24 / 32 bytes), rounds and schedule from the same key (as L1535), `block` is a 16-byte vector, `out` 16 bytes |
| 2506 | sealed_in_place (test helper) | new_str | safe: at + plaintext.len() + 16 + 3; [0, at) by put_range L2507, [at, at + len) by L2508, the tag [at + len, at + len + 16) by `aes_gcm_seal_in_place` (L2510), the last 3 by L2509, so every byte is written before `buffer` is read |
| 2507 | sealed_in_place (test helper) | put_range | safe: `guard` = generated(at, 5) has exactly `at` bytes, n = at, dst offset 0, at <= buffer.len() |
| 2508 | sealed_in_place (test helper) | put_range | safe: dst offset at, n = plaintext.len(), at + n <= buffer.len() - 19; from 0, n = plaintext.len() |
| 2509 | sealed_in_place (test helper) | put_range | safe: dst offset at + len + 16 with n = 3 ends at buffer.len(); `b"end"` is 3 bytes (inline, boxed by codegen) |
| 2546 | test "put_range copies a range at an offset" | new_str | safe: constant 12; the first put_range (L2547) writes all 12 |
| 2547 | test "put_range copies a range at an offset" | put_range | safe: 12 bytes from a 12-byte literal into a 12-byte block at offset 0 |
| 2548 | test "put_range copies a range at an offset" | put_range | safe: at 2 + n 5 = 7 <= 12 and from 3 + n 5 = 8 <= 10 (the literal `0123456789`) |
| 2550 | test "put_range copies a range at an offset" | put_range | safe: n = 0, nothing is copied (at 11 <= 12, from 1 <= 3) |
| 3107 | test "bench (runs only with ZONTAN_TLS_BENCH=<megabytes>)" | new_str | safe for memory: megabytes * 1_048_576 is checked for overflow and a size no heap holds aborts in the allocator; the bytes stay uninitialised and are used only as benchmark plaintext inside the test (never printed or sent); test blocks are not compiled into user programs |
