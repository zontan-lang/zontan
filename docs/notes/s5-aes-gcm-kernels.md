# Note: AES-GCM arm64 kernels (stage S5)

Stage S5 of [sources](../sources.md) §10. Written 2026-12-01 by the note session (three sessions, branch `s5`, from main
a525a52). Implementation sessions read this note, the sources of §2 and Zontan's own code; they never open the material
listed under "Not opened".

**Up front (sources §7.3).** The trigger fires for no optional kernel: on 2026-12-01 every tls.md §8 handshake row is
met on both hosts (client CPU 0.53-0.66x Go), the HelloRetryRequest P-256 handshake is 0.97x CPU on macOS and 0.79x in
the container (recorded, no gate), and ChaCha20 runs only where AES-GCM is not negotiated. So S5 writes the AES-GCM
kernels only; no P-256 field kernel and no NEON ChaCha20. **One program-level row is missed before S5**: TLS 1.2 upload
of 1 GB in the Linux container is 1.27-1.31x Go (target <= 1.2x; two runs), while TLS 1.3 upload is 0.91-0.99x and
macOS TLS 1.2 upload is 0.96x. Zontan's time is the same for both versions (0.36-0.37 s); Go's TLS 1.2 upload is faster
than its own TLS 1.3 upload (0.28-0.29 s vs 0.36-0.40 s). AES-GCM is about 0.1 s of Zontan's 0.36 s and the same for
both versions, so the profile is not expected to name this component; §4 says how the row gates S5.

## 1. Scope and API

New kernels replace the AES-GCM arm64 kernels ported from Go's assembly: `compiler/aead_kernels.zt` and its `std.native`
signatures `gcm_aes_setup`, `gcm_aes_data`, `gcm_aes_enc`, `gcm_aes_dec`, `gcm_aes_finish`, plus `expand_key_asm` and
`encrypt_block_asm` (no caller in std: deleted by the switch). The only caller is S4's dispatch in
`lib/std/tls_cipher.zt` (`kernel_start`, `kernel_crypt`, `kernel_seal`, `kernel_open`, lines 1245-1300), reached from
`aes_gcm_seal_with` and `aes_gcm_open_with`, which check key, nonce and length sizes and call `hold_dit()` first.
`std.crypto` and `std.tls` keep their signatures; nothing outside `tls_cipher` changes.

New `std.native` signatures (names checked free of collisions in `compiler/`, `lib/` and `tests/tls/` on 2026-12-01,
the port file and `compiler/stdlib.zt` excluded from the grep):

```
pub fn gcm_kernel_seal(key: Bytes, nonce: Bytes, aad: Bytes, src: Bytes, src_at: Int, len: Int, dst: Bytes, dst_at: Int) -> Unit {}
pub fn gcm_kernel_open(key: Bytes, nonce: Bytes, aad: Bytes, src: Bytes, src_at: Int, len: Int, dst: Bytes, dst_at: Int) -> Int {}
```

- `key` is 16 or 32 bytes (rounds from `key.len()`: 10 or 14); `nonce` is 12 bytes; `aad` any length; `len` >= 0 is
  the plaintext (seal) or ciphertext (open) length, without the tag. The caller has checked all of these and
  `len <= (2^32 - 2) x 16`.
- Seal reads `src[src_at, src_at + len)`, writes the ciphertext to `dst[dst_at, dst_at + len)` and the tag to
  `dst[dst_at + len, dst_at + len + 16)`. Open reads the ciphertext from `src[src_at, src_at + len)` and the received
  tag from `src[src_at + len, + 16)`, writes the plaintext to `dst[dst_at, dst_at + len)` and returns 1 when the tags
  match, else 0. Neither reads nor writes a byte outside those ranges (the port reads and writes up to 15 bytes past the
  last full block, `docs/notes/native-audit.md` line 58).
- `src` and `dst` name the same range (in place: `aes_gcm_seal_in_place`) or disjoint ranges; partial overlap is not
  supported and no caller produces it.
