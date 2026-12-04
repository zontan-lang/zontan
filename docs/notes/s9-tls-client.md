# Note: the TLS client (stage S9)

Stage S9 of [sources](../sources.md) §10. Written 2026-12-01 by the note session (three sessions, branch `s9`, from main
22a9a54; parts 1 and 2 measured the baselines, recorded the contract and read the sources, part 3 wrote this note).
Implementation sessions read this note, the sources of §2 and Zontan's own code; they never open the material listed
under "Not opened".

## 1. Scope and API

New code replaces `lib/std/tls.zt` whole: 4,603 lines, of which 2,936 are code and 1,667 are 42 tests. It holds the TLS
1.3 client ported from Go's `crypto/tls` (T1-T4), T5's ported pieces (`dial`, `closeNotify`, `readFromUntil`, the
handshake deadline; sources §10.1) and T7's own TLS 1.2 and P-256 key-share code, which shares the file and so cannot
be read either. The behaviour to keep is the one [tls.md](../tls.md) §1-§5 and §9 and the [T7 note](tls12.md) §5-§6
describe, with the changes of §5.12 below.

Not S9's, called by their signatures only: certificates and chains (`std.tls_cert`, S8), ECDSA and P-256 (`std.tls_ec`,
S2/T7), RSA verification (`std.tls_crypto`, S6), the AEADs (`std.tls_cipher`, S4/S5), X25519 (`std.tls_x25519`, S4),
hashes, HMAC and randomness (`std.crypto`), the embedded roots (`std.tls_roots`), and the runtime's hook callers
(`lib/runtime.zt:8766-9025`), which stay as they are.

**Callers.** Nothing in the repository imports `std.tls` except through the compiler's hook binding
(`compiler/ir.zt:146-152`). The runtime calls seven entries; their names and signatures stay (today's, from a grep of
the `fn hook_` lines of the port):

| Hook (`lib/native.zt:141-147`) | `std.tls` entry | Contract (from `lib/runtime.zt`, own code) |
|---|---|---|
| `tls_handshake_hook` | `hook_handshake(fd: Int, host: Str, store: Bytes, state: List[Int]) -> Str uses rand, time` | runs the handshake on a connected socket; `""` on success with the session kept in `state[0]` (`TLS_SESSION_SLOT`, through `keep_object`), else a failure code; `connect_tls_result` closes the socket on failure, `start_tls_result` does not |
| `tls_read_hook` | `hook_read(state) -> Bytes uses time` | the plaintext of the next application-data record; empty means end of stream or failure, told apart by `hook_failure`. The runtime keeps the remainder of a record larger than the caller's buffer (`TLS_PENDING_SLOT`) and checks the owner task (`TLS_OWNER_SLOT`) |
| `tls_failure_hook` | `hook_failure(state) -> Str` | `""` after a clean end, else the failure code |
| `tls_write_hook` | `hook_write(state, data: Bytes) -> Str uses time` | the whole write in one call (a 64 KiB `write_bytes` arrives as one call); `""` or a failure code |
| `tls_close_hook` | `hook_close(state) -> Unit uses time` | called in the owner task when the session slot is set, after the runtime set a 5 s send timeout |
| `tls_parse_roots_hook` | `hook_parse_roots(pem: Str, bundle: Int) -> Bytes` | `parse_ca_certs` (strict, `set_ca_certs`) or `parse_bundle_roots` (`SSL_CERT_FILE`, system bundle); result encoding unchanged |
| `tls_embedded_roots_hook` | `hook_embedded_roots() -> Bytes` | `std.tls_roots`' store |

A failure code is one tag byte and a text the runtime prefixes with `host:port: ` (`tls_failure`,
`lib/runtime.zt:8777`): `C` BadCertificate, `R` BadResponse, `X` Closed, `T` Timeout, `E` + decimal errno (the
runtime's socket error), anything else NetOther. `tests/errors/e0204_std_tls.zt` imports `std.tls (handshake)`, so a
public `handshake` stays in `std.tls`. The BoGo shim is a test of the module that holds the client (§7).

**Modules** (new names start with `std.tls`, so they are internal; `tools/embed.zt` lists them before `tls`):

- `std.tls_keys`: HKDF (RFC 5869), HKDF-Expand-Label and Derive-Secret, the TLS 1.3 key schedule, the TLS 1.2 PRF,
  extended master secret and key block. Pure functions over `Bytes`.
- `std.tls_record`: the record layer of both versions: per-direction cipher state, sequence numbers, the receive
  buffer, record parsing, opening and sealing, the send batch, alerts and the record-level counters.
- `std.tls_client`: ClientHello, the handshake message reader and transcript, the TLS 1.3 and TLS 1.2 client flows,
  post-handshake messages, the session, failures, the socket and test wires, and the functions the hooks call.
- `std.tls` (rewritten at the switch, about 80 lines): the seven hook entries and `handshake`, each forwarding to
  `std.tls_client`.
- `std.tls_wire` (S8's cursor) gains a message writer (§5.3); its reader names stay.

**Data classes.** Secret: the X25519 and P-256 scalars, the ECDHE shared secret, every TLS 1.3 secret (handshake,
master, traffic, finished keys), the TLS 1.2 premaster, master secret and key block, traffic keys and IVs, and
application plaintext. Public: every handshake message and the transcript, certificates, signatures, record headers,
lengths, sequence numbers, alerts, cipher suite and group choices, and the result of each check (a failed Finished is
public once it fails). Secret-dependent code is in `std.tls_keys`, the nonce construction of `std.tls_record` and the
callees of other modules (§5.11).

## 2. Sources

Read in the note sessions:

- RFC 8446 (TLS 1.3), fetched from rfc-editor.org 2026-12-01: §2, §4.1.1-§4.1.4 (ServerHello, downgrade sentinels,
  HelloRetryRequest: one only, must change the hello, ServerHello suite equal to the HRR's), §4.2 (extension rules: an
  unsolicited response is `unsupported_extension` except `cookie` in HRR, a recognised extension not allowed in the
  message is `illegal_parameter`, no duplicates; the table of messages per extension), §4.2.1, §4.2.8 (key_share),
  §4.3.1-§4.3.2, §4.4.1 (transcript, `message_hash`), §4.4.2 (certificate entry extensions must correspond to the
  ClientHello; empty Certificate is `decode_error`), §4.4.3, §4.4.4, §4.6.1, §4.6.3 (KeyUpdate), §5, §5.1 (no
  interleaving, alignment at key changes, no zero-length handshake fragments, one alert per record), §5.2-§5.5 (record
  protection, nonce, padding, limits on key usage), §6 (alerts), §7.1-§7.5 (key schedule, traffic keys, updates,
  (EC)DHE secret, all-zero X25519 check), §9.2 (mandatory extensions), appendix A.1 (client state machine), B.3, D.4
  (middlebox compatibility mode).
- RFC 5246 §6.2.3.3, §7.1, §7.2, §7.4.1.4, §7.4.9 and §5 (PRF); RFC 5288 §3 (GCM explicit nonce may be the sequence
  number); RFC 7905 §2 (ChaCha20-Poly1305 nonce: padded sequence XOR IV); RFC 7627 §4 (`session_hash`); RFC 8422 §5.4
  (ServerKeyExchange signed data); RFC 5746 §3.4, §4.2 (renegotiation_info, refusing renegotiation); RFC 5869 §2.2-§2.3,
  appendix A (HKDF and its vectors); RFC 6066 §3 (server_name, empty in the server's answer); RFC 8448 (the traces of
  §3, §5 and §7, as extracted into `rfc8448.txt` by `tools/tls_vectors.py`); RFC 9325 (current recommendations).
- Zontan documents: [sources](../sources.md) whole; [tls.md](../tls.md) whole (§1 surface and `start_tls`, §2 profile,
  §3, §4 errors, §5 secrets, §6, §7 modules, hooks and the T1-T5 deviation lists as behaviour facts, §8 rows and the
  step-8b record story, §9 tests, §12); [tls12](tls12.md) whole; [s5-aes-gcm-kernels](s5-aes-gcm-kernels.md) §4 and
  §8 (TLS rows and the upload profile); [capabilities](../capabilities.md) §4.5; [port limits](../port-limits.md) §3 and
  §6; [s8-x509](s8-x509.md) §1-§7 and [s4-aead-x25519](s4-aead-x25519.md) (form); `bench/perf/README.md` "TLS
  connections"; `docs/goals.md` Missed bars.
- Own code read: `lib/native.zt` (the `std.native` signatures and lines 141-147), `compiler/ir.zt:140-156`,
  `lib/runtime.zt:8766-9025` (codes, `tls_failure`, the hook callers, slots) and the `sockaddr_text`/`sys_connect`
  lines, `tools/embed.zt:72`, the public functions of `lib/std/crypto.zt`, `lib/std/tls_cipher.zt`,
  `lib/std/tls_wire.zt`, `lib/std/tls_x25519.zt`, `lib/std/tls_ec.zt` and `lib/std/tls_cert.zt`, `tests/tls/*.zt`
  (`constant_time.zt` lines 155-165), `tests/tls/expected/*.stdout`, `tests/tls/run.sh`, `tests/tls/bogo*.sh`,
  `tests/errors/e0204_std_tls.zt`, the formats of the vectors cache files.
- Single-pattern greps, recorded: in `lib/std/tls.zt` the import lines 3-15, `^pub `, `fn hook_` and `^pub fn
  handshake` (signature lines only); in `lib/std/tls_crypto.zt` the lines `^pub fn rsa_verify`, `^pub enum
  SignatureHash` (and its three variants) and `^pub fn hkdf`.

Not read: RFC 9110 §4.2 (the default ports are `scheme_port` in the runtime, sources §10.1, and do not change); BoGo's
porting notes (tls.md §9 states the shim contract the runner needs).

Not opened, by anyone in this stage: `lib/std/tls.zt` beyond the greps above, `lib/std/tls_crypto.zt` beyond the greps
above, `compiler/stdlib.zt`, `bootstrap/`, `docs/notes/native-audit/std-tls.md`; Go's `crypto/tls`, BoringSSL, rustls,
s2n-tls, NSS and OpenSSL sources. Upstream code ran only as binaries: Go through `bench/perf/tls` and the fixture
server, the port through the benchmarks and its test suite.

**Leaked, recorded.** The size probe of part 1 printed twelve function names of the port (`read_record_or_ccs`,
`unmarshal_server_hello`, `marshal_client_hello`, `process_hello_retry_request`, `send_client_flight_tls12`,
`sealed_record_tls12`, `handshake_tls13`, `read_server_certificate`, `read_server_key_exchange`, `open_tls12`,
`unmarshal_encrypted_extensions`, `handshake_tls12`); tls.md §8 names `write_record_locked`, `encrypt` and
`read_from_until`; tls.md §7 (read whole in part 2) names about seventy Go functions and fields of `crypto/tls` in its
source and deviation lists (`clientHandshake`, `readRecordOrCCS`, `processHelloRetryRequest`, `handleKeyUpdate`,
`writeRecordLocked`, `maxPayloadSizeForWrite`, `finishedHash`, `halfConn`, ...) and the port's public types (`Conn`,
`Transport`, `Config`, `HalfConn`, `Failure`). Names only, no code; the new code uses none of these names except
`handshake`, which E0204's test needs. Implementation sessions must not open the native-audit file or tls.md §7's
"Sources: port, do not invent" (lines 613-838); every behaviour fact they need from it is in this note.

## 3. Survey and choice

Go's std is the only standard-library TLS client among C/C++, Rust and Go (sources §7.1), so it is the gated baseline.
Others are known from their documentation only and are not measured.

| Component | Options | Pick | Why |
|---|---|---|---|
| Handshake control | (a) an explicit state value and a dispatcher per incoming message (RFC 8446 A.1's diagram; rustls's manual describes states as types, each handling one message and returning the next); (b) straight-line code per flight, each step pulling the next message of the type it expects; (c) a sans-I/O core fed with bytes, its output drained by the caller (rustls, s2n-tls) | (b), with the A.1 state named in each step for its error | a client's handshake is a fixed sequence with two optional messages (HelloRetryRequest, CertificateRequest) and runs in its own task, which may block; (a) and (c) add a dispatcher, stored state and an output queue that blocking reads do not need. Tests inject the server's bytes through a script wire (§5.9), which gives (c)'s testability |
| Receive buffering | (a) a new buffer per socket read, appended to the remainder; (b) one buffer with start and end offsets, the partial record moved to the front when the tail is short; (c) a ring | (b), released whenever it holds no byte | one move of at most one partial record per refill and no allocation while a stream runs; a ring splits records at the wrap. Released when empty, an idle connection holds no buffer (the 100-connections row) |
| Send path | (a) copy the payload into a record, seal in place, one send per record; (b) seal from the caller's bytes into the record (separate source and destination); (c) all records of one write sealed into one buffer, one send loop | (b) for TLS 1.2 and ChaCha20, (c) for every write; TLS 1.3 AES-GCM keeps the copy unless §5.6's measurement asks for a trailer-byte entry | S5's profile names the payload copy (`rt.copy_bytes` 5.7%) and the kernel send path as Zontan's extra over Go on the TLS 1.2 upload |
| Transcript | (a) the handshake bytes kept, hashed whole when a hash is needed; (b) a running hash state that can be copied | (a) | std.crypto has one-shot hashes only; four hashes of at most about 10 KB cost about 10 us of a 400 us handshake (§7), and a copyable state is std.crypto's change, not S9's |
| Key schedule | one function per RFC 8446 §7.1 step; a table-driven derivation | one function per step, plus two precomputed constants per hash (§5.2) | the steps are few and each is checked against RFC 8448 |
| HKDF | std.tls_crypto's (a port today, S6's file); own in `std.tls_keys` | own | S9's sources list RFC 5869; S6 keeps `tls_crypto`'s signatures until its own switch (§5.13) |
| Kernel TLS offload | Linux kTLS (the kernel seals records after the handshake) | not used | Linux only, a kernel module the container may lack, nothing on macOS; recorded as a ceiling idea, not measured |

