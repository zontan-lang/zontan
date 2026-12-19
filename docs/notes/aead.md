# std.crypto: AEAD (AES-GCM, ChaCha20-Poly1305)

Status: APPROVED by the user 2026-11-29 (§1 API and §2 nonce rule; branch `aead` from main 77f7b18). Gap row 11 of
[goals](../goals.md#general-purpose-coverage), shape S17 of [shapes](../shapes.md).

Why: a program cannot encrypt a file or a message from std. Both ciphers exist, tested against RFC 8439, the GCM
specification and Wycheproof, but only `std.tls` can import them (`std.tls_crypto`, [crypto](../crypto.md) "Where"),
and their signatures take the nonce from the caller, which is the argument that breaks AEAD when repeated.

## Decisions at a glance

Each point was decided for agents; the reason is in the section named.

| Question | Decision |
|---|---|
| Home | `std.crypto`, six functions, no new public module (§1, §6) |
| Nonce rule | `seal` takes no nonce: std draws 12 random bytes per call and puts them first in the output (§2) |
| Layout | One for both ciphers and every function: `nonce (12) + ciphertext + tag (16)`, the layout of Go's `cipher.NewGCMWithRandomNonce` (§2) |
| Caller-chosen nonce | One function per cipher with the hazard in its name, `*_seal_with_nonce`; `open` needs no twin (§3) |
| Counter type | Rejected: a counter is safe only while its state outlives the process (§2) |
| Shape | Free functions that take the key, as `hmac_sha256` does; no cipher value (§4) |
| Failure of `open` | `Option[Bytes]`: `None` for every reason, never which one (§1) |
| Wrong key or nonce length | Abort with the lengths found, as `pbkdf2_sha256` does for its arguments (§1) |
| Keys | AES 16, 24 or 32 bytes; ChaCha20 32 bytes. Nonce 12 bytes, tag 16 bytes, no other sizes (§1) |
| Passwords | No `seal_with_password`: `pbkdf2_sha256` gives the key, the doc topic carries the four-line recipe (§5) |
| Large data | In memory, as every `Bytes` function today; chunked streams are a later item (§5) |
| Proof for S17 | Eval task `038-vault` and `doc std.crypto` (§8) |

## 1. API

```
import std.crypto (aes_gcm_seal, aes_gcm_open, random_bytes)

pub fn aes_gcm_seal(key: Bytes, plaintext: Bytes, aad: Bytes) -> Bytes uses rand
pub fn aes_gcm_open(key: Bytes, sealed: Bytes, aad: Bytes) -> Option[Bytes]
pub fn aes_gcm_seal_with_nonce(key: Bytes, nonce: Bytes, plaintext: Bytes, aad: Bytes) -> Bytes

pub fn chacha20_poly1305_seal(key: Bytes, plaintext: Bytes, aad: Bytes) -> Bytes uses rand
pub fn chacha20_poly1305_open(key: Bytes, sealed: Bytes, aad: Bytes) -> Option[Bytes]
pub fn chacha20_poly1305_seal_with_nonce(key: Bytes, nonce: Bytes, plaintext: Bytes, aad: Bytes) -> Bytes
```

Rules:

- `sealed` is always `nonce (12 bytes) + ciphertext + tag (16 bytes)`, so `sealed.len()` is `plaintext.len() + 28`.
  Whatever a `seal` function returns, the `open` of the same cipher reads with the same key and `aad`.
- `aad` is data that is authenticated but not encrypted (a header, a file name, a version). It is a required
  argument; a caller without any passes `b""`. `open` needs the same bytes.
- `open` answers `None` when the key, the `aad` or any byte of `sealed` is not what `seal` had, and when `sealed` is
  shorter than 28 bytes. One answer for every cause: the caller's message is its own (`.ok_or("wrong password or
  damaged file")?`), as with `to_text`. The tag is compared in constant time and no plaintext byte is returned
  before it matches.
- A key of the wrong length, and a `nonce` that is not 12 bytes, abort with the lengths found: `aes_gcm needs a 16-,
  24- or 32-byte key, found 31`. A program that takes its key from outside checks `key.len()` first when it wants an
  `Err`.
- The plaintext is `Bytes` only; `to_bytes(text)` and `to_text(bytes)` copy nothing ([bytes](../bytes.md)). The `Str`
  twins of the hash functions are picked by the first argument, which here is the key.
- A message above the cipher's limit aborts (AES-GCM 2^36 - 32 bytes, ChaCha20-Poly1305 2^38 - 64 bytes).

S17, whole:

```
fn encrypt_file(path: Str, key: Bytes) -> Result[Unit, Str] uses fs, rand {
    let plain = read_bytes(path).map_err(fn(e) { "${path}: ${e}" })?
    write_bytes(path + ".enc", aes_gcm_seal(key, plain, b"")).map_err(fn(e) { "${path}.enc: ${e}" })
}

fn decrypt_file(path: Str, key: Bytes) -> Result[Bytes, Str] uses fs {
    let sealed = read_bytes(path).map_err(fn(e) { "${path}: ${e}" })?
    aes_gcm_open(key, sealed, b"").ok_or("${path}: wrong key or damaged file")
}
```

## 2. The nonce rule

**Chosen: the library draws the nonce.** `seal` has no nonce argument; it reads 12 bytes from `random_bytes` (the
OS generator, which `seed_random` does not touch) and writes them in front of the ciphertext. Reuse cannot be
written: there is nothing to pass twice, nothing to store, and nothing to keep in step between the two sides.

- The price is `uses rand` on `seal` and on its callers. It is the honest signature: two seals of one message
  differ. `open` and `*_seal_with_nonce` stay pure.
- The layout is the common one: Go's `cipher.NewGCMWithRandomNonce` (Go 1.24) writes exactly it, and most recipes for
  Python's `AESGCM`, Java and WebCrypto prepend the nonce to `ciphertext + tag`. Data from a tool that keeps the
  parts apart opens after one concatenation, `aes_gcm_open(key, nonce + ciphertext + tag, aad)`; data for such a
  tool is three slices of `sealed`.
- The limit, stated in the doc topic: random 96-bit nonces allow 2^32 (about 4 billion) messages under one key
  (NIST SP 800-38D §8.3); a program that seals more derives a new key first. S17's programs are far below it.

Rejected:

- **A counter type** (`Sealer { key, next }`, each seal takes the next number). A counter is safe only while its
  state outlives the process: the programs of S17 run again tomorrow with the same key and a counter that starts at
  0 again, which is the reuse the rule is there to prevent, written by following the API. Saving the counter is a
  file, a lock and a crash window that std would hand to every caller. It also makes `seal` take `mut` state where
  the random nonce takes nothing. Counters are right where the key is new for each session (TLS records); such
  protocols name their own nonce and use §3.
- **A `Nonce` type that only std can build.** One more type and conversion in every program to guard a case §3
  already names; a `Nonce` read back from a file would need a constructor from bytes, which reopens the hole.
- **XChaCha20-Poly1305** (192-bit nonces, no 2^32 limit): its specification is an expired draft, not an RFC
  ([sources](../sources.md) wants a standard to build from). Trigger: a program that must seal more than 2^32
  messages under one key, or the draft becoming an RFC.
- **AES-GCM-SIV** (RFC 8452): tolerates a repeated nonce, but nothing else reads it, and S17 names GCM.

## 3. A nonce given by the caller

Sealing with a chosen nonce is needed in two places: a protocol that prescribes its nonces (a record number under
a session key, as TLS, Noise and age's stream do), and output that must be the same on every run (published test
vectors). Leaving it out would make those programs impossible from std, so it exists, under a name that says what
the caller has taken on: `aes_gcm_seal_with_nonce(key, nonce, plaintext, aad)`.

- It returns the same layout, its `nonce` in front, so there is one `open` and one rule. A protocol that does not
  send the nonce drops it (`sealed.slice(12, sealed.len())`) and puts it back to open (`open(key, nonce + received,
  aad)`).
- The doc topic gives the contract in one line: a (key, nonce) pair seals one message, ever; a second message under
  the same pair gives away the XOR of the two plaintexts and lets an attacker forge. Use `seal` unless a protocol
  names the nonce.
- `open` has no `_with_nonce` twin: reading a nonce cannot repeat one.

The two arities keep a wrong guess loud: four arguments to `aes_gcm_seal`, or three to `aes_gcm_seal_with_nonce`,
do not compile. The mistake that does compile is `aes_gcm_seal(key, nonce, plaintext)` by a writer who meant
(nonce, plaintext) and left `aad` out; the first round trip through `open` answers `None`. The checker's hints
(`check.zt`, as for `std.postgres`) point the names an agent may try first (`encrypt`, `decrypt`, `aes_256_gcm`,
`std.aead`, `std.cipher`) at these six.

## 4. Free functions, not a cipher value

`aes_gcm_seal(key, ...)` expands the key on every call, as `hmac_sha256(key, ...)` does. A value built once
(`let cipher = aes_gcm(key)`) would save that work for a program that seals many small messages, at the price of a
type, a constructor and a second way to write each call. S17 seals files and blobs, where the key schedule is noise
beside the data and beside the 0.2 s of `pbkdf2_sha256`. If the 1 KiB row of §7 misses, the remedy is inside std (a
schedule kept for the last key), with no change to this API ([direction](../direction.md) §6.5).

## 5. Left out

- **`seal_with_password`.** It would fix a salt size, an iteration count and a file layout that only Zontan reads.
  The recipe is four lines in the doc topic: `salt = random_bytes(16)`, `key = pbkdf2_sha256(password, salt,
  600_000, 32)`, write `salt + aes_gcm_seal(key, plain, b"")`; to open, split the first 16 bytes off.
- **Streams.** A file larger than memory needs a chunked construction (a nonce and a tag per chunk, a last-chunk
  mark). Trigger: the first shape that encrypts data it cannot hold, together with body streaming in `std.net`.
- **Other sizes.** Nonces other than 12 bytes and tags shorter than 16 exist in old GCM data; Go keeps them behind
  separate constructors. Not offered; the doc topic says so.
- **AES-CBC, AES-CTR, raw ChaCha20.** Unauthenticated modes are not S17 and are how the bug class this row avoids
  gets written.
- **wasm and web targets**: no `Bytes` there, as for the rest of std.crypto.

## 6. Where the code lives

`std.tls_crypto` imports `std.crypto` (hashes, HMAC), and modules cannot import each other in a cycle, so
`std.crypto` cannot call into it as it is.

- The AEAD code (ChaCha20, Poly1305, bitsliced AES, GHASH, GCM mode, the kernel dispatch, with their tests) moves
  unchanged into a new internal module `std.tls_aead`, which imports `std.native` only (`equal_constant_time` in
  place of `constant_time_equal`). The `std.tls*` import rule (capabilities H1) already covers the name.
- `std.crypto` imports it and adds the six public functions: thin wrappers that draw or check the nonce and seal at
  offset 12 of the output buffer (`gcm_seal_into`), so the layout costs no copy on the kernel path. `open` uses the
  range form, also without a copy.
- `std.tls_crypto` and `std.tls` import the same internal entries (the caller-nonce, in-place and range forms),
  renamed where a public name takes theirs. Those stay internal: TLS speed does not depend on this row.
- AES-192 (24-byte keys) is enabled with its Wycheproof cases on both paths; TLS never asked for it.
- The moved file joins `tools/third_party_files.txt` and the inventory of [sources](../sources.md) §10.3 until S4
  replaces the ports; S4 and S5 change bodies behind these six signatures, not the signatures.

Rejected: a public `std.aead` that imports `std.tls_crypto` (no code moves, but encryption would sit outside the
module an agent looks in, and the password recipe would need two import lines); moving the code into `crypto.zt`
itself (the in-place and range forms TLS needs would become public API).

## 7. Checks and bars

Correctness:

- RFC 8439 §2.8.2 and the GCM specification cases through `*_seal_with_nonce`; Wycheproof (12-byte nonces, AES-128,
  192, 256, ChaCha20-Poly1305) through the public `open`, kernels and reference path both.
- Properties: `open(seal(m)) == Some(m)`; any flipped bit of `sealed`, a wrong key and a wrong `aad` give `None`;
  inputs of 0 to 27 bytes give `None`; two seals of one message differ in their first 12 bytes; `sealed.len()`.
- Go as the independent side, both directions: Zontan opens what `cipher.NewGCMWithRandomNonce` and x/crypto's
  `chacha20poly1305` sealed, and Go opens Zontan's output (in the bench program's self-check).
