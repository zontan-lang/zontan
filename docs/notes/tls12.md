# Note: TLS 1.2 client and constant-time P-256 ECDHE (TLS stage T7)

Stage T7 of [TLS](../tls.md) §12, under [sources](../sources.md) (rule 0, §10.1). Written 2026-11-23 by the note
session (branch `tls7`, worktree `../zontan-tls7`, from main 9d0c96b). Implementation sessions read this note, the
specifications of §2 and Zontan's own code (`std.tls`, `std.tls_ec`, `std.tls_ec_curves`, `std.tls_x509`,
`std.tls_crypto`, the runtime and compiler); they never open the material under "Not opened".

The gate is met: the T5 live survey (tls.md §9) found 1 TLS-1.2-only host and 3 hosts that need P-256 among 56 (7%,
gate 3%).

## 1. Scope and API

Nothing changes for agents: `connect_tls`, `http_get`, `http_post`, `http_request` and `set_ca_certs` keep their
signatures and `NetError` keeps its variants. What changes is which servers they reach:

- **TLS 1.2** (RFC 5246) when the server does not speak TLS 1.3: ECDHE key exchange only, ECDSA or RSA server
  certificates, the three AEAD suites only, the extended master secret required (RFC 7627), renegotiation indication
  sent and never renegotiating (RFC 5746).
- **P-256 ECDHE** (`secp256r1`, constant time) in both versions: listed in `supported_groups` after X25519; TLS 1.3
  sends only the X25519 share and answers a HelloRetryRequest for `secp256r1` with a P-256 share; a TLS 1.2 server may
  choose it in ServerKeyExchange.
- **The downgrade sentinel** (RFC 8446 §4.1.3): a TLS 1.2 ServerHello whose random ends in `DOWNGRD\x01` is refused.

Inside `std.tls` the pure core keeps its shape (tls.md §7 "A pure handshake core"). `Config` gains one field:

```
pub struct Config { ..., p256_scalar: Bytes, ... }
```

32 bytes, a big-endian integer in `[1, n - 1]`; the adapter (`hook_handshake`) and the BoGo shim fill it by rejection
sampling from `random_bytes(32)` (FIPS 186-5 A.4.2 "testing candidates"; a rejected draw reveals only that a discarded
value was out of range). The X25519 scalar serves both the TLS 1.3 share and a TLS 1.2 X25519 key exchange (one
connection, one ephemeral key either way).

`std.tls_ec` gains the P-256 key exchange:

```
pub fn p256_ecdh_public(scalar: Bytes) -> Bytes                               // 65 bytes, 0x04 || X || Y
pub fn p256_ecdh_shared(scalar: Bytes, peer: Bytes) -> Result[Bytes, Str]     // 32 bytes, the x coordinate
```

Data classes: the scalar is secret (constant time, §5.3); the peer's point, ServerKeyExchange, certificates and
handshake messages are public; the premaster and master secrets and the key block are secret and only flow through
HMAC (std.crypto, already on the constant-time list) and the AEADs.

## 2. Sources

Read (specifications and papers, cited by section):

- RFC 5246 (TLS 1.2): §5 (PRF), §6.2-§6.3 (records, key calculation), §7.1 (ChangeCipherSpec), §7.2 (alerts), §7.4
  (handshake messages: §7.4.1.2 ClientHello, §7.4.1.3 ServerHello, §7.4.1.4 extensions, §7.4.2 Certificate, §7.4.3
  ServerKeyExchange, §7.4.4 CertificateRequest, §7.4.5 ServerHelloDone, §7.4.6 client Certificate, §7.4.7
  ClientKeyExchange, §7.4.9 Finished), §8.1 (master secret), §6.2.3.3 (AEAD records).
- RFC 7627 (extended master secret): §3 (session hash), §4 (`extended_master_secret` derivation), §5.2 (client
  behaviour when the server does not echo the extension).
- RFC 5746 (renegotiation indication): §3.4 (client behaviour on the initial handshake), §4.2 (clients that do not
  renegotiate), §3.5 (no renegotiation: the `no_renegotiation` alert).
- RFC 8422 (ECC cipher suites for TLS 1.2): §5.1 (supported_groups, ec_point_formats), §5.4 (ServerKeyExchange
  `ECParameters` and `ServerECDHParams`), §5.7 (ClientKeyExchange), §5.10 (ECDH computation; X25519 in TLS 1.2), §5.11
  (public key validation).
- RFC 5288 (AES-GCM suites): §3 (nonce = 4-byte salt from the key block || 8-byte explicit nonce carried in the
  record; AAD). RFC 5289 §3.2 (the `_SHA256` and `_SHA384` ECDHE-GCM suites and their PRF hash).
