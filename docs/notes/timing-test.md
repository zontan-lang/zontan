# A statistical timing test for code that handles secrets

Status: APPROVED by the user 2026-12-11, all of §10 (item 7: §2 stands as Zontan's own design with the paper named as
its origin). Reviewed once by a separate agent (top tier, security review, 2026-12-11); its findings are worked in (§10,
"Changed after review"). Nothing is built yet; CT1 is next. Branch `timing-note` (from main a4ce7eb6).
Step 3 of the reinvention direction ([direction](../direction.md) §9, approved 2026-12-11): this note designs the test;
no code was written before the user approved §10. The probes of §4 and §5 ran on 2026-12-11 with the compiler of
a4ce7eb6 and the timer that exists today (`monotonic_nanos`); their programs are scratch files, not part of the tree.

The question: TLS and the cryptography are Zontan's own code. The constant-time rules ([crypto](../crypto.md) §4,
[TLS](../tls.md) §5) are held by a static check: an IR checker that taints the secret parameters of the public entries,
plus the branch report of the branches codegen and the x86-64 translator add below the IR ([port
limits](../port-limits.md) §2, stage P1). Nothing measures how long the code takes on a real CPU. What test does,
how sensitive is it, where does it run, and what must it show before TLS may be called production-ready (direction §9
item 4, [TLS](../tls.md) §5)?

## Decisions at a glance