- Mutants that a test must catch: a constant nonce, an unchecked tag, `aad` left out of the tag, the nonce missing
  from the output.
- The six entries join `tests/tls/constant_time.zt` (key and plaintext secret).
- Verify: `tools/verify.sh --mac`, Docker, x86-64 golden; `zontan test std.crypto` and `std.tls_aead` on x86-64 run
  the reference path.

Bars (Linux arm64 container and macOS, against Go 1.26):

| Row | Bar |
|---|---|
| AES-256-GCM seal and open, 1 KiB, 64 KiB, 16 MiB, against `cipher.NewGCMWithRandomNonce` | <= 1.0x Go (AES-128 over 256 MB is 0.93x today, `bench/perf/README.md` "tls_crypto after stage P1"; 1 KiB is the row at risk, §4) |
| ChaCha20-Poly1305, same sizes, against x/crypto (Go std has no public one) | recorded, not a gate: 2.4x today, owned by sources S4/S5 (NEON kernel) |
| x86-64 | recorded, not a gate: the constant-time reference path until a kernel exists |
| TLS record path after the move (`bench/perf/tls` A/B) | unchanged within noise |
| A program that imports only `sha256` | binary bytes unchanged; build time within noise, else reported |
| Eval task, output tokens | <= Go's reference |

