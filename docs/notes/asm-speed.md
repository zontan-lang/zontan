# Hand-written-assembly speed: what it means for Zontan, and the stages toward it

Status: design, 2026-11-28 (branch `asm-speed`, main at 7158c08). No compiler change is made here; the stages wait for
the user's approval. The focus order the user approved on 2026-11-28 (breadth before speed) freezes the speed
threads; stage A is measurement only and is the one stage that can run beside it, when the user says so.

The question: how can Zontan reach the speed of hand-written assembly? Taken literally, it cannot on every program,
and no compiler does: an assembly writer may drop checks, reorder float sums and pick the instruction set per CPU,
which direction §6.3 gives up. The useful form of the question: where does Zontan's machine code lose to the best
code another toolchain ships for the same algorithm and data layout, and what wins each loss back without a rule an
agent must plan around (direction §6.5: give-ups stay for the writer, the compiler and std pay the price back).

## Decisions at a glance

| Question | Decision |
|---|---|
| Baseline | Hand-written assembly is the baseline only where the other side's std ships it (Go's ChaCha20 NEON, P-256 field, AES-GCM, SHA). Everywhere else the baseline stays goal 4's best of C/C++, Rust and Go, with the clang -O3 / rustc `apple-m4` ceilings recorded (§1) |
| Plan bar | Every goal-4 program <= 1.10x the best in time and CPU, except a program whose stage-A attribution is representation or std shape (http today), which stays on goal 4's list; geomean <= 0.90x the ceilings. Components with assembly on the other side: <= 1.0x Go's std, by kernel only under sources §7.3 |
| First step | Stage A: attribute every gap over 1.10x to checks, reference counts, recomputed invariants, spills, representation or algorithm, measured, before any compiler change (§3) |
| Wasted work | Stage B: loop-invariant code motion with a list data pointer as an IR value, invariant checks by loop versioning, cold-call stubs that save the scratch registers they clobber (§4) |
| Safety checks | Stay. Stage C proves more of them away only where stage A's checks-off probe shows at least 5%, with facts the memory-safety checker can verify (§5) |
| Vector code | The loop vectorizer already planned (direction §7 item 8, with the Int `sum` change of §6.5) comes after B and C (§6) |
| Kernels | None new now. X25519 and UTF-8 decode lose to compiled Go, so they are codegen gaps; NEON ChaCha20 and the P-256 field kernel wait for the §7.3 trigger, which has not fired (§7) |
| x86-64 | Native call/ret, flag-based overflow checks and NaN fixes only where the sign is observed, after a real x86-64 host exists (§8) |
| Correction | The 2026-11-28 machine-code review proposed "ChaCha20 kernel first" and "grid, tokenize, json under 1.10x by hoisting and registers". The code and goals.md say otherwise (§2) |

## 1. Where Zontan stands

Goal 4, one core, 2026-11-28 (goals.md): time geomean 0.91x the best of C/C++, Rust and Go on 17 programs; the
ceiling columns are 0.90-1.06x the best per program and Zontan's geomean against them is 0.85x (2026-11-27 run).
Over 1.10x: http 1.30x, stats 1.26x, grid 1.24x, tokenize 1.17x, json 1.14x in time; tokenize 1.22x, grid 1.19x,
http_server 1.18x in CPU.

Where the other side has assembly or tight compiled code (goals.md "Missed bars"): chacha20-poly1305 seal 560 ms
against Go's 229 ms (2.4x), X25519 1.36x Go, P-256 ECDH 1.51x, std.unicode decode 1.5-1.8x Go. TLS handshakes run
at 0.47-0.88x Go.

So in geomean Zontan already beats the best compiler with every flag on; the losses are per program and per
component. That is where this plan aims.

## 2. The review's findings, checked against the code

The 2026-11-28 review disassembled 14 bench programs and the compiler (static counts, `zt-asm-stats`). Each finding
against what the compiler already does:

| Finding (static) | Already there | Left |
|---|---|---|
| A bounds check on every list access | index checks, `int_ranges` with widening landmarks, `strict_bounds`, safe-limit loop splitting for counted innermost loops (bounds.zt, safe_limit.zt, pass 22) | loops of other shapes; facts across calls that are not inlined (optimizations.md "Widening landmarks", deferred) |
| An overflow check on every add and multiply | `ranges_unchecked`, guarded if-conversion (select.zt) | same as bounds |
| Inline rc sequences, 15-27% of text | `insert_rc`, borrowed parameters (pass 24), `keep_fields_on_drop`, `skip_drops_before_exit` | the dynamic share is unmeasured |
| List base `add x11, base, #16` and length reloaded in loops | no general loop-invariant code motion: hoist.zt moves only Float constants, rows.zt only written rows; the base is computed by codegen per access, so no IR pass can move it | everything; grid's own next lever (goal 4 gap 5) is this |
| Uniqueness re-checked in loops | unique.zt carries "unique at block entry" across edges | where the review saw re-checks is not yet located |
| x5-x8, x17, x18 idle while loop-carried values spill (fannkuch) | pool x19-x27 for values live across calls, x0-x8 for the others (regalloc.zt); x9-x16 codegen temporaries; x28 the depth counter | x18 is reserved by Apple's arm64 ABI, so it is no waste. Likely cause of the rest: `keeps_scratch` is false for inline operations with a call in a cold stub (`push` growth, clone of a shared list), so every value live across a `push` needs the callee-saved pool. Stage A confirms on fannkuch |
| No vectorizer | slp.zt pairs Float operations (two lanes) | loops over packed lists: direction §7 item 8 |
| Kernels | aead_kernels.zt (AES-GCM), hash_kernels.zt (MD5, SHA-1/256/512), runtime SWAR routines (`scan_escape`, `scan_byte`, `ascii_case`, hex, base64) | see §7 |
| x86-64 is a per-instruction translation | by design (x86_64.md); `call`/`ret` is already listed there as a later option | see §8 |

Two corrections to the review's direction:

- **Kernels.** "ChaCha20 first" was wrong. port-limits.md P1 decided against ChaCha20 and X25519 kernels: Go's X25519
  is compiled Go (Go has no arm64 assembly for that field), and a NEON ChaCha20 runs only on arm64 CPUs without
  AES and PMULL, because the client negotiates AES-GCM first everywhere else, and never on x86-64, whose translator
  emits scalar code. Go's UTF-8 decoding is compiled Go too. Of the four component gaps, only P-256 and ChaCha20 face
  assembly.
- **Hoisting and registers as the fix for grid, tokenize and json.** Only grid's recorded remainder is loop waste
  (the row take/put-back, the `a[i - 1]` load per cell, two spills). tokenize's is branch mispredicts on random data in
  `generate` (about 19 ms behind Rust) and cache misses through the slot permutation (about 6 ms); json's is a frame
  per node and chains of tag tests in `render`, and whitespace tested per char through `char_at`; http's is slice
  copies against C++ `string_view` (view slices, a design-level lever). Stage A measures instead of assuming.

## 3. Stage A: attribute every gap (measurement only)

Rows: every goal-4 program over 1.10x in time or CPU (today http, stats, grid, tokenize, json, http_server), plus
fannkuch's outer loop, X25519, chacha20-poly1305 seal, P-256 ECDH and std.unicode decode.

1. **Checks-off probe.** A probe branch, never merged (as `archive/portlimits-probe`), whose codegen emits no bounds,
   overflow or depth checks. Unsound, for measurement only. The difference to main, best of 7 in one container
   (`zt-ab-batch`, `ZONTAN_CPUS=1`), is the most that proving checks away can buy per row.
2. **Dynamic instruction mix.** `perf stat` (instructions, cycles, branch misses) for Zontan and the best baseline on
   the same input, and `perf annotate` of the hot functions (`zt-perf --within`). A script, the dynamic counterpart
   of `asm_more.py`, sorts the sampled instructions of each hot loop into checks, rc sequences, recomputed
   invariants (list base, length, uniqueness), spills and reloads, and the rest. Saved as a local script with a
   test, one line in INDEX.md.