- RFC 7905 (ChaCha20-Poly1305 for TLS): §2 (12-byte IV from the key block XORed with the padded sequence number, no
  explicit nonce; suite codes `0xcca8`, `0xcca9`).
- RFC 8446: §4.1.3 (downgrade sentinels), §4.2.1 (supported_versions in a TLS 1.2 ServerHello), §4.2.3 (PKCS#1
  schemes in `signature_algorithms` for TLS 1.2), §4.2.8.2 (P-256 key share encoding), §4.1.4 (HelloRetryRequest),
  Appendix D (backward compatibility, D.1 version negotiation, D.4 middlebox mode with a 1.2 server).
- RFC 8996 (deprecating TLS 1.0 and 1.1): the client never accepts them.
- RFC 9325 (BCP 195, TLS recommendations): §4.1-§4.2 (cipher suites: AEAD with ECDHE only), §3.5 (extended master
  secret).
- SEC 1 v2 §3.2.2 (public key validation), §3.3.1 (ECDH primitive: the x coordinate), SEC 2 v2 §2.4.2 (P-256
  parameters); FIPS 186-5 A.4.2 (key pair generation by testing candidates); RFC 5903 §8.1 (P-256 ECDH example).
- J. Renes, C. Costello, L. Batina, "Complete addition formulas for prime order elliptic curves", EUROCRYPT 2016:
  Algorithm 4 (complete addition, a = -3, projective), Algorithm 5 (mixed addition), Algorithm 6 (doubling, a = -3).
- Wycheproof's documentation for `ecdh_secp256r1_ecpoint_test.json` (flags `InvalidPublic`, `CompressedPoint`,
  `EdgeCaseSharedSecret`), x509-limbo and BoGo's porting notes (`PORTING.md`) as already used by T3-T5.

Black-box behaviour used (no code read): Go 1.26.5's `crypto/ecdh` timings (§4) and its zero-reader key (it is not
the key in Go's recorded flows, §7); the ServerHello extensions of Go's recorded TLS 1.2 client flows (all carry
`renegotiation_info`, `extended_master_secret`, most `ec_point_formats`); Go's `crypto/tls` as the fixture server and
BoGo's runner as peers.

Not opened: any TLS 1.2 or ECDH source code (Go `crypto/tls`, `crypto/ecdh`, `crypto/internal/fips140/nistec`,
BoringSSL, OpenSSL, rustls, ring, BearSSL, fiat-crypto, s2n). Go's recorded flow files are read as data only.

## 3. Survey and choice

TLS 1.2 client: every surveyed implementation (BoringSSL, OpenSSL, rustls, Go, s2n) runs the RFC 5246 state machine;
the choices are profile choices, and RFC 9325 fixes them: ECDHE only (no static RSA key exchange, no forward
secrecy without it), AEAD only (no CBC: Lucky 13, POODLE-class padding oracles), the extended master secret required
(the triple handshake attack, RFC 7627 §1), no renegotiation, no compression (CRIME). rustls makes the same cut
(ECDHE + AEAD + EMS required), which shows real servers accept it; the live survey of §7 checks.

