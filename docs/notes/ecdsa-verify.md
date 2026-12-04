# Note: ECDSA verification on P-256, P-384 and P-521

Stage S2 of [sources](../sources.md) §10, the pilot of §11. Written 2026-11-22 by the note session (branch `ec`, from
main 13f500f). Implementation sessions read this note, the sources of §2 and Zontan's own code; they never open the
material listed under "Not opened".

## 1. Scope and API

A new internal module `std.tls_ec` replaces the nistec, ECDSA and fiat P-curve code of `std.tls_crypto` and
`std.tls_fiat`, and the P-256 table of `std.tls_p256_table`. Callers keep today's signatures; `std.tls_x509` and
`std.tls` change their imports only:

```
pub enum Curve { P256, P384, P521 }
pub fn ecdsa_verify(curve: Curve, public_key: Bytes, digest: Bytes, r: Bytes, s: Bytes) -> Result[Unit, Str]
pub fn ecdsa_check_public_key(curve: Curve, q: Bytes) -> Result[Unit, Str]
```

Call sites (read): `std.tls_x509` parses SubjectPublicKeyInfo, checks `data[0] == 4`, calls
`ecdsa_check_public_key(curve, data)?` (its error text becomes the certificate parse error) and keeps the bytes;
`ecdsa_verify_asn1` splits a DER `Ecdsa-Sig-Value` into the INTEGER contents of r and s and calls `ecdsa_verify(...)
.is_ok()`; `std.tls` verifies CertificateVerify through `ecdsa_verify_asn1` and imports `Curve` for its
signature-scheme table. No test compares an ECDSA error text (searched `tls_x509.zt`, `tls.zt`, `tests/tls`).

Data classes: every input is public (key, digest, signature), so verification may branch on data and use
variable-time algorithms (sources.md §5 "Data classes"). The new modules are outside the constant-time checker; the
word check applies.

Encodings, pinned from SEC 1 §2.3 and black-box calls of today's `ecdsa_verify` (2026-11-22, P-256, Wycheproof tcId 1
key):

| Input | Accepted | Today's verdict for the edge |
|---|---|---|
| `public_key`, `q` | exactly `1 + 2 * len(p)` bytes (65 / 97 / 133), first byte `0x04`, X and Y big-endian, each `< p`, on the curve | compressed `02..`, prefix `05`, 64 bytes, empty, `00`: rejected; X = p: rejected; off curve and all-zero coordinates: rejected; a P-256 key on a P-384 call: rejected |
| `r`, `s` | big-endian, at most `len(n)` bytes (32 / 48 / 66), value in `[1, n - 1]`; an empty string is the value 0 | r with two extra leading zero bytes (34 bytes): rejected (length); r = 0, empty r, s = 0, r = s = 0: rejected; r = n, s = n: rejected; 33 bytes with a nonzero top: rejected |
| `digest` | any length; e = the leftmost `min(8 * len(digest), bitlen(n))` bits, then reduced mod n (SEC 1 §4.1.3 step 5, §4.1.4 step 3; FIPS 186-5 §6.4.2) | the P-256 signature verifies with the digest followed by 32 extra bytes; empty and 1-byte digests do not verify (no abort) |

The texts are ours (no test depends on today's, which repeat Go's type names). One error path per function: a status
code, then one message table.

| Function | Status | Text |
|---|---|---|
| both | key not `0x04` plus two coordinates of the curve's length | `ecdsa: invalid public key: not an uncompressed point on <curve>` |
| both | a coordinate `>= p` | `ecdsa: invalid public key: coordinate out of range` |
| both | not on the curve | `ecdsa: invalid public key: not on the curve` |
| `ecdsa_verify` | r longer than `len(n)` bytes, 0, or `>= n` | `ecdsa: invalid signature: r is not in [1, n - 1]` |
| `ecdsa_verify` | the same for s | `ecdsa: invalid signature: s is not in [1, n - 1]` |
| `ecdsa_verify` | R is infinity or `x(R) mod n != r` | `ecdsa: signature did not verify` |

`<curve>` is `P-256`, `P-384` or `P-521`. Checks run in this order: key, r, s, then the equation.

## 2. Sources

Read in this session:

- The Explicit-Formulas Database, short Weierstrass curves with a = -3, Jacobian coordinates
  (https://hyperelliptic.org/EFD/g1p/auto-shortw-jacobian-3.html): dbl-2001-b (Bernstein 2001, 3M + 5S + 8add),
  add-2007-bl (Bernstein-Lange, 11M + 5S + 9add), madd-2007-bl (7M + 4S + 9add), madd-2004-hmv (8M + 3S); coordinates
  x = X/Z^2, y = Y/Z^3.
- Wycheproof `doc/ecdsa.md` (https://github.com/C2SP/wycheproof): sections "Signature verification", "Range checks"
  (CVE-2021-43568 to CVE-2021-43572, CVE-2022-41340), "Arithmetic errors" (CVE-2020-13895), "Signature malleability"
  (CVE-2020-14966, CVE-2020-13822, CVE-2019-14859, CVE-2016-1000342).
- Zontan: SPEC, `docs/sources.md`, `docs/port-limits.md` §1 (prose on the port's costs), `docs/goals.md` goal 4 gap
  list (gaps 9 and 10 open), `docs/optimizations.md`, `compiler/words.zt` (the carry idioms codegen recognises),
  `compiler/inline.zt` (`MAX_INLINED_INSTS` = 32), `tests/native/carries.zt`, the call sites in `lib/std/tls_x509.zt`
  and `lib/std/tls.zt`, `bench/perf/tls/tls.go` and `build.sh`.

Cited by section from the references (the implementation sessions read these sections before writing the matching
code):

- SEC 1 v2.0 (https://www.secg.org/sec1-v2.pdf): §2.3.3-§2.3.4 (point to and from octet strings), §2.3.7-§2.3.8
  (integers and octets), §3.2.2.1 (public key validation) and §3.2.3 (partial validation, enough for cofactor 1),
  §4.1.3 step 5 and §4.1.4 (verification).
- FIPS 186-5 §6.4.2 (ECDSA signature verification); NIST SP 800-186 §3.2.1.3-§3.2.1.5 (P-256, P-384, P-521: p, n, b,
  G; a = -3, cofactor 1).
- Hankerson, Menezes and Vanstone, *Guide to Elliptic Curve Cryptography* (2004): §2.2.2 (Comba product scanning),
  §2.2.4 (Montgomery multiplication), §2.2.6 (NIST prime reduction), §3.2.2 (Jacobian coordinates for a = -3), §3.3.1
  Algorithm 3.35 (width-w NAF), §3.3.3 Algorithm 3.51 (interleaving with NAFs).
- Möller, "Algorithms for multi-exponentiation", SAC 2001 (interleaved windows).
- Montgomery, "Modular multiplication without trial division", Math. Comp. 1985; Koç, Acar and Kaliski, "Analyzing
  and comparing Montgomery multiplication algorithms", IEEE Micro 1996 (SOS: product first, then reduction; CIOS:
  interleaved).
- Gueron and Krasnov, "Fast prime field elliptic-curve cryptography with 256-bit primes", J. Cryptographic
  Engineering 2015: for P-256, `-p^-1 mod 2^64 = 1`, so the Montgomery quotient digit is the low word itself.
- Solinas, "Generalized Mersenne numbers", 1999 (P-521's `2^521 - 1` fold; rejected for P-256 and P-384, §3).
- Warren, *Hacker's Delight* 2nd ed. §2-16 (double-length add and subtract: the carry and borrow formulas that
  `compiler/words.zt` turns into `adds`/`adcs`).
- Bernstein and Yang 2019 (https://eprint.iacr.org/2019/266) and Pornin 2020 (https://eprint.iacr.org/2020/972):
  constant-time inversion; not needed for public data (§5.5).
- Renes, Costello and Batina 2016 (https://eprint.iacr.org/2015/1060): complete formulas; not picked (§3).
- Advisories: CVE-2022-21449 (Java accepted r = s = 0), the Wycheproof range-check CVEs above, x(R) compared without
  reduction mod n.

Not opened, by anyone in this stage: Go's `crypto/ecdsa`, `crypto/elliptic`, `crypto/internal/fips140/nistec` and
`crypto/internal/fips140/bigmod` (and `$(go env GOROOT)/src/vendor`), fiat-crypto, s2n-bignum, BoringSSL, aws-lc,
OpenSSL, RustCrypto, ring and libsecp256k1 sources; Zontan's `lib/std/tls_fiat.zt`, `lib/std/tls_p256_table.zt`,
`lib/std/tls_crypto.zt`, `compiler/stdlib.zt`, `bootstrap/`, `tools/fiat_go.py`, `tools/p256_table.py`. Upstream
code ran only as binaries: Go's `ecdsa.Verify` (`bench/perf/tls`), `openssl speed`, RustCrypto through
`bench/perf/ecdsa_rust`, and today's `ecdsa_verify` called from a scratch std module.

## 3. Survey and choice

From documentation, papers and black-box timings only (sources.md §3). M4 Pro, microseconds per verify of the
Wycheproof tcId 1 samples (§4).

| Implementation | Representation and method (documented) | P-256 / P-384 / P-521, macOS | Assurance |
|---|---|---|---|
| Go 1.26.5 std | nistec (package docs): fiat-crypto fields, complete formulas (Renes-Costello-Batina), P-256 in arm64 assembly with a precomputed generator table, P-384/P-521 generator tables built lazily; verify = `ScalarBaseMult` plus a constant-time `ScalarMult` (port limits §1) | 32 / 306 / 816 | fiat's machine-checked field proofs, years of use, Wycheproof |
| Go purego | the same without the P-256 assembly | 104 / 317 / 837 | as above |
| OpenSSL 4.0.3 (Homebrew; container: Alpine's 3.3.7) | P-256: the Gueron-Krasnov method with assembly (their paper); P-384/P-521 not surveyed beyond timings | 31 / 207 / 232 (container 32 / 364 / 757) | decades of use |
| RustCrypto `p256`/`p384`/`p521` 0.13 | constant-time generic code (crate docs) | 156 / 524 / 575 | wide use, no proofs |
| Zontan today (the port) | Go's shape: B decoded per point operation, field elements as heap blocks, no P-384/P-521 table | 337 / 1210 / 3087 | port of the above |

Picked, per component (operation counts and estimates in §7):

- **Fields.** Our generator (sources.md §6), two plans. P-256 and P-384: Montgomery, saturated 64-bit limbs (4 and 6),
  product scanning (Comba) into a 128-bit-plus-carry column accumulator, then word-by-word Montgomery reduction (SOS)
  whose quotient digit is `t_i` (P-256, `-p^-1 = 1`) or `t_i * (2^32 + 1)` (P-384); fully reduced outputs. P-521:
  saturated 9 x 64 limbs, Comba product, then the Mersenne fold `(t mod 2^521) + (t >> 521)` twice and one
  conditional subtraction; no Montgomery form. Group orders: the Montgomery plan with a general quotient digit.
- **Formulas.** Jacobian with a = -3 from the EFD: dbl-2001-b, add-2007-bl for Jacobian table points with their Z^2
  and Z^3 cached (10M + 4S), madd-2007-bl for the affine generator table. Variable time; exceptional cases by
  explicit tests (§5.4).
- **Multi-scalar.** Interleaved width-w NAF (Möller 2001; HMV Algorithms 3.35 and 3.51): one doubling chain of
  `bitlen(n)` doublings, wNAF width 5 for Q (8 points built per verify), width 7 for G (32 affine points, a generated
  `Bytes` literal per curve).
- **s^-1 mod n.** Fermat, `s^(n-2)` with a 4-bit fixed window in the order's Montgomery domain.
- **x(R) check.** Projective: `X == r * Z^2` or, when `r + n < p`, `X == (r + n) * Z^2`; no inversion.

Not picked:

- **CIOS (interleaved Montgomery).** Measured 16.4 / 60.5 / 65.8 ns per multiply against 12.5 / 26.3 / 38.0 ns for
  Comba with a separate reduction (§5.1): each multiply-accumulate passes its high word to the next, so the carry
  chain is the critical path.
- **Solinas reduction for P-256 and P-384** (FIPS 186's fast reduction): its terms are 32-bit words, which cost shifts
  and masks on 64-bit limbs; Montgomery with the cheap quotient digit is as fast here and the same generator plan
  serves the group orders.
- **Unsaturated radix 2^58 for P-521.** Adds without carries and lazy reduction, but the saturated plan already
  measures 38 ns per multiply; kept as the lever if P-521 misses (it is estimated at 0.44x Go).
- **Complete formulas (Renes-Costello-Batina).** 12M + 2m_b per addition and 8M + 3S + 2m_b per doubling, made for
  constant-time code; verification sees public data, so the incomplete formulas with explicit checks are cheaper.
- **A fixed-base comb for G (Go's and OpenSSL's 88 KB-class tables).** Q already needs the full doubling chain, so G's
  additions ride on it: 32 mixed additions for 2 KB of table on P-256 against about 37 additions without doublings
  for 88 KB.
- **Affine Q table by batch inversion (Montgomery's trick).** One inversion costs about 270 / 400 / 530 multiplies,
  more than the 4M + 1S saved on each of the 43 / 64 / 87 Q additions.
- **Binary extended Euclid for s^-1** (HMV Algorithm 2.22; variable time is allowed): about 1-3 us instead of an
  estimated 4 / 11 / 23 us, but a second algorithm to test. The lever if a bar misses by that much.
- **Bernstein-Yang, Pornin's binary GCD**: constant time, which public data does not need.

## 4. Bars and ceilings

Measured 2026-11-22 on the M4 Pro, quiet (load under 2), `nice -n 10`; container: `bin/zontan run bench/perf/resources.zt
none --scenarios tls --langs zt,go --skip-selfbuild`. Microseconds per verify of the Wycheproof tcId 1 sample of
`ecdsa_secp256r1_sha256_p1363`, `ecdsa_secp384r1_sha384_p1363` and `ecdsa_secp521r1_sha512_p1363` (1,000 / 200 / 100
calls after a first call; Go's binaries print whole microseconds, best of 3 runs on macOS).

| | P-256 | P-384 | P-521 | P-256 first | P-384 first | P-521 first |
|---|---|---|---|---|---|---|
| Zontan port, macOS | 337 | 1210 | 3087 | 411 | 1226 | 3124 |
| Go, macOS | 32 | 306 | 816 | 44 | 1073 | 2885 |
| Go purego, macOS | 104 | 317 | 837 | 120 | 1078 | 2900 |
| Zontan port, container | 339 | 1254 | 3245 | 421 | 1361 | 3163 |
| Go, container | 34 | 323 | 856 | 43 | 1145 | 3087 |
| Go purego, container | 106 | 322 | 848 | 126 | 1161 | 3135 |
| Ceiling: OpenSSL, macOS 4.0.3 / container 3.3.7 | 31 / 32 | 207 / 364 | 232 / 757 | | | |
| Ceiling: RustCrypto 0.13, macOS | 156 | 524 | 575 | 155 | 528 | 562 |

Neither C nor Rust has ECDSA in its standard library; Go's std is the gated baseline (sources.md §7.1). OpenSSL 4.0's
P-384 and P-521 beat Go by 1.5x and 3.5x on macOS: recorded, not gated.

Size and build of the port (the baselines of the size and build bars):

- Code and tables, stripped arm64: a program that verifies on all three curves through a scratch std module, minus the
  same program without the verify call: **1,066,016 bytes** on macOS (1,232,968 - 166,952), 1,063,728 bytes for
  linux-arm64 (1,222,880 - 159,152).
- `bin/zontan build std.tls_x509 --test` on macOS under `nice -n 10`: **0.61-0.64 s** (0.53 s recorded at T2 on a
  quieter host); the scratch program builds in 0.31-0.33 s with the verify and 0.10 s without, so the port's share is
  about 0.21-0.23 s. The A/B for the bar runs both trees in one session.

| Bar (gated on macOS and in the container) | Gate | Estimate (§7) |
|---|---|---|
| P-256 verify | <= 1.0x Go purego (104 / 106 us); ratio to Go's assembly recorded | 60-75 us: 0.6-0.7x purego, 1.8-2.3x Go |
| P-384 verify | <= 1.0x Go (306 / 323 us) | 180-200 us: 0.57-0.65x |
| P-521 verify | <= 1.0x Go (816 / 856 us) | 360-400 us: 0.43-0.49x |
| Allocations | none per point operation | none (probe: the doubling allocates nothing; per-verify blocks only) |
| Code and tables, stripped arm64 | below 1,066,016 bytes | 70-110 KB including 9.7 KB of tables |
| Build, `build std.tls_x509 --test` | below the port's, same session | about equal; the one bar at risk (§7) |

P-256 against Go's assembly stays above 1.0x by design (sources.md §7.1, "Assembly on the other side"); a field kernel
waits for §7.3's trigger (a program-level target that matters, today none).

## 5. Design

### 5.1 Field arithmetic: plans and measurements

Probe: `bin/zontan test` of a scratch std module (temporarily embedded, never committed) with generated straight-line
field code, in Montgomery or Mersenne form as below, results checked against Python's exact arithmetic over 1,000,000
chained operations. Nanoseconds per operation, latency-bound chains (each result feeds the next), macOS:

| | CIOS multiply | Comba + separate reduction multiply | add (mod p) | aliased `mul(mut x, x, k)` |
|---|---|---|---|---|
| P-256, 4 x 64, Montgomery | 16.4 | **12.5** | 3.5 | same as unaliased |
| P-384, 6 x 64, Montgomery | 60.5 | **26.3** | 5.5 | same |
| P-521, 9 x 64, Mersenne fold (CIOS column: Montgomery) | 65.8 | **38.0** | 9.5 | same |

Shapes of the picked plan, per call `mul(out: mut Fe, a: Fe, b: Fe)`:

- **Product**: for each column k, every `a_i * b_j` with `i + j = k` as `wrapping_mul` and `mul_high` added into a
  three-word accumulator (`add64`, `add64` with the carry, `wrapping_add` of the carry): n^2 products.
- **Montgomery reduction (SOS)**, n rounds over the 2n-word product t: `m = t_i` (P-256) or `wrapping_mul(t_i, n0')`;
  add the row `m * p` at word i as two carry chains (low words, then high words shifted by one word), carrying the
  last carry into the next round's row; zero limbs of p are skipped. The generator may replace a limb product by
  shifts when the limb is `2^64 - 1` or a power of two (P-256's `2^32`); kept only if a probe shows a gain.
- **Mersenne fold (P-521)**: `h_j = funnel(t_{8+j+1}, t_{8+j}, 9)` (codegen turns `bor(ushr(x, 9), shl(y, 55))`
  into `extr`), `s = (t mod 2^521) + h`, then `s = (s mod 2^521) + (s >> 521)`.
- **Final step**: subtract p with borrows over n + 1 words; select the difference or the input with a mask from the
  last borrow (`bxor(d, band(bxor(d, t), mask))`), branch-free so random data costs no mispredicts. Every output is
  canonical (`< p`), so equality and zero tests compare limbs.
- **Squaring**: its own function, Comba with each cross product computed once and doubled (10 / 21 / 45 products
  instead of 16 / 36 / 81), estimated at 0.7 M; tests compare it with `mul(a, a)`.
- **add, sub**: carry chain, then the masked conditional subtraction (add) or the masked addition of p (sub).
  `dbl` (2a) and `tpl` (3a) as their own functions when a probe shows a gain over `add(a, a)`.
- **Inversion mod p** (only to build the generator table's test and for the public-key check if ever needed): Fermat
  with the exponent's 4-bit windows written by the generator.
- **Conversions**: big-endian bytes to limbs (`be64` reads; P-521's 66 bytes as one `be16` and eight `be64`), range
  check `< p` by a borrow chain, to Montgomery by `mul(x, R^2 mod p)`, back by `mul(x, 1)`.

Group orders n (scalars): the Montgomery plan with a general `n0' = -n^-1 mod 2^64` and every limb of n multiplied;
operations `mul`, `sqr`, `from_bytes` (with the `< n` check), `reduce` (one conditional subtraction, for e), `inv`.

### 5.2 Representation and the Zontan shape

Measured basis: the probes above and a P-256 doubling probe (dbl-2001-b written as 24 calls on the fields of a `mut`
point and a `mut` scratch record): **190 ns per doubling**, results equal to Python's, against 156 ns estimated from
8 x 12.5 + 16 x 3.5; the ~1.5 ns per call is loads and stores through the records. No allocation per operation (an
allocation costs more than the whole difference).

- One record per field element and modulus, all-scalar fields: `P256Fe { l0, l1, l2, l3 }`, `P256Scalar`, `P384Fe`,
  `P384Scalar` (6 limbs), `P521Fe`, `P521Scalar` (9 limbs). Separate types per modulus keep Montgomery domains from
  mixing, at no cost.
- Field functions take `out: mut P256Fe` and value inputs and return `Unit`: a struct returned from a call that is not
  inlined is a heap block (goal 4 gap 10, open), and a field multiply is far above `MAX_INLINED_INSTS` (32 IR
  instructions), so returning `Fe` would allocate per operation. `mul(mut x, x, k)` costs the same as with distinct
  arguments (measured), so formulas may update in place.
- The carry helpers are tiny functions returning a two-field record (`add64`, `sub64`, the 128-bit `mac` if used):
  they inline and scalarize, and `compiler/words.zt` turns the Hacker's Delight forms into `adds`/`adcs`/`subs`/`sbcs`
  (the shapes of `tests/native/carries.zt`).
- Points: `P256Jacobian { x: P256Fe, y: P256Fe, z: P256Fe }`; point functions `p256_dbl(p: mut P256Jacobian, s: mut
  P256Scratch)`, `p256_add_cached(p: mut ..., q: P256Cached, s: mut ...)`, `p256_add_affine(p: mut ..., x: P256Fe, y:
  P256Fe, s: mut ...)`, each returning a status only where a case needs it (§5.4). The scratch record (about eight
  `Fe` temporaries) is built once per verify.
- The Q table (8 `Cached` points: X, Y, Z, Z^2, Z^3) and the wNAF digit lists are built once per verify; reading a table
  entry is a load, never a copy. If reading `List[P256Cached]` elements shows reference-count traffic in a profile, the
  table becomes one flat `Bytes` with `put_le64`/`le64`.
- Constants (p, n, R^2, n0', b in Montgomery form, the exponent windows of `p - 2` and `n - 2`) are literals written
  by the generator: no work from constants per call (the port's 40%).
- Curves differ only in constants and limb counts, and Zontan has no overloading and no function values with `mut`
  parameters, so per-curve code is generated: `tools/fieldgen.zt` writes one internal module, `std.tls_ec_curves`
  (`lib/std/tls_ec_curves.zt`), with each curve's fields, scalars, point formulas, verify core and generator table,
  names prefixed `p256_`, `p384_`, `p521_`. The point formulas and the verify core are templates inside the generator,
  one text for three curves. `std.tls_ec` is written by hand: the API, decoding, range checks, the digest, wNAF
  recoding (curve-independent, over limb lists), dispatch, the error table and the tests.

### 5.3 Point arithmetic and the multi-scalar loop

```
verify(Q, e, r, s):                       public inputs; Q already decoded and on the curve
  w  = s^(n-2) in the order's Montgomery domain
  u1 = mont(e, w), u2 = mont(r, w)        plain values < n
  d1 = wnaf(u1, 7), d2 = wnaf(u2, 5)      digit lists of length bitlen(n) + 1
  T  = [Q, 3Q, 5Q, ..., 15Q] Jacobian, Z^2 and Z^3 cached   (1 dbl, 7 add)
  A  = infinity
  for i from top down:
    A = 2A                                skipped while A is infinity
    if d1[i] != 0: A = A + (+/-) G_table[|d1[i]| / 2]      mixed addition, Y negated for negative digits
    if d2[i] != 0: A = A + (+/-) T[|d2[i]| / 2]            cached Jacobian addition
  reject if A is infinity
  accept iff X_A == r * Z_A^2, or r + n < p and X_A == (r + n) * Z_A^2
```

`G_table[k]` is `(2k + 1) * G` in affine coordinates, Montgomery form for P-256 and P-384, little-endian limbs in a
`Bytes` literal: 32 points, 2,048 / 3,072 / 4,608 bytes (P-521 stores 9 words per coordinate). Window widths: w = 5
for Q (8 points; w = 6 trades 8 more table additions for 9 fewer loop additions on P-384, a wash), w = 7 for G (w = 8
doubles the table to save about 1% of a verify).

### 5.4 Exceptional cases (variable time, public data)

- Infinity is `Z = 0`. Doubling keeps `Z = 0` (dbl-2001-b gives `Z3 = 2YZ`); an addition into infinity copies the
  added point (with Z = 1 for affine).
- Inside an addition, after U1, U2, S1, S2: `H = U2 - U1 == 0` and `r = S2 - S1 == 0` means the points are equal, so
  the accumulator is doubled instead; `H == 0`, `r != 0` means they are opposite, so the accumulator becomes infinity.
  Canonical limbs make both tests limb comparisons.
- This covers Q = +/-G, partial sums equal to a table point, and `[u1]G = -[u2]Q` (R = infinity, rejected). No
  2-torsion exists on these prime-order curves, so a doubling never meets Y = 0 for a valid Q.
- `u1 = 0` (e = 0 mod n) gives an empty G digit list; `u2 != 0` always (r and w are nonzero mod n).

### 5.5 Scalars, the digest and the final check

- r and s: length at most `len(n)`, then the borrow chain `< n`, then nonzero (zero-length is 0). Checked before any
  arithmetic, so Fermat never sees s = 0 (it would return 0, not an error).
- e: take the first `min(len(digest), len(n))` bytes; for P-521 (`bitlen(n) = 521`, 66 bytes) a 66-byte prefix is
  shifted right by 7 bits; then one conditional subtraction of n (e < 2^bitlen(n) < 2n).
- `s^(n-2)`: about `bitlen(n)` squarings and `bitlen(n) / 4 + 14` multiplications in the order's domain.
- Final check without inversion: `x(R) = X / Z^2` lies in `[0, p)`, and `x(R) mod n == r` means `x(R) == r` or
  `x(R) == r + n` (only when `r + n < p`, since n < p for all three curves). One squaring and one or two
  multiplications; the `r + n` branch is what Wycheproof's large-x(R) cases exercise.

### 5.6 The public key check

SEC 1 §3.2.2.1 with §3.2.3 (cofactor 1, so `n * Q = O` holds for every point on the curve): length and prefix, X and Y
`< p` (borrow chains on the decoded limbs), then `Y^2 == X^3 - 3X + b` in Montgomery form. `ecdsa_verify` runs the same
check (the port does too: an off-curve key is an error, never a false verify).

### 5.7 `tools/fieldgen.zt`

- **Input**: a table in the generator itself, one row per curve, written from NIST SP 800-186 §3.2.1: name, p, n, b,
  Gx, Gy (hex), the field plan (`montgomery` or `mersenne`), the limb count, the window widths. No command-line
  options except `--check`.
- **Exact arithmetic**: the generator carries its own small big-integer code (32-bit digits in `Int`, schoolbook
  multiply, long division, modular exponentiation); slow and simple. It derives every constant (R^2 mod p and mod n,
  n0', b and G in Montgomery form, the exponent windows) and checks the parameters: p and n odd, G on the curve, the
  base table's points on the curve; `n * G = O` by double-and-add.
- **Output**: `lib/std/tls_ec_curves.zt`, deterministic text; `bin/zontan run tools/fieldgen.zt` rewrites it,
  `--check` regenerates into memory and fails on any difference. Golden runs `--check` (sources.md §6: "golden
  regenerates and compares byte for byte").
- **Generator IR**: each field function is first built as a list of word operations (`mul`, `mul_high`, `add64`,
  `sub64`, `wrapping_add`, shifts, masks, selects) over numbered values, then (1) proven, (2) evaluated, (3) printed as
  Zontan. One list, three uses, so what is proven is what is printed.
- **Bounds proof** by interval arithmetic over the IR, with exact integer bounds: each word value carries `[lo, hi]`
  within `[0, 2^64)`; each multi-word quantity (the product, the SOS accumulator after each round, the fold sums)
  carries a whole-value upper bound. The generator refuses to emit, naming the value, when: a carry or borrow input is
  not in `{0, 1}`; a chain drops a final carry not proven 0 by the whole-value bound; a high word may exceed 2^64 - 1;
  the input to the final step may be `>= 2p` (one conditional subtraction would not reduce completely); a Mersenne
  fold leaves a bound above `2^521`. Inputs are assumed canonical (`< p`, which every function guarantees for its
  output). A golden fixture feeds a broken plan (the P-521 fold done once) and expects the refusal.
- **Self-check** before printing: the IR evaluated with the big-integer code on 1,000 random and edge inputs per
  function (limbs 0, 1, 2^63, 2^64 - 1, the modulus's own limbs, `p - 1`, values just below p) must equal the exact
  modular result; a failure stops the generator.
- **Tables**: `[1, 3, ..., 63] * G` in affine coordinates computed with the big-integer code, in the field's
  representation, as a `Bytes` literal. The generated module's own test recomputes the table with the generated point
  code and an inversion, and compares bytes (two independent computations).
- **Templates**: the point formulas (as lists of field calls on named temporaries) and the verify core are text in the
  generator with the curve prefix substituted.

## 6. Edge cases and bug classes

| Case | Source | Where tested |
|---|---|---|
| r = 0, s = 0, r = s = 0 accepted | CVE-2022-21449; Wycheproof "Range checks" | inline tests, Wycheproof, sweep |
| r or s `>= n`, equal to n, or longer than `len(n)` bytes | Wycheproof "Range checks" (CVE-2021-43568..43572, CVE-2022-41340) | inline (the black-box table of §1), Wycheproof |
| `(r, n - s)` must verify too (malleability is allowed by ECDSA) | Wycheproof "Signature malleability" | Wycheproof, sweep |
| `x(R) >= n`: r small, x(R) = r + n | SEC 1 §4.1.4 step 6; advisories on missing reduction | Wycheproof, sweep (construct R with x >= n where possible: P-256 needs r < p - n, about 2^-128 of random cases, so constructed from chosen R) |
| R = infinity (`[u1]G = -[u2]Q`) | SEC 1 §4.1.4 step 5 | sweep: d = 1 or n - 1 with e chosen so `u1 = -u2 * d` |
| doubling inside addition, Q = +/-G, accumulator equal to a table point | HMV §3.2; incomplete formulas | sweep: d = 1, d = n - 1, `u1 = u2 * d` |
| u1 = 0 (e = 0 mod n): digest of zeros, digest equal to n | SEC 1 §4.1.3 | inline, sweep |
| digest longer than n (P-256 with SHA-384/512), shorter, empty; P-521 bit shift | SEC 1 §4.1.3 step 5 | inline, CAVP SigVer, sweep |
| public key: compressed or hybrid prefix, wrong length, coordinate `>= p`, off curve, all-zero | SEC 1 §2.3.4, §3.2.2.1 | inline, Wycheproof key rows, x509 tests |
| arithmetic errors on special u1, u2 values and carry patterns | Wycheproof "Arithmetic errors" (CVE-2020-13895) | Wycheproof, field differential with edge limbs |
| incomplete final reduction, dropped carries | field code bug class | bounds proof, differential, mutation adequacy |
| abort on hostile input (any length of every argument) | tls.md §9 | inline: every length 0..200 of each argument returns `Err`, never aborts |

## 7. Test plan and expected cost

Checks (sources.md §6; every verify unless noted):

1. Specification examples inline: RFC 6979 A.2.5 / A.2.6 / A.2.7 (P-256, P-384, P-521 public keys and the "sample"
   signatures with SHA-256), as facts.
2. Wycheproof P1363 (2,048 rows, three curves, SHA-256/384/512) through `ecdsa_verify` in `std.tls_ec`'s tests; DER
   (3,170 rows) through `std.tls_x509`'s existing test with Go's verdicts; NIST CAVP SigVer (`go_ecdsa_sigver.txt`).
   Files come from `$ZONTAN_TLS_VECTORS` (S1's cache).
3. Differential sweep (`tests/tls/sweep`, our harness, extended): every field and scalar operation of the three curves
   against `math/big` on random and edge-limb inputs; `ecdsa_verify` against Go's `crypto/ecdsa` on random keys and
   signatures and on the constructed cases of §6; digests compared as today.
4. Generator: `--check` byte-for-byte in golden; the refused broken plan; the self-check.
5. Table recompute test in `std.tls_ec_curves`.
6. Mutation adequacy, before merge (not every verify). A mutant tool applies one operation change at a time to the
   generator's emission rules and to the point and verify templates (`wrapping_add` <-> `wrapping_sub`, a shift amount
   +/-1, a constant limb +/-1, a dropped carry-in, a swapped select, a swapped operand pair, a deleted statement),
   regenerates and runs the curve tests; plus 1,000 random single-instance mutants of the generated module. Every
   mutant must fail; survivors are removed as dead code or listed in §8 with the reason they are equivalent. Mutating
   rules rather than every instance keeps the count in the hundreds (the module will hold about 4,000 word
   operations); each instance of a rule runs the same text, so a rule survivor is what a weak test looks like. Running
   std code from a mutated file needs a dev-only switch, `ZONTAN_STD_DIR=<dir>`, that loads `std.<name>` from
   `<dir>/<name>.zt` when that file exists (a small compiler change in session 2, never documented for agents),
   instead of re-embedding and rebuilding the compiler per mutant (about 8 s each).
7. Word check (port limits §4) over both new modules; the three compiler oracles (`--no-opt` test runs, the x86-64
   golden); the fuzzer; never abort on input.
8. Benches: `ZONTAN_TLS_BENCH=1 bin/zontan test std.tls_ec` with today's samples and call counts (the bench moves from
   `std.tls_crypto`; `bench/perf/resources.zt`'s tls scenario follows), Go's `bench/perf/tls`, the ceilings
   `bench/perf/ecdsa_rust` (`cargo build --release`) and `openssl speed ecdsap256 ecdsap384 ecdsap521`.

Expected cost per verify (M multiply, S square at about 0.7 M, a add or subtract; probe costs from §5.1 plus about 1.5
ns per call; P-256 doubling measured at 190 ns with S = M):

| | Doublings | Q additions (10M + 4S) | G mixed additions (7M + 4S) | Q table | s^-1 (in the order) | Estimate | Bar |
|---|---|---|---|---|---|---|---|
| P-256 | 256 x ~170 ns | ~43 x ~230 ns | ~32 x ~190 ns | ~2 us | 256 S + 78 M at ~15 ns: ~4 us | **60-75 us** | 104 (purego) |
| P-384 | 384 x ~310 ns | ~64 x ~440 ns | ~48 x ~360 ns | ~4 us | 384 S + 110 M at ~30 ns: ~11 us | **180-200 us** | 306 |
| P-521 | 521 x ~460 ns | ~87 x ~640 ns | ~65 x ~530 ns | ~6 us | 521 S + 140 M at ~45 ns: ~23 us | **360-400 us** | 816 |

Size: generated code about 4,000 word operations plus point and verify templates; at about 4-5 instructions per word
operation and ~1 KB per point function, 70-110 KB including the 9.7 KB of tables, against the port's 1,066 KB.

Build: the port's share of a scratch build is 0.21-0.23 s; the new code has a similar volume of straight-line text
(the port's `tls_fiat.zt` is 3,739 lines; the generated module will be about 5,000-7,000 lines), so the estimate is
"about equal", the one bar at risk. Levers, in order: emit the order's arithmetic (off the hot path: about 3% of a
verify) as loops over limbs instead of straight-line code; share one P-521 squaring and multiply instead of separate
functions; drop unused functions from the generated module. If the bar still misses, §7.2 classifies it (likely a
compiler gap: build time per straight-line instruction).

## 8. Results

Added by the last implementation session: each bar met or missed, misses classified (sources.md §7.2), expected
against measured cost, mutation survivors.

Bars (2026-11-23, macOS M4 Pro under `nice -n 10` and the linux-arm64 container; the gated bench of `std.tls_ec`
and `bench/perf/tls/tls.go` on the same Wycheproof samples, best of 3; microseconds per verify):

| Bar | Gate | Measured | Verdict |
|---|---|---|---|
| P-256 verify | <= 1.0x Go purego | 57 us macOS (0.55x of 104-107), 59 us container (0.55x of 108); 1.68-1.74x Go's assembly (34) | met |
| P-384 verify | <= 1.0x Go | 173 us macOS (0.54x of 319), 181 us container (0.55x of 329) | met |
| P-521 verify | <= 1.0x Go | 340 us macOS (0.40x of 846), 365 us container (0.42x of 870) | met |
| Allocations | none per point operation | none: `g_load` writes limbs field by field, no struct literal per addition; per-verify blocks only | met |
| Code and tables, stripped arm64 | below 1,066,016 bytes | 352,832 bytes macOS (436,096 - 83,264), 383,368 linux-arm64 (464,104 - 80,736) | met; estimate missed 3.2x |
| Build, `build std.tls_x509 --test` | below the port's, same session | 0.544-0.546 s in the `ec` tree, 0.548-0.560 s in main (still with the port), 5 alternating runs, load 1.8 | met by 1-2% |
| Checks | vectors, sweeps, mutation adequacy | step 8-10 below; golden 391, `std.tls_ec` 13 tests, `std.tls_ec_curves` 87, `std.tls` 25, `std.tls_x509` 27 | met |

First calls (container): Zontan 77 / 213 / 429 us, Go 39 / 1199 / 3162 (Go builds its P-384 and P-521 generator
tables on first use; Zontan carries them as constants, so its first call is close to its steady state).

Size, expected against measured: the note estimated 70-110 KB including 9.7 KB of tables and measured 353-383 KB, 3.2x
over. Classified as an estimate miss, not a bar miss; likely cause: the generator unrolls every field operation of three curves into
straight-line code, which the estimate counted per function and not per instance. Not profiled per symbol; the bar is
met with a third of the port's size, so no lever is pulled (levers if size ever matters: share the P-384 and P-521
squaring through the multiply, and emit loops for the wide Montgomery rows).

Deviations from §5.2, recorded at step 7:

- wNAF recoding and the verify core live in the generated module, not in `std.tls_ec`: the loop that consumes the
  digits must be generated, and `std.tls_ec_curves` cannot import `std.tls_ec`. `wnaf` is one curve-independent text
  (like the carry helpers); one cross-module call per verify replaces four.
- The generated module reports one `EcStatus` (`Valid`, `KeyShape`, `KeyRange`, `KeyOffCurve`, `RRange`, `SRange`,
  `Mismatch`) per call; `std.tls_ec` maps it to the §1 texts and does only the byte work: e from the digest (P-521's
  7-bit shift included), r and s left-padded to `len(n)`. The generator refuses a curve with `len(n) != len(p)` or
  `n >= p`.
- `p<curve>_scalar_decode_reduced` masks the top limb to `bitlen(n)` bits, so the reduction's input bound holds for
  any 66 bytes, not only for the caller's shifted value.
- `p<curve>_g_load` writes the limbs field by field: a struct literal there was one allocation per G addition (IR).
  Reading `table[i]` is a reference-count increment, not a copy, so the Q table stays `List[P<curve>Cached]`.

Step 7 timing (macOS, load ~3, `nice -n 10`, RFC 6979 "sample"/SHA-256 signatures, 1,000 / 200 / 100 calls, best of
3): P-256 58 us, P-384 175 us, P-521 346 us (estimates 60-75 / 180-200 / 360-400; bars 104 / 306 / 816). The gated
numbers come from step 12's bench on the Wycheproof samples.

Step 8 (vectors): `std.tls_ec`'s tests read `wycheproof_ecdsa_p1363.txt` (1,510 signatures under 539 keys, the
five P1363 files S1 caches; §7 said 2,048) and `go_ecdsa_sigver.txt`
(135) from `$ZONTAN_TLS_VECTORS`, split r || s at `len(n)` as the Go verdict harness of `tools/tls_vectors.py` does,
and check every key with `ecdsa_check_public_key`: every row agrees with Go, opt and `--no-opt`.

Step 9 (verify sweep, `tests/tls/sweep` rows `ecdsa_p256`, `ecdsa_p384`, `ecdsa_p521`, 128 cases each): both sides
build the same signatures from the shared splitmix64 words using only multiplication and inversion mod n, so no
signing code is needed: kinds 0-2 and 7 pick R, s and a digest of a random length (0, 1, 20, `len(n) - 1`,
`len(n)`, `len(n) + 1`, 64, 66, 80 bytes; sometimes all zeros or the bytes of n, so u1 = 0) and set `Q = (s / r) R -
(e / r) G`; kind 1 negates s, kind 2 flips the digest's last byte (valid again when the byte lies past the order's
bits), kind 7 uses the point with the smallest `x >= n` (x(R) = r + n); kinds 3-5 pick u1 and u2 for Q = G or Q = -G
(kind 4: u1 = u2, the accumulator meets the table point), kind 6 is Q = -G with e = r (R = infinity). Each case hashes
key, digest, r, s and the verdict. Go computes points with `crypto/elliptic` and verdicts with `ecdsa.Verify`;
Zontan with generated test helpers (`p<curve>_sweep_mult`, a double-and-add over the affine addition, plus
`_sweep_mul`, `_sweep_inv`, `_sweep_points`) and `ecdsa_verify`. Digests agree on macOS opt and `--no-opt`, Linux
arm64 and x86-64 opt and `--no-opt`. Verdicts per curve: 112 valid, 16 R = infinity, kind 2 split 5-9 invalid.
`ZONTAN_STD_DIR` no longer overrides the signature-only std modules (`std.io`, `std.fs`, ...), so a module under test
may import them.

Step 10 (mutation adequacy, `tools/ec_mutants.py`). One mutant changes one line: literal +1 / -1, comparison and
boolean flips, `&&` / `||`, swapped twins (`add64` / `sub64`, `wrapping_add` / `wrapping_sub`, `bxor` / `bor`, `shl` /
`ushr`, `add` / `sub` steps), a dropped carry-in, swapped operands, swapped `if` branches and select inputs, a deleted
statement. Three families: `rules` mutates `tools/fieldgen.zt` (groups domain, ir, points, printer, verify,
test-helpers), regenerates and runs the tests; `module` mutates `std.tls_ec`; `instances` mutates 1,000 random lines
of the generated module's production code (seed 1), modelling a hand edit or a miscompiled line. Outcomes: `refused`
(the generator's IR self-check rejects it), `stillborn` (does not build), `unchanged` (same generated text up to blank
lines), `killed`, `survived`. Each mutant runs `std.tls_ec_curves` and `std.tls_ec` (vectors included) under a 60 s
timeout, in its own process group. Final counts (rules and module from run 2, instances from run 3, after the last
tests):

| Family / group | Killed | Refused | Stillborn | Unchanged | Survived |
|---|---|---|---|---|---|
| instances | 957 | | 16 | | 27 |
| module tls_ec | 34 | | 28 | | 3 |
| rules domain | 74 | 23 | 51 | 5 | 4 |
| rules ir | 0 | 216 | 77 | 32 | 28 |
| rules points | 189 | 6 | 53 | 5 | 2 |
| rules printer | 82 | 20 | 55 | 28 | 7 |
| rules verify | 184 | 4 | 116 | 12 | 18 |
| rules test-helpers | 144 | 2 | 41 | 3 | 1 |

Gaps found and closed (run 1: 2,552 mutants, 49 instance survivors; run 2: 34):

- `_equal` skipping limb 0 or `&&` -> `||`, `is_zero` on one limb: generated `compare_test` (one flipped bit per limb).
- `r_below_p_minus_n` with borrow-in 1 or reading the wrong limb's borrow: `below_test` at bound - 1, bound, bound + 1,
  n - 1 and every 2^(64j).
- The `e.len() != len(n)` guard deletable, error texts swapped (`n - 1` -> `n + 1`): verify case "short e" and test
  "the error texts are the note's table" in `std.tls_ec`.
- Rare carries in the mul / sqr / add / sub / neg / reduce chains (dropped carry-in, `add64` <-> `sub64` where the
  borrow is almost always 1, carry +1, swapped operands): random inputs, and the Go sweep's edges (canonical, then
  converted to Montgomery form), reach them with probability ~2^-64. `stored_edge_test` per IR function: 256 cases of
  edge limbs (0, 1, 2^63, 2^64 - 1, 2^32, 2^32 - 1, the modulus's limbs and those of modulus - 1) in the stored form,
  hashed against the generator's exact `expected()`.
- Decode comparing a middle limb wrongly (operands swapped in `scalar_decode`): `decode_test` now also takes
  modulus - 2^(64j) and refuses modulus + 2^(64j) where it fits the width.
- The final conditional subtraction never ran with a borrow-in of 0 above limb 0 (select `bxor` -> `bor`, the
  subtracted limb's literal, swapped operands; P-384 and P-521 mul and sqr): edge inputs do not give edge results.
  `output_edge_test` per IR function picks inputs whose exact result is modulus - k 2^(64j) or (k + 1) 2^(64j) - 1:
  x = t and y = R mod m (Montgomery) or 1 for mul, x = sqrt(t R) via (p + 1) / 4 for sqr (the first of 32 k that is
  a square), y = 0 for add and sub, m - t for neg, t + m for reduce.
- Dead code: `p256_fe_to_mont` / `p384_fe_to_mont` (`_to_mont` is emitted only for domains that do not decode into
  the domain); instance mutants of their R^2 literal survived.

Remaining survivors, all classified:

- Equivalent IR peepholes (output differs, semantics equal, self-check passes): an extra Mersenne fold, the zero
  shortcuts of `constant`, `add_c`, `add_word`, `and_const` disabled, `power_of_two_exponent` disabled (multiply
  instead of shift), `low_word_cancels` disabled (general Montgomery row), the `n0 == 1` digit shortcut disabled,
  row word 1 instead of 0 in the skipped low limb, the row-products zero branch. Mutants wrong only for a limb equal
  to 1 (`constant` `word == 1`, `and_const` `k == 1`) are equivalent: no curve constant has such a limb.
- Larger than needed: G table 33 points, 8 scratch fields, larger Q table / `@qpoints`, wNAF width G 6 / Q 4 or 6,
  one more wNAF digit, inversion power table to a^16, exponent windows with leading zero windows; in instances, the
  first two inversion windows being equal (`windows[1]` for `windows[0]`).
- Unreachable or vacuous: `if !fe_decode(rf, r)` in `x_matches` (r < n < p is checked first); `g <= 0` / `h <= 0` /
  `< 1` inside `if g != 0`; wNAF `v <= 2^(w-1)` (v is odd); wNAF high part `offset > 1` (matters only for offset >
  64 - width); wNAF zeros `range(2, width)` (spacing w - 1 is still a valid signed-digit form); `scalar_zero` with a
  1 limb (only initialises out-parameters); printer `carry_used` always true (`add64` where `wrapping_add` suffices);
  `p384_fe_inv` `window != 1`; `shifted_right` `bits == 1`, the deleted `return value` and mask 254 (the loop with
  bits = 0 is the identity; `shl(v, 1)` has a zero low bit).
- Equivalent in the generated instances: carry-in +1 into a Montgomery row's cancelled low limb (its sum is 0 mod
  2^64 and only its carry is read: 6); the overflow word of P-384 `scalar_mul` read only as the top of the final
  borrow chain (1 and 2^64 - 1 borrow alike); words the interval bounds keep but algebra zeroes: the carry out of the
  top cross-product limb in P-384 squaring (the cross sum is below 2^(64 (2l - 1))), the top word of a P-521 product
  (below 2^1042: 3), the last-row overflow carry of P-521 `scalar_mul` / `scalar_sqr` (55 bits of headroom: 2), and
  `x + 0` -> `x - 0`.
- Rare internal states no input or result edge reaches (3 of 1,000 instance mutants): a P-256 `fe_sqr` row carry that
  needs a column word of 2^64 - 1, a P-521 `fe_sqr` fold carry through seven all-ones limbs, an early-row overflow
  carry of P-521 `scalar_mul` (probability ~2^-55). The rules that emit these carries are covered: every `ir` rule
  mutant that changes semantics is refused by the self-check, and the golden `--check` job keeps the module equal to the generator's output.
- Test code: generated tests deleted or reseeded, `return b""` in sweep helpers; `input_bound_of` lowered by one
  (production code identical, only the generated tests' input range shrinks).