| Question | Decision |
|---|---|
| Method | Fixed-against-random leakage detection on execution time (§2): each sample runs the code on either a fixed secret or fresh random ones, the class drawn at random per sample; the two time distributions are compared by Welch's t-test and a test on the tail |
| Rule found by the probe | The two classes must give the same public result (equal or not, accepted or rejected, `Ok` or `Err`). A class design that breaks it flagged `constant_time_equal`, t = −30, in a run where the code is fine (§3) |
| Inputs | Prepared in blocks before timing from a seeded generator; a fresh random secret for every call of the random class; each call's secret and public inputs copied into one staging buffer per call position before the first counter read, so both classes pass the same objects at the same addresses (§3) |
| Timer | A new internal intrinsic `read_counter` in `std.native` (arm64 `isb; mrs cntvct_el0; isb`, x86-64 `lfence; rdtsc; lfence`), not public, no SPEC change. Today's `monotonic_nanos` steps by 1 µs on macOS and costs 122-229 ns per call on Linux (§4) |
| Statistics | Per row 17: Welch's t on the times (first order) and on squared deviations from the class mean (second order), each with no crop and with crops at five pooled percentiles (50th to 99th) taken from the previous block; and per crop a two-proportion z-test on the kept fractions (§2, §5) |
| Threshold | Any \|t\| or \|z\| > 4.5 flags a row; a flagged row runs again at four times the samples with a new seed and fails only if it is flagged again |
| Sensitivity | Every row states δ95, the constant extra time per call it catches with 95% probability, corrected for the share of a shift that a crop passes: δ95 = 12.3·σ_c/(a_c·√N_c), the smallest over the crops (§2) |
| Bar | δ95 ≤ max(1 ns, 10⁻⁴ × the row's recorded quiet median) per call, at least 10⁶ samples, at most 10 minutes per row. The relative term binds only on X25519 and P-256, where a single secret-dependent branch is **not** excluded; the reason is that the client's secret-key operations are ephemeral (§5) |
| Controls | Every run: an injected leak sized by measurement at 1.5 × δ95 in a long and a batched row, and `==` on `Bytes` (must flag); both classes random per module, both classes fixed, and an empty target (must pass). The gate run adds a branching ladder mutant and the record padding scan (must flag). A run whose controls misbehave counts for nothing |
| Hosts | Ubuntu x86-64 (i5-13500): one performance core and one efficiency core, two microarchitectures; the Linux arm64 container on the M4 Pro, one pinned vCPU; macOS on the M4 Pro. Each run holds that machine's verify locks |
| Frequency, load | Not controlled by root settings: random class order turns drift and other load into variance, which shows as a larger δ95, never as a pass. Load is a start condition (gate run: below 1) and a record per block |
| Where | `tools/timing/` in Zontan: the measuring loop in an overlay module loaded with `ZONTAN_STD_DIR` (it needs `std.native` and the internal TLS modules), statistics and the host driver as a normal program. Not timed in verify; verify checks the timed loop's IR |
| When | Quick mode (10⁵ samples per row, 5-15 minutes per host target) by the session that touches secret code; the full gate run (about 12 hours of machine time, overnight) before TLS is called production-ready and before each release that lists TLS |
| Stages | CT1 timer, tool, two rows and the controls; CT2 every row of §3 and the gate controls; CT3 the gate run on all hosts. After approval; CT3's result and the outside review together decide the TLS claim |

## 1. What the test can show and what it cannot

- **It finds a timing difference between inputs, measured at a public entry.** A row compares the time of one entry
  (`x25519`, `aes_gcm_open_raw`, ...) on a fixed secret with its time on random secrets. A difference means the time
  depends on the secret; no difference within the stated sensitivity means the test did not see one.
- **It sees what the static check cannot.** The IR checker and the branch report see branches and indices that Zontan
  emits. They do not see instructions whose latency depends on their operands on a given CPU (multiplication,
  division, shifts on some cores), the cost of runtime paths (allocation, reference counts) that could depend on data,
  the x86-64 translator's output as it runs on real hardware, or whether DIT holds what Arm says it does on the M4.
  The test sees all of these, on the CPUs it runs on.
- **It does not prove constant time.** A pass bounds three things for the classes it ran, on the CPUs it ran on, at
  its sample count: a constant extra time per call (δ95), an extra spread (the second order, §2) and a slow path taken
  by a share of calls (the z-test, §2). A leak that the chosen fixed values do not provoke, that hides below these
  bounds, or that shows only on another CPU stays unseen. On the X25519 and P-256 rows the bar does not exclude a
  single secret-dependent branch (§5). The static check stays the main guard; the dynamic test is the second.
- **It measures the harness's copy of each entry.** The timed loop calls the entry from the tool's overlay module; the
  optimizer may inline it there, and the process has one memory layout. Production call sites (the record layer
  calling the AEAD, the handshake calling X25519) compile the entry in their own context; only the static check covers
  that code.
- **Out of scope.** Cache state left for another process (the test measures the caller's own time), power and
  electromagnetic channels, speculative execution, and the network-level timing of a whole handshake (§9).

## 2. Method

Zontan's own design (user decision 2026-12-11, §10 item 7). Its origin is the paper by Reparaz, Balasch and
Verbauwhede, "Dude, is my code constant time?" (DATE 2017), whose text was not read (see "Sources"); the steps are:

1. Measure the execution time of the code for two classes of input: a **fixed** value and a **random** value, fresh
   for each measurement. The class of each measurement is chosen at random, so that slow changes in the machine
   (frequency, other load) fall on both classes alike.
2. **Post-process**: crop measurements above a threshold that does not depend on the class (the time distributions
   have a long right tail from interrupts and scheduling), possibly at several thresholds; optionally a higher-order
   preprocessing (a centered product) for differences that are not in the mean.
3. **Test** whether the two distributions differ: Welch's t-test, computed online; a non-parametric test such as
   Kolmogorov-Smirnov is an alternative. A |t| above 4.5 is taken as evidence of a leak (the threshold used in
   leakage-assessment practice).

Zontan's choices on top of that, each argued in the section named:

- The class rule (same public result), a fresh secret per call and the staging buffers (§3).
- The timer (§4).
- Crops at five pooled percentiles from the previous block; the crop correction of δ95; the second order as Welch's t
  on squared deviations; the z-test on the kept fractions; the confirm-by-rerun rule; the bar (§2, §5).
- The controls (§6) and the host rules (§7).

**Statistics** (textbook, except the crop correction, which is derived here):

- *First order.* With two classes of about N_c/2 kept samples each and a common standard deviation σ_c after a crop,
  the standard error of the difference of means is 2σ_c/√N_c; for large N Welch's t is close to a standard normal
  under no difference, so P(|t| > 4.5) ≈ 6.8 × 10⁻⁶ per statistic.
- *Crop correction.* A crop at a fixed threshold T passes only a share a_c of a constant extra time δ into the
  cropped mean, because a shifted sample near T leaves the kept set: a_c = 1 − f(T)·(T − m_c)/q_c, with f the density
  of the pooled times at T, m_c the pooled cropped mean and q_c the kept fraction. For a normal body a_c is 0.37,
  0.54, 0.71, 0.81 and 0.94 at the 50th, 75th, 90th, 95th and 99th percentiles, and 1 with no crop. The probe of §5
  shows it: an injected difference of about 80 ns moved the p90-cropped mean by 51 ns (0.64).
- *δ95.* A shift δ is flagged with probability 95% when a_c·δ ≥ (4.5 + 1.645)·2σ_c/√N_c, so per crop
  δ95_c = 12.3·σ_c/(a_c·√N_c). The row's δ95 is the smallest δ95_c: that crop alone catches a shift of that size with
  probability 95%. A crop is skipped, and never meets the bar, when either class has σ_c = 0, when the kept samples
  hold fewer than 20 distinct timer values, or when a_c < 0.2.
- *Second order.* Per class the variance M2/n is the mean and M4/n − (M2/n)² the variance of the squared deviations
  (one-pass central moments to the fourth); using the class's own mean biases it by order 1/n. It catches an extra
  secret-dependent jitter of standard deviation s in one class when s ≳ 4.2·σ·N^(−1/4) (about 27 ns for σ = 250 ns and
  N = 2 × 10⁶, normal body, no crop); the tool reports it per crop.
- *Tail.* Per crop, the kept fractions of the two classes are compared by a two-proportion z-test,
  z = (q_F − q_R)/√(q(1 − q)(1/n_F + 1/n_R)), q pooled. A slow path that a few random-class calls take (a leading zero
  byte of a derived secret, say) moves samples above the threshold, where the cropped means never see them and the
  uncropped mean drowns them in the tail; the review's simulation of 0.4% of calls taking 2 µs more (8 ns of mean
  difference) was flagged by the first order in 1 run of 20 and by the z-test in 20 of 20.
- All statistics are computed once, at the end of the row, from the per-class counts and moments.

## 3. Targets and input classes

A **row** is one entry, one fixed value, and the random class against it. In every row:

- **Secret inputs** differ by class: a copy of the fixed value, or a fresh random value of the same length for every
  call.
- **Public inputs** (lengths, nonces, associated data, the peer's point, the hash choice) are the same in both
  classes: one value per row, not per class. One exception: in the open rows the ciphertext and the tag are computed
  from the class's key (sealed outside the timed region), so they differ by class; the plaintext is all zero in both
  classes, so the public result (`Ok` and the plaintext) is the same.
- **The public result is the same in both classes.** Each sample records its public outcome (`Ok` or `Err`, accept or
  reject, equal or not) after the second counter read; a block whose outcomes differ stops the row, which is refused.
  The first block shows it.

The probe that found the rule (Linux arm64 container, `constant_time_equal` on 32 bytes, 16 calls per sample, 200,000
samples): with the fixed class **equal** to the reference and the random class unequal, the row flagged with t = −30
(p90 crop) and −34 (p99); with the fixed class equal to the reference except its last byte (both classes unequal),
the largest |t| over all crops was 1.04. The kernel is the same in both runs; what differed was the harness's
handling of a `true` against a `false`. Equality is public (the caller acts on it), so the test must hold it fixed.

**Inputs.** Prepared in blocks before timing. Per sample the class is drawn from `std.rand` (SplitMix64, seeded per
row; the seed is recorded); per call a slot holds the secret (a copy of the fixed value, or fresh random bytes) and a
copy of the public inputs, so both classes read the same amount of freshly written memory. Before the first counter
read, each call's slot is copied (`put_range`) into the staging buffer of its call position; the same buffers serve
every sample, so both classes pass the same objects at the same addresses, and no input of the entry is
loop-invariant.

**Several fixed values.** A fixed value that happens to take the average time hides a leak from the first-order test;
each entry therefore gets fixed values at the extremes of what could matter (all-zero, all-ones, alternating bits,
smallest and largest in range) plus one pseudo-random value. The second order and the z-test catch part of the rest.

**Rule for the row list: every public entry of the static checker's list (`tests/tls/constant_time.zt`) has at least
one row**, except the RSA verification entries (public data); the `std.crypto` functions that take secrets have rows
of their own.

| Family (module) | Entry | Secret | Fixed values | Public, same in both classes | Rows |
|---|---|---|---|---|---|
| X25519 (`std.tls_x25519`) | `x25519` | scalar | 32 bytes 0x00, 0xff, 0x55; pseudo-random | u = 9 | 4 |
| | `x25519`, field values | the peer's u (stands for the ladder's field values) | u = 9, p − 2, 2²⁵⁵ − 1 (non-canonical), each checked to give `Ok` | one pseudo-random scalar | 3 |
| | `x25519_base` | scalar | pseudo-random (the extremes: `x25519` on u = 9 is the same ladder) | none | 1 |
| P-256 (`std.tls_ec`) | `p256_ecdh_shared`, `p256_ecdh_public` | scalar | 1, n − 1, alternating bits below n, pseudo-random | the peer's point (valid), for shared | 4 + 4 |
| | `p256_ecdh_scalar_in_range` | scalar (in range in both classes) | 1, n − 1 | none | 2 |
| AEAD seal (`std.tls_cipher`) | `aes_gcm_seal_raw` (128 and 256), `_seal_in_place`, `_seal_into`, `_seal_framed`; `chacha20_poly1305_seal_raw`, `_seal_into`, `_seal_framed` | key; plaintext | zero key and plaintext; pseudo-random | nonce, associated data, 256-byte length | 16 |
| AEAD open | `aes_gcm_open_raw` (128 and 256), `_open_range`, `_open_framed`; `chacha20_poly1305_open_raw`, `_open_range`, `_open_framed` | key (valid ciphertext per sample, see above) | zero key; pseudo-random | nonce, associated data, length | 14 |
| | the same six entries, forged tag | the tag (rejected in both classes) | the right tag with its last byte flipped | key, ciphertext | 6 |
| Keys (`std.tls_keys`) | `hmac` SHA-256 and SHA-384; `hkdf_extract` (the secret is the HMAC message); `hkdf_expand`; `prf` | key or secret | zero; pseudo-random | message, label, context, lengths | 10 |
| | `expand_label`, `derive_secret`, `handshake_secret`, `master_secret`, `traffic_keys`, `finished_mac`, `updated_secret`, `extended_master_secret`, `key_block`, `finished_data`, `erase`, `erase_keys` | the secret | pseudo-random | labels, transcript hash, lengths | 12 |
| `std.crypto` | `constant_time_equal`, 32 and 48 bytes | one operand (unequal in both classes) | the reference with its last byte flipped | the reference | 2 |
| | `hmac_sha256`, `hmac_sha384`, `hmac_sha512`; `sha256`, `sha384`, `sha512` of a secret | key; data | zero; pseudo-random | message, lengths | 12 |
| | `pbkdf2_sha256` at 4 iterations (public; each iteration is the same HMAC, so 1,000 adds time, not coverage) | password | zero; pseudo-random | salt, length | 2 |
| Record (`std.tls_record`) | record seal and open, AES-128-GCM and ChaCha20-Poly1305, same padding length | record content | zero content | keys, padding length, record length | 4 |

96 target rows; 16 of them are long (X25519 and P-256 shared and public), the rest batched. `std.crypto`'s AEAD
functions call the framed entries and are covered by their rows.

**Batches.** An entry shorter than 2 µs runs several times per sample: the tool picks, at the start of the row, the
smallest batch whose median sample spans at least 2 µs (48 steps of the arm64 counter), and records it. Every call
of a sample has its own secret (fresh in the random class) and its own staging buffer, so a branch predictor or a
cache cannot learn the random class's secret within a sample, and a per-call leak d adds k·d to a sample of batch k;
δ95 is computed per sample and divided by the batch for the per-call bar. Every call's result goes into a sink,
printed at the end.

**What the timed loop must look like.** Checked automatically for every row whenever the tool is built (verify
included), on the final IR of the timed function: both counter reads are inside the sample loop; every instruction
that uses a value derived from the staging buffers lies between the two reads, except, after the second read, the
outcome record and the sink update; the sink takes every call's result. The entry may be inlined (the optimizer
treats the overlay as any caller; §1 says what that leaves out); the rule is about where its work is, not about call
instructions. The sink of the warm-up block is compared with the sink of an untimed pass over the same inputs.