| Choice | Picked | Why the others were not |
|---|---|---|
| Key exchange | ECDHE with X25519 or P-256 | static RSA has no forward secrecy and needs RSA decryption padding checks (Bleichenbacher); FFDHE: no server in the survey needs it |
| Suites | `ECDHE_{ECDSA,RSA}_WITH_AES_128_GCM_SHA256`, `..._AES_256_GCM_SHA384`, `..._CHACHA20_POLY1305_SHA256` | CBC suites need MAC-then-encrypt with constant-time padding removal, the bug class RFC 9325 retires |
| Master secret | extended master secret only; a server that does not echo the extension is refused | RFC 7627 §5.2 lets a client continue; without it a client is exposed to the triple handshake, and every surveyed server sends it |
| Renegotiation | send `renegotiation_info` (empty), never renegotiate: a HelloRequest gets a `no_renegotiation` warning and is otherwise ignored | renegotiation is how the 2009 prefix attack and the triple handshake worked; no agent use |
| Session resumption, tickets | none (as for TLS 1.3, tls.md §2) | needs a cache, and connection reuse comes first (tls.md §11) |
| P-256 scalar multiplication | fixed 4-bit window over Renes-Costello-Batina complete projective formulas, masked table reads | Montgomery ladder on short Weierstrass needs co-Z formulas with exceptional cases; Jacobian formulas (today's verify code) branch on doubling and infinity; signed (Booth) windows save about 12 additions per call but add a conditional negation per window: kept as a later lever (§8) |
| Fixed-base keygen | a comb for G with 4 teeth spaced 64 bits apart: 16 constant points `T[j] = sum of 2^(64 t) G over the bits t of j` (projective, Z = 1, T[0] the identity; 1.5 KB), 63 complete doublings, 64 complete additions and 64 masked selections (digit = bits c, c + 64, c + 128, c + 192 of k) | the variable-base routine on G spends 252 doublings; a large comb (about 88 KB) is too big for the size row of tls.md §8 (already 6.3% over), and P-256 runs only after a HelloRetryRequest or a TLS 1.2 server choosing it |
| Field | the generated P-256 Montgomery field of S2 (`std.tls_ec_curves`, branch-free mul, sqr, add, sub, neg; inversion by a fixed window chain) | nothing else exists in Zontan; its add/sub reduce with masks, its inversion's only branch is on the constant exponent |

## 4. Bars and ceilings

Measured 2026-11-23, macOS M4 Pro, Go 1.26.5 `crypto/ecdh` (`go test -bench`, 2 s):

| Operation | Go (arm64 assembly) | Go purego |
|---|---|---|
| P-256 key generation | 6.7 us | 18.9 us |
| P-256 shared secret | 23.7 us | 70.8 us |
| X25519 key generation + shared secret | 44.6 us | 44.9 us |

Bars (sources.md §7.1; Go's P-256 is assembly, so the primitive gate is purego):

- P-256 key generation + shared secret <= 89.7 us (1.0x Go purego) on macOS; the container number is recorded.
  Estimate: 252 doublings at 8M+3S+2m_b and 64 + 14 complete additions at 12M+2m_b, about 3,850 field
  multiplications at about 12 ns, plus 64 masked 16-entry selections and one inversion: about 50 us per scalar
  multiplication, 100 us for both; the miss, if any, is classified (std shape: signed windows; kernel: an arm64 field
  kernel, sources.md §7.3).
- TLS 1.2 handshake (X25519, ECDSA P-256 leaf under a P-384 intermediate) client CPU <= 1.0x Go's client against the
  same fixture; RSA-2048 chain likewise; recorded on both hosts.
- TLS 1.3 handshake through a HelloRetryRequest for P-256: recorded against Go (asm), no gate.
- Bulk over TLS 1.2 (download 1 GB, upload 1 GB, AES-128-GCM): <= 1.2x Go, the tls.md §8 rows for TLS 1.3.
- Size: the https binary grows by at most 48 KB (the G comb table takes 1.5 KB of it) (tls.md §8 row already over; the growth is reported with the levers);
  build time of `build std.tls --test` grows by at most 0.05 s.
- Programs without TLS-capable calls: byte-identical (`tests/tls/same_binaries.sh`).

## 5. Design

### 5.1 ClientHello (one hello for both versions)

| Field | Value |
|---|---|
| `legacy_version` | `0x0303` |
| `cipher_suites` | the three TLS 1.3 suites, then `0xc02b` ECDHE-ECDSA-AES128-GCM, `0xc02f` ECDHE-RSA-AES128-GCM, `0xc02c` ECDHE-ECDSA-AES256-GCM, `0xc030` ECDHE-RSA-AES256-GCM, `0xcca9` ECDHE-ECDSA-CHACHA20, `0xcca8` ECDHE-RSA-CHACHA20; without AES hardware the ChaCha20 suites move first in each list |
| `supported_groups` (10) | `x25519`, `secp256r1` |
| `ec_point_formats` (11) | `uncompressed` (RFC 8422 §5.1.2) |
| `signature_algorithms` (13) | today's TLS 1.3 list, then `0x0401`, `0x0501`, `0x0601` (RSA PKCS#1 v1.5 for TLS 1.2 ServerKeyExchange, RFC 8446 §4.2.3); TLS 1.3 CertificateVerify keeps refusing them |
| `signature_algorithms_cert` (50) | unchanged |
| `extended_master_secret` (23) | empty |
| `renegotiation_info` (0xff01) | one zero byte (empty `renegotiated_connection`); no SCSV |
| `supported_versions` (43) | `0x0304`, `0x0303` |
| `key_share` (51) | one X25519 share; after a HelloRetryRequest for `secp256r1`, one P-256 share (65 bytes) instead |

Order: 0, 10, 11, 13, 50, 23, 0xff01, 43, 44, 51.

### 5.2 Version selection

- `supported_versions` in the ServerHello says `0x0304`: TLS 1.3 as today. If it is present with any other value:
  `illegal_parameter` (RFC 8446 §4.2.1).
- Absent, `legacy_version` `0x0303`: TLS 1.2. The last 8 bytes of the server random equal `44 4F 57 4E 47 52 44 01`:
  `illegal_parameter`, "the server's random says a TLS 1.3 server was downgraded to TLS 1.2 (RFC 8446 section 4.1.3);
  something between client and server changed the handshake". (`...00`, the TLS 1.1 sentinel, cannot reach here.)
- Absent, anything else: `protocol_version`, "the server chose TLS 1.1; std.net speaks TLS 1.2 and 1.3" (SSL 3.0 and
  TLS 1.0 alike, RFC 8996).
- The record layer's expected version becomes `0x0303` for both; TLS 1.2 records have no inner content type and a
  ciphertext limit of 2^14 + 2048.

### 5.3 P-256 ECDHE in `std.tls_ec`

Representation: projective (X : Y : Z) over the S2 Montgomery field (`P256Fe`, 4 limbs), identity (0 : 1 : 0); a
point struct passed `mut` with a scratch struct (no heap block per operation, sources.md §5). Constants: `b` in
Montgomery form (`p256_fe_b()` exists), `3b` computed once per call as `b + b + b` or written as a literal; G's
coordinates decoded from SEC 2 with `p256_fe_decode`.

- `complete_add(p, q)`: Algorithm 4 of Renes-Costello-Batina (a = -3), 12M + 2m_b + 29a. Correct for every pair of
  inputs including equal points, inverses and the identity, so it has no branch.
- `complete_dbl(p)`: Algorithm 6 (a = -3), 8M + 3S + 2m_b + 21a.
- Scalar multiplication `k * P`: table T[i] = i * P for i in 0..15 (T[0] = identity, T[1] = P, T[2i] = dbl(T[i]),
  T[2i+1] = add(T[2i], P)). Then for each of the 64 nibbles of k from the top: 4 doublings (none before the first),
  a masked selection of T[nibble] (all 16 entries read, each limb `bxor(acc, band(mask, bxor(acc, entry)))` with
  `mask = wrapping_sub(0, is_equal(i, nibble))` computed by word operations), one complete addition. Nibble positions
  are public; nibble values are secret and only feed masks.
- Affine x: Z^-1 by `p256_fe_inv` (fixed exponent), x = X * Z^-1, out of Montgomery form, 32 bytes big-endian. A
  result at infinity is impossible for a valid peer point and 1 <= k < n (P-256 has prime order); the shared-secret
  function still checks Z = 0 with a word-level test after the multiplication (a public outcome: the handshake fails)
  and returns an error.
- `p256_ecdh_public(k)`: `k * G`, encoded `0x04 || X || Y`.
- `p256_ecdh_shared(k, peer)`: peer must be 65 bytes starting `0x04`, X and Y below p (`p256_fe_decode`), on the curve
  (`p256_on_curve`, public data, may branch); compressed points and the identity are refused (TLS 1.3 §4.2.8.2, RFC
  8422 §5.11). Then `k * peer` and its x coordinate.
- The constant-time checker (tls.md §5, port limits §2) covers both entries with the scalar as the secret parameter:
  a new golden job runs `zontan ir std.tls_ec --branches` through `tests/tls/constant_time.zt` with the two entries
  added to `public_entries()`; branches on public data (the peer point checks) sit outside the tainted flow.
- DIT: the multiplication runs between `set_dit` and `clear_dit` as X25519 does (crypto §11).

### 5.4 TLS 1.2 handshake (client)

After a TLS 1.2 ServerHello:

1. ServerHello checks: cipher suite among the offered TLS 1.2 suites; compression 0; `extended_master_secret`
   present, else `handshake_failure` and "the server does not support the extended master secret (RFC 7627), which
   std.net requires for TLS 1.2"; `renegotiation_info`, when present, empty (one zero byte), else
   `handshake_failure`; `ec_point_formats`, when present, includes `uncompressed`, else `illegal_parameter`; a
   session id equal to the client's (a resumption the client never offered): `illegal_parameter`; extensions the
   client never sends in TLS 1.2 (ALPN, SCT, `status_request`, `session_ticket`, `key_share`, `pre_shared_key`,
   `cookie`): `unsupported_extension` (RFC 5246 §7.4.1.4).
2. Certificate (TLS 1.2 form: a 3-byte list of 3-byte certificates, no entry extensions): verified by
   `config.verify_certificates` as in TLS 1.3; the key type must match the suite (ECDSA key for `ECDHE_ECDSA`, RSA for
   `ECDHE_RSA`), else `unsupported_certificate` and "the server's certificate key does not match the cipher suite it
   chose".
3. ServerKeyExchange: `curve_type` 3 (named curve), the group among the offered ones, the point (32 bytes for X25519,
   65 for P-256 as §5.3), then the signature scheme (2 bytes) and signature. The scheme must be offered in
   `signature_algorithms` and fit the key: ECDSA keys take `0x0403`, `0x0503`, `0x0603` regardless of curve (TLS 1.2
   does not bind the curve), RSA keys `0x0401`, `0x0501`, `0x0601` (PKCS#1 v1.5) or `0x0804`-`0x0806` (PSS); the
   signed data is `client_random || server_random || params` (RFC 8422 §5.4). A bad signature is
   `BadCertificate("the server's handshake signature does not verify")` with `decrypt_error`, as in TLS 1.3.
4. CertificateRequest (TLS 1.2 form: certificate types, signature algorithms, CA names): remembered; the client
   later sends an empty Certificate (RFC 5246 §7.4.6).
5. ServerHelloDone (empty body).
6. The client computes the shared secret (X25519: `x25519(scalar, point)` with the all-zero result refused; P-256:
   §5.3), sends [empty Certificate], ClientKeyExchange (a 1-byte-length point), then computes
   `session_hash = Hash(ClientHello .. ClientKeyExchange)`, `master_secret = PRF(premaster, "extended master secret",
   session_hash)[0..48]`, the key block `PRF(master, "key expansion", server_random || client_random)` cut into
   client key, server key, client IV, server IV (GCM: 16 or 32 byte keys, 4-byte IVs; ChaCha20: 32 and 12), sends
   ChangeCipherSpec, switches its write side (sequence 0), sends Finished with `verify_data = PRF(master, "client
   finished", Hash(transcript))[0..12]`, flushes.
7. The server's ChangeCipherSpec (exactly `0x01`; anything else `decode_error`; before it nothing but alerts): the
   read side switches (sequence 0). Then Finished: `PRF(master, "server finished", Hash(transcript incl. the client's
   Finished))[0..12]`, compared with `constant_time_equal`. A NewSessionTicket (never offered) is
   `unexpected_message`.
8. Zero the premaster, master and scalars in the state (tls.md §5), as T4 does for TLS 1.3.

The PRF (RFC 5246 §5): `P_hash(secret, label || seed)` with HMAC-SHA256, or HMAC-SHA384 for the `_SHA384` suite; the
transcript is the handshake bytes, hashed whole when needed (crypto §11), as TLS 1.3 does.

Messages arriving in a different order are `unexpected_message` with today's texts ("received unexpected handshake
message of type X when waiting for Y").

### 5.5 TLS 1.2 records

- AES-GCM (RFC 5288): nonce = 4-byte IV || 8-byte explicit nonce. The client writes its sequence number as the
  explicit nonce (unique per key); on read the explicit nonce is taken from the record. Record payload = explicit
  nonce || ciphertext || tag.
- ChaCha20-Poly1305 (RFC 7905): nonce = 12-byte IV XOR the left-padded sequence number; no explicit nonce.
- AAD = sequence number (8) || type (1) || version (2) || plaintext length (2), for both.
- No inner type, no padding; the header's type is the record's type. Application data before the handshake completes,
  or handshake data interleaved with application data after it, is `unexpected_message`.
- After the handshake the only handshake message accepted is HelloRequest (type 0, empty): answered with a warning
  `no_renegotiation` alert and dropped (RFC 5746 §4.2, RFC 5246 §7.4.1.1), counted in the useless-record limit (16).
  Any other handshake message is `unexpected_message`. KeyUpdate and NewSessionTicket are TLS 1.3 only.
- Alerts: warning-level `close_notify` ends the stream; other warnings are useless records; fatal alerts end the
  connection with `BadResponse("the server sent TLS alert <name>")`, as today's non-1.3 path already does.
- The record-path allocations follow T5 step 8b: seal in place with `aes_gcm_seal_in_place`, open with
  `aes_gcm_open_range` (the explicit nonce moves the range by 8).

### 5.6 TLS 1.3 with P-256

- A HelloRetryRequest selecting `secp256r1` (listed, no share sent): the second ClientHello carries one P-256 share
  `p256_ecdh_public(config.p256_scalar)`; the ServerHello's P-256 share goes through `p256_ecdh_shared`.
- A group other than the two listed: today's error, text "the server requires key exchange group <name>; std.net
  offers x25519 and secp256r1".

### 5.7 Errors (tls.md §4 additions)

| Situation | Error |
|---|---|
| TLS 1.1 or older | `BadResponse("x:443: the server chose TLS 1.1; std.net speaks TLS 1.2 and 1.3")` |
| downgrade sentinel | `BadResponse("x:443: the server's random says a TLS 1.3 server was downgraded to TLS 1.2 (RFC 8446 section 4.1.3); something between client and server changed the handshake")` |
| no extended master secret | `BadResponse("x:443: the server does not support the extended master secret (RFC 7627), which std.net requires for TLS 1.2")` |
| key type vs suite | `BadCertificate("x:443: the server's certificate key does not match the cipher suite it chose")` |
| renegotiation attempt | none: ignored with a warning alert |
| other group | `BadResponse("x:443: the server requires key exchange group secp384r1; std.net offers x25519 and secp256r1")` |

## 6. Edge cases and bug classes

- Downgrade: a 1.3-capable server forced to 1.2 by a middlebox (sentinel), a 1.2 ServerHello with
  `supported_versions` (`illegal_parameter`).
- Triple handshake and renegotiation prefix attacks: EMS required, renegotiation refused.
- Early ChangeCipherSpec (the 2014 OpenSSL CCS injection, CVE-2014-0224): a server ChangeCipherSpec before the
  client has sent its own Finished is `unexpected_message`; the read side switches keys only after that.
- Skipped messages (SMACK, "state machine attacks", 2015: a server skipping ServerKeyExchange or the
  ChangeCipherSpec to make the client use no key exchange or plaintext): the state machine accepts exactly one order;
  Finished before CCS is `unexpected_message`; a plaintext Finished is impossible because the read keys switch only
  on CCS and Finished is read after it.
- Invalid curve points (P-256 not on curve, coordinates >= p, compressed, identity, 64-byte point): refused before
  the multiplication. Low-order X25519 points: the all-zero result refused.
- Signature scheme confusion: PKCS#1 v1.5 in a TLS 1.3 CertificateVerify stays refused; a scheme not offered, or
  RSA scheme with an ECDSA key: `illegal_parameter`.
- Explicit nonce: a record shorter than 8 + 16 bytes under GCM is `bad_record_mac`; the explicit nonce is
  authenticated only through the AEAD (not in AAD), as RFC 5288 defines.
- Sequence numbers reset at each CCS, wraparound fails as today.
- Record limits: 2^14 + 2048 ciphertext, 2^14 plaintext after opening.
- Wycheproof ECDH categories: invalid public keys, edge-case shared secrets, points with coordinates p - 1 and 0,
  wrong lengths.

## 7. Test plan and expected cost

Steps on branch `tls7`, one commit each, each with its tests (large high per sources.md §4 and the routing table):

1. This note; tls.md §12 points to it. (Done in the note commit.)
2. **P-256 ECDH** in `std.tls_ec` (§5.3): RFC 5903 §8.1 example (i, g^i, r, g^r, g^ir); `k * G` against the variable
   time verify-path point code for 64 seeded scalars and the edge scalars 1, 2, n - 1, n - 2, 2^255, all-ones mod n;
   Wycheproof `ecdh_secp256r1_ecpoint_test.json` fetched by `tools/tls_vectors.py` into the vectors cache with its
   hash in `tests/tls/vectors.sha256`; a `math/big`-free differential: Go's `crypto/ecdh` in `tests/tls/sweep` on 128
   seeded scalar/point pairs; the constant-time golden job over `std.tls_ec`; mutation adequacy for the new point code
   (every single-operation mutant of `complete_add`, `complete_dbl`, the selection and the window loop fails a test);
   the bench of §4.
3. **P-256 in TLS 1.3** (§5.6): `supported_groups` gains `secp256r1`; HelloRetryRequest path and the ServerHello share;
   `Config.p256_scalar` with rejection sampling in the adapter and the shim; Go's recorded `HelloRetryRequest` and
   `P256-ECDHE` TLS 1.3 flows keep their stop at the group (their recorded P-256 key is not the zero-reader key, so
   they cannot replay; record why in the test name); unit test of a HelloRetryRequest for P-256 through the pure core
   against a scripted server built with the same key schedule functions.
4. **TLS 1.2 key schedule**: PRF, EMS master secret, key block, verify_data; unit tests against Go's recorded TLS 1.2
   flows (step 6 checks them end to end) and the PRF example values that circulate for RFC 5246 are not normative:
   only the flows count.
5. **TLS 1.2 messages and records** (§5.4-§5.5): marshal and unmarshal of Certificate (1.2), ServerKeyExchange,
   CertificateRequest (1.2), ServerHelloDone, ClientKeyExchange, HelloRequest; GCM and ChaCha20 record seal and open
   with explicit nonces; CCS handling; mutation tests (never abort) of a TLS 1.2 server flight, 20,000 with the vectors.
6. **TLS 1.2 state machine** (§5.2, §5.4) and the downgrade sentinel: Go's recorded TLS 1.2 client flows converted by
   `tools/tls_vectors.py` into `go_client_tls12.txt` (`X25519-ECDHE`, `ECDHE-ECDSA-AES-GCM`,
   `ECDHE-ECDSA-AES256-GCM-SHA384`, `ECDHE-ECDSA-CHACHA20-POLY1305`, `ECDHE-RSA-CHACHA20-POLY1305`,
   `ExportKeyingMaterial` as a plain flow, `RenegotiationRejected`) replayed byte for byte with Go's ClientHello
   injected (zero random, session id and X25519 scalar); the CBC, static-RSA, RC4, ALPN, SCT, client-certificate and
   `P256-ECDHE` flows must stop with the refusal §5.4 names (or, for P-256, at the client key exchange that differs);
   the downgrade sentinel, missing EMS and `supported_versions` = 0x0303 through scripted ServerHellos.
7. **Wiring and interop**: §4 texts in the runtime prefixes; fixture hosts `tls12` (ECDSA P-256 leaf, Go server
   `MaxVersion` TLS 1.2), `tls12-rsa`, `tls12-p256` (`CurvePreferences` P-256 only), `p256` (TLS 1.3 with P-256 only:
   a HelloRetryRequest), `tls11` (`MaxVersion` TLS 1.1: the refusal text); `tests/tls/*.zt` programs check output and
   errors on macOS, linux-arm64 (AES-GCM) and x86-64 golden (ChaCha20, so TLS 1.2 ChaCha20 records meet Go there).
8. **BoGo**: the shim accepts TLS 1.2 version ranges and `-curves 23`; `bogo_config.json` drops the 173 TLS-1.2 and 26
   group skips, keeps only named features still out (resumption, renegotiation, CBC, client certificates, ...), each
   with its reason; result counts in tls.md §9.
9. **Benches and size** (§4), mutation adequacy for the PRF and record code paths, `same_binaries.sh`.
10. **Close**: live survey rerun (every host that failed for TLS 1.2 or P-256 must now connect), eval 026 on small low
    for no regression, docs (tls.md decisions table, §1-§2, §4, §8, §9, §12; SPEC std.net row "TLS 1.2 and 1.3";
    `lib/doc/std.net.md`), memory, then merge ff after verify, `--mac`, x64 golden and BoGo.

Expected cost: P-256 about 50 us per scalar multiplication (§4), so a HelloRetryRequest handshake pays about 100 us
of P-256 and an RTT; a TLS 1.2 X25519 handshake costs what TLS 1.3 costs plus one PRF chain (a few HMACs, under 10
us). Code: about 6 KB for P-256 ECDH and 25-35 KB for TLS 1.2 in the https binary.

## 8. Results

**P-256 ECDH (steps 2-2b), macOS M4 Pro, nice, best of 3:** key generation + shared secret **135 us** per pair against
the bar 89.7 us (Go purego): **missed, 1.51x**. Key generation alone 43 us (Go purego 18.9 us: 2.3x), shared secret
about 92 us (Go purego 70.8 us: 1.3x). Step 2 ran key generation through the variable-base routine (175 us per pair);
the G comb of §3 took it from about 84 us to 43 us. Parts: fe_mul 11.8 ns, fe_add/sub 4.2 ns, complete doubling 217
ns, complete addition 246 ns, 16-entry selection 96 ns, variable-base table 3.5 us, inversion 3.6 us. The §4 estimate
(about 50 us per variable-base multiplication) assumed field additions near free; at 4.2 ns they are about 40% of a
doubling and 50% of an addition.

Classification (sources.md §7.2): **std shape** levers left: signed (Booth) windows in the variable-base routine
(about 12 fewer additions, 3 us), a wider comb for G within the 48 KB growth (fewer doublings, more selection reads);
**kernel** (§7.3): an arm64 P-256 field kernel would cut every formula, the same lever as port limits §1 for ECDSA
verification, but its trigger is not met (P-256 runs only after a HelloRetryRequest or when a TLS 1.2 server picks
it, and the handshake bars use X25519). Linux arm64 container (step 9, best of 3): 140 us per pair, key
generation alone 45 us; Go purego was not measured there, the macOS ratio stands.

Mutation adequacy (§7 step 2): every single-operation mutant of `complete_add`, `complete_dbl`, `window_table`,
`equal_mask`, `select_point`, `scalar_digit`, `scalar_mult`, `scalar_bit`, `comb_digit` and `generator_mult` (add and
sub swapped, mul or sqr turned into add, sub operands swapped, one operand or the output replaced by a neighbouring
temporary, a deleted line, bit operations swapped, literals and comparisons changed: 611 mutant runs) fails `zontan test
std.tls_ec` with the vectors, or does not compile, except equivalent ones: `shr` for `ushr` on a byte, doubling the
identity before the first addition, and computing even window entries by addition. The DIT switch is not functional
and is not covered by tests.

**Benches, size and build (step 9, 2026-11-23, after the rebase on main 039fb34; numbers in `bench/perf/README.md`
"TLS 1.2 and P-256").** Host load average 5-25 from other sessions throughout; every A/B alternated the two trees.

| Bar (§4) | Measured | Verdict |
|---|---|---|
| TLS 1.2 handshake, ECDSA P-256 leaf under P-384, client CPU <= 1.0x Go | 0.473 ms = 0.57x (macOS), 0.57x (container) | met |
| TLS 1.2 handshake, RSA-2048 chain, client CPU <= 1.0x Go | 0.70x (macOS), 0.64x (container) | met |
| TLS 1.3 through a HelloRetryRequest for P-256 | cpu 1.02x / 0.98x Go (asm P-256), recorded | no gate |
| TLS 1.2 bulk 1 GB, AES-128-GCM, <= 1.2x Go time | download and upload wall 0.98-1.03x (macOS), 1.07-1.10x (container) | met |
| https binary growth <= 48 KB | 1,048,912 -> 1,179,984 bytes stripped linux-arm64 (+131,072; `.text` +106,040) | **missed** |
| `build std.tls --test` growth <= 0.05 s | best of 7: 0.69 -> 0.80 s (+0.11 s), peak 96.8 -> 102.0 MB | **missed** |
| Programs without TLS-capable calls byte-identical | 243 of 243 (macOS and linux-arm64); the 4 std.net TLS benches grow | met |

Size, against the §7 estimate (6 KB P-256, 25-35 KB TLS 1.2): `nm` puts P-256 ECDH at about 37 KB (`window_table`
10.8 KB holds the inlined `complete_add` and `complete_dbl`, `p256_fe_inv` 5.0, `complete_add` 2.8, `scalar_mult` 2.7,
`load_point` 2.2, `complete_dbl` 2.2, `select_point` 2.0, `generator_mult` 1.9) and TLS 1.2 at about 60 KB
(`sealed_record_tls12` 6.3, `send_client_flight_tls12` 6.2, `read_server_key_exchange` 5.5, `open_tls12` 5.0,
`handshake_tls12` 4.2, `check_server_hello_tls12` 3.2, `negotiated_version` 2.5). The estimate counted source, not
what the code generator makes of it. Classification (sources.md §7.2): **compiler gap**, the codegen-size levers of
[port limits](../port-limits.md) §6 (no inlining of large callees into several callers, one shared error path per
function instead of one per early return, shared abort stubs); none applied here, since each changes every binary.

Build time: the std.tls test build compiles 1,597 more lines of `std.tls` and `std.tls_ec` (4,232 -> 5,829, tests
included), so it grows with the source (+38% lines, +16% time). A program that calls `http_get` with an https URL
builds in 0.58 -> 0.62 s (best of 7, +0.04 s, peak 74.7 -> 77.0 MB): inside 0.05 s. Classification: **compiler gap**,
the same per-line cost tls.md §8 already lists for the https build (0.56 s against 0.2 s); no TLS-side lever.

Mutation adequacy for the PRF and TLS 1.2 record paths (`tools/ec_mutants.py --family tls12`, the functions in
`TLS12_FUNCTIONS`, judged by `zontan test std.tls` with the vectors): 105 mutants, 80 killed, 22 do not compile, 3
survive and are equivalent: the PRF loop bound `<` as `<=` (one more HMAC block, cut by the final slice) and the two
key-block lengths one key or one IV longer (the PRF output is prefix-stable, the slices take the same bytes). The
first run left 4 more (keys of the pending half not cleared at ChangeCipherSpec, `c.hand.len() > 1` before the
server's ChangeCipherSpec, an empty AEAD record refused); the record tests now check each.

Eval 026 (small low, 8 runs, 2026-11-23): zontan 8/8 with 8/8 first attempts, 10,529 output tokens per pass against T6's 10,548; go 5,798 (T6 6,600), so the ratio reads 1.82x against T6's 1.60x. The zontan side did not move; the ratio shift is the Go baseline's draw. No regression in pass or first-attempt rate.

Live survey (tests/tls/live.zt, 18 s): 56 of 56 agent hosts connect (T5: 52); badssl.com's ten endpoints and `tls-v1-2:1012` refuse for lack of the extended master secret, which §1 requires and stays; `ecc384` answers `handshake_failure` (P-384-only ECDHE).

T7 done.