## 8. Stages

1. **Move.** `std.tls_aead` split out, imports updated, embed list, allowlist; nothing public yet. TLS A/B, verify.
2. **API.** The six functions, tests and mutants of §7, constant-time entries, the hints of §3, `zontan doc std.crypto`
   (table rows, the nonce contract, the password recipe, an example), the SPEC row.
3. **Numbers and proof.** `bench/perf/aead` against Go, the bars table; eval task `038-vault` (encrypt and decrypt
   a file with a password: `salt + sealed`, a fixed PBKDF2 count, exit 1 on a wrong password or a changed byte;
   graded by an independent decryptor, Python `cryptography` under `REQUIRES`, and by sealed inputs made ahead);
   references in Zontan, Go and Python, agent runs wait for the user. S17 `gap` -> `std`, goals row 11, meter.

## 9. As built

Stage 1 (906fbb2, fixes 6c53b53 and 5df9379): `tests/golden.sh` picked the constant-time mode with `case` inside
`$(...)`, which macOS `sh` cannot parse; the `constant_time bad` expected output still listed the AEAD entries and
`add64` from before the split.

Stage 2:

- `std.tls_aead` gained four entries, `aes_gcm_seal_framed`, `aes_gcm_open_framed`, `chacha20_poly1305_seal_framed`,
  `chacha20_poly1305_open_framed`, and `NONCE_SIZE`; the six functions of §1 in `std.crypto` are one call each to
  them (the seals draw `random_bytes(12)`). AES seals straight into the output at offset 12 and opens the range at
  12, so the layout costs no copy; ChaCha20 concatenates and slices (its row is recorded, not gated).
