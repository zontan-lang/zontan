# What a faithful port does not settle

Status: stage P1 implemented and merged into main, 2026-11-22. macOS meets both targets (ChaCha20-Poly1305 seal
515 MB/s, X25519 30 us). In the Linux arm64 container X25519 is met (31 us), but seal runs at 486-495 MB/s, 1-3%
short of 500. x86-64 is recorded in §1 item 7. Every verify is green and the §5 mutations are caught. Numbers are in
`bench/perf/README.md` "tls_crypto after stage P1". Self-build is 2.9 -> 3.6 s on the same input, because the final
IR grows 24% from nested inlining (6c).

Analysis status, 2026-11-21. Probes on the local tag `archive/portlimits-probe` (from `tls1` b57b795, worktree
`../zontan-portlimits`, never merged), measured on the Apple M4 Pro under macOS with
`ZONTAN_TLS_BENCH=64 bin/zontan test std.tls_crypto` and Go 1.26.5.

[TLS](tls.md) §7 "Sources" makes every crypto and TLS algorithm a port of a proven implementation. That settles
correctness by provenance. It does not settle five things that depend on the Zontan compiler and runtime rather
than on the source being ported: speed, constant time after optimization, secrets left in memory, fidelity of the
translation from unsigned wrapping C and Go to signed checked `Int`, and trust in the compiler itself. Each section
gives what the probes found, the numbers, the decision and the stage that implements it.

## Decisions at a glance

| Question | Decision | Stage |
|---|---|---|
| ChaCha20 and X25519 speed: arm64 kernels or codegen | codegen: bit builtins in registers, immediates, 32-bit word operations, unsigned carries, scratch registers for call-free code; no ChaCha20 or X25519 kernel | P1 |
| Constant time after the optimizer | keep the IR check; drive it from the secret parameters of the public entries across calls; add the branches codegen and the x86-64 translator emit (shift ranges, bounds, overflow) through a branch report; no pass is barred and the compiler has no secret marking | P1 |
| Secrets in memory | accepted as in Go; the TLS state is zeroed on `close` and handshake secrets once the handshake ends; no wipe on free | T4, T5 |
| Translation fidelity | a word check in the same checker (full-width values never reach signed compares, `shr`, checked arithmetic, `/`, `%`); seeded random sweeps compared with Go by digest | P1 |
| Compiler trust | crypto tests (vectors, Wycheproof, Go sweeps) in every verify under arm64, `--no-opt` and x86-64; seeded compiler mutations of each new codegen rule must be caught | P1 |
| ECDSA verify speed (P-256 10x, P-384 4x Go after T2) | superseded by sources S2: the port was replaced by `std.tls_ec`, all three curves at 0.4-0.55x of the Go baseline ([ECDSA note](notes/ecdsa-verify.md) §8); RSA stays. Original decision: recorded, not tuned: build-time values for Go's `sync.OnceValue` constants, small structs returned in registers, later a lazy P-384/P-521 base table; no port change, no kernel | §1 "Signature verification" |

## 1. Speed

### Where the time goes

| Build | ChaCha20-Poly1305 seal, 64 MiB | ChaCha20 alone | Poly1305 alone | `fe_mul` | `fe_square` | X25519 | AES-128-GCM reference seal |
|---|---|---|---|---|---|---|---|
| tls1 b57b795 | 413 ms (162 MB/s) | 362 ms | 48 ms | 28 ns | 19 ns | 91 us | 1002 ms |
| b1+b2: bit builtins read and write their homes directly and keep scratch registers | 231 ms | 200 ms | 30 ms | 19 ns | 13 ns | 70 us | 616 ms |
| b3: logical, shift and add immediates; folded constants need no register | 222 ms | 186 ms | 33 ms | 18 ns | 12 ns | 67 us | 570 ms |
| r1: inlined-call markers keep scratch registers | 209 ms | 176 ms | 33 ms | 15 ns | 10 ns | 53 us | 540 ms |
| w1: `band(wrapping_add(a, b), 0xffffffff)` as `add w`, 32-bit rotations as `ror w` | 140 ms (479 MB/s) | 106 ms | 32 ms | 15 ns | 10 ns | 53 us | 535 ms |
| T1 part 2: 1:1 re-port to fiat-crypto, x/crypto and BearSSL, no probe | 464 ms (145 MB/s) | - | - | - | - | 157 us | 958 ms |
| Go, assembly where Go has it | 54.8 ms | 36.7 ms (NEON) | 14.3 ms | 10.2 ns | 8.3 ns | 21.7 us | - |
| Go `-tags purego` | 79.5 ms | 62.5 ms | 14.3 ms | 10.1 ns | 8.3 ns | 21.7 us | - |
| clang -O2, scalar, same source | - | 108 ms with 64-bit masks, 67 ms with `uint32_t` | - | 12.6 ns | - | - | - |