3. **Classification.** Each row's gap to the best is split into: checks (from 1), rc, invariants, spills,
   representation or std shape, algorithm, vectorization (the baseline's vector instructions in its hot loop).

Bar: for every row the categories add up to the measured gap within 10% of it, and the table is written here as §10
with the commit it ran on. The order of stages B-E follows from the table: the largest recoverable share first. A
stage whose share is under 3% on every row is dropped and recorded as such.

## 4. Stage B: work that is not safety

1. **List data pointer.** A new IR op `list_data(xs)` (address of item 0) that indexing, `set_index` and item-field
   stores take as an operand; codegen stops computing `base + 16` per access. Lowered before pass 22.
2. **Loop-invariant code motion.** A pass after 22 and before `insert_rc` hoists pure operations whose operands are
   defined outside the loop: `len`, `list_data`, field reads of values the loop does not update, and constants.
   `len` and `list_data` of a list move only when no operation in the loop can change its length or move its
   storage (push, concat, take, a call that receives it owned).
3. **Invariant checks by versioning.** A check whose operands are all loop-invariant (the depth check of an
   inlined call in a loop without real calls, which stats' profile names; a uniqueness test of a list the loop
   writes in place) is tested once in a new preheader: pass, and a clone without the check runs; fail, and the
   original loop runs and aborts where it always did. The same shape as safe-limit splitting, so messages and traces
   do not move.
4. **Cold-call stubs keep scratch registers.** A stub that calls the runtime from an inline operation (push growth,
   clone of a shared list, allocation) saves and restores the scratch registers live across it, so `keeps_scratch`
   becomes true for those operations and values live across a `push` can use x0-x8. Only if stage A confirms this as
   fannkuch's cause.

Bars: grid <= 1.10x the best in time and CPU (1.24x / 1.19x); fannkuch's outer loop keeps its loop-carried values in
registers; `zt-asm-stats` finds no list base recomputed inside a loop in the 14 programs; no program slower beyond
noise (`zt-ab-batch`, best of 7); self-build time <= +3%, compiler binary <= +1%; `tools/fuzz.sh` seeds 1-5 x 200
with 0 mismatches, and the generator gains a shape where a loop reads a list it also grows; x86-64 golden only.
On x86-64 the translator maps the 13 most used arm64 registers to native ones by static count (x86_64.md), so a pass
that uses more arm64 registers moves others into `fs:` slots: `zt-asm-stats` x86-64 counts are recorded, no time
claim.

Ordering with the memory-safety stages: the checker of memory-safety §5.3 needs one rule for a hoisted
`list_data` (no operation in the loop can move the storage), and its register-allocation validator (stage 7 there)
must cover item 4. Whichever lands second carries the change.

## 5. Stage C: checks proven away where they cost

Runs only for rows where stage A's checks-off probe shows at least 5%. Levers, in the order the table picks:

- per-function range summaries for parameters and results of callees that are not inlined (deferred in
  optimizations.md "Widening landmarks"; Nimony's contract-based elimination proved most obligations and gained only
  1-6%, so the probe decides);
- loop versioning for loops that are not counted innermost loops (safe-limit splitting covers only those);
- std.unicode decode's bounds re-run and its inline/heap string test per byte (unicode.md's accepted cause).

Every new fact is one the memory-safety checker can verify locally (§5.3 there): a chain to a dominating compare,
claimed intervals that are inductive, or a callee-side fact checked at every call site as `known_length` is. A fact
that has no such form is not used.

Bars: per row, at least half of the probe's difference recovered; abort messages and traces identical to `--no-opt`
on the abort fixtures; fuzz as in stage B.

## 6. Stage D: the loop vectorizer