**Excluded, with the reason.** Signature verification (RSA, ECDSA) and certificate parsing work on public data and
may branch ([TLS](../tls.md) §5). `hex` and `base64` make no timing promise ([crypto](../crypto.md) §4).
`random_bytes` is the OS's. The handshake as a whole (§9). The record padding scan with a varying padding length is
the accepted leak of TLS §5; it is a control (§6), not a target.

**Paths covered per host.** On arm64 the AES-GCM, SHA and comparison kernels run (the Linux container and macOS both
report the AES, PMULL, SHA and DIT features); on x86-64 the bitsliced AES, the GHASH reference and the SHA reference
code run, translated. The arm64 run of the reference code is not covered (dispatch is by CPU feature; §12).

## 4. The timer

Probe of `monotonic_nanos()` (the only timer a Zontan program has today), 2,000,000 back-to-back calls:

| Host | What it calls | Cost per call | Smallest step |
|---|---|---|---|
| macOS (Darwin 25.6), M4 Pro | libSystem `clock_gettime`, clock 6 (`CLOCK_MONOTONIC`) | 22 ns | 1,000 ns: 1,955,752 of the 2,000,000 differences were 0 |
| Linux arm64 container (Colima VM on the M4 Pro) | raw `clock_gettime` syscall, `arch_sys_counter` clock source | 167 ns | 41.7 ns (the 24 MHz counter) |
| Ubuntu x86-64, i5-13500, performance core | raw syscall, `tsc` clock source | 122 ns | 1 ns |
| the same, efficiency core | raw syscall | 229 ns | 1 ns |

