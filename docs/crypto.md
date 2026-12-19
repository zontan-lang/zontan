# std.crypto: hashes, HMAC, hex, base64 and secure random

Agents hash files for manifests and caches, sign and check webhooks, build `Authorization` headers, make tokens and
store password hashes. Zontan cannot do any of it today ([goals](goals.md), capability checklist: "Hashes, HMAC,
base64, hex: missing"), and the TLS client that comes next needs the same pieces plus ciphers and signatures. This
document settles the module agents use (stages 1-3), the primitives TLS needs (stages 4-5), where the speed comes
from, what is promised about secrets, and how all of it is measured. Goal 2's policy holds: everything is Zontan
(Zontan code, and kernels the compiler itself emits); nothing calls a C library or another program. The TLS protocol
(handshake, records, certificates, embedded roots) is the next design.

## Decisions at a glance

| Question | Decision |
|---|---|
| Module | one module, `std.crypto`: hashes, HMAC, PBKDF2, hex, base64, constant-time comparison, secure random bytes |
| Hashes | `md5`, `sha1`, `sha256`, `sha384`, `sha512`; SHA-3, BLAKE2/3 and CRC-32 wait for a task that needs them (§10) |
| Input | every function that takes bytes takes `Bytes` or `Str` (its UTF-8 bytes); a hash also takes a `Chunks` stream, so a file of any size hashes through one 64 KiB buffer |
| Digest | `Bytes`, turned into text with `hex` or `base64`: `sha256(x).hex()` |
| Versions | picked by the first argument (the standard overload rule); the other byte arguments have its type, except PBKDF2's salt, always `Bytes` |
| HMAC | `hmac_sha1`, `hmac_sha256`, `hmac_sha384`, `hmac_sha512(key, message) -> Bytes` |
| Passwords | `pbkdf2_sha256(password, salt, iterations, length) -> Bytes` |
| hex | `hex(data) -> Str`, lowercase; `from_hex(text) -> Result[Bytes, Str]`, either case, whitespace ignored |
| base64 | `base64(data)` (RFC 4648 §4, padded) and `base64_url(data)` (§5, unpadded); `from_base64(text) -> Result[Bytes, Str]` reads both alphabets, padding optional, whitespace ignored |
| Bad input | the decoders return `Err` naming the first bad character and its index; a wrong parameter in code (negative length) aborts |
| Comparing secrets | `constant_time_equal(a, b) -> Bool`; `==` stops at the first difference and must not compare MACs |
| Random | `random_bytes(n) -> Bytes uses rand`: straight from the OS (`getrandom`, `arc4random_buf`) on every call, never affected by `seed_random` |
| Effects | none, except `rand` for `random_bytes`; hashing a stream needs nothing beyond what opened it |
| Speed | kernels for the loops (SHA-1/256/512 instructions and MD5 on arm64, hex and base64 everywhere) at <= 1.2x Go; Zontan reference code for the hashes elsewhere (x86-64) |
| Secrets in memory | never erased, said plainly (§4), as in Go and Python |
| wasm | hashes, HMAC, PBKDF2 build and run; the text kernels, `random_bytes` and the ciphers are a build error (since 2026-12-11) |
| TLS primitives | AES-GCM, ChaCha20-Poly1305, HKDF, X25519, RSA and ECDSA verification in a module only the standard library can import; public only after a design of their own (§11) |
| Order | 1 compiler support, encodings, compare, random; 2 hashes, HMAC, PBKDF2; 3 eval task; 4-5 TLS primitives |

## 1. Surface

```
import std.crypto (sha256, hex)
```

| Function | Versions, picked by the first argument | Result |
|---|---|---|
| `md5`, `sha1`, `sha256`, `sha384`, `sha512` | `(data: Bytes)`, `(text: Str)`, `(stream: Chunks)` | `Bytes`: 16, 20, 32, 48, 64 bytes |
| `hmac_sha1`, `hmac_sha256`, `hmac_sha384`, `hmac_sha512` | `(key: Bytes, message: Bytes)`, `(key: Str, message: Str)` | `Bytes`, the size of the hash |
| `pbkdf2_sha256` | `(password: Bytes, salt: Bytes, iterations: Int, length: Int)`, `(password: Str, salt: Bytes, iterations: Int, length: Int)` | `Bytes` of `length` |
| `hex`, `base64`, `base64_url` | `(data: Bytes)`, `(text: Str)` | `Str` |
| `from_hex`, `from_base64` | `(text: Str)` | `Result[Bytes, Str]` |
| `constant_time_equal` | `(a: Bytes, b: Bytes)`, `(a: Str, b: Str)` | `Bool` |
| `random_bytes` | `(n: Int)`, `uses rand` | `Bytes` |

- A `Str` argument stands for its UTF-8 bytes, so `sha256("abc") == sha256(b"abc")` and `hex("hi")` is `"6869"`.
  Nothing is normalized: two strings that look alike but differ in bytes hash differently.
- A mixed call such as `hmac_sha256(key_bytes, "text")` picks the `Bytes` version by its first argument, and the
  second argument gets the existing E0220 message with the fix `to_bytes("text")`, which `check --fix` applies.
- Method syntax reads in the order the data flows: `sha256(text).hex()`, `random_bytes(32).base64_url()`.
- Import only the names used; none of them is a prelude name, so a program that defines its own `hex` keeps it unless
  it imports this one (E0203 then names the clash).

## 2. Semantics

### Hashes

- MD5 is RFC 1321, SHA-1 and SHA-2 are FIPS 180-4. The result is the digest in its standard byte order:
  `sha256(data).hex()` is exactly what `sha256sum` prints for the same bytes.
- `sha256(stream)` reads the `Chunks` stream to its end and hashes everything in it; afterwards the stream is at its
  end, as after a loop over it. A read error after the open aborts with the path, as in a loop (docs/bytes.md §1).
  `sha256(read_chunks())` hashes standard input (std.io's `read_chunks()` is the stream itself, no `Result`).
- MD5 and SHA-1 are broken against an attacker who chooses inputs. They are here for checksums against accidental
  change and for protocols that require them (git object ids, the WebSocket handshake, TOTP, older APIs); the topic
  says never to use them for passwords, signatures or integrity against an attacker. Their names stay the protocol's
  names (no `insecure_` prefix), because an agent looks them up by the name the protocol uses.

### HMAC and PBKDF2

- HMAC is RFC 2104 over the named hash. Any key length works: a key longer than the hash's block (64 bytes for
  SHA-1 and SHA-256, 128 for SHA-384 and SHA-512) is hashed first. Empty keys and messages are allowed.
- `pbkdf2_sha256` is PBKDF2 (RFC 8018) with HMAC-SHA-256; `length` is in bytes. `iterations < 1` or `length < 1`
  aborts: a mistake in the calling code, not bad input (SPEC §6). The topic recommends 600,000 iterations (OWASP
  2023), a 16-byte salt from `random_bytes`, storing salt, count and hash together, and comparing with
  `constant_time_equal`.

### hex

- `hex` writes two lowercase digits per byte (`sha256sum`, Python's `hexdigest`, Go's `hex.EncodeToString` agree).
  `.upper()` gives uppercase.
- `from_hex` accepts both cases, ignores ASCII whitespace (space, tab, CR, LF) anywhere, and needs an even number of
  digits.

### base64

- `base64` uses the RFC 4648 §4 alphabet (`A-Z a-z 0-9 + /`) and pads with `=` to a multiple of four: HTTP Basic
  auth, MIME bodies, PEM, `data:` URLs.
- `base64_url` uses the §5 alphabet (`-` and `_` for `+` and `/`) without padding: JWT and JWS (RFC 7515), tokens in
  URLs and file names.
- `from_base64` decodes either alphabet (also mixed), with or without padding, ignoring ASCII whitespace anywhere (PEM
  and wrapped text decode as they are). Up to two `=` at the end are ignored, whatever group they close; a `=`
  anywhere else, or a third one, is an error. The unused low bits of the last character are ignored, as Go, Python
  and Node do by default.
- No encoder wraps lines.

### Decoder errors

The message names the problem and its position (a character index from 0, as `slice` counts); the caller adds what
was being decoded: `from_hex(field).map_err(fn(e) { "${name}: ${e}" })?`.

| Input | `Err` text |
|---|---|
| a character outside the alphabet | ``` `*` at 12 is not a base64 character ```, ``` `g` at 3 is not a hex digit ``` |
| a `0x` prefix | ``` `x` at 1 is not a hex digit (drop the 0x prefix) ``` |
| odd number of hex digits | `hex text has an odd number of digits (5)` |
| `=` before the end, or a third `=` | ``` `=` at 6 is not where padding can be ``` |
| a last group of a single character | `base64 text cannot end with a single character in its last group` |

### Comparing secrets

- `constant_time_equal(a, b)` returns `false` at once when the lengths differ (a length is not secret: every MAC,
  digest and token of one kind has a fixed length), and otherwise reads every byte of both, whatever they hold,
  without a branch on their contents.
- `==` on `Str` and `Bytes` stops at the first difference, so its time tells a remote client how many leading
  characters of a guessed MAC were right. MACs, tokens, API keys and password hashes are compared with
  `constant_time_equal`; the topic shows it in the webhook example.

### Random bytes

- `random_bytes(n)` returns `n` bytes from the operating system's cryptographic generator: `getrandom` on Linux,
  libSystem's `arc4random_buf` on macOS (the generator Apple documents for this, seeded by the kernel and reseeded
  after `fork`; Go's `crypto/rand` uses it too, and `getentropy` costs 720 ns per call against its 150 ns), asked for
  at most 256 bytes per call (the size `getrandom` always fills in one call). Every call asks the OS; nothing is
  buffered or seeded in Zontan's code, so a forked task never repeats its parent's bytes and `seed_random` has no
  effect on it.
- `n == 0` gives `b""`; `n < 0` aborts. If the OS refuses (Linux before 3.17 has no `getrandom`), the program aborts
  with the OS's reason: there is no weaker fallback.
- The effect is `rand`, which already marks "the result is not reproducible"; the std.rand topic says its generator
  is not for secrets and points to `random_bytes`.

### Effects and targets

- Everything except `random_bytes` is pure, so a `test` block checks hashes, encodings and HMACs without effects.
- Aborts: `random_bytes` with a negative `n`, `pbkdf2_sha256` with `iterations` or `length` below 1. Nothing else
  aborts; a hash takes any input that fits in memory.
- On wasm the hashes, HMAC and PBKDF2 build and run (since 2026-12-11); `hex`, `from_hex`, `base64`, `from_base64`,
  `constant_time_equal`, `random_bytes` and the ciphers are a build error there.

## 3. What an agent writes

A file of any size, in the format `sha256sum` prints:

```
let digest = sha256(read_chunks(path).map_err(fn(e) { "${e}" })?)
print("${digest.hex()}  ${path}")
```

A GitHub-style webhook (`X-Hub-Signature-256: sha256=<hex>`):

```
let signature = request.headers.get("x-hub-signature-256").unwrap_or("")
let expected = "sha256=" + hmac_sha256(secret, request.body).hex()
if !constant_time_equal(expected, signature) {
    return write_response(conn, 401, [], "bad signature")
}
```

An HTTP Basic header, a session token, a stored password:

```
let auth = "Basic " + base64("${user}:${password}")
let token = random_bytes(32).base64_url()

let salt = random_bytes(16)
let stored = "${salt.hex()}:${pbkdf2_sha256(password, salt, 600_000, 32).hex()}"
```

Checking that password later:

```
let parts = stored.split(":")
let attempt = pbkdf2_sha256(given, from_hex(parts[0])?, 600_000, 32)
let ok = constant_time_equal(attempt, from_hex(parts[1])?)
```

A key chain that mixes `Bytes` and text (AWS Signature Version 4):

```
let k_date = hmac_sha256("AWS4" + secret, date)
let k_region = hmac_sha256(k_date, to_bytes(region))
```

Python writes `hashlib.sha256(data).hexdigest()`, `hmac.new(key, msg, hashlib.sha256).hexdigest()`,
`base64.b64encode(raw).decode()` and `secrets.token_bytes(32)`; Go writes `sha256.Sum256(data)` then
`hex.EncodeToString(sum[:])`, `hmac.New(sha256.New, key)` with `Write` and `Sum(nil)`, and
`base64.StdEncoding.EncodeToString(raw)`.

## 4. Secrets and timing

What Zontan promises:

- `constant_time_equal` has no early exit and no branch on the bytes; it is a kernel (§6), so no optimization can
  rewrite it into one.
- Hashing, HMAC and PBKDF2 branch on lengths only, never on the bytes hashed or the key: the kernels are fixed
  instruction sequences (the SHA instructions take the same time whatever the data), and the reference code indexes
  memory only by loop counters.
- The stage 4-5 code that handles secret keys (AEAD keys, the X25519 private scalar) follows the same rule, selects
  with masks instead of `if`, and runs with the arm64 DIT bit set where the CPU has it (§11).

What it does not promise, and the topic says so:

- `==`, `<`, `contains`, `sort` and map lookups take time that depends on the data. Use `constant_time_equal`.
- `hex` and `base64` look the data up in tables (as Go and Python do), so their time can depend on the bytes encoded,
  measurable only by code on the same machine. They make no timing promise.
- Secrets are not erased. A dropped `Bytes` keeps its bytes until the allocator reuses the block, copy-on-write
  copies duplicate them, registers and the stack are not wiped, and a core dump contains them. Go and Python behave
  the same; a program that must erase keys (hardware-module grade) is out of scope.
- `random_bytes` is as good as the OS's generator and no better.

## 5. Approaches considered

Module layout:

1. **One `std.crypto` (chosen).** "Hash, then hex" and "HMAC, then compare" are one import line and one topic
   (`zontan doc std.crypto`); the SPEC pays one row. A wrong module guess costs one `check`: E0204 for `std.base64`,
   `std.hashlib` and the like names `std.crypto` with a fix (§6).
2. **`std.hash` + `std.encoding` + `std.crypto`**, Go's layout. Three imports for the most common program, and the
   agent must remember which half of the job lives where.
3. **hex and base64 in the prelude.** No import, but prelude names are reserved in every module, agents often write
   their own `hex` or `to_hex` helper (E0203 in their programs), and the core SPEC would carry the row for every task.
4. **One module per algorithm** (`std.sha256`, Go's `crypto/sha256`). Import lines multiply for no gain: imports
   already name each item.

The digest's type:

1. **`Bytes` (chosen).** It composes: HMAC keys, base64 of a digest (SRI, `Content-MD5`, the WebSocket accept key),
   concatenations (Merkle trees, key chains), byte-wise comparison. Printing needs `.hex()`, which every example shows.
2. **A hex `Str` from `sha256`, plus `sha256_bytes`.** Shorter for printing, but two names per algorithm, and every
   composing use pays a decode or picks the other name.
3. **A `Digest` type that prints as hex.** Printing works by default, but it is a new type that converts to `Bytes`
   for every composition, and comparing it with a hex string from a header still needs a conversion.

Large inputs:

1. **A `Chunks` version of each hash (chosen).** One line for a file or standard input of any size, no new type.
2. **A `Hasher` value with `update` and `finish`.** General (pieces arriving over time, several digests in one pass)
   but three more names and a state type, for no task in the eval; the TLS transcript is short enough to hash whole
   (§11). Later, if a task needs it (§10).
3. **`sha256_file(path)`.** One more name per algorithm, and an `FsError` hidden in a `Result` of its own.

Mixed `Str` and `Bytes` arguments:

1. **The first argument picks, the others follow it (chosen).** The existing rule; the mismatch already has a
   `to_bytes` fix. Webhooks and JWTs (`Str` key, `Str` message) and TOTP (`Bytes`, `Bytes`) need no conversion; key
   chains need one per step.
2. **Versions picked by every argument.** Four versions per two-argument function and a change to the overload rule
   and its messages, to save a `to_bytes` in key chains.
3. **`Bytes` parameters only.** `hmac_sha256(to_bytes(secret), to_bytes(body))` on every webhook.

Decoders:

1. **`Result[Bytes, Str]`, lenient on layout (chosen).** Accepts the layouts real input comes in (PEM bodies and
   wrapped lines, unpadded JWT parts, either alphabet), as Node does; a stray character is an error, where Python
   skips it silently. `?` works in `main` and in `Result[_, Str]` helpers.
2. **`Option[Bytes]`** like `to_int`. No position for the message, and `?` in a `Str`-error function needs `ok_or`.
3. **Strict RFC decoding** (padding required, no whitespace, one alphabet, zero trailing bits). Rejects input every
   other language accepts and needs a second decoder for the URL alphabet; strictness protects only code that
   compares encoded text instead of decoded bytes.

Secure random:

1. **`random_bytes(n)` in std.crypto with the `rand` effect (chosen).** PHP's name and Node's (`randomBytes`);
   Python's `token_bytes` and `urandom` lead to it as aliases. The effect already means "not reproducible".
2. **In std.rand, next to the seedable generator.** The reader would have to know which functions `seed_random`
   affects, and a seeded program must never produce predictable keys.
3. **A new effect (`entropy`).** One more effect for the property `rand` already marks.
4. **Reading `/dev/urandom` through std.fs.** Fails where `/dev` is not mounted (a bare chroot, some sandboxes) and
   costs three system calls; `getrandom` needs no file.

Comparing secrets: `constant_time_equal` says what it promises; the aliases `compare_digest`, `timing_safe_equal`,
`secure_compare`, `hmac_equal` and `hash_equals` lead to it. Making `==` on `Bytes` constant-time instead would not
cover the common case (a hex `Str` from a header against a computed hex `Str`) and would slow map keys and sorting.

Where the speed comes from:

1. **Kernels for the hot loops, Zontan for the rest (chosen).** Measured with a prototype on `Bytes` and the stage-3
   bit operations: SHA-256 in plain Zontan runs at 89-91 MB/s, 35x slower than Go (3.1-3.2 GB/s), because Go uses the
   arm64 SHA-256 instructions, `be32` is two runtime calls and the generic code compiles shifts by constants as
   register shifts with range checks; hex and base64 written as push loops run 4.5-9x slower than Go. The kernels
   sit where `scan_byte` and the string routines already sit (§6), and the rest stays readable Zontan.
2. **Zontan only, and a better compiler.** Closes part of the generic gap, never the instructions' gap: generic C
   reaches about 0.3 GB/s here (busybox `sha256sum`, 0.85 s for 256 MB in the container) against Go's 3.1 GB/s.
3. **Rotations and 32-bit operations in the prelude.** Not needed by the standard library (the kernels have them), and
   agents rarely write hashes once std.crypto exists ([bytes](bytes.md) §3).

x86-64:

1. **The Zontan reference code for the hashes (chosen for now).** Correct on every target; slower; x86-64 has no
   performance target yet (it is translated from arm64, [x86_64](x86_64.md)).
2. **SHA-NI and AES-NI kernels.** The translator maps arm64 instructions one by one, and SHA-NI's rounds do not match
   arm64's (two rounds per instruction, state split as ABEF/CDGH), so they need x86 code written directly, a new
   mechanism in the translator. Later (§10).

## 6. Implementation

### Compiler support (stages 1 and 2)

- **A standard module with bodies.** `lib/std/crypto.zt` is Zontan code embedded like std.json (`tools/embed.zt`,
  `std_bodies()`), checked as `<std>/crypto.zt`, importing its kernels from `std.native`. Programs that do not import
  it pay nothing at compile time (the runtime, checked on every build, does not grow).
- **Overloads in standard body modules.** Today only declaration-only standard modules give a name several versions
  (`declare.zt` `standard_versions` requires `OriginBuiltin`, `exports_of` merges only when `module_index` is
  `None`). Extend both to functions declared in `<std>/` body modules, with the same rule (versions differ in the type
  of their first parameter). `pick_overload` stays as it is; lowering calls the item the chosen signature came from,
  and the item's IR and symbol name gets its first parameter's type as a suffix (`sha256`, `sha256$Str`,
  `sha256$Chunks`) so traces and `.symtab` stay unique. User modules still cannot overload.
- **Streams into standard functions.** The stream rule (E0247) does not apply inside `<std>/` modules: their
  functions may declare a `Lines` or `Chunks` parameter and read it. The rule is checked twice, at the declaration
  and at the call (today `sha256(read_chunks(path)...?)` in a user program fails with "a stream cannot be passed to
  `sha256`"), so the call check also lets a stream through to a function declared in a `<std>/` module, as it does
  for a prelude function.
- **Tests of standard modules.** `zontan test std.<name>` (a dotted name instead of a file) runs the `test` blocks of
  an embedded standard module with that module's rights (std.native imports, private functions). `tests/golden.sh`
  runs it for every standard body module, and `zt-x64-golden` builds it with `--test` for x86-64. The tests that
  compare each kernel with the reference code over generated inputs live there, so both paths run on every machine.
- **Wrong guesses.** E0204 for `std.hash`, `std.hashlib`, `std.hmac`, `std.base64`, `std.encoding`, `std.hex`,
  `std.secrets`, `std.sha256` and `std.md5` adds "hashes, HMAC, hex and base64 are in `std.crypto`", with a fix that
  replaces the path when every imported name exists there. E0205 (`import std.fs (sha256)`) names the standard
  module that has the item, for every standard module, with a fix. `suggest.zt` gains aliases that E0200 turns into
  "did you mean" plus the import fix it already gives: `hexdigest`, `to_hex`, `hex_encode`, `encode_hex` → `hex`;
  `unhex`, `fromhex`, `hex_decode`, `decode_hex` → `from_hex`; `b64encode`, `base64_encode`, `encode_base64`,
  `to_base64`, `btoa` → `base64`; `b64decode`, `base64_decode`, `decode_base64`, `atob` → `from_base64`;
  `urlsafe_b64encode`, `base64url` → `base64_url`; `compare_digest`, `timing_safe_equal`, `secure_compare`,
  `hmac_equal`, `hash_equals` → `constant_time_equal`; `token_bytes`, `urandom`, `secure_random` → `random_bytes`;
  `sha256_hex`, `sha256sum` → `sha256`; `hmac`, `hmac_new` → `hmac_sha256`; `pbkdf2`, `pbkdf2_hmac` →
  `pbkdf2_sha256`.
- **Module lists**: the E0204 text, SPEC §1, and wherever `std.process` was registered as a standard module.

### Kernels

A kernel is a `std.native` intrinsic that codegen turns into a call to a routine in `compiler/rt.zt`, written with the
`compiler/arm64.zt` encoders, as `scan_byte` and `ascii_range` are. Rules:

- **No visible mutation.** The Zontan wrapper allocates the output (`new_str(n)`, as the runtime's `read_bytes`
  does) and passes it in, the `sys_read` pattern; a kernel never changes a value the program can see. Wrappers check every bound, so kernels
  trust their arguments.
- **Hash state** between kernel calls is a `Bytes` in digest byte order (big-endian words for SHA, little-endian for
  MD5): the final state is the digest, with no conversion. `sha256_blocks(out, state, data, at, count)` writes the
  state after `count` blocks of `data` from byte `at` into `out`. The wrapper pads the last block into a fresh 64- or
  128-byte buffer (one allocation per message); if `sha256` of 64 bytes misses its target (§7), the kernel gains a
  final-block entry that pads in registers.
- **Which kernels a CPU gets** is decided at run time by `crypto_kernels() -> Int`, a bit set: on Linux arm64 from
  `AT_HWCAP` (16) in the auxiliary vector after `envp` (SHA1 bit 5, SHA2 bit 6, SHA512 bit 21; stage 4 adds AES 3,
  PMULL 4, DIT 24), read once and kept in the context block; on macOS arm64 every bit (every Apple silicon CPU has FEAT_SHA1,
  FEAT_SHA256, FEAT_SHA512, FEAT_AES, FEAT_PMULL and FEAT_DIT; `sysctl hw.optional.arm` confirms them on the M4 Pro
  used here); on x86-64 no hash bit. The MD5 kernel needs only base arm64 instructions, so its bit is always set on
  arm64. The Linux arm64 container on this Mac reports `aes pmull sha1 sha2 sha3 sha512 dit` in `/proc/cpuinfo`.
- **x86-64.** The arm64-only kernels compile to an abort stub on x86-64 targets ("no such kernel on this target"),
  never reached because `crypto_kernels()` has no bit for them; so the translator never sees NEON or crypto
  instructions. The base kernels (hex, base64, comparison) use only instructions `x64_decode.zt` already decodes (or
  add them there with vectors from `zt-x64-vectors`), so they run on both targets.
- **New encoders** in `arm64.zt`, each with a test vector next to the existing ones: `LD1`/`ST1` (multiple registers,
  post-index), `REV32` and `REV64` on vectors, vector `ADD` (`.4S`, `.2D`), `ORR` (vector move), `EXT`, `DUP`
  (element), `SHA1C`/`SHA1P`/`SHA1M`/`SHA1H`/`SHA1SU0`/`SHA1SU1`, `SHA256H`/`SHA256H2`/`SHA256SU0`/`SHA256SU1`,
  `SHA512H`/`SHA512H2`/`SHA512SU0`/`SHA512SU1`, and the 32-bit (`W` register) forms of `ADD`, `EOR`, `AND`, `ORR`,
  `BIC`, `ORN`, `EXTR` (as `ROR`) and `LDR` for MD5. The kernels use only vector registers that Zontan code does not
  keep values in across a call (check `rt.zt` and the float pool of `regalloc.zt`).

| Kernel (`std.native`) | Used by | arm64 | x86-64 |
|---|---|---|---|
| `hex_encode`, `hex_decode` | `hex`, `from_hex` | table lookups, 8 input bytes per step | translated |
| `base64_encode`, `base64_decode` | `base64`, `base64_url`, `from_base64` | 3 bytes to 4 characters per step; one 256-entry decode table for both alphabets | translated |
| `equal_constant_time` | `constant_time_equal` | 8 bytes per step, `eor` and `orr`, one test at the end | translated |
| `sys_getrandom` | `random_bytes` | `getrandom` (278) | `getrandom` (318); macOS `arc4random_buf` through the existing shim (it cannot fail; the shim returns 0) |
| `crypto_kernels` | dispatch | auxiliary vector or constant | 0 |
| `md5_blocks` | `md5` | `W` registers, 64 steps unrolled | reference code |
| `sha1_blocks` | `sha1`, `hmac_sha1` | SHA-1 instructions | reference code |
| `sha256_blocks` | `sha256`, `hmac_sha256`, `pbkdf2_sha256` | SHA-256 instructions, 4 rounds per instruction pair | reference code |
| `sha512_blocks` | `sha384`, `sha512`, their HMACs | SHA-512 instructions | reference code |

The decode kernels return `-1` when every character is in the alphabet, or the index of the first one that is not.
The wrapper strips final padding before the call; whitespace or a bad character sends it to the slow path in Zontan
(drop whitespace, validate, build the message of §2, call the kernel again on the clean text). Input without
whitespace costs one pass.

### Reference code and wrappers

- The kernels live in `compiler/hash_kernels.zt`, not `rt.zt`: per algorithm one shared block body and two entries,
  `<alg>_blocks` and `<alg>_final`; the final entry hashes all of `data`, pads on the stack and runs the last one or
  two blocks, so a whole digest is one kernel call and one allocation. They are emitted only for programs that call
  them, so other binaries are unchanged.

- Zontan versions of the five block functions: 32-bit words as `Int` masked with `0xffff_ffff`, 64-bit SHA-512 words
  with `wrapping_add`, rotations as `bor(ushr(x, n), shl(x, 64 - n))` (masked for 32 bits), message words through
  `be32`/`be64`/`le32`. They run on x86-64, on arm64 CPUs without the instructions and in the kernel tests.
  `compiler/sha256.zt` is gone since 2026-12-11: Mach-O signing calls `std.crypto`'s `sha256`, which the seeds already
  carried, so no seed refresh was needed.
- **Streams**: a running state, a pending tail shorter than one block and a total length; each chunk first completes
  the pending block, then hands all its whole blocks to the kernel in one call (no copy of the chunk), and keeps the
  rest as the new tail.
- **HMAC** pads the key to the block (hashing it first when longer) and computes `H(key ^ opad || H(key ^ ipad ||
  message))`. **PBKDF2** computes the states after the `ipad` and `opad` blocks once, so each iteration costs two
  compressions: 600,000 iterations are 1.2 million compressions per 32 bytes of output.
- **`random_bytes`**: `new_str(n)`, filled 256 bytes per `sys_getrandom` call; a failure aborts with the OS's reason.

## 7. Speed

Measured 2026-11-20 on the Apple M4 Pro (macOS) and in the Linux arm64 container on it (alpine), Go 1.26.5, 256 MB of
random bytes already in memory, one run under `nice`:

| Operation | Go macOS | Go container | Zontan today | Target (macOS and container) |
|---|---|---|---|---|
| `sha256` | 0.083 s (3.2 GB/s) | 0.086 s | 2.95 s / 3.02 s, plain Zontan prototype | <= 1.2x Go |
| `sha1` | 0.085 s | 0.081 s | - | <= 1.2x Go |
| `sha512` (also `sha384`) | 0.151 s | 0.149 s | - | <= 1.2x Go |
| `md5` | 0.307 s | 0.300 s | - | <= 1.2x Go |
| `hmac_sha256`, one 256 MB message | 0.081 s | 0.083 s | - | <= 1.2x Go |
| `sha256` of a 256 MB file through `read_chunks` | 0.10 s (`io.Copy`) | - | - | <= 1.2x Go time; peak flat with the file size |
| `sha256` of 64 bytes | 41 ns per call | - | - | <= 1.2x Go |
| `hmac_sha256` of 64 bytes, new each time | 240 ns per call | - | - | <= 1.2x Go |
| `hex`, `from_hex` | 0.258, 0.176 s | 0.456, 0.190 s | `hex` of 64 MB 0.57 s (push loop) | <= 1.2x Go |
| `base64`, `from_base64` | 0.132, 0.096 s | 0.238, 0.161 s | `base64` of 64 MB 0.26 s (push loop) | <= 1.2x Go |

The Go encoders run 1.1-1.8x slower in the container than on macOS (cause not measured); each target compares the
two languages in the same place. x86-64 runs the reference code for the hashes and has no target: its numbers are
recorded, nothing more. `random_bytes` is bound by the system call and has no target.

Benches (Zontan and Go; Rust's standard library has no hashes, and a crate would break the std-only Rust baseline,
so there is no Rust column):

| Bench | What |
|---|---|
| `bench/perf/hash` | `hash <algorithm> <file> [--stream]`: one digest of a file read whole or through `read_chunks`, plus N digests of 64-byte messages |
| `bench/perf/hmac` | 1,000,000 `hmac_sha256` of 64-byte messages, and one of 256 MB |
| `bench/perf/encode` | `hex`, `from_hex`, `base64`, `from_base64` of 256 MB, output checked |

Numbers go to [performance-goals](performance-goals.md) and `bench/perf/README.md`; the container runs use
`bench/perf/inside.py` scenarios like `run_loop`.

## 8. Tests

- **Known answers** (`tests/native/crypto_*.zt`, outputs in `expected/`): FIPS 180-4 examples ("abc", the 448- and
  896-bit messages, one million `a`) for SHA-1 and SHA-2, the RFC 1321 suite for MD5, RFC 2202 (HMAC-SHA-1) and
  RFC 4231 (HMAC-SHA-2, including the 131-byte keys and the truncation case printed whole), RFC 7914 §11 (PBKDF2 with
  HMAC-SHA-256, including the 80,000-iteration vector), RFC 4648 §10 (base64, base16).
- **Every padding boundary**: each hash of lengths 0 to 300 and of 1,000 random lengths up to 4,096, hashed once whole,
  once through `Str`, once through a `Chunks` stream of a file written for it (chunk edges at 64 KiB), printed as one
  digest of all digests so the expected file stays small; the expected values come once from `openssl dgst` and are
  committed.
- **Against the system's tools** (`tests/net/crypto_tools.zt`, Linux and macOS, uses std.process): 200 random inputs
  through busybox `sha1sum`, `sha256sum`, `sha512sum`, `md5sum`, `base64` and `base64 -d` in alpine, `shasum -a`,
  `md5 -q`, `base64` and `base64 -D` on macOS; prints only `ok`, so the output does not depend on the system.
- **Kernels against the reference code** (`zontan test std.crypto`): every kernel against its Zontan version on
  generated inputs and offsets, including `at` not a multiple of 8 and state chained across calls. On x86-64
  (`zt-x64-golden`) the same fixtures run the reference code and must print the same expected output.
- **Decoders**: every error of §2 with its message, whitespace and padding variants, both alphabets, round trips
  `from_base64(base64(x)) == Ok(x)` and `from_hex(hex(x)) == Ok(x)` (`tests/test/crypto.zt`, pure).
- **Comparison and random**: `constant_time_equal` on equal, unequal, different lengths, empty, inline (at most 7
  bytes) and heap values; `random_bytes` lengths 0, 1, 255, 256, 257 and 1,000,000, two calls differ, a task's bytes
  differ from its parent's, `seed_random` changes nothing.
- **Errors**: `tests/errors` for E0204 (`std.base64`), E0205 (`import std.fs (sha256)`), an alias (`b64encode`), a
  `Lines` passed to `sha256` (E0240 listing `Bytes`, `Str` and `Chunks`), `random_bytes` without `uses rand`.
- **wasm**: `tests/wasm_build/crypto_refused.zt`.
- **Fuzzer**: `tools/fuzz.zt` adds `sha256`, `md5`, `hex`, `base64` and `from_base64` round trips over generated
  `Bytes`, compared against `--no-opt` and, through `zt-x64-golden --fuzz`, against the x86-64 oracle, which runs the
  reference code: a differential test of kernel against reference on random programs.

## 9. Agent eval

After stage 2, a program-shaped task like 024: `bench/tasks/025-signed-manifest`.

- `manifest build <dir>` prints, for every regular file under `<dir>` (recursive, paths relative to `<dir>` with `/`,
  sorted by byte order), `<sha256 hex>  <path>`, then `signature: <base64 of HMAC-SHA-256 over all previous lines,
  newlines included>` with the key from the environment variable `MANIFEST_KEY`.
- `manifest check <dir> <file>` exits 2 with `bad signature` when the signature line is missing or wrong (compared in
  constant time), otherwise prints `OK`, `CHANGED` or `MISSING` per listed path and `NEW` per unlisted file, then
  `<n> ok, <m> problems`, and exits 0 or 1. A missing `MANIFEST_KEY` or bad arguments exit 2 with a usage line.
- Hidden tests: an empty directory, nested directories, a 50 MB file (time and peak through `program_resources.zt`),
  a changed byte, a removed and an added file, a tampered path line, a tampered signature, the wrong key. Go's
  reference uses `crypto/sha256`, `crypto/hmac`, `encoding/base64` and `filepath.WalkDir`; Python's `hashlib`,
  `hmac`, `base64` and `os.walk`.

Run `python3 bench/harness.py --tasks 025 --languages zontan go python --runs 8`. Targets as for 024: pass and
first-attempt rates >= Go, output tokens per passed task <= 1.6x Go. A miss is read in the transcripts first (an
import, the `Bytes`/`Str` split, the digest printed without `.hex()`) and fixed in the topic before the surface.

### Documentation

- SPEC.md: `std.crypto` in the §1 list and one §9 row, `| std.crypto | sha256(x) -> Bytes (also md5, sha1, sha384,
  sha512; x is Bytes, Str or Chunks), hmac_sha256(key, message) (also hmac_sha1, hmac_sha384, hmac_sha512),
  pbkdf2_sha256(password, salt, iterations, length), hex(b), from_hex(s) -> Result[Bytes, Str], base64, base64_url,
  from_base64, constant_time_equal(a, b), random_bytes(n) | none (random_bytes: rand) |` (with the usual
  backticks). SPEC is over its 11.5k Small-token budget since the std.process row, so the stage that adds the row
  trims the row's cost plus at least 60 tokens elsewhere, measured with the token counter of
  [agent-docs](agent-docs.md). Candidates: §1's list of module names (§9 lists them anyway) and the long `std.net`
  and `std.fs` rows, whose detail is in their topics.
- `lib/doc/std.crypto.md`: the import line, the table of §1, the rules of §2 in short bullets (the `Str` rule,
  digests are `Bytes`, decoders, MD5/SHA-1 warning, `constant_time_equal`, `random_bytes`, PBKDF2 parameters,
  streams, wasm), and one whole program, a JWT HS256 signer and checker (`base64_url`, `hmac_sha256`,
  `constant_time_equal`, std.json), not the eval task's shape. `lib/doc/topics`: `std.crypto  Hashes (sha256, sha1,
  md5, sha384, sha512), HMAC, PBKDF2, hex and base64, constant-time comparison, secure random bytes`.
- `lib/doc/std.rand.md`: "for secrets use `random_bytes` from std.crypto".
- [goals](goals.md) checklist and [performance-goals](performance-goals.md) targets, filled in by each stage.

## 10. Later

- **A `Hasher`** (`update`, `finish`), when a task hashes pieces that arrive over time or needs several digests in one
  pass. The stream code already keeps such a state inside.
- **More algorithms by evidence**: SHA-3 and SHAKE (arm64 has `EOR3`, `RAX1`, `XAR`, `BCAX`), BLAKE2b and BLAKE3,
  CRC-32 with the gzip work (arm64 `CRC32` instructions; Go reaches 11 GB/s here), bcrypt, scrypt or Argon2id,
  UUID v4, `hex(n: Int)`.
- **Public AEAD, signatures and key exchange** (file encryption, JWT RS256/ES256, Ed25519 webhooks such as Discord's):
  a design of their own, with key formats (raw, PEM, DER, JWK), a nonce-misuse-resistant shape for agents and an eval
  task, on top of the stage 4-5 code.
- **x86-64 kernels**: SHA-NI, AES-NI and PCLMULQDQ, written as x86 code the translator passes through.
- **Generic code speed**: shifts by a constant compiled as immediate shifts without the range check, and rotation
  patterns as `ror`; both help the reference code and agents' own bit code. Measure on the reference SHA-256 (89-91
  MB/s today).
- **The compiler's own SHA-256** (`compiler/sha256.zt`, Mach-O code signatures): done 2026-12-11, the compiler calls
  `std.crypto`'s `sha256` and the file is deleted.

## 11. TLS primitives (stages 4-5)

What a TLS 1.3 client (RFC 8446) needs, read off the handshake:

| Step | Needs |
|---|---|
| ClientHello | `random_bytes` (random, session id, the X25519 private scalar); X25519 public key |
| ServerHello, key schedule | X25519 shared secret (all-zero result rejected); HKDF-Extract and Expand with SHA-256 or SHA-384; transcript hashes |
| Records | AEAD: AES-128-GCM (mandatory to implement), AES-256-GCM, ChaCha20-Poly1305 |
| Certificate chain | RSA PKCS#1 v1.5 with SHA-256/384/512 (most CA signatures), ECDSA P-256 with SHA-256 and P-384 with SHA-384 (Let's Encrypt's ECDSA intermediates and ISRG Root X2 are P-384), RSA-PSS |
| CertificateVerify | `rsa_pss_rsae_sha256/384/512`, `ecdsa_secp256r1_sha256`, `ecdsa_secp384r1_sha384` |
| Finished | HMAC over the transcript hash, compared with `constant_time_equal` |

Decisions:

- **Where.** A standard body module only the standard library can import, `std.tls_crypto`
  (`lib/std/tls_crypto.zt`, deleted in S9: HKDF is `std.tls_keys`), with the import rule `std.native` has (from `<std>/` modules and the runtime). It uses
  std.crypto's public hashes, HMAC, `random_bytes` and `constant_time_equal`; its own functions are not public API, so
  the TLS design may move or rename them. Tested with `zontan test std.tls_crypto`. The AEAD code moved out to
  `std.tls_cipher` (`lib/std/tls_cipher.zt`, imports `std.native` only) so that std.crypto can import it
  ([aead](notes/aead.md) §6, rewritten in S4); tested with `zontan test std.tls_cipher`. RSA verification moved to
  `std.tls_rsa` (`lib/std/tls_rsa.zt`, imports `std.native` and std.crypto's hashes; sources S6,
  [note](notes/s6-rsa-bigint.md)); tested with `zontan test std.tls_rsa`.
- **Transcript hashing** hashes the handshake messages whole each time a hash is needed (four or five times over at
  most a few tens of kilobytes), so no incremental state is exposed.
- **AES-GCM**: arm64 kernels with `AESE`/`AESMC` (counter mode, four blocks interleaved) and `PMULL`/`PMULL2` (GHASH,
  Karatsuba and reduction), gated by the AES and PMULL bits; target <= 1.2x Go (AES-128-GCM over 256 MB: seal
  0.055 s, 4.9 GB/s; open 0.040 s, 6.7 GB/s here). Elsewhere a constant-time reference: bitsliced AES (64-bit words, four blocks at a time, as BearSSL's `aes_ct64`)
  and GHASH by multiplication with holes (BearSSL's `ghash_ctmul64`). Never table-based AES, whose cache timing leaks
  the key. The client offers AES-GCM first when the kernels are present and ChaCha20-Poly1305 first otherwise, as Go
  does.
- **ChaCha20-Poly1305** (RFC 8439) in Zontan: ChaCha20 on 32-bit words in `Int`, Poly1305 with 64-bit limbs. Target:
  at least 0.5 GB/s on arm64; a NEON kernel only if a TLS bench shows it matters.
- **One new intrinsic, `mul_high(a, b)`**, the high 64 bits of the unsigned 128-bit product: arm64 `UMULH`; the
  x86-64 translator decodes it into `mul` (today it knows only `SMULH`). It serves Poly1305, X25519 and every bignum.
- **X25519** (RFC 7748): field elements as five 51-bit limbs, Montgomery ladder with the swap done by masks, no branch
  or index on the scalar or on field values. Target <= 3x Go (22 us here).
- **Bignums** for RSA, P-256 and P-384: 64-bit limbs in a `List[Int]` read as unsigned, Montgomery multiplication,
  carries computed from the top bits with `ushr(..., 63)` (Zontan has no unsigned comparison). Verification only works on public data,
  so it may branch. RSA moduli from 2048 to 8192 bits, odd public exponents from 3 to 2^63 - 1 (Go's `crypto/rsa` stops
  at 2^31 - 1). ECDSA on fiat-crypto's
  Montgomery fields with nistec's complete projective formulas and Go's two-multiplication verify ([tls](tls.md) §7
  "Sources"). Targets: RSA-2048 verify <= 3x Go (21-24 us; RSA-4096 100-105 us), ECDSA P-256 verify <= 3x
  Go (33 us, Go has arm64 assembly), P-384 <= 1.2x Go (306 us, Go is generic there). A handshake verifies two to
  four signatures, so 3x Go adds well under a millisecond to a connection that waits tens of milliseconds on the
  network.
- **Key exchange is X25519 only.** RFC 8446 makes P-256 ECDHE mandatory to implement and X25519 recommended, but
  public servers accept X25519; whether a HelloRetryRequest for P-256 is worth constant-time P-256 scalar
  multiplication (stage 5's arithmetic is variable-time, for public data) is the TLS design's call. The post-quantum
  hybrid X25519MLKEM768 is later.
- **Inputs are raw**: keys and integers as big-endian `Bytes`, curve points uncompressed; DER, X.509 and signature
  encodings are the TLS design's.
- **DIT.** On arm64 CPUs with FEAT_DIT, the `set_dit` intrinsic sets `PSTATE.DIT` at the start of each AES-GCM
  seal and open (kernels or the bitsliced reference), X25519 and P-256 ECDH, and nothing clears it: the thread keeps
  DIT from its first secret-key operation on. Clearing it after each call cost about 45 ns per call on an M4 Pro
  (a quarter of a 1 KiB open), and code that runs with DIT left on measured no slower (pointer chasing, `memcpy`,
  integer loops). The kernels themselves leave it alone. x86-64 has no user-level equivalent; the docs say so.
- **Tests**: RFC 8448 (the exact bytes of a full TLS 1.3 handshake: X25519, HKDF, AES-128-GCM), RFC 8439, RFC 7748
  (including the 1,000-iteration vector), RFC 5869 (HKDF), the GCM spec's test cases, and the Wycheproof suites for
  AES-GCM, ChaCha20-Poly1305, X25519, RSA PKCS#1 v1.5 and PSS verification and ECDSA P-256/P-384 verification (edge
  cases: zero and out-of-range `r`, `s`, malformed padding, small-order points).

Stage 4 holds AES-GCM, ChaCha20-Poly1305, HKDF, X25519 and `mul_high`; stage 5 holds the bignums, RSA and ECDSA
verification. The TLS design ([tls](tls.md) §7) keeps `std.tls_crypto` where it is and adds ECDSA P-521; stages 4
and 5 are its T1 and T2. ECDSA verification later moved to `std.tls_ec` (sources S2, [note](notes/ecdsa-verify.md)) and RSA
verification to `std.tls_rsa` (sources S6, [note](notes/s6-rsa-bigint.md)).

## 12. Stages

Each stage is its own branch from `main` in a worktree (`../zontan-crypto<n>`), verified and merged before the next:
`sh tools/verify.sh <worktree>` (Linux arm64: bootstrap, golden, `--no-opt`, fuzz),
`sh tools/verify.sh --mac <worktree>`, and `sh zt-x64-golden/run.sh
<worktree> --fuzz 100` for x86-64 (never `verify.sh --x64`), one heavy suite at a time under `nice -n 10`. No stage
refreshes the bootstrap seeds: the compiler does not use std.crypto.

1. **Compiler support and the first half of the module.** Overloads in standard body modules,
   `zontan test std.<name>`, the E0204/E0205/alias diagnostics; std.crypto with `hex`, `from_hex`,
   `base64`, `base64_url`, `from_base64`, `constant_time_equal` and `random_bytes`; their kernels and
   `sys_getrandom`; tests; the SPEC row and topic for what exists; `bench/perf/encode` against its targets.
2. **Hashes, HMAC, PBKDF2.** Streams into standard functions (their first user is `sha256(stream)`), the five
   reference block functions, `crypto_kernels`, the encoders and the four arm64 hash kernels, the `Bytes`, `Str` and
   `Chunks` versions, HMAC, PBKDF2; tests, fuzzer; the full SPEC row and topic;
   `bench/perf/hash` and `bench/perf/hmac` against their targets; goals and performance-goals rows.
3. **Eval** task 025 and its numbers in [goals](goals.md).
4. **TLS primitives, symmetric** (§11), after the TLS design.
5. **TLS primitives, signatures** (§11).
