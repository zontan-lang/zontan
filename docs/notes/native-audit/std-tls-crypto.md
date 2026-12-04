# Verdicts: lib/std/tls_crypto.zt (branch native-audit, line numbers of the tree at HEAD afd4947)

## Kernel contracts (replace the "see §3" cells of the note's contract table)

Source: compiler/aead_kernels.zt (arm64 code), argument shuffling in compiler/codegen.zt `aead_kernel_code`
(~L6023). "Object" means the heap block of a `Bytes`; offsets are from the first data byte (object + 16); a length
word is the 8 bytes at object + 8. Only the second argument of `gcm_aes_data` and the third of `gcm_aes_enc` are
boxed when inline (`short_input_argument`); every other pointer argument is dereferenced as a heap object, so it
must not be an inline value (7 bytes or fewer). x86-64: no kernel exists (`aead_kernel_code` emits
`missing_kernel_abort`) and `crypto_kernels()` is 0 there, so `supports_aes_gcm()` is false and tls_crypto takes the
generic path; arm64 Linux uses the kernels when AT_HWCAP has AES + PMULL; macOS arm64 always (constant 0x1200079).
wasm: `wasm_codegen.zt` has no case for any of them (nor for `put_le64` / `put_range`); programs that use `std.net`
are a build error there (docs/tls.md L90).

| Kernel | Reads | Writes | Precondition at the call site |
|---|---|---|---|
| `expand_key_asm(rounds, key, enc)` | `key[0..16)` / `[0..24)` / `[0..32)` for rounds 10 / 12 / 14 (bit 1 of rounds clear selects 192, bits 1 and 2 set selects 256, anything else the 128 path); no length word | `enc[0..16 * (rounds + 1))` = 176 / 208 / 240 bytes; no length word | rounds in {10, 12, 14} (11 and 13 write 192 / 224 bytes, 0 or less never ends); len(key) >= 16 / 24 / 32; capacity(enc) >= 16 * (rounds + 1) |
| `encrypt_block_asm(rounds, enc, dst, src)` | `enc[0..176)` if rounds < 12 (signed), `[0..208)` if rounds == 12, `[0..240)` if rounds > 12; `src[0..16)` | `dst[0..16)` | len(enc) >= the size above, len(src) >= 16, capacity(dst) >= 16; no boxing, all three heap |
| `gcm_aes_init(table, ks)` | the length word of `ks`; `ks[0..176)`, plus `[176..208)` if bit 4 of len(ks) / 4 is set, plus `[208..240)` if bits 4 and 3 are set | `table[0..256)` | capacity(table) >= 256; len(ks) in {176, 208, 240} (then exactly len(ks) bytes are read; any len(ks) < 176 over-reads) |
| `gcm_aes_data(table, data, tag)` | the length word of `data`, then exactly `data[0..len)` (128-byte groups, 16-byte blocks, a byte-wise tail, 13 bytes in one 8 + 4 + 1 step); `table[224..256)`, or `table[0..256)` when len >= 128; nothing but the length word for len = 0 | `tag[0..16)` (zeros for len = 0) | capacity(table) >= 256, capacity(tag) >= 16; `data` of any length, inline is boxed |
| `gcm_aes_enc(table, dst, src, src_len, ctr, tag, ks, dst_at, src_at)` | `src[src_at..src_at + src_len)` exactly (tail loaded by 8 / 4 / 2 / 1-byte loads); `ctr[0..16)`; `tag[0..16)`; the length word of `ks` and `ks[0..176/208/240)` as in `gcm_aes_init`; `table[224..256)` or `[0..256)` when src_len >= 128 | `dst[dst_at..dst_at + 16 * ceil(src_len / 16))`: the last partial block is stored as a full 16-byte block whose bytes past src_len are zero, so up to 15 bytes past dst_at + src_len are overwritten; `tag[0..16)` | src_len >= 1 (every call site guards it); src_at + src_len <= len(src); capacity(dst) >= dst_at + 16 * ceil(src_len / 16); ctr, tag >= 16 bytes; len(ks) in {176, 208, 240}; src may be inline (boxed), dst, ctr, tag, ks, table may not |
| `gcm_aes_dec(...)`, same arguments | `src[src_at..src_at + 16 * ceil(src_len / 16))`: the last partial block is loaded as a full 16-byte block, up to 15 bytes past src_at + src_len; `ctr`, `tag`, `ks`, `table` as in `gcm_aes_enc` | `dst[dst_at..dst_at + src_len)` exactly (8 / 4 / 2 / 1-byte tail stores); `tag[0..16)` | src_len >= 1; src_at + 16 * ceil(src_len / 16) <= len(src); capacity(dst) >= dst_at + src_len; src is not boxed, so it must be a heap object (len > 7); the rest as for enc |
| `gcm_aes_finish(table, tag_mask, tag, plen, dlen)` | `table[224..256)`, `tag_mask[0..16)`, `tag[0..16)` | `tag[0..16)` | capacity(table) >= 256, tag_mask and tag >= 16 bytes; plen and dlen are only shifted left by 3 into the length block, no memory |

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