What it does to the test: on macOS a 20 µs X25519 call lands on 20,000 or 21,000 ns, and the standard deviation after
the p90 crop is 508 ns against 251 ns in the pinned container (§5); an injected leak of about 80 ns reached t = 14.1
on macOS and 40.6 in the container at the same 200,000 samples, and the "equal" design of §3 that the container
flagged at −30 stayed below 2.9 on macOS. On Linux each sample carries two system calls (250-450 ns), with their own
tail, inside the timed region.

Options:

| Option | Resolution | Cost to build | Verdict |
|---|---|---|---|
| A. `monotonic_nanos` as it is | 1 µs macOS, 41.7 ns Linux arm64, 1 ns x86-64; a system call per read on Linux | none | rejected: macOS needs about 4 times the samples for the same δ95, and short entries are dominated by the system call |
| B. Internal intrinsic `read_counter() -> Int` in `std.native` | 41.7 ns arm64 (CNTVCT_EL0 at 24 MHz on the M4, in the VM too), one TSC tick on x86-64 | codegen already emits `mrs cntvct_el0` for its own use (`compiler/regions.zt`, `desktop.zt`, encoder `read_counter` in `arm64.zt`), and the translator already turns it into `rdtsc` (`emit_read_counter`); new: the `std.native` entry and its codegen case, an `isb` encoder with its vector, its decode in `x64_decode.zt` into `lfence`, a wasm build error. Estimated 50-100 lines with tests | **chosen** |
| C. Cycle counters (PMU) | one cycle | arm64: not readable at EL0 on macOS, and the Colima VM has no PMU; Linux: `perf_event_open`, permissions, a system call or a mapped page per read | rejected; trigger: a host where B's resolution is the limit (an arm64 server whose counter runs at 1 GHz makes B as fine as C) |
| D. A better `monotonic_nanos` (vDSO on Linux, a nanosecond clock on macOS) | 41.7 ns arm64 (same counter underneath), about 1 ns x86-64, still a library call | the vDSO must be found and parsed in a static binary; changes a public function's behaviour for every program | not for this test; listed as a finding (§12) |

B in detail:

- `read_counter()` returns the counter as an `Int`. The barriers keep the read from moving across the measured code:
  `isb` before and after on arm64, `lfence` before and after on x86-64. The intrinsic is treated by the optimizer as
  `monotonic_nanos` is (never hoisted, merged or moved); the IR rule of §3 checks the timed loop of every row.
- Only `<std>/` modules and the overlay of §8 can import it. It is not public API: a public cycle counter would be a
  SPEC addition with its own design.
- Ticks become nanoseconds only in reports: the tool times 1 s of `monotonic_nanos` against `read_counter` at start.
  The translator's `X86_COUNTER_FREQUENCY` (1 GHz, used by the parallel runtime's probe) is not used.
- With 41.7 ns steps the class means stay unbiased because a sample's start is spread uniformly against the tick
  (the quantization adds about 12 ns, step/√12, to σ); every sample spans at least 2 µs, 48 steps (§3).

## 5. Statistic, samples and run time

**Per row**: a warm-up block of 10,000 samples (both classes pooled, then discarded) fixes the first five crop
thresholds, at the 50th, 75th, 90th, 95th and 99th percentiles, with ties kept below the threshold. Then samples are
taken in blocks (inputs prepared, then timed; 10,000 samples, fewer for large batches so that a block's slots fit in
8 MiB), and each block is cropped at the pooled percentiles of the block before it, so a slow drift of the machine
moves the thresholds with it. The thresholds never depend on a sample's class, so under no difference the crop cannot
create one. Per class and per crop the count, mean, M2, M3 and M4 are updated online, and per crop the samples within
±1% of the median around the threshold are counted for f(T); nothing else is stored, so N has no memory limit. The row
reports, per crop, the kept fraction, a_c, σ_c, both t values, z, δ95_c and the second-order sensitivity.

Probe results (timer A, fixed against random, 200,000 samples unless noted):