- Size checks: the key is checked before the length of `sealed`, so a wrong key length aborts even for short input.
  Messages: `aes_gcm needs a 16-, 24- or 32-byte key, found N`, `chacha20_poly1305 needs a 32-byte key, found N`,
  `<function> needs a 12-byte nonce, found N`, `aes_gcm seals at most 2^36 - 32 bytes, found N`. AES-192 is enabled
  on the internal entries too.
- Tests: RFC 8439 §2.8.2 and GCM cases 2, 4 and 16 through the public functions; round trip, `len + 28`, two seals
  differ in the first 12 bytes, every flipped bit, a wrong key, a wrong or missing `aad`, and 0 to 27 bytes give
  `None` (AES-128, 192, 256 and ChaCha20); Wycheproof (197 AES-GCM rows, 316 ChaCha20-Poly1305 rows) also runs through
  the framed entries, nonce prepended.
- Mutants, `tests/tls/aead_mutants.sh` (needs `ZONTAN_TLS_VECTORS`): constant nonce, unchecked tag, `aad` left out of
  the tag, nonce missing from the output, each for both ciphers: 8 of 8 caught. A first constant-nonce mutant written
  as `to_bytes(new_str(12))` survived because `new_str` does not clear its memory: the nonce was whatever the heap
  held, different on each call. The mutant is now a literal zero nonce.
- Constant time: the four framed entries joined the `aead` mode of `tests/tls/constant_time.zt` (key and plaintext
  secret), all `ok` on arm64 and x86-64; the std.crypto functions add no branch of their own.