No algorithm here is new: each is in the RFCs of §2.

## 4. Bars and ceilings

Baselines of part 1 (main 22a9a54, Go 1.26.5, M4 Pro macOS and the Linux arm64 container of `bench/perf/inside.py`,
best of 3 inside each run, load average 3.7-4.9). Server: the Go fixture of `tests/tls/fixture`.

Handshake, 2,000 sequential `connect_tls` + `close`, ms per handshake (wall / client CPU):

| Site | Zontan macOS | Go macOS | Zontan / Go | Zontan container | Go container | Zontan / Go |
|---|---|---|---|---|---|---|
| ecdsa-chain (TLS 1.3, P-256 leaf under P-384) | 0.594 / 0.414 | 0.971 / 0.710 | 0.61x, 0.58x | 0.545 / 0.422 | 1.189 / 0.793 | 0.46x, 0.53x |
| rsa-chain (TLS 1.3, RSA-2048) | 1.099 / 0.253 | 1.327 / 0.393 | 0.83x, 0.64x | 1.426 / 0.260 | 1.947 / 0.463 | 0.73x, 0.56x |
| p256 (TLS 1.3 through HelloRetryRequest) | 0.564 / 0.361 | 0.580 / 0.381 | **0.97x, 0.95x** | 0.523 / 0.374 | 0.879 / 0.477 | 0.59x, 0.78x |
| tls12 (ECDSA) | 0.637 / 0.422 | 1.016 / 0.750 | 0.63x, 0.56x | 0.610 / 0.446 | 1.365 / 0.890 | 0.45x, 0.50x |
| tls12-rsa | 1.161 / 0.279 | 1.411 / 0.451 | 0.82x, 0.62x | 1.180 / 0.285 | 1.845 / 0.565 | 0.64x, 0.50x |

Peak RSS of the handshake loop: Zontan 3 MB macOS / 1 MB container, Go 18 / 9 MB.

https, wall / CPU / peak (part 1, one run):

| Case | Zontan macOS | Go macOS | Zontan / Go | Zontan container | Go container | Zontan / Go |
|---|---|---|---|---|---|---|
| 1,000 gets of 1 KB | 0.40 s / 0.23 s / 3 MB | 0.64 / 0.42 / 19 MB | 0.62x, 0.55x | 0.44 / 0.24 / 1 MB | 1.00 / 0.54 / 9 MB | 0.44x, 0.45x |
| download 1 GB | 0.94 / 0.41 / 3 MB | 0.97 / 0.49 / 12 MB | 0.97x, 0.83x | 0.93 / 0.42 / 2 MB | 0.96 / 0.46 / 4 MB | 0.97x, 0.92x |
| download 128 MB | 0.12 / 0.05 / 3 MB | 0.13 / 0.06 / 12 MB | 0.96x, 0.84x | 0.13 / 0.05 / 1 MB | 0.15 / 0.07 / 4 MB | 0.91x, 0.76x |
| upload 1 GB | 0.33 / 0.33 / 3 MB | 0.33 / 0.33 / 12 MB | 0.99x, 0.99x | 0.36 / 0.34 / 2 MB | 0.34 / 0.33 / 3 MB | 1.06x, 1.05x |
| TLS 1.2 download 1 GB | 0.93 / 0.38 / 3 MB | 0.94 / 0.48 / 13 MB | 0.99x, 0.81x | 0.91 / 0.40 / 2 MB | 0.94 / 0.45 / 4 MB | 0.97x, 0.88x |
| TLS 1.2 upload 1 GB | 0.33 / 0.32 / 3 MB | 0.30 / 0.29 / 12 MB | 1.10x, 1.10x | 0.38 / 0.36 / 4 MB | 0.30 / 0.29 / 3 MB | 1.27x, 1.27x, peak 1.09x |

100 open connections add: Zontan +1.1 MB macOS / +1.0 MB container; Go +5.8 / +5.1 MB.

The upload rows, re-run three times per host (parts 2 and 3; raw files in `~/.cache/zontan-native/s9-bench/upload-rerun/`,
wall / CPU in seconds, best of 3 inside each run):

| Row | Zontan macOS runs 1-3 | Go macOS | Zontan container runs 1-3 | Go container | Best vs best macOS, container |
|---|---|---|---|---|---|
| upload 1 GB (TLS 1.3) | 0.361/0.359, 0.332/0.330, 0.332/0.330 | 0.324/0.322, 0.335/0.334, 0.333/0.331 | 0.33/0.32, 0.36/0.35, 0.35/0.34 | 0.35/0.34, 0.36/0.35, 0.33/0.32 | 1.02x, 1.00x |
| TLS 1.2 upload 1 GB | 0.334/0.332, 0.333/0.330, 0.341/0.339 | 0.304/0.302, 0.301/0.299, 0.301/0.300 | 0.36/0.35, 0.36/0.35, 0.40/0.39 | 0.36/0.35, 0.38/0.37, 0.32/0.31 | **1.11x, 1.13x** |
| download 1 GB | 0.954/0.422, 0.943/0.411, 0.940/0.410 | 0.977/0.484, 0.974/0.488, 0.971/0.490 | 0.93/0.41, 0.96/0.43, 0.96/0.41 | 0.95/0.43, 0.99/0.47, 0.94/0.43 | 0.97x, 0.99x |
| TLS 1.2 download 1 GB | 0.942/0.398, 0.945/0.392, 0.935/0.386 | 0.949/0.483, 0.944/0.482, 0.939/0.483 | 0.92/0.41, 0.92/0.40, 0.95/0.41 | 0.95/0.46, 0.93/0.44, 0.93/0.44 | 1.00x, 0.99x |

Reading: Zontan's TLS 1.2 and TLS 1.3 uploads cost the same; Go's TLS 1.2 upload is 9-10% faster than its own TLS 1.3
upload on macOS, and the container's Go varies 0.32-0.38 s between runs (load 3-5, one foreign container in run 3).
Zontan's peaks stay 2-5 MB against Go's 3-13 MB. goals.md's Missed bars row (container TLS 1.2 upload 1.22x, macOS
0.96x, measured by S5) is the same row; the three-run medians here say 1.0-1.1x on both hosts, so the row is close to
the bar and noisy.

Size, build and tests (part 1):

- A program whose `main` is one `http_get("https://example.com/")`: linux-arm64 stripped 1,114,448 B (`.text`
  1,066,492 B); macOS 1,590,483 B. `std.tls` text in that binary: 254,720 B in 138 symbols (plus up to 11,712 B
  shared by name with other modules); the record read path alone 25,120 B; the two largest message codecs 15,072 and
  11,040 B.
- Build of that program: 0.66-0.67 s, compiler peak 83.3 MB (macOS); `bin/zontan build --test std.tls`: 0.78-0.81 s,
  peak 105.5 MB.
- `bin/zontan test std.tls`: 42 passed, 1.8 s; `sh tests/tls/bogo.sh`: 295 pass, 0 unexpected failures, 36 s.

**Bars** (sources §7.1; Go's std, assembly included, is the gated baseline; S5 already gave AES-GCM its kernels, so no
new kernel is planned):

1. Time and CPU: every tls.md §8 row at most 1.0x Go on both hosts, best of 3 runs of best of 3. The p256 row on macOS
   (0.97x / 0.95x) leaves S9's own code about 3% of headroom; the two upload rows need about 0-3% (TLS 1.3) and 10-13%
   (TLS 1.2) off the write path.
2. Memory: every row's peak at most 1.0x Go; 100 open connections add at most today's +1.1 MB.
3. No worse than the port on any dimension (sources §7.2): an A/B of main's port against the branch, five alternating
   runs per side, best against best; a row is "no worse" within 2%, the spread of the same binary across the macOS
   upload re-runs (0.332-0.361 s).
4. Code: the text of `std.tls` and the new `std.tls_*` modules in the linux-arm64 https probe below 254,720 B; the
   stripped probe below 1,114,448 B.
5. Build: the https program at most 0.67 s; `build --test` of each new module at most 0.78 s.
6. Checks: BoGo 0 unexpected failures with at least 295 passing and a disabled list that only shrinks; the interop
   goldens' texts unchanged; RFC 8448 and Go's recorded flows byte for byte; 20,000 mutations never abort; the live
   survey 56 of 56 agent hosts before merge.

A missed time or memory bar against Go becomes a Missed bars row with its cause (direction §8) and does not hold gate
1; bars 3-6 hold the merge.

