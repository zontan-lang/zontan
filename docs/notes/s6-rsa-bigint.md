# Note: RSA verification and big integers (stage S6)

Stage S6 of [sources](../sources.md) §10. Written 2026-12-01 by the note session (four sessions, branch `s6`, from main
22a9a54; part 1 measured the baselines, commit 936f8b2; parts 2 and 3 probed the multiply forms; part 4 ran the
black-box contract checks and wrote this note). Implementation sessions read this note, the sources of §2 and Zontan's
own code; they never open the material listed under "Not opened".

**Up front.**

- **Assembly on the other side (sources §7.1).** Go's std has arm64 assembly for bigmod's inner loop. It helps only at
  2048 bits (20.7 us per verify with it, 25.4 us with `-tags purego`, macOS); 3072-8192 run at the same speed either
  way. So the 2048 rows gate at <= 1.0x Go purego with the ratio to Go's assembly recorded, and 3072-8192 gate at
  <= 1.0x Go. No kernel: the probes put a plain Zontan verify near 0.8x Go's assembly at 2048 (§4), and §7.3's trigger
  is not met (tls.md §8: handshakes with an RSA-2048 chain already use 0.64-0.71x Go's CPU).
- **Three points, all APPROVED by the user on 2026-12-01 as proposed** (no fallback taken):
  1. **Exponent range** (§1): accept every odd e from 3 to 2^63 - 1, as RFC 8017 §3.1, crypto §11 and tls.md §3 say.
     Go and the port refuse e above 2^31 - 1.
  2. **Sources §3, "no new algorithms"** (§3): the two-carry FIOS multiply, entering Montgomery form by one long
     division, and leaving it through the last multiply by the plain signature. Each rests on published algorithms,
     but documentation cannot show any surveyed library running these loop forms (or any other). Each has a
     published fallback that alone still meets every bar; all three together put 2048-4096 at Go's bars, and CIOS,
     the form KAK96 recommends, misses every bar today. Evidence and costs in §3.
  3. **Module split** (§1): a new `std.tls_rsa`; HKDF stays in `std.tls_crypto`.

## 1. Scope and API

New code replaces the big-integer and RSA verification part of `lib/std/tls_crypto.zt`: Go's
`crypto/internal/fips140/bigmod` and `crypto/internal/fips140/rsa`, verification paths only (`THIRD_PARTY.md`'s Go row,
line 1 of `tools/upstream_sources.txt`, line 3 of `tools/third_party_files.txt`, sources §10.3 row "bigmod, RSA
verification"). HKDF (`hkdf_extract`, `hkdf_expand`) is not third-party material (`THIRD_PARTY.md` names only bigmod
and RSA verification for that file) and is not S6's: it stays in `std.tls_crypto`, which after the switch holds HKDF
only. `tests/errors/e0204_std_internal.zt` imports `std.tls_crypto` by name, one more reason not to rename it here.

New internal module `std.tls_rsa` (`lib/std/tls_rsa.zt`; the first implementation session may rename it before the
first commit). It must not import `std.tls_crypto`. It imports `std.crypto` (SHA-256, SHA-384, SHA-512) and
`std.native` (`mul_high`, `new_list`, `put_be64`).

| Caller | Entries it uses (signatures unchanged) |
|---|---|
| `std.tls` (`lib/std/tls.zt` line 12; CertificateVerify and ServerKeyExchange, lines 1960-1970) | `rsa_verify_pkcs1v15(modulus: Bytes, exponent: Int, hash: SignatureHash, digest: Bytes, signature: Bytes) -> Result[Unit, Str]`; `rsa_verify_pss` with the same parameters; `SignatureHash = Sha256 \| Sha384 \| Sha512` |
| `std.tls_cert` (line 8; chain signatures, lines 1794-1826) | the same three |
| `bench/perf/rsa/rsa_probe.zt`, `rsa_size.zt`, `bench/perf/x509/x509_probe.zt`, `x509_size.zt` | the same; the switch points them at `std.tls_rsa` |

Inputs: `modulus` is the unsigned big-endian value with leading zero octets allowed (a DER INTEGER: 257 octets for a
2048-bit key); `exponent` an `Int`; `digest` the hash of the message, computed by the caller; `signature` the octets
from the wire. Nothing is cached per key; each call is one whole record (Go caches nothing between calls either:
baselines' "fresh" rows run at the same speed).

**Contract.** The port's verdicts and texts were taken as a black box beside Go 1.26.5's, on keys and signatures built
with `math/big` (§2, record `go_e_check.txt`). Go and the port agree on every row. The new module keeps every text:

| Input | Go 1.26.5 and the port | New module |
|---|---|---|
| e <= 2 (1, 0, negative) | `crypto/rsa: public exponent too small or negative` | the same |
| e even | `crypto/rsa: public exponent is even` (tested before the upper bound) | the same |
| odd e from 2^31 + 1 to 2^63 - 1, valid signature | `crypto/rsa: public exponent too large` | verifies (approval point 1) |
| even modulus | `crypto/rsa: public modulus is even` | the same, zero included |
| zero modulus | port: `modulus must be > 1` (bigmod's text); unreachable from the callers | `crypto/rsa: public modulus is even` |
| modulus 1, 3 or another tiny odd value | `crypto/rsa: verification error` | the same |
| signature length != k (k = octets of the modulus value: leading zero octets of `modulus` do not count), s >= n, digest length != the hash's, any encoding mismatch | `crypto/rsa: verification error` | the same |
| PSS salt length other than the hash length (20, 33 and the maximum tried, SHA-256) | refused, `crypto/rsa: verification error` | the same: salt length = hash length only (RFC 8446 §4.2.3; certificates allow only that form, [S8](s8-x509.md) §5.3) |
| odd moduli of 8193, 16384, 16385 and 20000 bits | no size refusal at this level | none either; the callers bound sizes (`std.tls_cert` 2048-8192, `std.tls` only the lower bound) |

Why e up to 2^63 - 1: RFC 8017 §3.1 allows any odd e in [3, n - 1]; crypto §11 ("any odd public exponent above 1")
and tls.md §3 already promise it; `std.tls_cert` reads at most 8 octets of exponent. The cap at 2^31 - 1 is Go's (a
portable `int`), not the RFC's. Work stays bounded: at most 62 squarings and 62 multiplies, about 7.3x the work for
e = 65537 (about 0.12 ms at 2048 bits and 1.6 ms at 8192). If the user refuses, the module adds the cap and the text
`crypto/rsa: public exponent too large`, and nothing else in this note changes.

**Data classes.** Everything is public: keys, signatures and digests (tls.md §5). Verification may branch on data and
run in variable time. The constant-time checker keeps its two entries, no secrets and `words_only: true`
(`tests/tls/constant_time.zt` lines 57-60): values from full-width words never reach a signed compare, `shr`, checked
`+ - *`, `/` or `%` (port-limits §4). The exponent is an ordinary `Int`, range-checked first; its bits are read with
`ushr` and `band`. The two `Reviewed` exceptions for port functions (lines 132-134) leave with the port; if the checker
flags the new exponent loop, the new `Reviewed` entry gives the range check as its reason.

## 2. Sources

Read in the note sessions (citations checked in part 4, record `sources_check.txt`):

- RFC 8017 (PKCS #1 v2.2), from rfc-editor.org; section titles and quoted sentences re-checked against the text on
  2026-12-01: §3.1 "RSA Public Key" (e "is an integer between 3 and n - 1" with GCD(e, λ(n)) = 1, so odd; no other
  bound), §4.1 I2OSP, §4.2 OS2IP, §5.2.2 RSAVP1 (step 1: s outside [0, n - 1] is "signature representative out of
  range"), §8.1.2 and §8.2.2 "Signature Verification Operation" (step 1: length k; step 2c: I2OSP's "integer too
  large" becomes "invalid signature"; §8.2.2 steps 3-4: re-encode and compare), §9.1.2 "Verification Operation" (the
  14 steps), §9.2 EMSA-PKCS1-v1_5 (step 3, "intended encoded message length too short"; Note 1, the DER encodings of
  T, NULL parameters `05 00`; Note 2, version 1.5 defined T as BER, so a DER-only verifier may reject such
  signatures), Appendix B.1 "Hash Functions" (in EMSA-PKCS1-v1_5's DigestInfo the parameters "shall have a value of
  type NULL"; its sentence that implementations MUST accept absent and NULL parameters concerns parsing
  AlgorithmIdentifier values, which re-encoding never does), B.2.1 MGF1.
- RFC 8446 §4.2.3 "Signature Algorithms" (`rsa_pss_rsae_*` and `rsa_pss_pss_*`: the salt length MUST equal the
  digest's output length; `rsa_pkcs1_*` only in certificates) and §4.4.3 "Certificate Verify" ("RSA signatures MUST
  use an RSASSA-PSS algorithm").
- RFC 4055 §2.1 and §5 "PKCS #1 Version 1.5 Signature Algorithm" (AlgorithmIdentifier parameters MUST be NULL and
  MUST be accepted absent): the certificate's algorithm field, [S8](s8-x509.md)'s concern, not the DigestInfo inside
  the signature.
- P. L. Montgomery, "Modular multiplication without trial division", Math. Comp. 44(170):519-521, 1985, DOI
  10.1090/S0025-5718-1985-0777282-X.
- **KAK96**: Ç. K. Koç, T. Acar, B. S. Kaliski Jr., "Analyzing and comparing Montgomery multiplication algorithms",
  IEEE Micro 16(3):26-33, 1996, DOI 10.1109/40.502403. Read through T. Acar's PhD thesis (Oregon State University,
  1997), chapter 2, which reproduces the analysis
  (https://www.microsoft.com/en-us/research/wp-content/uploads/1998/06/97Acar.pdf); the IEEE Micro text itself was
  not read. §2.2 ModExp (step 1 a' := a·r mod n, step 4 MonPro(x', 1)); §2.3 the five forms SOS, CIOS, FIOS, FIPS,
  CIHS; §2.3.3 FIOS (CIOS's two inner loops in one; ADD is needed "since there are two distinct carries"); Table 2.1
  (FIOS 2s²+s multiplies, 5s²+3s+2 additions, 7s²+5s+2 reads, 3s²+4s+1 writes, s+3 words; CIOS the same multiplies
  and 4s²+4s+2 additions); Table 2.3 (Pentium-60: FIOS 11-20% slower than CIOS); CIOS recommended for
  general-purpose processors.
- **HAC**: A. Menezes, P. van Oorschot, S. Vanstone, Handbook of Applied Cryptography, CRC Press 1996, chapter 14
  (https://cacr.uwaterloo.ca/hac/about/chap14.pdf, re-read 2026-12-01): Algorithm 14.20 (multiple-precision
  division) with Notes 14.22, 14.23 (at most two corrections of the quotient digit for a normalised divisor) and
  14.25; §14.3.2's introduction (x̃ = xR mod m; "First compute x̃ = xR mod m"); Fact 14.29; Algorithms 14.32
  (Montgomery reduction) and 14.36 (Montgomery multiplication: step 2.2 A <- (A + x_i·y + u_i·m)/b, step 3 the
  conditional subtraction) with Notes 14.37-14.40; 14.79 (left-to-right binary exponentiation); 14.94 (Montgomery
  exponentiation: step 1 x̃ = Mont(x, R^2 mod m), "R mod m and R^2 mod m may be provided as inputs"; step 3
  Mont(A, 1)) with Example 14.95 and Note 14.96; §14.8 for Dussé-Kaliski (EUROCRYPT 1990, LNCS 473; not read).
- D. E. Knuth, TAOCP vol. 2, 3rd ed., §4.3.1 Algorithm D: not re-read in the note sessions (no copy at hand). The
  step names D1-D8 and the add-back rate in §5.4 are Knuth's, quoted from memory; HAC 14.20 and Note 14.23 are the
  published restatement read. The implementation session checks §5.4 against one of the two.
- N. Möller, T. Granlund, "Improved division by invariant integers", IEEE Trans. Computers 60(2):165-175, 2011,
  read as the draft (https://www.lysator.liu.se/~nisse/archive/draft-division-paper.pdf): the reciprocal
  v = floor((β² - 1)/d) - β of a normalised d; Algorithm 4 (2/1 division by the reciprocal: one full and one low
  product, two conditional adjustments); Algorithms 2-3 (the reciprocal by table and Newton steps). The numbering is
  the draft's; the published version's is unconfirmed.
- n0' by Newton's iteration: T. Granlund, P. L. Montgomery, "Division by invariant integers using multiplication",
  PLDI 1994, §9, equations (9.1)-(9.2) (https://gmplib.org/~tege/divcnst-pldi94.pdf: x = d is correct to 3 bits for
  odd d, each step doubles the correct bits); J. Hurchalla, arXiv:2204.04342 (2022), the same iteration for
  Montgomery multiplication.
- S. Gueron, "Efficient software implementations of modular exponentiation", J. Cryptographic Engineering
  2(1):31-43, 2012, ePrint 2011/239, abstract only: OpenSSL's x86-64 path for 1024-bit RSA uses "Almost Montgomery
  Multiplication".
- H. S. Warren, Hacker's Delight, 2nd ed., §2-16 (carry and borrow formulas), through the `add64`/`sub64` pair
  `std.tls_ec_curves` already uses; the book was not re-read here.
- Wycheproof (C2SP): `doc/rsa.md` (PKCS#1 v1.5 pitfalls; "reconstruct the padding during verification and compare";
  for PSS the same hash for MGF1 and sLen = digest size) and the notes header of
  `testvectors_v1/rsa_signature_2048_sha256_test.json` (14 flags, BerEncodedPadding to WrongPrimitive). The PSS
  files' flags were not read.
- Advisories: CVE-2006-4339 (NVD) for Bleichenbacher's 2006 e = 3 forgery (Finney's list post was unreachable; its
  content came through a search summary); BERserk, CVE-2014-1568, through A. Langley,
  https://www.imperialviolet.org/2014/09/26/pkcs1.html (a loose NULL parameter, long-form lengths that overflow;
  remedy: build the expected encoding and compare); CVE-2016-1494 (NVD; python-rsa below 3.3, padding checked
  loosely).
- Prose for the survey of §3: the Go 1.20 release notes (https://go.dev/doc/go1.20, crypto/rsa), the s2n-bignum
  README (https://github.com/awslabs/s2n-bignum), ring's rustdoc for `RSA_PKCS1_2048_8192_SHA256` (a search hit).
- Tried, not readable: the Intel white paper "New Instructions Supporting Large Integer Arithmetic on Intel
  Architecture Processors" (Ozturk, Guilford, Gopal, Feghali, 2012, document 327831-001: intel.com redirects to a 404
  page, the mirror refused, web.archive.org is closed to the fetch tool) and J. W. Bos, P. L. Montgomery, "Montgomery
  Arithmetic from a Software Perspective", ePrint 2017/1057 (HTTP 403). Either may document a fused loop with two
  carry chains (ADCX/ADOX) and where it is deployed; a later session with a copy adds it to §3.

Search summaries that paraphrased Go and ring source comments are marked TAINTED in `sources_check.txt`; nothing in
this note comes from them.

Zontan's own material read: sources §3-§7 and §10; crypto §11; tls.md §3, §5, §8 and the rows of §7 about bigmod;
port-limits §1 (RSA columns) and §4; [ecdsa-verify](ecdsa-verify.md) §3 and §5.1; the S4, S5 and S8 notes for form;
`tools/fieldgen.zt` (`Nat`, `nat_divmod`, `negated_inverse_word`); `compiler/inline.zt`, `safe_limit.zt`,
`version.zt` (`linear`) and `words.zt`; `lib/native.zt`; the openings of `lib/std/tls_ec_curves.zt` and
`tls_cipher.zt` (`Carried`, `add64`, `sub64`); docs/bytes.md (`be64`); call sites `lib/std/tls_cert.zt` lines 8 and
1794-1826, `lib/std/tls.zt` lines 12, 1862 and 1928-1972; `tests/tls/constant_time.zt` lines 55-61 and 132-134;
`tests/tls/sweep/main.go` lines 150-186 and 465-467 and `run.sh`; `tests/golden.sh` lines 371-385; `tools/fuzz.sh`
lines 195-205.

Black box: Go 1.26.5 through `bench/perf/rsa/rsa.go` and three small programs (keys from `crypto/rand.Prime`,
signatures with `math/big`, verdicts from `VerifyPKCS1v15` and `VerifyPSS`; `SignPSS` for the salt rows); the port
through `bench/perf/rsa/rsa_probe.zt` and a verdict printer over the same cases. Programs and records are in
`2026-12-01-zontan-s6-probes/` (`baselines.txt`, `mont_probe_1.txt`, `mont_probe_2.txt`,
`go_e_check.txt`, `echeck/`, `sources_check.txt`). The form probe is committed as `bench/perf/rsa/montprobe.zt`: the
note session's own code from the sources above, which the implementation may start from.

Not opened, by anyone in this stage: `lib/std/tls_crypto.zt`, `compiler/stdlib.zt`, `bootstrap/`,
`docs/notes/native-audit/std-tls-crypto.md`; the sources of Go's `crypto/rsa`, `crypto/internal/fips140/bigmod`,
`crypto/internal/fips140/rsa` and `math/big`; the sources of BoringSSL, aws-lc, OpenSSL, ring, RustCrypto, Zig's std,
s2n-bignum, HACL*, fiat-crypto, python-rsa and NSS. Upstream code ran only as binaries.

**Leaked, recorded.** A `git grep le64` printed `compiler/stdlib.zt` lines 176-177, the prelude's `le64` declarations
(no port code). `tests/tls/constant_time.zt` lines 132-134 name two port functions (`check_public_key`,
`nat_exp_short_var_time`) and say the port bounds e to [3, 2^31 - 1] before a short-exponent routine; tls.md line 677
says bigmod's size-specialized `montgomeryMul` and `Mul` cases (1024, 1536 and 2048 bits) were not ported. Names and
one bound, no code; the black-box checks of §1 found the same bound independently. The new code uses none of these
names.

## 3. Survey and choice

Survey per sources §3.1, from documentation only (§2 "Not opened"). Prose and papers say little about the loop
inside each library, so most cells stay UNCONFIRMED; speed comes from the black-box rows of §4.

| Implementation or source | Montgomery form | Entry to Montgomery form | e limits | Evidence |
|---|---|---|---|---|
| Go `crypto/rsa` (`bigmod` since 1.20) | UNCONFIRMED | UNCONFIRMED | odd, 3 to 2^31 - 1 (black box, §1) | https://go.dev/doc/go1.20: "a new, safer, constant-time backend"; speed §4 |
| BoringSSL, aws-lc | UNCONFIRMED | UNCONFIRMED | UNCONFIRMED | their documentation is header comments, closed by the clean room |
| OpenSSL | "Almost Montgomery Multiplication" on x86-64 for 1024-bit RSA; loop form unstated | UNCONFIRMED | UNCONFIRMED | Gueron 2012 (abstract); speed §4 (ceiling) |
| ring | UNCONFIRMED | UNCONFIRMED | UNCONFIRMED; verification keys of 2048-8192 bits | rustdoc of `RSA_PKCS1_2048_8192_SHA256` |
| RustCrypto `rsa`, Zig `std.crypto.ff`, fiat-crypto | UNCONFIRMED | UNCONFIRMED | UNCONFIRMED | not searched |
| s2n-bignum | Montgomery operations for any odd modulus, constant-time style, proved in HOL Light; loop form unstated | a "montifier" constant "for mapping into Montgomery form" (by its name the R^2 route); how it is computed is unstated | no RSA layer | README |
| HACL* | Montgomery multiply and square, conversions to and from the form, binary exponentiation with a variable-time variant | UNCONFIRMED | UNCONFIRMED | search summaries of its README and Cryspen's docs; pages not fetched |
| KAK96 (paper) | SOS, CIOS, FIOS, FIPS, CIHS with operation counts; CIOS recommended | a' := a·r mod n (ModExp step 1) | | §2 |
| HAC (book) | 14.36: per word of x, A <- (A + x_i·y + u_i·m)/b | §14.3.2: "First compute x̃ = xR mod m"; 14.94: Mont(x, R^2 mod m), R^2 mod m an input | | §2 |

What the survey shows. Montgomery multiplication is published with analysis (Montgomery 1985, HAC 14.36, KAK96) and
deployed (OpenSSL through Gueron 2012; s2n-bignum and HACL* by their documentation); so are left-to-right binary
exponentiation and long division. Below that level the documentation stops: no surveyed implementation is documented
as running any one of KAK96's five forms, CIOS included, nor as entering or leaving the form one way or another. The
"deployed" half of sources §3.3 can be shown for the algorithms, not for any loop form, and the clean room cannot
close that gap. The three choices below are therefore approval point 2, each with its evidence and a published
fallback. Costs use the per-operation times of the table further down; a verify adds 1-2.5 us at 2048 for the hash,
limb loads, re-encoding and the reciprocal (§4 estimate).

**2a. The multiply: FIOS with two carry words, high product first (§5.3).** Evidence: KAK96 publishes FIOS with
operation counts and timings; HAC 14.36 step 2.2 is the same formula, A + x_i·y + u_i·m in one pass, written over
whole numbers. KAK96's FIOS keeps one carry word and pushes the product's carry into t[j + 1] with ADD; §5.3 keeps
the "two distinct carries" KAK96 names in two words and adds them into t[L - 1] and t[L] after the pass. Every word
of t receives the same sums for the same j; only where a pending carry waits changes, and computing the high product
first is instruction order. KAK96 recommends CIOS because ADD costs about s² more additions, reads and writes on its
machine; without ADD the order reverses here (FIOS 1172 ns, CIOS 1704). Rule: the algorithm and the FIOS operation
order are published with analysis; the carry bookkeeping is code, which sources §3.3 leaves free. Fallback, if the
user counts the two carry words as a new algorithm: KAK96's FIPS as measured (1174 ns at 2048): core 21.4 us at 2048,
about 22.5-24 us per verify against Go purego's 25.0-26.9 (0.84-0.96x); 47.8 / 86.1 / 348 us core at 3072 / 4096 /
8192 against Go's 56.0 / 97.6 / 426. Every bar met, the 2048 one with a thin margin. KAK96's recommended CIOS (inlined,
1704 ns) misses every bar: 30.4 / 71.1 / 131.6 / 563 us core, the last as slow as the port (557-568), because
compiler gaps 1-5 of §5.8 tax CIOS's two inner loops more than FIOS's one.

**2b. Entering Montgomery form: s·R mod n by one long division (§5.4).** Evidence: KAK96's ModExp writes the entry
as a' := a·r mod n (step 1), and HAC §14.3.2's illustration starts "First compute x̃ = xR mod m"; HAC 14.20 (Knuth D)
computes it, with Möller-Granlund's 2/1 quotient digits, both published with analysis. No source analyses this route
as such; HAC 14.94 takes R^2 mod m as an input and enters with Mont(x, R^2 mod m) without saying how R^2 mod m is
computed (Note 14.39 neglects its cost). Rule: two published algorithms composed to compute the quantity both
sources define; no new algorithm. Fallback: R^2 mod n by the same division (dividend 2^(128L), one more quotient
digit), then Mont(s, R^2), HAC 14.94 step 1 exactly: one multiply and one quotient digit more, +0.9 / 1.8 / 3.2 /
12.9 us at 2048 / 3072 / 4096 / 8192; every bar still met. R^2 through doublings and about 11 squarings costs about
10 us at 2048 and would put that row at Go purego's bar.

**2c. Leaving Montgomery form through the last multiply (§5.5).** Evidence: none published; HAC 14.94 (step 3) and
KAK96's ModExp (step 4) both leave with Mont(A, 1). The fold applies the definition of the product, Mont(x, y) =
x·y·R^-1 mod n (Montgomery 1985), once, at bit 0 of e, which e's oddness guarantees is set; §5.5 carries the
one-line proof and §7 items 3-4 check s^e against `math/big` and a slow independent oracle. Rule: an identity of the published
product, not an algorithm, but no source shows it, so it is put to the user. Fallback: multiply by s̃ at bit 0 and
leave with Mont(A, 1): one multiply more, +0.83 / 1.77 / 3.10 / 12.78 us; every bar met.

If all three fallbacks are taken together (FIPS, R^2 by division, Mont(A, 1)), the core is 23.8 / 53.1 / 95.7 /
387 us: 2048, 3072 and 4096 land on Go's bars once hashing and encoding are added. FIPS with the high product first
(1073 ns, instruction order only) brings them back to 21.9 / 47.7 / 81.6 / 324 us.

| Component | Options | Pick | Why |
|---|---|---|---|
| Limbs | 64-bit words in `List[Int]`; `Bytes` read with `le64`; 32-bit digits | 64-bit words in `List[Int]`, least significant first | counted loops over a `List` lose their bounds checks (safe-limit); `le64` keeps its check, and 32-bit digits need four times the products |
| Montgomery multiply | SOS, CIOS, FIOS, FIPS, CIHS (KAK96); product scanning (Comba) with SOS reduction | FIOS with two carry words, high product computed first (§5.3) | 830 ns per 2048-bit multiply against 1.07-2.5 us for every other form (table below) |
| Squaring | a dedicated half-product squaring; the multiply with both operands equal | the multiply | the half-product forms index `t[i + j]` or `a[k - i]` and keep their bounds checks today: 1.41 and 1.14 us against 0.83 (compiler gap 2, §5.8) |
| Entering Montgomery form | R^2 mod n by doublings and squarings, then Mont(s, R^2); R^2 mod n by one long division, then Mont(s, R^2) (HAC 14.94 step 1 with 14.20); s·R mod n by one long division | s·R mod n by the division (Knuth D, Möller-Granlund 2/1 quotient digits, §5.4) | 1.45 us against 2.3 us (R^2 by division and one multiply) and about 10 us (about 11 squarings and one multiply); the baselines put setup at 41% of a 2048 verify in Go and the port |
| Leaving Montgomery form | Mont(A, 1) after the last step (HAC 14.94 step 3); the last multiply by the plain s | the plain s (§5.5) | one multiply less (0.83 us at 2048, 4% of the verify) |
| Exponentiation | left-to-right binary (HAC 14.79); sliding or fixed windows | left-to-right binary | e = 65537 has two set bits; windows pay only for long exponents |
| n0' = -n^-1 mod 2^64 | Newton iteration; bit-by-bit (Dussé-Kaliski); extended Euclid | Newton, 6 steps from x = n | 6 multiplies, no branch |
| Final subtraction | conditional subtract after each product; almost-Montgomery (no subtract, needs R > 4n) | conditional subtract, decided by the borrow chain | moduli of 2048-8192 bits fill their top word, so R > 4n does not hold; the data is public |
| Quotient digit | 128/64 hardware division (arm64 has 64/64 only); 32-bit digits for the division; Möller-Granlund 2/1 with a reciprocal | Möller-Granlund 2/1 | multiplies only, no `/` on full words (port-limits §4) |
| PKCS#1 v1.5 check | parse the encoded message (DigestInfo, padding); re-encode and compare whole (RFC 8017 §8.2.2 steps 3-4) | re-encode, compare whole | closes the parsing bug classes of §6 (Bleichenbacher 2006, BERserk) by construction |
| PSS check | RFC 8017 §9.1.2 | as specified, salt length = hash length | the only form TLS and the certificate algorithm table use |

Multiply forms measured (part 3, `bench/perf/rsa/montprobe.zt`, ns per modular multiply in a dependent chain, best of
5, Wycheproof moduli; macOS M4 Pro nice 10 / Linux arm64 container; all variants agree with each other on all four
sizes):

| Form | 2048 | 3072 | 4096 | 8192 |
|---|---|---|---|---|
| CIOS, `mac` call per word | 2172 | 5245 | 9044 | 34682 |
| CIOS, inlined by hand | 1704 | 4014 | 7433 | 31974 |
| SOS, inlined | 1818 | 4162 | 7594 | 32576 |
| SOS squaring, inlined | 1412 | 3160 | 5785 | 24285 |
| Comba product scanning + SOS reduction | 1719 / 1721 | 3806 / 3853 | 7053 / 7146 | 28964 / 29349 |
| FIPS (KAK96) | 1174 / 1239 | 2639 / 2728 | 4756 / 4816 | 19318 / 19690 |
| FIOS (KAK96, high product between the adds) | 1172 / 1199 | 2616 / 2647 | 4607 / 4666 | 18792 / 19029 |
| FIPS squaring | 1144 / 1127 | 2445 / 2471 | 4282 / 4229 | 18179 / 18020 |
| **FIOS, high product first (chosen)** | **830 / 840** | **1767 / 1890** | **3099 / 3145** | **12783 / 13167** |
| FIPS, same reordering | 1073 / 1103 | 2354 / 2367 | 4013 / 4022 | 16011 / 16356 |
| Division s·R mod n, separate borrow chain (chosen) | 1451 / 1493 | 2896 / 2970 | 5253 / 5295 | 19427 / 19454 |
| Division, borrow folded into the carry word | 1660 / 1724 | 3352 / 3493 | 6133 / 6235 | 23292 / 23430 |
| e = 65537 core: division + 16 squarings + 1 multiply by the plain s (us) | 15.6 / 16.2 | 33.0 / 35.4 | 58.7 / 59.0 | 237.9 / 239.4 |

Targets per multiply at 2048: Go's assembly 0.71 us, Go purego 0.91, the port 1.35 (black box, from the difference
between e = 3 and e = 65537 rows).

## 4. Bars and ceilings

Baselines from part 1 (`bench/perf/rsa`, commit 936f8b2): the first valid Wycheproof case of each group, best of 3,
microseconds per verify, Go 1.26.5, port = `std.tls_crypto` on main 22a9a54, keys with e = 65537 unless the row says
e = 3. OpenSSL (`openssl speed`, Montgomery context cached per key) is a ceiling, never a gate.

macOS M4 Pro (nice 10, load 2.3-3.6):

| Row | Port | Go | Go purego | OpenSSL 4.1 |
|---|---|---|---|---|
| PKCS#1 2048 (SHA-256 / 384 / 512) | 39.1 / 38.9 / 39.8 | 20.7 / 21.2 / 20.7 | 25.4 / 25.3 / 25.0 | 8.4 |
| PKCS#1 3072 (3 hashes) | 81.5-82.7 | 56.0-56.3 | 56.2-56.9 | 17.8 |
| PKCS#1 4096 (3 hashes) | 138.4-139.4 | 97.6-99.2 | 98.8-99.5 | 30.5 |
| PKCS#1 8192 (3 hashes) | 557-568 | 426-430 | 427-434 | |
| PSS 2048 (SHA-256 / 384) | 39.7 / 39.9 | 21.4 / 21.7 | 26.9 / 26.6 | |
| PSS 3072 | 81.8 | 57.0 | 59.2 | |
| PSS 4096 (SHA-256 / 384 / 512) | 140.7 / 140.7 / 141.4 | 99.3 / 99.8 / 103.7 | 102.1 / 101.5 / 101.4 | |
| PKCS#1 2048, e = 3 (2 keys) | 18.9 / 18.6 | 10.0 / 10.0 | 11.7 / 11.7 | |
| PKCS#1 3072, e = 3 (2 keys) | 38.8 / 38.6 | 27.4 / 26.9 | 25.9 / 26.0 | |

Linux arm64 container (alpine 3.20, Colima, load 0.0):

| Row | Port | Go | Go purego | OpenSSL 3.x |
|---|---|---|---|---|
| PKCS#1 2048 (3 hashes) | 40.1-40.5 | 21.8-22.1 | 26.0-26.3 | 8.6 |
| PKCS#1 3072 | 82.9-83.1 | 59.3-60.2 | 58.5-59.9 | 18.0 |
| PKCS#1 4096 | 144.0-144.7 | 104.4-105.2 | 102.7-103.3 | 30.8 |
| PKCS#1 8192 | 580-591 | 439-444 | 437-451 | |
| PSS 2048 (SHA-256 / 384) | 40.6 / 40.8 | 22.5 / 22.7 | 27.5 / 27.1 | |
| PSS 3072 | 83.5 | 59.6 | 61.2 | |
| PSS 4096 (3 hashes) | 146.2 / 154.3 / 146.2 | 104.8 / 104.1 / 105.5 | 108.1 / 105.3 / 105.5 | |
| PKCS#1 2048, e = 3 | 19.2 / 19.0 | 10.5 / 10.4 | 12.0 / 12.1 | |
| PKCS#1 3072, e = 3 | 38.7 / 38.5 | 27.5 / 27.9 | 28.4 / 27.6 | |

- Black-box split (e = 3 is one squaring and one multiply, e = 65537 sixteen and one; the difference is 15
  multiplies): at 2048 the port spends 1.35 us per multiply and about 16 us of setup (41% of a verify); Go's assembly
  0.71 us and about 8.6 us; Go purego 0.91 us and 9.9 us.
- Code size of the port's RSA part (program with both verifications minus the same program calling only SHA-256 and
  SHA-384, stripped): 33,384 B of `.text` on linux-arm64, 32,768 B of `__TEXT` on macOS (16 KB pages).
- Build: `bin/zontan build --test std.tls_crypto` (HKDF, bigmod, RSA and tests) 0.17 s on macOS, nice 10.
- Peak RSS of the bench binary (`RSA_BENCH_N=500`, one round, `/usr/bin/time -l`): port 8.6 MB, Go 13.2 MB, purego
  12.8 MB. Zontan has no allocation counter; Go's was not measured.

Recipe (std modules are internal, so the probes run as std modules from a copy of `lib/std`):

```
S=~/.cache/zontan-native/rsa-bench/std; cp -R lib/std/. $S; cp bench/perf/rsa/rsa_probe.zt $S/rsaprobe.zt
RSA_BENCH_DIR=~/.cache/zontan-native/vectors RSA_BENCH_N=2000 RSA_BENCH_ROUNDS=3 ZONTAN_STD_DIR=$S nice -n 10 bin/zontan test std.rsaprobe
Go: in a directory with rsa.go and a go.mod: go build -o rsago rsa.go; go build -tags purego -o rsago_purego rsa.go
    ./rsago ~/.cache/zontan-native/vectors 2000 3
forms: cp bench/perf/rsa/montprobe.zt $S/; MONT_DIR=~/.cache/zontan-native/vectors MONT_N=20000 MONT_ROUNDS=5 \
    ZONTAN_STD_DIR=$S nice -n 10 bin/zontan test std.montprobe
container: cross-build both (bin/zontan build --test std.rsaprobe --target linux-arm64; GOOS=linux GOARCH=arm64
    CGO_ENABLED=0 go build), copy them and the two wycheproof_rsa_*.txt into a directory under $HOME, take the Docker
    lock (. tools/verify/lock.sh; acquire_locks docker), docker run --rm -v <dir>:/b alpine:3.20 ...
size: copy rsa_size.zt as $S/rsasize.zt, build size_with.zt and size_without.zt for macos-arm64 and linux-arm64, strip
OpenSSL: openssl speed -seconds 1 rsa2048 rsa3072 rsa4096 (verify/s); in the container apk add openssl first
```

The probe imports the module by name: a copy pointed at `std.tls_rsa` measures the new code beside the port.

| Bar | Target | Port today | Estimate (§7) |
|---|---|---|---|
| Verify 2048, PKCS#1 and PSS, every hash, both hosts | <= 1.0x Go purego (25.0-26.9 us macOS, 26.0-27.5 container); ratio to Go's assembly recorded | 38.9-40.8 | 16.5-18 us (0.65-0.7x purego, about 0.8x Go) |
| Verify 3072, 4096, 8192, every row, both hosts | <= 1.0x Go (56.0 / 97.6 / 426 us macOS; 59.3 / 104.4 / 439 container) | 81.5 / 138.4 / 557 | 34-37 / 60-61 / 240-245 us (0.56-0.62x) |
| e = 3 rows, 2048 and 3072 | <= 1.0x Go purego at 2048 (11.7), Go at 3072 (26.9-27.9) | 18.6-19.2 / 38.5-38.8 | 3.5-4.5 / 7-8 us |
| Program level | tls.md §8 handshake rows with RSA chains no worse than today (0.64-0.71x Go CPU) | | lower: three RSA-2048 verifications per handshake save about 65 us |
| Peak RSS of the bench binary | <= the port (8.6 MB macOS) | 8.6 MB | about the same |
| Allocations | none per modular multiply; per verify the limbs of n, s and s·R, the scratch words, the encoded message (and DB and M' for PSS) | | 8-10 blocks |
| Code size of the RSA part | below 33,384 B (linux-arm64) and 32,768 B (macOS) | | 8-14 KB |
| Build | `build --test std.tls_rsa` below 0.17 s | 0.17 s (with HKDF) | 0.08-0.12 s |
| Wycheproof | every case of both files gives its expected verdict (3,106 PKCS#1 v1.5, 785 PSS) | all | |

## 5. Design

### 5.1 Shape (sources §5)

One module, whole-record functions: `Bytes` in, `Result[Unit, Str]` out, one error path per text of §1. Words go
through `wrapping_*`, `mul_high`, `ushr`, `band`/`bor`/`bnot` and the carry formulas of Hacker's Delight §2-16 written
as the `add64`/`sub64` pair `std.tls_ec_curves` already uses (`compiler/words.zt` turns them into `adds`/`adcs` when
the carry in is provably 0 or 1). Checked `Int` arithmetic is used for lengths, counters and the exponent only.
Unsigned word comparisons go through the borrow (`sub64(x, y, 0).carry == 1`); equality is plain. Scratch lists are
allocated once per verify with `new_list` and passed `mut` into the arithmetic, so no modular multiply allocates. No
code comments; names and tests carry the reasoning (the user's rule).

### 5.2 Limbs and the key

1. Skip the leading zero octets of `modulus`; k = the octets left. k = 0, or an even last octet: `public modulus is
   even`. Then the exponent checks of §1 in Go's order (too small, then even).
2. `signature.len() != k`: verification error (RFC 8017 §8.2.2 step 1, §8.1.2 step 1).
3. L = ceil(k / 8) words. Word j holds the octets ending 8j from the end, read with `be64(bytes, at)` where eight
   octets exist and assembled octet by octet for the partial top word. The same reader turns the signature into s.
4. s >= n: verification error (RFC 8017 §5.2.2 step 1), decided by the borrow of a word-by-word subtraction.
5. n0' = -n[0]^-1 mod 2^64 by Newton's iteration x <- x·(2 - n[0]·x) in wrapping words, starting from x = n[0]
   (correct to 3 bits for an odd word; each step doubles the correct bits, so 5 steps reach 64; the probe runs 6).
6. The output limbs are written back as k octets big-endian with `put_be64` (and octet by octet for the top word):
   I2OSP (RFC 8017 §4.1); the top word cannot overflow k octets because the result is below n.

### 5.3 Montgomery multiplication (KAK96 FIOS, two carry words)

Mont(a, b) = a·b·R^-1 mod n with R = 2^(64L), inputs below n. For each word b[i] (i = 0..L-1), one pass over j = 0..L-1
computes the product row a[j]·b[i] and the reduction row m·n[j] together (KAK96's Finely Integrated Operand Scanning),
writing word j into t[j - 1] (the shift by one word that each Montgomery step performs):

- j = 0: p = a[0]·b[i] + t[0]; m = low(p)·n0' (wrapping); the reduction product m·n[0] + low(p) has a zero low word by
  construction; its high word and carry start the reduction carry c2, the product's high word starts c1.
- j >= 1: (c1, s) = a[j]·b[i] + t[j] + c1; (c2, t[j - 1]) = m·n[j] + s + c2, each double-word sum through two `add64`
  with carry in 0 and the high product added after.
- After the pass: t[L - 1] and t[L] take t[L] + c1 + c2 with their carries.

Two separate carry words instead of KAK96's single carry propagated by an extra add into t[j + 1] keep both chains
short. **The high product is computed before the two adds** of each row: `compiler/words.zt` keeps the carry flag
only between adjacent IR operations, so a `mul_high` between the adds materialises the carry (`cset`, then `cmp` +
`adcs`: four cycles per step instead of two). Reordering alone took FIOS from 1172 to 830 ns at 2048. arm64 runs the
inner loop in 27 instructions per j (two 64x64 products), no bounds checks (safe-limit splits the counted loop because
every index is `j` or `j - 1`), about 7.7 instructions per cycle: instruction-count bound.

After the passes, t < 2n (Montgomery 1985; HAC 14.36 step 3). Subtract n when t[L] != 0 or t >= n, comparing from the
top word with equality and the borrow formula; the data is public, so the branch is allowed. The same routine
squares (a = b): no dedicated squaring today (§3, §5.8).

### 5.4 Entering Montgomery form (Knuth D with Möller-Granlund quotient digits)

s·R mod n is the Montgomery representative by definition (HAC §14.3.2's notation, x̃ = xR mod m; KAK96's ModExp step 1). It is computed
directly by one long division of s·2^(64L) by n (Knuth TAOCP vol. 2 §4.3.1 Algorithm D; HAC 14.20), instead of
R^2 mod n followed by Mont(s, R^2):

1. Normalise (D1): shift = leading zeros of n's top word; the divisor is n shifted left by it (L words, top bit set),
   the dividend s·2^(64L) shifted the same (2L + 1 words, the low L words zero).
2. For j = L - 1 down to 0 (D2-D7; s < n, so the quotient has at most L words): estimate the quotient digit q̂ from the
   dividend's top two words with Möller-Granlund 2011's 2/1 division by the precomputed reciprocal v of the divisor's
   top word (two multiplies and two conditional corrections, no division instruction); when the top dividend word
   equals the divisor's top word, q̂ = 2^64 - 1 (D3). Correct q̂ with the divisor's second word (D3's test, at most
   two decrements). Multiply and subtract (D4) with the product carry and the borrow in two separate words (folding
   the borrow into the carry word measured slower: 1660 against 1451 ns, because it lengthens the carry chain). When
   the subtraction borrows out, add the divisor back (D6).
3. The remainder shifted right by `shift` (D8) is s·R mod n.

The reciprocal v = floor((2^128 - 1) / d) - 2^64 of the normalised top word d is computed once per verify by 64
shift-and-subtract steps (about 0.2 us; MG2011's table-and-Newton reciprocal is a lever if it ever shows in a profile).
Add-back (D6) is rare on random data (about 2/2^64 per digit, Knuth §4.3.1), so tests construct it (§7).

### 5.5 Exponentiation and leaving Montgomery form

Left to right over e's bits (HAC 14.79 with Montgomery products, HAC 14.94), A starting at s̃ = s·R mod n (the top bit
of e):

```
for each bit of e below the top bit, from high to low:
    A = Mont(A, A)
    if the bit is set:
        A = Mont(A, s) if it is bit 0, else Mont(A, s̃)
```

Invariant: A = s^x·R mod n, x the bits of e read so far. A square keeps it; a multiply by s̃ adds one to x and keeps
the factor R; at bit 0, which is always set because e is odd, Mont(A, s) = s^(e-1)·R·s·R^-1 = s^e mod n, already out
of Montgomery form. HAC 14.94 instead multiplies by x̃ at every set bit and leaves with Mont(A, 1) (step 3); the fold
removes that multiply. For e = 65537: one division, 16 squarings, one multiply. For e = 3: one division, one squaring,
one multiply. e >= 3 guarantees at least one squaring before the last step.

### 5.6 PKCS#1 v1.5 (RFC 8017 §8.2.2, §9.2)

Build EM' = 0x00 || 0x01 || PS (0xff octets) || 0x00 || T for the length k, with T = the DigestInfo prefix of RFC
8017 §9.2 Note 1 for the hash (NULL parameters, which Appendix B.1 requires in EMSA-PKCS1-v1_5) followed by `digest`, and compare it with I2OSP(s^e mod n, k)
as whole `Bytes` (steps 3-4). k < tLen + 11 (RFC 8017 §9.2 step 3, "intended encoded message length too short"):
verification error. A digest whose length is not the hash's is a verification error before the arithmetic. Nothing is
parsed from the signature's encoded message.

### 5.7 PSS (RFC 8017 §8.1.2, §9.1.2, B.2.1)

modBits = the bit length of n; emBits = modBits - 1; emLen = ceil(emBits / 8), which is k - 1 when modBits ≡ 1 mod 8
(a 2049-bit key verified in the black-box rows). m = s^e mod n must fit in emLen octets: when emLen = k - 1 the first
octet of I2OSP(m, k) must be zero (RFC 8017 §8.1.2 step 2c), else verification error. Then §9.1.2 with hLen = sLen =
the hash length: emLen < hLen + sLen + 2, rightmost octet not 0xbc, the leftmost 8·emLen - emBits bits of maskedDB not
zero, the padding octets of DB not zero, the octet after them not 0x01: verification error. dbMask = MGF1(H,
emLen - hLen - 1) with the same hash (B.2.1: counter big-endian in four octets), M' = eight zero octets || digest ||
salt, and H' = Hash(M') compared whole with H. MGF1 writes its output into one `Bytes` of the mask length (no list of
blocks).

### 5.8 Compiler gaps left

Found in part 3 from the disassembly (`bin/zontan build --test std.montprobe --target linux-arm64`, then
`objdump -d --no-show-raw-insn --disassemble-symbols=<fn>`). None blocks a bar; each is a speed-up left for goal 4's
gap list (sources §7.2 class 2), with its measured effect:

1. `compiler/inline.zt` counts a function's size before cleanup: `mac` (`wrapping_mul`, `mul_high`, two `add64`) is
   10 IR instructions after cleanup but exceeds `MAX_INLINED_INSTS = 32` when it is judged, so each word paid a call
   and a depth check (CIOS 2172 ns with the call, 1704 inlined by hand).
2. safe-limit (`compiler/safe_limit.zt`, `version.zt` `linear`) splits counted loops only for `counter + constant`:
   `t[i + j]` with a loop-invariant `i` and decreasing `b[k - i]` keep an overflow check and a bounds check per access.
   This is what makes SOS rows, product scanning and dedicated squaring lose; closed, a half-product squaring would save
   about 25% of the products (16 of 17 multiplies at e = 65537 are squarings). The division's `u[i + j]` pays it too.
3. Carry flags survive only between adjacent IR operations (§5.3); FIOS 1172 -> 830 ns by reordering by hand.
4. `compiler/words.zt`'s `is_carry_in` accepts constant 0, carry/borrow results and `ushr(_, 63)`, not a loop-carried
   block parameter: a borrow carried around the division's loop stays as the Hacker's Delight formula (about 10
   instructions).
5. List parameters are reloaded from the frame (base address plus `0x10`) inside inner loops, 4-6 instructions per
   iteration, even in a small row function: not register pressure. Inlined call sites can keep a depth check.

## 6. Edge cases and bug classes

- **Encoding forgeries** (Bleichenbacher's e = 3 forgery, 2006: a verifier that parses the padding and DigestInfo and
  ignores trailing octets accepts a cube root built by hand; BERserk, 2014: DigestInfo length fields in long form;
  python-rsa CVE-2016-1494: padding checked loosely). Re-encoding and comparing the whole EM (§5.6) rejects all of
  them; Wycheproof carries these cases.
- **DigestInfo forms**: absent NULL parameters, wrong OID, a hash of another length, extra octets inside or after the
  DigestInfo: all mismatch the one encoding built.
- **Lengths**: signature of k - 1 or k + 1 octets (a leading zero octet does not make it valid), a modulus with
  leading zero octets (k counts the value), digest lengths off by one, k too short for T (§5.6).
- **Ranges**: s = 0, s = 1, s = n - 1, s = n, s > n with the same length; e = 1, 2, 3, even, negative, 2^31 ± 1,
  2^32 + 1, 2^62 + 1, 2^63 - 1; zero, even, one-word and tiny moduli; moduli whose bit length is not a multiple of 64
  (normalisation shift != 0) and of 8 (PSS emLen = k - 1).
- **Arithmetic corners**: words 0, 1, 2^63, 2^64 - 1 in a, b and n; t[L] = 1 after a pass; t exactly equal to n before
  the final subtraction; the quotient digit at 2^64 - 1 (D3), one and two corrections, the add-back (D6); the
  reciprocal for d = 2^63 and 2^64 - 1.
- **PSS**: trailer other than 0xbc, nonzero leftmost bits of maskedDB, a 0x01 octet one position early or late, a
  nonzero padding octet, salt length other than hLen, emLen < hLen + sLen + 2 with a 2048-bit key and SHA-512 (fits:
  emLen 255 >= 130) and with a tiny modulus (refused).
- **Work bound**: e = 2^63 - 1 at 8192 bits (about 1.6 ms) and odd moduli of 16384 bits and more run to a verdict, no
  abort, no hang.

## 7. Test plan and expected cost

**Tests** (in `std.tls_rsa` unless noted; vectors through `ZONTAN_TLS_VECTORS` as today; all run in every verify):

1. Unit tests per step of §5.2-§5.7: each text of §1's contract table, with the black-box cases of `go_e_check.txt`
   carried inline (the 2048-bit keys and signatures for e = 2^31 - 1, 2^31 + 1, 2^32 + 1, 2^62 + 1, 2^63 - 1, the
   2049/2055/2056-bit keys with PKCS#1 v1.5 and PSS, the salt 20 and 33 signatures).
2. Wycheproof, both files in the cache: 3,106 PKCS#1 v1.5 and 785 PSS cases (sizes 2048-8192, e = 3 and 65537, SHA-256,
   384 and 512), every verdict as expected.
3. Differential sweeps against Go and `math/big` by digest (`tests/tls/sweep/main.go`, sources §6): new rows
   `rsa_mont` (FIOS products against a·b·R^-1 mod n from `math/big`, edge words of §6 planted in a, b and n, sizes
   2048, 2049-2111, 3072, 4096, 8192), `rsa_div` (s·R mod n, including dividends built so q̂ needs one and two
   corrections and the add-back), `rsa_exp` (s^e mod n for e in {3, 65537, a 31-bit odd word, a 63-bit odd word}) and
   `rsa_verify` (Go's verdicts on seeded keys and signatures; mutated encodings signed with the private exponent by
   `math/big`, so the RSA step is right and only the encoding is wrong). Keys are seeded: primes from the sweep's
   generator through `ProbablyPrime`, so the digests are reproducible. The old `exp_2048/3072/4096` rows feed the
   port's test and leave with it at the switch.
4. A slow independent oracle for the arithmetic: `tools/fieldgen.zt`'s `Nat` (30-bit digits, `nat_divmod`) recomputes
   a few hundred products, divisions and exponentiations in the test and compares (sources §6, "different
   algorithm").
5. Never abort: seeded mutations of moduli (lengths 0 to 1,100 octets, leading zeros, even, one word), exponents
   (extremes of `Int`), digests and signatures give `Ok` or `Err`, never an abort or a hang (tls.md §9). The module
   joins `tools/fuzz.sh`'s TLS list (line 199: optimised, `--no-opt` and the oracle compiler on `ZONTAN_TLS_FUZZ`).
6. Constant-time checker and word check: the two entries of §1 run over `std.tls_rsa`; `tests/golden.sh`'s
   `constant_time_golden` gains the module (IR and x86-64), goldens regenerated at the switch.
7. Mutation adequacy (sources §6): the mutation run over `std.tls_rsa` with the S4/S5 families; survivors classified
   in §8 (equivalent or a test added).
8. Callers, after the switch: `std.tls_cert` (cases, limbo: verdicts unchanged unless a case carries e > 2^31 - 1, then
   recorded), `std.tls` (RFC 8448 replays, recorded flows, BoGo), the live survey once (`tests/tls/live.zt`, opt-in,
   `rsa2048`/`rsa4096`/`rsa8192` hosts).

**Expected cost** (M4 Pro, from part 3's probe). 2048: division 1.45 us + 16 squarings and 1 multiply at 0.83 us
(14.1) = 15.6 us core, plus the reciprocal (about 0.2 us), limb reads and the output (about 0.2 us), the encoding
(PKCS#1: about 0.2 us; PSS: MGF1 over 223 octets and the hash of M', about 1 us): 16.5-18 us. 3072: 33-35 us; 4096:
59-61 us; 8192: 238-242 us. Code: 500-700 lines of Zontan without tests (the port's part is 33 KB of code), 8-14 KB
of code. Build: 0.08-0.12 s.

**Sessions** (large high, fresh each; first handoff `2026-12-01-zontan-s6-impl-1.md`):

1. Arithmetic: limbs, n0', the FIOS multiply and its final subtraction, the reciprocal and the division, the
   exponentiation (§5.2-§5.5); tests 4, the arithmetic rows of test 3 (`rsa_mont`, `rsa_div`, `rsa_exp`) with their
   committed digests; a per-operation bench that reproduces §3's table from the module.
2. PKCS#1 v1.5, PSS and MGF1 (§5.6-§5.7), the contract of §1; tests 1, 2, 5 and `rsa_verify`; the A/B bench beside the
   port and Go on both hosts (`rsa_probe.zt` copy pointed at the new module).
3. Measurements against every bar of §4 on both hosts, code size, build time, peak RSS; levers; the checker entries
   and test 6 run against the module; mutation run (test 7); each miss classified (sources §7.2); §8 written; crypto
   §11 and tls.md updated (module name, exponent range).
4. Switch (not clean room): `lib/std/tls.zt` line 12 splits into `std.tls_crypto (hkdf_extract, hkdf_expand)` and
   `std.tls_rsa (...)`, `lib/std/tls_cert.zt` line 8, the four bench programs; the port's big-integer and RSA code
   deleted from `tls_crypto.zt` (HKDF kept); `tools/embed.zt` (the new entry before `tls_cert` and `tls`) and
   `bin/zontan run tools/embed.zt`, never a hand merge of `compiler/stdlib.zt`; `tests/golden.sh` constant-time modes
   and `tests/tls/expected/constant_time_{ir,x64}.stdout` (lines for deleted functions removed, the new module's
   added); `tests/tls/constant_time.zt` lines 132-134; the sweep's `exp_*` rows; `tools/fuzz.sh` line 199;
   `THIRD_PARTY.md`'s Go row, `tools/third_party_files.txt` line 3, `tools/upstream_sources.txt` line 1 and
   `sh tools/third_party_check.sh`; sources §10.3 row and §10 stage row; tls.md §7 tables; then verify (Ubuntu first),
   `--mac`, x86-64 golden.

## 8. Results

Sessions 1-3 (commits 08dee7d, 19953d3, 7a2206e and session 3's), before the switch. `lib/std/tls_rsa.zt`: 429
non-blank lines of production code (§7 estimated 500-700), 879 of tests.

**Tests** (§7; all pass opt and `--no-opt` with `ZONTAN_TLS_VECTORS` set; `sh tests/golden.sh` 907/0 on macOS):

1. Contract: every text of §1's table in Go's order ("every exponent text"), hand-made signature values and lengths,
   moduli with leading zero octets, zero, even, one-word and tiny moduli. The black-box cases of `go_e_check.txt`
   (§1) are now generated by `tests/tls/rsa_cases/main.go` (deterministic; `go run` prints `fn contract_rows()`): 3
   keys (1024, 1025 and 2048 bits) and 34 signatures signed by Go, verdicts from Go 1.26.5, with odd e from 2^31 + 1
   to 2^63 - 1 mapped from Go's "public exponent too large" to `Ok` (decision 1). This replaces test 3's `rsa_verify`
   sweep row: the inline cases carry Go's verdicts for both schemes, the salt 0/20/33 PSS signatures and the
   1025/1031-bit keys without a sweep digest to keep in step.
2. Wycheproof: 3,106 PKCS#1 v1.5 and 785 PSS cases (plus 17 and 6 malformed rows the test counts), every verdict as
   expected. Under `--no-opt` this test alone takes 6.2 s of the module's 6.4 s (`rt.alloc_class`/`rt.free` from
   `add64` returning a struct, and `mont_mul`); opt 0.6 s for the whole module.
3. Sweeps `rsa_mont` (512 cases), `rsa_div` (256, families planting one and two estimate corrections and the add-back)
   and `rsa_exp` (64, e in {65537, 3, a 31-bit and a 63-bit odd word}): digests from Go's `math/big`
   (`tests/tls/sweep`).
4. The 30-bit-digit oracle (`nat_divmod`'s algorithm, written into the test part) recomputes products, divisions and
   powers for small, edge, 2048, 3072 and odd-length moduli.
5. Never abort: `ZONTAN_TLS_FUZZ=<seed>,<count>` (default 6,120 in every run) mutates moduli, exponents, digests and
   signatures; `Ok` or `Err`, never an abort. The module joins `tools/fuzz.sh`'s TLS list at the switch (§7 item 4).
6. Constant-time checker: `tests/tls/constant_time.zt` mode `rsa` with the two entries of §1 (no secrets,
   `words_only: true`) over `std.tls_rsa`'s IR, arm64 and x86-64 (`tests/golden.sh` modes `constant_time rsa` and
   `rsa_x64`, expected files `tests/tls/expected/constant_time_rsa{,_x64}.stdout`). 15 functions checked, all ok
   after two `Reviewed` entries: `modulus_of` and `times_r_mod` compute `64 - shift` with checked arithmetic, where
   `shift = leading_zeros(word)` lies in [0, 64]. The exponent loop is not flagged: `power_mod` reads e's bits with
   `ushr` and `band` only. The `ir`/`x64` modes still check the port; their goldens change at the switch.
7. Mutation adequacy: `python3 tools/ec_mutants.py --family s6-module` (new family: one change at a time in the
   production part, groups `arith` from `module` and `encoding` from `fn hash_length(`, judged by
   `zontan test std.tls_rsa`; sanity mutant: `negated_inverse` without its negation). First run, before any test was
   added: arith killed 413, stillborn 35, survived 30; encoding killed 170, stillborn 22, survived 15. Final run
   (session 3b, after the tests below; the log kept the first run's kills and stillborns, since tests were only
   added, and re-ran every survivor and every mutant of the changed line 366):

   | Group | Killed | Stillborn | Survived |
   |---|---|---|---|
   | arith | 426 | 35 | 17 |
   | encoding | 177 | 22 | 4 |

   Weak tests the survivors found, now fixed: no Montgomery product landed on n before the final subtraction
   (`at_least`'s final `true` -> `false`; planted a·b = n, one and two words); the second correction of the 2-by-1
   digit, the 3-by-2 refinement's low product and its second round were never exact-checked (`divide_2by1` and
   `estimated_digit` against the oracle on planted words); no `s·R mod n` case added back at the last digit with a
   shift, or let the third dividend word decide; no key sat on a length edge (keys and signatures from Python's
   `pow`: PKCS#1 v1.5 at k = tLen + 11 verifies and at tLen + 10 refuses, PSS at emLen = 2h + 2 verifies and at
   2h + 1 refuses, an odd top octet at emBits = 8·emLen, modulus bits 2 mod 8); `counter_octets` above one octet.
   `opened_signature`'s `size < 2` was dead (both callers need k >= 62 octets first, so size >= 8): deleted.

   Every remaining survivor is classified; none is a wrong output a test could observe:

   - Equivalent: `words_of` `end - 8 > from` / `end - 9 >= from` (the byte loop builds the same word);
     `octets_of` buffer `9 * size` (the slice ignores the tail); `negated_inverse` 5 or 7 rounds (the start is
     right to 3 bits and each round doubles, so 5 reach 96); `reciprocal`'s start `quotient = 1` (shifted out) and
     its `low` shift deleted or by 0 (ones shift in either way); `shifted_left`/`dividend_of` `prior = 1` when
     shift = 0 (unread); `mont_mul`'s carry-in 1 to `m·n0 + p` (the low word is 0 by the choice of m, so the carry
     is the same); `dividend_of`'s `u[2 * size]` deleted (never read: x < n leaves it 0 anyway); `times_r_mod`
     starting at j = size (one more digit, which is 0, within the scratch); `power_mod` scratch 2·size + 1 or more
     (2·size + 1 words is what the division touches); `mgf1_unmasked` `<=` (one more round over zero octets).
   - `opened_signature`'s `s >= n` refusal deleted: power_mod then runs on s >= n, `times_r_mod`'s precondition
     x < n breaks (the top digit overflows) and the encoding check refuses; tested with a valid s plus n, which the
     mutant also refuses. Kept for Go's order of checks.
   - `pkcs1v15_encoded`'s `out[0] = 0` deleted (or moved to `out[1]`): `new_str` does not clear its memory, so the
     octet is whatever the heap held; it held 0 in every run, and a block of the same size dirtied just before
     the call did not reach this allocation. No deterministic test can aim the allocator; the write stays.

**Bars (§4).** A/B in one run per host: port = `std.tls_crypto` (main 22a9a54's code), new = `std.tls_rsa`, Go 1.26.5
and Go `-tags purego`; N = 2,000, best of 3, microseconds per verify (Wycheproof's first valid case per group).

| Row | macOS port / new / Go / purego | container port / new / Go / purego | new ÷ gate, macOS / container |
|---|---|---|---|
| PKCS#1 2048 | 41.8-42.6 / 16.0-16.3 / 21.8-22.0 / 26.0-26.6 | 40.2 / 16.0-16.2 / 22.2-22.4 / 26.2-26.4 | 0.63x / 0.62x purego (0.75x / 0.73x Go) |
| PKCS#1 3072 | 84.8-89.5 / 33.7-34.0 / 59.1-60.0 / 61.6-61.8 | 82.8-83.1 / 33.8-34.0 / 61.2-61.5 / 61.1-61.7 | 0.58x / 0.56x Go |
| PKCS#1 4096 | 145-151 / 58.3-58.9 / 104-105 / 105-108 | 141.5-141.7 / 65.5-66.7 / 107.0-108.6 / 106.7-108.4 | 0.57x / 0.62x Go |
| PKCS#1 8192 | 576-583 / 237-244 / 451-462 / 453-459 | 610-618 / 238.2-239.6 / 451.9-462.8 / 452.1-454.1 | 0.54x / 0.53x Go |
| PSS 2048 | 41.3-41.9 / 16.4-16.8 / 22.7 / 27.2-27.8 | 40.8-41.2 / 16.5-16.8 / 22.7-23.0 / 27.7-27.8 | 0.62x / 0.61x purego (0.74x / 0.74x Go) |
| PSS 3072 | 85.4 / 34.9-35.3 / 61.1 / 62.1 | 83.8 / 34.9-35.2 / 61.8 / 63.4 | 0.58x / 0.57x Go |
| PSS 4096 | 145-149 / 60.0-60.8 / 106-109 / 108-110 | 142.6-143.1 / 65.8-66.2 / 107.7-108.4 / 109.4-111.9 | 0.57x / 0.62x Go |
| e = 3, 2048 | 19.4 / 3.5 / 10.3 / 12.3 | 19.1-19.2 / 3.5 / 10.5-10.7 / 12.4-12.5 | 0.29x / 0.28x purego |
| e = 3, 3072 | 40 / 7.1-7.3 / 29.3 / 28.6-28.9 | 39.0 / 7.1-7.3 / 28.7-29.8 / 29.6-30.0 | 0.25x / 0.25x Go |

Every time bar is met on both hosts (worst new over best gate: 0.53-0.63x, e = 3 rows 0.25-0.29x), 2.1-5.5x faster
than the port; no lever was
needed. macOS: M4 Pro, nice 10, load 4.5-6.6 (log `~/.cache/zontan-native/rsa-bench/ab1.txt`). Container: alpine 3.20
on Colima, cross-built (`--target linux-arm64`, `GOOS=linux GOARCH=arm64 CGO_ENABLED=0`), under the Docker lock, VM
load 2.4 at the end. 4096 runs 12% slower in the container than on macOS for the new code only (65.5 vs 58.3 us);
the port and Go do not move, so the difference is the new code's, not the host's; left as it is, the bar holds.

| Bar | Target | Result | |
|---|---|---|---|
| Peak RSS of the bench binary (`RSA_BENCH_N=500`, one round, `/usr/bin/time -l`, macOS) | <= the port | new 8.12-8.14 MiB, port 8.16-8.22, Go 13.05, purego 12.69 | met |
| Code size of the RSA part (`rsa_size.zt` pointed at `std.tls_rsa`, with minus without, stripped) | below the port | `.text` 26,856 B on linux-arm64 and `__text` 26,856 B on macOS, port 33,384 B on both; macOS `__TEXT` segments differ by 32,768 B for both (two 16 KB pages) | met (§7 estimated 8-14 KB) |
| Build, program level (`size_with.zt` minus `size_without.zt`, mean CPU of 20 builds) | no worse than the port | new 0.155 s, port 0.155 s (without RSA 0.138 s) | met |
| Build, `bin/zontan build --test std.tls_rsa` (mean CPU of 20 builds, macOS) | below the port's `--test std.tls_crypto` (0.17 s in §4, 0.18 s in this run) | 0.216 s | **missed**, 1.19x |
| Allocations | §4's list | not measured: Zontan has no allocation counter | open |
| Wycheproof | every verdict | every verdict, both files | met |

**The build miss** (sources §7.2 class 1, std shape; not fixed). The module's code builds as fast as the port's
(program level above). The difference is the test part: 810 lines that the port has no counterpart for (the 30-bit
oracle, the sweep generators, the 34 Go-signed cases, the never-abort fuzzer). Builds of the module cut after each
test, mean CPU of 20: code with no test reachable 0.11 s, the sweep test (which reaches the code) 0.15-0.16 s, the
oracle tests 0.17 s, Wycheproof 0.20 s, the rest 0.21-0.23 s. Under `--no-opt` the full module and the port build in
the same 0.16 s wall, so the optimiser spends about twice as long on the test part as on the port's tests. Fixing
it means fewer tests or a faster optimiser; neither is worth it for a test build, which no agent program pays.
§4's estimate (0.08-0.12 s) counted the code only.


**The switch** (session 4, §7 item 4, 2026-12-01). `std.tls` and `std.tls_cert` import `std.tls_rsa`; so do the four
bench programs (`rsa_probe.zt`, `rsa_size.zt`, `x509_probe.zt`, `x509_size.zt`). `lib/std/tls_crypto.zt` keeps HKDF and
its RFC 5869 test (74 lines, was 1,165). The port's gated bench test moved to `std.tls_rsa` with the same three
samples and output lines, so `bench/perf/inside.py` reads its RSA rows from `std.tls_rsa`. `tools/embed.zt` embeds the
module after `tls_crypto`; `tools/fuzz.sh` fuzzes `std.tls_rsa` in place of `std.tls_crypto`; the constant-time
goldens `rsa`/`rsa_x64` run on the embedded module, `ir`/`x64` lost the port's 37 lines each and nothing else; the
checker's port-only reviewed uses are gone; the sweep's `exp_*` rows and `expCase` are deleted; the Go row of
`THIRD_PARTY.md`, the allowlist and `tools/upstream_sources.txt` no longer carry bigmod and RSA (`third_party ok`).
Before verify: `std.tls_rsa` 17/0, `std.tls_crypto` 1/0, `std.tls_cert` 19/0, `std.tls` 42/0 on macOS.