- Hints: renames `encrypt`, `decrypt`, `aes_encrypt`, `aes_gcm_encrypt`, `aes_256_gcm`, `gcm_seal`,
  `chacha20_poly1305_encrypt` and others to the seal and open names; `std.aead`, `std.cipher`, `std.aes`,
  `std.encryption`, `std.crypt`, `std.cryptography`, `std.chacha20poly1305` point at `std.crypto`, and so does the
  internal `std.tls_aead`. Fixtures `e0200_encrypt_alias`, `e0204_std_aead`, `e0204_std_tls_aead`.
- `zontan doc std.crypto`: table rows, the nonce contract, the limits, the password recipe and the `vault` example
  with a test; SPEC row.
- A program that imports only `sha256` builds to the same size; the bytes differ only in the `crypto.zt` line numbers
  of its position table.

Stage 3:

- Fused setup kernel (85150f9): NEON key expansion for AES-128 and AES-256, `gcm_aes_setup` computes H and E_K(J0) as the
  round keys appear and the H powers as a depth-3 tree, DIT is set once per call (read first, written only when clear),
  framed open compares the received tag after copying it into the spent mask buffer. 1 KiB AES-256-GCM on macOS
  arm64, median of three alternating runs: seal 376 vs Go 407 ns (0.92x), open 192 vs 195 ns (0.98x); 64 KiB and
  16 MiB are at or under Go. In the container (linux arm64, kernel 6.8): seal 0.85x, open 0.78x at 1 KiB. ChaCha20-
  Poly1305 stays 2.8x Go, recorded, not a gate. Tables in `bench/perf/README.md` "aead".
- Verified on 85150f9: Docker `verify: ok` (golden 825/0, wasm 375/0, fuzz 1-5 0 mismatches), x64 golden 1230/0,
  `verify --mac` ok.
- Eval task `bench/tasks/038-vault` (037 was taken by `rgrep`): `vault lock|unlock IN OUT PASSWORD`, file = 16-byte salt +
  12-byte nonce + ciphertext + 16-byte tag, PBKDF2-HMAC-SHA-256 with 100,000 iterations, AAD `vault v1`; exit 1 for a
  wrong password, a changed byte or fewer than 44 bytes, exit 2 for usage and I/O. `cases.py` has a `check` that opens
  the program's output with Python `cryptography` and feeds it files sealed ahead (`REQUIRES = ["cryptography"]`, added to
  `blackbox.missing_requirements`); 17 cases of refusals, usage errors, five plaintext sizes. The Python, Go and Zontan
  references all pass; a PBKDF2 count of 99,999 in the Python reference fails 17 cases. Agent runs wait for the user.
- S17 `gap` -> `std`, goals row 11 done, meter 73.3% weighted, 30 of 44 shapes (the table in goals.md also picks up
  S02 and S24, which had not been counted there).

## Sources read and not opened

Read: RFC 8439 (§2.8.2 vector, §7, §9), the GCM specification with NIST SP 800-38D §8.3 for the 2^32 random-nonce limit
(§2), and the Wycheproof AES-GCM and ChaCha20-Poly1305 vectors (§7, §9). Named in §2 as specifications not built from:
RFC 8452 (AES-GCM-SIV) and the XChaCha20-Poly1305 draft, called expired. Go's `cipher.NewGCMWithRandomNonce` (Go 1.24)
is named for its output layout (§2; the note does not say whether its documentation was read); Go and x/crypto's
`chacha20poly1305` are a black-box oracle in both directions and the speed baseline, Go 1.26 (§7, §9); Python
`cryptography` grades the eval task (§8, §9). Named with no record of what was read: Python's `AESGCM`, Java and
WebCrypto recipes, TLS, Noise and age's stream (§2, §3), Go's constructors for other sizes (§5). By the note's own
words, the AEAD code of §6 is ported third-party code: it "moves unchanged" into `std.tls_aead` and "joins
`tools/third_party_files.txt` and the inventory of [sources](../sources.md) §10.3 until S4 replaces the ports" (§6; §8
stage 1 adds it to the allowlist), so it is listed in the third-party inventory until sources stage S4 (with S5)
replaces it. The note does not record what the fused setup kernel of §9 (stage 3) was derived from.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