Already decided as direction §7 item 8 (trigger met: Int `sum`, max and count loops 3.5-6.4x vectorized C, about
3x of it from vectorization), with the one semantic change of direction §6.5 (an Int `sum` aborts only when its
total does not fit) and its eval. Its own design note, large xhigh. This plan only orders it after B and C, so the
stats row shows what vectorization alone recovers. Bars from §6.5: stats <= 1.10x the best; the Int `sum`, max and
`filter(...).len()` loops of `bench/perf/limits/stats.zt` <= 1.25x vectorized C -O2.

## 7. Stage E: kernels, only by sources §7.3

No new kernel now. The candidates and their triggers:

| Component | Other side | Trigger state | Path |
|---|---|---|---|
| P-256 field | Go arm64 assembly | not fired: handshakes 0.47-0.88x Go, so tls.md §8's handshake CPU target is met | arm64 field kernel from the Arm manual and the papers, when a target that matters misses |
| ChaCha20 | Go NEON | not fired: the TLS download bench negotiates AES-128-GCM; a NEON kernel never runs on x86-64 | NEON kernel; gate meanwhile <= 1.0x Go purego |
| X25519 | compiled Go | no kernel | codegen, stage A row, then B or C |
| UTF-8 decode | compiled Go | no kernel | stage C |

When a trigger fires: <= 1.0x Go's std on macOS and in the container, written from the Arm Architecture Reference
Manual, Arm's optimisation guides and papers, never from another project's assembly, with the Zontan reference kept
as the `--no-opt` and x86-64 oracle (sources §7.3).

## 8. Stage F: x86-64 idioms

`call`/`ret` with a `pop LR` entry so returns are predicted (x86_64.md lists it as a later option), overflow checks
as `jo` on the flags `add` and `imul` set instead of the `mul` + `smulh` translation, and rel8 jumps where they fit.
None of these is measured yet. Trigger met (an x86-64 host, i5-13500); measure first, and each
item needs its own bar from that measurement.

Done 2026-12-03 (branch x64-lazy-nan): the NaN sign fix only where the sign is observed, instead of after every float
operation (x86_64.md, NaN sign). Output bits equal to the eager fix (golden tests/native/nan_sign_paths.zt). Bar:
nbody <= ~260 ms, from a probe with the fix removed (242 ms). Measured with `zt-x64-ab`, best of 7, one core:

| program | eager | lazy | lazy/eager |
|---|---|---|---|
| nbody 5,000,000 | 817.3 ms | 256.7 ms | 0.314 |
| spectral_norm 3,000 | 800.0 ms | 567.8 ms | 0.710 |
| 50M `floor(x) + sqrt(x)` | 226.1 ms | 63.6 ms | 0.281 |

## 9. What stays out of reach

- Checks stay exact (no unchecked mode in user code), Float sums keep source order, no fused multiply-add, no
  intrinsics. A hand-scheduled NEON float reduction, a 64-bit integer multiply loop (NEON has no 64-bit lane
  multiply) and any algorithm that needs SIMD outside std beat Zontan by design. Each is an explained loss in goal 4.
- Programs whose gap is representation, such as http's slice copies, are not machine-code work; they stay on goal 4's
  gap list.
- The reachable goal is per program: no slower than the best compiler with ordinary flags, a geomean below the
  ceilings, and a kernel where the other side ships assembly and a target that matters misses.

## Stages

| Stage | Content | Depends on | Model |
|---|---|---|---|
| A | checks-off probe, dynamic mix script, attribution table (§3) | nothing | large high |
| B | list data pointer, LICM, invariant checks by versioning, stubs that keep scratch registers (§4) | A | large high |
| C | range summaries, versioning beyond counted loops, unicode decode (§5) | A, the rows it picks | large xhigh (design depends on A) |
| D | loop vectorizer, its own note (§6) | B, C | large xhigh |
| E | kernels by §7.3 (§7) | a trigger | large xhigh for the note, then large high |
| F | x86-64 idioms (§8) | an x86-64 host | measured first |

