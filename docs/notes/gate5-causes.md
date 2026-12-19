# Gate 5: causes of the open Missed bars rows

Status: analysis only, no compiler change. Release 0.2 gate 5 ([direction](../direction.md) §9) needs every row over
its bar to be a decided row; this note gives each `open` gate 5 row of [goals](../goals.md#missed-bars) a measured
cause so the user can accept it or order a fix. The decision column in goals.md stays `open` until the user answers.

Rows, in the order they are analysed: `bytecode` (§2), `calls` (§3), `parser` (§4), peak memory of the new shapes
(§5), the other x86-64 programs (§6).

## 1. Method

- **Probes, not samples.** A share is the time a probe removes: a hand-edited copy of the program (same output,
  checked) or the checks-off compiler. Sampled instruction mixes are only used to name what is left.
- **Checks-off compiler.** `archive/asmspeed-probe` (9ac5cc5) re-applied on main 6ee1d86a in a throwaway worktree:
  codegen emits no bounds, add/sub/mul overflow, negation or depth compare (the depth counter itself stays, so traces
  and runtime depth tests stay balanced). Unsound, never merged.
- **Timing.** Native macOS builds (`--target macos`) on the M4 Pro, `ZONTAN_CPUS=1`, variants interleaved per round,
  best of 5, outputs compared (`zt-mac-variants/variants.py`). The same arm64 backend as the
  Docker table; absolute times are within 10% of the 2026-12-04 Docker run (bytecode 1.07-1.11 s against 1.02 s).
  Mac load average 5-8 during the runs (another session building), so differences under about 3% are noise.
- Probe sources live outside the repository (`~/.cache/zontan-native/gate5-causes/`).

## 2. bytecode (arm64 4.97x C, x86-64 6.05x)

Per bytecode instruction the hot path of `run` is about 85 arm64 instructions with about 10 taken branches; clang's
is about 20 (it keeps `pc` and `steps` in registers, loads the four instruction bytes from one base, dispatches
through a compare tree of depth 3-4). Rust, which checks bounds as Zontan does, is 1.10x C on this row, so bounds
checks alone are not the cause.

Probes (best of 5, seconds; gap = base - C = 0.90 s):

| variant | main compiler | checks-off compiler |
|---|---|---|
| as written (`code: Bytes`, `match op`) | 1.107 | 0.831 |
| `match` rewritten as a nested `if` tree (depth 3-4, as clang's) | 0.942 | 0.618 |
| `code` copied into a `List[Int]` before `run` | 0.737 | 0.579 |
| both | 0.549 | 0.405 |
| C (clang -O2) | 0.208 | |

Shares of the 0.90 s gap (the range is over the two orders of removal):

| cause | share | what the machine code does |
|---|---|---|
| `Bytes` access shape | 0.25-0.37 s (28-41%) | every `code[i]` tests the inline/heap form of the `Bytes` twice (two taken branches), reloads the length, and reloads `code` itself from a stack slot: 9 instructions per byte, 4 bytes per instruction |
| `match` on `Int` as a linear chain | 0.17-0.21 s (19-23%) | `match op` with 10 arms becomes ten `cmp` + `b.ne` in arm order, each miss a taken branch; this program's ops average 5.2 tests |
| checks | 0.14-0.28 s (16-31%) | overflow checks on `pc * 4`, `at + 1..3`, `pc + 1`, `steps + 1`; the `Bytes` length compare; list bounds compares |
| not probed | 0.20 s (22%) | the uniqueness test before every `set_index` of `regs` and `bytes_set` of `memory` (4 instructions, the loop owns both), the list base `+ 16` per access, a dead constant `mov` before each `%`, jump-to-jump chains at arm ends, the byte range check of `% 256` |

The "field loads in a `mut` struct" hypothesis is refuted for this row: the IR passes `m.regs`, `m.memory`, `m.pc`
and `m.steps` as four block parameters, no field is loaded in the loop.

Fixes and what each buys (arm64, from the probes): hoisting the form test, length and data pointer of a `Bytes`
the loop does not change (the list item of [asm-speed](asm-speed.md) stage B, extended to `Bytes`) about 0.3 s;
lowering a dense `match` on `Int` to a jump table or a balanced compare tree about 0.2 s; range facts for
`at + k` after `code[at]` is checked part of the checks share. All three together reach about 0.41-0.55 s, 2.0-2.6x C:
the 1.25x bar also needs the uniqueness tests out of the loop (asm-speed stage B item 3). x86-64 adds the
translator's cost on top of the same code (the x86-64 row, §6).

Result (2026-12-05, branch `bytecode`), the two decided fixes:

- `Bytes` read setup hoisted (`compiler/hoist.zt`, `compiler/codegen.zt`): a `bytes_at(t, i)` in a loop that does
  not write text, of a `t` defined outside the loop, takes `len = byte_len(t)` and `data = byte_data(t)` from the
  preheader (`byte_data`: the heap form's data address, 0 for the inline form). The read is `cmp i, len`, one
  `cbz data` to an out-of-line inline-form read, and `ldrb`; the abort message is unchanged
  (`tests/native/bytes_abort_index_in_loop`, `bytes_abort_inline_index_in_loop`). `bytes_at` and `byte_data` no
  longer count as calls, so the loop's values stop moving to callee-saved registers.
- Dense `match` on `Int` as a balanced compare tree (`compiler/compare_trees.zt`, pass 17): a chain of `x == k`
  branches with at least 4 distinct keys becomes a tree of `x < k` tests; a leaf whose key is the only value left
  in its range jumps straight to its arm, the outer leaves keep `x == k` (`tests/native/match_int_tree`, unit tests
  with an IR interpreter in `compare_trees.zt`). A jump table was not needed: depth 3-4 is what clang emits here.

zt-ab-batch, linux-arm64 container, `ZONTAN_CPUS=1`, best of 7: bytecode 0.964 -> 0.537 s (0.557x; the probe
predicted 0.549 s), parser 0.971 -> 0.946 s, the other 17 programs 0.97-1.02x (interp and binary_trees re-run at
best of 15: 1.004-1.015x). Against C's 0.208 s the row is about 2.6x: the 1.25x bar stays missed, as predicted
(checks, the uniqueness tests before `set_index` and `bytes_set`, `len` and `data` kept in stack slots because the
loop's `bytes_set` calls the runtime). Self-build on the Mac 6.928 -> 6.974 s (best of 7, interleaved, same
source). Ubuntu and Docker verify ok, fuzz 5 x 200 with no mismatch.

## 3. calls (arm64 2.05x Rust, x86-64 3.23x)

Timing for this row and §4 is in cycles and instructions from `/usr/bin/time -l` (best of 3) as well as wall time:
the Mac load average was 10-21 during these runs (another session's verify), and cycles move far less with load
than wall time. Where both exist they agree (fib variants: wall ratios 0.73x, 0.66x, 0.50x against cycle ratios
0.73x, 0.65x, 0.50x).

Split by function (cycles, G; one function per probe copy, same input):

| part | Zontan | Rust | gap | share of the gap |
|---|---|---|---|---|
| whole program | 4.133 (wall 1.011 s) | 2.174 (0.516 s) | 1.959 | |
| `fib(42)` | 3.721 | 1.866 | 1.855 | 95% |
| `tak` x 30 | 0.400 | 0.315 | 0.085 | 4% |
| `ack` x 20 | 0.048 | 0.028 | 0.020 | 1% |

C (clang -O2) is 2.219, level with Rust. `tak`'s outer call is already a loop in Zontan (self tail call), so `tak`
and `ack` differ from Rust only in per-call cost.

`fib` probes (cycles, G):

| variant | main compiler | checks-off compiler |
|---|---|---|
| as written (`fib(n - 1) + fib(n - 2)`) | 3.721 | 3.983 |
| second call turned into a loop by hand (`acc += fib(m - 1)`, `m -= 2`) | 2.734 | 2.432 |
| the loop form, depth counter `add`/`sub` patched to `nop` in the binary | | 2.441 |
| the loop form, no depth counter, frame cut from 192 to 64 bytes | | 2.462 |
| Rust | 1.866 | |

Shares of the 1.855 G `fib` gap:

| cause | share | what the machine code does |
|---|---|---|
| the second recursive call stays a call | 0.99 G (53%) | rustc and clang rewrite `fib(n - 1) + fib(n - 2)` into a loop that calls `fib(m - 1)` and steps `m` by 2 (accumulator tail-call elimination), half the calls; Zontan makes both calls (known since bench/perf/README.md "rustc -O runs fib(38) in 0.08s") |
| checks | 0.30 G (16%) | overflow tests on `n - 1`, `n - 2` and the sum, the depth compare before each call |
| per-call shape | 0.57 G (31%) | 13.0 G instructions against Rust's 8.0 G in the same loop form: four callee-saved registers saved and restored where Rust saves two, register-to-register copies of every value around the call, the loop test at the top with an unconditional branch back, `mov sp, x29` in the epilogue |

Refuted by the binary patches: the depth counter (`add x28` / `sub x28` around each call) and the frame size cost
nothing measurable (2.432 / 2.441 / 2.462 G). The checks-off compiler makes the as-written `fib` 7% slower in
both cycles and wall time while it runs 15% fewer instructions; not analysed (code layout is the likely reason,
not shown).

The accumulator rewrite is not free for Zontan: `Int` addition aborts on overflow, and the rewrite turns a
right-nested sum into a left-nested one. The two abort at the same input only when every term has one sign (then
each partial sum lies between zero and the total) and nothing observable happens between the calls (a pure
function), so the pass needs a sign fact per term and a purity fact. rustc's release build has no overflow checks,
so it reassociates freely. Measured: the same Rust built with `-C overflow-checks=on` keeps both calls (`adds` +
`b.vs` on the sum; no test on `n - 1` and `n - 2`, which `n >= 2` bounds) and runs `fib` in 2.416 G cycles, 9.99 G
instructions; Zontan's 3.721 G is 1.54x that. Against checked Rust the gap is the checks Zontan keeps where a range
fact removes them (`n - 1`, `n - 2` after `n < 2` returned) and the per-call shape.

Peak memory (x86-64 0.8 MB against Rust 0.2 MB, arm64 0.5 MB; `hello` 0.2 MB on both): not the runtime's fixed
cost. The frame of every generated function has one 8-byte slot per IR value, spilled or not (`frame_bytes(fg.out +
fg.saves.len() + fg.func.value_types.len())`, `compiler/codegen.zt` `prologue`): `ack` has a 352-byte frame (x86-64
360) against Rust's 32 bytes, and `ack(2, 309)` nests about 620 calls deep. Measured at `exit_group` on the Ubuntu
box (gdb, `/proc/<pid>/status`): `hello` 192 kB resident (24 kB anonymous), the `fib` copy 244 kB, the `ack` copy
452 kB (248 kB anonymous), the whole program 464 kB. The rest of the gap to the cgroup figure (cgroup `memory.peak`
also counts kernel memory) is not broken down. The frame size costs no time (probe above).

Fixes and what each buys: accumulator recursion elimination with the sign and purity facts, about 0.99 G of the
1.96 G (calls about 1.45x Rust after it, `fib` only); frames sized by the spill slots the allocator really uses,
the peak-memory row (about 0.2 MB, both targets) and no time; the per-call shape (callee-saved registers, copies
around calls) is register-allocator work, about 0.57 G, not probed further.

**Frames fixed (2026-12-05, branch `calls-frame`).** Only values that live on the stack take frame words, and two
values share a word when their spans (first to last point where live) do not overlap (`stack_slots` in
`compiler/regalloc.zt`; a float pair takes three words). Frames of the `calls` program (macOS arm64): `ack`
336 -> 80 bytes, `fib` 192 -> 80, `tak` 288 -> 96, `main` 1712 -> 112; the compiler's own average frame 932 -> 132
bytes, its binary 22.42 -> 21.66 MB.

| `calls`, best of 5 (cgroup) | before (197a8dbf) | after | best other |
|---|---|---|---|
| peak memory x86-64 | 0.8 MB | 0.6 MB (0.5 on every core) | Rust 0.4-0.5, C static 0.5 |
| peak memory arm64 | 0.5 MB | 0.5 MB | Rust 0.3-0.5 |
| time x86-64 (best of 9, interleaved, no container) | 1.971 s | 1.848 s (0.94x) | |
| time arm64 (best of 7, interleaved) | 1.023 s | 1.022 s (1.00x) | |

These are sub-MB readings that move by 0.1-0.2 MB between runs of the same binary (Rust included), so on x86-64
the row may still read over 1.25x against Rust. The x86-64 time gain was not analysed (`interp` 0.97x there; `parser`,
`bytecode`, `json`, `grid`, `fannkuch` 0.98-1.01x). All 19 arm64 programs 0.98-1.015x.

Costs. Self-build on the Mac (best of 7, interleaved, same source): 7.03 -> 7.15 s, instructions +1.8%, cycles
+1.2%, peak footprint 575 -> 603 MB. The extra peak is one growth step of the `List[Int]` that holds the output
file in `write_macho` (`compiler/macho.zt`; macOS list growth copies), not memory the coloring keeps: the same
compiler with the coloring computed and then discarded peaks at 577 MB, and appending 0.4 MB of padding words to
the colored output brings it back to the old figure's step. `write_macho` now allocates the output list once at its final size (branch
`macho-reserve`): self-build peak footprint 603 -> 483 MB on the Mac (best of 7 runs interleaved, byte-identical
output, wall 6.95 -> 6.96 s). `stack_slots` is quadratic in the values live at once
(20,000 `let`s live across one call: 10.58 -> 10.88 s to compile). The `big_frame` test had to keep its values
live across the call to keep a large frame, which adds about 7 s of compile time to each golden run.

## 4. parser (arm64 1.68x Rust gnu, x86-64 2.18x)

Split by phase (cycles, G): generating the 53.7 MB source costs Zontan 1.126 against Rust 1.514 (Zontan is 0.74x
Rust there: Rust's `to_string` + `extend_from_slice` against `to_bytes(to_str(value))` + `push`); parsing it four
times costs 3.497 against 1.586 (2.2x). Whole program: 4.623 against Rust 3.100 and C 3.457. The parse gap is
1.91 G; the generator gives 0.39 G of it back.

The "field loads and stores in a `mut` struct" hypothesis of bench/perf/README.md is refuted, as for bytecode:
`skip_spaces` and `parse_number` are inlined into `parse_factor`, and `Parser` travels as two registers (`src`,
`pos`) in and three (`value`, `src`, `pos`) out of `parse_sum`, `parse_product` and `parse_factor`; no field is
loaded or stored.

Probes (cycles, G, whole program; the parse share is the whole minus the generator's 1.126, checks-off generator
1.116):

| variant | main compiler | checks-off compiler |
|---|---|---|
| as written | 4.623 | 4.021 |
| length kept in the struct (`p.pos < p.len`) | 4.364 | |
| each `p.src[p.pos]` read once into a local per test | 4.208 | |
| both | 4.004 | 3.619 |
| Rust | 3.100 | |

Shares of the 1.91 G parse gap:

| cause | share | what the machine code does |
|---|---|---|
| repeated `p.src[p.pos]` not merged | 0.42 G (22%) | `parse_number` reads the same byte three times per digit (`>= 48`, `<= 57`, the value) and `parse_sum` twice per operator test; each read is a full `Bytes` access (form test, length, bounds compare, form test again, load); clang and rustc load it once |
| length reloaded per loop test | 0.26 G (14%) | `p.pos < p.src.len()` tests the inline/heap form and loads the length every iteration, and the bounds check right after repeats both |
| checks | 0.59 G (31%) | bounds compares (each repeats the loop's own `pos < len` test), overflow tests on `pos + 1` and `value * 10 + c - 48`, the depth compare at each entry and call |
| both rewrites and checks together | 0.99 G (52%) | overlapping, so not the sum of the rows |
| not probed | 0.92 G (48%) | the `Bytes` form tested twice per access (bit 63 branch for the length, again for the data), `&&` chains built as booleans (`cset` + `cbz`) instead of branches, three-register returns copied through other registers, five to seven callee-saved registers saved per call (`parse_sum` saves x19-x25), frames of 0.5-1 KB (`parse_factor` 1040 bytes, the per-value slots of §3) |

Fixes and what each buys: merging repeated `Bytes` index reads of the same value at the same index when nothing
writes in between, about 0.4 G. Two things block it in the optimised IR (`zontan ir --passes 999`): the read is
`builtin bytes_at`, which is not in `compiler/cse.zt`'s pure builtins, and `a && b` joins in a block with a `Bool`
parameter (`b13(v78: Bool)` in `parse_factor`), so the read under the first test does not dominate the read under
the second; the `byte_len` before each loop test is pure but not hoisted. The
`Bytes` loop-invariant hoist of §2 (length and data pointer out of the loop), about 0.26 G. Range facts so the
bounds check does not repeat the loop test, part of the 0.59 G. Together about 1.0 G of the 1.52 G whole-program
gap: about 1.17x Rust in cycles on arm64 with every check gone, so a little above that with only the bounds part.

Peak memory (65.7 MB against 51.5 MB on x86-64, 65.4 MB on arm64; macOS footprint 66.1 MiB against Rust 54.3):
the growth of the large `Bytes` output in `source`, not the parse. When the buffer passes its 32 MiB capacity the
runtime allocates a fresh 64 MiB mapping and copies, so the old 32 MiB and the copied 32 MiB are resident at once.
Probe: the generator alone at 1,200,000 statements (32.2 MB of output) peaks at 34.1 MiB, at 1,260,000 (33.8 MB,
just past 32 MiB) at 66.1 MiB, and stays at 66.1 MiB up to the full size; Rust grows the same `Vec` with `realloc`
(the pages are moved, not copied) and peaks at the size plus about 2 MiB at every one of these sizes. A fresh
mapping per large buffer is also the recorded cause of the accepted `std.archive` tar time rows. The runtime
already remaps unique large blocks with `mremap` (`remap_unique_large`, `compiler/rt.zt`), but only for `List`
push, concat and reserve, and only on Linux without threads or `--guard-heap`; `Bytes` growth always copies, and
macOS has no remap path. Fix: send unique large `Bytes` growth through the same remap (Linux), and add a macOS
equivalent (`mach_vm_remap`) for both; the row would drop to about 1.03x.

Result (2026-12-05, branch `bytes-mremap`): `rt.concat`, which `Bytes` push and `+` and `Str` `+` all reach, now
remaps a unique large left side with the same routine as `List` (Linux, no threads, no `--guard-heap`; a shared,
static or self-concatenated left side still copies) and appends in place. Parser peak, same program and input:
arm64 container 65 -> 52 MB (zt-ab-batch, time
1.12 -> 1.11 s, best of 7); x86-64 Ubuntu box 65.2 -> 52.4 MiB (`/usr/bin/time`; time
1.81 -> 1.80 s, best of 7, `ZONTAN_CPUS=1` on one pinned core), against Rust's 51.5, about 1.02x. strace shows 6 `mremap` calls for the new test
`tests/native/bytes_large_growth`. macOS binaries are byte-identical (no remap path there yet).

Result (2026-12-05, branch `parser-time`), the three decided fixes:

- `&&` joins as branches (`compiler/merge.zt`): the outer `&&` of `a && b && c` left its `false` constant in the
  inner join block, so the join was not an empty test block and stayed a `Bool` parameter. Unused `Bool` constants
  are dropped before each threading round; `parse_number`'s loop test is now three branches.
- Repeated reads merged (`compiler/cse.zt`): `bytes_at` is a pure builtin and, like `byte_len`, is reused from a
  dominating block when the function writes no text in place. A write (`bytes_set`) makes a new value, so a read
  of the written copy keeps its own key (`tests/native/bytes_read_merge`, a unit test in `cse.zt`).
  `parse_number` reads its byte once per digit, `parse_sum` once per operator test.
- `byte_len` hoisted (`compiler/hoist.zt`, `compiler/zontan.zt`): scalarizing `Parser` left `src` as a loop-carried
  block parameter that each iteration passed back unchanged, so its length was not invariant. Trivial parameters are
  removed again after pass 13, and `bytes_at` counts as leaving text unwritten. The extra pass first cost 0.08 s of
  self-build; `remove_trivial_params` now looks only at a block's edge sources and the cost is gone (self-built
  compiler byte-identical).

Parser, best of 5, `resources.zt parser --runs 5`, linux-arm64 container, `ZONTAN_CPUS=1`: 1.144 -> 0.965 s,
1.68x -> 1.42x Rust gnu (0.680 s); zt-ab-batch best of 9 1.111 -> 0.967 s (0.87x). Mac (macOS binaries, best of
9): 1.066 -> 0.908 s, 1.47x -> 1.25x the probe's Rust build. Of that, the `&&` threading and merged reads are
nearly all (Mac 1.095 -> 0.953 s); the hoisted length adds little alone (0.998 -> 0.996 s), likely because the bounds check right after
the loop test still loads the length. The 1.25x bar is still missed on the goal-4 machine: the bounds and
overflow checks (31% of the gap before) and the `Bytes` form tests remain, as this section predicted. Self-build
on the Mac 6.91 -> 6.95 s (best of 7, same source). Ubuntu and Docker verify ok.

## 5. Peak memory, the other rows over the bar

| row | x86-64 | arm64 | cause |
|---|---|---|---|
| calls | 3.00x (0.8 against 0.2 MB) | 0.5 MB | per-value frame slots, §3 (fixed 2026-12-05: x86-64 0.6 MB) |
| parser | 1.28x | 1.27x | `Bytes` growth by copy, §4 |
| ledger | 1.41x (220.2 against C++ 156.4 MB; Rust 1.12x) | 1.41x (same bytes) | strings of 8-15 bytes are heap objects |
| group_by | 1.38x (117.3 against C++ 84.9 MB; Rust 0.94x) | 1.38x (same bytes) | strings of 8-15 bytes are heap objects |
| fannkuch | 1.42x (0.5 against 0.4 MB) | 1.91x (0.5 against 0.3 MB) | sub-MB, cgroup page granularity; not analysed |
| http | 1.22x (0.3 against 0.2 MB, under the bar) | 0.99x | sub-MB; not analysed |

None of these is x86-64-specific: the arm64 figures of the same programs are the same or worse.

ledger and group_by: a `Str` of at most 7 bytes is stored inline in its word (`INLINE_MAX = 7`, `compiler/rt.zt`);
`acct-12345` (10 bytes, two per `Txn`, 2 million `Txn`) and `svc-12 INFO 345` (15-16 bytes, 2 million lines) are
32-byte heap objects plus their 8-byte slot, where C++'s `std::string` keeps up to 15 bytes inside its 32-byte
value. Probe (macOS footprint, 2,000,000 transactions): ledger as written 222.1 MiB, the same program with names
`a12345` (inline) 100.6 MiB, C++ 126.2 MiB; so the heap strings are the whole gap and more. group_by is not probed
(its lines cannot be made 7 bytes long without changing the program), so its share is not measured; its 2 million
lines are the same kind of 15-16-byte heap strings. Fix: inline strings up to 15 bytes, a change of the `Str` layout in the compiler, the runtime, the x86-64
translator's view of it and the wasm backend: a data-layout decision, not a local fix. These two rows were already
over against C++ and inside the goal-4 memory bar (every program <= 1.50x) on 2026-12-02.

## 6. x86-64, the 18 programs over the bar

The x86-64 backend translates the finished arm64 code ([x86_64](../x86_64.md)), so every arm64 cause above is in
the x86-64 numbers too. The translator's own share per program is the ratio of the two rows' ratios: (Zontan / best
on x86-64) / (Zontan / best on arm64), arm64 from the 2026-12-02 release table (the three new programs from the
2026-12-04 arm64 run):

| program | arm64 | x86-64 | x86-64 / arm64 |
|---|---|---|---|
| bytecode | 4.97x | 6.05x | 1.22 |
| calls | 2.05x | 3.23x | 1.58 |
| parser | 1.68x | 2.18x | 1.30 |
| json | 1.20x | 1.99x | 1.66 |
| spectral_norm | 0.98x | 1.88x | 1.92 |
| fannkuch | 1.19x | 1.77x | 1.49 |
| nbody | 1.00x | 1.75x | 1.75 |
| group_by | 1.13x | 1.69x | 1.50 |
| http_server | 1.19x | 1.64x | 1.38 |
| http | 1.31x | 1.62x | 1.24 |
| tokenize | 1.22x | 1.48x | 1.21 |
| stats | 1.27x | 1.48x | 1.17 |
| ledger | 1.00x | 1.40x | 1.40 |
| report | 1.04x | 1.40x | 1.35 |
| grid | 1.29x | 1.39x | 1.08 |
| pipeline | 1.09x | 1.35x | 1.24 |
| interp | 0.89x | 1.31x | 1.47 |
| json_std | 1.02x | 1.29x | 1.26 |

Over the 18 goal-4 programs with both figures (these 15 plus sort_structs 1.23, word_freq 1.39, binary_trees 1.81)
the factor's geomean is 1.40. 12 of the 15 goal-4 programs over the bar on x86-64 are inside it on arm64; http,
stats and grid are over on both (their arm64 causes are recorded in the goal-4 rows). So the row's cause is the
translator, and its measured parts are those of the 2026-12-03 loss profile on the same box (no new probe here):
x86-64 has 16 general registers against arm64's 31, the 13 x86 homes go to the arm64 registers the whole program
uses most, and the rest (loop variables, frame pointer, often the depth counter `x28`) live in `fs:` memory slots,
loaded after stores in hot loops; two-operand forms and flag repair add moves. User-function weighting of the homes
(merged 403f70d7, in this table) took fib from 890 to 633 ms and json from 722 to 669 ms; with refinements dropped,
the single global map of 13 homes is the limit. The 2026-12-03 checks-off probe cost -39% on x86-64 fib against 0%
on arm64 because the depth counter lived in memory there.

Fix: per-function homes (a register map per function instead of one per program) or a native x86-64 lowering of
user functions; both are large (the backend's founding decision, [x86_64](../x86_64.md) "Decision"), and the arm64
fixes of §2-§4 lower the x86-64 rows by the same factor.

## Sources read and not opened

Read: this repository (compiler, runtime, bench/perf programs and README, goals, direction §9, asm-speed, x86_64).
Measured as black boxes (§1): clang -O2, rustc (also with `-C overflow-checks=on`, §3) and C++ builds of the bench/perf
programs, with `/usr/bin/time -l`, gdb, `/proc/<pid>/status` and strace. The machine code those compilers emitted for
the bench programs was read to name causes, and a fix was shaped on it: the compare-tree depth of pass 17 was matched to
the code clang emitted for the same program (§2: probe row "nested `if` tree (depth 3-4, as clang's)" and "A jump table
was not needed: depth 3-4 is what clang emits here"). The other readings: §2 ("clang's is about 20 ... dispatches
through a compare tree of depth 3-4"), §3 ("what the machine code does": rustc and clang loop the second recursive call;
Rust saves two callee-saved registers), §4 ("clang and rustc load it once"; Rust grows the `Vec` with `realloc`). Named
with no record of what was read: C++ `std::string` keeping 15 bytes inline (§5), Rust's `to_string` and
`extend_from_slice` (§4), the macOS `mach_vm_remap` call (§4). No record of any source code of another project opened.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
Decided by the user 2026-12-10 ([sources](../sources.md) §4.2): no departure for the machine code, a black-box output of
clang and rustc for this repository's programs; the depth of pass 17 is an idea taken from it, no instruction sequence.
The C++ and Rust library internals of §4 and §5 have no recorded origin.