**Ceilings** (recorded, not gated): kTLS on Linux for the upload rows; BoringSSL and rustls clients are not measured.

## 5. Design

### 5.1 Shape (sources §5)

- Errors are values: every function that can fail returns a status, and the session holds one failure (§5.10). No
  `fail` call on input from the network: the never-abort rule (tls.md §9).
- Parsers read through `std.tls_wire`'s cursor (`Der`, `read_uint8/16/24/32`, `read_uint8/16/24_length_prefixed`,
  `read_slice`, `skip`, `is_empty`): each message parser returns `Bool`, and the caller turns `false` into one
  `decode_error` with one text per message ("the server's <message> is malformed"). Specific texts exist only where
  tls.md §4, §5.7 of tls12.md or a golden needs them (§5.10).
- Allocation: none per record on the write path; one per record on the read path (the plaintext returned to the
  runtime); the handshake allocates its messages, transcript and keys and frees them when it ends (§5.8).
- Size: one error path per function and no per-return message building (port limits §6); message codecs share the
  cursor and writer; large callees are called, not copied into several callers.

### 5.2 `std.tls_keys`

- `hkdf_extract(hash, salt, ikm)`, `hkdf_expand(hash, prk, info, length)` from RFC 5869 §2.2-§2.3 over
  `hmac_sha256`/`hmac_sha384` (`hash` is a two-value enum: SHA-256, SHA-384; `length` at most 255 x the hash size).
- `expand_label(hash, secret, label, context, length)`: the `HkdfLabel` of RFC 8446 §7.1 (2-byte length, "tls13 " +
  label with a 1-byte length, context with a 1-byte length); `derive_secret(hash, secret, label, transcript_hash)`.
- TLS 1.3 schedule without PSK: `early = Extract(0, 0)` and `derived_early = Derive-Secret(early, "derived", "")` do
  not depend on the connection, so they are two constants per hash (32 and 48 bytes); a test recomputes them (sources
  §5). Then `handshake = Extract(derived_early, ecdhe)`, `c hs traffic` and `s hs traffic` over Hash(ClientHello ..
  ServerHello), `master = Extract(Derive-Secret(handshake, "derived", ""), 0)`, `c ap traffic` and `s ap traffic` over
  Hash(ClientHello .. server Finished). Traffic keys: `key` (16 or 32 bytes) and `iv` (12) by Expand-Label; finished
  keys by `"finished"`; updates by `"traffic upd"` (§7.2).
- TLS 1.2: `P_hash` with HMAC-SHA256 or HMAC-SHA384 (RFC 5246 §5); `master = PRF(premaster, "extended master secret",
  session_hash)[0..48]` (RFC 7627 §4); key block `PRF(master, "key expansion", server_random || client_random)` cut
  into client key, server key, client IV, server IV (GCM: 16 or 32 and 4; ChaCha20: 32 and 12); Finished
  `PRF(master, "client finished" / "server finished", Hash(transcript))[0..12]`.
- No branch, index or loop bound depends on a secret byte; lengths and labels are public (§5.11).

### 5.3 Messages, ClientHello and the transcript

- **Writer** in `std.tls_wire`: appends `u8/u16/u24/u32` and bytes to a `Bytes` builder, and opens a length-prefixed
  block of 1, 2 or 3 bytes whose length is written when it closes. Only the client writes with it, so it has no
  failure path; the maximum message it writes (a ClientHello with a P-256 share and a cookie) is checked in a test.
- **ClientHello** (tls.md §2, one hello for both versions, tls12.md §5.1): record version `0x0301` for the first hello,
  `0x0303` for the second (RFC 8446 §5.1); `legacy_version` `0x0303`; 32 random bytes; a 32-byte session id when TLS
  1.3 is offered, empty otherwise; the suites and the extensions in tls.md §2's order (0, 10, 11, 13, 50, 23, 0xff01,
  43, 44, 51), ChaCha20 first when `supports_aes_gcm()` is false. `server_name` is absent for IP literals (`parse_ip`
  of `std.tls_cert`) and the trailing dot is dropped. A `Hello` value carries the encoded bytes and the decoded offer
  (versions, suites, groups and their order, signature schemes, the extension types sent, the session id, the shares
  sent). The flows check the server against the offer, never against constants, so tests may inject another
  client's hello (§7): `parse_client_hello(bytes) -> Option[Hello]`, the inverse of the builder, also checks the
  builder in a round trip.