Each of B-D runs alone on main, as the goal-4 gaps do (direction §7 item 5): profile, change, A/B, numbers in this
note and in goals.md.

## 10. Stage A results (2026-11-28, commit 509fffa, main 7158c08)

How it ran. Checks: the probe `archive/asmspeed-probe` (9ac5cc5: no bounds, add/sub/mul overflow, negation or depth
checks; div/rem keep theirs) against this branch's compiler, `zt-ab-batch` best of 7, `ZONTAN_CPUS=1`, two runs.
Mix: `zt-asm-stats/asm_mix.py` (test `test_asm_mix.py`), `perf record -e task-clock:u` in the
zt-perf container at `ZONTAN_CPUS=1`, best of 3 task-clock, baselines built static in the same arm64 VM (clang -O2,
rustc -O3). The Docker VM has no PMU: `perf stat -e instructions,cycles,branch-misses` fails ("No supported events"),
so §3 step 2's counters could not run and the mix is timer sampling. Timer samples skid about one instruction (a
load's latency lands on the next instruction, often a check's `cmp`), so per-category shares from the mix are
estimates; the probe is the number for checks. Times below are user CPU of this run (task-clock:u), not the
goal-4 wall columns.

| Row | Zontan ms | Best ms | Gap ms | Checks (probe) | Invariants (mix) | rc (mix, net of the baseline's free/drop) | Spills + frames (net) | Representation / std shape | Algorithm / std wins | Vector | Unexplained |
|---|---|---|---|---|---|---|---|---|---|---|---|
| stats | 402 | 330 (C) | 72 | 48-60 | 11 (list base in `main`'s float loop) | 0 | 0 | 0 | -110 to -120: Zontan's scalar code beats C's scalar build (C with `-fno-vectorize -fno-slp-vectorize` runs 460-471 ms, slower than Zontan with its checks) | 114 (C 346-364 ms vectorized, 460-471 ms not, three runs) | 0 (the residual is the scalar lead) |
| grid | 171 | 133 (C) | 39 | 0 (probe is 3% slower, layout) | 27 (base `add #16` + length reload per access) | 0 | 1 | 8 (`rt.clone` 17 ms: copy-on-write of the one row `zeros` shares, against C's calloc 10 ms) | 0 | 0 | 3 |
| tokenize | 201 | 179 (Rust) | 22 | 3-5 | 1 | 6 | 4 | 0 | -7: `generate` mispredicts and slot cache misses (recorded, about 25 ms) against Rust's SipHash map (45 ms vs Zontan's 13 ms, -32 ms) | 0 | 14 |
| json | 319 | 264 (Rust) | 55 | 5-10 | 1 | 19 (57 ms inline rc, drops, `rt.free` against Rust's 38 ms `free` + drop glue) | 7 (frame per node) | 0 | -32 (Zontan's size-class allocator 23 ms against glibc malloc 55 ms) | 0 | 53 |
| http_server | 231 | 224 (Rust) | 7 | 0 | 0 | 19 | 0 | rest of the goal-4 CPU gap is kernel time, outside task-clock:u | | 0 | |
| http | 389 | 306 (C++) | 82 | 0 | 0 | 41 | 0 | slice copies (`copy_bytes` 24 ms, `scan_byte` 30, `find_text` 17) against `string_view` | | 0 | |
| fannkuch (1.05x, under the bar; outer loop) | 153 | 146 (C) | 7 | 1 | 0 | rc 17 ms, C has no counterpart | 2 (spills 5 ms against C's 3) | | | 0 | |
| X25519, chacha20-poly1305 seal, P-256 ECDH | 31 us, 141 ms/64 MB, 137 us | Go | | 0 (probe within noise on all three, three runs each) | | | | | | | all |
| std.unicode decode (code_points) | | Go | | 0 (probe 0.995x) | | | | | | | all |

Reading the table:

- **Checks** matter in stats only (12-15%, the `sum` and `x * x` overflow checks and the depth checks of the inlined
  calls in the loops), and even there the gap to C is vectorization: with checks off Zontan would already be ahead. Everywhere else they are at most 3%, grid and spectral_norm run 3-5% slower with them off
  (code layout, not chased). Unicode decode's accepted cause in goals.md ("call-depth checks, bounds re-run") is
  refuted: the probe changes it by 0.5%. No component gap is checks.
- **Invariants** (stage B items 1-2) are grid's gap (27 of 39 ms) and 11 ms of stats.
- **rc** is the largest share of json, http and http_server that the plan has no stage for (19, 41, 19 ms).
- **Vectorization** matters only in stats (the C baseline's only SIMD-heavy row: 19% of its samples).
- The components (X25519, ChaCha20, P-256, unicode decode) are none of the categories the mix can see without
  counters: neither checks nor rc; they need cycle and branch counters (a host with a PMU), so they stay codegen
  gaps without an attribution.

Bar (§3): categories within 10% of the gap. Met for grid (3 of 39 ms unexplained) and stats (vectorization alone is larger than the gap; Zontan's scalar code, checks included, already beats C's scalar build). Missed for
tokenize (14 of 22 ms), json (53 of 55 ms once Zontan's allocator win is counted: the rest is spread over parsing
code where the baseline is inlined into a few functions, so per-function pairing fails), the http rows (kernel time
and C++ symbols the classifier cannot pair) and the components. The cause is the missing PMU plus inlined baselines,
not a missing category.

Order of stages after A:

Largest recoverable share per stage: D 114 ms (stats), B 38 ms (grid 27, stats 11), C 0 outside stats. B stays
first because D's own note orders it after B and C (§6) and B is the only lever for grid.

1. **B** first, items 1-3 (list data pointer, LICM, depth checks versioned out of loops): grid's 27 ms, stats' 11 ms
   and stats' depth-check part. Item 4 (stubs keeping scratch registers) is dropped: fannkuch's spills are 5 ms against
   C's 3 ms (1.6% of its time) and spills are under 3% on every other row, so `keeps_scratch` is under the 3% line.
2. **C** only for stats' overflow checks, and they belong to D: the `sum` overflow check is the §6.5 Int `sum`
   change. C's unicode lever is dropped (probe 0.5%). Per-function range summaries wait: no row shows checks
   outside stats.
3. **D** for stats: the vector share is 114 ms against a 72 ms gap, the only row where it shows. It is the stage that
   closes stats; B and C alone cannot (checks off would leave Zontan at about 345 ms, level with vectorized C).
4. **New candidate, not staged:** rc in json, http, http_server (19-41 ms each). It needs its own design (the rc
   passes, not codegen), so it is recorded here and on goal 4's gap list, not added to this plan.
5. **E** and **F** unchanged.

## Sources read and not opened

Read: this repository (compiler passes, goals.md, direction §6 and §7, optimizations, memory-safety §5.3, x86_64,
sources §7.3, port-limits). The review of 2026-11-28 disassembled Zontan's own programs and compiler (§2). The baselines
of §10 (clang -O2 or -O3, rustc -O3, Go) were built and measured as black boxes with `perf record` and `perf annotate`,
and the instructions sampled in their hot loops were classified (§3 step 2, §10 columns "rc" and "Vector"), so their
generated machine code was looked at. Named with no record of what was read: Go's standard library, for which assembly
it ships and for X25519 and UTF-8 decoding being compiled Go (Decisions, §2); Nimony's contract-based elimination,
"gained only 1-6%" (§5); Apple's arm64 ABI (§2); AAPCS (commit 1752ec7e). §7 names the Arm Architecture Reference
Manual, Arm's optimisation guides and papers as the sources for a future kernel, "never from another project's
assembly". No record of any implementation code of another project opened.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
Decided by the user 2026-12-10 ([sources](../sources.md) §4.2): no departure: which Go files are assembly is a fact, and
the baselines' machine code is a black-box output.