Targets: ChaCha20-Poly1305 at least 500 MB/s (134 ms for 64 MiB), X25519 at most 66 us (3x Go), crypto §11. Each
probe row includes the ones above it. The probes ran on the code before the re-port. The T1 part 2 row is the code P1
starts from. X25519 got slower in the re-port: fiat's 128-bit sums and carry idiom cost more than the old lo/hi split with
today's codegen. The Go numbers come from Go's own sources copied out of `GOROOT/src/vendor`
(`x/crypto/chacha20`, `chacha20poly1305`, `internal/poly1305`) and `crypto/internal/fips140/edwards25519/field`
(`feMulGeneric`), with the same 64 MiB of zeros and the same dependent chain of one million multiplications as the
Zontan bench; the field results agree bit for bit (`663241985815189`).

What the machine code showed before the probes: the integer pool for values that live across anything but plain
arithmetic is x19-x26; every bit builtin copies its operands into x9/x10 and its result out of x11; every constant
(the shift amounts, `0x7ffffffffffff`, `0xffffffff`) holds a register or a stack slot; each inlined call leaves a
`cmp x28, #0x3000` / `b.hs` pair (61 in `fe_mul`), and the marker is not "quiet", so no value that spans one may
use x1-x8. `fe_mul` was 907 instructions (435 after r1), with its ten parameters in stack slots and a 6.2 KB frame
(every IR value has its own slot).

What the numbers say:

- **X25519 is a codegen problem.** About 150 lines of codegen and encoder change (b1-r1) took it from 91 to 53 us,
  under the target (2.4x Go). Go itself has no arm64 assembly for the field (only `fe_amd64.s`): its 21.7 us is compiled Go.
  So "port Go's arm64 assembly" has nothing to port. A formally verified arm64 X25519 exists in AWS's s2n-bignum,
  but it is a new source with a 4 x 64-bit representation that would replace the fiat-crypto field and ladder of
  tls.md §7; not needed.
- **ChaCha20 is a codegen problem too.** The rounds were seven Zontan operations per quarter-round line (add, mask,
  xor, two shifts, or, mask) where Go emits three (`add w`, `eor w`, `ror w`). With w1 the AEAD reaches 479 MB/s,
  4% short of the target; dropping all inlined-call depth checks bought 7% on ChaCha20 at the b3 state (186 to
  172 ms), and Poly1305 is 2.2x Go because each carry is five operations (`ushr(bor(band(x, y), band(bor(x, y),
  bnot(s))), 63)`) where Go uses `adds`/`adc`. Both are in P1.