| Host | Row | Median | σ after p90 crop | Largest \|t\| |
|---|---|---|---|---|
| Linux arm64 container, `--cpuset-cpus 2` | `x25519`, pseudo-random fixed scalar | 21.0 µs | 251 ns | 1.07 (δ95 at this N, crop-corrected: about 11 ns) |
| same | `x25519` plus an injected branch on scalar bit 3 doing about 160 ns of work (fixed class has the bit) | 21.0 µs | 267 ns | 40.6 at p90; 19.3 at p50; 6.1 uncropped |
| same | `constant_time_equal` × 16, both classes unequal (400,000 samples) | 250 ns | 20.9 ns | 1.04 |
| same, not pinned | `==` on `Bytes` × 16, both classes unequal | 208 ns | | 189 (p90) |
| same, not pinned | empty target | 167 ns | | 1.78 |
| same, not pinned | `x25519`, both classes random (100,000) | | | 1.83 |
| same, not pinned | injected branch, 100,000 samples | | | 19.7 (p90) |
| macOS | `x25519` | 20.0 µs | 508 ns | 1.78 |
| macOS | injected branch | | 503 ns | 14.1 |
| Ubuntu x86-64, performance core (`taskset -c 4`), load 3 falling | `x25519` | 97.6 µs (p1 52.6 µs: another session's process still ran) | | 1.64 |
| same | injected branch (mean difference 61 ns) | 53.9 µs | ~600 ns, rough (§12) | 22.6 at p90 |
| same | `constant_time_equal` × 16 (400,000) | 248 ns | | 3.49 at p50, 1.12 at p90 |
| same | `==` × 16 | 473 ns | | 1,115 at p90 |
| Ubuntu x86-64, efficiency core (`taskset -c 16`) | `x25519` | 136 µs | | 1.01 |
| same | injected branch (mean difference 103 ns) | 135 µs | ~1,400 ns, rough (§12) | 16.6 at p90 |
| same | `constant_time_equal` × 16 / `==` × 16 | 537 / 935 ns | | 1.02 / 5,373 |

What the probe settles: the uncropped t is weak (heavy tail: one sample of 2.3 ms); the p90 crop was the strongest in
every flagged row, and the p50 crop shrank a real leak (one run's p50 t had the wrong sign at 25,000 samples), so the
row keeps several crops and takes the smallest δ95; pinning halved σ and doubled t.

**False flags.** 17 statistics per row: under no difference a row flags with probability at most 1.16 × 10⁻⁴
(Bonferroni). A gate run has 104 must-pass rows per host target (96 targets, 8 controls) on 4 host targets: a sound
row flags first with probability under 5%, and the rerun at 4N (new seed, its own cap of 40 minutes) turns that into
a failure with probability about 5.6 × 10⁻⁶. A real leak near the threshold doubles its t at 4N. A first flag that the
rerun does not confirm is listed in the results with its numbers.

**The bar.** N is the smallest that reaches δ95 ≤ max(1 ns, 10⁻⁴ × quiet median) per call, at least 10⁶ samples, at
most 10 minutes per row; a row stopped by the cap reports the δ95 it reached, and that is a missed bar for the user.

- *Why 1 ns.* A single branch whose direction follows a secret bit costs, on the CPUs here, a misprediction of roughly
  10-20 cycles (2-5 ns) on about half of the random-class calls and none in the fixed class, so its mean difference is
  1-2.5 ns per call (general knowledge of these cores, not measured for this note). A 1 ns δ95 catches it with
  probability 95% or more; 2 ns would catch a 1.5 ns branch only about half the time.
- *The relative term* binds only on entries whose quiet median is above 10 µs: X25519 (2.1 ns on arm64, 5.4 and
  13.6 ns on x86-64) and P-256 (4.3 to 60 ns). There it is a cost decision: an absolute 2 ns on P-256 shared would
  take about 3 hours per row on arm64. It leaves a single secret-dependent branch in these entries unexcluded. That is
  acceptable because the client's secret-key operations are ephemeral ([TLS](../tls.md) §5: X25519 is the only one,
  and P-256 ECDHE in TLS 1.2): each scalar is timed once by an attacker, while a per-bit leak in a ladder or a window
  loop adds hundreds of nanoseconds and is far above the bar. **Trigger:** static keys (server TLS, client
  certificates, signing) put those rows on the absolute bar.
- *Quiet median.* The relative term uses the row's median recorded by a gate run that met the start condition (§7),
  kept per host target in the tool's table, not the median of the run being judged: a slow or loaded run does not
  loosen its own bar. The first gate run on a new host records it.

Expected run time. Assumed: σ/median 1.2% after the p90 crop (the container's X25519), a_90 = 0.64 (the probe), the
x86-64 medians scaled from X25519 by 2.6 (performance core) and 6.5 (efficiency core), σ/median 1.1% and 1.0% there
(rough); the short rows are unmeasured (§12).

| Row family | Median per call, arm64 / x86-64 P / E | Bar | N | Time per row, arm64 / P / E |
|---|---|---|---|---|
| X25519 (8 rows, 2 controls) | 21 / 54 / 136 µs | 2.1 / 5.4 / 13.6 ns | 5.9 / 5.1 / 4.4 × 10⁶ | 2.1 / 4.6 / 10 min |
| P-256 shared (4 rows, 1 control) | 92 / 239 / 598 µs | 9.2 / 24 / 60 ns | as X25519 | 9 / 10 (cap) / 10 (cap) min |
| P-256 public (4 rows) | 43 / 112 / 280 µs | 4.3 / 11 / 28 ns | as X25519 | 4.2 / 9.5 / 10 (cap) min |
| short, batched (about 87 rows with controls) | 0.005-10 µs | 1 ns per call | 10⁶ to 6 × 10⁶ | 20 s to 1 min |

About 2.5 hours per arm64 host target, 3 hours on the x86-64 performance core and 4.5 hours on its efficiency core:
about 12 hours of machine time; with the Mac and the Ubuntu box measuring at the same time, about 7.5 hours of wall
time (overnight). The cap binds on P-256 on x86-64: by these estimates P-256 shared reaches about 1.4 times its bar on
the performance core and 2.1 times on the efficiency core (P-256 public there: 1.4 times). CT2 measures the real σ; then the user decides between a
longer cap for those rows (P-256 shared on the efficiency core would need about 45 minutes per row) and accepting the
δ95 reached. Quick mode: 10⁵ samples per row, 5 minutes per arm64 host target to 15 on the efficiency core; it
catches about 16 ns on X25519 on arm64 and leaks of a few ns per call in the batched rows.

## 6. Controls

A run without working controls proves nothing. Every run, on every host target, holds:

1. **An injected leak** (must flag), in the X25519 row and in the batched `constant_time_equal` row. The overlay wraps
   the entry in a branch on a secret bit that does extra work when the bit is set (the fixed value has it set). The
   class difference is not W/2 for work W: the random class also pays a misprediction on about half its calls, so it
   is (W − M)/2 with M of a few ns. The tool therefore measures it: at the start it runs the row at three large loop
   counts, fits the class difference against the count (slope and intercept, both reported), and sets the count for
   a difference of 1.5 × the row's δ95. Expected |t| ≈ 9.2 at the crop that gives δ95; missed with probability about
   10⁻⁶ if the size is right. It proves that the stated δ95 is real for a constant shift, in a long row and in a
   batched row; other shapes of leak rest on the second order and the z-test.
2. **`==` on `Bytes`** (must flag): the variable-time comparison that stops at the first difference, against
   `constant_time_equal` on the same classes (both unequal). Real code, nothing injected; the paper's memory
   comparison case. The probe flagged it at t = 189.
3. **Both classes random**, one row per module of §3, six (must pass): the "fixed" class draws random values too. A flag
   here means the harness, not the code, separates the classes.
4. **Both classes fixed**, one row (must pass): both classes use the same fixed value through their own slots; it
   checks that the class label itself, and the way each class's slots are filled, costs nothing.
5. **An empty target** (must pass): the timed region holds only the counter reads, with the staging copy before it as
   in every row; it bounds the timer's and the harness's own behaviour.

The gate run adds, on every host target:

6. **A branching ladder** (must flag): a mutant of `std.tls_f25519` whose masked swap is replaced by a branch on the
   scalar bit, loaded through `ZONTAN_STD_DIR` by the mutation runner `tools/mutants.zt` (merged into local main
   6d9a04b9 on 2026-12-11). The same mutant must also fail `tests/tls/constant_time.zt`: one mutant, both checks.
7. **The record padding scan** (must flag): TLS record open with the padding length varying by class. This is the
   leak [TLS](../tls.md) §5 accepts; the test must see it, and the row is reported as accepted, not failed.

A control that does not behave voids that host target's run: neither pass nor fail, reported to the user with its
numbers. A run voided by a must-pass control (3, 4 or 5) means the harness separates the classes; its cause is found
and fixed before the next attempt. Every gate attempt, void ones included, is recorded (§8).

## 7. Hosts, load and frequency

| Host target | How it runs | Locks | Notes |
|---|---|---|---|
| Ubuntu x86-64 (the verify host), performance core | `taskset -c 4` | `host` | the tool reads the core's hyperthread sibling from the topology files and records the sibling's busy share; governor `powersave` (intel_pstate), turbo on; `constant_tsc nonstop_tsc`; CPUID family, model, stepping and core type recorded |
| the same, efficiency core | `taskset -c 16` | `host` | a second x86-64 microarchitecture on the same machine |
| Linux arm64 container on the M4 Pro | `docker run --cpuset-cpus 2` in the Colima VM | `docker` and `mac` | the VM's vCPUs are threads the Mac schedules, so the Mac's own load counts |
| macOS, M4 Pro | native, no pinning (macOS has no user-level affinity) | `mac` and `docker` | P and E cores: a move shows as a second mode, the same for both classes |

- **Load.** Other programs cannot favour a class: the class order is random and unknown to them. Their noise widens
  σ, so it shows as a larger δ95 and at worst a missed bar; it cannot turn a leak into a pass. Load is therefore a
  start condition and a record, not a validity rule: the gate run waits for a load average below 1 before each host
  target and records the load average and the sibling's busy share for every block; quick mode records only. The tool
  holds the verify locks of the machine it measures (`tools/verify/lock.sh`; the container and macOS share the Mac,
  so they take both `docker` and `mac`), so another session's verify waits rather than runs beside it. (The x86-64
  box ran at load 23-35 for most of this note's session.)
- **The Mac stays idle** while its two host targets run, about 5 hours of the gate run: the user's own work on it
  would widen σ and waste the run.
- **Frequency.** Not set: changing the governor needs root, and the random class order makes drift a variance, not a
  bias; the per-block thresholds (§5) follow it. Pinning removes the largest part (σ halved in the probe). The
  governor and the turbo state are recorded.
- **DIT.** The entries set DIT on arm64 and leave it set (crypto §11), so the test measures what production runs.
- **DOITM** (x86-64): Intel's data-operand-independent timing mode is a model-specific register that only the kernel
  or root sets. It is left as the box boots; the test measures what a program on that box gets (§12).
- **A second x86-64 box** (the second Ubuntu box, i5-10400) adds a third x86-64 microarchitecture when
  it is reachable; it was not on 2026-12-11. Optional.
- **The M4's efficiency cores** are not a host target: macOS gives no affinity, and the container's vCPU runs where
  macOS puts it (§12).

## 8. Where the code lives and what it records

- `tools/timing/std/timing_targets.zt`, module `timing_targets`: the timed loop and the row table (entries, fixed
  values, the injected leak). It is loaded with `ZONTAN_STD_DIR=tools/timing/std`, which gives it the rights of a
  standard body module: it may import `std.native` (`read_counter`, `put_range` for the staging buffers) and the
  internal `std.tls_*` modules. This is how `tests/builders/std` and `tools/ec_mutants.py` already work; the compiler
  does not change for it.
- `tools/timing/timing.zt`: a normal program that imports `timing_targets`, generates inputs, runs the warm-up and
  the blocks, keeps the counts and moments, computes the statistics and the verdict, and prints one line per row plus
  one JSON line per row (host, CPUID, governor, load and sibling share per block, seed, batch, N, median, per crop the
  kept fraction, a_c, σ_c, t1, t2, z, δ95_c, the injected leak's fit, verdict). Modes: `measure` (on this machine) and
  `hosts` (build for each target on the Mac, copy to the Ubuntu box and the container, take the locks, run,
  collect). Written in Zontan with `std.process`, as direction §9 asks.
- Results: the JSON lines of every gate attempt, void ones included, in `docs/notes/timing-test/<date>-<host>.jsonl`,
  and the table in §13 of this note (sources §4.1 item 8), written by the session that runs CT3; unconfirmed first
  flags are listed there.
- **Not timed in verify.** A run is minutes to hours and its result depends on the machine's state. Verify runs the
  tool's own `test` blocks (the statistics against textbook cases, the outcome check), builds the overlay, and checks
  the IR rule of §3 for every row; nothing is timed.
- **When it runs.** Quick mode by any session that changes `lib/std/tls_*.zt`, `lib/std/crypto.zt`, the hash or GCM
  kernels, `set_dit`, or the x86-64 translation of multiplication and selects; the full run before TLS is called
  production-ready and before each release that lists TLS. The handoff of such a change names the quick run.

## 9. Alternatives

- **Dynamic taint by an instrumented run** (marking secrets as undefined memory under a memory checker, as some C
  projects do): needs an outside tool on our static binaries and duplicates the IR taint check. Rejected.
- **A harness in C or Go calling Zontan code**: calling C is rejected for Zontan (direction), and the direction asks
  for the test in Zontan.
- **Kolmogorov-Smirnov instead of Welch.** It sees any difference of shape, but the arm64 times are on a 41.7 ns grid
  (ties everywhere) and it needs every sample stored and sorted. The second order covers the spread and the z-test the
  tail. Rejected; trigger: a leak that the controls show Welch and the z-test missing.
- **An absolute bar on every row.** Excludes a single branch in X25519 and P-256 too, at hours per row (§5).
  Rejected while those keys are ephemeral; trigger in §5.
- **Timing the whole handshake over loopback.** The network stack's jitter is orders of magnitude above the
  differences sought, and the handshake's inputs are not controllable per class. Rejected for now; a remote-timing
  experiment would be its own note.
- **Running in every verify.** Noisy, long, and dependent on other sessions' load (the x86-64 box at load 35 during
  this note). Rejected; quick mode serves sessions, and verify checks the IR rule.
- **One crop or one fixed value.** The probe shows a crop can shrink a real leak and §3 why one fixed value can hide
  one. Rejected.

## 10. For approval

1. **The method** (§2, §3): fixed against random secrets, random class order, cropping, Welch's t, threshold 4.5; the
   class rule (the public result is the same in both classes); a fresh secret per call and the staging buffers.
2. **The timer** (§4): a new internal intrinsic `read_counter` in `std.native`, arm64 `isb; mrs cntvct_el0; isb`,
   x86-64 `lfence; rdtsc; lfence`, no public API and no SPEC change. The alternative is today's `monotonic_nanos`
   (1 µs steps on macOS).
3. **The bar and what a pass excludes** (§1, §5): δ95 corrected for the crop, ≤ max(1 ns, 10⁻⁴ × quiet median) per
   call, at least 10⁶ samples, at most 10 minutes per row. On X25519 and P-256 a single secret-dependent branch is not
   excluded, because those keys are ephemeral; static keys or signing would move them to the absolute bar.
4. **The targets** (§3): every public entry of the static checker's list has a row (96 rows), and the exclusions
   (signature verification, `hex`, `base64`, `random_bytes`, the handshake as a whole).
5. **The controls** (§6): five in every run, two more in the gate run; a run whose controls misbehave is void.
6. **The hosts and the run** (§5, §7): four host targets (x86-64 performance and efficiency cores, Linux arm64
   container, macOS), the verify locks, load as a start condition, no root settings. The gate run takes about 12 hours
   of machine time, about 7.5 hours overnight, and **the Mac must stay idle for about 5 of them**. Dropping the
   efficiency core would save 4.5 hours of the Ubuntu box; recommended: keep it (a second x86-64 microarchitecture).
   The cap is expected to stop the P-256 rows on x86-64 short of their bar; the user decides that after CT2 with
   measured numbers.
7. **The paper.** It could not be opened in this session (see "Sources"). **Decided 2026-12-11:** §2 stands as
   Zontan's own design, with the paper named as its origin; no session checks §2 against the paper.
8. **The gate and the claim** (direction §9 item 4): "the timing test passes" means CT3: every target row passes or
   is an accepted leak, on all four host targets, with every control behaving and every δ95 within the bar or
   accepted by the user. What is published with the claim: the CPUs and the date, the §13 table with each row's δ95,
   and the limits of §1 (single branches on the public-key rows, other CPUs, production call sites). The outside
   review is separate and is still needed.
9. **Reviews** (§11): CT1 and CT2 each get one security review by a separate agent before they merge; CT2 because its
   row table and controls decide what the claim covers.

Decided in the note without approval: the statistics' details (crops, the z-test, the rerun rule; §2, §5) and where
the code lives and when it runs (§8).

Expensive to reverse: item 2, once other code uses the intrinsic (it is internal, so only std and tools would); and
item 8, because it is the meaning of a public claim. The bar, the rows and the hosts are constants of the tool and
cheap to change until the first gate result is published; after that they are part of what the claim means, and a
change needs a new gate run.

**Changed after review** (top tier, 2026-12-11; it derived the statistics, simulated them, read the final IR of a
scratch timed loop, and found the following, all taken):

- δ95 overstated for cropped statistics: now corrected by a_c and the kept count (§2); the X25519 row needs about
  5.9 × 10⁶ samples, not 2.2 × 10⁶.
- A slow path taken by a few calls passed at four times the bar: the z-test on kept fractions added (17 statistics,
  new false-flag numbers); zero-σ crops defined.
- Control 1 could not be sized by computation (the misprediction term): now measured by a fit; it lives in two rows.
- The bar's argument did not cover the long rows: 1 ns absolute, the relative term disclosed with its reason and
  trigger, and anchored to a recorded quiet median.
- The X25519 field-value row had no power: fixed u at the extremes with one fixed scalar.
- The batch argument and the IR bar did not hold (no per-call public argument for some entries, inlining, CSE,
  hoisting, a predictor learning a repeated secret): a fresh secret and staging buffer per call, an IR rule about
  where the work lies, checked for every row in verify, and the sink compared with an untimed pass.
- Thresholds from the previous block and a warm-up block (drift); unconfirmed flags and void attempts recorded; open
  rows' ciphertext named as the exception to equal public inputs; rows for every entry of the static checker's list;
  both-fixed control; the run time recomputed (about 12 hours, not 2); PBKDF2 at 4 iterations; second-order
  sensitivity stated; both Mac locks; load as a start condition; DOITM and the M4's efficiency cores named; the limit
  about the harness's copy (§1); a review for CT2; the approval list regrouped.
- Facts: P-256 is 92 µs shared and 43 µs public; the mutation runner is merged; the second Ubuntu box is named by
  address; CPUID recorded instead of a core name; the generator is `std.rand`.

## 11. Stages

| Stage | Content | Bars | Model |
|---|---|---|---|
| CT1 | `read_counter` (encoder, codegen, translator, wasm error, vectors); `tools/timing/` with the statistics, the outcome check, the per-call slots and staging buffers, the warm-up and per-block thresholds, the IR rule check, quick and full modes on one machine; rows for `constant_time_equal` and `x25519`; controls 1-5 | (1) every program that does not use `read_counter` builds to the same bytes on the three native targets; (2) the IR rule of §3 holds for both rows and is checked by the tool's build in verify; the machine code of both rows has the barriers around both reads; (3) the statistics (both t, z, a_c, δ95_c, second-order sensitivity) agree with a table computed outside Zontan on fixed data to 10⁻⁹ relative; (4) on the Linux arm64 container and on the x86-64 performance core: controls 1 and 2 flag, 3, 4 and 5 pass, the two target rows pass at the bar; (5) on the container's X25519 row, a_c measured with an injection of about 20 × δ95 agrees with the density estimate within 0.05 at every crop; (6) σ of the X25519 row with `read_counter` on macOS is reported against the 508 ns of §5 | large high |
| CT2 | every row of §3; controls 6 and 7; `hosts` mode; the JSON lines; the quiet medians recorded | (1) on all four host targets in full mode, every control behaves; (2) every row reports δ95; rows that miss the bar or flag are listed with numbers for the user, with the cap decision of §5; (3) the ladder mutant also fails `tests/tls/constant_time.zt` | large high |
| CT3 | the gate run: full mode, four host targets, quiet machines, the Mac idle; §13 written | §10 item 8 | mid low |

CT1 and CT2 are each reviewed once by a separate agent (security: top tier, or large tier if top tier is unavailable) before they
merge: CT1 for the timer and the statistics, CT2 for the row table and the gate controls. CT3 is a run and a record.
A missed bar or a flag that the rerun confirms goes to the user with its cause, as in the other notes; a confirmed
flag in a target row is a TLS bug, fixed in its own branch, and CT3 runs again.

## 12. Not measured

- `read_counter` itself: its cost per read, its σ on each host, and whether the barriers matter on the M4. The probe
  could only use `monotonic_nanos`; CT1 bar 6 measures it.
- a_c on real distributions: only the normal-body values and one probe value (0.64 at p90); CT1 bar 5 measures it.
- x86-64 on a quiet machine: its rows ran at 00:31 while another session's compiler build was ending (load 3.4
  falling to 2.9), which is why the first X25519 run's median is 97.6 µs against 53.9 µs in the next. σ there is
  derived by dividing an uncropped mean difference (standard error of tens of ns) by a cropped t, so it and the N
  built on it are rough. The `constant_time_equal` row's 3.49 at the p50 crop on the performance core is below the
  threshold and was not rerun; CT1 bar 4 runs it at full N.
- σ of every entry other than X25519 and the 16-call comparison; the run-time table assumes σ grows with the median,
  and the 20 s to 1 min per short row is a guess. PBKDF2's time per call was not measured.
- The x86-64 box's topology (which logical CPU is core 4's sibling): the tool reads it; this note did not.
- DOITM's state on the Ubuntu box, and whether the kernel sets it.
- The M4's efficiency cores: macOS gives no affinity; a background-priority run might keep the tool on them, untested.
- The arm64 run of the reference code (AES, GHASH, SHA) that CPUs without the crypto features would run; dispatch is
  by feature bit and the hosts here all have them.