- **Hello parameters** (the BoGo shim's flags and production defaults): the version range (TLS 1.2-1.3 in production),
  the group order (X25519 then P-256; `-curves 23` puts P-256 first and sends its share), the SNI name or none, and the
  32 bytes each of random, session id and scalar(s), drawn by the hook with one `random_bytes` call; a P-256 scalar is
  drawn only when P-256 is needed (`p256_ecdh_scalar_in_range` rejects and redraws).
- **Message reader**: handshake records append to one reassembly buffer; a message is a 4-byte header (type, 3-byte
  length) and its body, at most 64 KiB, `Certificate` at most 256 KiB (tls.md §2), else `decode_error` with "TLS
  handshake message of N bytes is over the limit". `next_message(expected)` returns the next whole message or reads more records; it
  appends the message's bytes to the transcript as it hands it out. Rules of RFC 8446 §5.1 at this level:
  zero-length handshake records are `unexpected_message`; while a message is partial, any record other than
  handshake is `unexpected_message` (an alert still reports itself, §5.7); the buffer must be empty after the
  ServerHello, a HelloRetryRequest, the server's Finished and a KeyUpdate (TLS 1.3), and at the server's
  ChangeCipherSpec (TLS 1.2), else `unexpected_message`.
- **Transcript**: the handshake messages' bytes in order; `transcript_hash()` hashes the whole of it with the suite's
  hash. After a HelloRetryRequest it is replaced by `message_hash` (type 254, length = hash size, Hash(ClientHello1))
  followed by the HelloRetryRequest (RFC 8446 §4.4.1). TLS 1.2's `session_hash` is the same function after the
  ClientKeyExchange.

### 5.4 TLS 1.3 client (RFC 8446 A.1)

States as A.1 names them; each step names its state in its `unexpected_message` text ("received unexpected
handshake message of type X when waiting for Y", tls12.md §5.4's text).

1. **START**: send the ClientHello.
2. **WAIT_SH**: read the ServerHello. Version (tls12.md §5.2): `supported_versions` present must hold `0x0304`, which
   must have been offered, else `illegal_parameter`; absent with `legacy_version` `0x0303` goes to TLS 1.2 (§5.5) when
   offered, after the downgrade check: when TLS 1.3 was offered, a random ending in `DOWNGRD` + `0x01` or `0x00` is
   `illegal_parameter` with tls.md §4's text (RFC 8446 §4.1.3); older versions are `protocol_version` with its text.
   TLS 1.3 checks: `legacy_version` `0x0303`, session id echo equal to the hello's, compression 0, the suite offered
   and a TLS 1.3 suite, all `illegal_parameter`; extensions by §5.4.1; `key_share` required (`missing_extension`), in
   the group of the share sent (X25519 32 bytes, P-256 65 bytes starting with 4), else `illegal_parameter`; X25519's
   all-zero output and a P-256 point `p256_ecdh_shared` refuses are `illegal_parameter` (RFC 8446 §7.4). The random
   `CF 21 AD 74 E5 9A 61 11 BE 1D 8C 02 1E 65 B8 91 C2 A2 11 16 7A BB 8C 5E 07 9E 09 E2 C8 A8 33 9C` makes it a
   HelloRetryRequest (step 3). Then the handshake keys (§5.2), read side switched; write side switched after the
   client's CCS (step 8).
3. **HelloRetryRequest** (RFC 8446 §4.1.4): one only; a second one is `unexpected_message`. Allowed extensions:
   `supported_versions` (`0x0304`), `key_share` (2-byte selected group), `cookie` (non-empty). The group must be offered
   in `supported_groups` and differ from the share sent, else `illegal_parameter`, with tls.md §4's text ("the server
   requires key exchange group <name>; std.net offers x25519 and secp256r1") when std.net does not offer it; neither a
   new group nor a cookie is "no change", `illegal_parameter`. The suite must be offered; the next ServerHello must
   carry the same suite and version, else `illegal_parameter`. The second ClientHello equals the first except the
   new share (when the group changed), the `cookie` (echoed) and the record version; same random and session id. A
   dummy CCS precedes it when the session id is non-empty (step 8).
4. **WAIT_EE**: EncryptedExtensions; extensions by §5.4.1.
5. **WAIT_CERT_CR**: CertificateRequest (optional): empty context, else `illegal_parameter`; `signature_algorithms`
   required (`missing_extension`); unknown extensions ignored (RFC 8446 §4.3.2); remembered for step 8. Or the
   Certificate.
6. **WAIT_CERT**: Certificate: empty context, else `illegal_parameter`; an empty list is `decode_error` (§4.4.2.4);
   entry extensions by §5.4.1; the list goes to `verify_server_certificates(certs, host, now, store)` (`BadCertificate`
   with its text and the `bad_certificate` alert; `unsupported_certificate` for a key type TLS 1.3 cannot use).
7. **WAIT_CV**: CertificateVerify: the scheme must be offered in `signature_algorithms` and fit the key (ECDSA binds
   the curve: `0x0403` P-256, `0x0503` P-384, `0x0603` P-521; RSA keys take `0x0804`-`0x0806` only; PKCS#1 v1.5 refused,
   tls.md §2), else `illegal_parameter`; signed content = 64 spaces, `"TLS 1.3, server CertificateVerify"`, `0x00`,
   Hash(ClientHello .. Certificate); verified with `ecdsa_verify_asn1` or `rsa_verify_pss`; a failure is
   `BadCertificate("the server's handshake signature does not verify")` with `decrypt_error`.
8. **WAIT_FINISHED**: Finished: `HMAC(finished_key(s hs traffic), Hash(ClientHello .. CertificateVerify))` compared
   with `constant_time_equal`, else `decrypt_error`. Application secrets from Hash(ClientHello .. server Finished),
   the read side switched to `s ap traffic`. The client flight is sealed into one send: the dummy CCS when the session
   id is non-empty and none was sent before a second ClientHello (D.4), an empty Certificate when step 5 asked,
   Finished under `c hs traffic`; then the write side moves to `c ap traffic`. Handshake secrets, the ECDHE scalars
   and shared secret are zeroed (§5.11).
9. **CONNECTED** (post-handshake, read side): NewSessionTicket is parsed for its lengths and dropped; KeyUpdate
   (§4.6.3): a request byte other than 0 and 1 is `illegal_parameter`, the read secret moves to the next generation
   and, when asked, the client seals a KeyUpdate(0) at once and moves its write secret; every other handshake message
   is `unexpected_message` ("unexpected TLS message X after Finished").

#### 5.4.1 Extensions in server messages (RFC 8446 §4.2, §4.4.2)

One function checks a server extension block against the message and the offer: a type the client did not send is
`unsupported_extension` (except `cookie` in a HelloRetryRequest); a sent type that RFC 8446 §4.2's table does not
allow in this message is `illegal_parameter`; a type seen twice is `illegal_parameter`. Allowed and used: ServerHello
`supported_versions`, `key_share`; HelloRetryRequest those and `cookie`; EncryptedExtensions `server_name` (empty, else
`decode_error`) and `supported_groups` (parsed, ignored, §4.2.7); certificate entries nothing the client sends today.
Types the offer contains but this client does not know (an injected hello's) are skipped where the message may carry
them. This is stricter than tls.md §2's "Go's checks" for EncryptedExtensions and certificate entries (§5.12).

### 5.5 TLS 1.2 client (tls12.md §5.4)

After a TLS 1.2 ServerHello: tls12.md §5.4 steps 1-8 are the specification, unchanged: ServerHello checks (offered
TLS 1.2 suite, compression 0, `extended_master_secret` required and empty, `renegotiation_info` one zero byte,
`ec_point_formats` including uncompressed, no echo of the client's session id, `server_name` empty if present; any
other type the client sent is `illegal_parameter`, any it did not send `unsupported_extension`), Certificate (3-byte
list, key type matching the suite, else `unsupported_certificate`), ServerKeyExchange (named curve among the offered,
point length, scheme offered and fitting the key, signed `client_random || server_random || params`),
CertificateRequest (optional), ServerHelloDone (empty), then the client flight sealed into one send: [empty
Certificate], ClientKeyExchange, CCS, Finished under the new write keys. Then the server's CCS (exactly `0x01`, else
`decode_error`; at a record boundary with an empty reassembly buffer; before it nothing but handshake records and
alerts), the read side switched, the server's Finished compared in constant time. A NewSessionTicket is
`unexpected_message`. Premaster, master secret and scalars are zeroed once the key block exists.

Messages out of this order are `unexpected_message`: a ServerKeyExchange skipped, a CCS before ServerHelloDone or
before the client's Finished (CCS injection), a Finished in plaintext, application data before the server's Finished
(tls12.md §6).

### 5.6 Records (`std.tls_record`)

**State per direction**: cipher (AES-128-GCM, AES-256-GCM, ChaCha20-Poly1305 or none), key, IV, sequence number, and
for TLS 1.3 the traffic secret (for KeyUpdate). Scratch: a 12-byte nonce and a 13-byte AAD, reused for every record.
The nonce is the IV XOR the big-endian sequence number in its last 8 bytes (TLS 1.3, RFC 7905); for TLS 1.2 GCM it is
the 4-byte IV followed by the 8-byte explicit nonce, which the client writes as its sequence number (RFC 5288 §3) and
reads from the record. AAD: the 5-byte record header (TLS 1.3, RFC 8446 §5.2); sequence number, type, `0x0303` and
plaintext length (TLS 1.2). The sequence number is an `Int` checked before it is used: reaching 2^63 - 1 fails the
connection (RFC 8446 §5.3 forbids wrapping; Zontan's checked arithmetic must never see the overflow).

**Receive buffer**: `rx` with `start` and `end`, capacity 32 KiB (tls.md's read chunk) plus one largest record
(5 + 2^14 + 2048 = 18,437 bytes). `next_record` needs 5 bytes, then the header's length; when the free tail cannot hold
the rest, the partial record moves to the front; reads go into the tail. The buffer is dropped when `start == end` at
the end of a hook call, so a quiet connection holds none.

**Reading a record** (both versions):

1. Header: type 20-23, else `unexpected_message`. The first record's version is ignored below `0x1000` (RFC 8446
   §5.1; tls.md §9 keeps those two bytes out of the mutations); a first record whose type or length is not TLS's
   quotes up to 32 bytes to its first line end: `the server did not answer with TLS (it sent "...")`. Every later
   record carries `0x0303`, else `protocol_version`.
2. Length: plaintext records at most 2^14, TLS 1.3 protected at most 2^14 + 256, TLS 1.2 protected at most 2^14 +
   2048, else `record_overflow` and tls.md §4's "TLS record of N bytes is over the limit"; TLS 1.2 GCM at least 8 + 16
   bytes, ChaCha20 and TLS 1.3 at least 16 (+1), else `bad_record_mac`.
3. Open in place from `rx` (`aes_gcm_open_range`, `chacha20_poly1305_open_range` with offsets): a failure is
   `bad_record_mac` and "TLS record failed authentication". TLS 1.3: the outer type of a protected record is 23; the
   inner type is found by scanning back over zeros, none found is `unexpected_message`; inner plaintext over 2^14 is
   `record_overflow`.
4. Dispatch: handshake to the reassembly buffer; alert (§5.7); CCS (TLS 1.3: exactly one byte `0x01`, unprotected,
   between the first ClientHello and the server's Finished, dropped; anything else `unexpected_message`, RFC 8446 §5;
   TLS 1.2: §5.5); application data: before the handshake ends `unexpected_message`, after it returned to the caller,
   one record per `hook_read`. Records after the one returned stay in `rx` until the next call, so an alert read
   ahead surfaces on the next `read` (tls.md §7).
5. Useless records: CCS, zero-length application data, a `user_canceled` warning, a TLS 1.2 warning alert other than
   `close_notify` and a TLS 1.2 HelloRequest (answered with a warning `no_renegotiation`, RFC 5746 §4.2) count; any
   record that carries data resets the count; the 17th in a row is `unexpected_message` ("the server sent more than
   16 TLS records in a row that carry no data").

**Writing** (`hook_write` and the handshake flights): the data is cut into records of at most 2^14 bytes, all sealed
into one send buffer allocated for the call (at most 16 records, about 256 KiB, per buffer; a longer write loops),
then one send loop: `sys_send` until every byte is out, `EINTR` retried, `EAGAIN`/`ETIMEDOUT` the non-sticky
`Timeout("")`, other errors `E` + errno, sticky. Per record: header, [TLS 1.2 GCM: explicit nonce], ciphertext, tag.
TLS 1.2 (both AEADs) and TLS 1.3 ChaCha20 seal straight from the caller's bytes into the send buffer through new
`std.tls_cipher` entries that take a source range and a destination offset (`aes_gcm_seal_into(key, nonce, src, at,
len, aad, dst, dst_at)`, `chacha20_poly1305_seal_into` likewise; thin wrappers over the existing
`aes_gcm_seal_with` and `seal_into`, S9 owns them). TLS 1.3 AES-GCM needs the inner type byte after the payload, so
it copies the payload into place and seals in place (`aes_gcm_seal_in_place`) as today, unless step 4 of the lever
order below shows the copy matters there.

**Upload lever order** (each measured on both hosts before the next; results in §8):

1. Count system calls per 64 KiB `write_bytes` for both clients (black box: `strace -c -f` on the bench binaries in
   the container; on macOS from the code and a time profile, since `dtruss` needs SIP off).
2. One send per write (the batch above) if the count shows more than one.
3. Seal from the source for TLS 1.2, no copy; no allocation per record (scratch nonce and AAD).
4. Only if TLS 1.3 upload still misses: a seal entry whose source is the payload range plus one trailing byte (the
   kernel's tail block already assembles the last partial block; adding the type byte there is compiler work in
   `compiler/gcm_kernels.zt` and its `--no-opt` reference).

The hypothesis to test, not a fact: Go's TLS 1.2 upload beats its TLS 1.3 upload through per-record work, not the
cipher, so levers 2-3 should bring Zontan's TLS 1.2 upload to Go's.

**AES-GCM key usage** (RFC 8446 §5.5): when the client's TLS 1.3 write sequence reaches 2^24 under AES-GCM, it sends
KeyUpdate(update_not_requested) and moves its write secret (§5.12). Tests lower the threshold through the test wire.

### 5.7 Alerts

Received (RFC 8446 §6, RFC 5246 §7.2): exactly two bytes per alert record, else `decode_error`. `close_notify` ends
the stream: `hook_read` returns empty, `hook_failure` returns `""`, and so do later calls (tls.md §1); during the
handshake it is `Closed("connection closed during the TLS handshake")`, as a socket end is. `user_canceled` is useless
(§5.6). Every other alert is fatal in TLS 1.3 whatever its level; in TLS 1.2 fatal-level alerts are, warnings are
useless. Fatal: `BadResponse("the server sent TLS alert <name>")` with RFC 8446 §6's names (a number when unknown),
and for `protocol_version` before a version is agreed the text of tls.md §4 ("...: it speaks neither TLS 1.2 nor TLS
1.3, the versions std.net offers"). An alert read after the client's Finished (`certificate_required` when the
server wanted a certificate) surfaces on the first `read` (tls.md §7, golden "client-auth after Finished").

Sent: on its own errors the client sends one fatal alert (protected when the write side has keys), best effort and
never waited on, then marks the session failed: `decode_error`, `illegal_parameter`, `unexpected_message`,
`unsupported_extension`, `missing_extension`, `bad_record_mac`, `record_overflow`, `decrypt_error`,
`bad_certificate`, `unsupported_certificate`, `handshake_failure`, `protocol_version`. `hook_close` sends a
`close_notify` warning once, when the session is healthy and the write side not closed, under the runtime's 5 s send
timeout (replacing T5's ported `closeNotify`, RFC 8446 §6.1).

### 5.8 The session and the hooks

`Session` (one per connection, kept by `keep_object` in the runtime's state list): the wire (§5.9), both record
states, `rx`, the host (SNI and name check), the failure (sticky, §5.10), the useless count, flags (handshake done,
peer closed, close sent), and for TLS 1.3 the traffic secrets. During the handshake only: the hello, the reassembly
buffer, the transcript, scalars and secrets, the CertificateRequest flag. Idle size: under 1 KB beside the runtime's
connection, so 100 open connections stay near today's +1.1 MB.

- `hook_handshake(fd, host, store, state)`: makes the socket wire with a deadline 30 s from now on `monotonic_nanos`
  (tls.md §7; replaces T5's ported deadline), draws the hello's randomness, takes `now` from `now_nanos` for the
  certificates, runs `std.tls_client`'s handshake and stores the session; on failure returns the code with nothing
  kept.
- `hook_read`: application data of the next record (§5.6); on failure empty with the failure set. `hook_failure`,
  `hook_write`: as §1. `hook_close`: `close_notify` (§5.7), traffic keys, IVs and secrets zeroed in place (tls.md §5,
  port limits §3), session released by `take_object`.
- `hook_parse_roots`, `hook_embedded_roots`: forward to `std.tls_cert` and `std.tls_roots` as today.
- `handshake(session, hello, trust) -> Result[Unit, Failure]`: the core every path runs, public for E0204's import
  and the tests.

The hook entries keep today's effect sets, so `compiler/ir.zt`'s binding does not change.

### 5.9 Wires

`Wire = Socket { fd, deadline } | Script { input: Bytes, at: Int, output: Bytes builder }`: two functions,
`wire_read(wire, buffer, at, max)` and `wire_send(wire, buffer, at, len)`, are the only places that match on it.

- Socket read (replacing T5's ported `readFromUntil`): during the handshake, `sys_poll` with the milliseconds left
  before the deadline, then `sys_read`; a poll that times out is `Timeout("TLS handshake took more than 30 s")`;
  after the handshake no deadline (the runtime's socket timeouts give `EAGAIN`, non-sticky `Timeout("")`). End of
  file: `Closed("connection closed during the TLS handshake")` during the handshake, `ECONNRESET` "connection reset
  during the TLS handshake"; after it, an end of file is the end of the stream, as `close_notify` is (tls.md §1, §9:
  the one truncation success the mutation test allows). Sends have no deadline (tls.md §7).
- Script: `wire_read` copies from `input`; `wire_send` appends to `output`; its end of input behaves as a socket end.
- The BoGo shim's dial (replacing T5's ported `dial`): `sys_socket` and `sys_connect` to `127.0.0.1` or `::1` and the
  runner's port, the address built as the runtime's `sockaddr_text` builds it (`lib/runtime.zt:3924`, own code; the
  shim copies the layout if the function is not reachable from std).

**Trust**: `Store(Bytes)` (production and BoGo: `verify_server_certificates`) or `LeafOnly(min_rsa_bits)` (tests: the
leaf parsed with `parse_certificate`, its key used, no chain or name check, RSA keys of at least the given size;
RFC 8448's server key is 1,024 bits). Only tests construct `LeafOnly`; a golden check (§7 item 10) greps that no
non-test code of the TLS modules names it.

### 5.10 Failures

`Failure` is a tag (C, R, X, T, E) and a text, the runtime's code. `fail(session, alert, tag, text)` is the one error
path: it records the first failure, sends the alert (§5.7) and returns the status the caller propagates. Sticky: every
later hook returns the same code, except `Timeout("")` from a socket timeout after the handshake, which is not
recorded (tls.md §7). Texts kept verbatim: tls.md §4's TLS rows, tls12.md §5.4 and §5.7, and the goldens
(`tests/tls/expected/{connect,https,starttls,tls12,cert_file,https_policy}.stdout`: protocol_version, plaintext
answer, `certificate_required` after Finished, the certificate texts of `std.tls_cert`). Texts for failures no test or
document fixes are new and listed in tls.md §4 at the switch.

### 5.11 Secrets, constant time, zeroing (tls.md §5)

- `std.tls_keys` and the nonce construction: no `if`, `match`, `&&`, `==`, `%`, `/`, indexing or checked arithmetic on
  secret bytes; hashes and HMAC are std.crypto's data-independent code. `tests/tls/constant_time.zt` gains a `keys`
  group over `std.tls_keys`' functions (and the nonce function), with its golden.
- The X25519 all-zero check ORs the 32 bytes and tests the result once (the outcome is public). Finished and TLS 1.2
  `verify_data` use `constant_time_equal`. The inner-type scan reveals the server's padding length, which is public to
  the client (RFC 8446 §5.4).
- Zeroed in place: scalars, the shared secret, handshake secrets and keys, the TLS 1.3 master secret, TLS 1.2
  premaster, master and key block once the record states exist; traffic keys, IVs and secrets at close and when a
  KeyUpdate replaces them. Copies inside HMAC and HKDF are not erased (port limits §3).

### 5.12 Behaviour changes (to approve with this note)

1. Server extensions follow RFC 8446 §4.2 and §4.4.2 strictly (§5.4.1): an unsolicited extension in
   EncryptedExtensions or a certificate entry fails, where tls.md §2 skips it. BoringSSL's runner expects the strict
   behaviour; the live survey must stay 56 of 56.
2. A ChangeCipherSpec after the server's Finished, or protected, is `unexpected_message` (RFC 8446 §5), where tls.md §2
   skips it wherever it arrives.
3. The dummy ChangeCipherSpec is sent only in compatibility mode (a non-empty session id, always the case for the
   production hello), once, before the second ClientHello after a HelloRetryRequest or else before the client's
   Finished (RFC 8446 D.4). RFC 8448 §3's client, which has no session id, then matches byte for byte with no record
   left out.
4. The client starts a KeyUpdate before AES-GCM's usage limit (RFC 8446 §5.5), where Go never does.
5. The second ClientHello's record version is `0x0303`; both downgrade sentinels are refused when TLS 1.3 was offered.
6. New texts where tls.md §4 has none (§5.10).

### 5.13 HKDF and S6

S9 owns HKDF from now on (`std.tls_keys`). S6 merges first and keeps `tls_crypto`'s public signatures, `hkdf_extract`
and `hkdf_expand` included, whatever module its RSA moves to. S9's switch deletes `hkdf_extract` and `hkdf_expand` from
wherever S6 left them, and `lib/std/tls_crypto.zt` with its `THIRD_PARTY.md`, `tools/third_party_files.txt` and
`tools/upstream_sources.txt` rows if nothing else is left in it (then the `_ =>` group of `constant_time.zt` goes too).
Neither stage edits the other's file before its own switch.

## 6. Edge cases and bug classes

- **State machine attacks** (SMACK class): skipped messages (EncryptedExtensions, Certificate, CertificateVerify,
  ServerKeyExchange, the server's CCS), messages twice, a Finished before CertificateVerify, application data before
  Finished, a NewSessionTicket in TLS 1.2, a second HelloRetryRequest, a HelloRetryRequest after the first
  ServerHello. Each is `unexpected_message` because each step expects one type (§5.4, §5.5).
- **CCS injection** (CVE-2014-0224 class): a TLS 1.2 CCS before ServerHelloDone or before the client's Finished; a TLS
  1.3 CCS with another value, protected, or after the server's Finished.
- **Version downgrade**: both sentinels; `supported_versions` naming TLS 1.2 or a version not offered; a TLS 1.3 answer
  to a hello without TLS 1.3; a TLS 1.2 answer to a hello without TLS 1.2 (the BoGo shim's ranges).
- **Triple handshake, renegotiation** (RFC 7627, RFC 5746): EMS required; HelloRequest refused with a warning and
  counted; `renegotiation_info` non-empty is `handshake_failure`.
- **Weak key exchange or ciphers** (FREAK, Logjam, Raccoon, ROBOT, Lucky13, Sweet32): none is offered (no export, DHE,
  RSA key exchange, CBC, 3DES), so a server choosing one fails the offer check.
- **Invalid curve and small subgroup**: P-256 points checked on the curve by `p256_ecdh_shared`; X25519 all-zero
  output refused.
- **Record layer**: lengths at each limit and one over, a record split at every byte by the wire, a header split from
  its body, zero-length records of each type, an alert record of 1 or 3 bytes, a handshake message spanning a key
  change, interleaved records inside a partial handshake message, padding of all zeros, the explicit-nonce minimum,
  the TLS 1.2 sequence reset at CCS, sequence numbers near the limit (through the test wire).
- **Length fields**: a message length past its record or past the limits, a vector length past its message, trailing
  bytes after a message or an extension, an extension block with a length of 1 (tls.md §9's mutations).
- **Denial of service**: useless-record floods (the 16 limit), a 16 MB handshake message (the 64 KiB and 256 KiB
  limits), slow servers (the 30 s deadline), KeyUpdate and NewSessionTicket floods (no amplification: one KeyUpdate
  answered per request, nothing kept from tickets).
- **Truncation**: an end of file after the server's Finished ends the stream like `close_notify` (tls.md §1 and §9),
  so callers that care check lengths (HTTP's Content-Length does).
- **Secrets**: keys used after close (zeroed, the session released), a KeyUpdate that leaves the old key in memory
  (zeroed in place), nonce reuse (sequence numbers per key, reset only with a new key).

## 7. Test plan and expected cost

**Tests** (each runs in every verify through `bin/zontan test <module>` with `ZONTAN_TLS_VECTORS` and
`ZONTAN_TLS_CERTS`; the 42 tests of the port are re-created from tls.md §9's list, not read):

1. `std.tls_keys`: RFC 5869 appendix A (SHA-256 cases 1-3); every secret, key, IV and finished value of RFC 8448 §3
   and §7; §5's handshake traffic secrets through `message_hash`; the two precomputed constants per hash recomputed;
   the TLS 1.2 PRF through Go's recorded TLS 1.2 flows (test 5).
2. `std.tls_record`: RFC 8448 §3's protected records opened with the derived keys and the client's re-sealed equal to
   the RFC's; TLS 1.2 GCM and ChaCha20 records from the recorded flows; every rule of §5.6 by a hand-built record;
   seal-into equal to seal-in-place for random lengths 0 to 2^14 under each AEAD; the send batch splitting writes of
   0, 1, 2^14, 2^14 + 1 and 2^18 + 3 bytes.
3. RFC 8448 replays through `handshake` with the RFC's hello injected (`parse_client_hello`), its X25519 scalar, its
   server records as the script wire and `LeafOnly(1024)`: §3 and §7 compare the client's whole output byte for byte
   (Finished, application data, alert), `read` returns the server's data, drops its NewSessionTicket and ends at its
   `close_notify`; §5 (HelloRetryRequest for secp256r1) runs through the second hello against the RFC's values as far
   as the RFC's client keys allow.
4. Go's recorded TLS 1.3 flows (`go_client_tls13.txt`): `AES128-SHA256`, `AES256-SHA384`, `CHACHA20-SHA256`, `ECDSA`,
   `X25519-ECDHE`, `KeyUpdate` replayed byte for byte as tls.md §9 drives them; `HelloRetryRequest` and `P256-ECDHE` to
   the point where the P-256 share differs; `Ed25519` stops with "the server's certificate contains an unsupported type
   of public key" and `unsupported_certificate`.
5. Go's recorded TLS 1.2 flows (`go_client_tls12.txt`) as tls12.md §7 item 6 lists them, the refusals included.
6. Scripted server messages for every check of §5.4, §5.4.1, §5.5 and §5.7 (one test per alert row), and the
   behaviour changes of §5.12.
7. Never abort: 20,000 seeded mutations (`mutated`, `mutation_count`) of RFC 8448 §3's server stream and of a TLS 1.2
   flight, each `Err` or the one allowed truncation success whose data is a prefix of the RFC's (tls.md §9).
8. Hello: the builder's bytes for the production parameters and the shim's ranges; `parse_client_hello` round trip;
   SNI absent for IP literals and without trailing dot.
9. Interop (`tests/tls/run.sh`, golden) unchanged: every fixture host, both AEADs, TLS 1.2 hosts, `start_tls`, texts.
10. Golden checks: the constant-time `keys` group; `LeafOnly` named only in tests; the third-party check after the
    switch.
11. BoGo (`tests/tls/bogo.sh`, opt-in, run after sessions 3 and 4): the shim rewritten from tls.md §9's contract as a
    test of `std.tls_client`; 0 unexpected failures, at least 295 passing, `bogo_config.json`'s disabled list the same
    or smaller.
12. Live survey (`tests/tls/live.zt`, opt-in) once before merge: 56 of 56 agent hosts.
13. Mutation adequacy as S4/S5 §8.6: the mutation tool over the new modules, survivors classified.

**Expected cost** (M4 Pro). Handshake: S9's own work per TLS 1.3 handshake is message parsing (about 5 us), about 25
HMACs of the schedule (about 15 us), four transcript hashes over at most 10 KB (about 10 us) and three records sealed
or opened (about 2 us): about 30-40 us of today's 360-420 us client CPU, the rest being X25519, P-256 and signature
work in other modules, so the handshake rows move by at most a few percent. Upload: 65,536 records per GB; the
payload copy removed for TLS 1.2 saves about 0.3 us per record (about 20 ms per GB, 6%) and each send avoided about
1-3 us (16,384 sends per GB at one per 64 KiB write); target 0.30 s per GB on macOS. Download: unchanged work per
record, no concatenation. Code: about 2,600 lines without tests (keys 250, record 650, client 1,600, entry 80, writer
60) and 1,800 of tests; at the port's 87 bytes of text per line at most, about 225 KB, and less with one error path
per function: 150-200 KB against the 254,720 B bar. Build: each module's test build about 0.6-0.75 s.

**Sessions** (large high, fresh each, clean room; handoff `2026-12-01-zontan-s9-impl-1.md`):

1. `std.tls_keys`, the `std.tls_cipher` seal-into entries, `std.tls_wire`'s writer and `std.tls_record` with tests 1
   and 2; the upload probe of §5.6 levers 1-3 on both hosts (a probe program sealing and sending to a local sink, not
   through the hooks, which still bind to the port).
2. `std.tls_client`: hello, reader, transcript, wires, failures, the TLS 1.3 flow and post-handshake, the session
   functions the hooks will call; tests 3, 4, 6 (TLS 1.3 part), 7 (TLS 1.3 stream), 8.
3. TLS 1.2 flow, the BoGo shim and `tests/tls/bogo.sh` pointed at `std.tls_client`; tests 5, 6 (TLS 1.2 part), 7
   (TLS 1.2 flight), 11; mutation adequacy (13).
4. Switch (mid medium, not clean room): `lib/std/tls.zt` replaced by the entry module of §1;
   `tools/embed.zt:72` and the new entries before `tls`, then `bin/zontan run tools/embed.zt` (never a hand merge of
   `compiler/stdlib.zt`); `tools/third_party_files.txt` line 4, `tools/upstream_sources.txt` line 3 (the `ported` row;
   line 8, Go's recorded flows as vectors, stays), `THIRD_PARTY.md` line 13 (Go's TLS part; the Go row and its licence
   text go when S6's part is gone too), `docs/sources.md` §10.3's row, §5.13's HKDF deletion, the constant-time golden
   files under `tests/tls/expected/`; tls.md §2, §4, §7 and §9 updated for §5.12 and the new modules; goldens `tls` and
   constant-time; verify on Ubuntu first, then Docker, `--mac` and the x86-64 golden; BoGo; the live survey.
5. Measurements against every bar of §4 on both hosts (the A/B against main's port, Go, sizes, build), the upload
   levers through the hooks, misses classified (sources §7.2), §8 written, tls.md §8 and goals.md's Missed bars row
   updated.

S6 merges first; S9 rebases before session 4 and takes §5.13's deletion from whatever S6 left.

## 8. Results

Added by the implementation sessions.

### 8.1 Session 1 (records, keys, cipher entries, writer)

**Built**: `std.tls_keys` (8 tests), the `std.tls_cipher` entries `aes_gcm_seal_into`, `chacha20_poly1305_seal_into`
and `chacha20_poly1305_open_range` (seal-into equal to seal-raw for lengths 0 to 2^14 and 24 random ones, offsets 7
and 5, each AEAD; 32 tests), `std.tls_wire`'s writer (6 tests), `std.tls_record` (16 tests) and `set_byte_len` on
`Bytes` in `std.native`.

**`std.tls_record` tests** (test 2 of §7): RFC 8448 §3's server records (ServerHello plaintext, the handshake flight
under the server handshake keys, NewSessionTicket, data and `close_notify` under the server application keys,
sequence 0 to 2) open to the RFC's payloads, and the client's Finished, application data and alert re-seal to the
RFC's bytes; Go's recorded TLS 1.2 flows replayed for the ten X25519 flows with AES-128-GCM, AES-256-GCM-SHA384 or
ChaCha20-Poly1305 (`X25519-ECDHE`, `ECDHE-ECDSA-AES-GCM`, `ECDHE-ECDSA-AES256-GCM-SHA384`,
`ECDHE-ECDSA-CHACHA20-POLY1305`, `ECDHE-RSA-CHACHA20-POLY1305`, `ExportKeyingMaterial`, `RenegotiationRejected`,
`ALPN`, `SCT`, `ClientCert-RSA-RSA`): both Finished messages verify under the EMS master secret, every server record
opens, every client protected record re-seals byte for byte (Go writes the sequence number as the GCM explicit
nonce); the RSA key exchange, CBC, RC4 and P-256 flows are skipped here (session 3). Hand-built records cover every
rule of §5.6, a stream split at every byte under each of the seven configurations, and batches of 0, 1, 2^14, 2^14 + 1
and 2^18 + 3 bytes. All pass with and without `--no-opt` and under `--guard-heap`.

**Verify wiring until the switch**: `tls_keys` and `tls_record` are not embedded yet, so `tests/golden.sh` runs them
as `unembedded <module>` jobs (`zontan test` with `ZONTAN_STD_DIR`), and the constant-time `keys` group (§5.11) reads
`zontan ir std.tls_keys --branches` the same way: every function `ok`; a planted branch on a secret byte in `prf` is
reported. Session 4 drops `ZONTAN_STD_DIR` from both when it embeds the modules.

**Deviations from §5.6**:

- TLS 1.3 seals copy the payload for both AEADs, not only AES-GCM: the inner type byte must follow the payload, and
  no seal entry takes a trailing byte (lever 4 below would add one). TLS 1.2 seals from the caller's bytes.
- The record traffic secret for KeyUpdate is not in `Protection` (cipher, version, key, IV, sequence and the nonce
  and AAD scratch); the client session holds it.
- Names: `Protection`, `Receiver`, `Step` (`Got`, `Short`, `Broken`), `Fault`, `Heard`.
- The receive buffer is 51,205 bytes (32 KiB read chunk plus one largest record) allocated on the first read and
  dropped by `release_when_drained`; a TLS 1.3 inner plaintext is trimmed in place (`set_byte_len`) when both
  lengths are over 7 bytes, so download keeps one allocation per record.

### 8.2 Upload probe (§5.6 levers 1-3, session 1d, 2026-12-01)

Probe: the gated test "bench: sealed_batch plus one send per 64 KiB write" in `lib/std/tls_record.zt`
(`ZONTAN_TLS_BENCH_PORT=<port>`, `ZONTAN_STD_DIR=$PWD/lib/std bin/zontan test std.tls_record`; not on wasm). It seals
16,384 writes of 64 KiB (1 GiB of payload, 1.075 GB on the wire) with `sealed_batch` and writes each batch whole to a
local sink that reads and discards (macOS: Go sink; container: Python sink, 4.7 GB/s alone). The batch goes out
through `archive_write` (a `write(2)` loop on the fd), because `to_str(bytes)` on a 64 KiB batch costs 440 us
and `sys_send` takes a `Str`; the client's send loop needs a zero-copy `Bytes` send (session 4 decides: a `sys_send`
over `Bytes`, or `std.native` taking `Bytes`). Best of 3, same session, other jobs running (load 8-9 on macOS).

| 1 GiB in 64 KiB writes | macOS (s) | container arm64 (s) | sealing per write |
|---|---|---|---|
| TLS 1.2 AES-128-GCM | 0.226 | 0.251 | 7.0-7.8 us |
| TLS 1.3 AES-128-GCM | 0.255 | 0.263 | 8.9-9.2 us |
| TLS 1.2 ChaCha20-Poly1305 | 1.53 | 1.55 | 85-88 us |
| TLS 1.3 ChaCha20-Poly1305 | 1.56 | 1.60 | 87-89 us |

Today's path (`bench/perf/https upload`, the fixture as server, Go in the same run; macOS wall / CPU, container wall):

| | macOS TLS 1.3 | macOS TLS 1.2 | container TLS 1.3 | container TLS 1.2 |
|---|---|---|---|---|
| Zontan today | 0.374 / 0.371 | 0.377 / 0.373 | 0.33-0.35 (user 0.15, sys 0.17-0.20) | 0.31-0.35 |
| Go | 0.382 / 0.380 | 0.378 / 0.376 | 0.35-0.36 (earlier table, §8 step 8b) | same |

**Lever 1** (system calls, `strace -c -f` in the container): 65,540 `sendto` per GB for TLS 1.3 and TLS 1.2 alike, one
per 16 KiB record (four per 64 KiB write), and nothing else frequent; `sendto` is 99.7% of the traced syscall time
and sys time is half of the wall time. **Lever 2** (one send per write) removes three of four sends: the probe's
1 GiB takes 0.23-0.26 s against today's 0.31-0.37 s, which meets the 0.30 s target for AES-GCM on both hosts. The
probe itself did three `write`s per batch in the container (24,578 for 8,192 batches, `archive_write`'s chunking), so
the real client with one `send` per batch has headroom beyond the probe. **Lever 3** (seal from the source, no copy,
no allocation per record): TLS 1.2 AES-GCM seals in 7.0-7.8 us per 64 KiB (9 GB/s), TLS 1.3 in 8.9-9.2 us, so the
copy that TLS 1.3 keeps costs about 1.9 us per write (0.03 s per GB): lever 4 is not needed for AES-GCM.

**Hypothesis of §5.6 refuted in its premise**: there is no TLS 1.2 upload gap to Go today (Zontan 0.377 s against Go
0.378 s on macOS; TLS 1.3 0.374 against 0.382). The gain is in the syscalls, not in per-record work, and it applies to
both versions. **Open**: ChaCha20-Poly1305 seals at 0.74 GB/s (85-88 us per 64 KiB, 1.5-1.6 s per GB, 6x AES-GCM),
the known ChaCha codegen gap of [port limits](../port-limits.md) §1; it is neither this stage's nor lever 4's, and the
S9 upload rows are AES-128-GCM (the fixture's cipher).

### 8.3 Session 2 (`std.tls_client`, in progress)

**Leaked, recorded** (session 2a, 2026-12-01): a grep with `-h` and `grep -v 'tls.zt'` (which cannot filter without
file names) printed about six code lines of the port's ServerHello parser (field reads in RFC order; names
`read_uint8_length_prefixed_bytes`, `m.vers`, `m.cipher_suite`, `m.compression_method`, `m.secure_renegotiation`,
`read_alpn_protocol`, `read_sct_list`, `m.supported_version`, `MAX_SESSION_ID_SIZE`,
`m.supported_versions.contains(VERSION_TLS12)`, `ECDSA_WITH_P256_AND_SHA256`), and three lines of tls.md §7's closed
range (771, 789, 792: the texts "the server's TLS <message> message is malformed" and "received unexpected handshake
message of type encrypted_extensions when waiting for", the Go name `unexpectedMessageError`). Names and RFC-ordered
reads only; the new code uses none of these names. Later greps pass `--include='*.zt' --exclude=tls.zt
--exclude=tls_crypto.zt` and never `-h` with `-v`.

**Leaked, recorded** (session 2c, 2026-12-01): a `grep -rn '\.\.[a-z]* }'` over `lib/std` without the excludes
printed three lines of the port's signature-scheme code (`EcdsaPublicKey { .. } => [ECDSA_WITH_P256_AND_SHA256,
ECDSA_WITH_P384_AND_SHA384, ECDSA_WITH_P521_AND_SHA512]`, `EcdsaPublicKey { curve, .. } => match curve {`,
`RsaPublicKey { modulus, .. } => {`). The client's scheme code (`scheme_fits`, `checked_signature`) was written in
session 2b, before this; nothing was changed after it.

**Written** (sessions 2a-2c, branch `s9`): `lib/std/tls_client.zt`, the TLS 1.3 client of §5.3, §5.4, §5.7, §5.9 and
§5.10 with the post-handshake read, write and close; `tls12_handshake` is a stub (`internal_error`, "the TLS 1.2
client is not written yet") that session 3 replaces. 23 tests, 1.4 s with `ZONTAN_TLS_VECTORS` (20,000 mutations),
0.7 s without (500); `tests/golden.sh` runs them as the `unembedded tls_client` job.

| Test (§7) | What runs |
|---|---|
| 3 | RFC 8448 §3 and §7 replayed byte for byte (Finished, data, CCS in §7, alert); §5 up to the second hello (cookie, P-256 share, offer equal), then from the RFC's second hello on, the client's Finished and alert byte for byte |
| 4 | Go's AES128-SHA256, AES256-SHA384, CHACHA20-SHA256, ECDSA, X25519-ECDHE and KeyUpdate flows byte for byte; HelloRetryRequest's second hello equal to Go's but for the P-256 share; P256-ECDHE refused where the share differs; Ed25519 `C` + the unsupported-key text |
| 6 | 75 scripted rows: every ServerHello, HelloRetryRequest, EncryptedExtensions, CertificateRequest, Certificate, CertificateVerify and Finished check of §5.4 and §5.4.1, the record rules of §5.7 during and after the handshake, KeyUpdate both ways and AES-GCM's limit, each checking the failure text and the alert the client sent (opened with the RFC's client keys) |
| 7 | 20,000 mutations of §3's whole server stream, read chunk sizes 1-700: 19,861 refused, 139 clean ends with a prefix of the RFC's data, no abort |
| 8 | production hello bytes pinned; TLS 1.3-only and TLS 1.2-only offers; ChaCha-first order; round trip; no SNI for IPv4/IPv6 literals; trailing dot dropped |

**Deviations from §5** (kept; session 4 states them in tls.md §2 with §5.12):

1. Both scalars are always drawn (`production_scalars`, 128 bytes of randomness per connection), not the P-256 one only
   after a HelloRetryRequest: one `getrandom` either way, and `usable_randomness` lets the caller refuse a P-256 scalar out of range
   before the hello is built.
2. The write side switches to `c hs traffic` at the ServerHello (§5.4 step 2 says after the client's CCS), so every
   alert the client sends after the ServerHello is protected as RFC 8446 §5 asks; the dummy CCS stays raw bytes.
3. CertificateRequest and NewSessionTicket extensions are parsed for their framing, not checked against the offer
   (RFC 8446 §4.3.2 and §4.6.1 say to ignore unknown ones).
4. RFC 8448 §5's second ClientHello places `cookie` before `psk_key_exchange_modes` and adds a `padding` extension;
   this client keeps the first hello's order, puts `cookie` before `key_share` and never pads (RFC 8446 §4.1.2 allows
   both), so §5 is replayed in two parts.
5. A protected ChangeCipherSpec is refused by `std.tls_record` ("the server sent a protected TLS record of inner type
   20", `unexpected_message`) before the client sees it; a plaintext one after Finished is the client's
   `unexpected_message`.

### 8.4 Session 3 (`std.tls_client` TLS 1.2, BoGo, mutation adequacy)

**Written** (sessions 3a-3c, 2026-12-01, branch `s9`): `tls12_handshake` and `tls12_finished` replace the stub
(§5.5 steps in order; the client flight is one send with each message in its own record, as Go's recorded flows);
`next_message` switches the read side only on an awaited ChangeCipherSpec (`ccs_awaited`, `next_read`); a
HelloRequest after Finished is answered with a warning `no_renegotiation`; `needs_key_update` is TLS 1.3 only.
Shared with TLS 1.3: `group_secret`, `supported_key`, `scheme_hash`, `signature_verifies`. 32 tests, 2.1 s with
`ZONTAN_TLS_VECTORS` (2 x 20,000 mutations), 0.85 s without.

| Test (§7) | What runs |
|---|---|
| 5 | Go's TLS 1.2 X25519-ECDHE, ECDHE-ECDSA-AES-GCM, ECDHE-ECDSA-AES256-GCM-SHA384, ECDHE-ECDSA- and ECDHE-RSA-CHACHA20-POLY1305 and ExportKeyingMaterial flows byte for byte; RenegotiationRejected byte for byte (the HelloRequest answered, then `close_notify`); ECDHE-RSA-AES, ECDHE-ECDSA-AES, AES128-GCM-SHA256 and RSA-RC4 refused at the suite (`illegal_parameter`), ALPN and SCT at the extension (`unsupported_extension`); ClientCert-RSA-RSA sends the empty Certificate record and P256-ECDHE a different share, both then fail |
| 6 (TLS 1.2) | 60 scripted assertions over Go's X25519-ECDHE flow: every ServerHello check of §5.5, the certificate key against the suite, ServerKeyExchange (curve type, group, group not offered, scheme, signature, framing), CertificateRequest framing and the empty Certificate answer, ServerHelloDone, CCS injection after the ServerHello and before ServerHelloDone, a skipped ServerKeyExchange or Certificate, a plaintext Finished, a NewSessionTicket or data before Finished, a malformed CCS, a second CCS, a bad or long Finished; after Finished: HelloRequest answered and counted (16 pass, the 17th fails), warning alerts harmless, NewSessionTicket, KeyUpdate and CCS refused, no AES-GCM key limit; each with the alert the client sent (opened with the flow's client keys) |
| 7 (TLS 1.2) | 20,000 mutations of Go's X25519-ECDHE server stream plus a HelloRequest, data and `close_notify`, read chunk sizes 1-700: 19,409 refused, 591 clean ends with a prefix of the data, no abort |

`alert_sent` in the tests now opens the output's last record instead of assuming 7 or 24 bytes.

**Deviations from §5** (session 4 states them in tls.md §2 with §5.12):

6. A HelloRequest during the handshake is `unexpected_message` (RFC 5246 §7.4.1.1 lets a client ignore it); revisit
   only if BoGo needs it.
7. A TLS 1.2 ServerHello carrying an extension the client sent but TLS 1.2 does not allow there (`key_share`,
   `supported_groups`, `signature_algorithms`, ...) is `illegal_parameter`, as §5.5 says; tls12.md §5.4 says
   `unsupported_extension`. Extensions the client did not send stay `unsupported_extension`. Amended in session 3d:
   `supported_groups` in a TLS 1.2 ServerHello is ignored (BoGo `SupportedCurves-ServerHello-TLS12` expects the
   handshake to succeed).
8. The server's handshake data must end at the ServerHelloDone's record boundary (`aligned`), as at the TLS 1.3
   ServerHello.

**Test 11, BoGo** (sessions 3d-3e, 2026-12-01/02). The shim is the test "BoGo shim: ..." of `std.tls_client`
(`bogo_run` to `bogo_shim`, after the production code), written from the runner's command lines only: one runner
pass with a logging shim recorded 6,902 calls, 3,857 of them client calls, about 170 distinct flags; every client call
carries `-port -shim-id -ipv6 -trust-cert`. The shim reads `-ipv6 -shim-writes-first -no-tls13 -no-tls12 -no-tls11
-no-tls1 -async` and `-port -shim-id -trust-cert -host-name -min-version -max-version -curves -expect-curve-id
-resume-count` (0 only); any other flag exits 89 (unimplemented). `-async` is accepted as is: std.net's wires block,
and the tests it unlocks check protocol behaviour, not the I/O mode. `-expect-extended-master-secret` stays
unimplemented: its TLS 1.0 and 1.1 tests expect a handshake std.net does not offer.

| Run | Result |
|---|---|
| `tests/tls/bogo.sh`, runner `f51d8b099832`, 6 workers, M4 Pro | 303 PASS, 5,997 SKIP, 0 unexpected failures of 6,473; 25 s |
| `bogo_config.json` disabled list | 172 entries, as before: `SendWarningAlerts-TooMany` became the pattern `SendWarningAlerts-TooMany*` for its `-Async` twin (same reason) |

One run on 2026-12-01 hung (six shims blocked, the runner waiting for them to exit); nine later runs, two beside 12
busy processes, did not. The shim now bounds its drain after a failure to 5 s and gives the echo phase a fresh 30 s
deadline, so a stuck connection ends as a failure named by the runner; `bogo_shim.sh` prints the flags of a failed
call.

**Behaviour changes from BoGo** (each pinned by a test):

9. TLS 1.3 compatibility mode (non-empty hello session id): a protected alert sent before the client's
   change_cipher_spec is preceded by one (`ccs_before_alert`); the runner refuses the alert otherwise.
10. A duplicated extension is `decode_error` before any offer check (TLS 1.3 ServerHello and EncryptedExtensions,
    TLS 1.2 ServerHello); it was `illegal_parameter` where the offer check ran first.
11. Warning alerts before the ServerHello are harmless (BoGo `SendSNIWarningAlert`), as after it.
12. A Finished of the wrong length is `decrypt_error` "the server's Finished does not verify" (RFC 8446 §4.4.4), not
    `decode_error`, in TLS 1.2 and 1.3.
13. `std.tls_record`: the TLSInnerPlaintext (content, type and padding) over 2^14 + 1 bytes is `record_overflow`
    (RFC 8446 §5.4); the old check counted the content only.
14. An unprotected record other than change_cipher_spec after the TLS 1.3 handshake keys is `bad_record_mac`.
15. `Session.group` records the key exchange group (`NO_GROUP` until then) for the shim's `-expect-curve-id`.

**Test 13, mutation adequacy** (sessions 3f-3j, 2026-12-02). Family `s9` of `tools/ec_mutants.py` (the operators of
S4 §8.6) over f9e5ac9's `std.tls_keys`, `std.tls_record`, `std.tls_client` and S9's parts of `std.tls_wire` and
`std.tls_cipher`, each group judged by its suites. Platform split: `tls_keys` and the first 541 mutants on macOS arm64,
the rest on Linux x86-64; the re-checks of the survivors after the new tests ran on macOS arm64 (the `tls_client`
suite takes 1.9 s there, the whole re-check about 3 minutes).

| Group | Killed | Stillborn | Survived | Killed after the new tests | Still alive |
|---|---|---|---|---|---|
| keys | 49 | 38 | 14 | 1 (2 more gone with `MESSAGE_HASH_TYPE`) | 11 |
| record | 404 | 95 | 129 | 100 (3 more gone with code that was removed) | 26 |
| client | 1,006 | 351 | 428 | 224 | 204 |
| wire | 66 | 5 | 14 | 0 | 14 |
| cipher | 16 | 1 | 31 | 3 | 28 |

Every mutant still alive is classified; none is a hole a scripted test could close:

- client (204): OS paths 106 (the `sys_poll` / `sys_send` loops, errno lists, `POLLIN`, `POLLFD_SIZE`, `NO_SIGNAL`,
  `EINTR`, the transient timeout: scripted wires end at EOF, BoGo drives real sockets); equivalent 33 (initial values
  overwritten by the read, list widths 2 -> 3 where only width 1 is special, initial `Session` fields set again before
  use, `ccs_allowed` unread after Finished, a flag set after the session failed, any negative "incomplete", place bits,
  `/ 255` equal to `/ 256` for every offered non-PSS scheme, `next_read` unused in TLS 1.3 and shared with `read` in
  TLS 1.2); message text 24; secret hygiene 12 (erasing locals and protections replaced right after, the transcript,
  the receive buffer release); unreachable 10 (after `while true`, session ids of 1-31 bytes); timing 7 (handshake
  deadline); sentinels 5 (`NO_SUITE`, `NO_GROUP`, `UNKNOWN_PLACES`); dead constants 4 (`SCALAR_SIZE`, `PSS_SHA384`:
  session 4 deletes them); BoGo 3 (the empty client Certificate in the TLS 1.2 transcript and in the TLS 1.3 client
  flight: a scripted server cannot sign a transcript with a CertificateRequest; BoGo `NoClientCertificate-TLS12` and
  `-TLS13` run that flow and pass).
- wire (14): the abort paths of `put_big_endian`, `written` and `close_block`, and one placeholder that
  `close_block` overwrites.
- cipher (28): the 2^38-byte message bound, `checked_ranges` and the other `checked_*` guards (abort only, or message
  text), `hold_dit()` (timing), `open_range` `len <= 0` / `len < 1` (a length below the tag size gives `None` anyway).
- keys (11) and record (26): as listed in session 3g: HKDF bounds (abort only), erasing locals, sizes that change
  chunking only, a nonce byte overwritten next, `sealed_batch` / `received` guards (abort only), `shortened`
  (representation).

Weak tests found and fixed: 3g: the whole suite list, the RFC 8446 §4.2 extension placement table, the 2^18 / 2^16
message limits, production randomness, alert codes, not-TLS printing, 16,384-byte records, the TLS 1.2 AAD,
`erase_protection`, `read_room` boundaries, sequence limits as literals. 3h: `open_range` bounds, `parse_client_hello`
refusals, `retried_hello` cookies. 3j: a hello cut after its suites; a retried hello replacing an offered cookie;
literal pins of the TLS 1.2 schemes and suites, the PSS range, signature digests, the AES-GCM key limit and its
record count, the downgrade marker, the zero check, the P-256 share form and handshake message lengths; ServerHello
with a key_share trailing byte, an unoffered cookie, a 33-byte session id, bytes after its extensions, a suite the
hello did not offer; HelloRetryRequest with a cookie trailing byte, an unoffered extension, and the transcript after
it (`message_hash`, the request, the second hello); a 1-byte handshake fragment before an alert; protocol_version
after the ServerHello reads as a plain alert; Certificate with a trailing byte, cut short, an empty entry;
EncryptedExtensions supported_groups with a trailing byte; CertificateRequest without extensions; compatibility mode
(no second change_cipher_spec before a later alert, one after a HelloRetryRequest, none before a TLS 1.2 alert);
records cut at EOF (1 and 3 bytes), reads after a fatal alert or close_notify, writes before the handshake and after
close, a `BATCH_BYTES + 1` write read back, sequence exhaustion recorded as the failure, close_notify sent once and not
after a failure, secrets, keys and scalars erased (read through aliases); two KeyUpdates in each direction; TLS 1.2
ec_point_formats with a trailing byte, Certificate list framing, ServerKeyExchange framing, a Finished followed by a
HelloRequest in its record. `tls_client` has 43 tests (39 before session 3j).

Pre-existing, not S9's: `python3 tools/ec_mutants.py --self-test` fails on main since c8f4ac7 (S5 switch): the s4
family's `CIPHER_GROUPS` anchor `struct KernelGcm` is gone from `tls_cipher.zt`.

Left for session 4: the switch (§7 item 4).

### 8.5 Session 4 (switch, docs)

**Deviation 14 (accepted).** The port mapped a send `EPIPE` during the handshake to `Closed("connection reset during
the TLS handshake")`; `std.tls_client` maps only the read-side connection reset (§5.9 as approved), so a send `EPIPE`
during the handshake reaches the caller as the runtime's error (errno 32). Accepted as the note says; the text is not part of the 56-site survey or BoGo (checked by the live survey in
session 4c).

**Switch** (9a72ea2): `std.tls` is the seven hook entries over `std.tls_client`; no public `handshake` stays in it
(Zontan has no import aliasing, and `tls_client.handshake` would clash). `tls_crypto.zt` and the port are deleted.

**Verification after the switch** (2026-12-02, head after the compress fix; Ubuntu host unreachable, so Docker + macOS):

| Check | Result |
|---|---|
| Docker arm64 `verify.sh` (bootstrap, golden, wasm golden, fuzz 5 x 200) | ok, checks 399 s |
| `verify.sh --mac` | ok, checks 314 s |
| `tests/tls/bogo.sh` (macOS) | 303 PASS, 5,997 SKIP, 0 unexpected |
| `tests/tls/live.zt` (macOS) | agent hosts 56 of 56 ok; the 11 other targets fail as on main's port (roots, EMS, ecc group) |

The first Docker run failed: session 1b's `set_byte_len(Bytes, Int)` overload made `std.compress`'s
`set_byte_len(object_at(...), n)` ambiguous (E0207 in `std.compress`, 6 golden rows). Fixed by a `Str` annotation at
both call sites in `compress.zt`.

### 8.6 Session 4c (measurements against §4, 2026-12-02)

Branch s9 (8109724) against main fb01aa9 (the port), alternating runs, three per side on macOS (M4 Pro) and in the
Linux arm64 container, Go 1.26.5 in the same runs; best of 3 runs of best of 3 inside each run; load average 3-6.
Raw logs in `~/.cache/zontan-native/s9-bench/4c/`.

| Row | macOS branch / main | macOS branch / Go (wall, CPU) | container branch / main | container branch / Go (wall, CPU) |
|---|---|---|---|---|
| handshake ecdsa-chain | 0.984 | 0.60x, 0.57x | 0.987 | 0.46x, 0.53x |
| handshake p256 (HRR) | 0.985 | 0.99x, 0.96x | 0.978 | 0.61x, 0.78x |
| handshake rsa-chain | 0.987 | 0.81x, 0.53x | 0.982 | 0.68x, 0.44x |
| handshake tls12 | 0.978 | 0.62x, 0.57x | 0.975 | 0.47x, 0.52x |
| handshake tls12-rsa | 0.968 | 0.79x, 0.52x | 0.979 | 0.63x, 0.44x |
| 1,000 gets | 0.975 | 0.62x, 0.54x | 1.000 | 0.48x, 0.49x |
| download 1 GB, 128 MB, TLS 1.2 1 GB | 0.99-1.01 | 0.94-0.99x, 0.66-0.69x | 0.99-1.01 | 0.99-1.00x, 0.80x |
| upload 1 GB (TLS 1.3) | 0.765 | 0.75x, 0.75x | 0.767 | 0.74x, 0.63x |
| upload 1 GB (TLS 1.2) | 0.660 | 0.74x, 0.72x | 0.759 | 0.79x, 0.65x |

Bar 1 (time and CPU at most 1.0x Go) is met on both hosts, including the p256 row on macOS (0.99x / 0.96x) and both
upload rows (the one send per write of §8.2 is in the client: 25-34% faster than the port). Bar 3 on time: no row is
slower than the port beyond 2%.

**Connections** (100 open): the first run added +2.56 MB on macOS against +1.05 MB for the port, because the 51,205 B
receive buffer stayed allocated after the handshake until the first `read_data`, and the probe never reads. Fix 8109724:
`handshake` calls `release_when_drained` on success; macOS now +1.03 MB (Go +5.8), container +0.9 MB for both sides.

**Peak memory.** macOS peaks equal the port's (3.2 MB; one run 4.2) against Go's 12 MB. Container TLS 1.2 upload:
cgroup `memory.peak` is 6 MB for the branch in all three runs against 2 MB for the port and 3-7 MB for Go; TLS 1.3
upload (2 MB) and the macOS RSS do not show it.

Session 4d split that peak (probe `~/.cache/zontan-native/s9-bench/4d/probe.py`, output `probe-1.out` there: same
container, 5 alternating runs per side and site, `memory.stat` sampled every 0.5 ms). The extra 4 MB is `sock`, the
kernel's socket buffers charged to the client's cgroup; the heap is not involved:

| Upload 1 GB | `sock` max, MB | `memory.peak`, MB | `anon` max, MB |
|---|---|---|---|
| TLS 1.2, branch | 3.6-4.1 in 5 of 5 runs | 6.4-6.9 | 0.4-0.8 |
| TLS 1.2, port | 4.1 in 1 of 5 runs, else 0.1-0.4 | 7.0 that run, else 3.0-3.5 | 0.4-0.6 |
| TLS 1.3, branch | 0.1-0.5 | 2.9-3.4 | 0.4-0.8 |
| TLS 1.3, port | 2.9 in 1 of 5 runs, else 0.2-0.4 | 6.3 that run, else 3.1-3.3 | 0.4 |

The ceiling is the kernel's `tcp_wmem` maximum, 4,194,304 B. The probe's peaks sit 1.4 MB above inside.py's because it
runs the binary from the mount, so the binary's page cache (`file`) is charged to the run. `ru_maxrss` is 12.1-12.3 MB
in every run on both sides: Linux carries the forked Python child's high-water mark across exec, so in container mode
only `anon` measures the heap. Reading: the send buffer fills when the client writes faster than the Go server drains
it; the branch sends 1 GB in 0.21-0.24 s against the port's 0.29-0.34 s, so it fills the buffer on almost every TLS 1.2
run, and the port fills it when its timing allows. Why the server drains TLS 1.2 more slowly than TLS 1.3 is not
measured. Classification (sources §7.2): none of the three classes, the module's own memory equals the port's; no fix
in the module, since a smaller `SO_SNDBUF` would trade upload speed for memory the kernel owns. Recorded as a row of
goals.md Missed bars for the user's decision.

**Size and build** (probe of §4, same machine, same minute, so the absolute baselines of §4 are not comparable: the
port itself now builds in 0.73-0.77 s at 90.2-90.7 MB and gives 1,697,824 B unstripped linux-arm64): branch 0.72-0.73 s,
89.0-89.6 MB, 1,631,624 B unstripped (-3.9%); macOS binary 1,656,211 B against 1,709,075 B (-3.1%). The bars of §4 as
written (254,720 B of text, 1,114,448 B stripped, 0.67 s) were not re-measured under their original method: the
comparison against the port says the branch is smaller and not slower.

**Verification on x86-64.** A second x86-64 host (12 cores, Go 1.18.1) ran `verify.sh --host`: bootstrap and
wasm fixed points ok, native golden 633 passed, noopt golden 633 passed, wasm golden 418 passed, fuzz 5 x 200: 0
mismatches. The run reports FAILED for environment reasons only: the Go fixture and `tests/compress/sweep.zt` need Go
1.26 (`min`, `strings.CutPrefix`, `AppendUint32`), so interop (BoGo goldens) and the one sweep row did not run there.
The personal host .140 was still unreachable. Left: those two checks on a host with Go 1.26 (macOS and Docker ran them
in 4b).

Session 4e (2026-12-02): Docker arm64 `tools/verify.sh --quick` on head 0a1f618 (after fix 8109724): ok. Bootstrap 45 s,
vectors 19 files, native golden 915 passed / 0 failed (115 s), fuzz seed 1 100 compared / 0 mismatched, checks 131 s.
`--mac` was not re-run after 8109724 (4b ran it before the fix).
