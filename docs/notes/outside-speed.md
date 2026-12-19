# Code outside std at std's speed: the csv library within 1.10x

Status: DONE 2026-12-05 (approved 2026-12-04, all four points of §10; branch `gate3` from main eec72aa0), results in
§3.1, §4.1, §5.1 and §6.1-§6.3: every row within 1.10x on the three machines; self-build time is over its bar
([Missed bars](../goals.md#missed-bars)). Gate 3 of release 0.2 ([direction](../direction.md) §9).

Why: the csv library written outside std, in the natural form an agent writes after
[byte-search](byte-search.md), takes 1.15x to 1.22x `std.csv`'s time to parse and 1.30x to 1.65x to write. Every
cause measured is a general compiler gap, not something csv-specific: a wrapper that is not inlined, set-up work
repeated in a loop, a check the caller already proved, `+` on a field taking the slow path. Closing them in the
compiler pays every library, and the library stays as an agent writes it.

## Decisions at a glance

| Question | Decision |
|---|---|
| Library measured | The natural form, frozen as commit a36ed54 of `../zontan-lib-csv` (local, not pushed), unchanged until the gate ends (§1) |
| Bar | Every row of `bench/perf/csv` <= 1.10x `std.csv` on macOS arm64, the Linux arm64 container and the x86-64 Ubuntu host; best of 9 interleaved rounds; peak memory = std's (§8) |
| Where the speed comes from | The compiler only: K1-K4 (§3-§6), each general, each with IR tests. `std.text` may be reshaped (K2), the library and `std.csv` are not touched |
| A row that stays over 1.10x | A row of [Missed bars](../goals.md#missed-bars) with its measured cause, decided by the user |
| Rejected | Tuning the library; csv-specific patterns; making `std.csv` slower; constant-argument specialization; a byte-loop recogniser or vectorizer; a prepared byte-set type (§11) |

## 1. The library measured

The published `zontan-lang/zontan-csv` (860c574, pinned in `bench/shapes/lib-csv/libs`) is the pilot's tuned
version: its own SWAR `find_byte` on `le64`, a byte loop for `needs_quotes`, an `Int` separator. It uses no
`std.text`, so it measures how far hand tuning goes, not the compiler.

The gate measures the natural form instead (`v3` of byte-search §8, stage 4): `std.text.byte_index_of` for every
search, `byte_index_of_any(field, special, 0, byte_len(field)).is_some()` in `needs_quotes`, a `Str` separator,
the writer on `out.text = out.text + piece`. Its library wrapper is one line:
`find_byte(text, wanted, from, to) = byte_index_of(text, wanted, from, to).unwrap_or(to)`.

It is commit a36ed54 of `../zontan-lib-csv` (public identity, README speed section rewritten for it). The Go
oracle passes on it: 100,000 texts and 100,000 row lists, 0 mismatches both ways. Publishing it (push, a new pin
in `bench/shapes/lib-csv/libs`) was an outward step asked at the end of the gate. Done 2026-12-05 on the user's yes:
a36ed54 and a README-only commit 2e2cce3 are pushed, and the probe is pinned to 2e2cce3.

## 2. What the measurements say

### 2.1 Baseline (stage 0, 2026-12-04, main eec72aa0)

`bench/perf/csv` (std) against the library's `bench_csv.zt` (the same program importing `csv.csv`), 200,000
records, `ZONTAN_CPUS=1`, best of 9 interleaved rounds, median ratio in brackets:

| Row | macOS arm64 | Linux arm64 container | x86-64 Ubuntu host |
|---|---|---|---|
| parse plain | 1.21x (1.21x) | 1.22x (1.23x) | 1.15x (1.14x) |
| write plain | 1.65x (1.64x) | 1.60x (1.59x) | 1.48x (1.48x) |
| parse quoted | 1.17x (1.15x) | 1.16x (1.16x) | 1.17x (1.17x) |
| write quoted | 1.38x (1.37x) | 1.35x (1.36x) | 1.30x (1.30x) |
| peak memory | 63 = 63 MB | 61 = 61 MB | 61 = 61 MB |

std times (best, ms): macOS 17.3 / 11.6 / 40.8 / 22.1, Linux container 18.0 / 13.3 / 42.4 / 25.0, x86-64 host
35.9 / 25.8 / 83.0 / 47.0. Binary sizes: std 154,995 / 152,608 / 283,824 bytes, library +16.9 KB / +2.0 KB /
+2.0 KB.

### 2.2 Write: where the time goes

Hand-made variants of the library, each against std in the same run (macOS, median of 9; session of 2026-12-04
on main c0ee70f9; its `std_csv` and `v3_csv` binaries are byte-identical to eec72aa0's):

| Variant | write plain | write quoted |
|---|---|---|
| `v3`, the library | 1.63x | 1.40x |
| `vA`: `find_byte` and `needs_quotes` written out at their calls (what an inliner gives) | 1.58x | 1.33x |
| `vHnc`: `vA` + the four set-up words of `byte_index_of_any` hoisted by hand to `written()` + no range check | 1.28x | 1.17x |
| `stdplus`: `std.csv` itself with `out.buffer = out.buffer + text` instead of its private buffer | 1.20x | 1.09x |

So: the wrappers 0.05-0.07; the per-field set-up of the set search and the range check 0.30 / 0.16 together; `+`
against std's buffer 0.20 / 0.09. Closing all three leaves about 1.08x on both write rows.

### 2.3 Parse: where the time goes

Profile (perf in the Linux container, 30 parses of 200,000 records, self time): `rt.str_from`, `rt.scan_byte` and
the allocator take the same time in std and in the library. The whole difference is in the code around each scan:
std's `read_records` 15.5% against the library's `find_byte` + `split_plain` + `read_records` 31.1% of a run that
is 1.23x longer.

The parts, by variants built on a `std.text` copy that exposes `scan_byte` (`ZONTAN_STD_DIR`; user time of 30
parses including the input generator, best of 5 to 7 interleaved rounds, macOS):

| Variant | parse plain | parse quoted |
|---|---|---|
| `vN`: every search written out as `byte_index_of(...).unwrap_or(to)`, `split_plain` and one `next_quote` inlined by hand (what an inliner gives) | 1.13x | 1.12x |
| `vS`: every search a bare `scan_byte` with an `Int` byte | 1.02x | 1.02x |
| `vO`: `vS` + the `Option` wrapper (`if at < to { Some(at) } else { None }`, then `unwrap_or`) | 1.02x | 1.05x |
| `vR`: `vO` + `check_range` | 1.06x | 1.07x |
| `vP`: `vO` + the `Str` part (`byte_len(part) == 1`, `raw_byte_at(part, 0)`, the `longer_part_index` arm) | 1.07x-1.09x | 1.07x |
| `vQ`: `vP` with `byte_len` and `raw_byte_at` of the separator taken once per line, before the field loop | 1.04x | |

So the parse remainder after inlining (0.12-0.13) is three small costs that add up, not one hidden cause: the range
check (0.04 / 0.02), the `Str` part dispatch (0.05-0.07 / 0.02; half of it is the two reads that do not change in
the loop, half the test and the cold call arm), and `Option` diamonds that are not threaded (0.00 / 0.03).

### 2.4 IR facts

- In std, `split_plain` and `next_quote` are inlined into `read_records` / `read_record`: `scan_byte` is a builtin,
  so they stay small leaves. In the library they stay calls that pass the whole scalarized `mut Reader` (8
  parameters, 9 results), because inlining `byte_index_of` into them (the `check_range` fail blocks, the
  `longer_part_index` call) makes them non-leaves.
- `find_byte` itself keeps an 832-byte frame, saves four register pairs and runs the range check, the part-length
  test, the part byte load with its inline-or-heap branch and the `Option` diamond on every call.
- In a field loop, `thread_unwrap_or_defaults` already turns the inlined `Option` into `cmp; select`. The searches
  at line level (`line_end`, `next_quote`) keep `branch; phi(tag, value); cmp; select` to the end of the passes.
- `concat` on a heap `Str` always calls `rt.concat` (codegen.zt `concat`; `rt.concat_inline` handles only two inline
  strings).
- The inliner today (compiler/inline.zt): small leaves of at most 32 instructions with no calls, tail-call
  wrappers; `fast_paths.zt`: at most 8 plain instructions and 4 guards; pass 7. Literal text folds
  (`fold_literal_text_reads`) run at pass 11, after it. Loop-invariant code motion exists only for float constants
  (hoist.zt, pass 23). bounds.zt holds strict-order facts and integer ranges, used for index and overflow checks.

## 3. K1: cascade inlining

`find_byte`, `needs_quotes`, `split_plain` and `next_quote` are small after `byte_index_of` is inlined into them,
except for blocks that end in `fail` or `unreachable` and their drops, and one call (`longer_part_index`) on a
cold arm. The inliner decides before any of that is known.

- Decide inlinability bottom-up, on each callee after its own inlining (callees before callers in the call graph;
  a recursive group keeps today's rule).
- Count only hot instructions: blocks that end in `fail`/`unreachable`, and the drops that only lead there, are
  free.
- Allow calls in the callee under a budget (a call counts as several instructions); `scan_byte`-style builtins are
  not calls for this count.
- Fold literal text reads (`byte_len(",")`, `raw_byte_at(",", 0)`) before the size decision, or run the decision
  again after pass 11, so a literal needle does not make a callee look large.

Evidence: `vA` and `vN` (§2.2, §2.3): 0.05-0.08 on every row. Who else gains: every std helper called through a
one-line wrapper, and every library that wraps std (the toml pilot wraps the same searches).

Bars of its own: self-build time and the `bench/perf` geomean no worse than 1.02x; code size of the compiler binary
reported.

### 3.1 Stage 1 result (2026-12-05)

Built in `compiler/inline.zt`: inlinability decided bottom-up after each callee's own inlining, hot size only
(blocks that end in `fail`/`unreachable` cost their inlined-call markers), calls allowed at 4 instructions each, a
function with calls copied to more than one caller only when a path returns without a call and the copies fit 256
instructions, literal text reads folded before the size decision, no function with calls inlined into a
transparent caller.

Inlining stays invisible (decided 2026-12-04): a trace and the nesting limit are the same as `--no-opt`.

- A return site in inlined code carries its chain of inlined callers; `render_abort` prints each as a
  `called from` line (this also fixed a wrapper-inline trace bug on main: `tests/ir/abort_wrapper_inlined`).
- A call from code inlined k levels deep counts 1 + k nesting levels (arm64 adds k to x28 around the depth check,
  wasm adds k to the depth parameter); an inlined-call marker at level k checks level k; a call to a transparent
  helper from inlined code marks a return site holding only the inlined callers (`tests/native/depth_cascade`).
- A function holding a value that may hold a `File` (or a closure, which may capture one) is not inlined: the
  `File`'s drop can abort with `unclosed File`, and the drop has no site, so the frame must exist
  (`tests/native/linux_file_full_drop`, unit test in `inline.zt`). Which types may hold a `File` is one fixpoint
  over the type definitions, so the check costs nothing measurable.
- `constant_time_{ec,x25519,x25519_x64,aead,aead_x64}` re-blessed: only `: ok` lines of functions now inlined at
  every call site disappear (no call to them is left; their code is checked inside the callers).

Rows, 200,000 records, `ZONTAN_CPUS=1`, best of 9 interleaved rounds, median in brackets:

| Row | macOS arm64 | Linux arm64 container | x86-64 Ubuntu host |
|---|---|---|---|
| parse plain | 1.12x (1.10x) | 1.11x (1.10x) | 1.03x (1.03x) |
| write plain | 1.67x (1.67x) | 1.63x (1.55x) | 1.43x (1.42x) |
| parse quoted | 1.11x (1.11x) | 1.10x (1.13x) | 0.98x (1.02x) |
| write quoted | 1.34x (1.34x) | 1.33x (1.31x) | 1.20x (1.22x) |
| peak memory | 63 = 63 MB | 61 = 61 MB | 61 = 61 MB |

Parse moved 0.05-0.15 (x86-64 the most; a first x86-64 run under load from another verify gave 1.04x / 1.40x /
1.03x / 1.19x). Parse is within the bar on x86-64 only; write keeps its ratio on arm64 because `std.csv` got
faster by the same inlining.

| Own bar | Result |
|---|---|
| `bench/perf` geomean, linux arm64 container, `ZONTAN_CPUS=1`, base eec72aa0 vs stage 1 | 0.998x; worst item group_by 1.030x in the batch, 1.012x and 1.006x on two re-runs of 31 rounds (noise) |
| Self-build, macOS | **missed**, recorded in [Missed bars](../goals.md#missed-bars) 2026-12-05 by the user's choice: instructions retired 100.16 G -> 103.01 G (+2.85%); wall 5 interleaved rounds best 1.050x, median 1.031x (6.63 -> 6.96 s best). K1's own policy is +3.4% instructions (a base-compiled binary running the K1 logic); the K1-compiled compiler runs 0.9% faster; the cost is spread over later passes on the bigger IR, no hot spot in the inliner |
| Compiler binary, stripped | 22,751,080 -> 23,257,528 bytes (+2.2%); ~290 KB of it are 3,370 more inlined-call marker checks (about 76 bytes each with stub and site text) |

## 4. K2: hoisting pure work out of loops

Loop-invariant code motion for instructions that cannot abort and have no effect (arithmetic, compares, `byte_len`,
`raw_byte_at` with an in-range constant, `str_word`-style reads, and calls to functions the checker proves pure and
that cannot abort), moved to the loop preheader. An instruction that can abort stays where it is: it may only run
when the loop runs.

`std.text.byte_index_of_any` is reshaped so K1 inlines it: a thin public body that builds the four set words and
calls a scan function with them; the ASCII check of the set (it can abort) stays in the loop, a few instructions.
After K1 the set words are loop-invariant in the writer's field loop and K2 moves them out. The shape is checked
against today's: a caller that K1 does not reach must not get slower (byte-search §4 measured a naive split at
1.82x against 1.59x, because it added a call per field).

The same pass takes `byte_len(part)` and `raw_byte_at(part, 0)` of a separator out of the parse field loop (`vQ`).

Evidence: `vHnc` (0.30 / 0.16 on writes, with K4a) and `vQ` (0.03 on parse plain). Who else gains: every pure
helper called in a loop on arguments that do not change (direction L5, "next").

### 4.1 Stage 2 result (2026-12-05)

`hoist_loop_invariants` (`compiler/hoist.zt`) runs in pass 23 before `hoist_loop_float_constants`, on the program
only: on the runtime it changed only `render_abort` and `abort_lines`, and the layout shift cost bytecode 6%. It
moves constants, `not`, scalar compares and selects and the bit builtins out of simple loops, and `byte_len` and
`str_word` when nothing in the loop or its callees may write text. `std.text.byte_index_of_any` is a thin public
body (range check, set words from `str_word(set, 0)`, ASCII check) over the scan loop `word_set_index`; same aborts.

**Change from §4: K1 cannot inline the thin body** (about 79 hot instructions against a budget of 32). Pass 7 gained
`inline_calls_for_hoisting`: a call inside a simple loop is inlined when the callee fits 96 hot instructions, stays
under the inline depth the trace allows, is not self-recursive, and at least 16 of its hoistable instructions depend
only on arguments fixed in the loop; at most 4 copies per caller. The same aborts and traces as the stage-1
compiler (`tests/ir/abort_hoisted_inline`).

Not hoisted: `raw_byte_at`, calls to pure functions, and the range check with its compares (`from < 0`, `to < from`
stay in the field loop; K4a). So the separator's `raw_byte_at(part, 0)` of §4 stays in the parse loop.

Rows, 200,000 records, `ZONTAN_CPUS=1`, best of 9 interleaved rounds, median in brackets:

| Row | macOS arm64 | Linux arm64 container | x86-64 Ubuntu host |
|---|---|---|---|
| parse plain | 1.10x (1.10x) | 1.11x (1.11x) | 1.04x (1.03x) |
| write plain | 1.51x (1.50x) | 1.46x (1.45x) | 1.23x (1.22x) |
| parse quoted | 1.12x (1.11x) | 1.11x (1.11x) | 1.03x (1.03x) |
| write quoted | 1.25x (1.26x) | 1.25x (1.27x) | 1.13x (1.14x) |
| peak memory | 63 = 63 MB | 61 = 61 MB | 61 = 61 MB |

Write moved 0.09-0.20 from stage 1; parse did not move. Parse is within the bar on x86-64 only.

| Own bar | Result |
|---|---|
| `bench/perf`, `ZONTAN_CPUS=1`, stage 1 vs stage 2 | met: all 19 binaries byte-identical |
| Self-build, macOS | instructions on the same source 103.44 -> 104.52 G (+1.0%, wall 7.20 -> 7.32 s); against base 100.16 G now +4.4%, on top of stage 1's missed bar. Cost: finding simple loops in pass 7 callers and pass 23, text facts built twice |
| Compiler binary, stripped | 23,257,528 -> 23,324,856 bytes (+0.3%) |
| A caller the new rule does not reach is not slower (§4) | **missed**: about 1.10x on a worst case (4-byte fields, one search per field, macOS, best of 21): a recursive split 1036 -> 1140 us, a loop whose set changes every turn 11144 -> 12196 us. Cause: the reshape alone (the stage-1 compiler on the new std gives the same times), a call to `word_set_index` added per search. Accepted by the user 2026-12-05; met from stage 4b, which takes the call out again (§6.2) |

## 5. K3: `+` appends in place without a runtime call

SPEC §11 promises that `s = s + t` on a singly-owned `Str` appends in place; today the append goes through
`rt.concat` on every heap `Str`. K3 adds an inline fast path: a heap `Str` with one owner and room for `t` copies `t`
into the spare room and bumps the length; anything else calls `rt.concat` as now. arm64 codegen first; x86-64 gets it
through `x64_translate` or its own lowering (to check at stage 3).

Evidence: `stdplus` (0.20 / 0.09 on writes). Who else gains: every program that builds text with `+` (the SPEC
form).

### 5.1 Stage 3 result (2026-12-05)

`append_text` (`compiler/codegen.zt`) emits, after the both-inline check, the fast path in the caller: a heap left
side that `branch_if_shared` passes (one owner, no text-kind bits, so marked text still goes to `rt.concat`) and has
room takes an inline piece as one word store (needs length + 8 <= capacity) or a heap piece through `rt.copy_bytes`;
anything else calls `rt.concat` as before. x86-64 gets it through `x64_translate`; nothing x86-specific.

**Change from §5: not every site.** Emitted at every site it cost +9.6% `__text` (std_csv, lib_csv). The fast path
is emitted only where the left side can have room (`appends_inline`): not when it is a string literal or the result
of another concat in the function (interpolation chains, `a + b + c`), and not in the runtime program (abort
rendering, a cold +1,920 bytes in every binary otherwise). Those sites keep the stage-2 code. Tried and dropped:
the fast path inside `rt.concat` instead of the caller (write plain 1.38x, the call is the cost); the inline-piece
half only at the site (0.4% smaller `__text`, write rows 0.02-0.03 worse).

Rows, 200,000 records, `ZONTAN_CPUS=1`, best of 9 interleaved rounds, median in brackets:

| Row | macOS arm64 | Linux arm64 container | x86-64 Ubuntu host |
|---|---|---|---|
| parse plain | 1.11x (1.11x) | 1.13x (1.13x) | 1.04x (1.04x) |
| write plain | 1.20x (1.20x) | 1.14x (1.17x) | 1.17x (1.16x) |
| parse quoted | 1.12x (1.11x) | 1.11x (1.11x) | 1.02x (1.02x) |
| write quoted | 1.12x (1.10x) | 1.12x (1.12x) | 1.08x (1.07x) |
| peak memory | 63 = 63 MB | 61 = 61 MB | 61 = 61 MB |

Write plain moved 0.31 / 0.32 / 0.06 and write quoted 0.13 / 0.13 / 0.05 from stage 2; parse did not move. Write
plain is still over the bar on all three machines; write quoted is within it on x86-64 only.

| Own bar | Result |
|---|---|
| `bench/perf`, `ZONTAN_CPUS=1`, stage 2 vs stage 3, Docker, best of 20 | met but one: 18 items 0.97-1.016x (byte-identical binaries show up to 1.016x, the noise); json_std 1.020-1.038x in four Docker runs, but macOS 1.011x wall (hyperfine mean, 40 runs) with instructions retired equal (5.65 G both), x86-64 1.003x. No extra work executed; layout in the container is the likely cause |
| Binaries of programs that cannot reach the change | met: 11 of 19 `bench/perf` binaries byte-identical; the 8 others each have a user or std `+` whose left side can have room |
| `tests/native/str_append_fast` | inline and heap pieces across capacity edges, a `mut` struct field (the library's `put`), shared left sides (an alias, a list element), marked text with ASCII and non-ASCII pieces, self-append; output equal to the stage-2 compiler, opt and `--no-opt`; kills mutants on length bump, heap capacity check, copy offset, shared check |
| Self-build, macOS | instructions on the same source 104.78 -> 104.88 G (+0.1%, wall 6.73 -> 6.75 s) |
| Compiler binary, stripped | 23,324,848 -> 23,638,848 bytes (+1.35%) |
| csv binaries `__text` | std_csv 122,752 -> 124,384 (+1.3%), lib_csv 129,680 -> 131,920 (+1.7%) |

## 6. K4: what the profile names for parse

- **K4a. Facts from passed checks fold later compares.** After `check_range` passed once, `from >= 0` and
  `from <= to` hold; `scan_byte` returns a value between its `from` and `to`; a loop guard `next < end` gives
  `next + 1 <= end`. With these, the field loop's `from < 0` and `to < from` fold to false, and
  `select(at < to, at, to)` after a scan folds to `at`. bounds.zt has the strict-order facts and the edge
  propagation; K4a adds the builtin result facts and folds a branch or select whose compare the facts decide.
  Evidence: `vR` (0.04 / 0.02 on parse) and the range check share of `vHnc` on writes (about 0.07, byte-search §4).
- **K4b. Thread the line-level `Option` diamonds.** The `Option` of an inlined search that survives to
  scalarization becomes `cmp tag; select`; `thread_unwrap_or_defaults` should reach it wherever the `make` is in a
  predecessor of the `unwrap_or`. Evidence: `vO` against `vS` on parse quoted (0.03).
- **K4c, only if the bar is still missed: loop unswitching** on a condition that does not change in the loop (the
  part-length test after K2). Evidence: `vQ` against `vO` (0.02 on parse plain). It duplicates the loop body, so
  it comes with a size limit and is built only when the other items leave a parse row over 1.10x.

### 6.1 Stage 4 result (2026-12-05)

K4a is its own pass, `compiler/facts.zt`, in pass 15 after common subexpressions, on the program and the runtime. It
keeps difference constraints scoped by the dominator tree: branch edges on `Int` compares, a tested `Bool` param with
one feasible incoming edge (the `a || b` shape of `check_range`), `x = y +/- k`, lengths >= 0, and `scan_byte`
returning at most `to` (and at least 0) when the checks before it passed. It folds `Int` compares and branches on
decided compares, replaces a join edge argument with another incoming argument it provably equals, and cleans up the
blocks left. K4b (`compiler/known_variants.zt`) threads an `unwrap_or` through the edges that carry a `make` even
when other edges do not, and bypasses a forwarding block between the `make` and the `unwrap_or`.

One fix outside K4: folding the repeated `index >= 0` branches of a map put joins its blocks, and
`elide_borrowed_projections` (`compiler/rc.zt`) then took a field whose parts move out as a borrowed view and copied
them, so a put on a shared list copied the list. Such a field is now kept owned when it is set back later in the same
block. The wider rule (any consumed part) cost +1.2 G instructions on self-build.

**K4c (loop unswitching) is not built:** no parse row is over 1.10x.

Rows, 200,000 records, `ZONTAN_CPUS=1`, best of 9 interleaved rounds, median in brackets:

| Row | macOS arm64 | Linux arm64 container | x86-64 Ubuntu host |
|---|---|---|---|
| parse plain | 1.10x (1.06x) | 1.08x (1.07x) | 0.93x (0.92x) |
| write plain | 1.14x (1.13x) | 1.09x (1.08x) | 1.17x (1.16x) |
| parse quoted | 1.09x (1.09x) | 1.09x (1.08x) | 0.99x (0.99x) |
| write quoted | 1.05x (1.07x) | 1.04x (1.05x) | 1.06x (1.06x) |
| peak memory | 63 = 63 MB | 61 = 61 MB | 61 = 61 MB |

Write plain is the one row still over the bar, on macOS and x86-64.

| Own bar | Result |
|---|---|
| `bench/perf`, `ZONTAN_CPUS=1`, stage 3 vs stage 4, best of 20, arm64 container | met: 19 items 0.988-1.015x |
| `bench/perf` on the x86-64 host, best of 7 | met: 19 items 0.92-1.014x (`bytecode` 0.92x) |
| Self-build, macOS | met: instructions on the same source 105.64 -> 104.55 G (-1.0%); fixed point holds |
| Compiler binary, stripped | 23,756,840 -> 22,284,984 bytes (-6.2%), `__text` 18,514,320 -> 17,093,984 (-7.7%): K4a folds the range checks of the inlined arm64 encoders on constant operands |
| Byte identity (measured before the `rc.zt` fix) | 0 of 123 binaries identical, expected: pass 15 also runs on the runtime, which every binary carries. Sizes differ by a 64 KiB page step or tens of bytes |
| csv binaries `__text`, macOS | std_csv 122,752 -> 122,432 (-0.3%), lib_csv 130,288 -> 127,984 (-1.8%) |
| Correctness | IR tests in `facts.zt`, `known_variants.zt`, `rc.zt`; `tools/verify.sh` ok on the Ubuntu host (third-party check skipped there), Docker and `--mac` on b140c50d |

The stage 3 `__text` sizes of §5.1 (124,384 / 131,920) do not reproduce: the stage 3 compiler, rebuilt from 485c3c39,
gives 122,752 / 130,288, so stage 3 added 0% / +0.5%.

### 6.2 Stage 4b result (2026-12-05)

Write plain was the last row over the bar. Its profile (macOS, user time of 30 writes of 200,000 records, the
generator and parse, 0.053 s, taken off; one-line changes to copies of `std.csv`):

| Program | Write plain against `std.csv` |
|---|---|
| The library | 1.11-1.12x |
| `std.csv` with `out.buffer = out.buffer + text` | 0.97x |
| `std.csv` with `needs_quotes` through `byte_index_of_any` (with and without the `+` change) | 1.13-1.52x |
| The same with the four-word loop written inline, the set words made once | 0.97x |

So K3 already made `+` as fast as std's buffer; the cost was the per-field call to `word_set_index`, the scan loop
stage 2 split out of `byte_index_of_any` (§4.1): a 928-byte frame, nine callee-saved registers and seven argument
moves per field.

The change, general: both `byte_index_of_any` forms hold the scan loop again, as before stage 2, and keep stage 2's
set words from `str_word(set, 0)`; `word_set_index` is gone. The one-piece body is 116 hot instructions (79 thin + 41
loop - 4 for the call), over the 96 of `inline_calls_for_hoisting`, so its budget is 128 (`HOISTING_BUDGET`,
`compiler/inline.zt`, a unit test on the 128/129 edge). Same aborts and messages; the abort goldens of `std.text`
move by four lines.

Rows, 200,000 records, `ZONTAN_CPUS=1`, best of 9 interleaved rounds, median in brackets:

| Row | macOS arm64 | Linux arm64 container | x86-64 Ubuntu host |
|---|---|---|---|
| parse plain | 1.09x (1.08x) | 1.09x (1.08x) | 0.95x (0.96x) |
| write plain | 0.97x (0.96x) | 0.96x (0.97x) | 0.85x (0.84x) |
| parse quoted | 1.09x (1.09x) | 1.09x (1.10x) | 1.00x (1.00x) |
| write quoted | 1.01x (1.02x) | 1.03x (1.03x) | 0.88x (0.88x) |
| peak memory | 63 = 63 MB | 61 = 61 MB | 61 = 61 MB |

Every row is within the bar on the three machines. A first container run under load (3.3) gave parse plain 1.13x;
two runs on an idle Mac gave 1.07x and 1.09x. The library's parse code is untouched (it uses `byte_index_of`
only); its functions sit 0x80 bytes later.

| Own bar | Result |
|---|---|
| `bench/perf`, stage 4 vs stage 4b | met: all 19 binaries byte-identical, so no A/B run |
| Byte identity, `bench/perf` + `bench/shapes`, arm64 and x86-64 | 124 identical; 7 differ, all TLS clients (`download`, `fanout`, `https`, `tls_conns`, `tls_handshake`, `s32-service`, `s44-download`): `check_extensions` (`tls_client.zt`, in the handshake retry loop) is now inlined into `client_handshake` and `server_key`, +2.5-3.3 KB each (about 0.5%). Not timed: it runs once or twice per handshake |
| Self-build, macOS | met: instructions on the same source 104.64 -> 104.75 G (+0.1%); the stage 4 and stage 4b compilers build byte-identical compilers (stripped 22,284,984), so the budget reaches no compiler function |
| A caller the hoisting rule does not reach (§4.1) | met: against the stage-1 compiler, best of 21: recursive split 0.91x, set changing every turn 0.88x (stage 4: 1.097x / 1.051x). The Missed bars row is closed |
| Correctness | `tools/verify.sh` ok on the Ubuntu host (third-party check skipped there), Docker (fuzz 5 x 200, 0 mismatched) and `--mac` |

### 6.3 Stage 5 result (2026-12-05)

The final compiler is 3b107d5e (stage 4b) against the base eec72aa0. The rows of §2.1 are those of §6.2, measured on
this compiler.

| Own bar (§8) | Result |
|---|---|
| `bench/perf`, `ZONTAN_CPUS=1`, base vs final, best of 20, arm64 container | met: geomean 0.990x, 19 items 0.934-1.011x (`bytecode` 0.93x), same output |
| Self-build, macOS, each compiler on its own source, 5 interleaved rounds | **missed**: wall 6.47 -> 6.88 s best (1.063x), 6.50 -> 6.96 s median (1.071x); instructions 100.21 -> 104.77 G (+4.55%) |
| The same, base compiler on the final source | 6.62 s best, 6.67 s median, 102.1 G: the grown source is +1.9% instructions, the compiler +2.6% |
| The library's Go oracle on the final compiler | met: 100,000 texts and 100,000 row lists, 0 mismatches |

## 7. Expected result

Sums of the measured parts (macOS); the parts may overlap, so stage 5 measures the real numbers.

| Row | Today | After K1 | After K1-K4 (estimate) |
|---|---|---|---|
| parse plain | 1.21x | 1.13x | 1.04x-1.06x |
| parse quoted | 1.17x | 1.12x | 1.05x-1.07x |
| write plain | 1.65x | 1.58x | about 1.08x |
| write quoted | 1.38x | 1.33x | about 1.08x |

Write plain is the tightest row: it needs K2, K3 and K4a each to give what its hand-made variant gave.

## 8. Bars

| Item | Bar |
|---|---|
| Every row of §2.1, on each of the three machines | <= 1.10x `std.csv`, best of 9 interleaved rounds, the library at a36ed54 |
| Peak memory | = std's |
| `bench/perf` geomean and self-build time | no item worse than 1.02x (A/B with `zt-ab-batch`, self-build timed) |
| A program that calls none of the changed paths | binary byte-identical where the item cannot touch it (K3 and K4 change only the code they match) |
| Correctness | each item with IR tests; `tools/verify.sh` on the Ubuntu host, Docker for arm64, `--mac`; the library's Go oracle on the final compiler |

## 9. Stages

One compiler branch at a time (direction §7 item 5, §9 order). Gate 1 stage 5 (`file-offsets`) merged into main
eec72aa0 before this note, so stages 1-4 may start; gate 1 stage 6 is numbers and documents only.

| Stage | Content | Model, effort |
|---|---|---|
| 0 | This note, the frozen library, the baseline on three machines, the parse profile (done 2026-12-04) | large, xhigh |
| 1 | K1 with IR tests; rows measured | large, high |
| 2 | K2 + the `std.text` reshape; rows measured | large, high |
| 3 | K3, arm64 then x86-64; rows measured | large, high |
| 4 | K4a, K4b; K4c only if a parse row is still over 1.10x | large, xhigh |
| 5 | Bars on three machines, goals.md Missed bars row closed or rewritten, pilot-library and byte-search cross-references, direction §9 gate state, the publish question | mid, medium |

## 10. Approved by the user (2026-12-04)

1. **The gate measures the natural library (a36ed54), not the published tuned one.** Publishing a36ed54 changes
   what `zontan-lang/zontan-csv` holds; it is asked at stage 5.
2. **The bars of §8**, on three machines, the x86-64 host included.
3. **`std.text.byte_index_of_any` changes shape** (same name, same meaning, same aborts).
4. **K4c (loop unswitching) is conditional**, built only on a missed parse row.

## 11. Rejected

| Item | Why |
|---|---|
| Tuning the library | The gate is about what an agent's natural code gets |
| csv-specific compiler patterns | Pays one library; every item above is general |
| Making `std.csv` slower to close the ratio | Moves the bar instead of the speed |
| Constant-argument specialization | Wins write only through `csv_text`'s literal `","`; `csv_text_with` and `parse_csv_with` stay slow |
| Recognising byte loops, a vectorizer | Not a gate of 0.2 (direction §9); byte-search §3 |
| A prepared byte-set type | byte-search §4: one more type for one pattern |

## 12. Not measured

- The attribution of §2.2 and §2.3 is macOS only; the Linux container and the x86-64 host have the baseline rows.
- The variants of §2.3 time 30 parses together with the input generator (about 2% of the run), so their ratios are
  slightly low.
- The Linux column is a container on the M4 Pro, not a Linux machine.

## 13. Re-running

`sh zt-outside-csv/run.sh <repo> ../zontan-lib-csv <mac|docker|host> [rounds] [records]`
builds both programs with `<repo>/bin/zontan` for the target and prints best-of-rounds and median ratios and peak
memory; `docker` takes the Docker lock, `host` copies the binaries to the Ubuntu host. The variants of §2 are in
`~/.cache/zontan-native/gate3-work` (not in git): `v3`, `vA`, `vH`, `vL`, `vN` library copies, `stdnc` and `stdplus`
std copies for `ZONTAN_STD_DIR`; `prof/` holds the parse-only programs (`prof.zt <records> <plain|quoted> <repeats>`),
the variants `vN`, `vS`, `vO`, `vR`, `vP`, `vQ`, the `stdx` std copy and `time.py`.

## Sources read and not opened

Read: this repository (its code, SPEC, byte-search, the pilot csv library and measurements made here), with these
outside names: a Go oracle program for the csv library, 100,000 texts and 100,000 row lists (§1, §6.3), and `perf` as a
profiler (§2.3). Loop-invariant code motion and loop unswitching are named as techniques without a source (§4, §6, §11).
The note names no other source outside this repository.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