- **A NEON ChaCha20 kernel would reach about 70 ms** (Go's 36.7 ms ChaCha20 plus today's Poly1305), but arm64 hosts
  rarely run it: the client offers AES-GCM first whenever the CPU has AES and PMULL (every Apple silicon, Graviton
  and Ampere core, most recent Cortex-A parts); ChaCha20 runs on arm64 CPUs without the crypto extensions (the
  Raspberry Pi 4's Cortex-A72) and on x86-64, which negotiates it because it has no AES kernels. x86-64 code is translated
  from the arm64 output, scalar instructions only, so a NEON kernel never runs there while every codegen gain does.
  crypto §11's rule ("a NEON kernel only if a TLS bench shows it matters") is not met: the TLS download bench uses
  AES-128-GCM.
- **Codegen helps more than crypto, but not for free.** The bitsliced AES reference (the x86-64 path) went from
  1002 to 535 ms and the tls_crypto code on arm64 from 91.9 to 75.0 KB. Across the 15 general benches (A/B with
  `zt-ab-batch`, container, best of 7) the probe is neutral except word_freq 0.93x, spectral_norm 0.96x, and two
  regressions: ledger 1.18x (from r1; only `generate` changes, same instruction count, a different spill order in
  the loop; not root-caused) and binary_trees 1.07x (from b3; not root-caused). The compiler built by itself (r1)
  shrinks from 8,198,291 to 8,182,803 bytes.

### Decision

Codegen (option b of the analysis), as stage P1. No ChaCha20 or X25519 kernel is written; T1 merges with the
reference ChaCha20 and X25519 and records its numbers. P1's scope, in order of measured gain:

1. Bit builtins (`band`, `bor`, `bxor`, `bnot`, `shl`, `shr`, `ushr`, `wrapping_add`, `wrapping_sub`,
   `wrapping_mul`, `mul_high`) read and write their homes directly (`use_x`/`def_x`), keep scratch registers
   (`keeps_scratch`) and let their result reuse a dying operand (`writes_result_last`).
2. Immediates: arm64 logical immediates for `band`/`bor`/`bxor`, immediate shift amounts, 12-bit immediates for
   `wrapping_add`/`wrapping_sub`; a constant used only as an immediate gets no register (`use_counts`).
3. Inlined-call markers keep scratch registers, and a marker's depth check is dropped when another marker's check
   dominates it (x28 has the same value at both points because every call restores it, so the dominating check
   aborts first whenever the dropped one would have; `--no-opt` agreement is unchanged).
4. Bit idioms become IR operations, in a new optimization pass after scalarization and before CSE (`--no-opt`
   skips it). `band(wrapping_add(a, b), 0xffffffff)` and its `sub`/`mul` twins become 32-bit operations (exact for
   any `a`, `b`); the masked 32-bit rotation becomes a 32-bit rotate when `x` is known below 2^32; `bor(shl(hi,
   64 - n), ushr(lo, n))` becomes a funnel shift (`extr`, or `ror` when `hi` is `lo`), which also covers the fiat
   field's 128-bit `>> 51`; `band(x, 0xffffffff)` disappears when `x` is known below 2^32. "Known below 2^32" is an
   optimistic fixed point over block parameters (the probe's `clean_words`). Backends lower the new operations:
   arm64 to `add w`, `sub w`, `mul w`, `ror w`, `extr`; wasm to its i32 and i64 operations; x86-64 through item 7.
5. Carries and borrows, in the same pass: Go's `math/bits` generic forms (the port's `add64`/`sub64` bodies)
   become add-with-carry and carry-out operations, recognized only when the carry in is provably 0 or 1. arm64
   lowers them to `adds`/`adcs` (`subs`/`sbcs`) plus `cset`, and a flags cache in codegen keeps a carry in NZCV
   when the next add-with-carry consumes it with only loads, stores and moves in between (Go's `ADCS` chains).
   Serves Poly1305, the fiat-crypto field (128-bit sums) and T2's bignums.

   Why a pass: it is how LLVM and Go treat rotations, narrow arithmetic and funnel shifts (InstCombine in LLVM, the
   generic and arm64 rewrite rules in Go); Go reaches its `ADCS` chains through `math/bits` intrinsics, and the pass
   finds the same `math/bits` code by its shape. The source needs no new builtins, so the port stays 1:1 with Go's
   code and `--no-opt` runs that reference code in every fuzz run and Go sweep (§4, §5); the hashes, PRNGs and
   checksums agents write get the same instructions; a later 4-lane vectorizer sees 32-bit operations. Rejected:
   builtins called from the port (another tls.md §7 deviation, both modes would run the same fast path, user code
   gains nothing) and the probe's codegen-only fusion (w1: the same arm64 instructions, but 256 lines of use-count
   and contiguity bookkeeping, arm64 only, invisible to later passes; P1 keeps its known-bits analysis). Every port
   helper gets a codegen test of the instructions it compiles to, so a missed pattern fails a test, not a bench.
6. Register allocation: parameters keep the argument registers while their span has no call; the boolean "quiet"
   point becomes a per-instruction clobber set, so a value may stay in x1-x8 across instructions that do not touch
   them; x27 joins the callee-saved pool (runtime routines that use x27 already save it). Each change A/B'd on its
   own.

   6c. Nested inlining (decided 2026-11-21): a function whose own calls were all inlined becomes a leaf, so the
   inliner runs to a fixed point and `add128`, `quarter_round`'s helpers and the fiat helpers inline into their
   callers (the size limit `MAX_INLINED_INSTS` still applies). A function holding inlined code inlines only when
   it has no loop (every edge goes to a later block): spectral_norm's `times` loops, freed of `matrix_at`, inlined
   into `main` and ran 6% slower. Abort traces stay exact: a site keeps the whole
   chain of inlined callers (innermost first), each backend stores the chain as a static word list ended by -1,
   and `abort` copies it into the trace before the return-address walk (arm64, x86-64 and wasm alike). Each level
   adds an `inlined` marker to a function that must stay within the size limit, so a chain holds at most
   `MAX_INLINED_INSTS + 1` sites and the trace buffer reserves that much more room. Fixture
   `tests/ir/abort_nested_inline.zt` checks a four-level chain against `--no-opt`. Block merging now renames
   values once per function instead of once per merged jump (each inlined call adds two jumps; the old rewrite of
   every instruction per merge made self-build 14.9 s), output byte-identical. Result (macOS M4 Pro, quiet,
   interleaved vs 6b): seal 133.9 -> 131.5 ms (510 MB/s), Poly1305 19.5 -> 16.3 ms, fe_mul 21 -> 10 ns, X25519
   84 -> 30 us; general benches within noise or faster (ledger 0.95, word_freq 0.94); self-build 11.3 -> 12.4 s
   and 8.50 -> 9.09 MB, both from the compiler's own helpers inlining.
7. The x86-64 translator learns every new arm64 form (logical immediates: a mask that does not fit a sign-extended
   imm32 becomes `mov r, imm64` plus `and`; 32-bit `add`, `sub`, `mul`, `eor`, `ror`; `extr` as `shrd`;
   `adds`/`adcs`/`subs`/`sbcs`/`cset` chains, with the carry inverted for borrows because arm64's C means "no
   borrow" and x86's CF means "borrow"), with vectors
   from `zt-x64-vectors`. Today `build --target linux-x86-64` of the probe fails on the first logical immediate.
   Done: the translator emits `adc`/`sbb` and puts a `cmc` before one whose flags came from the other kind
   (`cmp c, #1` before an `adcs`); codegen lost its x86-64 fallbacks. Result (amd64 container under Rosetta on the
   M4 Pro, 64 MiB, vs item 6c's fallbacks): seal 790 -> 566 ms, Poly1305 132 -> 62 ms, fe_mul 100 -> 56 ns,
   X25519 286 -> 177 us; Go purego built for amd64 in the same container: seal 145 ms, X25519 33 us. x64 golden
   496/496, fuzz 100 clean.

Done when: ChaCha20-Poly1305 at least 500 MB/s and X25519 at most 66 us on macOS and in the Linux arm64 container,
every general bench within noise or faster by `zt-ab-batch` (ledger and binary_trees root-caused), x86-64 numbers
recorded, the constant-time and word checks of §2 and §4 green, all verifies green.

### Signature verification (TLS T2, 2026-11-22)

Superseded for ECDSA by sources stage S2 (2026-11-23): `std.tls_ec` (generated field code, own point arithmetic, a
two-scalar loop) replaced the port; P-256 / P-384 / P-521 verify 57 / 173 / 340 us on macOS, 59 / 181 / 365 us in the
container, 0.40-0.55x of Go purego or Go, and 1.7x Go's P-256 assembly ([ECDSA note](notes/ecdsa-verify.md) §8). The
ECDSA columns, profile and levers below are the T2 record; the RSA columns still describe the code in `tls_crypto.zt`.

crypto §11's targets: RSA-2048 verify <= 3x Go, ECDSA P-256 <= 3x Go (Go has arm64 assembly there), P-384 <= 1.2x
Go (generic in Go too), P-521 recorded. Same Wycheproof keys and signatures on both sides (the gated bench of
`std.tls_crypto` and `bench/perf/tls`), microseconds per verify, Go 1.26.5; numbers in `bench/perf/README.md`
"tls_crypto signature verification".

| | RSA-2048 PKCS#1 v1.5 | RSA-4096 | RSA-2048 PSS | P-256 | P-384 | P-521 |
|---|---|---|---|---|---|---|
| Zontan macOS | 50 | 173 | 50 | 376 | 1376 | 3573 |
| Go / Go purego macOS | 23 / 28 | 111 / 109 | 23 / 27 | 42 / 113 | 359 / 355 | 958 / 954 |
| Zontan container | 46 | 160 | 46 | 347 | 1295 | 3223 |
| Go / Go purego container | 22 / 26 | 103 / 102 | 22 / 27 | 34 / 107 | 327 / 325 | 864 / 854 |
| Ratio to Go, container | 2.1x (met) | 1.6x | 2.1x | **10.2x** (3.2x purego) | **4.0x** | 3.7x |

Go's first ECDSA call in a fresh process builds the P-384 / P-521 generator tables: 1246 / 3140 us in the container,
against Zontan's 1279 / 3143 (Zontan has no table, so its first call is its steady state).

Where the time goes: `perf record -e cycles:u --call-graph fp` in the container over 20,000 P-256 and 4,000 P-384
verifies (shares of `verify_generic`), then the same after a probe that returns B as a Montgomery-form literal
(never committed: the port stays 1:1).

| Share of verify | P-256 | P-384 |
|---|---|---|
| `p256B()` / `p384B()` decoded per point addition and doubling (`SetBytes`, its `p - 1` encoding, `ConstantTimeLessOrEqBytes`, to Montgomery) | 40% | 42% |
| Probe, B as a literal (macOS) | 340 -> 205 us | 1230 -> 697 us |
| After the probe: `[u2]Q`, `ScalarMult` | 57% (~117 us; Go's whole `ScalarMult` 25 us asm, 73 us purego) | 45% (~311 us; Go 223 us) |
| `[u1]G` | 22% with the embedded table (~44 us; Go 6.6 / 18.9 us) | 44%, `ScalarMult` on the generator (~303 us; Go's table 69 us) |
| `s^-1 mod n` through bigmod `Exp` | 18% (Go asm: `p256OrdInverse` in assembly; purego runs the same `Exp`) | 10% |
| Field multiply and square, self time | 21% | 54% |
| Allocator and reference counts (`alloc_class`, `free`, `drop`, `list_push`) | 30% | 18% |

The allocator share comes from the element structs: each fiat function (`p256_mul`, `p256_add`, `p256_selectznz`,
...) returns a 4- or 6-word struct in a fresh heap block, which its caller frees after the next operation; bigmod's
`Nat` limbs add list pushes. The table selects copy one element per candidate the same way.

Levers, none of them a change to the ported source and none a kernel:

1. **Build-time values.** Zero-argument functions that only compute from constants (`p256B`, `p384B`, `p521B`, the
   `p - 1` encodings, `precomputeParams`) evaluated once by the compiler into read-only data, which is what Go's
   `sync.OnceValue` buys at run time. The probe bounds it: P-256 1.66x faster, P-384 1.76x.
2. **Small structs returned in registers** instead of a heap block (structs of at most 8 scalar fields are already
   stored inline in lists, [inline structs](inline-structs.md)). Bounded by the 30% / 18% allocator share.
3. **A process-wide lazy table** for P-384 and P-521 `ScalarBaseMult` (tls.md §7 deviation): `[u1]G` from ~303 us
   to about Go's 69 us times the field ratio. A runtime feature that needs its own design (lazy module state is
   also what lever 1 avoids for constants that fit in the binary).
4. **Field codegen.** With 1-3 in place P-384 is estimated at about 400-450 us (1.2-1.4x Go), the rest being fiat's
   `p384_mul`/`p384_square` code against Go's compiled fiat Go. P-256 would stay near 150 us against Go's 34-42 us
   assembly (3.5-4.5x; 1.4x Go purego): reaching 3x needs `p256OrdInverse` and the field at assembly speed, which
   is crypto §11's kernel question, not codegen's.

Decision: T2 merges with the misses recorded. A TLS 1.3 handshake verifies two to four signatures (crypto §11), so
today's P-384 costs about 1 ms per handshake against a network round trip of tens; the handshake bench of T4
(tls.md §8, CPU <= 2x Go) is where it is measured against a target that matters. Levers 1 and 2 serve every
program, so they are items 9 and 10 of goal 4's gap list ([goals](goals.md)); lever 3 waits for a design of lazy
module state.

## 2. Constant time through the compiler

### Findings

`tests/tls/constant_time.zt` reads `zontan ir` after all passes. It requires the field functions to be one block
with no branch, index, checked arithmetic, compare or call outside the field list, and taints the scalar through
`montgomery_ladder`, `fe_invert` and `fe_square_times`. A scan of the machine code (objdump over the test binary,
tls1 compiler and probe compiler on arm64, tls1 compiler on x86-64) agrees with it:

| Function | Conditional branches besides depth checks | Loads indexed by a register |
|---|---|---|
| `fe_add`, `fe_sub`, `fe_carry`, `fe_columns`, `fe_mul`, `fe_square`, `fe_mul_a24`, `fe_select`, `fe_invert` | 0 on both targets | 0 |
| `montgomery_ladder` | 18: bounds of `words[index]`, `while bit >= 0`, the range check of `ushr(word, bit)`'s amount, `bit -= 1` overflow; all on public values | 4 on arm64 (`words[index]`, public index) |
| `x25519`, `fe_bytes`, `fe_from_bytes` | 38, 20, 15 on arm64 (42, 20, 20 on x86-64): offset bounds of `le64` reads, length checks, the `int_bytes` range check of `le64(x)` on the result | 0 |

Selects survive: `csel` on arm64 becomes `cmov` in the translator.

The gaps the scan shows are not in the optimizer passes but around the check:

- **Branches added below the IR.** A variable shift emits a range check on its amount, `le64(b, at)` a bounds check
  on `at`, `le64(x)` calls the runtime's `int_bytes` with a range check on `x`, checked arithmetic an overflow
  branch, and the translator adds conditional branches of its own (x86-64 has four more in `x25519`). All test
  public values today, and nothing in the check would notice the day one does not.
- **Coverage by list.** Only the named functions are checked. `x25519` (clamps the scalar) and `fe_bytes` (encodes
  the shared secret) are not on the list, a field function inlined into an unlisted caller is not checked in its
  new context, and T1 part 2's re-port renames the functions the list names.

### Decision

- The IR check stays the guard; no optimizer pass is barred from secret code and the compiler gets no secret marking
  (a marking would be a rule only the standard library could use, and the final-IR check catches any pass that
  turns masks back into branches).
- The checker taints from the secret parameters of the public `std.tls_crypto` entries (`x25519`'s scalar, AEAD keys
  and plaintext, the Poly1305 key, HKDF secrets) and follows calls into callees by parameter, so it needs no
  function list and covers inlined copies. Builtins that write into a `Bytes` argument (`put_le64`, the hash and
  AES-GCM kernels) taint the written argument, so a keystream or digest built in place stays secret; P1 item 6c
  found the gap when nested inlining removed `add128`, whose context-free summary had tainted Poly1305 by accident
  (fixture: `x25519_written` in `constant_time_bad.ir`).
- Codegen and the x86-64 translator emit a **branch report**: for each conditional branch they add, the function,
  the reason (depth, bounds, overflow, shift range, division guard, translator) and the IR value it tests;
  `zontan ir --branches` prints it, and the checker treats each entry like an IR branch on that value. A tainted
  value passed to a runtime routine (`int_bytes`) is a failure unless the routine is listed as reviewed.
- No disassembler-based check in verify: the report covers the same branches with IR value names, on both targets.
  The objdump scan above is kept in the P1 handoff as a one-off cross-check.

## 3. Secrets in memory

Value semantics and reference counting copy keys and plaintext freely; a freed block keeps its bytes until the
allocator reuses it; forked tasks (`spawn`, `serve`) inherit the whole heap, including the traffic keys of other
connections. Inside the language none of it is readable: `Bytes` are length-bounded and `new_str` is internal to the
standard library, whose wrappers fill every buffer they allocate before it escapes (crypto §6). What remains is
outside the language: core files, `/proc/<pid>/mem`, swap, another memory-safety bug. Go accepts the same, and
crypto §4 already says so.

Decision:

- Accept and document, as crypto §4 does.
- `close` on a TLS connection writes zeros over the hidden state (traffic secrets, keys, IVs) in place before
  releasing it (T5); the handshake secrets, the X25519 scalar and the shared secret are zeroed in the state as soon
  as the application keys exist (T4). A few hundred bytes per connection, no measurable cost.
- No runtime rule that wipes freed `Bytes` marked secret: it would put a test on every free of every program (tls.md
  §7 "paying nothing"), and copies made by copy-on-write and by RC sharing would escape it anyway.
- Forked tasks: the process-generation check of tls.md §7 already stops a child from using a parent's connection;
  the bytes stay in its memory, which the docs state.

## 4. Translation fidelity

Go and C use unsigned wrapping words; Zontan `Int` is signed and checked `+`, `-`, `*` abort on overflow. A port can
abort where upstream wraps (a crash reachable from network input) or differ at the sign bit (compares, `shr`).

Findings: in tls_crypto today every checked operation outside the X25519 field is on a length, offset or counter
(`chacha20_xor` 23, `aes_schedule` 20, `aes_ctr` 15, `add_round_key` 7, Poly1305 helpers 10); keys and data go
through `wrapping_*`, `mul_high`, `ushr` and masks only. Nothing enforces it, and RFC and Wycheproof vectors do not
reach rare carry patterns.

Decision:

- **Word check**, a second mode of the constant-time checker over the same IR and the same call following: values
  derived from full-width words (`mul_high`, `wrapping_*`, `le64`/`be64` reads, `bnot`, constants with the top bit
  set) must not reach a signed compare, `shr`, checked `+`/`-`/`*`, `/` or `%` in `std.tls_crypto` (and T2's
  bignum code).
- **Seeded sweeps against Go**: one splitmix64 generator in Go and in Zontan produces the inputs (field elements
  with limbs below 2^52 for `fe_mul`/`fe_square` through the module's private functions, X25519 scalars and points
  including non-canonical u >= p, Poly1305 keys with message lengths 0-1024, ChaCha20 counters near 2^32 - 1, AEAD
  lengths around block boundaries); Go hashes its outputs with SHA-256 and the digest is committed; the Zontan test
  regenerates the inputs and compares its digest. 65,536 field operations and 4,096 X25519 runs cost about 0.25 s.
  The generator lives in `tests/tls/sweep/` (Go standard library plus the x/crypto files copied from
  `GOROOT/src/vendor`, so it builds offline) and prints the first differing case when asked.
- Protocol code keeps tls.md §9's "never abort on input" mutation tests.

## 5. Compiler trust

A miscompile breaks a correct port, and vectors pin only their own inputs. The probes changed codegen four times
and the ten tls_crypto tests passed each time, which says nothing about whether they would have caught a wrong
change.

Decision, the minimum for crypto code:

- `zontan test std.tls_crypto` (vectors, Wycheproof, the Go sweeps of §4) runs in every verify as native arm64,
  `--no-opt` and x86-64 (`zt-x64-golden`); together with Go's digests that is three internal oracles and one
  external. wasm stays out (`std.tls*` does not exist there).
- The fuzzer gains the AEAD round trips and X25519 of tls.md §9 (differential with `--no-opt` and the x86-64
  oracle).
- Each new codegen rule of P1 comes with seeded mutations (a wrong `immr`, a rotation by `k + 1`, a carry with
  the wrong condition, a clobbered scratch register) that the crypto suite must catch before P1 merges.

Done for P1 (2026-11-21, at a3da71f). Each mutation was applied alone to the source, the compiler built by the seed
from it, then `zontan test std.tls_crypto` with `ZONTAN_TLS_VECTORS` (vectors, Wycheproof, Go sweeps) ran, and
`tests/golden.sh` when the suite passed:

| Mutation | Where | Caught by |
|---|---|---|
| a carry in that is not 0 or 1 accepted (`is_carry_in` always true) | words.zt | crypto suite: X25519 RFC 7748, Poly1305 and ChaCha20-Poly1305 RFC 8439, Wycheproof |
| the carry cache kept across a compare | codegen.zt, the per-instruction reset of `carry_flags` | golden `native/carries` (`carry_past_compare`) |
| a depth-checked inlined marker counted as a flag-safe point | codegen.zt `flag_safe_points` | golden `native/carries` (`carry_past_depth_check`: the build stops at codegen's "a carry kept in the flags was clobbered") |
| x1 dropped from the scratch clobber mask | regalloc.zt `scratch_clobbers` | crypto suite: the test image exits 1 before its first test; golden fails broadly |
| a parameter kept in its argument register across a call | regalloc.zt `free_home` | crypto suite: the test image dies with SIGSEGV before its first test |
| inner frames of a nested-inline chain dropped | inline.zt `inlined_site` | golden `ir/abort_nested_inline`, `ir/abort_index` |
| writer taint dropped | tests/tls/constant_time.zt | golden `constant_time ir`, `x64`, `bad` |
| no `cmc` before `adc`/`sbb` after flags of the other kind | x64_translate.zt `emit_carrying` | `tools/oracle_x64.sh test std.tls_crypto`: Poly1305, ChaCha20-Poly1305, Go sweep digest |

Since 2026-12-14 the two `regalloc.zt` rows are also caught at build time by the allocation validator
([memory-safety](notes/memory-safety.md) §5.5.1), in its record form; the strict self-build stops:

- x1 dropped from `scratch_clobbers`: `regalloc: user f0 main b0 v0 A4: its home is a place a call writes at any time`
- `free_home` without the pool test: `regalloc: user f1 run_command b0 v0 A3: its home holds nothing: an operation
  that does not keep scratch cleared it`

The crypto suite alone missed the two flag rules and the trace chain: the ported code never puts a compare or a
depth-checked marker between a carry out and the add-with-carry that reads it, and its call chains abort nowhere.
`tests/native/carries.zt` gained the two functions, called through function values so they stay out of line.

## 6. Other findings

- **The x86-64 translator is part of every codegen decision**: any arm64 form that generic codegen starts to emit
  must be decoded and translated (§1, item 7).
- **Build time**: `build std.tls_crypto --test` takes 0.11-0.12 s (0.12-0.13 s with the probe compiler) against
  tls.md §8's 0.2 s for a whole https client, before T2-T4 add about 5,000 lines. Each TLS stage records it.
  After T2 (macOS M4 Pro): 0.13-0.14 s at c0edb1e -> 0.46-0.48 s, with `std.tls_fiat`'s 3,739 generated lines and
  2,765 more in `tls_crypto.zt` (ports and tests). T2 alone is over the 0.2 s budget; the test binary is 2.13 MB Mach-O.
  After T3 (same machine, 24a5e90): `build std.tls_crypto --test` 0.37 s (compiler work since T2), `build
  std.tls_x509 --test` 0.56-0.57 s with 4,900 more lines (`tls_x509.zt`) and the 209 KB generated `tls_roots.zt` (gone in sources S3: the loader builds the store from the host bundle);
  the test binary is 2.52 MB Mach-O. Compiler peak RSS 86.6 MB (85.5 MB for the tls_crypto test build; budget 64 MB).
  After T4 (a63d07a): `build std.tls --test` 0.55-0.61 s with 2,120 lines of port and 900 of tests in `tls.zt`
  (`build std.tls_x509 --test` 0.53 s on the same tree), compiler peak 88.4 MB, test binary 2.41 MB Mach-O.
- **Code size**: tls_crypto's code is 91.9 KB on arm64 (75.0 KB with the probe), well inside the 1 MB https binary.
  After T2, measured as the sum of `nm -S` text symbols defined in `tls_crypto.zt` and `tls_fiat.zt` of a
  `--target linux-arm64` test build, tests excluded: 127.0 KB at c0edb1e (the 91.9 KB above counted differently)
  -> 393.8 KB, plus the 88,064-byte P-256 table in read-only data. Largest functions: `unhex` 13.0 KB (a test helper
  over hex constants, absent from an https binary), `xor_key_stream_blocks_generic` 9.1 KB, `p521_from_bytes` 9.0,
  `p384_from_bytes` 6.6, `p521_square` 6.4, `p521_mul` 6.4, `nat_exp` 5.9, `p256_element_invert` 5.4,
  `p384_element_invert` 5.2. With the table, T2's code alone is about half of the 1 MB https binary before x509,
  the handshake and the roots. No curve is dropped: the size and build-time budgets are re-checked by T3-T5's
  binary-size and build rows of tls.md §8, where the levers are codegen size (unrolled fiat code, abort stubs per
  check) rather than the port.
  After T3, counted the same way over the functions of `tls_x509.zt` (no name is shared with the crypto modules):
  301.1 KB of port code plus 27.3 KB of test helpers, and the 52,189-byte root store in read-only data. Largest:
  `process_extensions` 10.8 KB, `parse_certificate_prefix` 10.7, `get_values` 9.1, `chain_constraints_check` 8.3,
  `pem_decode` 8.3, `get_signature_algorithm_from_ai` 6.2, `parse_time_layout` 6.1. T2 + T3 come to about 835 KB of
  the 1 MB https binary before the handshake and the runtime, so T4 must either fit in what is left or take the
  codegen-size levers above (the parser's many early-return checks each carry their own error path).
  After T4, counted the same way over `tls.zt` in a `--target linux-arm64` build of `std.tls --test`: 182.5 KB of
  port code plus 31.4 KB of test helpers (`unhex` and below). Largest: `read_record_or_ccs` 18.8 KB,
  `unmarshal_server_hello` 12.3, `marshal_client_hello` 9.6, `process_hello_retry_request` 5.5,
  `read_server_certificate` 5.1, `handshake_tls13` 4.9. T2-T4 now come to about 1,018 KB, so the 1 MB https binary
  is out of reach without the codegen-size levers, all in the compiler rather than the ports: one shared error
  path per function for the `Failure` values and interpolated texts that every early return builds today
  (`read_record_or_ccs` is mostly such paths), shared abort stubs per check kind, no inlining of large callees
  into more than one caller, and rolled loops for fiat's unrolled field code. T5 measures the real `http_get`
  binary against the budget and picks among them.
  After T5 step 7: the real https `http_get` binary is 1,114,448 bytes stripped (linux-arm64, `.text` 1,054,740),
  65,872 bytes over; none of the levers was cheap, so step 7 recorded them (tls.md §8) and changed nothing. The
  first lever outside codegen: std.crypto's run-time hash choice links MD5 and SHA-1 (20.6 KB) into every hashing
  program.
- **Frames**: every IR value has its own stack slot (`fe_mul` 6.2 KB); not a measured cost on the M4, shared slots
  are optional in P1 item 6.

## 7. Stages

| Stage | Scope | Done when |
|---|---|---|
| T1 part 2 | unchanged, minus ChaCha20 and X25519 kernels; records ChaCha20-Poly1305 and X25519 against their targets | tls.md §12 row T1, with the ChaCha20 and X25519 targets moved to P1 |
| P1 (after T1 merges, before T2) | §1 items 1-7, §2 checker and branch report, §4 word check and Go sweeps, §5 mutations | §1 "Done when" |
| T4, T5 | §3 zeroing | their own rows |