- Other arm64 cores (Neoverse servers): only the M4's cores are reachable.
- Whether DIT changes any time on the M4: every arm64 run has it set, as production does.
- The cost of a mispredicted branch on these cores (the 1 ns of the bar comes from general knowledge).
- **Finding, not a decision of this note:** `monotonic_nanos` steps by 1 µs on macOS and is a raw system call of
  122-229 ns on Linux (no vDSO). Every program and std test that times itself (`bench_best` in `std.tls_x25519`
  for one) gets that resolution. A gap row is the user's call.

## 13. Results

Written by the session that runs CT3.

## Sources read and not opened

Read: this repository (direction §9; crypto §4 and §11; TLS §5 and §12; port limits §2 and §7; sources §4 and §4.1;
the notes checked-int and tls12 for form and the P-256 times; `compiler/rt.zt` and `codegen.zt` for
`monotonic_nanos` and the `std.rand` generator, `arm64.zt`, `regions.zt`, `x64_translate.zt` and `x64_decode.zt` for
the counter read, `check.zt` and `program.zt` for `ZONTAN_STD_DIR` and the internal-module rule, `inline.zt` and
`cse.zt` for what the optimizer may do to a timed loop; the entry signatures of `lib/std/tls_x25519.zt`, `tls_ec.zt`,
`tls_cipher.zt`, `tls_keys.zt`, `tls_record.zt`, `tls_f25519.zt` and `crypto.zt`; `tests/tls/constant_time.zt` for
the list of tainted entries; `tools/verify/lock.sh`; `tools/ec_mutants.py` for how a mutated std copy is loaded). The
probes were two scratch programs (a clock probe, and a fixed-against-random harness with an overlay module through
`ZONTAN_STD_DIR`) built with the compiler of a4ce7eb6 and run on the three hosts of §4; they are not kept. The review
checked the statistics by derivation and by a simulation, and read the final IR of a scratch timed loop; neither is
kept.

The method's origin is Reparaz, Balasch, Verbauwhede, "Dude, is my code constant time?" (DATE 2017; IACR ePrint
2016/1123), **from memory**: in this session a fetch of the ePrint PDF and of its abstract page returned HTTP 403,
and a direct download was refused by the session's permission rules, so the text was not read. The user decided (§10
item 7) that §2 stands as Zontan's own design with the paper named as its origin. The statistics (Welch's t-test, the normal
approximation, one-pass central moments, power for a two-sided test, the two-proportion z-test, the Bonferroni bound,
the mean of a truncated distribution) are textbook. The threshold 4.5 is the value used in leakage-assessment
practice; its origin was not checked. The barrier semantics of `isb` and `lfence`, DIT and DOITM are from general
knowledge of the Arm and Intel architectures; their manuals were not opened for this note.

Not opened: the source code of dudect or of any other timing-test tool, of any constant-time checker or memory
checker, and no copy of one on disk; the reviewer worked under the same rule.
