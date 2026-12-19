# std.crypto

```
import std.crypto (sha256, hmac_sha256, hex, from_hex, base64, base64_url, from_base64, constant_time_equal, random_bytes, aes_gcm_seal, aes_gcm_open)
```

Everything is pure except `random_bytes`, `aes_gcm_seal` and `chacha20_poly1305_seal`, which need `uses rand`. Each function that takes data has a `Bytes` and a
`Str` version, picked by the first argument; a `Str` stands for its UTF-8 bytes (`hex("hi")` is `"6869"`).

| Item | Meaning |
|---|---|
| `sha256(x) -> Bytes` | SHA-256, 32 bytes; `x` is `Bytes`, `Str` or `Chunks` (a file stream, read to its end). Also `sha384` (48), `sha512` (64), and `sha1` (20) and `md5` (16) for old formats only |
| `hmac_sha256(key: Bytes, message: Bytes) -> Bytes`, `(key: Str, message: Str)` | HMAC, 32 bytes. Also `hmac_sha1`, `hmac_sha384`, `hmac_sha512` |
| `pbkdf2_sha256(password: Bytes, salt: Bytes, iterations: Int, length: Int) -> Bytes` | PBKDF2-HMAC-SHA-256 (RFC 8018); `password` may be `Str`; `iterations` and `length` must be at least 1, else it aborts |
| `hex(data: Bytes) -> Str`, `hex(text: Str)` | Two lowercase digits per byte; `.upper()` for uppercase |
| `from_hex(text: Str) -> Result[Bytes, Str]` | Either case, ASCII whitespace anywhere ignored, an even number of digits |
| `base64(data: Bytes) -> Str`, `base64(text: Str)` | RFC 4648 §4 (`A-Z a-z 0-9 + /`), padded with `=` |
| `base64_url(data: Bytes) -> Str`, `base64_url(text: Str)` | RFC 4648 §5 (`-` and `_`), no padding: JWT, tokens in URLs |
| `from_base64(text: Str) -> Result[Bytes, Str]` | Either alphabet (also mixed), padding optional, ASCII whitespace ignored |
| `constant_time_equal(a: Bytes, b: Bytes) -> Bool`, `(a: Str, b: Str)` | `==` that takes the same time wherever the bytes differ |
| `random_bytes(n: Int) -> Bytes uses rand` | `n` bytes from the OS's cryptographic generator |
| `aes_gcm_seal(key: Bytes, plaintext: Bytes, aad: Bytes) -> Bytes uses rand` | AES-GCM encryption with a fresh random nonce; the result is `nonce (12) + ciphertext + tag (16)`, `plaintext.len() + 28` bytes. `key` is 16 or 32 bytes (AES-128, AES-256) |
| `aes_gcm_open(key: Bytes, sealed: Bytes, aad: Bytes) -> Option[Bytes]` | The plaintext, or `None` when the key, the `aad` or any byte of `sealed` differs from the seal, or `sealed` is shorter than 28 bytes |
| `aes_gcm_seal_with_nonce(key: Bytes, nonce: Bytes, plaintext: Bytes, aad: Bytes) -> Bytes` | Seal with the caller's 12-byte `nonce`, same layout; only for a protocol that names its nonces or for fixed test output |
| `chacha20_poly1305_seal`, `chacha20_poly1305_open`, `chacha20_poly1305_seal_with_nonce` | The same three for ChaCha20-Poly1305 (RFC 8439), 32-byte key |

- Import every function you call, also as a method: `.hex()` and `.base64()` need `hex` and `base64` in the import line.
- Digests are `Bytes`: print them with `.hex()` (`sha256("abc").hex()`), send them with `.base64()`, compare them with
  `constant_time_equal`. Hash a file without loading it: `sha256(read_chunks(path)?)` (import `read_chunks` from
  std.fs) keeps memory flat for any size. `Lines` is not accepted (E0240): lines lose their line ends.
- `md5` and `sha1` are broken for security (collisions): use them only to match an existing checksum or protocol,
  never to sign, verify passwords or detect tampering. Use `sha256` or stronger.
- Passwords: store `pbkdf2_sha256(password, random_bytes(16), 600_000, 32)` together with its salt and iteration count;
  check a login by recomputing and comparing with `constant_time_equal`. 600,000 iterations take about 0.2 s.
- A MAC is checked by recomputing it and comparing with `constant_time_equal`, never `==`.
- Method syntax reads in the order the data flows: `random_bytes(32).base64_url()`, `from_hex(s)?.len()`.
- A decoder's `Err` names the first problem and its character index (from 0, as `slice` counts); add what was being
  decoded yourself: `from_hex(field).map_err(fn(e) { "${name}: ${e}" })?`.

  | Input | `Err` text |
  |---|---|
  | a character outside the alphabet | ``` `g` at 3 is not a hex digit ```, ``` `*` at 12 is not a base64 character ``` |
  | a `0x` prefix | ``` `x` at 1 is not a hex digit (drop the 0x prefix) ``` |
  | an odd number of hex digits | `hex text has an odd number of digits (5)` |
  | `=` before the end, or a third `=` | ``` `=` at 6 is not where padding can be ``` |
  | a last group of one character | `base64 text cannot end with a single character in its last group` |

