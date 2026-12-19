# TLS: https in std.net

Agents call HTTPS APIs more than anything else on the network, and before stage T5 `http_get("https://...")` was
`BadRequest("... https needs TLS, which std.net does not have yet")` ([goals](goals.md), capability checklist: "TLS
client with embedded roots: missing"). This document settles the TLS 1.3 client (RFC 8446): what agents write, the
protocol profile, certificates and the embedded root store, the failures an agent sees, where the code lives and how
programs that never use TLS keep paying nothing, the constant-time rules for key exchange, the speed and resource
targets, the tests and the stage plan. Goal 2's policy holds: everything is Zontan, nothing calls a C library or
another program, and the build host's trust roots are embedded in the binary so it runs in `FROM scratch`. The primitives come from
[crypto](crypto.md) §11; its §1-§10 are not reopened.

## Decisions at a glance

| Question | Decision |
|---|---|
| Surface | no new module: `http_get`, `http_post` and `http_request` accept `https://` URLs; `connect_tls(host, port) -> Result[Conn, NetError]` for other protocols; `start_tls(conn, host)` for STARTTLS protocols (§1.1); `set_ca_certs(pem)` to trust a private CA; all in `std.net` |
| Connection type | the same `Conn`: `read`, `write`, `read_bytes`, `write_bytes`, `read_all`, `set_timeout`, `close`, `write_request` and `read_response` work on a TLS connection unchanged |
| Errors | `NetError` gains `BadCertificate(Str)` (the server's identity could not be checked); TLS protocol failures from the server are `BadResponse(Str)`; no TLS-specific error type |
| Effects | `net` only; the handshake also reads the clock, `SSL_CERT_FILE` and secure random bytes under it |
| Versions | TLS 1.3, and TLS 1.2 (ECDHE and AEAD suites only, extended master secret required, no renegotiation) since T7 |
| Key exchange | X25519; P-256 (secp256r1, constant time) after a HelloRetryRequest or in TLS 1.2; HelloRetryRequest handled; X25519MLKEM768 later, encodings fixed in §2 |
| Cipher suites | `TLS_AES_128_GCM_SHA256`, `TLS_AES_256_GCM_SHA384`, `TLS_CHACHA20_POLY1305_SHA256`; AES first when the CPU has AES and PMULL, ChaCha20 first otherwise |
| Signatures | ECDSA P-256, P-384 and P-521 with SHA-256/384/512, RSA-PSS and (in certificates and TLS 1.2 ServerKeyExchange) RSA PKCS#1 v1.5, RSA 2048 to 8192 bits; no SHA-1, no Ed25519 |
| Not supported | 0-RTT, session resumption, client certificates (an empty one is sent when asked), server-side TLS, ALPN, OCSP, CRLs, Certificate Transparency |
| Trust | the build host's CA bundle, embedded at build time as subject + public key + constraints (macOS 122 roots, 58 KB); the system bundle at run time when none was embedded; `set_ca_certs(pem)` or `SSL_CERT_FILE` replaces them; Zontan ships no root data ([sources](sources.md) §9, stage S3) |
| Verification | chain building with backtracking, dates, `basicConstraints`, path length, key usage, EKU, name constraints, SAN names and IP addresses with RFC 6125 wildcards; no Common Name fallback |
| Where | internal standard body modules: `std.tls` (the hook entries over `std.tls_client`), `std.tls_client` (the handshake and the session), `std.tls_keys` (HKDF and the key schedule), `std.tls_record` (records), `std.tls_cert` (certificates), `std.tls_wire` (the TLS byte cursor and the mutation helpers), `std.tls_roots` (the store the compiler builds from the host bundle), `std.tls_rsa` (RSA verification, [s6-rsa-bigint](notes/s6-rsa-bigint.md)), `std.tls_cipher` (AES-GCM and ChaCha20-Poly1305, [aead](notes/aead.md) §6), `std.tls_x25519` and `std.tls_f25519` (X25519); none importable by user programs |
| Paying nothing | the TLS modules are checked, compiled and linked only into programs that call a TLS-capable function (`connect_tls`, `set_ca_certs`, `http_get`, `http_post`, `http_request`); every other program is built as before |
| Constant time | X25519 is a Montgomery ladder with masked swaps, wrapping arithmetic and no branch or index on secrets; P-256 ECDH uses masked table selection and complete formulas; signature checks see public data only and may branch |
| Speed | handshake CPU <= 2x Go, bulk transfer <= 1.2x Go on arm64, https binary <= 1 MB stripped, https build <= 0.2 s (§8) |
| Sources | nothing is invented: T1-T6 port every algorithm from a named proven or battle-tested implementation (fiat-crypto, BearSSL, Go's crypto tree), structure kept 1:1 so a reviewer can diff side by side (§7 "Sources"); later work follows [sources](sources.md): algorithms from specifications and papers, code of Zontan's own, upstream only as a test-time oracle, the ports replaced stage by stage |
| Tests | RFC 8448 replayed through the pure handshake core, Wycheproof and RFC vectors for the primitives, generated certificate chains, x509-limbo for path validation, BoGo for the protocol, Go's `crypto/tls` as the interop server in every verify, mutation tests of every parser, an opt-in live survey |

## 1. Surface

```
import std.net (http_get, connect_tls, set_ca_certs, read_all, write, close, NetError)

pub fn connect_tls(host: Str, port: Int) -> Result[Conn, NetError] uses net
pub fn set_ca_certs(pem: Str) -> Result[Unit, NetError] uses net
pub enum NetError { ..., BadCertificate(Str) }
```

- `http_get("https://api.example.com/v1/items")` works with the import it has today. `https://` defaults to port
  443; everything net.md says about URLs, headers, timeouts, bodies and non-2xx statuses holds. `write_request`
  accepts `https://` URLs too (it only takes the host and path from them); the connection decides whether bytes are
  encrypted.
- `connect_tls(host, port)` resolves and connects as `connect` does, then runs the handshake with `host` as the
  server name: sent as SNI (unless `host` is an IP literal), and checked against the certificate. The handshake is
  bounded by 30 s (the HTTP timeout); afterwards the connection has no timeout, as after `connect`, until
  `set_timeout`. `conn.peer` is the address connected, as for TCP.
- Under a run policy ([capabilities](capabilities.md) §4.5) `connect_tls` must reach the network through
  `connect_result` behind the same check as `connect` (`allowed_net` in `lib/runtime.zt`, before any DNS query), with
  its own `checked_connect_tls` wrapper in `policy_wrappers()` (`compiler/ir.zt`); `https://` URLs pass the host check
  of `checked_http_request` already.
- `set_ca_certs(pem)` makes every later TLS handshake in this process, and in tasks forked after the call, trust
  exactly the CA certificates in `pem` (PEM text with one or more `CERTIFICATE` blocks; other blocks are skipped)
  instead of the default roots. `set_ca_certs("")` goes back to the default order below. It returns
  `BadCertificate("CA certificates: <problem>")` and changes nothing when the text holds no certificate or one of
  them cannot be used as a root (bad DER, unsupported key). Kubernetes, Docker, internal services and corporate
  proxies are the users: `set_ca_certs(read_file(ca_path)?)?` once in `main`.
- Without `set_ca_certs`, the first handshake settles the roots in this order ([sources](sources.md) §9):
  1. `SSL_CERT_FILE` at run time, when set: that PEM bundle (OpenSSL's, curl's and Python's convention; Go's on
     Linux). Like a system bundle, certificates that cannot be roots (bad DER, unsupported or RSA-1024 keys) are
     skipped; an unreadable file or one with no usable root is `BadCertificate("SSL_CERT_FILE=<path>: <problem>")`
     from that handshake, and the next handshake looks again. `SSL_CERT_DIR` is not read.
  2. The roots embedded at build time: `zontan build` (and `run`, `test`) of a program that calls a TLS-capable
     function reads the bundle named by `SSL_CERT_FILE` as set for the build, else the first of
     `/etc/ssl/certs/ca-certificates.crt`, `/etc/pki/tls/certs/ca-bundle.crt`, `/etc/ssl/ca-bundle.pem`,
     `/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem`, `/etc/ssl/cert.pem` that exists, and embeds its usable
     roots. `SSL_CERT_FILE` naming a directory or an unreadable file fails the build (E0204 at the `std.net`
     import); no bundle on the build host embeds nothing, silently. A cross build (`--target linux-arm64` on macOS)
     embeds the build host's bundle; set `SSL_CERT_FILE` for the build to pin another one. Two builds with one
     bundle give the same binary.
  3. When nothing was embedded: the first system bundle path above that reads and holds a usable root, read once.
  4. Otherwise `BadCertificate("<host>:<port>: no trusted root certificates: none were embedded at build time and no
     system CA bundle was found; install the ca-certificates package, set SSL_CERT_FILE to a PEM bundle, or call
     set_ca_certs(pem)")`, and the next handshake looks again.
- No option turns verification off. The error for an unknown issuer says how to trust it (§4); a self-signed
  development certificate is trusted by passing that certificate to `set_ca_certs`.
- `Conn` now follows `File`'s rules (docs/bytes.md §4), for TCP connections too since the type is the same: it
  cannot be built with a literal, compared with `==` or turned into text (E0247, pointing to `conn.peer`), because a
  TLS one carries the session keys. Copies share the session.
- A TLS connection belongs to the process that opened it. Using it from a task forked after the handshake is
  `NetOther("<peer>: a TLS connection cannot be used from another task; connect in the task that uses it")`, since
  both processes would send records with the same sequence numbers.
- `close(conn)` sends `close_notify` before closing the socket (best effort, no error). `read` returns `""` after
  the server's `close_notify`, and also when the socket closes at a record boundary without one (Go does the same;
  HTTP bodies with a length or chunks detect truncation themselves). A close inside a record is `Closed`.
- wasm: a build error, as for every program that uses `std.net`.

What an agent writes, a JSON API behind a private CA:

```
set_ca_certs(read_file(ca_path)?)?
let response = http_request("GET", "https://inventory.internal/v1/items", ["Authorization: Bearer ${token}"], "")?
if response.status != 200 {
    return Err("inventory answered ${response.status}")
}
let items = parse_json(response.body)?
```

A raw protocol (SMTP on port 465, a custom line protocol):

```
let conn = connect_tls("smtp.example.com", 465)?
set_timeout(conn, 10_000)?
let greeting = read(conn)?
write(conn, "EHLO agent.example.com\r\n")?
```

Keep-alive against one host is the net.md loop over `write_request` and `read_response` on a `connect_tls`
connection; `http_get` makes a new connection (and a new handshake) per call.

### 1.1 `start_tls`: TLS on an open connection

Gap row 12 of [goals](goals.md#general-purpose-coverage) (shape S25, SMTP on port 587) and PostgreSQL's SSLRequest
([database](database.md) §2) speak a few plaintext lines, then the client starts TLS on the same socket.

```
pub fn start_tls(conn: Conn, host: Str) -> Result[Conn, NetError] uses net
```

```
let conn = connect("smtp.example.com", 587)?
expect_reply(conn, "220")?
write(conn, "EHLO agent.example.com\r\n")?
expect_reply(conn, "250")?
write(conn, "STARTTLS\r\n")?
expect_reply(conn, "220")?
let conn = start_tls(conn, "smtp.example.com")?
```

- The handshake is `connect_tls`'s, unchanged: `host` is the server name (SNI unless an IP literal) and the name the
  certificate must carry, the roots of §1 (`set_ca_certs`, `SSL_CERT_FILE`, embedded, system), the 30 s bound,
  §4's errors with the prefix `<host>:<port>`, the port taken from `conn.peer`. The result's `peer` is `conn.peer`.
- `conn` must be a TCP connection: one that already speaks TLS gives `NetOther("<peer>: start_tls: the connection
  already speaks TLS")`. A connection from `accept` is accepted too (the handshake is a client's either way).
- The result is a new `Conn` value; the argument still names the same socket without TLS, so a write through it
  would put plaintext into the TLS stream. The examples shadow it (`let conn = start_tls(conn, host)?`), and so
  should a program. Why not change `conn` in place: a TCP `Conn`'s hidden `tls` list is empty and shared by every
  copy, so the session has nowhere to go; Go's `tls.Client(raw, config)` has the same two values.
- On failure the socket is left open, in no usable state, and the program closes `conn`. Why not close it as
  `connect_tls` does: the program still holds `conn`, and a later `close(conn)` would close a descriptor number that
  another connection may have reused.
- Bytes read before `start_tls` are the program's: std.net keeps no buffer for a TCP connection, so the handshake
  reads only what the server sends after it. A protocol that waits for a go-ahead (`220`, PostgreSQL's `S`) must
  refuse any byte that came in the same read after it: an attacker on the path who appends plaintext there would
  otherwise have it read as if it came over TLS (CVE-2011-0411 in SMTP servers, CVE-2021-23222 in libpq).
  The PostgreSQL client does (database §9); bytes after the go-ahead that arrive later are handshake input and fail it.
- Run policy: none of its own. The socket came from `connect` or `accept`, which the policy already checked; `host`
  only names the certificate to expect. Under the kernel layer the bundle reads are those of `connect_tls`
  ([sandbox](sandbox.md) §3.2).
- `start_tls` is TLS-capable (§7, `tls_capable()`): a module that imports it links std.tls, so the PostgreSQL client
  links it into every program that imports it, `sslmode=disable` or not (the scheme of §7's last point
  holds: the mode is run-time data). wasm refuses it with the rest of std.net.
- E0204 hints (`suggest.zt`): `starttls`, `start_ssl`, `upgrade_tls`, `tls_upgrade` → `start_tls`.
- Tests: `tests/tls/starttls.zt` against the Go fixture's SMTP listener (a second port: SMTP greets first, so it
  cannot share the TLS port's first-byte dispatch): a mail sent after STARTTLS, a wrong host name, a server that
  sends plaintext instead of its handshake and `start_tls` twice; it is also the S25 proof.

## 2. Protocol profile

The client implements RFC 8446 for one role and one shape of handshake: full handshake, server authenticated by
certificate, no PSK.

**Behaviour since S9** ([note](notes/s9-tls-client.md) §5.12, §8.4; each is pinned by a test): server extensions
follow RFC 8446 §4.2 and §4.4.2 strictly (an unsolicited one fails); a ChangeCipherSpec after the server's Finished
is `unexpected_message`; the dummy ChangeCipherSpec is sent only in compatibility mode, once, and before a protected
alert that precedes the client's own; the client starts a KeyUpdate before AES-GCM's usage limit (RFC 8446 §5.5); the
second ClientHello's record version is `0x0303` and both downgrade sentinels are refused when TLS 1.3 was offered;
a duplicated extension is `decode_error` before any offer check; warning alerts before the ServerHello are harmless;
a Finished of the wrong length is `decrypt_error`; an inner plaintext over 2^14 + 1 bytes is `record_overflow`.
TLS 1.2: a HelloRequest during the handshake is `unexpected_message`; a ServerHello extension the client sent but
TLS 1.2 does not allow there is `illegal_parameter` (`supported_groups` is ignored); the server's handshake data must
end at the ServerHelloDone's record boundary. A send error during the handshake reaches the caller as the runtime's
error; only a read-side connection reset becomes `Closed`.

### ClientHello

| Field or extension | Value |
|---|---|
| record version, `legacy_version` | `0x0301`, `0x0303` |
| `random` | 32 bytes from `random_bytes` |
| `legacy_session_id` | 32 random bytes (middlebox compatibility mode, RFC 8446 D.4) |
| `cipher_suites` | `0x1301`, `0x1302`, `0x1303` with ChaCha20 (`0x1303`) first when `crypto_kernels()` lacks AES or PMULL, then the six TLS 1.2 suites `0xc02b`, `0xc02f`, `0xc02c`, `0xc030`, `0xcca9`, `0xcca8` (ChaCha20 first among them on the same condition) |
| `server_name` (0) | the host name without a trailing dot; absent for IP literals (RFC 6066) |
| `supported_groups` (10) | `x25519` (`0x001d`), `secp256r1` (`0x0017`) |
| `ec_point_formats` (11) | `uncompressed` |
| `key_share` (51) | one X25519 share; after a HelloRetryRequest for `secp256r1`, one P-256 share |
| `signature_algorithms` (13) | `0x0804`, `0x0403`, `0x0805`, `0x0806`, `0x0503`, `0x0603` (Go's TLS 1.3 list without Ed25519), then `0x0401`, `0x0501`, `0x0601` for TLS 1.2 ServerKeyExchange |
| `signature_algorithms_cert` (50) | `0x0804`, `0x0403`, `0x0805`, `0x0806`, `0x0401`, `0x0501`, `0x0601`, `0x0503`, `0x0603` (Go's certificate list without Ed25519 and SHA-1) |
| `extended_master_secret` (23) | empty |
| `renegotiation_info` (`0xff01`) | one zero byte |
| `supported_versions` (43) | `0x0304`, `0x0303` |
| `cookie` (44) | only in a second ClientHello, echoing a HelloRetryRequest's |

Extensions are written in the order 0, 10, 11, 13, 50, 23, 0xff01, 43, 44, 51. No `psk_key_exchange_modes`,
`pre_shared_key`, `early_data`, ALPN, `status_request` or GREASE. Without ALPN a server cannot pick HTTP/2, so it
speaks HTTP/1.1, which is what std.net reads.

### Server flight

- **ServerHello**: version selection as in the [T7 note](notes/tls12.md) §5.2: `supported_versions` saying TLS 1.3
  continues here; none and `legacy_version` `0x0303` is TLS 1.2 (below), unless the random ends in the TLS 1.3
  downgrade sentinel, which is `illegal_parameter`; anything older is `protocol_version`. In TLS 1.3 the cipher suite
  must be one offered, the `key_share` must be X25519 with a 32-byte share (or P-256 with 65 bytes after a
  HelloRetryRequest), `legacy_session_id_echo` must match. An all-zero X25519 result is rejected.
- **HelloRetryRequest** (the ServerHello with the special random): one is allowed. A request for `secp256r1` is
  answered with a P-256 share; for any other group the handshake stops with `BadResponse("<peer>: the server requires
  key exchange group secp384r1; std.net offers x25519 and secp256r1")`. If it only adds a cookie, the second
  ClientHello carries it with the same share (Go makes a new share only for a new group), and the transcript starts
  with the `message_hash` construction of §4.4.1. A second HRR, or one that changes nothing, is `BadResponse`.
- **EncryptedExtensions**: Go's checks: ALPN, `early_data` or `quic_transport_parameters`, which the client never
  offers, are protocol errors; other extensions are skipped.
- **CertificateRequest**: remembered; the client answers with an empty `Certificate` before its `Finished`. A server
  that insists then sends an alert, reported as such.
- **Certificate**: the chain, checked as in §3. Extensions inside certificate entries (OCSP, SCT) are ignored.
- **CertificateVerify**: the leaf's key verifies the signature over 64 spaces, `"TLS 1.3, server CertificateVerify"`,
  a zero byte and the transcript hash. The scheme must be one offered and match the key: ECDSA schemes bind the
  curve (`0x0403` needs a P-256 key), RSA keys use PSS (`0x0804`-`0x0806`, salt the hash's length); PKCS#1 v1.5 is
  refused here as RFC 8446 requires.
- **Finished**: HMAC over the transcript with the server's finished key, compared with `constant_time_equal`.
- The client then sends its dummy ChangeCipherSpec (always, as Go does), its empty `Certificate` if asked, and its
  `Finished`. The server's ChangeCipherSpec records (one byte `0x01`) are skipped wherever they arrive, as in Go; any
  other value is an error, and more than 16 skipped records in a row (CCS, empty application data, `user_canceled`;
  Go's `maxUselessRecords`) end the connection.

The key schedule is RFC 8446 §7 with the suite's hash (SHA-256 or SHA-384): HKDF-Extract and HKDF-Expand-Label over
std.crypto's HMAC, and the transcript hashed whole each time a hash is needed (crypto §11).

### TLS 1.2

Since T7 a server that picks TLS 1.2 gets ECDHE with X25519 or P-256 and one of the six AEAD suites, the master
secret from the extended master secret (RFC 7627, required), a signed ServerKeyExchange (ECDSA, or RSA PKCS#1 v1.5 or
PSS), the TLS 1.2 PRF, explicit-nonce AES-GCM records and the ChaCha20 records of RFC 7905, and no renegotiation. The
steps, checks and record rules are in the [T7 note](notes/tls12.md) §5.4-§5.5; the TLS 1.3 key schedule and flight
above do not apply.

### Records

- Inner plaintext up to 2^14 bytes, ciphertext up to 2^14 + 256; anything larger is `BadResponse`. The nonce is the
  traffic IV XOR the 64-bit sequence number. Zero padding is stripped by scanning back for the content type. The
  client sends no padding.
- Handshake messages may be split across records or share one; a message is at most 64 KiB, `Certificate` at most
  256 KiB (Go's limits). Application data and handshake data never interleave inside the handshake.
- Each `write` is cut into records of at most 2^14 bytes and sent with as few system calls as the buffer allows; small
  writes are not merged.
- After the handshake: `NewSessionTicket` is parsed and dropped; `KeyUpdate` from the server replaces the read key
  and, when it asks, the client sends its own `KeyUpdate` at once and replaces its write key. Like Go, the client
  never starts a key update itself (RFC 8446 §5.5 allows about 2^24.5 full records, some 370 GB, per AES-GCM key); a
  sequence number that would wrap at 2^64 ends the connection where Go panics. Any other handshake message after
  `Finished` is an error.
- Alerts: `close_notify` ends the stream; `user_canceled` is ignored; every other alert ends the connection with
  `BadResponse("<peer>: the server sent TLS alert <name>")`. On its own errors the client sends the matching fatal
  alert (`bad_certificate`, `decrypt_error`, `unexpected_message`, `decode_error`, `illegal_parameter`,
  `protocol_version`, `handshake_failure`) and closes; later calls on the connection return the same error.

### Key exchange and post-quantum encodings

X25519 comes first and gets the one `key_share`. Since T7 `secp256r1` is offered too (RFC 8446 makes it mandatory to
implement; the live survey of §9 found hosts that need it): a server that wants it sends a HelloRetryRequest, and TLS
1.2 ECDHE can use it, both through the constant-time P-256 scalar multiplication of `std.tls_ec`.

The post-quantum hybrid is fixed now so the ClientHello code is shaped for a list of shares:

| Group | Code | Client share | Server share | Shared secret |
|---|---|---|---|---|
| `x25519` | `0x001d` | 32 bytes | 32 bytes | X25519 output |
| `X25519MLKEM768` | `0x11ec` | ML-KEM-768 encapsulation key (1184) then X25519 share (32) = 1216 bytes | ML-KEM-768 ciphertext (1088) then X25519 share (32) = 1120 bytes | ML-KEM secret (32) then X25519 secret (32) |
| `secp256r1` | `0x0017` | `0x04` + X + Y = 65 bytes | 65 bytes | X coordinate, 32 bytes |

When the hybrid lands, `supported_groups` lists `X25519MLKEM768` then `x25519` and `key_share` carries both shares
(the order Chrome and Go use), so a server without ML-KEM still answers in one round trip. ML-KEM (FIPS 203) needs
SHA3-256, SHA3-512, SHAKE128 and SHAKE256, which std.crypto does not have yet; that is its own stage (§12).

## 3. Certificates

### Parsing

- DER only, strictly: definite minimal lengths, every length within its parent, no trailing bytes. A
  `std.tls_cert` cursor reads `Bytes` with checked operations and returns `Err` for every malformed input; nothing on
  the parsing path can abort (the mutation tests of §9 hold it to that).
- From each certificate: the raw `tbsCertificate` (signed bytes), the version (1 to 3 as in Go; v1 and v2 carry no
  extensions, so only an anchor can be one), the signature algorithm (outer and inner
  must match), raw issuer and subject names, validity, the `subjectPublicKeyInfo`, and the extensions
  `basicConstraints`, `keyUsage`, `extKeyUsage`, `subjectAltName`, `nameConstraints`, `authorityKeyIdentifier` and
  `subjectKeyIdentifier`. An unknown extension marked critical rejects the certificate when it is on the path (an
  anchor's extensions are not read). CRL distribution points, authority information access and the SCT list are
  recognised and not used; authority information access and certificate policies must be a non-empty SEQUENCE OF
  SEQUENCE, policyMappings, policyConstraints and inhibitAnyPolicy a SEQUENCE, SEQUENCE and INTEGER; any of them
  marked critical counts as an unknown critical extension. A certificate has at most 256 extensions and none twice,
  key identifiers are never critical, the serial number is positive and minimal, and each `subjectAltName` entry is
  a context-class GeneralName of form 0 to 8 (an `iPAddress` entry 4 or 16 octets).
- Keys: `rsaEncryption` (modulus 2048 to 8192 bits, odd exponent from 3 to 2^63 - 1) and `id-ecPublicKey` on P-256, P-384 and
  P-521 (uncompressed points on the curve). These bounds bind issuers and anchors. The leaf's key is the one the
  server signs CertificateVerify with, so it is checked there: a leaf with a key of another type (Ed25519, ML-DSA,
  DSA, P-192) passes the chain check with no usable key, a leaf RSA key outside 2048-8192 bits passes it as read,
  and the handshake fails at CertificateVerify. Signatures: `sha256/384/512WithRSAEncryption`, `RSASSA-PSS` with SHA-256,
  SHA-384 or SHA-512, MGF1 with the same hash and a salt of the hash's length, `ecdsa-with-SHA256/384/512` in any
  combination with the curves (Let's Encrypt signs P-256 leaves with P-384 keys using SHA-384). SHA-1 signatures are
  refused with a message that says so.
- Names are read for errors as `CN=..., O=...` text from the common attribute types; matching never uses that text.
- A leaf that does not parse fails the handshake with the parse error; another presented certificate that does not
  parse is only skipped as a candidate issuer.

### Chain building

The leaf is the first certificate. From it, the client looks for an issuer among the other presented certificates and
the trust anchors: a candidate's subject must equal the child's issuer byte for byte, and when both key identifiers
are present they must match. Anchors are tried before presented certificates, so a chain stops at the first trusted
root even when the server also sends a cross-signed copy of it. A candidate that fails a check is skipped and the
search backtracks, so an expired cross-sign does not hide a good path. A candidate's signature is checked when it
joins the path, after its cheap checks (validity, CA flags, key usage, path length, EKU, critical extensions), so a
search that never reaches an anchor is bounded too. Limits: at most 64 presented certificates, at most 100 signature
checks per handshake (Go's `maxChainSignatureChecks`, which also bounds the path length; Go has no separate depth
limit, so none is added), and at most 262,144 name-constraint comparisons (names times subtrees) per path, which
real chains stay far below (x509-limbo's `nc-dos` cases need about 4.2 million). When no path succeeds, the error
is the first failure of the candidate that got furthest up the chain; a complete path that fails its name
constraints counts as furthest.

Every certificate in the path except the anchor must:

- have `notBefore <= now <= notAfter` (wall clock from `now_nanos`; UTCTime years below 50 are 20xx);
- if it issues another certificate in the path: `basicConstraints` with `cA` true, `keyCertSign` when `keyUsage` is
  present, and a `pathLenConstraint`, when present, at least the number of intermediates below it;
- if it carries `extKeyUsage`: include `serverAuth` or `anyExtendedKeyUsage` (also on intermediates, as Go checks);
- satisfy the `nameConstraints` of every CA above it (a self-issued intermediate is exempt, the leaf never is) for
  `dNSName`, `iPAddress`, `directoryName` (the subject and `directoryName` entries), `rfc822Name` and URI subtrees
  (RFC 5280 §4.2.1.10). A subtree of another form, or one with a `minimum` or `maximum`, fails the path only when a
  certificate below carries a name of that form; malformed constraints fail the path; a DNS name that is not well
  formed (an empty label, a leading or trailing dot) is never inside a permitted subtree and always inside an
  excluded one;
- carry a signature that its issuer's key verifies.

An anchor contributes its subject, key and name constraints and nothing else: its validity, extensions and
`basicConstraints` are not read, because the store does not carry them (as in webpki) and bundle maintainers remove
roots before they expire. x509-limbo's expired root, root with an unknown critical extension and root without
`basicConstraints` expect a failure and stay on the skip list for that reason. A leaf whose subject and key equal an anchor's is accepted as a path of one: a
self-signed development certificate passed to `set_ca_certs` works.

### Server name

- A DNS host is compared, ASCII case-insensitively and without a trailing dot, with the leaf's `dNSName` entries; a
  wildcard is allowed only as the whole leftmost label (`*.example.com` matches `api.example.com`, not
  `example.com` or `a.b.example.com`). The Common Name is never used (Go dropped it in 1.15).
- An IP literal host is compared with the `iPAddress` entries (4 or 16 bytes).
- Non-ASCII host names never reach TLS: the resolver already refuses them (net.md).

### The root store

From [sources](sources.md) §9 (stage S3) Zontan ships no root data: the compiler embeds the build host's CA bundle,
and the runtime reads the system bundle when nothing was embedded (§1 has the order).

- **Build-time reduction**: `compiler/ca_bundle.zt` finds the bundle (§1), splits it into `CERTIFICATE` blocks (RFC
  7468: boundaries start a line, blanks inside base64 lines and CRLF ignored; `TRUSTED CERTIFICATE` blocks, OpenSSL's
  form with aux trust data, are skipped), walks each certificate's DER (X.690, RFC 5280 §4.1: minimal lengths,
  positive serial, equal inner and outer signature algorithms, extensions only in v3, no duplicate extension) and
  keeps roots with an RSA 2048-8192 or P-256/384/521 key, the first of duplicates. Unusable blocks are skipped. The
  loader turns the store into the `std.tls_roots` module (`pub const ROOTS: Bytes`) in memory, only for programs that
  import a TLS-capable function: other binaries do not change.
- **Format**: one `Bytes` constant holding, per root, the DER subject, the DER `subjectPublicKeyInfo` and the DER
  name constraints value (usually empty), each with a 2-byte length. It lands in the binary's read-only data with no
  parsing at startup; a handshake scans it for subjects.
- **Size**, macOS 26 `/etc/ssl/cert.pem` (2026-11-23): 123 blocks, 122 roots (one has a negative serial number, which
  RFC 5280 §4.1.2.2 forbids), 58,287 bytes from a 322,786-byte bundle, about 2 ms to reduce. The walk uses `Str`
  and `List[Int]`, not `Bytes`: it was written when wasm had no `Bytes`. It is a copy of `std.tls_store`'s
  `parse_bundle_roots` and gives way to it once the seeds carry that module ([direction](direction.md) §9, decision 6).
- **Bundle mode**: system bundles, the build-host bundle and `SSL_CERT_FILE` skip what cannot be a root;
  `set_ca_certs` stays strict and names the first bad certificate. The run-time parse (`parse_bundle_roots` in
  `std.tls_store`) and the build-time walk give the same store: a golden job checks it on the build host's bundle and
  on `tests/tls/bundle/junk.pem`. The one known difference: the walk does not check that an EC point is on its curve,
  so such a root is embedded and fails later as an anchor.
- **Custom roots** from `set_ca_certs`, `SSL_CERT_FILE` or the system bundle are parsed once into the same format and
  kept for the process, so a handshake reads one format either way.
- **Lost** with the Mozilla data (sources.md §9): distrust-after dates and the server-auth trust bit; a bundle's roots
  are trusted for server authentication as they are.

### Not checked

Revocation (OCSP, CRLs, stapled responses), Certificate Transparency, certificate policies, and the leaf's
`keyUsage`, as in Go. Short-lived certificates are the industry's answer to revocation; a task that needs pinning or
revocation reopens this.

## 4. Failures an agent sees

Every message starts with the endpoint the program gave (`host:port`), as net.md's do. Examples, exact wording settled
in the stage that writes them:

| Situation | Error |
|---|---|
| issuer not trusted | `BadCertificate("localhost:8443: certificate chain for localhost ends at \"CN=Dev CA\", which is not a trusted root; pass that CA to set_ca_certs to trust it")` |
| name mismatch | `BadCertificate("api.example.com:443: certificate is for *.other.net, other.net, not api.example.com")` (the leaf's DNS and IP names, in order) |
| expired / not yet valid | `BadCertificate("old.example.com:443: certificate for old.example.com expired on 2026-10-01 (now 2026-11-21)")`, `... is not valid until ...` (a wrong clock shows here) |
| CA flags, path length, EKU, name constraints | `BadCertificate("x:443: \"CN=Intermediate\" is not allowed to issue certificates")`, `... is not valid for servers (extended key usage)` (naming the certificate that carries the EKU), `... DNS name \"api.other.com\" violates the name constraints of \"CN=...\" (not permitted)`, `... (excluded by \"evil.example.com\")` |
| unsupported critical extension, malformed leaf | `BadCertificate("x:443: \"CN=...\" has an unsupported critical extension")`, `BadCertificate("x:443: the server's certificate does not parse: x509: malformed certificate")` (or `duplicate extension`, `more than 256 extensions`, `negative serial number`, ...) |
| chain too long or too costly | `BadCertificate("x:443: the server sent 65 certificates; at most 64 are accepted")`, `... certificate chain for x needs more than 100 signature checks`, `... the name constraints of \"CN=...\" need more than 262144 comparisons` |
| weak or unsupported | `BadCertificate("x:443: \"CN=...\" is signed with SHA-1, which is no longer accepted")`, `... has a 1024-bit RSA key; at least 2048 bits are needed` |
| bad signature, bad CertificateVerify | `BadCertificate("x:443: the signature of \"CN=...\" does not verify")`, `BadCertificate("x:443: the server's handshake signature does not verify")` |
| TLS 1.1 or older, downgrade, no EMS, other group | `BadResponse("x:443: the server sent TLS alert protocol_version: it speaks neither TLS 1.2 nor TLS 1.3, the versions std.net offers")`, `BadResponse("x:443: the server's random says a TLS 1.3 server was downgraded to TLS 1.2 (RFC 8446 section 4.1.3); ...")`, `BadResponse("x:443: the server does not support the extended master secret (RFC 7627), which std.net requires for TLS 1.2")`, `BadResponse("x:443: the server requires key exchange group secp384r1; std.net offers x25519 and secp256r1")` |
| server alert | `BadResponse("x:443: the server sent TLS alert handshake_failure")` |
| broken protocol | `BadResponse("x:443: TLS record failed authentication")`, `... unexpected TLS message certificate_request after Finished`, `... TLS record of 20000 bytes is over the limit` |
| plain HTTP server on the port | `BadResponse("x:80: the server did not answer with TLS (it sent \"HTTP/1.1 400\")")` |
| socket | `Closed("x:443: connection closed during the TLS handshake")`, `Closed("x:443: connection reset during the TLS handshake")`, `Timeout("x:443: TLS handshake took more than 30 s")`, the usual connect errors |
| custom roots | `BadCertificate("CA certificates: the text has no -----BEGIN CERTIFICATE----- block")` |

`BadCertificate` means "do not retry, fix trust, the name or the clock"; `Timeout`, `Refused`, `Closed` and
`Unreachable` keep meaning "the network, maybe retry". The std.net topic says so in one line.

## 5. Secrets and timing

Decision of 2026-12-11 ([direction](direction.md) §9): TLS is not described as production-ready until the statistical
timing test for secret-dependent code passes and an outside review is done.

The crypto §4 rules hold. For TLS in particular:

- **X25519** (the only secret-key operation the client performs): field elements as five 51-bit limbs; products with
  `wrapping_mul` and `mul_high`, sums with `wrapping_add`, carries with shifts and masks; the Montgomery ladder runs
  255 steps whatever the scalar, swapping with a mask computed from the scalar bit; the final inversion is a fixed
  addition chain (Fermat), never a variable-time Euclid. No `if`, `match`, `&&`, `==`, `%`, `/`, indexing or checked
  arithmetic touches a secret value: checked `+` and `*` branch on overflow, and division is not constant-time on
  every CPU. The ladder runs with DIT set on arm64 CPUs that have it, and DIT stays set afterwards (crypto §11).
- **A test holds the compiler to it**: the IR of the ladder step and of field multiplication, after all passes, has no
  conditional branch and no memory index derived from the scalar (a small checker over `zontan ir` output in
  `tests/tls`). One run covers linux-arm64 and x86-64: the IR does not depend on the target and x86-64 code is
  translated from the arm64 output (branches the translator adds belong to the branch report below). An optimization
  that turns masks back into branches fails it.
  [Port limits](port-limits.md) §2 widens it in stage P1: taint from the secret parameters of the public entries
  across calls, plus the branches codegen and the x86-64 translator add below the IR (shift ranges, bounds,
  overflow), read from a branch report.
- **Signature verification** (RSA, ECDSA) works on public data: the certificate, the transcript, the server's key. It
  may branch and use variable-time arithmetic (Shamir's trick, sliding windows), as every verifier does.
- **Symmetric**: AES-GCM kernels and the bitsliced reference (crypto §11), Poly1305 tag comparison in constant time,
  `Finished` with `constant_time_equal`. Removing record padding scans the zeros, which reveals the padding length;
  the client sends none and RFC 8446 §5.4 accepts this.
- **Secrets in memory**: traffic keys live in the `Conn`'s hidden state, which `close` zeroes in place (T5); the
  handshake secrets and the X25519 scalar are zeroed in the state once the application keys exist (T4); other
  copies are not erased (crypto §4, [port limits](port-limits.md) §3).
- **Later signing** (client certificates, server TLS) needs constant-time ECDSA or RSA signing; it is not in scope, so
  no constant-time P-256 or P-384 code is written now. The TLS 1.2 stage writes constant-time P-256 for ECDHE: a
  fixed 4-bit window over complete addition formulas (Renes-Costello-Batina) with masked table reads.

## 6. Approaches considered

Where the TLS code lives:

1. **Internal standard body modules, reached from the runtime through hooks (chosen).** The modules are checked and
   compiled only for programs that call a TLS-capable function; measured today, `hello` builds in 0.04 s and the 976
   lines of std.crypto add 0.025 s, so every program would pay for about 5,000 lines of TLS in the runtime. The runtime's
   HTTP code stays and reads through one byte-source switch.
2. **TLS inside `lib/runtime.zt`.** No new mechanism, but the runtime is checked on every build: roughly 0.1 s for
   `hello` instead of 0.04 s (an estimate scaled from std.crypto's cost).
3. **`std.net` as a body module.** The cleanest end state (the runtime loses 1,500 lines of net code), but the
   runtime imports `Conn` and `NetError` from std.net, `serve` lives in the runtime's fork machinery, and a body
   std.net importing std.tls would make every TCP program check the TLS modules. A large refactor for no agent-visible
   gain.
4. **A public `std.tls` with its own `TlsConn` and overloads of `read`, `write`, `close`.** Static dispatch, but
   `http_get` with an `https` URL still needs the runtime to reach TLS, so hooks are needed anyway, and agents would
   write `TlsConn` in helper signatures.

The connection type: **the same `Conn` (chosen)**: one type in helpers, every net.md function works on it, keep-alive
code is identical. `TlsConn` would add a type, a dozen overloads and E0220 round trips for helpers written for `Conn`.

Trust:

1. **Embedded Mozilla roots, replaced by `set_ca_certs` or `SSL_CERT_FILE` (chosen for T3-T5, then reversed).** Runs in `FROM scratch`, the
   same on every host, private CAs in one call.
2. **The OS store** (`/etc/ssl/certs`, Keychain) as Go does. Absent in scratch images, different on every host, and
   macOS needs Security.framework calls outside libSystem's plain symbols.
3. **Embedded only.** No way to reach an internal service or a development server.
4. **An "insecure" switch.** Agents reach for it to make an error go away; the error message points to
   `set_ca_certs` instead.

Reversed on 2026-11-22 by [sources](sources.md) §9 (stage S3): the embedded roots become the build host's CA bundle,
which keeps `FROM scratch` working without Zontan shipping Mozilla's data, and the system bundle (option 2, read from
files) is the run-time fallback when nothing was embedded.

Replace or add for custom roots: **replace (chosen)**, as Go's `RootCAs`, Python's `cafile`, Node's `ca` and
`SSL_CERT_FILE` do; an agent that wants both passes a bundle.

Root store format: **subject + key + constraints (chosen)**, all verification needs (macOS bundle: 58 KB); whole
certificates would be about twice that for fields nothing reads.

Versions:

1. **TLS 1.3 first, 1.2 gated on a survey (chosen).** The APIs agents call (cloud providers, GitHub, payment and model
   APIs, CDNs) speak 1.3; 1.2 costs a second key schedule, the PRF, ServerKeyExchange signatures, extended master
   secret, renegotiation indication, explicit nonces and, to reach the old servers that are 1.2-only, constant-time
   P-256 ECDHE. The survey decides when, not whether to guess.
2. **Both now.** Twice the protocol code before the first byte of https works.
3. **1.3 forever.** Qualys SSL Pulse counted roughly 30% of popular sites without 1.3 in 2024 (from memory, not
   re-checked here; the survey measures it); agents scraping arbitrary sites would hit them.

Errors: **one new variant, `BadCertificate` (chosen)**, because it is the one failure an agent must not retry and the
one an operator fixes; protocol failures are what `BadResponse` already means. A `TlsError` type would break `?`
across `connect`, `read` and `http_get`; one variant per check would leak X.509 vocabulary into `match` arms nobody
writes.

Interop tests: **Go's `crypto/tls` as the server (chosen)**, an independent and well-tested implementation, built in
a `golang` container for the Linux verifies and by the host's Go on macOS. A Zontan test server would share the
client's key schedule and hide symmetric bugs; `openssl s_server` is not in the alpine image.

## 7. Implementation

### Modules

| Module (`lib/std/`) | Holds | Tested by |
|---|---|---|
| `tls_keys.zt`, `tls_record.zt`, `tls_client.zt` ([S9 note](notes/s9-tls-client.md)) | HKDF and the key schedule; the record layer; the TLS 1.3 and TLS 1.2 client state machine, the session and the hooks' bodies. They replace `tls_crypto.zt` (deleted in S9, HKDF moved to `tls_keys`) and the ported handshake | `zontan test std.tls_keys`, `std.tls_record`, `std.tls_client` |
| `tls_rsa.zt` (sources S6) | RSA PKCS#1 v1.5 and PSS verification on its own Montgomery arithmetic ([note](notes/s6-rsa-bigint.md)) | `zontan test std.tls_rsa` |
| `tls_ec.zt`, `tls_ec_curves.zt` (sources S2) | ECDSA verification on P-256, P-384, P-521 (generated field code and verify core, [note](notes/ecdsa-verify.md)) | `zontan test std.tls_ec`, `std.tls_ec_curves` |
| `tls_cert.zt` ([S8 note](notes/s8-x509.md)) | certificate parsing, chain building, name checks, the store's reader | `zontan test std.tls_cert` |
| `tls_store.zt` | the DER reader, PEM blocks, the subject key check and the store format: `parse_bundle_roots`, the bundle path of the store, which `compiler/ca_bundle.zt` will use after the next seed refresh; the store's reader and the strict `parse_ca_certs` stay in `std.tls_cert` | `zontan test std.tls_store`, `std.tls_cert` |
| `tls_wire.zt` | the cursor over TLS's presentation language and the mutation helpers of §9 | `zontan test std.tls_wire` |
| `std.tls_roots` | the store, synthesized by the loader from the build host's bundle (`compiler/ca_bundle.zt`); no file | through `std.tls` and the `std.tls_cert` tests |
| `tls.zt` | the seven `hook_*` entries over `std.tls_client` (about 120 lines; S9 deleted the ported 4,591-line file) | `zontan test std.tls` |

- **Internal modules.** A standard body module whose name starts with `std.tls` can be imported only from `<std>/`
  modules, the rule `std.native` has. A user import is E0204: "`std.tls` is internal; https URLs work in `http_get`,
  and `connect_tls` in `std.net` opens a TLS connection". The same hint goes on `std.ssl`, `std.https`, `std.http` and
  `std.x509`. `suggest.zt` aliases: `tls_connect`, `connect_ssl`, `ssl_connect`, `wrap_socket`, `dial_tls` →
  `connect_tls`; `set_root_cas`, `load_verify_locations`, `trust_roots`, `add_ca_cert`, `set_ca_file`, `ca_certs` →
  `set_ca_certs`.
- **A pure handshake core.** `tls.zt` drives the handshake as a state machine over bytes: given the client's random,
  session id and X25519 scalar, a clock and a store, it consumes server bytes and produces client bytes, keys and
  errors. Sockets, `random_bytes` and `now_nanos` sit in one small adapter around it. The RFC 8448 tests feed the
  core the RFC's values; the adapter is the only code that cannot be replayed, and the interop tests cover it.
  Its shape (T4), keeping Go's call structure so the port reads side by side:
  - `Conn` holds the fields of Go's `Conn` that the TLS 1.3 client reads (version, cipher suite, the two half
    connections with sequence number, key, IV, traffic secret and sticky error, `rawInput`, `input`, `hand`, the
    send buffer and `buffering`, `retryCount`, `closeNotifySent`, byte counts), all `Int`, `Bool`, `Bytes` or small
    structs of them, so T5 can keep it in `Conn`'s hidden fields.
  - Go's `c.conn` becomes a `Transport` of two function values passed beside the state: `receive(received,
    at_least) -> Result[Bytes, Failure]` (`b""` at the end of the stream) and `send(sent, bytes) -> Result[Unit,
    Failure]`. The counts of bytes so far let a replay serve the recorded server bytes and check the client's bytes
    without mutable state; T5's adapter ignores them and uses the socket.
  - `Config` (given to the handshake only): `server_name`, `random`, `session_id` and `x25519_scalar` (Go's
    `config.rand()` reads, in Go's order; the adapter fills them from `random_bytes`), `aes_gcm_preferred` (Go's
    `hasAESGCMHardwareSupport`, from `crypto_kernels()`), `rsa_min_bits` and `verify_certificates: fn(List[Bytes])
    -> Result[PublicKey, Failure]`. The adapter binds the last to `verify_server_certificates(..., host,
    now_nanos(), store)` and sets `rsa_min_bits` to 2048; replays bind a parser and 1024, as Go's own replays run
    with `InsecureSkipVerify` and `rsa1024min=0` (RFC 8448's certificate has no subjectAltName and an RSA-1024 key).
  - Entry points: `handshake(c, transport, config)`; `client_handshake(c, transport, config, hello)` with a
    `ClientHello` value whose original bytes, when present, are sent and hashed as Go's `originalBytes` are (the
    replays inject the RFC's or Go's recorded hello); `read(c, transport) -> Bytes` (one record's plaintext, `b""`
    at the end); `write(c, transport, data)`; `close_notify(c, transport)`. Failures are one enum, `Failure` =
    `BadCertificate`, `BadResponse`, `Closed`, `Timeout`, `Other`, carrying §4's texts without the `host:port: `
    prefix; T5 adds the prefix and maps the variants one to one onto `NetError`.
- **Kernels**: AES and GHASH (crypto §11) in `compiler/gcm_kernels.zt` (T1 first wrote them as `aead_kernels.zt`, a port of Go's assembly, replaced by S5), emitted only for programs that call
  them, like `hash_kernels.zt`.

### The hooks and "paying nothing"

Settled in T5 (the shape below replaces the first design's two hidden fields, five hooks and process generation):

- `Conn` gains one hidden field, `tls: List[Int]`: empty for TCP connections (`connect`, `accept`, `serve`), one
  word for a TLS connection holding the address of std.tls's `Session` (`keep_object`), which holds T4's core
  `Conn`, the descriptor and the process id of the handshake. Copies of a `Conn` share the list, so `close` through
  any copy ends the session for all. Outside internal modules the field does not exist (E0208, left out of the
  field list and of struct patterns), and E0247 refuses `==`, `!=` and the text form (interpolation, `to_str`) of a
  `Conn`, pointing to `conn.peer`; the literal already is E0247 ([capabilities](capabilities.md) H3). A hook takes the session with a new intrinsic `take_object` (the kept
  reference moves to the hook, so the session is updated in place) and stores it back with `keep_object`; a test reads
  the list after a hook in the same runtime function, so no optimization may assume it unchanged across the call.
  Since memory-safety stage 3 (notes/memory-safety.md §5.1.1) the word is an index plus one into a per-task cell list
  of sessions, taken and put back with `swap_item`; `keep_object` and `take_object` are gone.
- `std.native` declares six hooks the runtime calls. Their parameters and results are `Int`, `Str` and `List[Int]`
  only, so std.native needs no TLS types; the std.tls entries take `Bytes` where a hook says `Str` (same layout, as
  `write_bytes` reaches `net_write_result` today):

  | Hook (`std.native`) | Entry (`std.tls`) | Does |
  |---|---|---|
  | `tls_handshake_hook(fd, host, store, state) -> Str` | `hook_handshake` | builds the session, runs `handshake` over `fd` with `host` as the server name and `store` (always a store: the runtime settles the roots first), puts the session in `state[0]` on success; returns a failure code |
  | `tls_read_hook(state) -> Str` | `hook_read` | one record's plaintext (`read`); `""` at the end of the stream or on a failure |
  | `tls_failure_hook(state) -> Str` | `hook_failure` | the failure code of the last `read`, `""` after a clean end |
  | `tls_write_hook(state, data) -> Str` | `hook_write` | `write`; returns a failure code |
  | `tls_close_hook(state) -> Unit` | `hook_close` | `close_notify` (best effort, in the handshake's process only), zeroes both halves' keys, IVs and traffic secrets in place (`put_le64`), releases the session, clears `state[0]` |
  | `tls_parse_roots_hook(pem, bundle) -> Str` | `hook_parse_roots` | `parse_ca_certs` (`bundle` 0, strict) or `parse_bundle_roots` (1, skips unusable certificates): `S` and the store, or a failure code |
  | `tls_embedded_roots_hook() -> Str` | `hook_embedded_roots` | the embedded store (`ROOTS` of `std.tls_roots`), empty when the build host had no bundle |

  A failure code is `""` or one tag byte and a text: `C` `BadCertificate`, `R` `BadResponse`, `X` `Closed`, `T`
  `Timeout`, `O` `NetOther`, `E` and a decimal errno (a socket error, which the runtime maps with `net_error` as for
  TCP). The runtime prefixes the endpoint: the `host:port` the program gave for the handshake, `conn.peer` for
  reads, writes and close as TCP errors do (`set_ca_certs` texts start with `CA certificates: `, §4); an empty `T`
  text gives the bare endpoint, as a TCP timeout does.
- One list in the compiler, `tls_hooks()` in `compiler/ir.zt`, pairs each hook with its entry; one, `tls_capable()`,
  names the TLS-capable functions `connect_tls`, `set_ca_certs`, `http_get`, `http_post`, `http_request`. When a
  module other than the runtime imports one of them from std.net, the loader also loads `std.tls` (which imports the
  other three), for `build`, `run` and `test`; `zontan check` skips it, since an embedded module has nothing to report
  and loading it costs about 0.5 s. `lower_program` and `lower_tests` root the entries whenever `<std>/tls.zt` is
  loaded and record them in `IrProgram.hooks`; the passes that treat `main`, tests and closure targets as entered from
  outside (borrowed parameters, scalarized parameters, word facts, list lengths) treat the entries the same way, so
  an entry owns its heap parameters. Codegen binds each hook call in the runtime to its entry (incrementing the heap
  arguments, as `call_runtime` does in the other direction); otherwise the hook compiles to an abort stub "TLS is not
  linked into this program" that cannot run: only those functions create TLS state, so a program without them never
  has a TLS `Conn`. wasm refuses `connect_tls` and `set_ca_certs` with the other std.net functions.
- A TLS connection belongs to the process that opened it: the session records `sys_getpid()` (a new intrinsic) at the
  handshake and every hook compares. In another process `read` and `write` fail with §1's `NetOther` text and `close`
  skips `close_notify`. This replaces a process generation bumped after each fork, so task and `serve` code builds
  unchanged.
- Runtime changes (`lib/runtime.zt`): `connect_tls_result` (connect as `connect_result`, handshake, close the socket
  on failure as Go's `dial` does); `set_ca_certs_result`; TLS reads through one `conn_chunk` beside `sys_read`:
  `net_read_result` completes a UTF-8 character split across records, `net_read_bytes_result` returns the record,
  `net_read_all_result` and the HTTP `Incoming` (which now holds the `Conn`) append records; writes through the write
  hook when the list is not empty; `close_connection` sets a 5 s send timeout and calls the close hook before closing
  the socket (Go's `closeNotify`); `http_target` accepts `https://` (port 443, `HttpTarget.tls`) and
  `http_request_result` connects with `connect_tls_result`; `checked_connect_tls` in `policy_wrappers()`. The custom
  roots live in `tls_slots()`, a context-block table (`policy_table()` is the bss one) and copied into forked tasks: a state (not looked up
  yet, embedded, custom) and the kept store. `handshake_roots` settles them at a handshake while the state is "not
  looked up yet", in §1's order: `SSL_CERT_FILE` (custom, or that handshake fails and the next looks again), the
  embedded store (state embedded), the first usable system bundle (custom), else §1's "no trusted root certificates"
  error. `set_ca_certs("")` returns to "not looked up yet". Under a run policy the kernel layer lets the program read
  `SSL_CERT_FILE`, or every system bundle path when it is unset, whenever a net grant exists ([sandbox](sandbox.md)
  §3.2).
- Cost for programs without TLS: programs that call no `Conn` function build byte for byte as before (no net runtime
  root reaches a hook). TCP programs pay one length test per read, write and close, an empty list per `Conn` and the
  abort stubs: `bench/perf/http_server` must stay at its time and binary size (A/B, within noise and 1 KB). A
  `Conn` that is never closed keeps its session until exit, as it keeps its descriptor.
- Programs with TLS pay it in build time and size even for `http://` URLs, because the scheme is run-time data. §8
  sets the targets.

### What moves from crypto §11

Sources stage S2 (2026-11-23) replaced the ECDSA, nistec and fiat parts described in this section and the ones below
with `std.tls_ec` and `std.tls_ec_curves`; `tls_fiat.zt`, `tls_p256_table.zt` and the ECDSA code of `tls_crypto.zt`
no longer exist. Sources stage S6 (2026-12-01) did the same for bigmod and RSA verification: `std.tls_rsa` holds
our own code and `tls_crypto.zt` kept HKDF only until S9 deleted it. Read their descriptions as the T2 design record.

Nothing changes in the §11 primitives' targets. Additions: ECDSA verification covers P-521 (two roots use it) with
fiat-crypto's Montgomery field like P-256 and P-384 (the table below: fiat fields, nistec's complete projective
formulas, Go's two-multiplication verify); `std.tls_crypto` exposes HKDF-Expand-Label
helpers to `std.tls`; RSA verification accepts the PSS parameters of §3. X.509, DER and signature encodings are
`std.tls_cert`'s.

### Sources: port, do not invent

Status 2026-11-22: this rule governs the existing ports and T5-T6 only. Every later stage and module follows
[sources](sources.md): algorithms still from proven sources, code written from specifications and papers in Zontan's
shape, upstream only as a test-time oracle; its stages replace the ports below one by one.

Every TLS and crypto algorithm is a port of a named implementation that is formally verified or has years of
adversarial use. Writing a new design is not allowed; the only Zontan-specific code is glue (module layout, `Bytes`
handling, the hooks) and the deviations listed below.

| Component | Stage | Ported from | Why trusted |
|---|---|---|---|
| X25519, ChaCha20-Poly1305, AES-GCM (`std.tls_x25519`, `std.tls_f25519`, `std.tls_cipher`) | S4 | written from RFC 7748, RFC 8439, FIPS 197, NIST SP 800-38D and the papers cited in [the S4 note](notes/s4-aead-x25519.md); no port | specification; Wycheproof; constant-time checker |
| AES and GHASH arm64 kernels (`compiler/gcm_kernels.zt`) | S5 | written from the Arm architecture manual, FIPS 197, NIST SP 800-38D and the papers cited in [the S5 note](notes/s5-aes-gcm-kernels.md); no port (T1's port of Go's assembly, `aead_kernels.zt`, is deleted) | specification; Wycheproof; constant-time checker; 0.98x Go at worst |
| HKDF, HKDF-Expand-Label | T1 | RFC 5869, RFC 8446 §7.1 | specification |
| Big integers, RSA PKCS#1 v1.5 and PSS verification | T2 | Go `crypto/internal/fips140/bigmod` and `crypto/internal/fips140/rsa` (verify paths only) | constant-time design, FIPS-validated |
| P-256, P-384, P-521 field arithmetic | T2 | fiat-crypto Montgomery outputs (`p256`, `p384`, `p521`), as vendored in Go `crypto/internal/fips140/nistec/fiat` | formally verified |
| P-curve group operations, ECDSA verification | T2 | Go `crypto/internal/fips140/nistec` (complete Renes-Costello-Batina formulas) and `crypto/internal/fips140/ecdsa` verify | complete formulas, FIPS-validated |
| DER, certificate parsing, chain building, name and constraint checks | T3 | Go `crypto/x509` (`parser.go`, `verify.go`: `buildChains`, `isValid`, `matchHostnameAgainstPattern`, name constraints) | years of use; x509-limbo |
| Handshake order, key schedule, record layer, alerts | T4 | Go `crypto/tls` (`handshake_client.go`, `handshake_client_tls13.go`, `handshake_messages.go`, `conn.go`, `key_schedule.go`, `cipher_suites.go`, `auth.go`, `alert.go`) and `crypto/internal/fips140/tls13`, client side, TLS 1.3 only | years of use; passes BoGo |

Rules for a port:

- **Same structure.** Same limb layout, same step order, same carry chain, function boundaries and names where
  Zontan allows, so the upstream file and the Zontan function can be read side by side. No "cleaner" rewrite.
- **Allowed deviations**, each listed in the stage's commit message: 128-bit products become `mul_high` plus
  wrapping `*`; unsigned compares and shifts use `ushr` and masks; Go slices become `Bytes` offsets; assembly kernels
  became `aead_kernels.zt` instruction emitters (T1; S5's `gcm_kernels.zt` replaced them). Any other deviation needs a sentence in this section first.
- **Deviations recorded in T1**:
  - Several return values become small structs (`Uint128`, `Carried`, `Quad`, `Pair`), since Zontan has no tuples.
  - Go's overflow panics in Poly1305 (`add128`, the `h2r0.hi` and `h2r1.hi` checks) are dropped. They cannot
    fire for a clamped key, and a branch on secret data would break the constant-time check.
  - Go's streaming state is not ported: Poly1305's `macGeneric` buffer and the ChaCha20 `Cipher` keystream buffer.
    The functions take a whole record. Without the buffer, the AEAD's two `writeUint64` calls become one 16-byte
    `write_lengths` block.
  - fiat's no-op casts are dropped, and fiat functions the port never calls (`carry`, `opp`, `relax`) are absent.
  - GCM takes 12-byte nonces only, the size TLS uses. Go's GHASH-derived counter for other sizes is not ported.
  - The kernels take Zontan arguments in registers instead of Go's ABI0 frame loads, and save and restore d8-d15.
    Their RODATA tables become move-immediate constants. `expandKeyAsm` writes only the encryption schedule,
    because GCM never decrypts a block.
  - DIT is set by `std.tls_cipher` and `std.tls_x25519` before seal, open and the X25519 ladder and left set (crypto
    §11), not inside the kernels.
    The bitsliced reference on arm64 therefore runs under DIT too.
- **Deviations recorded in T2**:
  - Go's `sync.Once` / `sync.OnceValue` caches (curve parameters, `p256B`/`p384B`/`p521B`) are not ported: Zontan
    has no lazily initialized module state, so they are computed per call. Measured in T2, this is not cheap:
    `p256B()` / `p384B()` decode the constant through `SetBytes` (its range check encodes `p - 1` first) on every
    point addition and doubling, about 40% of a P-256 or P-384 verify ([port limits](port-limits.md) §1
    "Signature verification").
  - P-256's precomputed generator table (`p256_table.go`, 43 x 32 affine points, 88,064 bytes; Go embeds it even in
    purego builds) becomes one `Bytes` constant in the generated internal module `lib/std/tls_p256_table.zt`
    (`std.tls_p256_table`), written by a tool in `tools/` from Go's file at the pin. `p256_table_test.go` comes along:
    the test recomputes the table with the ported point code and compares.
  - P-384 and P-521 `ScalarBaseMult` is not ported. Go builds their generator tables on first use (`sync.Once`,
    96 / 132 tables of 15 points); as constants they would add about 207 KB + 392 KB to every https binary (§8:
    <= 1 MB). Verification computes `[u1]G` with `ScalarMult` on the generator instead. A process-wide lazy table is
    a runtime feature for a later design.
  - Compressed points are rejected: `SetBytes` keeps the infinity and uncompressed branches only (TLS 1.3 sends
    uncompressed points, RFC 8446 §4.2.8.2), and the `p*Sqrt` functions are absent.
  - `fips140.Hash` and Go's hash-name strings become the enum `SignatureHash` with std.crypto's one-shot `sha256`,
    `sha384` and `sha512`; MGF1 and the PSS `M'` hash concatenate their inputs, then hash.
  - FIPS self-tests, service-indicator calls (`fips140.RecordApproved`, `RecordNonApproved`, `fipsSelfTest`) and the
    `fipsApproved` result are not ported.
  - Go slices with offsets, Go errors as `Result[Unit, Str]` and multiple returns as structs, as in T1.
  - bigmod's size-specialized cases of `montgomeryMul` and `Mul` (1024, 1536 and 2048 bits) are not ported: in
    purego builds they call the same `addMulVVW` on fixed lengths (`nat_noasm.go`), so only the `default` case is.
  - `Mul`'s even-modulus branch (and `Mod` and `shiftIn` behind it) is not ported: every verify path multiplies
    modulo an odd number, and an even modulus aborts.
  - Go shifts by 64 or more give 0; Zontan aborts on them, so the port spells those shifts with a helper.
  - fiat's generated Go (`p256_fiat64.go`, `p384_fiat64.go`, `p521_fiat64.go`) is translated mechanically by
    `tools/fiat_go.py` into the generated internal module `lib/std/tls_fiat.zt` (`std.tls_fiat`), never edited by
    hand. The wrappers (`fiat/p*.go`, `p*_invert.go`), nistec and ecdsa are ported by hand into `tls_crypto.zt`.
  - RSA's `checkPublicKey` keeps its error branches only; its `fipsApproved` result is dropped with the others.
- **Deviations recorded in T3** (Go go1.26.5 `crypto/x509` `parser.go`, `verify.go`, `constraints.go`, `cert_pool.go`,
  the parts of `x509.go` they call; x/crypto v0.59.0 `cryptobyte` read side; `encoding/pem` `Decode`; `crypto/ecdsa`
  `parseSignature`; x/crypto v0.59.0 `x509roots/nss` `Parse` for the generator):
  - `cryptobyte.String` becomes a cursor struct over one `Bytes` (`data`, `at`, `end`); Go's `out *String` and
    `out *T` results are `mut` parameters, so each read keeps Go's `bool` result and call shape. Only the read side is
    ported; the builder is not.
  - `time.Time` becomes `Int` seconds since the Unix epoch (certificate times are whole seconds, and nanoseconds
    would overflow at `99991231235959Z`, the RFC 5280 "no expiry" date); the verifier compares them with the caller's
    nanoseconds exactly. The date arithmetic `ReadASN1UTCTime` / `ReadASN1GeneralizedTime` need is ported from Go's
    `time` package: `time.Parse` with the two layouts plus its round trip become one strict reader that accepts
    exactly the strings the round trip accepts (two-digit fields, `Z` or a non-zero `±hhmm` offset up to 24 hours),
    and `dateToAbsDays` / `absDays.date` work in days, so no absolute-seconds value near 2^63 is formed.
  - `pssParameters` is read with the cryptobyte reader instead of `encoding/asn1.Unmarshal`: the same four fields
    with the same presence rules (hash, MGF and salt length required, trailer optional and 1).
  - Only RSA and ECDSA (P-256, P-384, P-521) public keys are parsed. Ed25519, X25519 and DSA keys take the branch Go
    takes for an unknown algorithm: the certificate parses and has no key, so it can neither issue nor be a leaf.
  - RSA keys must have 2048 to 8192 bits (§3) where Go's `crypto/rsa` requires 1024; the check sits in
    `checkSignature`, where Go's `rsa1024min` check runs, so a weak cross-sign is skipped instead of failing the parse.
  - Email and URI SANs are checked as IA5 strings only (no `net/url` parse); email and URI name constraints are parsed
    and validated as Go does but not enforced (§3 checks `dNSName` and `iPAddress` only); `parseRFC2821Mailbox` is
    ported for that validation.
  - The policy extensions (32, 33, 36, 54), CRL distribution points and authority information access are parsed for
    validity as Go does and their contents dropped; `policiesValid` and the policy graph are not ported (§3 "Not
    checked").
  - Trust anchors are store entries (subject, `subjectPublicKeyInfo`, name constraints). An anchor acts as a
    certificate with `cA` true and no key usage, extended key usage, path length or validity; its name constraints
    are treated as critical. Until S3 an entry also held a distrust date (Go's `AddCertWithConstraint` closure from
    `x509roots/fallback`); S3 removed it with the Mozilla data. `CertPool.contains(leaf)` compares the leaf's subject
    and key with the anchors' (§3).
  - `CertPool` becomes a scan of the store by raw subject for anchors and a list for presented certificates;
    `findPotentialParents` keeps its three key-identifier buckets (anchors have no subject key identifier).
  - At most 16 presented certificates (§3), checked before chain building.
  - Go's error types become one enum whose messages are §4's; `UnknownAuthorityError` with a hint reports the hint
    (the candidate issuer and why it failed), and name-constraint errors name the constraining CA.
  - PEM bodies are decoded with std.crypto's `from_base64`, which also accepts the URL alphabet and missing padding;
    the bytes are then parsed strictly as DER.
  - Display names port `pkix.RDNSequence.String`; an attribute of an unknown type prints its original DER element
    after `#` instead of re-marshalling the decoded value.
  - Host and SAN IP addresses use a port of `net/netip`'s `parseIPv4` / `parseIPv6` (no zones) and `net.IP.Equal`,
    `net.IPNet.Contains`, `To4`; `slices.SortFunc` in `sortAndPrune` becomes the stable `sort_by` (equal names keep
    their order, which only changes the constraint text an error quotes).
  - Until S3 (removed, replaced by the clean-room `compiler/ca_bundle.zt`, §3): `tools/roots.zt` ported `nss.Parse` (certificate and trust objects matched by SHA-1, the Mozilla CA policy flag,
    `manualExclusions`, distrust dates) and `gen_fallback_bundle.go`'s selection, orders roots by raw subject then
    raw certificate instead of `Subject.String()`, and reads subject, key and name constraints with a small TLV walk
    (tools cannot import `std.tls*`); every entry is re-parsed by `std.tls_x509`'s tests.
- **Deviations recorded in T4** (Go go1.26.5 `crypto/tls`: `handshake_client.go` `makeClientHello`,
  `clientHandshake`, `pickTLSVersion`, `hostnameInSNI` and `verifyServerCertificate`'s key checks;
  `handshake_client_tls13.go` whole but the parts listed below; `handshake_messages.go` marshal of ClientHello,
  Certificate, Finished and KeyUpdate, unmarshal of ServerHello, EncryptedExtensions, KeyUpdate,
  NewSessionTicket, CertificateRequest, Certificate (with `unmarshalCertificate`), CertificateVerify and Finished,
  `transcriptMsg`; `conn.go` `halfConn`'s TLS 1.3 paths, `readRecordOrCCS`, `retryReadRecord`, `readFromUntil`,
  `sendAlertLocked`, `write`, `flush`, `writeRecordLocked`, `writeHandshakeRecord`, `writeChangeCipherRecord`,
  `readHandshakeBytes`, `readHandshake`, `unmarshalHandshakeMessage`, `Write`, `handlePostHandshakeMessage`,
  `handleKeyUpdate`, `Read`, `closeNotify`, `setReadTrafficSecret`, `setWriteTrafficSecret`; `key_schedule.go`
  `nextTrafficSecret`, `trafficKey`, `finishedHash` and the X25519 `ecdhKeyExchange`; `cipher_suites.go`
  `cipherSuitesTLS13`, `mutualCipherSuiteTLS13`, `cipherSuiteTLS13ByID`, the TLS 1.3 nonce XOR and the two default
  orders; `auth.go` `signedMessage`, `typeAndHashFromSignatureScheme`, `signatureSchemesForPublicKey`,
  `verifyHandshakeSignature` for ECDSA and RSA-PSS; `alert.go`; the `common.go` constants they use;
  `crypto/internal/fips140/tls13` `ExpandLabel`, `extract`, `deriveSecret` and the early, handshake and master
  secrets; `crypto/ecdh`'s X25519 checks, a 32-byte share and an all-zero result refused):
  - Only the TLS 1.3 client paths are ported: no TLS 1.0-1.2 (`clientHandshakeState`, CBC and stream ciphers,
    renegotiation, downgrade canaries), PSK, resumption, 0-RTT, ECH, QUIC, ALPN, key logging, exporters, client
    certificates (a CertificateRequest gets Go's empty-`Certificate` answer), session caches, server code, `Conn`
    locks and `activeCall`. `handleNewSessionTicket` returns after the message parses, as Go does without a
    `ClientSessionCache`.
  - The ClientHello carries §2's extensions only. Go's TLS-1.3-only client also sends `status_request`,
    `ec_point_formats`, `renegotiation_info`, `extended_master_secret` and `signed_certificate_timestamp`, which TLS
    1.3 does not use; the signature lists drop Ed25519 (no verifier) and, for certificates, SHA-1 (refused by §3).
    `clientHelloMsg` keeps the fields the profile writes.
  - `cryptobyte.Builder` is not ported: each marshal builds a body and wraps it with 1-, 2- and 3-byte length-prefix
    helpers, fields in Go's order. The read side is T3's cursor: `std.tls_x509` makes it `pub` and adds `ReadUint24`,
    `ReadUint32`, `ReadUint8LengthPrefixed` and `ReadUint24LengthPrefixed` from the same `string.go`.
  - `hash.Hash` transcripts become the transcript's bytes, hashed whole when a hash is needed (crypto §11);
    `processHelloRetryRequest`'s `message_hash` lines become a named helper the RFC 8448 §5 test calls.
  - `retryReadRecord`'s recursion becomes a loop with the same counter. `Read` returns one record's plaintext (Go's
    `c.input` whole) instead of filling a caller's buffer. `maxPayloadSizeForWrite` keeps its `maxPlaintext` branch
    only: Go's dynamic record sizing (short records over the first 128 KB) is not ported. `readRecordOrCCS` keeps
    its `expectChangeCipherSpec = false` path (`readChangeCipherSpec` is TLS 1.2 only), and `sendAlertLocked`'s
    `close_notify` branch lives in `close_notify`. When `Read` reads ahead into a waiting alert record, the alert's
    end of stream or error comes from the next `read`, after the data. `read` and `write` before the handshake
    completed return the handshake's failure, or `internal_error` (Go would run the handshake).
  - `unmarshalHandshakeMessage` parses the client's TLS 1.3 message types only. The other types Go knows
    (HelloRequest, ClientHello, EndOfEarlyData, ServerKeyExchange, ServerHelloDone, ClientKeyExchange,
    CertificateStatus, and the TLS 1.2 forms of Certificate, CertificateRequest, CertificateVerify and
    NewSessionTicket before TLS 1.3 is chosen) come back unparsed and are refused as unexpected messages, so a
    malformed one gets `unexpected_message` where Go sends `decode_error`. A read-side sequence number wraparound
    sends `internal_error`.
  - `keyExchangeForCurveID` knows X25519 only. A HelloRetryRequest for another group stops with §4's text both when
    the ClientHello did not list the group (the profile) and when it did (Go's recorded hellos list P-256), and so
    does a ServerHello whose key share uses a group other than X25519 that an injected ClientHello offered
    (`internal_error`, as for the HelloRetryRequest).
  - Go's sticky `halfConn.err` keeps the first `Failure`. `incSeq` fails at wraparound where Go panics. Secrets left in
    the handshake state (handshake and master secrets, the X25519 scalar) are overwritten with zeros once the
    application keys exist (§5).
  - `config.rand()`, `config.time()`, `RootCAs`, `ServerName`, `InsecureSkipVerify` and the `rsa1024min` and
    `tlsmaxrsasize` GODEBUGs become the `Config` fields above. The CertificateVerify key must have `rsa_min_bits` to
    8192 bits (Go: crypto/rsa's 1024 and `checkKeySize`'s 8192). `clientHandshake`'s "either ServerName or
    InsecureSkipVerify" check is dropped: the adapter always passes the host. The 8192-bit check runs on the
    key the verifier returns, after verification (Go checks it while parsing, before).
  - Errors: §4's texts where §4 names the case. A verification failure is `BadCertificate` with the verifier's text
    (Go wraps it in `CertificateVerificationError`) and always sends `bad_certificate` (Go sends `decode_error` for an
    unparsable certificate, which T3's verifier reports in its text); a bad CertificateVerify signature is
    `BadCertificate("the server's handshake signature does not verify")`; a handshake message that does not parse is
    `BadResponse("the server's TLS <message> message is malformed")`; a first record that is not TLS quotes up to 32
    bytes of what arrived, to its first line end; every other Go error keeps Go's text without its `tls: ` prefix.
    Alert names are RFC 8446's (`handshake_failure`, where Go prints "handshake failure"), and so are message names in
    `unexpectedMessageError` ("received unexpected handshake message of type encrypted_extensions when waiting for
    server_hello", where Go prints the Go types).
- **Deviations recorded in T5** (Go go1.26.5 `crypto/tls` `tls.go` `dial`, `conn.go` `Close`, `closeNotify`,
  `readFromUntil`, the deadline of `HandshakeContext`; `net/http` `transport.go` `canonicalAddr` and the
  `ServerName` of `persistConn.addTLS`):
  - Go's `c.conn` becomes the session's descriptor, read with `sys_read` and written with `sys_send`. `Failure` gains
    `Socket(Int)` for a socket errno, sticky as Go's non-temporary net errors are; EAGAIN and ETIMEDOUT (the
    runtime's errno numbers on every target) become `Timeout("")`, which stays non-sticky (Go's `Temporary()`).
  - `readFromUntil`'s `bytes.Buffer.ReadFrom(atLeastReader)` becomes a loop of `sys_read` calls into a fixed-size
    chunk until at least `needs` bytes arrived; like Go it reads ahead. The chunk size is set by the download bench
    (§8), starting at 32 KiB.
  - The context deadline of `HandshakeContext` (Go's dialer timeout, net/http's `TLSHandshakeTimeout`) is a 30 s
    deadline on `monotonic_nanos`, checked with `poll` before each handshake read; the interrupter goroutine is not
    ported, and handshake sends (two small flights) have no deadline. After the handshake the socket timeouts of
    `set_timeout` apply, as for TCP.
  - `closeNotify`'s `SetWriteDeadline(now + 5 s)` is the runtime's 5 s send timeout before the close hook; the
    deadline Go sets after the alert is dropped, since the socket closes next. `Close`'s `activeCall` interlock is
    not ported (one process never uses a `Conn` concurrently).
  - `dial`'s host taken from `addr` is the `host` argument as written. The adapter fills `Config` as §7 "A pure
    handshake core" says: `random`, `session_id` and `x25519_scalar` from `random_bytes(32)` each in Go's order,
    `aes_gcm_preferred` from `crypto_kernels()`, `rsa_min_bits` 2048, `verify_certificates` from
    `verify_server_certificates(certificates, host, now_nanos(), store)` with its text as `BadCertificate`.
  - `Conn.tls` holds two words, not one: the session and the rest of a record that did not fit the caller's buffer
    (a kept `Str`, read first by the next `conn_chunk`), so `read`'s UTF-8 completion asks for the missing bytes as
    it does from a socket. Read and write failures reach the runtime through the session's last failure code, read
    with `tls_failure_hook` (`hook_write` returns its code and records it too). After `close` the session slot is
    empty and every hook answers `E9` (EBADF), the error a TCP `Conn` gives after `close`.
  - `connect_tls_result` settles the roots (§1's order since S3) before connecting, so a bad `SSL_CERT_FILE` fails
    without touching the network. The kernel layer grants read access to `$SSL_CERT_FILE` (since S3: or to every
    system bundle path when it is unset) with the `/etc/resolv.conf` rule (Landlock and seatbelt), whenever a net
    grant exists.
  - A TLS 1.3 server that rejects the client's (empty) certificate sends its alert after the client's Finished;
    `connect_tls` succeeds and the first `read` returns `BadResponse("...: the server sent TLS alert
    certificate_required")`, as Go's client does.
  - The interop fixture's Linux builds are static cross-compiles with the host Go (`CGO_ENABLED=0`), not builds in
    a golang container.
  - net/http: `https` defaults to port 443 (`canonicalAddr`), the Host header omits the scheme's default port, and
    the server name is the URL's host; nothing else of `Transport` is ported (no pool, no proxy, no HTTP/2).
- **Provenance** (upstream repository, path, commit or Go version) lives in the table above and in the commit that
  adds the port; the code carries none (no comments). Pins live in `tools/upstream_sources.txt`, the single place for them.
- **Upstream tests come along.** Each port keeps its upstream test vectors in addition to RFC vectors and Wycheproof.
- **Licenses.** fiat-crypto (MIT / Apache-2.0 / BSD-1), BearSSL (MIT) and Go (BSD-3-Clause) require their notices:
  `THIRD_PARTY.md` at the repository root lists each source with its license text and lands in the first stage that
  ports from it.
- **Audit of existing code.** Code written before this rule (the T1 work in progress) is compared against its row;
  where it does not follow the upstream structure it is re-ported, not patched.

## 8. Speed and resources

Targets in the style of [performance-goals](performance-goals.md); Go 1.26's `crypto/tls` and `net/http` are the
baseline (Rust's standard library has no TLS, and a crate would break the std-only Rust baseline). macOS arm64 and
the Linux arm64 container each compare the two languages in the same place; x86-64 records its numbers without a
target (it runs ChaCha20 and the reference code).

| Dimension | Target |
|---|---|
| Handshake | 2,000 sequential `connect_tls` + `close` to the local fixture: client CPU per handshake <= 2x Go with an ECDSA P-256 leaf under a P-384 intermediate, and with an RSA-2048 chain; wall time <= 1.2x Go on loopback |
| Small requests | 1,000 `http_get` of a 1 KB body over https, a new connection each (Go with keep-alives off): <= 1.3x Go time |
| Download | 1 GB over one connection, `read_bytes` loop: <= 1.2x Go time with AES-128-GCM; peak RSS flat with the size |
| Upload | 1 GB in 64 KiB `write_bytes` calls: <= 1.2x Go time |
| Connection state | 100 open TLS connections add <= 5 MB RSS |
| Binary size | `http_get` of an https URL, linux-arm64 stripped: <= 1 MB (Go's net/http client is several MB); programs without TLS-capable calls unchanged |
| Build | an https client builds in <= 0.2 s and <= 64 MB compiler peak; programs without TLS unchanged |
| Primitives | crypto §11's targets (AES-GCM <= 1.2x Go, X25519 <= 3x, RSA-2048 and P-256 verify <= 3x, P-384 <= 1.2x); ChaCha20-Poly1305 and X25519 reach theirs through codegen, not kernels ([port limits](port-limits.md) §1, stage P1) |

Measured so far ([port limits](port-limits.md) §6, macOS M4 Pro): after T3, `build std.tls_x509 --test` takes
0.56-0.57 s (over the 0.2 s budget, as T2's 0.37 s already is), and T2 + T3 put about 835 KB of code and tables
(crypto 393.8 KB + P-256 table 86 KB + x509 301.1 KB + roots 51 KB) toward the 1 MB binary before T4. After T4,
`build std.tls --test` takes 0.55-0.61 s at 88.4 MB compiler peak, and `std.tls`'s handshake, records and key
schedule add 182.5 KB of code (plus 31.4 KB of test helpers), which puts T2-T4 at about 1,018 KB before `std.net`'s
https glue and the runtime: the 1 MB binary needs port limits §6's codegen-size levers, which T5 measures on the
real `http_get` binary.

After T5 step 7 (951d8fa, macOS M4 Pro), a program whose `main` is one `http_get("https://example.com/")`:

| Row | Target | Measured |
|---|---|---|
| Binary, linux-arm64 stripped | <= 1 MB | 1,114,448 bytes (2,240,400 unstripped): missed by 65,872 bytes (6.3%). `.text` 1,054,740 bytes, read-only data about 59 KB. Curves P-256/P-384/P-521 48.2/43.6/55.9 KB, AES-GCM 29.3, RSA 21.6, ChaCha20-Poly1305 18.5, X25519 10.4 KB |
| Build | <= 0.2 s, <= 64 MB peak | 0.55-0.56 s; peak 82 MB (macOS), 90 MB (`--target linux-arm64`) |
| Programs without TLS-capable calls | unchanged | 212 of 216 tests/native + bench/perf programs byte-identical (linux-arm64 and macOS, `tests/tls/same_binaries.sh`); the std.net programs `http`, `http_server`, `server` grow 632-872 bytes (the `Conn.tls` field and the TLS branches of the read and write paths); build time unchanged (hello 0.05 s, http_server 0.08 s; peak +1 MB) |
| `bench/perf/http_server` time | within noise | new/old 1.008 and 0.999 (A/A 0.983 and 0.971), `http` 1.005 and 1.003 (zt-ab-batch, linux-arm64 container, best of 20) |

After [sources](sources.md) S3 (2026-11-23, macOS M4 Pro, same program, against main 9d0c96b): the embedded store is
the macOS bundle's 58,287 bytes (was 52,189 of Mozilla roots); `.text` 1,032,436 bytes (+3,176), stripped linux-arm64
binary 1,048,912 bytes, the same as before S3 (segment padding absorbs the growth); build 0.60-0.63 s (main
0.59-0.61 s on the same run, so about +5 ms), compiler peak 77.77 MB (+0.8 MB: the decoded bundle as `List[Int]`).
Reducing the bundle takes about 2 ms. The compiler no longer embeds the 209 KB `tls_roots.zt` source: self-build
3.94-3.97 s (main 3.92-3.96 s), binary 11,943,075 bytes (-145,792), peak 327.8 MB (-1.6 MB).

`bench/perf/fanout` calls `http_get` with http:// URLs and now carries TLS (232,152 -> 2,246,600 bytes, linux-arm64):
the scheme is known only when the request runs, as with Go's `net/http`. No size lever was cheap enough for step 7.
Ranked for a later size step: std.crypto picks the hash by an `Int` at run time, so every program that hashes links
MD5 and SHA-1 (12.5 + 8.2 KB here, never called by TLS 1.3) and the reference compressors beside the arm64 kernels;
then port limits §6's codegen levers (one shared error path per function, shared abort stubs, no inlining of large
callees into several callers, rolled fiat loops), which change every binary.

Benches (Zontan and Go, the fixture of §9 as the server):

| Bench | What |
|---|---|
| `bench/perf/tls_handshake` | N handshakes, chain chosen by host name, CPU and wall per handshake |
| `bench/perf/https` | `get <url> N` (small requests), `download <url> <bytes>`, `upload <url> <bytes>` |
| `bench/perf/tls_conns` | open 100 connections, report RSS, close them |

Numbers go to performance-goals and `bench/perf/README.md`; the container runs use `bench/perf/inside.py`.

After T5 step 8 (best of 3; macOS M4 Pro and the linux-arm64 container; Go 1.26 with `CurvePreferences` X25519 so
both sides run the same key exchange; commands in `bench/perf/README.md` "TLS connections"):

| Row | Target | macOS | Container | Verdict |
|---|---|---|---|---|
| Handshake, ECDSA P-256 leaf under a P-384 intermediate | cpu <= 2x, wall <= 1.2x | cpu 2.91x, wall 2.40x | cpu 2.86x, wall 1.92x | missed: ECDSA verify |
| Handshake, RSA-2048 chain | cpu <= 2x, wall <= 1.2x | cpu 1.46x, wall 1.08x | cpu 1.36x, wall 0.87x | met |
| 1,000 gets of 1 KB, new connection each | <= 1.3x | 1.67x | 1.22x | container met, macOS missed: ECDSA verify |
| Download 1 GB, `read_bytes` | <= 1.2x, RSS flat | 0.99x (cpu 1.07x); peak 3 MB at 128 MB and 1 GB | 1.01x (cpu 1.28x); peak 1 MB at both | met |
| Upload 1 GB, 64 KiB `write_bytes` | <= 1.2x | 1.13x | 1.14x | met (step 8b) |
| 100 open connections | <= 5 MB | +1.7 MB (Go +6.1) | +1.8 MB (Go +5.2) | met |

Signature verification is the whole ECDSA gap. A sample of the ECDSA-chain loop is mostly `p384_*` and `p256_*`
field code; the RSA-chain handshake (one P-256 and two RSA-2048 verifies) puts everything else at about 80 us of
client CPU against Go's 310. With the verify of the S2 note ([sources](sources.md), branch `ec`: P-256 57 us, P-384
170 us on macOS) the ECDSA-chain handshake comes to about 0.36 ms of CPU against Go's 0.73, and a 1 KB get (two
P-256 verifies) to about 0.2 ms against 0.47: rerun the two rows when `ec` merges.

After the rebase on S2's `std.tls_ec` (step 11, same commands, `--scenarios tls_handshake,https`, best of 3):

| Row | Target | macOS | Container | Verdict |
|---|---|---|---|---|
| Handshake, ECDSA P-256 leaf under a P-384 intermediate | cpu <= 2x, wall <= 1.2x | cpu 0.59x (0.414 ms), wall 0.61x | cpu 0.57x (0.409 ms), wall 0.46x | met |
| Handshake, RSA-2048 chain | cpu <= 2x, wall <= 1.2x | cpu 0.71x, wall 0.82x | cpu 0.70x, wall 0.74x | met |
| 1,000 gets of 1 KB, new connection each | <= 1.3x | 0.61x (cpu 0.56x) | 0.52x (cpu 0.53x) | met |
| Download 1 GB | <= 1.2x | 0.99x (cpu 1.09x) | 0.97x (cpu 1.19x) | met |
| Upload 1 GB | <= 1.2x | 1.11x | 1.14x | met |

Every §8 time and memory row is met in both places; binary size (6.3% over) and build time (0.56 s) are the open
rows, with the levers above.

After T7 (TLS 1.2 and P-256, [note](notes/tls12.md) §8; best of 3, macOS and the container):

| Row | Target | macOS | Container | Verdict |
|---|---|---|---|---|
| Handshake TLS 1.2, ECDSA P-256 leaf under a P-384 intermediate | cpu <= 2x (note: <= 1.0x) | cpu 0.57x (0.473 ms) | cpu 0.57x | met |
| Handshake TLS 1.2, RSA-2048 chain | cpu <= 2x (note: <= 1.0x) | cpu 0.70x | cpu 0.64x | met |
| Handshake TLS 1.3 through a HelloRetryRequest for P-256 | recorded | cpu 1.02x | cpu 0.98x | no gate |
| Download and upload 1 GB over TLS 1.2 | <= 1.2x | 0.98-1.03x | 1.07-1.10x | met |
| Binary, linux-arm64 stripped | <= 1 MB | 1,179,984 bytes (+131,072 over S3: P-256 about 37 KB, TLS 1.2 about 60 KB of code) | | missed, 12.5% over |
| Build of the https program | <= 0.2 s | 0.62 s (+0.04 s), peak 77.0 MB (+2.3 MB) | | missed, as before |
| Programs without TLS-capable calls | unchanged | 243 of 243 byte-identical | same on linux-arm64 | met |

The size and build misses are the compiler's codegen-size and per-line costs ([port limits](port-limits.md) §6),
classified in the note; nothing on the TLS side.

Upload, as measured in step 8 (1.37x macOS, 1.43x container): a sample put 29% of the client in `copy_bytes`, from
three copies of every 16 KB record that Go does not make (`write_record_locked` sliced the payload, `encrypt` appended
the content type and then prepended the header to the sealed output); AES-GCM was 36% and `sendto` 32%. The key
schedule and GHASH table rebuilt per record do not show (under 1%), so caching the AEAD is not the lever. Step 8b
builds each record once, as Go does: `encrypt` allocates header + payload + type + tag, copies the payload in with
the `put_range` builtin (a range `copy_bytes`) and `std.tls_crypto.aes_gcm_seal_in_place` seals it where it lies
(`gcm_aes_enc` and `gcm_aes_dec` take `dst_at` / `src_at` byte offsets, added to the object pointers before the
kernel call). The read side decrypts straight out of the receive buffer (`aes_gcm_open_range`), dropping the record
and payload slices: download CPU 1.24x -> 1.07x on macOS, 1.41x -> 1.28x in the container. What is left on the read
side is the receive-buffer concat and remainder slice in `read_from_until` / `read_record_or_ccs` and the runtime's
`conn_chunk` / `read_bytes` copies; wall time is at Go's on both hosts. ChaCha20-Poly1305 (x86-64) keeps its
allocating seal and open.

After S9 (the client rewritten as `std.tls_keys`, `std.tls_record`, `std.tls_client`; [note](notes/s9-tls-client.md)
§8.6, 2026-12-02; the branch against the port on main fb01aa9 in alternating runs, best of 3 runs of best of 3, macOS
M4 Pro and the container, Go 1.26.5):

| Row | Target | macOS | Container | Verdict |
|---|---|---|---|---|
| Handshakes: ECDSA chain, RSA chain, TLS 1.2 with both, TLS 1.3 HRR for P-256 | cpu <= 2x, wall <= 1.2x | cpu 0.52-0.96x, wall 0.60-0.99x | cpu 0.44-0.78x, wall 0.46-0.68x | met; 1-3% faster than the port |
| 1,000 gets of 1 KB, new connection each | <= 1.3x | 0.62x (cpu 0.54x) | 0.48x (cpu 0.49x) | met |
| Download 1 GB, 128 MB, TLS 1.2 1 GB | <= 1.2x | 0.94-0.99x (cpu 0.66-0.69x) | 0.99-1.00x (cpu 0.80x) | met; the port's time |
| Upload 1 GB, TLS 1.3 / TLS 1.2 | <= 1.2x | 0.75x / 0.74x | 0.74x / 0.79x | met; 23-34% faster than the port (one send per write, note §8.2) |
| 100 open connections | <= 5 MB | +1.03 MB (Go +5.8) | +0.9 MB | met |
| Binary of the https bench | below the port | 1,656,211 B vs 1,709,075 B (-3.1%) | linux-arm64 unstripped 1,631,624 B vs 1,697,824 B (-3.9%) | smaller; the 1 MB row above not re-measured |
| Build of the https bench | below the port | 0.72-0.73 s, 89.0-89.6 MB vs 0.73-0.77 s, 90.2-90.7 MB | | not slower |

Peaks: macOS equals the port's (3.2 MB). Container TLS 1.2 upload reaches 6 MB of cgroup `memory.peak` against the
port's 2 MB: the extra 4 MB is the kernel's socket send buffer, filled because the client writes faster than the server
drains it, and the heap equals the port's (note §8.6, goals.md Missed bars).

## 9. Tests

- **RFC 8448** in `zontan test std.tls`: §3 (simple 1-RTT handshake) through the pure core with the RFC's ClientHello
  injected (its fields and bytes), its X25519 scalar, its server records as the receive side, a parsing
  `verify_certificates` and `rsa_min_bits` 1024 (§7 "A pure handshake core"): the client's records must equal the
  RFC's byte for byte (Finished, the application data record, the alert; the CCS record Go's client always sends is
  left out of the comparison, since the §3 client is not in compatibility mode), and `read` must return the server's
  application data, drop its NewSessionTicket and end at its `close_notify`. Unit tests check every derived secret,
  key, IV and finished value of §3 through the key schedule functions. §7 (compatibility mode) likewise, comparing
  the whole client stream. §5 (HelloRetryRequest names secp256r1): the core stops with §4's group text, and the
  `message_hash` helper with the RFC's shared secret reproduces §5's handshake traffic secrets. The values come from
  `rfc8448.txt` in the vectors cache, which `tools/tls_vectors.py` extracts from the RFC text at its SHA-256 pin.
- **Go's recorded client flows**: `crypto/tls/testdata/Client-TLSv13-{AES128-SHA256,AES256-SHA384,CHACHA20-SHA256,
  ECDSA,X25519-ECDHE,KeyUpdate}` replayed byte for byte as Go's `runClientTestTLS13` drives them (`write("hello\n")`;
  for KeyUpdate a `read` that answers the server's update request and returns the sentinel, then `write("hello
  again\n")`; then `close_notify`), with Go's ClientHello injected (zero random, session id and X25519 scalar), a
  parsing `verify_certificates` and `rsa_min_bits` 1024; `HelloRetryRequest` and `P256-ECDHE` must stop with §4's
  group text and `Ed25519` with Go's "server's certificate contains an unsupported type of public key"
  (`unsupported_certificate`). `tools/tls_vectors.py` converts them into
  `go_client_tls13.txt` in the vectors cache at the Go pin.
- **Primitives** (crypto §11): RFC 8439, RFC 7748 including the 1,000-iteration vector, RFC 5869, the GCM
  specification's cases, Wycheproof for AES-GCM, ChaCha20-Poly1305, X25519, RSA PKCS#1 v1.5 and PSS, ECDSA P-256,
  P-384 and P-521.
- **Certificates** (`zontan test std.tls_cert`): chains made once by `tests/tls/certs/make.go` (Go, std only) and
  committed with their keys thrown away: valid RSA and ECDSA chains, expired and not-yet-valid at each level, wrong
  name, wildcard depth, IP SANs, CA without `cA`, path length exceeded, EKU missing on an intermediate, name
  constraints permitted and excluded, SHA-1, RSA-1024, unknown critical extension, cross-signed root with an expired
  alternate path, a self-signed leaf as anchor, out-of-order and extra certificates, a 17-certificate chain. A fixed
  clock; PEM with comments, CRLF and other blocks.
- **x509-limbo** (T3): its `limbo.json` test cases run through `std.tls_cert` by a `zontan test` harness; cases for
  features outside §3 (CRLs, OCSP, Common Name fallback, client EKU) are listed by id in `tests/tls/cert_limbo_skip.txt`
  with the reason, and every other case must match the expected result. `limbo.json` is 42 MB (17 MB of unique
  DER), too large to commit: `tools/tls_vectors.py --limbo` downloads it at the pin, records Go's verdict per case,
  and writes `limbo.txt` into the vectors cache, which golden passes as `ZONTAN_TLS_LIMBO`. Each
  skip line also gives the verdict Zontan must produce, so every case is asserted. A case without a validation time
  uses a fixed time (`LIMBO_DEFAULT_TIME`).
- **BoGo** (T5): BoringSSL's `ssl/test/runner` drives a Zontan shim (`tests/tls/bogo_shim.zt`, the flags Go's
  `bogo_shim_test.go` implements for a TLS 1.3 client) as Go's `crypto/tls` does. A config file disables the tests of
  unsupported features (TLS 1.2 until T7, resumption, 0-RTT, server side, client certificates, ALPN) by name. Opt-in
  heavy suite (`tests/tls/bogo.sh`, BoringSSL checkout pinned by commit, Go 1.26.5's `boringsslModVer`
  f51d8b099832), run before T5 merges and on every later TLS change, not in every verify. The runner expects the shim
  to connect and send an 8-byte shim id before the handshake, which a user program cannot do (that is §11's
  `start_tls`). Settled in T5 step 9: the shim is a `std.tls` test gated by `ZONTAN_BOGO_FLAGS` (the runner's flags,
  one per line), built once with `zontan build --test std.tls`; it dials `127.0.0.1` (`::1` with `-ipv6`), writes the
  shim id, runs `handshake` with the `-trust-cert` root and `-host-name` (SNI only when given, as BoringSSL's shim;
  the certificate is checked against `test` otherwise), answers
  `-shim-writes-first`, echoes with every byte xored with 0xff until `close_notify`, and on an error drains the
  socket before failing, as Go's `orderlyShutdown`. It parses the client flags of Go's shim (Go's ignored flags
  ignored likewise); `-server`, every flag it does not parse, a version range without TLS 1.2 or TLS 1.3, a group
  other than X25519 and P-256 in `-curves` or `-expect-curve-id`, and `-resume-count` above 0 fail with
  `bogo: unimplemented`, which
  `tests/tls/bogo_shim.sh` turns into exit 89 (`-is-handshaker-supported` prints `No` there). `tests/tls/bogo.sh`
  fetches the module through the Go module proxy (checksummed, as Go's `cryptotest.FetchModule`), runs
  `ssl/test/runner` with `-allow-unimplemented -loose-errors` (Go's flags) on 6 workers and prints the counts;
  `tests/tls/bogo_config.json` names every disabled test with its reason. Result at T5 (2026-11-23, macOS, 28 s):
  6,243 tests, 220 pass, 0 unexpected failures, 230 disabled by name (173 whose runner peer offers only TLS 1.2 or
  earlier, 26 whose peer wants another group, 29 that Go's own `bogo_config.json` disables, an empty
  NewSessionTicket that Go's client also ignores without a session cache, and the 51-certificate `LargeMessage`
  over Zontan's limit of 16), and the rest unimplemented (server tests, TLS 1.2, resumption, 0-RTT, ALPN, ECH,
  client certificates, DTLS, QUIC). Result at T7 step 8 (2026-11-23, macOS, 40 s; the shim takes TLS 1.2 ranges,
  `-curves 23` puts P-256 first with its TLS 1.3 share, `-expect-curve-id` checks the group the handshake used):
  6,473 tests, 295 pass, 0 unexpected failures, 172 disabled by name: 89 whose peer speaks only SSL 3.0, TLS 1.0
  or TLS 1.1, 30 whose peer uses P-384, P-521, Kyber or ML-KEM, 11 CBC or static-RSA suites, 3 TLS 1.2 peers
  without the extended master secret, 3 NewSessionTicket tests the runner never reaches without a session_ticket
  offer, 2 HelloRequest tests (std.net answers with a warning `no_renegotiation` and keeps the connection), JDK 11's
  nonstandard downgrade random (a BoringSSL policy outside RFC 8446), a key-usage certificate that expires at its
  generation time, the 29 Go disables, `SendWarningAlerts-TooMany` and `LargeMessage`; the rest unimplemented
  (server tests, resumption, 0-RTT, ALPN, ECH, client certificates, DTLS, QUIC). Fixed on the way: a TLS 1.2
  ServerHello extension whose type the client did not send gets `unsupported_extension` (RFC 5246 section
  7.4.1.4), a session id over 32 bytes is malformed, a TLS 1.2-only hello carries no session id, a TLS 1.3 answer to
  a hello without TLS 1.3 is refused and the downgrade sentinel is checked only when TLS 1.3 was offered.
- **Never abort on input**: 20,000 seeded mutations (bit flips, truncations, length fields set to extremes) of the
  RFC 8448 server flight, of each test certificate and of a PEM bundle must each give `Err`, never an abort, a hang
  or a success with changed bytes. For the flight (T4: the whole §3 server stream through handshake, `read` to the
  end; 20,000 with `ZONTAN_TLS_VECTORS`, which holds the stream) the first record's version bytes are not mutated: Go
  accepts any value below `0x1000` there, as RFC 8446 §5.1 says to ignore it. A truncation at a record boundary after
  the server's Finished is the one success allowed, since `read` ends there as at `close_notify` (§1): the data read
  must be a prefix of the RFC's.
- **Constant time**: the IR check of §5.
- **Interop** (`tests/tls/run.sh`, part of every verify on Linux arm64, macOS and the x86-64 golden): a Go server
  (`tests/tls/fixture/server.go`) on one port picks its certificate by SNI from `*.localhost` names (resolved without
  DNS): `good`, `rsa`, `p384`, `expired`, `wrong`, `untrusted`, `chain-reversed`, `big-chain` (handshake messages over
  several records), `client-auth` (requests a certificate, accepts none), `close-no-notify`, `big` (a 64 MB body),
  `http10`. Zontan programs in `tests/tls/*.zt` call `set_ca_certs` with the fixture CA and check output and error
  messages; arm64 runs negotiate AES-GCM and x86-64 ChaCha20, so both AEADs meet Go. The fixture binary is built
  once per source hash (a `golang:1.26-alpine` container for Linux targets, the host Go on macOS).
- **Live survey** (opt-in, never in verify: `bin/zontan run tests/tls/live.zt`): about 50 hosts agents call (cloud
  and model APIs, GitHub, package registries, CDNs) plus badssl.com's `expired`, `wrong.host`, `self-signed`,
  `untrusted-root`, `sha256`, `ecc256`, `ecc384`, `rsa2048`, `rsa4096`, `rsa8192` and `tls-v1-2` endpoints; prints
  one line per host with the outcome. It is run before stage T5 merges, after each root store refresh, and its counts
  of TLS-1.2-only and P-256-only hosts decide stage T7. T5 run (2026-11-23, 56 agent hosts, about 1 minute): 52
  connect; `registry.npmjs.org` is TLS-1.2-only (`protocol_version`); `sts.amazonaws.com`, `management.azure.com`
  and `login.microsoftonline.com` close or reset the connection on an X25519-only TLS 1.3 ClientHello instead of
  sending a HelloRetryRequest (`Closed`), and a Go client limited the same way fails alike while adding P-256 makes
  all three connect (sts also takes X25519MLKEM768). That is 1 TLS-1.2-only and 3 P-256-only hosts, 7% of the list:
  the T7 gate is met. Every badssl.com endpoint, `tls-v1-2.badssl.com:1012` included, answers TLS 1.3 with
  `handshake_failure` (its servers stop at TLS 1.2), so their certificate cases are not reached; the local fixture
  covers them. A reset during the handshake reads `Closed("host:443: connection reset during the TLS handshake")`
  (step 11; it was a bare `Closed("host:443")` in this run).
  T7 run (2026-11-23, 18 s): 56 of 56 agent hosts connect (npm, sts, azure and the Microsoft login included).
  badssl.com's ten endpoints and `tls-v1-2:1012` refuse with "the server does not support the extended master
  secret" (their nginx lacks it; the note's §1 requires it, so that stays), and `ecc384` answers `handshake_failure`
  (P-384-only ECDHE).
- **Errors and docs**: `tests/errors` for E0204 (`std.tls`), the E0247 rules on `Conn`, an alias (`tls_connect`).
- **Fuzzer**: `tools/fuzz.zt` gains AEAD seal/open round trips and X25519 over generated inputs (differential with
  `--no-opt` and the x86-64 oracle, which runs the reference code).

## 10. Agent eval

After T5, task `bench/tasks/026-https-pages`: `pages --ca <pem> <url>` fetches a paginated JSON API over HTTPS with
a bearer token from `API_TOKEN`, follows `next` links, prints one summary line per item and a total; a certificate
problem exits 3 with one line naming it, a non-200 status exits 1, bad arguments exit 2. The fixture is a Python
`ssl` server in the harness (dev-only) with committed test certificates. Hidden tests: three pages, an empty page, a
wrong host name, an expired certificate, a CA that does not match, a 401, a 5 MB page (time and peak through
`program_resources.zt`). Go's reference uses `x509.CertPool` and `http.Transport`; Python's
`ssl.create_default_context(cafile=...)` and `urllib`.

Run `python3 bench/harness.py --tasks 026 --languages zontan go python --runs 8` (small low for iterations, large to
close the stage, never compared across models). Targets as for 025: pass and first-attempt rates >= Go, output tokens
per passed task <= 1.6x Go. A miss is read in the transcripts first (the `set_ca_certs` call, matching
`BadCertificate`) and fixed in the topic before the surface.

**Outcome (T6, 2026-11-23).** 26 scenarios plus 9 argument cases, references pass in all three languages (5 MB page: zontan 0.07 s / 42 MB, go 0.08 s / 45 MB, python 0.11 s / 71 MB). Cheap tier, Small effort low, 8 runs: zontan 8/8 passed, 7/8 first attempt, 10548 output tokens per pass (5221 thinking, 3.1 doc calls); go 8/8, 8/8 first attempt, 6600 (2800); python 8/8, 7/8, 5677. Output 1.60x Go (target <= 1.6x, met at the edge), thinking 1.86x; first-attempt rate is one run under Go. The one retry was the agent's own `std.json` logic (`as_str(null)` treated as an error although `is_null` is in the json topic), not a TLS or `set_ca_certs` problem, so no docs change. The `http-client` inventory program was copied closely, as expected. Large close-out (Large effort low, 4 runs, not comparable with small): all three 4/4 on the first attempt; zontan 3060 output tokens per pass, go 4184, python 3523 (0.73x Go). **T7 rerun (2026-11-23, after TLS 1.2 and P-256, small low, 8 runs).** zontan 8/8, 8/8 first attempt, 10529 output tokens per pass (5371 thinking, 2.8 doc calls); go 8/8, 8/8, 5798 (2596); python 8/8, 8/8, 5869. Zontan's tokens equal T6's (10548), so TLS 1.2 changed nothing for the agent; Go drew 12% fewer tokens than in T6, which puts the ratio at 1.82x, over the 1.6x target by sampling noise of the Go baseline (n=8). Pass and first-attempt rates equal Go. Results: `bench/results/20261123T150221Z-small.jsonl`. The fixture server needs Python 3.11 (OpenSSL 3): the system Python 3.9 with LibreSSL 2.8.3 answers Zontan's ClientHello with `handshake_failure`, which is a fixture-side limit, not measured further.

### Documentation

- SPEC.md: the std.net row gains `https://` URLs, `connect_tls(host, port)`, `set_ca_certs(pem)` and
  `BadCertificate`, about 30 tokens; the stage trims at least that much elsewhere (SPEC is over its 11.5k budget).
- `lib/doc/std.net.md`: a TLS section (the surface of §1, the failure table of §4 in five lines, the profile in two:
  TLS 1.3 and 1.2, no client certificates). `lib/doc/http-client.md`: an https example with a private CA and
  keep-alive over `connect_tls`. The `topics` line for std.net mentions https.
- [goals](goals.md): the checklist row; [performance-goals](performance-goals.md): a TLS row.

## 11. Later

- **Connection reuse** in `http_get` (a pool keyed by host and port): a handshake costs a round trip plus about a
  millisecond of CPU, so an agent making 1,000 calls to one API pays it 1,000 times. Its own design, with net.md's
  keep-alive and pipelining notes.
- **Server-side TLS** (`listen_tls` with a certificate and key) and client certificates: constant-time signing, key
  formats (PEM, PKCS#8), and a design of their own. Agents' servers sit behind proxies today.
- **Session resumption and 0-RTT**: only with connection reuse, and 0-RTT never for non-idempotent requests.
- **x86-64 kernels** (AES-NI, PCLMULQDQ): crypto §10.

## 12. Stages

Each stage is its own branch from `main` in a worktree (`../zontan-tls<n>`), verified and merged before the next:
`sh tools/verify.sh <worktree>`, `verify.sh --mac <worktree>` and
`sh zt-x64-golden/run.sh <worktree> --fuzz 100` (never `verify.sh --x64`), one heavy suite at a
time under `nice -n 10`. No stage refreshes the bootstrap seeds.

| Stage | Scope | Done when |
|---|---|---|
| T1 = crypto stage 4 | the internal-module import rule; `std.tls_crypto` with AES-GCM (arm64 kernels in `aead_kernels.zt`, bitsliced reference), ChaCha20-Poly1305, HKDF, X25519 (constant-time, DIT); the `mul_high` intrinsic (`UMULH`, x86-64 `mul`); vectors, Wycheproof, the IR constant-time check; benches against crypto §11's targets | all verifies green, AES-GCM targets met on macOS and in the container, ChaCha20-Poly1305 and X25519 recorded (their targets move to [port limits](port-limits.md) stage P1) |
| T2 = crypto stage 5 | bignums (Montgomery, 64-bit limbs), RSA PKCS#1 v1.5 and PSS verification, ECDSA verification on P-256, P-384, P-521; Wycheproof; benches | verifies green, §11 signature targets met |
| T3 | `std.tls_x509` (DER, PEM, certificates, chains, names, store reader), `tools/roots.zt` and the generated `std.tls_roots`, `tests/tls/certs/make.go` and its committed chains, mutation tests | every §9 certificate case and every non-skipped x509-limbo case passes; the generator reproduces the store byte for byte |
| T4 | `std.tls`: the pure handshake core, records, alerts, key updates; RFC 8448 replays; Go's recorded TLS 1.3 client flows; mutation tests of server flights | RFC 8448 §3 and §7 and Go's six recorded flows byte-exact |
| T5 | wiring: `Conn` hidden fields and E0247 rules, hooks and the loader's TLS list, runtime byte source, `connect_tls`, `set_ca_certs`, `SSL_CERT_FILE`, https in the HTTP client, `BadCertificate`, the process check; the Go fixture and `tests/tls/run.sh` in verify; the live survey; benches; SPEC, topics, goals and performance-goals rows | interop suite green on all three verifies, BoGo green with only the configured skips, §8 targets met or their gaps written down, live survey recorded |
| T6 | eval task 026 and its numbers in goals | targets of §10 |
| [sources](sources.md) S3 | no root data shipped: `compiler/ca_bundle.zt` embeds the build host's bundle, the runtime order of §1 with the system bundle fallback, bundle-mode parsing; `tools/roots.zt`, `lib/std/tls_roots.zt` and the distrust dates removed | done 2026-11-23: build walk equals the run-time parse on the host and junk bundles, order cases in `tests/tls/run.sh`, non-TLS binaries unchanged (§8 numbers) |
| T7 (gated) | TLS 1.2 with ECDHE-ECDSA and ECDHE-RSA over the three AEADs only, extended master secret required, renegotiation indication, the downgrade sentinel check in TLS 1.3; constant-time P-256 ECDHE also offered in TLS 1.3; design, bars and steps in [the T7 note](notes/tls12.md) (under [sources](sources.md), clean room) | starts when the live survey finds at least 3% of its hosts TLS-1.2-only or P-256-only (met at T5: 4 of 56, §9); done 2026-11-23 (note's steps 2-10 green; merge commit MERGE) |
| T8 (later) | SHA-3 and SHAKE (arm64 SHA3 instructions), ML-KEM-768, `X25519MLKEM768` as the first share | when T5-T6 are done and nothing above is open; Go offers it by default |