- Open writes plaintext before it knows the verdict; `kernel_open` allocates `dst` fresh and drops it on 0, so no
  plaintext is released on failure (the same order as today's dispatch).
- One kernel call per operation. Scratch (H powers, E_K(J0), partial blocks, round keys the registers cannot hold)
  lives in the kernel's own stack frame (§5.5): no state argument, no allocation besides the caller's output.

Why not a start/seal/finish split like the port's: the API takes the key on every call, so a split buys two calls and a
heap state per call for nothing; the port's five-call split mirrors Go's assembly functions, whose structure is never
taken (sources §2). A per-connection key state for TLS is a later lever (records are 16 KiB, setup is about 3% of one).

**Data classes.** Secret: key, round keys, H and its powers, E_K(J0), keystream, plaintext, the GHASH accumulator and
the computed tag in open (until the comparison). Public: nonce, AAD, lengths, ciphertext, the received tag, the seal
tag once written, the open verdict. Control flow and addresses depend on lengths and offsets only.

## 2. Sources

Read in the note sessions (PDFs and reports in `2026-12-01-zontan-s5-probes/`, not committed):

- Arm A-profile A64 ISA, DDI 0602 release 2026-09, and the Arm ARM DDI 0487 M.d (M.b cross-checked), through Arm's
  documentation-service pages (developer.arm.com refused the fetch): AESE, AESMC, AESD, AESIMC; PMULL and PMULL2
  (1Q form, FEAT_PMULL); RBIT, EXT, REV32, REV64, TBL, DUP, INS, UMOV, MOVI, EOR3; C5.2.4 "DIT" and B1.5.6 "About
  PSTATE.DIT"; D24.2.83 ID_AA64ISAR0_EL1 and D24.2.92 ID_AA64PFR0_EL1. Read by a reader agent; report
  `reader-arm-arm.md` (facts in §5.7). Fixed instruction words in that report were computed from Arm's bit diagrams,
  not assembled: each is checked as §5.7 says.
- Gouvêa and López, "Implementing GCM on ARMv8" (KRYPTUS and Unicamp; CT-RSA 2015 per the authors' download page, the
  text itself gives no venue): §2.1-§2.2 (PMULL, AES instructions), §3, §4.1-§4.5 (multiplication, reflection,
  reduction and lazy reduction, AES and its key schedule, GCM), §5 Table 2. Read by a reader agent for prose, formulas
  and measurements; report `reader-gouvea-lopez.md`.
- Gueron and Kounavis, "Intel Carry-Less Multiplication Instruction and its Usage for Computing the GCM Mode", Intel
  323640-002 revision 2.02 (April 2014): the reflection section (Eq. 27, Algorithms 4 and 5), Algorithms 1-2
  (schoolbook, Karatsuba), Algorithm 3 and linear folding (Eq. 33-34, Algorithms 6-9), aggregated reduction (credited
  to Jankowski and Laurent), Table 1, the GF(2^128) test vectors. Read by a reader agent; report
  `reader-intel-clmul.md`. A second download (`kib-323640-002-unverified.pdf`) has the same text.
- Arm Cortex-A78AE Software Optimization Guide, issue 6.0 (PJDOC-466751330-14665), read directly: Table 3-35 (AESE,
  AESMC latency 2 and two per cycle; PMULL 64x64 latency 2, one per cycle on V0; EOR, EXT, REV, RBIT, TBL latency 2),
  §4.7 (interleave at least four AES blocks; dependent AESE/AESMC pairs adjacent with the same destination), §4.14
  (AESE+AESMC and AESD+AESIMC fusion). §4.7's four-block illustration was seen; the design follows the guide's stated
  rules and transcribes nothing.
- Dougall Johnson's Apple Firestorm measurements, https://dougallj.github.io/applecpu/firestorm.html and
  firestorm-simd.html (measurement tables, no code): four SIMD units run AESE, AESMC, PMULL, EOR, EXT, RBIT, REV; AESE
  latency 3, AESMC 2, a fused AESE+AESMC pair 3; AESE+EOR and PMULL+EOR fuse; about 12 independent operations in flight
  saturate the core; three Q loads per cycle. M4 Pro is newer than M1: every number here is to measure, not assume.
  Apple's own optimization guide sits behind a developer login (not read).
- NIST SP 800-38D §6.1-§6.5 (inc32, multiplication, GHASH, GCTR), §7.1-§7.2, Appendix B; FIPS 197 update 1 §5.1
  (SubBytes, ShiftRows, MixColumns, AddRoundKey), §5.2 (KeyExpansion, Rcon), Appendices A-C (as S4's note §2).
- Zontan: `docs/sources.md`, `docs/notes/s4-aead-x25519.md`, `docs/notes/aead.md` §7 and §9, `docs/tls.md` §5 and §8,
  `docs/bytes.md` (Layout), `docs/notes/native-audit.md` lines 30-58, `lib/native.zt` lines 69 and 87-93,
  `lib/std/tls_cipher.zt` (S4's dispatch), `compiler/codegen.zt` (kernel emission 565-570, dispatch 6111,
  `aead_kernel_code` 6957-6980, `kernel_bits_code`), `compiler/rt.zt` `box_inline`, `compiler/arm64.zt` (encoder
  names), `bench/perf/README.md` "TLS connections", `bench/perf/aead/*`.

**Reader-agent rule.** The two papers hold code listings (G-L Appendix A; the white paper's Figures 2-21). Nobody in
this stage read them: the reader agents were told to skip them and reported prose, formulas, operation counts and
measurements only. Implementation sessions read the reports and the papers' prose sections named above, never the
listings.

Not opened, by anyone in this stage: `compiler/aead_kernels.zt`, `compiler/stdlib.zt`, `bootstrap/`,
`docs/notes/native-audit/std-tls-crypto.md`, `docs/notes/native-audit/std-crypto-json-sandbox.md`; Go's `crypto/aes`,
`crypto/cipher`, `crypto/internal/fips140/aes` and `.../aes/gcm` (assembly included), `x/crypto`; BoringSSL, aws-lc,
OpenSSL (perlasm included), ring, RustCrypto, Linux `arch/arm64/crypto`; LLVM, GCC, binutils and QEMU sources; the
G-L authors' code repository (`conradoplg/authenc`). Upstream code ran only as binaries: Go through
`2026-12-01-zontan-s5-probes/gobench`, `openssl speed` (S4's run), clang as an assembler (black box,
§5.7), and today's port through std.crypto's public functions. Part 1 listed file names with `grep -rl`; no content of
the port was printed.

## 3. Survey and choice

Speeds are black-box runs on the M4 Pro (§4); algorithms come from the papers, never from code.

| Part | Options | Pick | Why |
|---|---|---|---|
| GHASH bit order | (a) byte-reverse the block and work reflected, shift-by-one + Algorithm 5 (Gueron-Kounavis approach B; G-L on AArch32); (b) reflect each input with a nibble table (approach A); (c) RBIT per byte, natural domain (G-L on AArch64, §4.2) | (c) | one RBIT per block (latency 2, any SIMD unit); afterwards a little-endian 128-bit value is the polynomial with x^0 in bit 0, so the multiply is plain and the reduction constant is 0x87; H once, the tag once |
| 128 x 128 multiply | schoolbook, 4 PMULL (G-L AArch64); Karatsuba, 3 PMULL + operand sums (G-L AArch32, Intel Algorithm 2) | schoolbook; Karatsuba measured as a lever | with swapped copies of the powers precomputed, schoolbook needs no EXT on the data: PMULL/PMULL2 against H^k give the outer products, against swap(H^k) the cross products; Karatsuba saves one PMULL but adds an EXT and an EOR per block for the data's half-sum. All four SIMD units run PMULL on Firestorm, so instruction count decides |
| Reduction mod x^128 + x^7 + x^2 + x + 1 | two PMULL folds by 0x87 (G-L §4.3; Intel linear folding, Algorithms 6-9); shifts and XORs (Intel Algorithm 4: 6 shifts + 7 XORs) | PMULL folds; Algorithm 4 measured | about 2 PMULL + 4 EXT/EOR against 13 operations, once per 8 blocks either way |
| Aggregation | per block (Horner); 4 blocks (Jankowski-Laurent, Intel: 1.33-1.44x); 8 blocks (G-L) | 8 | one reduction per 128 bytes; powers H^1..H^8 computed per call, only as many as the message needs |
| AES rounds | 2 blocks interleaved (G-L); >= 4 (A78AE §4.7); 8 | 8, AESE+AESMC adjacent on one register | Firestorm needs about 12 independent operations in flight; 8 blocks plus the GHASH chain supply them |
| CTR and GHASH | sequential passes (G-L: "believed slower", untested); one pass, interleaved | interleaved; sequential measured | the ciphertext is read once and the SIMD units see AES and PMULL work side by side |
| Key schedule | scalar S-box table (secret-indexed loads: no); bitsliced reference (slow); AESE with a zero round key as S-box (G-L §4.4) | AESE zero key, in vector registers | constant time, about 7-10 cycles of latency per round key (§7) |
| Counter | per-block GPR increment and insert; vector `ADD .4S` on the counter in REV32 form | vector | exact inc32 (32-bit lanes wrap without a carry into the nonce), no GPR-to-vector moves |

Implementations surveyed by speed only (black box): Go 1.26 std (AES-128-GCM 16 MiB 10.3 GB/s on macOS), OpenSSL
4.1.0 (`openssl speed` 16 KiB: AES-128-GCM 10.5 GB/s, AES-256-GCM 8.8 GB/s; S4 note §4). BoringSSL, aws-lc, ring and
RustCrypto were not run (no std-only Go or Rust comparison needs them; ceilings only). No algorithm here is new: every
pick is in G-L, the white paper, FIPS 197 or SP 800-38D (sources §3 rule 3); interleaving is scheduling.

## 4. Bars and ceilings

Go's AES-GCM uses arm64 assembly, so the gated baseline is Go's std with its assembly (sources §7.1); S5 merges at
<= 1.0x Go's std, or below it with a Missed bars row (sources §7.2, both S5 exceptions).

Baselines, 2026-12-01 13:40-13:48, M4 Pro, load 1.8-3.5, `nice -n 10`, best of two rounds, ns per call, seal / open
(raw: `2026-12-01-zontan-s5-probes/baselines.txt`). "Go cached" reuses one AEAD; "Go keyed" runs
`aes.NewCipher` + `cipher.NewGCM` + the operation per call; "port" is today's kernels through std.crypto
`aes_gcm_seal_with_nonce` / `aes_gcm_open` (key setup per call, as every Zontan call); "ctr" is the Linux arm64
container:

| Row | Go cached mac | Go keyed mac | port mac | Go cached ctr | Go keyed ctr | port ctr |
|---|---|---|---|---|---|---|
| AES-128 64 B | 38 / 41 | 178 / 179 | 84 / 86 | 93 / 85 | 268 / 243 | 107 / 115 |
| AES-128 1 KiB | 120 / 117 | 258 / 249 | 171 / 165 | 164 / 160 | 325 / 317 | 188 / 184 |
| AES-128 16 KiB | 1,607 / 1,551 | 1,734 / 1,663 | 1,657 / 1,582 | 1,730 / 1,670 | 1,899 / 1,817 | 1,737 / 1,686 |
| AES-128 64 KiB | 6,401 / 6,112 | 6,563 / 6,279 | 6,382 / 6,090 | 6,795 / 6,527 | 7,000 / 6,744 | 6,822 / 6,437 |
| AES-128 16 MiB (ms) | 1.633 / 1.550 | 1.660 / 1.592 | 1.670 / 1.549 | 1.734 / 1.670 | 1.750 / 1.682 | 1.730 / 1.662 |
| AES-256 64 B | 40 / 42 | 190 / 199 | 94 / 92 | 88 / 81 | 259 / 274 | 108 / 117 |
| AES-256 1 KiB | 135 / 132 | 278 / 287 | 188 / 186 | 182 / 177 | 357 / 358 | 202 / 204 |
| AES-256 16 KiB | 1,900 / 1,813 | 2,066 / 1,936 | 1,984 / 1,859 | 2,035 / 1,905 | 2,196 / 2,080 | 2,024 / 1,948 |
| AES-256 64 KiB | 7,621 / 7,190 | 7,742 / 7,297 | 7,422 / 7,144 | 7,877 / 7,458 | 8,081 / 7,715 | 7,863 / 7,558 |
| AES-256 16 MiB (ms) | 1.938 / 1.819 | 1.969 / 1.817 | 1.900 / 1.813 | 2.025 / 1.935 | 2.038 / 1.943 | 2.007 / 1.945 |

Also measured: Go setup (NewCipher + NewGCM) 142 / 155 ns (AES-128 / 256) macOS, 184 / 195 container; Go one block 7 / 9
ns; GMAC of 16 MiB AAD: Go 1.323 ms macOS (12.7 GB/s), 1.357 container, port 1.320 / 1.358; CTR alone 16 MiB: Go
AES-128 1.180 ms (14.2 GB/s) macOS, 1.425 container, AES-256 1.512 / 1.709; Go AES-256 `NewGCMWithRandomNonce`
(aead.md's API baseline, cached) 64 B 247 / 71, 1 KiB 329 / 150, 16 KiB 2,096 / 1,773 macOS, 332 / 82, 422 / 179,
2,250 / 1,917 container. Go purego rows are in the raw file (not gated: Go's std has the assembly).

Ceiling (recorded): OpenSSL 4.1.0 macOS, 16 KiB: AES-128-GCM 10,521 MB/s, AES-256-GCM 8,839 MB/s.

| Bar | Target | Port today | Estimate (§7) | S5 result (§8) |
|---|---|---|---|---|
| G1: AES-128 and AES-256, seal and open, 64 B, 1 KiB, 16 KiB, 64 KiB, 16 MiB, per call with setup | <= 1.0x Go keyed, both hosts | 0.40-1.01x (16 MiB AES-128 seal macOS 1.006x) | 0.25-0.85x | met: 0.20-0.98x, worst AES-128 16 MiB open container |
| G2: same, 16 KiB and up | <= 1.0x Go cached, both hosts | 0.97-1.04x (16 KiB macOS 1.02-1.04x) | 0.8-1.0x | met: 0.90-0.97x, worst 0.97 |
| G3: aead.md API rows, AES-256 1 KiB, 64 KiB, 16 MiB, std.crypto `aes_gcm_seal` / `aes_gcm_open` | <= 1.0x Go `NewGCMWithRandomNonce` | 1 KiB open 186 vs 150 macOS (1.24x), 204 vs 179 container (1.14x); seal 0.92x (aead.md §9) | 1 KiB open 150-180 ns: the row at risk | met: 0.70-0.98x, 1 KiB open 0.95x mac / 0.92x ctr |
| 64 B and 1 KiB vs Go cached | recorded, not gated | 1.1-2.4x | 1.1-1.6x | macOS 1.07-1.30x, container 0.62-0.91x |
| Ratio to the port, every row | recorded | 1.0 | | 0.45-0.97 |
| tls.md §8 download and upload, both versions, both hosts | <= 1.2x Go; the container TLS 1.2 upload row (1.27-1.31x before S5): no worse than main | see below | | met except container TLS 1.2 upload 1.22x (was 1.27-1.31x: no worse than main; not S5) |
| Memory | no allocation per block; per call one output buffer, peak <= the port | port: five buffers + an AAD copy + tail blocks per call | | met: peak RSS <= port on macOS, equal on the container |
| Code size | stripped `bench/perf/aead` and https binaries below the port's | aead 201,416 / https 1,728,088 B macOS; 196,960 / 1,245,528 B linux-arm64 | | met: stripped aead 201,328 / https 1,728,000 B macOS; linux-arm64 = port |
| Build time | `zontan build --test std.tls_cipher` and the compiler self-build not above the port's | 0.19 s / 5.61 s macOS, best of 3 | | met: 0.19-0.20 s; self-build equal to main |

Why these rows. G1 compares like with like (S4 note §4): every Zontan call expands the key, so Go pays its setup too.
G2 holds the bulk rate to Go's cached rate where setup is under 3% of the call. 64 B and 1 KiB against Go cached are
not gated: the setup alone (key expansion, H, E_K(J0), powers) is 35-45 ns and std's API takes the key per call; a
cached-key form is a std API question, not S5's. G3 stays as aead.md approved it: 1 KiB open is the row at risk; if it
misses it merges with a Missed bars row classified as std shape (key per call), with the setup share measured. G3's 64
KiB and 16 MiB rows are G2 in practice (the random nonce is amortised); session 2 measures them through std.crypto.

**The container TLS 1.2 upload row.** It is missed on main before any S5 code, and AES-GCM is about the same share in
both TLS versions, whose Zontan times are equal. So the row gates S5 as "no worse than main", and session 3 profiles it
(Zontan and Go, `perf` in the container) and classifies it: if the profile names AES-GCM, S5 owns it; otherwise it
becomes a Missed bars row or a handoff of its own, not an S5 blocker.

Program-level runs (`--scenarios tls_handshake,https --langs zt,go`, best of 3; macOS `python3 bench/perf/inside.py`,
container `bin/zontan run bench/perf/resources.zt ... --skip-selfbuild`; raw: `tls-mac-results.json`,
`tls-container-run.txt`, `tls-container-https-2.txt` in the probe directory), Zontan / Go:

| Row | macOS | container |
|---|---|---|
| handshake CPU ms, ecdsa-chain / rsa-chain | 0.412 / 0.715 (0.58x), 0.265 / 0.410 (0.65x) | 0.407 / 0.771 (0.53x), 0.269 / 0.458 (0.59x) |
| handshake CPU, tls12 / tls12-rsa | 0.59x / 0.66x | 0.53x / 0.57x |
| handshake CPU, p256 (HelloRetryRequest; no gate) | 0.370 / 0.380 (0.97x) | 0.367 / 0.463 (0.79x) |
| 1,000 gets, wall | 0.41 / 0.65 s (0.63x) | 0.44 / 0.92 s (0.43-0.47x) |
| download 1 GB, wall / cpu | 0.94x / 0.83x | 0.95-0.97x / 0.87-0.95x |
| TLS 1.2 download 1 GB | 0.98x / 0.83x | 0.98-0.99x / 0.95-0.96x |
| upload 1 GB | 0.34 / 0.38 s (0.91x) | 0.35-0.36 / 0.36-0.40 s (0.91-0.99x) |
| TLS 1.2 upload 1 GB | 0.96x | 0.37 / 0.28-0.29 s (1.27-1.31x): missed |
| client peak | 3 MB vs 12-19 | 1-4 MB vs 3-9 |

## 5. Design

### 5.1 Contract and codegen (Zontan's own code)

- New emitters in `compiler/gcm_kernels.zt` (clean room), beside the port until the switch: the names the codegen
  needs (`is_gcm_kernel`, `gcm_kernel_names`, `emit_gcm_kernel`, or one shared table with the hash kernels), labels
  `rt.gcm_kernel_seal` and `rt.gcm_kernel_open`. `compiler/` stays `Bytes`-free (wasm seed); the emitters work on
  `Int` and `List[Int]` as the rest of the compiler does.
- `aead_kernel_code` stores `ZR` as the result: `gcm_kernel_open` needs x0 stored (`st(mut fg, 0, result)`).
- Inline `Bytes`: a value of at most 7 bytes lives in the pointer word (bit 63 tag, `docs/bytes.md` Layout).
  `short_input_argument` boxes one argument today; here `aad` (the TLS 1.3 header is 5 bytes) and a short seal `src`
  can both be inline, so the codegen boxes every read-only `Bytes` argument that can be inline, each into its own
  slot (`compiler/rt.zt` `box_inline` takes the slot). `key` (16 or 32), `nonce` (12) and the open `src` (at least the
  16-byte tag) are never inline; `dst` is a `new_str` buffer, a heap object, and the kernel writes it. No
  `takes_offsets`: the kernels add `src_at` and `dst_at` themselves.
- Lengths come from the objects (length word at +8, data at +16). The kernel is a leaf: no call, no safepoint poll
  (as the port; a 16 MiB call runs about 1.7 ms).
- Register rules for an `rt.` kernel (session 1, read from `compiler/regalloc.zt` and `calls_code` in `codegen.zt`): a
  kernel builtin counts as a call, so the allocator keeps nothing live in x0-x8, v0-v7 or v16-v31 across it. The kernel
  may clobber x0-x17, v0-v7 and v16-v31. It must keep x18 (macOS platform register), x19-x28 (x19-x27 hold values
  across calls), x29, x30 (a leaf: `ret` uses it) and the low 64 bits of v8-v15 (d8-d15 hold floats across calls), so
  seal and open save d8-d15 in their frame before using v8-v15. A frame under 16 KiB needs no stack check
  (`UNCHECKED_FRAME_BYTES`, guard 64 KiB).
- Boxing: the codegen has two 24-byte box slots (`rt.box_a`, `rt.box_b`); seal boxes `aad` into the first and `src`
  into the second, open boxes `aad` only (`gcm_inline_arguments`).

### 5.2 AES (FIPS 197 §5.1; Arm ARM AESE, AESMC)

- Block bytes load little-endian into a vector (byte 0 in bits 7:0), which is FIPS 197's `in[r + 4c]` in the state
  layout AESE uses; round key j is the 16 bytes w[4j..4j+3] in order. No byte reversal for AES.
- A round is `AESE v, k_i` then `AESMC v, v` on the same register, adjacent (fusion: A78AE §4.14, Firestorm). With Nr
  rounds: Nr - 1 fused pairs, then `AESE v, k_{Nr-1}` and `EOR` with k_Nr (AESE+EOR also fuse on Firestorm).
- Data path: the plaintext block XOR k_Nr is computed off the critical path, so the last step is one EOR into it.
- 8 counter blocks per batch, in round-major order (round i of blocks 0..7, then round i + 1), so each block's chain
  has 7 independent pairs between its steps.

### 5.3 Key expansion in vector registers (FIPS 197 §5.2; G-L §4.4)

- Words as 32-bit lanes of a round-key register: lane k holds w[4j + k]. The step needs SubWord(RotWord(w[i-1])) xor
  Rcon broadcast to four lanes: `TBL` with a constant index vector (bytes 13, 14, 15, 12 repeated) rotates lane 3 and
  broadcasts it; `AESE` with a zero round key on four equal columns is SubWord (ShiftRows moves nothing when the
  columns are equal; SubBytes is bytewise, so RotWord and SubWord commute); `EOR` with Rcon in byte 0 of each lane.
- The four new words are prefix XORs of the previous key (w[i] = w[i-4] xor w[i-1]): two levels of `EXT` from a zero
  register (shift up by one, then two lanes) and `EOR`, then `EOR` with the broadcast term.
- AES-256: round keys 0 and 1 are the key; then alternate the step above (on the previous key, against the key two
  back) with SubWord only (index bytes 12..15 repeated, no Rcon) every second group, FIPS 197 §5.2's `i mod Nk = 4`.
- Rcon values come from `xtime` at codegen time (sources §2: computed by our own code), never a written table; FIPS 197
  Appendix A's expansions are the check.
- E_K(0^128) = H and E_K(J0) start as soon as round key 0 exists and take one round per new key, so both finish a few
  cycles after the schedule.

### 5.4 GHASH (SP 800-38D §6.3-§6.4)

- **Representation.** `RBIT .16B` reverses the bits of each byte; then a little-endian load of a block puts the
  coefficient of x^p in bit p (SP 800-38D's leftmost bit is x^0). Every GHASH input block (AAD, ciphertext, length
  block) gets one RBIT; H gets one at setup; the final S gets one before the tag XOR. G-L §4.2 uses this route on
  AArch64; the white paper's vectors (`reader-intel-clmul.md` item 2, natural-domain pair) check the multiply alone.
- **Multiply** (schoolbook): for a = a1:a0 and b = b1:b0 (64-bit halves) the 256-bit product is a0b0 + (a0b1 + a1b0)
  x^64 + a1b1 x^128. `PMULL` (low halves) and `PMULL2` (high halves) against H^k give a0b0 and a1b1; against swap(H^k)
  (halves exchanged, precomputed) they give a0b1 and a1b0. Three accumulators (low, middle, high) collect a whole
  batch; PMULL+EOR fuse on Firestorm when the EOR targets the product's register.
- **Reduction** (x^128 = x^7 + x^2 + x + 1, constant 0x87): fold the middle into low and high with `EXT` by 8 and EOR;
  then with the product as words p3:p2:p1:p0, PMULL(p3, 0x87) XORs into p2:p1, and PMULL(p2', 0x87) XORs into p1:p0.
  Each product is at most 71 bits, so two folds always finish (G-L §4.3). Alternative measured: Intel Algorithm 4.
- **Aggregation.** A batch of m <= 8 blocks X_1..X_m with accumulator Y: Y' = (Y xor X_1) H^m + X_2 H^(m-1) + ... +
  X_m H, one reduction. The GHASH stream is AAD || pad || C || pad || lengths; batches may cross the AAD/C boundary and
  the last batch takes the length block when it has room, so a TLS record of n data blocks costs ceil((n + 2) / 8)
  reductions.
- **Powers.** H^1..H^min(8, stream blocks) per call: H^2, then H^3 and H^4, then H^5..H^8 (depth 3, 7 multiplies),
  and swap(H^k) by `EXT` for each; stored in the stack frame (§5.5).

### 5.5 Seal, open, tail, tag (SP 800-38D §7.1-§7.2)

- J0 = nonce || 0^31 || 1; data block i uses inc32^i(J0), so the first is counter 2. The counter register is kept in
  REV32 form (lane 3 = the counter as an integer): `ADD .4S` with {0, 0, 0, k} and `REV32` back give each block.
- **Seal**: batch k + 1's AES runs interleaved with batch k's GHASH, which reloads batch k's ciphertext from `dst`
  (just stored, in L1) so it holds no registers; the last batch's GHASH runs after the loop. **Open**: batch k's
  ciphertext is loaded once; its GHASH and its keystream run side by side, then the XOR and the store. In place works
  because each batch is loaded before it is stored.
- **Partial blocks** (AAD tail, data tail of 1-15 bytes): copied byte by byte into a zeroed 16-byte slot of the frame
  (the length is public, so a loop is allowed), processed as a full block, and only the `r` result bytes stored back.
  No load or store leaves `[at, at + len)`. TLS 1.3 records carry 16,385 bytes, so every full record has a 1-byte tail.
- **Tag**: S = GHASH result after the length block ([len(A)]_64 || [len(C)]_64 in bits, big-endian, through RBIT like
  any block); tag = RBIT(S) xor E_K(J0). Seal stores it after the ciphertext.
- **Open compare**: EOR the computed and received tags, move both 64-bit lanes to general registers, ORR them, and turn
  "zero" into 1 without flags or branches (`(x | -x) >> 63` then XOR 1); the result goes in x0.
- **Stack frame** (about 512-640 bytes, 16-byte aligned, below SP after `SUB sp`): H^1..H^8 and swap(H^k) (256 bytes),
  round keys that do not fit in registers (up to 240), E_K(J0), two partial-block slots. Register budget per batch
  (AES-256 seal): 8 blocks + 15 round keys + 3 accumulators + 1-2 power temporaries + 1 data temporary + the 0x87
  constant: at most 31 of 32 vector registers; powers stream from the frame (load units are separate from the SIMD
  units). AES-128 keeps all 11 keys in registers. If AES-256 runs short, round keys 1-4 reload per batch; measure.
- The frame is not erased on return: tls.md §5 erases traffic keys in the `Conn` state only ("other copies are not
  erased"), and the port's heap buffers were freed without erasure. A zeroing epilogue (about 40 stores) is a measured
  option if that policy changes.

### 5.6 Constant time and DIT

- No branch, loop bound or address depends on a secret: loops and the tail copy depend on lengths; TBL's indices are
  constants; the tag compare is arithmetic.
- DIT (Arm ARM B1.5.6, C5.2.4): every instruction the kernels use on secret data is in the data-independent-time list
  (AESE, AESMC, PMULL, PMULL2, RBIT, EXT, TBL, REV32, DUP, INS, UMOV, vector logicals and adds, LD1/ST1, LDR/STR Q,
  base ADD/SUB/logicals); MOVI is not, but it takes no data. Addresses are outside DIT's guarantee, and none is secret.
- The kernels do not touch PSTATE.DIT: `hold_dit()` in `tls_cipher` sets it before either path (tls.md §5).
- `tests/tls/constant_time.zt` (writer lists, lines 99 and 111) and `compiler/cse.zt` line 219 learn the new names:
  both kernels write argument 6 (`dst`). The checker must accept an `Int` result from a kernel with secret arguments
  (the verdict is public; `equal_constant_time` is the precedent).

### 5.7 Instructions and encodings

From the reader report (`reader-arm-arm.md`): AESE Vd = state, Vn = round key, computes Vd xor Vn, then ShiftRows,
then SubBytes; AESMC writes MixColumns(Vn) to Vd; PMULL multiplies bits [63:0] of both operands, PMULL2 bits
[127:64], into a 128-bit product (bit 127 always 0), 1Q form under FEAT_PMULL; RBIT (vector) reverses bits within each
byte; `EXT Vd, Vn, Vm, #i` takes Vn bytes i..15 then Vm bytes 0..i-1; one-register TBL gives 0 for an index >= 16;
REV32 reverses the bytes of each 32-bit word. Detection: HWCAP AES (bit 3) and PMULL (bit 4), as `supports_aes_gcm()`
reads today; EOR3 (FEAT_SHA3, HWCAP bit 17) is not in macOS's constant `CRYPTO_HWCAP_BITS`, so it is not used.

`compiler/arm64.zt` already encodes `aese`, `aesmc`, `pmull_1q`, `pmull2_1q`, `eor_16b`, `and_16b`, `tbl_16b`,
`ushr_2d`, `shl_2d`, `ins_lane`, `umov_lane`, `ld1_16b(_post)`, `st1_16b(_post)`, `ldr_q`, `str_q`, `ldur_q`,
`stur_q`, `ext_16b`, `rev32_16b`, `rev64_16b`, `add_4s`, `add_2d`, `dup_2d`, `dup_d_lane`, `zip1_2d`. Missing:
`rbit_16b`, `dup_4s` (from a general register), `movi`. Every encoder a kernel uses, old or new, gets a test word
checked twice: against the Arm ARM's bit diagram and against `clang -c` + `otool -tv` (or `llvm-objdump -d`) on a
one-line `.s` file, both black boxes.

Session 1 check (2026-12-01): `rbit_16b`, `dup_4s` (from W) and `dup_2d_x` (from X, new: the existing `dup_2d` is DUP
(element) `Vd.2D, Vn.D[0]`, a trap caught by the clang case) match the reader's words from Arm's diagrams (RBIT
0x6E605800, DUP 4S 0x4E040C00, DUP 2D 0x4E080C00) and `clang -c` + `otool -t`; AESE, AESMC, PMULL, PMULL2, EXT, TBL
words from the report match clang too. Every vector encoder the kernels use has a case in arm64.zt's "encodings match
clang". MOVI is not needed: zero is `dup_2d_x(v, ZR)`, Rcon is `mov_imm` + `dup_4s`, 0x87 is `mov_imm` + `dup_2d_x`.

Session 1 vectors (2026-12-01, through `rt.gcm_kernel_check`, six tests in `lib/std/tls_cipher.zt`): the vector key
schedule equals FIPS 197 A.1 and A.3 word for word; one block equals FIPS 197 B, C.1, C.3 and the bitsliced reference on
200 random keys; the natural-domain product equals the white paper's pair; RBIT + product + reduction + RBIT equals its
GCM pair and SP 800-38D Algorithm 1 (`product_bit_serial`) on 49 edge pairs and 500 sweeps; inline `aad`/`src`-like
arguments of 0-7 bytes box into separate slots and the `Int` result returns in x0. 27/27 on the M4 Pro and in the Linux
arm64 container; a flipped expected value fails on both (the tests do not skip there). x86-64 builds the entry as an
abort and the tests skip it (`supports_aes_gcm()` false). Constant-time goldens `aead` and `aead_x64` unchanged;
Docker `verify --quick` ok (bootstrap, golden 903/0, fuzz seed 1).

## 6. Edge cases and bug classes

- Lengths: 0 (tag only: GHASH of AAD and the length block), 1-15 (tail only), 16, 17, every length 0..300, around the
  8-block boundaries (127, 128, 129, 255, 256, 257) and the TLS record sizes (16,385 + 16, 16,384).
- AAD: 0, 1-15, 16, 17, 5 and 13 (TLS 1.3 and 1.2 headers), 0..40, longer than 8 blocks; AAD with empty plaintext.
- Inline arguments: `aad` and seal `src` of 0-7 bytes (inline words), in place (`dst` = `src`, same offset).
- Bounds: canary bytes before and after `dst`'s range; `src` ending exactly at the end of its heap block; offsets other
  than 0 on both sides.
- Open: a flipped bit in the ciphertext, the tag, the AAD, the nonce; a wrong key; the verdict 0 for every Wycheproof
  invalid row; the computed tag never leaves the kernel.
- Counter: the first data block is inc32(J0) (counter 2); inc32 wraps the low 32 bits only; the plaintext limit
  (2^32 - 2) x 16 stays the caller's check (CVE-2015-6644 class, Wycheproof `doc/bugs.md`).
- GHASH: H = 0 cannot be produced by a real key but the multiply's vectors cover the zero operand; the bit order is
  checked by SP 800-38D vectors, not only by agreement with our own reference.
- AES-128 and AES-256 both everywhere; AES-192 keys are refused by the caller (no change).

## 7. Test plan and expected cost

Checks (sources §6, §8): FIPS 197 Appendices A-C (key expansion and blocks, through a test-only entry or the H value);
the white paper's GF(2^128) product pair in the natural domain; the GCM vectors SP 800-38D points to; Wycheproof
`aes_gcm_test.json` (12-byte IV, 16-byte tag groups) through kernels and reference; sweeps against the bitsliced
reference (every length 0..300 and the boundaries of §6, AAD 0..40, random keys) and against Go (`bench/perf/aead/run.sh`
cross-checks, both directions); canaries and heap-end inputs; the constant-time checker and branch report; mutation
adequacy of the emitters (each emitted constant, register operand and immediate: a mutant must fail a vector), as S4
§8.6 ran it; x86-64 golden runs the reference (kernels are arm64 only); `tools/verify.sh` Docker and `--mac`; Ubuntu if
it answers.

Expected cost, M4 Pro P-core at about 4.5 GHz (estimates; Go's own rate is 56 cycles per 128 bytes for AES-128 and 66.5
for AES-256 at 16 MiB):

| Unit | Count | Estimate |
|---|---|---|
| AES-128-GCM batch, 8 blocks | 80 AES issues (fused) + 16 counter + 8 XOR + about 56 GHASH (8 RBIT, 32 PMULL with fused EOR, folds) + about 12 reduction = 172 issues / 4 SIMD units | 43 cycles per 128 B at full issue: 16 MiB 1.26 ms (0.77x Go cached); the bar needs at least 77% of full issue |
| AES-256-GCM batch | 112 AES issues, 204 in all | 51 cycles: 16 MiB 1.49 ms (0.77x) |
| Key expansion | AES-128 10 steps, AES-256 13 groups, 7-10 cycles of latency each | 16-22 ns / 22-30 ns |
| H powers | 7 multiplies + reductions, depth 3 | about 11 ns |
| 64 B AES-128 | setup + 1 batch of 6 stream blocks + tag + Zontan call and output allocation (15-20 ns) | 55-85 ns (port 84, Go keyed 178, Go cached 38) |
| 1 KiB AES-128 | setup + 8 batches | 130-160 ns (port 171, Go keyed 258, Go cached 120) |
| 1 KiB AES-256 open | setup + 8 batches | 150-180 ns (G3: Go random-nonce open 150) |

Levers, each measured and recorded in §8 (keep what wins on both hosts): Karatsuba against schoolbook; Algorithm 4
against PMULL folds; seal interleave against two passes; batch size 4 against 8; AES-256 key reloads; Horner for
streams of 1-3 blocks; the order of loads and the place of the power loads in the batch.

Implementation sessions (large high, each fresh, each commit "clean-room from docs/notes/s5-aes-gcm-kernels.md" with
the sources read):

1. Codegen plumbing (x0 result, boxing every inline read-only argument, the new names and labels, register rules into
   §5.1), the missing encoders with their double check, key expansion, single-block AES, the GHASH multiply and
   reduction emitters, each with unit vectors through a test-only entry; record the port's code size and build time.
2. Seal and open: the batch loop, interleave, partial blocks, length block, tag, compare; FIPS, SP 800-38D and
   Wycheproof vectors, sweeps, canaries, inline and in-place cases; `tls_cipher` behind a switch so both kernels run
   in one build (A/B); the bench against every bar of §4 on both hosts.
3. Levers, constant-time checks, mutation adequacy, code size, build time, the TLS rows (and the profile of the
   container TLS 1.2 upload row), verify (Docker, `--mac`, x86-64 golden); §8 below.

Then the switch session (mid medium, not a clean-room successor in the same context): `tls_cipher` calls the new
kernels only; delete `compiler/aead_kernels.zt`, its import and dispatch in `codegen.zt`, the seven port signatures in
`lib/native.zt`, the port names in the checker lists; remove the Go AES-GCM kernel part of `THIRD_PARTY.md`'s Go row
and the `ported` pins; run `sh tools/third_party_check.sh`; update sources §10's S5 row and `docs/tls.md` line 925.

## 8. Results

Final, implementation session 3d (head 4b6b5a8; code of the kernels as of 3b0d5ce plus the test and dead-code changes of
3b). Constant-time golden (`constant_time aead`, `aead_x64`): the checker accepts the kernel calls; stdout equals the
expected files on both targets. Bench: M4 Pro, 2026-12-01 18:37-18:39, load 2.3-7.6, `nice -n 10`, `ZONTAN_CPUS=1`,
best of 2 rounds, Go and Zontan run back to back in each round; ns per call, seal / open. Raw:
`~/zt-native/s5bench/run3.txt` (tabulated by `tab3.py` beside it). "std" is std.crypto `aes_gcm_seal_with_nonce` /
`aes_gcm_open` (key setup per call, output allocation included); "kernels" and "port" are the in-test A/B
(`ZONTAN_GCM_BENCH=1`) at the same head.

**G1 (std vs Go keyed) and G2 (std vs Go cached, 16 KiB and up).** Ratio = Zontan / Go, seal / open.

| Row | macOS std | G1 mac | G2 mac | container std | G1 ctr | G2 ctr |
|---|---|---|---|---|---|---|
| AES-128 64 B | 47 / 47 | 0.24 / 0.25 | (1.15 / 1.09) | 55 / 55 | 0.21 / 0.21 | (0.62 / 0.67) |
| AES-128 1 KiB | 134 / 137 | 0.51 / 0.53 | (1.09 / 1.13) | 147 / 148 | 0.43 / 0.44 | (0.86 / 0.84) |
| AES-128 16 KiB | 1,600 / 1,560 | 0.87 / 0.89 | 0.95 / 0.97 | 1,685 / 1,598 | 0.85 / 0.85 | 0.94 / 0.94 |
| AES-128 64 KiB | 6,330 / 6,090 | 0.91 / 0.92 | 0.95 / 0.96 | 6,561 / 6,304 | 0.92 / 0.93 | 0.95 / 0.95 |
| AES-128 16 MiB (ms) | 1.606 / 1.545 | 0.89 / 0.93 | 0.92 / 0.92 | 1.671 / 1.623 | 0.94 / 0.98 | 0.93 / 0.97 |
| AES-256 64 B | 53 / 57 | 0.26 / 0.26 | (1.26 / 1.30) | 56 / 59 | 0.20 / 0.21 | (0.62 / 0.73) |
| AES-256 1 KiB | 153 / 151 | 0.50 / 0.51 | (1.07 / 1.09) | 168 / 164 | 0.45 / 0.44 | (0.91 / 0.91) |
| AES-256 16 KiB | 1,907 / 1,797 | 0.87 / 0.87 | 0.95 / 0.96 | 1,928 / 1,891 | 0.85 / 0.87 | 0.93 / 0.97 |
| AES-256 64 KiB | 7,457 / 7,146 | 0.92 / 0.93 | 0.93 / 0.96 | 7,567 / 7,333 | 0.91 / 0.93 | 0.95 / 0.97 |
| AES-256 16 MiB (ms) | 1.860 / 1.826 | 0.90 / 0.96 | 0.90 / 0.94 | 1.935 / 1.836 | 0.94 / 0.93 | 0.94 / 0.94 |

G1 holds on all 20 cells (worst 0.98: AES-128 16 MiB open on the container). G2 holds on all 16 gated cells (worst 0.97).
Parenthesised G2 cells are not gated: 64 B and 1 KiB on macOS are 1.07-1.30x Go cached, the cost of setting up the key
per call (std's API takes the key per call; sources §7.2 classification: std shape), while on the container they are
below Go cached.

**G3 (std.crypto random-nonce API vs Go `NewGCMWithRandomNonce`, AES-256),** best of 2:

| Size | macOS Zontan vs Go | ratio | container Zontan vs Go | ratio |
|---|---|---|---|---|
| 64 B | 211 / 57 vs 259 / 74 | 0.81 / 0.77 | 300 / 59 vs 343 / 84 | 0.87 / 0.70 |
| 1 KiB | 319 / 149 vs 348 / 157 | 0.92 / 0.95 | 402 / 166 vs 429 / 180 | 0.94 / 0.92 |
| 16 KiB | 2,061 / 1,796 vs 2,203 / 1,901 | 0.94 / 0.94 | 2,169 / 1,881 vs 2,309 / 1,914 | 0.94 / 0.98 |
| 64 KiB | 7,747 / 7,111 vs 8,112 / 7,478 | 0.96 / 0.95 | 7,710 / 7,289 vs 8,385 / 7,665 | 0.92 / 0.95 |
| 16 MiB (ms) | 1.892 / 1.823 vs 2.023 / 1.953 | 0.93 / 0.93 | 1.908 / 1.825 vs 2.075 / 1.999 | 0.92 / 0.91 |

G3 holds on all cells (worst 0.98); the 1 KiB open row that was at risk (1.24x macOS, 1.14x container with the port) is
0.95x / 0.92x.

**Ratio to the port (in-test A/B, kernels / port).** Seal 0.55-0.96, open 0.45-0.97, on both hosts. Small calls gain
most (64 B 0.45-0.59, 1 KiB 0.75-0.82), bulk 0.91-0.97.

**GMAC (16 MiB of AAD only, no key setup in the loop).** Zontan 0.80-0.82 ms vs Go 1.38-1.41 ms: 0.57-0.59x Go on both
hosts and both key sizes (after 302eaf0: full 8-block AAD groups run through the same Y-last step as the bulk path; 2b
had 1.60-1.64 ms, 1.2x slower than Go).

**Levers kept.** Interleave (batch k+1's AES rounds carry batch k's GHASH): seal 16 MiB 1.70 -> 1.57 ms. Y-last
aggregation: open 16 MiB 1.72 -> 1.50 ms. GMAC over full groups. One body for both key sizes (3b0d5ce: AES-128 keys in
v20-v30, AES-256 in v16-v30, the 4 extra rounds behind `cbz WIDE`): A/B within 2% of the two-body version, code 10,704
B smaller in `.text`. Dropped: rotating accumulators with fused PMULL+EOR (20% slower: the multiply lands on the
dependency chain). Microbench: 4 SIMD pipes, about 3.9 ops/cycle; AESE+AESMC, AESE+EOR and PMULL+EOR fuse.

**Levers not tried, because the bars are met:** Karatsuba, Algorithm 4 of the aggregated-reduction paper, batch 4
instead of 8, fewer powers for short messages, AES-256 key reloads per round, Horner instead of Y-last. Each is the
first lever if a later bar moves.

**Code size** (measured at 3b0d5ce by `~/zt-native/s5bench/sizes/noport.sh`, which temporarily routes `AES_PORT` to
the reference; 4b6b5a8 removed 5 instructions per hash site, so these are an upper bound): `.text` aead 142,340 B (port
141,572, +768), https 1,228,164 (port 1,227,396); stripped macOS aead 201,328 / https 1,728,000 B (port 201,416 /
1,728,088: below); linux-arm64 196,960 / 1,245,528 B = port (page padding). Bar met on the stripped binaries.

**Build time.** `build --test std.tls_cipher` 0.19-0.20 s (port 0.19); compiler self-build interleaved with main: 5.96-6.01
s vs 5.94-6.11 s (both emitters still in the tree until the switch). Bar met.

**Memory.** Peak RSS of one seal + open per size 0..16 MiB, both key sizes (`~/zt-native/s5bench/mem/mem.zt`): macOS
kernels <= port on every row (16 MiB 35,110,912 vs 35,143,680-35,176,448 B); container equal within 4 KB (16 MiB
32,944-32,948 KB). By design one output buffer per call and no heap use in the kernels. Bar met.

**TLS rows** (`tls-mac-3.json`, `tls-ctr-3.json`, `tlsrows.py`): macOS every row <= 0.96x Go (handshake CPU 0.57-0.96x,
1,000 gets 0.59x, download 0.94x, upload 0.83x, TLS 1.2 upload 0.91x). Container every row <= 0.98x except TLS 1.2
upload 1.22x wall / 1.24x CPU (1.27-1.31x before S5: no worse than main, the gate). Profile (`perf` in a throwaway
privileged container): the AES-GCM share is equal (`rt.gcm_kernel_seal` 36.5% vs Go `gcmAesEnc` 36.0%); Zontan's extra
is `rt.copy_bytes` 5.7% (the record payload copied via `put_range`, docs/tls.md step 8b) plus the kernel send path.
Classification: not S5. A Missed bars row, lever "seal the payload where it lies in the record writer".

**Mutation adequacy.** (`tools/ec_mutants.py --family s5-emitters`, cd9a71b: one change at a time in
`compiler/gcm_kernels.zt` from the constant block to the first test; each mutant builds a compiler from a scratch copy
of `compiler/` and runs its `test std.tls_cipher`; sanity mutant GHASH_FOLD 0x86 killed). Raw:
`~/zt-native/s5bench/s5_mutants_run1.{tsv,out}` and `s5_mutants.{tsv,out}`.

| Run | Head | Mutants | Killed | Stillborn | Survived |
|---|---|---|---|---|---|
| 1 | cd9a71b | 885 | 793 | 16 | 76 |
| 2 | 4b6b5a8 | 874 | 816 | 16 | 42 |

In both runs the 8 timeouts are real infinite loops (a deleted `advance_batch` in the seal and open loops, `+ 0` or a
deleted index step in three byte loops), counted as killed.

Weak tests and dead code run 1 found, fixed in 4b6b5a8 and killed in run 2:
- Callee-saved d8-d15 (41 survivors: the save and restore loops of `aead_kernel`, their offsets and register pairs,
  `SAVED_FLOATS_AT`, one more power stored over the save area, the accumulator's zeroing, and the check entry's
  `ROUND_CONSTANT` = v8 and `CHECK_LOW` = v15 which clobber d8 / d15 without saving them): no test held a Float across
  a kernel call. New test: eight Float values live across seal, open and every check op, both key sizes (the register
  allocator homes a Float that crosses a call in d8-d15).
- The check entry's key-schedule store loop one round too far (writes 16 bytes past the output): `checked_kernel`
  now passes 16 canary bytes past the result and checks them.
- `gcm_inline_arguments` seal/open swapped: no seal call passed an inline src. New test: byte literals of 0-7 bytes as
  src and aad.
- Dead code: `AES128_KEY_BYTES` and `CHECK_ENCRYPT` unused (deleted); the second `cmp KEY_LEN, 32` before `cset WIDE`
  repeated the flags of the first (key expansion sets no flags; deleted); `hash_blocks`' outer group loop could not run
  since every caller passes at most 7 blocks after `hash_full_groups` (now `hash_at_most_one_group`, 5 instructions
  fewer per site; the long-AAD sweep kills deleting `hash_full_groups` or its loop-back).

The 42 survivors of run 2 are equivalent (no output can change):
- Scratch register choice (23): a register free at that point, or whose last read comes before the new write
  (`SCHEDULE_ZERO` 1, `SCHEDULE_SUM` 7, `ROUND_CONSTANT` 6, `CHECK_KEY_LEN` 8 / 10, `CHECK_A_LEN` 10,
  `CHECK_SECOND_OUT` 16, `CHECK_SWAPPED` 3, `CHECK_FOLD` 22, `KEY_LEN` 10, `SAVED_COUNT` 14, `GROUP` 13 / 15,
  `POWER_AT` 14 / 16, `BYTE_OUT` 16, `NONCE_LOW` 9, `COUNTER_ONE_WORD` 13, `VERDICT_LOW` 9, `VERDICT_HIGH` 12,
  `INCREMENT` 4, `COUNTER_STEP` 1, `FIRST_COUNTER` 2). `KEY_LEN`, `SAVED_COUNT`, `GROUP` and `POWER_AT` joined this
  class when the outer group loop went: its registers are now free in those spans.
- Values already in place (4): deleting `dup COUNTER_STEP, 0` (v2 still holds the key schedule's zero); deleting
  `mov BYTE_INDEX, 0` in the tail (x13 is `SAVED_COUNT`, run down to 0 by the hash just before); deleting `mov x0, 0`
  in the check entry's expand path, or writing x1 instead (x0 already holds `CHECK_EXPAND` = 0, x1 is dead).
- One extra key-schedule round (2, one per key size): it writes v31 (`HASH_INPUT`, loaded before every use).
- `xtime` mask 257 (bit 0 of a doubled byte is 0); `low_bits_mask` fallback (15 always encodes); hash order with block
  0 first (the sum is commutative; Y-last only shortens the dependency chain); `ldur` for offset 0 (2) (5 in all).
- Performance only (1): deleting `cbz REMAINING` before the partial batch (a zero-length tail does extra work, same
  bytes).
- Deleting the check entry's last `ret` (1): it falls into the next emitted routine, which returns with x0 intact in
  this layout.
- Save-area offsets the encoder rounds (3): `SAVED_FLOATS_AT` 1 and `17 x pair` in the save or the restore loop.
  `stp_d` / `ldp_d` encode `offset / 8`, so 1, 17, 34, 51 encode as 0, 16, 32, 48: the same instructions.
- A fifth pair (2): saving d16 / d17 too (into the power area, overwritten later) or restoring them from it; v16-v31
  are caller-saved and the kernels clobber them anyway.
- Open boxing its data argument too (1): `name != "gcm_kernel_seal"` gives open [2, 3]; open's data holds the 16-byte
  tag, so it is never inline (inline Bytes hold at most 7 bytes), and `box_inline` leaves a heap value as it is.

**Verification** (head 4b6b5a8 plus the note; logs `~/zt-native/s5bench/verify-*.txt`). `sh tools/third_party_check.sh` ok.
Docker `verify.sh --quick` ok (golden 903/0); Docker full ok (golden and wasm golden 0 failed, fuzz seeds 1-5: 0
mismatched); `--mac` ok (native 912/0, noopt 903/0, wasm 416/0; `--mac` runs no fuzz by default, and its empty seed list
prints `GJOBS / seed_count : division by 0`, harmless, an existing quirk of `tools/verify.sh`); x86-64 golden 1315 pass,
0 fail; Ubuntu (x86-64, 20 cores) ok on the third run (native 624/0, noopt 624/0, wasm 416/0, fuzz 5 seeds 0 mismatched).
The first two Ubuntu runs failed one noopt golden test, `tests/tls/roots/order.zt`: `tests/tls/run.sh` overwrote the
binary `order_ca` with `cp` while it was still busy (`cp: cannot create regular file ... Text file busy`), so the last
run used the old binary and printed `ok` instead of `untrusted`. Not S5 (the test is S3's, no AES-GCM in it); fixed in a
separate commit by `rm -f` before the `cp`, after which Ubuntu passed.

**Not met or open.**
- 64 B and 1 KiB on macOS against Go cached (1.07-1.30x): not gated, std shape (key per call); a cached-key std API is
  a separate question.
- Container TLS 1.2 upload 1.22x Go: not S5 (above); Missed bars row at the switch session.
- `pair` in `compiler/arm64.zt` encodes `offset / 8` without checking divisibility, so offsets 1, 17, 34, 51 encode as
  0, 16, 32, 48. Shared by every pair instruction, outside S5; offered to the user as a separate item ("make `pair`
  refuse offsets not divisible by 8").
- Pins, sources §10 S5 row, docs/tls.md AES-GCM line and THIRD_PARTY Go row: the switch session (§7).