- `from_base64` ignores up to two `=` at the end and the unused low bits of the last character, as Go and Python do.
  No encoder wraps lines.
- Compare MACs, tokens, API keys and password hashes with `constant_time_equal`, never `==`: `==` stops at the first
  difference, so its time tells an attacker how much of a guess was right. Different lengths give `false` at once.
- `random_bytes` asks the OS on every call (`getrandom` on Linux, `arc4random_buf` on macOS); `seed_random` has no
  effect on it, and a task never repeats its parent's bytes. `random_bytes(0)` is `b""`; a negative `n` aborts.
  For a session token write `random_bytes(32).base64_url()`.
- `hex` and `base64` make no timing promise. Secrets are not erased from memory after use (as in Go and Python).
- Encryption: `aes_gcm_seal(key, plaintext, aad)` and `aes_gcm_open(key, sealed, aad)` are the pair to use; `aad` is
  data that is authenticated but not encrypted (a header, a file name, a version), `b""` when there is none, and
  `open` needs the same bytes. `open` gives one answer, `None`, for every failure: write your own message,
  `aes_gcm_open(key, sealed, b"").ok_or("wrong key or damaged file")?`. The tag is checked in constant time before
  any plaintext is returned.
- A key of the wrong length, and a `nonce` that is not 12 bytes, abort with the lengths found (`aes_gcm_seal needs a
  16- or 32-byte key, found 31`); check `key.len()` first when the key comes from outside. A message above 2^36
  - 32 bytes (AES-GCM) or 2^38 - 64 bytes (ChaCha20-Poly1305) aborts. Nonces other than 12 bytes and tags shorter
  than 16 are not offered.
- One key seals at most 2^32 (about 4 billion) messages with random nonces (NIST SP 800-38D §8.3); derive a new key
  before that.
- `*_seal_with_nonce`: a (key, nonce) pair seals one message, ever. A second message under the same pair gives away
  the XOR of the two plaintexts and lets an attacker forge. Use `seal` unless a protocol names the nonce. A protocol
  that does not send the nonce drops it with `sealed.slice(12, sealed.len())` and opens with
  `aes_gcm_open(key, nonce + received, aad)`; data from a tool that keeps nonce, ciphertext and tag apart opens the
  same way.
- Encrypt with a password: `salt = random_bytes(16)`, `key = pbkdf2_sha256(password, salt, 600_000, 32)`, write
  `salt + aes_gcm_seal(key, plain, b"")`; to open, split the first 16 bytes off as the salt and derive the key again
  (the example below).
- On `--target wasm` the hashes, HMAC and key derivation build and run; `hex`, `from_hex`, `base64`, `from_base64`,
  `constant_time_equal`, `random_bytes` and the ciphers are a build error there.

## Example: JWT HS256

Sign and check a token `header.payload.signature` (the signature covers the first two parts).

```
module jwt

import std.io (print)
import std.env (args)
import std.json (Json, parse_json, json_text, field, as_str)
import std.crypto (hmac_sha256, base64_url, from_base64, constant_time_equal)

const HEADER: Str = "{\"alg\":\"HS256\",\"typ\":\"JWT\"}"

fn subject_claims(name: Str) -> Json {
    JsonMap(empty_map().insert("sub", JsonStr(name)))
}

fn sign(claims: Json, secret: Str) -> Str {
    let unsigned = "${base64_url(HEADER)}.${base64_url(json_text(claims))}"
    "${unsigned}.${base64_url(hmac_sha256(secret, unsigned))}"
}

fn verify(token: Str, secret: Str) -> Result[Json, Str] {
    let parts = token.split(".")
    if parts.len() != 3 {
        return Err("a token has three parts")
    }
    let given = from_base64(parts[2]).map_err(fn(e) { "bad signature: ${e}" })?
    if !constant_time_equal(given, hmac_sha256(secret, "${parts[0]}.${parts[1]}")) {
        return Err("signature mismatch")
    }
    let payload = from_base64(parts[1]).map_err(fn(e) { "bad payload: ${e}" })?
    let text = to_text(payload).ok_or("payload is not UTF-8")?
    parse_json(text)
}

fn main() -> Result[Unit, Str] uses io, env {
    let argv = args()
    if argv.len() != 2 {
        return Err("usage: jwt <secret> <user>")
    }
    let token = sign(subject_claims(argv[1]), argv[0])
    print(token)
    let claims = verify(token, argv[0])?
    print("subject: ${field(claims, "sub").and_then(as_str).unwrap_or("?")}")
    Ok(())
}

test "a signed token verifies and a changed one does not" {
    let token = sign(subject_claims("ana"), "k")
    assert verify(token, "k") == Ok(subject_claims("ana"))
    assert verify(token, "other") == Err("signature mismatch")
    assert verify(token + "x", "k") == Err("signature mismatch")
    assert verify("a.b", "k") == Err("a token has three parts")
}

test "the signature matches a token made elsewhere" {
    let token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJhbmEifQ.jzVsfjawPDWyUs8asl5OVztbSGmLFuCUhM8da1XMuxk"
    assert sign(subject_claims("ana"), "k") == token
}
```

## Example: Basic auth

```
module basic_auth

import std.io (print)
import std.env (args)
import std.crypto (base64, base64_url, from_base64, constant_time_equal, random_bytes)

struct Credentials {
    user: Str,
    password: Str,
}

fn basic_header(c: Credentials) -> Str {
    "Basic " + base64("${c.user}:${c.password}")
}

fn parse_basic(header: Str) -> Result[Credentials, Str] {
    if !header.starts_with("Basic ") {
        return Err("not a Basic header")
    }
    let raw = from_base64(header.slice(6, header.len())).map_err(fn(e) { "bad header: ${e}" })?
    let text = to_text(raw).ok_or("bad header: not UTF-8")?
    let parts = text.split(":")
    if parts.len() < 2 {
        return Err("bad header: no `:`")
    }
    Ok(Credentials { user: parts[0], password: parts.drop(1).join(":") })
}

fn allowed(header: Str, expected: Credentials) -> Bool {
    match parse_basic(header) {
        Ok(given) => given.user == expected.user && constant_time_equal(given.password, expected.password),
        Err(_) => false,
    }
}

fn main() -> Result[Unit, Str] uses io, env, rand {
    let argv = args()
    if argv.len() != 2 {
        return Err("usage: basic_auth <user> <password>")
    }
    print(basic_header(Credentials { user: argv[0], password: argv[1] }))
    print("session token: ${random_bytes(32).base64_url()}")
    Ok(())
}

test "a header decodes back to its credentials" {
    let ana = Credentials { user: "ana", password: "s3cret:x" }
    assert basic_header(ana) == "Basic YW5hOnMzY3JldDp4"
    assert allowed(basic_header(ana), ana)
    assert !allowed(basic_header(Credentials { user: "ana", password: "guess" }), ana)
    assert parse_basic("Basic YW5h*") == Err("bad header: `*` at 4 is not a base64 character")
}
```

## Example: encrypt a file with a password

```
module vault

import std.io (print)
import std.env (args)
import std.fs (read_bytes, write_bytes)
import std.crypto (aes_gcm_seal, aes_gcm_open, pbkdf2_sha256, random_bytes)

const SALT_SIZE: Int = 16
const ITERATIONS: Int = 600_000

fn lock(password: Str, plain: Bytes) -> Bytes uses rand {
    let salt = random_bytes(SALT_SIZE)
    salt + aes_gcm_seal(pbkdf2_sha256(password, salt, ITERATIONS, 32), plain, b"vault v1")
}

fn unlock(password: Str, locked: Bytes) -> Result[Bytes, Str] {
    if locked.len() < SALT_SIZE {
        return Err("not a vault file")
    }
    let key = pbkdf2_sha256(password, locked.slice(0, SALT_SIZE), ITERATIONS, 32)
    aes_gcm_open(key, locked.slice(SALT_SIZE, locked.len()), b"vault v1").ok_or("wrong password or damaged file")
}

fn main() -> Result[Unit, Str] uses io, env, fs, rand {
    let argv = args()
    if argv.len() != 3 || (argv[0] != "lock" && argv[0] != "unlock") {
        return Err("usage: vault lock|unlock <file> <password>")
    }
    let input = read_bytes(argv[1]).map_err(fn(e) { "${argv[1]}: ${e}" })?
    if argv[0] == "lock" {
        write_bytes(argv[1] + ".vault", lock(argv[2], input)).map_err(fn(e) { "${argv[1]}.vault: ${e}" })?
    } else {
        let plain = unlock(argv[2], input).map_err(fn(e) { "${argv[1]}: ${e}" })?
        write_bytes(argv[1] + ".open", plain).map_err(fn(e) { "${argv[1]}.open: ${e}" })?
    }
    print("done")
    Ok(())
}

test "a locked file opens with its password only" uses rand {
    let locked = lock("correct horse", to_bytes("meet at noon"))
    assert locked.len() == 16 + 12 + 12 + 16
    assert unlock("correct horse", locked) == Ok(to_bytes("meet at noon"))
    assert unlock("wrong horse", locked) == Err("wrong password or damaged file")
    assert unlock("correct horse", b"short") == Err("not a vault file")
}
```
