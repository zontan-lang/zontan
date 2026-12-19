# Runtime benchmark

Five programs, each written in Zontan, Rust (the native ceiling) and Python (the interpreter baseline). Every program
reads its size from stdin and prints a checksum; the runner fails if the outputs disagree (numbers to 1e-9).

Columns: `rust` (the ceiling), `native` (`zontan build`, a static Linux arm64 ELF), `wasm` (`zontan build --target
wasm`, run by Node) and `python`. The tables below from before stage D also have a `zontan` column: the removed Rust
tree-walking interpreter. Native binaries run in `docker run --platform linux/arm64 alpine` (Colima on an arm64 Mac:
same CPU, Linux VM) and are timed inside the container with busybox `time` (10 ms resolution), so container start-up
is not counted. `native peak` is the peak RSS of the native run. `n/a` = the backend does not support the program yet,
`oom` = killed by the kernel.

| Program | Stresses |
|---|---|
| nbody | Float arithmetic, struct fields updated in place through a `mut List` param |
| binary_trees | allocating and freeing a recursive enum |
| fannkuch | Int list index reads and writes in tight loops |
| spectral_norm | function calls, Int-to-Float, building a list with `push` |
| word_freq | string building, `join`/`split`, `Map[Str, Int]`, `sort_by` |
| interp | a recursive enum expression tree: build, simplify (rebuild), evaluate with `match` |
| tokenize | `chars()` scan with `is_alpha`/`is_digit`/`is_space`, per-char `+`, `Map[Str, Int]` iterated in order |
| sort_structs | `sort_by` on structs with two-key closures (Int and Str keys), `filter`/`map`/`fold`, `enumerate` |
| grid | `List[List[Int]]` dynamic programming (`table[i][j] = ...`), `for` over `range`, row-by-row `push` |
| pipeline | `filter`/`map`/`sum`/`fold` chains over a `List` of scalar structs, one chain per region in a `for` |
| http | `std.net` HTTP client (`write_request` / `read_response`) against a hand-written server in the same process, one keep-alive connection |
| http_server | `serve` with 4 pre-forked workers answering 4 `spawn`ed keep-alive client tasks (Rust: threads, Python: `ThreadingHTTPServer` + threads) |

Run from the repo root (compiles with `bin/zontan`, the Rust programs into `~/.cache/zontan-perf/`):

```
python3 bench/perf/run.py                       # all programs, best of 3
python3 bench/perf/run.py nbody --runs 1 --size nbody=10000 --skip python
python3 bench/perf/run.py --skip native               # without docker
```

## Baseline 2026-11-16 (tree-walking interpreter)

Apple M4 Pro, rustc 1.96 `-C opt-level=3`, Python 3.9.6, best of 3.

| program | size | rust | zontan | python | zontan/rust | python/rust |
|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.022s | 16.086s | 5.321s | 723.1x | 239.2x |
| binary_trees | 16 | 0.508s | 7.933s | 2.135s | 15.6x | 4.2x |
| fannkuch | 10 | 0.139s | 20.978s | 6.048s | 150.7x | 43.5x |
| spectral_norm | 1000 | 0.025s | 15.393s | 5.320s | 619.4x | 214.1x |
| word_freq | 1000000 | 0.045s | 1.643s | 0.440s | 36.7x | 9.8x |

The interpreter is ~3-4x slower than CPython. The goal of the native backend is zontan/rust close to 1x.

## Native step 2, 2026-11-16 (stack-slot codegen, bump allocation, nothing is freed)

Same machine; Colima VM with 4 cores and 8 GB. Best of 3.

| program | size | rust | native | zontan | python | native/rust | zontan/rust | python/rust | native peak |
|---|---|---|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.022s | oom | 16.123s | 5.190s | oom | 730.7x | 235.2x | - |
| binary_trees | 16 | 0.510s | 0.270s | 7.609s | 2.139s | 0.5x | 14.9x | 4.2x | 687 MB |
| fannkuch | 10 | 0.138s | oom | 20.931s | 6.064s | oom | 151.4x | 43.9x | - |
| spectral_norm | 1000 | 0.024s | 0.500s | 15.581s | 5.255s | 20.4x | 636.3x | 214.6x | 154 MB |
| word_freq | 1000000 | 0.044s | n/a | 1.555s | 0.436s | n/a | 35.7x | 10.0x | - |

nbody and fannkuch at reduced sizes (they need ~10 GB at full size because nothing is freed):

| program | size | rust | native | zontan | python | native/rust | zontan/rust | python/rust | native peak |
|---|---|---|---|---|---|---|---|---|---|
| nbody | 100000 | 0.004s | 0.220s | 1.651s | 0.541s | 57.6x | 432.1x | 141.7x | 1030 MB |
| fannkuch | 9 | 0.014s | 0.220s | 1.768s | 0.534s | 15.8x | 126.8x | 38.3x | 1059 MB |

Reading:
- Native is 7-31x faster than the interpreter and 2.4-10x faster than CPython, but still 16-58x off Rust: every value
  lives in a stack slot, and every list or struct update copies (no RC, so no in-place reuse).
- binary_trees beats Rust only because the bump allocator never frees; Rust pays for `drop`. This number will get worse
  with RC and is not a win.
- word_freq needs `chars` on `Str` and `Map`, which the backend does not support yet.
- Memory, not speed, is the blocker for full sizes: ~10 KB per nbody step, ~1 GB for fannkuch 9. Next: RC + free
  lists + Perceus in-place reuse (native step 3), then register allocation.

## Native step 3, 2026-11-16 (reference counting, size-class free lists, in-place reuse)

Same machine and VM. Best of 3. The interpreter and Python columns did not change; see the step 2 table.

| program | size | rust | native | native/rust | native peak | step 2 native | step 2 peak |
|---|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.022s | 0.610s | 28.2x | 1 MB | oom | ~10 GB |
| binary_trees | 16 | 0.494s | 0.240s | 0.5x | 12 MB | 0.270s | 687 MB |
| fannkuch | 10 | 0.134s | 0.660s | 4.9x | 1 MB | oom | ~10 GB |
| spectral_norm | 1000 | 0.025s | 0.470s | 18.5x | 1 MB | 0.500s | 154 MB |
| word_freq | 1000000 | 0.043s | n/a | n/a | - | n/a | - |

What changed:
- Every heap object has a header word `size class << 56 | count`. `rt_alloc` rounds a request up to a power of two and
  pops a per-class free list before bumping; `rt_free` pushes the object back. Statics carry a count of 2^54, so they
  never reach zero and need no checks.
- An IR pass (`compiler/rc.zt`) inserts `dup`/`drop` from liveness: operands are consumed (constructors, calls, updates,
  edge arguments, returns) or borrowed (everything else), and projections (`field`, `index`, ...) take a reference.
- Updates reuse unique objects in place: `set_field`, `set_index`, `push`, `+` on lists and strings. The spare
  capacity of the size class makes repeated `push` and `s = s + t` amortized O(1).
- Borrow elision: a projection used only by borrows while its base stays alive takes no reference (`bodies[i].x`
  costs no RC traffic).
- Take/put: `index` followed by `set_index` at the same index on a list that dies there moves the item out of the
  list (`take`), so the `set_field` in between updates the struct in place. Before this, nbody took 1.23s.
- `zontan build --rc-check` releases main's result and prints `live objects: N` if anything leaked; the native fixture suite
  builds with it, so a leak fails the test.

Reading:
- Full sizes now run in about 1 MB. fannkuch is 4.9x Rust, nbody 28x, spectral_norm 18.5x. What is left is the
  stack-slot codegen: every value goes through memory, every float through a general register, and every index is
  bounds-checked. Next step: register allocation (Zig-style reverse-order selection with liveness).
- binary_trees still beats Rust: popping a size-class free list is cheaper than malloc/free. Trees are now freed by
  a generated drop routine per type (12 MB peak instead of 687 MB), so the number is no longer an artifact of never
  freeing.

## Native step 4, 2026-11-16 (register allocation)

Same machine and VM. `python3 bench/perf/run.py nbody binary_trees fannkuch spectral_norm --skip python,zontan`.

| program | size | rust | native | native/rust | native peak | step 3 native | step 3 native/rust |
|---|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.022s | 0.120s | 5.4x | 1 MB | 0.610s | 28.2x |
| binary_trees | 16 | 0.514s | 0.170s | 0.3x | 12 MB | 0.240s | 0.5x |
| fannkuch | 10 | 0.141s | 0.220s | 1.6x | 1 MB | 0.660s | 4.9x |
| spectral_norm | 1000 | 0.025s | 0.100s | 4.1x | 1 MB | 0.470s | 18.5x |

What changed:
- `compiler/regalloc.zt`: per-function liveness over SSA values, one live interval per value (the hull of its
  definition, uses and block boundaries where it is live), and linear scan. Ints and pointers get x19-x26; floats get
  d16-d31 when no call into generated code falls inside the interval, else d8-d15. Out of registers, the value whose
  interval ends last goes to its stack slot.
- Functions save the callee-saved registers they use in the prologue and restore them before returning. The runtime
  routines never touch d registers and save any x19+ they use, so only calls into generated code (user functions,
  runtime.zt, closures, `map`) count as calls.
- Block arguments are a parallel move between homes (cycles broken through x9), not a round trip through the
  outgoing area.
- Arithmetic, comparisons, branches, field and index loads, float math and call arguments read and write register
  homes directly; floats no longer go through a general register.

Reading:
- nbody 5.4x, spectral_norm 4.1x, fannkuch 1.6x Rust. What remains: stack-passed call arguments and results, a bounds
  check on every index, compare and branch as two steps, and no loop-aware spill choice or coalescing of block
  parameters with their edge arguments.

## Native step 5, 2026-11-16 (inlining, bounds-check reuse, fused branches)

Same machine and VM. `python3 bench/perf/run.py nbody binary_trees fannkuch spectral_norm --skip python,zontan`.

| program | size | rust | native | native/rust | native peak | step 4 native | step 4 native/rust |
|---|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.022s | 0.100s | 4.5x | 1 MB | 0.120s | 5.4x |
| binary_trees | 16 | 0.499s | 0.170s | 0.3x | 12 MB | 0.170s | 0.3x |
| fannkuch | 10 | 0.136s | 0.190s | 1.4x | 1 MB | 0.220s | 1.6x |
| spectral_norm | 1000 | 0.024s | 0.040s | 1.6x | 1 MB | 0.100s | 4.1x |

What changed:
- `compiler/inline.zt`: before reference counting, calls to small leaf functions (at most 32 instructions, no calls,
  closure calls or `map`) are replaced by a copy of the callee's blocks; its returns jump to a continuation block.
  Sites inside the copy remember the call site (`inlined_at`), and an abort there pushes that call site onto
  the trace first, so messages and `called from` lines match the interpreter. An `Inlined` marker keeps the
  call-depth check at the old call site.
- A bounds check is skipped when the same (list, index) pair was already checked earlier in the block; a list
  produced by `set_index` has the length of its input.
- A comparison used only by the branch that ends its block sets flags and the branch tests them (`cmp; b.cond`)
  instead of materialising a bool. A jump to the block laid out next is dropped, and a branch whose edge needs no
  moves goes straight to its target.

Reading:
- spectral_norm 1.6x: `matrix_at` now runs inline in the inner loop. fannkuch 1.4x, nbody 4.5x.
- nbody's inner loop is still dominated by six field updates through `take` / `set_field` / `set_index`, each with
  uniqueness checks on the list and the struct, plus four repeated reads of `bodies[i]` that are not merged.

## Native step 6, 2026-11-16 (CSE, uniqueness facts, cold shared paths)

Same machine and VM. `python3 bench/perf/run.py nbody binary_trees fannkuch spectral_norm --skip python,zontan`.

| program | size | rust | native | native/rust | native peak | step 5 native | step 5 native/rust |
|---|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.022s | 0.050s | 2.3x | 1 MB | 0.100s | 4.5x |
| binary_trees | 16 | 0.513s | 0.170s | 0.3x | 12 MB | 0.170s | 0.3x |
| fannkuch | 10 | 0.139s | 0.170s | 1.2x | 1 MB | 0.190s | 1.4x |
| spectral_norm | 1000 | 0.025s | 0.040s | 1.6x | 1 MB | 0.040s | 1.6x |

What changed:
- `compiler/cse.zt`: block-local common subexpression elimination before reference counting (native only): pure
  arithmetic, comparisons of scalars, field / variant field / tag / index reads and pure scalar builtins. A heap value
  is merged only when no use of it consumes it, and heap entries are forgotten after any instruction that consumes a
  heap operand, so borrowed projections stay elidable. nbody's four reads of `bodies[i]` and `bodies[j]` become one.
- Codegen tracks, per block, which values are known unique (results of `set_field`, `set_index`, allocations and
  lists after a `take`; a `dup` forgets the fact). Updates on a known unique value skip the uniqueness check.
- `take` no longer clears the slot: on a shared list it clones the list into the list's home, and the matching
  `set_index` stores straight into the slot with no checks.
- Shared paths of `take`, `set_field` and `set_index` moved to out-of-line stubs, so the unique path falls through;
  updates use the register homes directly instead of going through x0.
- Constants without uses are not materialised; `+`, `-` and comparisons with an Int constant in 0..4095 use the
  immediate forms.

Reading:
- nbody 2.3x: each field update is now index load, one struct uniqueness check, field load, float op, store, store.
  What remains: register moves between a list and the `set_index` result (no coalescing yet), the struct check, and
  stack-passed call arguments elsewhere. Timings are at the 10 ms resolution of the harness.

## Native step 7, 2026-11-16 (coalescing, item forwarding, constant division, bounded steps)

Same machine and VM. `python3 bench/perf/run.py nbody binary_trees fannkuch spectral_norm --skip python,zontan`.

| program | size | rust | native | native/rust | native peak | step 6 native | step 6 native/rust |
|---|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.022s | 0.040s | 1.8x | 1 MB | 0.050s | 2.3x |
| binary_trees | 16 | 0.515s | 0.170s | 0.3x | 12 MB | 0.170s | 0.3x |
| fannkuch | 10 | 0.141s | 0.160s | 1.1x | 1 MB | 0.170s | 1.2x |
| spectral_norm | 1000 | 0.025s | 0.040s | 1.6x | 1 MB | 0.040s | 1.6x |

The default sizes sit near the 10 ms timer resolution, so this step was also measured at larger sizes
(`--size nbody=10000000 --size fannkuch=11 --size spectral_norm=3000 --size binary_trees=18`):

| program | size | rust | step 6 native | step 6 native/rust | step 7 native | step 7 native/rust |
|---|---|---|---|---|---|---|
| nbody | 10000000 | 0.202s | 0.560s | 2.8x | 0.400s | 2.0x |
| binary_trees | 18 | 2.294s | 0.810s | 0.4x | 0.810s | 0.4x |
| fannkuch | 11 | 1.688s | 2.060s | 1.2x | 1.990s | 1.2x |
| spectral_norm | 3000 | 0.212s | 0.440s | 2.1x | 0.430s | 2.0x |

What changed:
- Register allocation coalesces the result of `set_field` / `set_index` into its base's register when the base dies
  there, and prefers the register of a block parameter's edge partners (both directions) when it is free.
- Codegen remembers, per block, which register holds `list[index]` after a `set_index` or an `index`; a later
  `index` of the same (list, index) reuses that register instead of reloading, and inherits the "known unique" fact
  of the stored value. Calls, `dup` and `poke` forget everything; a write to that register forgets the entry.
- A `set_index` that puts back the struct just taken from the same slot, after an in-place `set_field` (struct
  already known unique), stores nothing: the slot still holds that pointer.
- `x / 2^k` with a constant divisor uses shifts (rounding toward zero); other constant divisors skip the zero and
  overflow checks.
- `compiler/bounds.zt`: a must-analysis over branch edges records values known strictly below another Int
  (`x < y` taken, `x >= y` not taken, and the mirrored cases); `x + 1` / `x - 1` on such a value skips the
  overflow check.

Reading:
- nbody 2.0x (large size): each field update after the first on the same body is now load field, float op, store
  field. The first update per body still checks the struct's reference count.
- spectral_norm did not move: its inner loop is bound by instruction throughput (overflow checks on the index
  arithmetic, the call-depth check kept at the inlined `matrix_at` site, and the constant 1.0 rebuilt each
  iteration), not by calls. Register-passed call arguments were not done for that reason.

## Native step 8, 2026-11-16 (block merging, operand reuse, bounds-check elision)

Same machine and VM. `python3 bench/perf/run.py nbody binary_trees fannkuch spectral_norm --skip python,zontan`.

| program | size | rust | native | native/rust | native peak | step 7 native | step 7 native/rust |
|---|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.023s | 0.040s | 1.7x | 1 MB | 0.040s | 1.8x |
| binary_trees | 16 | 0.516s | 0.180s | 0.3x | 12 MB | 0.170s | 0.3x |
| fannkuch | 10 | 0.142s | 0.170s | 1.2x | 1 MB | 0.160s | 1.1x |
| spectral_norm | 1000 | 0.026s | 0.030s | 1.2x | 1 MB | 0.040s | 1.6x |

Large sizes (`--size nbody=10000000 --size fannkuch=11 --size spectral_norm=3000 --size binary_trees=18`):

| program | size | rust | step 7 native | step 7 native/rust | step 8 native | step 8 native/rust |
|---|---|---|---|---|---|---|
| nbody | 10000000 | 0.202s | 0.400s | 2.0x | 0.410s | 2.0x |
| binary_trees | 18 | 2.294s | 0.810s | 0.4x | 0.830s | 0.4x |
| fannkuch | 11 | 1.688s | 1.990s | 1.2x | 2.010s | 1.2x |
| spectral_norm | 3000 | 0.212s | 0.430s | 2.0x | 0.270s | 1.2x |

What changed:
- `compiler/merge.zt`: after inlining, branches on a `bool` constant become jumps, and a block that jumps to a block
  with no other predecessor absorbs it (the target's parameters are replaced by the jump's arguments). Inlined
  callees no longer copy their arguments into parameter registers, and CSE sees larger blocks.
- Register allocation lets the result of a float `+ - * /`, or of a `+ 1` / `- 1` known not to overflow, take the
  register of an operand whose last use is that instruction. Loop counters and accumulators stay in one register,
  so the back edge has no moves.
- Float constants use `fmov dN, #imm` when the value fits the 8-bit form, `fmov dN, xzr` for 0.0.
- x18 holds the call-depth limit (set in `_start`), so each depth check is `cmp x28, x18; b.hs`.
- `compiler/bounds.zt` now keeps pairs (`x < y`), finds Int values that are never negative (non-negative
  constants, `len`, and `+ * / %` of such values, block parameters fed only by such values), and gives every list
  the list whose length it shares (`set_index` keeps the length; a block parameter fed by lists of one length keeps
  it). `xs[i]` skips the bounds check when `i` is never negative and `i < len(ys)` holds on entry to the block,
  with `ys` the same length as `xs`.

Reading:
- spectral_norm 1.2x: the inner loop went from about 37 instructions to 28. What is left is the overflow checks on
  the index arithmetic of `matrix_at` and the depth check at the inlined call site.
- nbody did not move: its two bounds checks per pair are gone, but the loop is bound by `fsqrt` / `fdiv` latency
  and the first update of each body still checks the body's reference count.
- fannkuch: the remaining gap comes from `count_flips` cloning the permutation on its first write (copy on write,
  one allocation per permutation), where Rust reuses one buffer and reverses with SIMD.

## Native step 9, 2026-11-16 (integer ranges, loop-entry unshare, loop rotation)

Same machine and VM. `python3 bench/perf/run.py nbody binary_trees fannkuch spectral_norm --skip python,zontan`.

| program | size | rust | native | native/rust | native peak | step 8 native | step 8 native/rust |
|---|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.022s | 0.030s | 1.3x | 1 MB | 0.040s | 1.7x |
| binary_trees | 16 | 0.517s | 0.180s | 0.3x | 12 MB | 0.180s | 0.3x |
| fannkuch | 10 | 0.142s | 0.150s | 1.1x | 1 MB | 0.170s | 1.2x |
| spectral_norm | 1000 | 0.026s | 0.020s | 0.8x | 1 MB | 0.030s | 1.2x |

Large sizes (`--size nbody=10000000 --size fannkuch=11 --size spectral_norm=3000 --size binary_trees=18`):

| program | size | rust | step 8 native | step 8 native/rust | step 9 native | step 9 native/rust |
|---|---|---|---|---|---|---|
| nbody | 10000000 | 0.209s | 0.410s | 2.0x | 0.360s | 1.7x |
| binary_trees | 18 | 2.358s | 0.830s | 0.4x | 0.820s | 0.3x |
| fannkuch | 11 | 1.709s | 2.010s | 1.2x | 1.850s | 1.1x |
| spectral_norm | 3000 | 0.215s | 0.270s | 1.2x | 0.220s | 1.0x |

What changed:
- `compiler/bounds.zt` computes an interval `[lo, hi]` for every Int value: constants, `len` / `byte_len`
  (below 2^48, since every list or string of that length occupies memory), `+ - * / %` and negation over the
  operand intervals, block parameters as the hull of their incoming arguments (widened to the Int limits when a
  loop keeps growing them), and operands narrowed by the `x < y` facts on entry to the block. Arithmetic whose
  exact interval fits in 64 bits skips its overflow check; division and remainder skip the zero check when the
  divisor interval excludes zero. This replaces the separate non-negative analysis and the `+ 1` / `- 1` rule.
  `x / 2^k` on a non-negative `x` is one `asr`.
- `compiler/unique.zt` carries "reference count is 1" facts across blocks (a must-analysis: `set_index`,
  `set_field` and `take` establish them, `dup` removes them, block parameters get them when every incoming
  argument has them). When every back edge of a loop brings a unique list (the loop always writes it) and the
  list dies at the jump into the loop, the jump makes it unique once, so the loop body needs no check.
- A struct cloned by `set_field` because it was shared is written back into its list slot by the clone path
  itself, so the fast path no longer stores the same pointer back.
- Float constants inside loops move to the function entry.
- A jump to a loop header that only compares and branches repeats the compare and branch in place, so a loop
  iteration ends in one conditional branch instead of a jump plus a branch.

Reading:
- spectral_norm 1.0x: the inner loop is 19 instructions; the only check left is the overflow check on
  `(i + j) * (i + j + 1)`, which no length bound can rule out, and the call-depth check at the inlined call.
- nbody 1.7x: per pair, the two struct reference-count checks (a body may be shared with another list) and
  pointer chasing through the list of structs remain; Rust stores the structs inline.
- fannkuch 1.1x: unchanged sources of the gap (copy on write of the permutation, two bounds checks per swap).

## Native step 10, 2026-11-16 (relational facts, slot forwarding, ordered bounds checks, `&&` threading)

Same machine and VM. `python3 bench/perf/run.py nbody binary_trees fannkuch spectral_norm --skip python,zontan`.

| program | size | rust | native | native/rust | native peak | step 9 native | step 9 native/rust |
|---|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.022s | 0.030s | 1.3x | 1 MB | 0.030s | 1.3x |
| binary_trees | 16 | 0.510s | 0.180s | 0.4x | 12 MB | 0.180s | 0.3x |
| fannkuch | 10 | 0.139s | 0.150s | 1.1x | 1 MB | 0.150s | 1.1x |
| spectral_norm | 1000 | 0.025s | 0.020s | 0.8x | 1 MB | 0.020s | 0.8x |

Large sizes (`--size nbody=10000000 --size fannkuch=11 --size spectral_norm=3000 --size binary_trees=18`):

| program | size | rust | step 9 native | step 9 native/rust | step 10 native | step 10 native/rust |
|---|---|---|---|---|---|---|
| nbody | 10000000 | 0.209s | 0.360s | 1.7x | 0.360s | 1.8x |
| binary_trees | 18 | 2.358s | 0.820s | 0.3x | 0.820s | 0.4x |
| fannkuch | 11 | 1.709s | 1.850s | 1.1x | 1.830s | 1.1x |
| spectral_norm | 3000 | 0.215s | 0.220s | 1.0x | 0.220s | 1.0x |

The `run.py` timer has 10 ms resolution, so the step 9 and step 10 binaries were also run alternately in one
container (9 runs each, 5 for fannkuch, best of): nbody 0.360s -> 0.350s, fannkuch 1.820s -> 1.810s,
spectral_norm 0.210s -> 0.210s. The rust column moves by a few percent between sessions.

What changed:
- `strict_bounds` facts (`x < y` on entry to a block) now also come from `x + c` / `x - c` with a constant `c`
  whose result is passed along a jump, are closed under transitivity, and follow jumps into block parameters
  (facts about the target's old parameters are dropped, facts about an argument become facts about the parameter
  it feeds). `j = i + 1; while j < n { ..; j += 1 }` now knows `i < j` in the loop body. Inside a block, codegen
  adds the facts of each `+ c` / `- c` as it goes.
- `xs[k]` read before `xs[i] = v` is reused after the write when `k < i` or `i < k` is known (nbody no longer
  reloads `bodies[j]` after updating `bodies[i]`).
- A bounds check is skipped when a larger index into a list of the same length was already checked in the block
  and the index is never negative (`xs[i] = xs[i + 1]`). When the larger index is checked later in the block with
  only non-aborting instructions in between (`let held = xs[i]; xs[i] = xs[j]` with `i < j`), the larger one is
  checked first; its cold path checks the smaller one and reports whichever access the program reaches first.
- `list + 16` stays in x11 across consecutive accesses to the same list in a register (fannkuch swap loop: 15 -> 11
  instructions).
- CSE merges equal `Int` / `Float` / `Bool` constants within a block, so `i + 1` written twice becomes one value.
- `compiler/merge.zt`: a block that only branches on its own `Bool` parameter (how `a && b` and `a || b` are
  lowered) is threaded: a jump passing a constant goes straight to the matching target, and a jump passing a
  computed value branches on it in place. The loop body of `while i < xs.len() && xs[i] >= 0` now has a single
  predecessor and knows `i < xs.len()`.

Reading:
- nbody stays at about 1.7x. Keeping `bodies[i].vx` in registers across the inner loop (written by hand as a
  variant) gained only 3%: the loop is bound by `fsqrt` + `fdiv` throughput, about 10 cycles per pair. Rust knows
  the five bodies at compile time, unrolls the pair loop and computes two pairs per `fsqrt.2d` / `fdiv.2d`.
- fannkuch at n = 11 runs 40M permutations at about 140 cycles each; most of it is mispredicted exits of the
  flip and swap loops, which Rust's `reverse` pays as well. Copy on write of the permutation and the spills in
  the outer loop are the rest.

## Native step 11, 2026-11-16 (coverage: composites, maps, closures, text)

Same machine and VM. `python3 bench/perf/run.py --skip python,zontan`. word_freq builds natively for the first time;
every program in the suite now runs on the native backend, and tests/native has 63 fixtures with no skips.

| program | size | rust | native | native/rust | native peak | step 10 native | step 10 native/rust |
|---|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.022s | 0.030s | 1.4x | 1 MB | 0.030s | 1.3x |
| binary_trees | 16 | 0.496s | 0.170s | 0.3x | 12 MB | 0.180s | 0.4x |
| fannkuch | 10 | 0.135s | 0.150s | 1.1x | 1 MB | 0.150s | 1.1x |
| spectral_norm | 1000 | 0.025s | 0.020s | 0.8x | 1 MB | 0.020s | 0.8x |
| word_freq | 1000000 | 0.042s | 0.310s | 7.3x | 82 MB | n/a | n/a |

Large sizes (`--size nbody=10000000 --size fannkuch=11 --size spectral_norm=3000 --size binary_trees=18
--size word_freq=5000000`):

| program | size | rust | step 10 native | step 10 native/rust | step 11 native | step 11 native/rust |
|---|---|---|---|---|---|---|
| nbody | 10000000 | 0.199s | 0.360s | 1.8x | 0.350s | 1.8x |
| binary_trees | 18 | 2.296s | 0.820s | 0.4x | 0.800s | 0.3x |
| fannkuch | 11 | 1.665s | 1.830s | 1.1x | 1.800s | 1.1x |
| spectral_norm | 3000 | 0.211s | 0.220s | 1.0x | 0.210s | 1.0x |
| word_freq | 5000000 | 0.200s | n/a | n/a | 0.980s | 4.9x |

The first four programs did not change; their numbers move within the timer resolution.

What changed:
- `compiler/legalize.zt`: `to_str` (and so string interpolation), `==` / `!=` and `contains` on lists, maps, tuples,
  structs and enums become calls to generated helpers, one per type (a recursive type gets a recursive helper).
  Codegen only sees scalar comparisons and scalar `to_str`.
- `compiler/maps.zt`: `Map[K, V]` is lowered to a pair of sorted lists `(keys, values)`. Generated helpers per
  `(K, V)`: `Find` (binary search, returns the slot or `-(insertion point + 1)`), `GetAt`, `InsertAt` (pushes, then
  shifts the tail up by one), `Remove` and `Entries`. `get`, `has_key`, `m[k]`, `insert` and `m[k] = v` on the same
  map value and key within a block share one `Find`, so `counts.insert(w, counts.get(w).unwrap_or(0) + 1)` searches
  once.
- `compiler/closures.zt`: `filter`, `fold`, `any`, `all`, `find`, `sum`, `sort_by` (merge sort) and `map` /
  `and_then` / `map_err` on `Option` / `Result` become generated loops that call the closure directly.
- Text: `chars`, `split` and `join` are written in Zontan in `runtime.zt` (`chars_list`, `split_text`,
  `join_texts`); `split` with an empty separator aborts like the interpreter.
- `Str` comparison (`<`, `==`, ...) is a hand-written assembly routine (`emit_str_cmp` in `compiler/rt.zt`): it
  compares eight bytes at a time and touches only scratch registers, so a comparison in a loop does not spill and
  its result feeds the branch as flags.

word_freq at 5M words, step by step (best of 3; Rust 0.206s in that session):

| change | native | native/rust |
|---|---|---|
| first native build (`str_cmp` in Zontan, one search per map call) | 1.88s | 9.1x |
| `Str` comparison in assembly | 1.38s | 6.7x |
| one shared `Find` per (map, key) | 0.96s | 4.7x |

Reading:
- word_freq 4.9x at 5M words, 7.3x at 1M. Before the last two changes, generating the words took 0.16s, `join`
  0.09s, `split` 0.06s and the counting loop 1.6s; the counting loop is still most of the time.
- Each `insert` of a new key shifts the tail of both lists (O(n) per insert; 20000 distinct keys here), each `get`
  allocates an `Option` that `unwrap_or` frees right away, each insert rebuilds the `(keys, values)` pair, and the
  map and key passed to the helpers get a `dup` / `drop` each. Rust uses a hash map.
- Peak memory is 443 MB at 5M words: the list of words, the joined text and the list from `split` are all alive at
  once (the source keeps `words` and `text` until the end of `main`).

## Native step 12, 2026-11-16 (scalar replacement of aggregates)
Same machine and VM. `python3 bench/perf/run.py word_freq nbody binary_trees fannkuch spectral_norm --skip python,zontan`
with the large sizes.
| program | size | rust | native | native/rust | native peak |
|---|---|---|---|---|---|
| word_freq | 5000000 | 0.204s | 0.960s | 4.7x | 443 MB |
| nbody | 10000000 | 0.206s | 0.360s | 1.7x | 1 MB |
| binary_trees | 18 | 2.333s | 0.820s | 0.4x | 48 MB |
| fannkuch | 11 | 1.707s | 1.840s | 1.1x | 1 MB |
| spectral_norm | 3000 | 0.216s | 0.220s | 1.0x | 1 MB |

What changed:
- `compiler/scalarize.zt`, run after inlining: a tuple, a struct, or an enum whose payloads are all scalars is kept as
  separate values (a tag plus one value per field) when it is never stored in another value or passed where a boxed
  value is needed. Block parameters, function parameters and function results are split too; a parameter or result is
  split only when every call site and every return agrees, so one call site that needs the boxed form keeps it boxed.
  `field`, `variant_field`, `tag`, `set_field`, `unwrap_or` and `is_some` / `is_none` / `is_ok` / `is_err` read the
  parts directly. A map's `(keys, values)` pair now travels as two lists, and `Option[Int]` from `map_get` as two
  registers. Fixture `tests/native/scalarize.zt`; 7/7 mutations caught.

Reading:
- No row moves. word_freq's `get` no longer allocates an `Option` and `insert` no longer allocates a pair, but that
  was not where its time goes: the counting loop is dominated by binary search over `Str` keys and the O(n) tail shift
  of each new-key insert.
- On a loop that calls a non-inlined function returning `Option[Int]` and one returning a two-field struct
  (20M iterations), the pass takes 0.12s to 0.07s.

## Native step 13, 2026-11-16 (hash maps)
Same machine and VM. `python3 bench/perf/run.py word_freq nbody binary_trees fannkuch spectral_norm --skip python,zontan`
with the large sizes.
| program | size | rust | step 12 native | step 12 native/rust | step 13 native | step 13 native/rust | native peak |
|---|---|---|---|---|---|---|---|
| word_freq | 5000000 | 0.207s | 0.960s | 4.7x | 0.410s | 2.0x | 444 MB |
| word_freq | 1000000 | 0.045s | 0.310s (step 11) | 7.3x (step 11) | 0.090s | 2.0x | 82 MB |
| nbody | 10000000 | 0.208s | 0.360s | 1.7x | 0.360s | 1.7x | 1 MB |
| binary_trees | 18 | 2.340s | 0.820s | 0.4x | 0.840s | 0.4x | 48 MB |
| fannkuch | 11 | 1.710s | 1.840s | 1.1x | 1.860s | 1.1x | 1 MB |
| spectral_norm | 3000 | 0.217s | 0.220s | 1.0x | 0.220s | 1.0x | 1 MB |

What changed:
- `compiler/maps.zt`: a native `Map[K, V]` is now `(List[K], List[V], List[Int])`: keys and values dense in insertion
  order plus an open-addressing table (linear probing, power-of-two capacity, entry = dense index + 1, 0 = empty,
  load at most 1/2, first capacity 8). `empty_map()` allocates no table. Lookup hashes the key with the `hash` builtin
  (`str_hash` for `Str`, a multiply-fold for `Int`) and probes; a new key is pushed onto both lists and claims the
  probed slot, or the table is rebuilt at twice the capacity. `remove` moves the last entry into the hole and rebuilds
  the table (O(n), as before).
- `keys`, `values`, `entries` (and so `for` over a map, `==` and display) sort the keys with the native `sort` and
  look each one up, so iteration stays ordered by key as SPEC requires and maps built in different orders compare
  equal. `build` runs `lower_closure_builtins` again after `lower_maps` to lower those `sort` calls.
- Fixture `tests/native/maps_hashed.zt` (5000 scrambled `Int` keys, keys spaced 1, 8, 1024, 2^16, 2^32 and -3 apart,
  2000 `Str` keys, removes down to empty, equality and display across insertion orders); 11/11 mutations caught
  (rebuild home slot, probe wrap, grow capacity, never growing, remove without rebuild, remove without moving the key,
  entry off by one, table entry value, unsorted views, empty-table check, missing second closure pass).

Reading:
- word_freq's counting loop (5M `get` + `insert` over 20000 distinct words) went from about 0.56s to about 0.09s
  (about 18 ns per word, from 112 ns). 20000 distinct-key inserts alone went from 0.16s to under 10 ms.
- What is left in word_freq is mostly outside the map: generating the words (0.16s) and `join` + `split` (about
  0.15s). Peak memory is unchanged; the table adds at most 2 words per key.

## Native step 14, 2026-11-16 (text fast paths, constant division)
Same machine and VM. `python3 bench/perf/run.py word_freq nbody binary_trees fannkuch spectral_norm --skip python,zontan`
with the large sizes.
| program | size | rust | step 13 native | step 13 native/rust | step 14 native | step 14 native/rust | native peak |
|---|---|---|---|---|---|---|---|
| word_freq | 5000000 | 0.198s | 0.410s | 2.0x | 0.260s | 1.3x | 288 MB (from 444) |
| word_freq | 1000000 | 0.043s | 0.090s | 2.0x | 0.060s | 1.4x | 51 MB (from 82) |
| nbody | 10000000 | 0.201s | 0.360s | 1.7x | 0.350s | 1.7x | 1 MB |
| binary_trees | 18 | 2.236s | 0.840s | 0.4x | 0.820s | 0.4x | 48 MB |
| fannkuch | 11 | 1.657s | 1.860s | 1.1x | 1.800s | 1.1x | 1 MB |
| spectral_norm | 3000 | 0.209s | 0.220s | 1.0x | 0.220s | 1.1x | 1 MB |

What changed:
- `join` writes straight into one `Str`: two runtime-only intrinsics in `lib/native.zt`, `new_str(n)` (an
  uninitialised `Str` of `n` bytes) and `put_str(dst, at, text)` (copies `text` in at byte `at`, returns the end).
  Before, `join_texts` filled a `List[Int]` of one word per byte (176 MB for the 5M-word text) and copied it again.
  `put_str` writes memory, so CSE and slot forwarding treat it like `poke`.
- `split` with a one-byte separator scans with `byte_at` instead of calling `matches_at` per byte.
- `Str` `==` / `!=` call a new `str_eq` routine: lengths first, then whole words, then the last partial word XORed
  and shifted so bytes past the length are ignored (reading that word stays inside the allocation: heap size classes
  are powers of two of at least 16 + len, static strings sit in the 16-byte-rounded data segment). `str_hash` reads
  its tail the same way, one masked word instead of a byte loop. Ordering comparisons still use `str_cmp`.
- `concat` in place (unique left side with room) is a leaf: no frame, inline byte copy.
- Integer `/` and `%` by any constant >= 2 use a signed magic multiply (`smulh`, optional add-back, shift, sign
  fix; the sign fix is skipped when the dividend's range is non-negative), `%` by a power of two uses the shift
  quotient, remainder via `msub`. Before, only `/` by powers of two avoided `sdiv`. `signed_magic` has a unit test
  against Rust's truncating division over edge and random dividends.
- Fixture `tests/native/text_tails.zt` (strings grown in place over freed slots so bytes past the length are garbage,
  `==`/`!=` and map keys at lengths 1..17, join/split); `tests/native/const_div.zt` extended with divisors 26,
  20000, 1000003, 2^31, 2^63-1, remainders and a non-negative loop. 17/19 mutations caught; the two survivors drop
  `put_str` from the CSE / slot-forwarding clobber lists, which no current runtime code can observe (`join_texts`
  reads nothing CSE-able across a `put_str`).
- `ZT_DUMP=1 zontan build` prints the lowered user IR and each function's code offset to stderr (perf symbol map).

Reading:
- word_freq stages at 5M: generating words 0.16s -> 0.11s, `join` 0.09s -> 0.03s (and no 176 MB byte list),
  `split` about 0.03s -> under 0.01s, counting about 0.11s (unchanged; most of it is `str_eq` waiting on the key's
  cache line and `copy_bytes` / `alloc` for the split slices).

## Native step 15, 2026-11-16 (block layout, loop-weighted spills, split loops, inline map updates)
Same machine and VM. `python3 bench/perf/run.py word_freq nbody binary_trees fannkuch spectral_norm --skip python,zontan`
with the large sizes.
| program | size | rust | step 14 native | step 14 native/rust | step 15 native | step 15 native/rust | native peak |
|---|---|---|---|---|---|---|---|
| word_freq | 5000000 | 0.211s | 0.260s | 1.3x | 0.210s | 1.0x | 256 MB (from 288) |
| word_freq | 1000000 | 0.045s | 0.060s | 1.4x | 0.050s | 1.1x | 47 MB (from 51) |
| nbody | 10000000 | 0.214s | 0.350s | 1.7x | 0.350s | 1.6x | 1 MB |
| binary_trees | 18 | 2.376s | 0.820s | 0.4x | 0.820s | 0.3x | 48 MB |
| fannkuch | 11 | 1.743s | 1.800s | 1.1x | 1.940s | 1.1x | 1 MB |
| spectral_norm | 3000 | 0.223s | 0.220s | 1.1x | 0.230s | 1.0x | 1 MB |

What changed:
- `compiler/layout.zt` orders every function's blocks as a reverse postorder that visits a branch's `otherwise` edge
  first, so a loop body sits right after its header and the code after the loop follows the body; blocks ending in
  `abort` / `unreachable` go last. It runs last, after RC insertion, on user and runtime code. Before, the inliner
  and `lower_maps` appended blocks at the end of the function, so the linear-scan spans of a loop's values stretched
  over unrelated code (word_freq's counting loop kept its counter, the map columns and the word on the stack).
- `compiler/regalloc.zt` spill choice: each value gets a weight, the sum over its definitions and uses of
  8^loop depth (depth from back edges, which are exactly the edges to an earlier block after the layout pass). When no
  register is free, the active value with the smallest weight is spilled (ties: the one that ends last, the old rule).
- Fixed a latent codegen bug the new allocation exposed: a branch whose two edges both need moves emitted the `then`
  moves, then fell through into the `otherwise` moves when the `then` target was the next block. Now the edge into the
  next block is emitted last and the first one always jumps. Fixture `tests/native/branch_moves.zt`.
- `compiler/split_loops.zt` (first pass of the native pipeline): `for piece in text.split(sep)` with a one-byte constant
  separator, whose list is only counted and indexed by the loop, becomes a byte cursor: the loop runs while
  `start <= byte_len(text)`, each piece is `byte_slice(text, start, find_byte(text, sep, start))` and the next start is
  that end + 1. `find_byte` is a new builtin with an inline scan. No list of pieces is built, and each piece is freed
  before the next is allocated. `break` / `continue` / nested loops fuse too; other separators and lists used
  elsewhere keep `split`. Fixture `tests/native/split_loops.zt`.
- Map `insert` and `m[k] = v` test the found slot inline: a present key replaces `values[slot]` in the caller, only a
  new key calls `map_insert` (word_freq's counting loop no longer makes a call per word).
- 11/14 mutations caught; survivors are equivalent: `insert` sending slot 0 to the `map_insert` call (which handles
  present keys itself) and the branch fix always jumping first (one extra jump).

Reading:
- word_freq stages at 5M (Rust in brackets): generating 0.096s (0.10), `join` 0.026s (0.02), split + counting 0.09s
  (0.08). The counting loop is now bound by the dependent loads table -> keys list -> key text (`str_eq` is ~23% of
  samples, almost all waiting on the key); storing key and value next to the table entry would remove one hop.
- nbody (1.6x) is next: the largest remaining gap.

## Native step 16, 2026-11-16 (lifetime holes, natural loop depths, body-first layout)
Same machine and VM, same command as step 15 with the large sizes.
| program | size | rust | step 15 native | step 15 native/rust | step 16 native | step 16 native/rust | native peak |
|---|---|---|---|---|---|---|---|
| word_freq | 5000000 | 0.205s | 0.210s | 1.0x | 0.210s | 1.0x | 256 MB |
| nbody | 10000000 | 0.209s | 0.350s | 1.6x | 0.360s | 1.7x | 1 MB |
| binary_trees | 18 | 2.341s | 0.820s | 0.3x | 0.800s | 0.3x | 48 MB |
| fannkuch | 11 | 1.718s | 1.880s | 1.1x | 1.760s | 1.0x | 1 MB |
| spectral_norm | 3000 | 0.217s | 0.230s | 1.0x | 0.220s | 1.0x | 1 MB |

The step 15 fannkuch column is re-timed in this session (best of 3 with `mintime`: 1.87-1.88s; the 1.94s in the step
15 table was a slow run). nbody moves by 2-3% between layouts, within the branch-placement noise of its inner loop.

What changed:
- `compiler/regalloc.zt` spans are lists of per-block ranges (lifetime holes) instead of one `[first, last]`
  interval. A register is free for a value when no value assigned to it overlaps any of its ranges; a hinted reuse
  (updated base, operand of an instruction that writes its result last) may share the single point where the operand
  dies. Eviction picks the register whose overlapping holders have the lowest maximum keep priority and spills all of
  them. Call crossing is tested per range.
- Loop depths for spill weights come from natural loops (header plus every block that reaches a latch backwards
  without passing the header) instead of the layout range `header..=latch`, which counted the code after a loop as
  part of it.
- `compiler/layout.zt` now really visits a branch's `otherwise` edge first (the step 15 code reversed the edge list and
  so visited `then` first): a loop body follows its header and the exit code follows the body. Without holes this
  layout cost spectral_norm 1.8x (the accumulator param, still live in the exit block after the body, could not share
  a register with the `fadd` result, adding an `fmov` to the loop-carried chain); with holes both layouts time the same.
- fannkuch: the inlined `count_flips` loop kept `k`, the copied list and `flips` in stack slots because their single
  interval spanned the permutation-rotation code laid out in between; they are now in registers.
- Fixture `tests/native/lifetime_holes.zt` (70 pass). Mutations (`2026-11-16-zontan-mutate16.py`):
  4/7 caught. Survivors: one range per value (equivalent: the old, conservative spans) and two multi-holder paths no
  fixture reaches (a dying operand's register also held by another value in a hole; evicting only the first of several
  holders).

Reading (nbody):
- The 1.7x is whole-program specialisation, not code quality: Rust with `#[inline(never)]` on `advance` runs
  0.455s, slower than zontan (0.36s). Inlined into `main`, rustc knows the 5 bodies, unrolls both loops fully and
  pairs the body updates in `.2d` SIMD (`fsqrt.2d`, `fdiv.2d`). Hand experiments on the zontan side: keeping
  `bodies[i].v*` in locals across the `j` loop gains 2% (the loop is not bound by the store-to-load chain); a flat
  `List[Float]` layout is 40% slower (index arithmetic and bounds checks). Closing it needs constant-length list
  tracking plus full unrolling of constant-trip loops plus per-element scalarisation.

## Native step 17, 2026-11-16 (calling convention: register arguments, paired saves, return-address traces)
Same machine and VM, same command as step 15 with the large sizes.
| program | size | rust | step 16 native | step 16 native/rust | step 17 native | step 17 native/rust | native peak |
|---|---|---|---|---|---|---|---|
| word_freq | 5000000 | 0.213s | 0.210s | 1.0x | 0.210s | 1.0x | 256 MB |
| nbody | 10000000 | 0.215s | 0.360s | 1.7x | 0.350s | 1.6x | 1 MB |
| binary_trees | 18 | 2.404s | 0.800s | 0.3x | 0.650s | 0.3x | 48 MB |
| fannkuch | 11 | 1.765s | 1.760s | 1.0x | 1.790s | 1.0x | 1 MB |
| spectral_norm | 3000 | 0.224s | 0.220s | 1.0x | 0.220s | 1.0x | 1 MB |

The step 16 columns are copied from that section; Rust is re-timed. Call-overhead probe: `fib(38)`
(`~/zt-native/fib/fib.zt`), A/B in one container with `~/zt-native/tools/ab.sh`, best of 3:
| change | fib(38) | binary_trees 18 |
|---|---|---|
| before step 17 (all args and results in stack words) | 0.195s | 0.78s |
| register arguments | 0.151s | 0.68s |
| + paired callee-saved saves | 0.134s | 0.66s |
| + return-address traces | 0.132s | 0.645s |

`rustc -O` runs fib(38) in 0.08s because LLVM turns one of the two recursive calls into a loop. The other benchmarks
spend little time in calls and stay within noise.

What changed:
- `compiler/codegen.zt` `passing_register`: the first 8 arguments and results go in x0..x7 (d0..d7 for Float); the
  rest keep their stack words at the same offsets. Homes never use x0..x7 / d0..d7 (X pool x19..x26, D pools d8..d31),
  so argument moves need no parallel-move ordering. Closure thunks keep the stack layout towards `CallClosure` and the
  `list_map` routine and convert to registers for the target function.
- Callee-saved registers are saved and restored as `stp`/`ldp` pairs (X with X, D with D, offsets up to 504; beyond
  that, single `str`/`ldr`). New encodings `stp_d`/`ldp_d` are checked against clang in `encodings_match_clang`.
- Abort traces no longer use a shadow stack. Every tracked call (user calls to non-transparent functions,
  `CallClosure`, `bl list_map`) records its return address in a table (code index -> site id) emitted as data. On abort,
  `rt.zt` walks the frame-pointer chain from the aborting frame (`_start` sets FP to 0), looks each saved LR up and
  keeps the tracked ones, innermost first; an inlined caller, passed in x2, goes first. `render_abort` prints in that
  order. Each tracked call drops `mov x9, #site; str x9, [x27, x28, lsl 3]`, and x27 is free now (adding it to the
  register pool measured as noise, so it stays out). The x28 depth counter and `cmp x28, x18` stay, so
  "stack overflow: more than 10000 nested calls" fires at exactly the same depth as in the interpreter.
- Closure thunks check depth before building their frame, and `list_map` checks depth before calling the closure and
  pops its own frame before aborting, so its tracked return address does not repeat the abort site.
- Fixtures `abort_in_map.zt`, `depth_closure.zt`, `depth_map.zt` (found the `list_map` duplicate), `float_saves.zt`
  (74 pass). Mutations (`2026-11-16-zontan-mutate17.py`): 14/15 caught. The survivor drops
  `mov x29, #0` in `_start`, which makes no difference because Linux starts processes with x29 = 0.

## Native step 18, 2026-11-16 (constant list lengths, full unrolling, element forwarding)
Same machine and VM, same command as step 15 with the large sizes.
| program | size | rust | step 17 native | step 17 native/rust | step 18 native | step 18 native/rust | native peak |
|---|---|---|---|---|---|---|---|
| word_freq | 5000000 | 0.210s | 0.210s | 1.0x | 0.210s | 1.0x | 256 MB |
| nbody | 10000000 | 0.213s | 0.350s | 1.6x | 0.320s | 1.5x | 1 MB |
| binary_trees | 18 | 2.406s | 0.650s | 0.3x | 0.650s | 0.3x | 48 MB |
| fannkuch | 11 | 1.755s | 1.790s | 1.0x | 1.790s | 1.0x | 1 MB |
| spectral_norm | 3000 | 0.222s | 0.220s | 1.0x | 0.220s | 1.0x | 1 MB |

The step 17 columns are copied from that section; Rust is re-timed. A/B in one container
(`~/zt-native/tools/ab.sh`, best of 2): nbody 0.347 -> 0.315s (the hand-scalarised version of the same program runs
0.311s); fannkuch 1.73/1.74, spectral_norm 0.215/0.216, word_freq 0.209/0.212, binary_trees 0.642/0.640, fib(38)
0.133/0.133, all within noise.

What changed (pipeline in `compiler/codegen.zt`: `inline_small_leaves; propagate_list_lengths;
unroll_constant_loops; merge_straight_jumps; forward_list_elements; scalarize_aggregates; ...`):
- `compiler/lengths.zt` tracks list lengths across the program: a lattice Unset / Known(n) / Varying per list value,
  fed by list literals, `set_index` (keeps the length), `push` (n + 1, overflow -> Varying), call results and block
  parameters, with per-function parameter and result summaries iterated to a fixpoint. Closure targets and `main`
  are opaque entries (their parameters start Varying). `len(xs)` with a Known length becomes a constant.
- `compiler/unroll.zt` fully unrolls natural loops with one entry edge and one latch whose header branches on
  `cmp iv, bound` with a constant bound and start, and whose latch steps `iv +/- const`. The trip count comes from a
  checked simulation (at most 16 trips, 600 added instructions, 3000 per function). Copies 1..t of the body are
  chained, copy t keeps only the header, and every header branch becomes a jump; uses after the loop are renamed to
  the last copy. `merge_func` (split out of `merge_straight_jumps` in `compiler/merge.zt`) runs after each loop, then
  integer constants are folded and the block merged again.
- `compiler/elements.zt` forwards list elements inside one block. A chain is a list root plus the `set_index` versions
  built on it, for lists of scalars or of structs whose fields are all scalars; a chain is dropped when a superseded
  version is used later in the block or a non-root version is used in another block. Constant-index reads of struct
  elements become virtual structs (sources per field) when every use is a `field`, a `set_field` building another
  virtual, or a constant `set_index` into a chain. The first touch of an element still emits `index` so its bounds
  check stays where it was; field loads are cached. At an unsupported use of the chain, and at block end when the
  latest version escapes, live virtuals are settled first and each dirty element is written back as
  `index; set_field...; set_index`. A non-virtual read of a written element becomes `make`.
- `compiler/regalloc.zt`: eviction priority is weighted by use density (from the previous session; neutral on the
  other benchmarks).
- nbody's `advance` is now one block: the 5x5 pair loop is unrolled, and the bodies' fields live in registers with
  5 element write-backs of 6 fields each (the hand-scalarised version does 30 take/put pairs).
- Fixtures `const_lengths.zt`, `unroll.zt`, `element_forwarding.zt`, `abort_unrolled_index.zt`,
  `abort_unroll_overflow.zt` (79 pass). Mutations (`2026-11-16-zontan-mutate18.py`): 20/21
  caught. Five survived the first run because their fixture functions were small leaves inlined into `main`, where
  the paths differ; the fixtures now call a recursive helper so they stay out of line. The survivor drops the
  overflow check from the trip simulation. It is equivalent: an overflowing `<` loop runs past 16 trips and is
  rejected anyway, and in any loop it does unroll, the overflowing add stays a checked runtime add, because constant
  folding also uses checked arithmetic.

Known limits:
- Lengths run before branch folding, so a join such as `either(true)` (two literals of different lengths on the
  two sides of a constant branch) stays Varying.
- A loop with a `return` inside lowers to a shared exit block, so it leaves early from a non-header block and is not
  unrolled.

Reading (nbody): the remaining 1.5x against Rust's 0.21s is SIMD. rustc pairs body updates in `.2d` instructions;
zontan's scalar sequence is already close to the hand-scalarised program. Pairing `.2d` float ops (SLP) is the next
candidate for this benchmark.

## Native step 19, 2026-11-16 (SLP: paired float operations)
Same machine and VM, same command as step 15 with the large sizes.
| program | size | rust | step 18 native | step 18 native/rust | step 19 native | step 19 native/rust | native peak |
|---|---|---|---|---|---|---|---|
| word_freq | 5000000 | 0.214s | 0.210s | 1.0x | 0.210s | 1.0x | 256 MB |
| nbody | 10000000 | 0.219s | 0.320s | 1.5x | 0.270s | 1.2x | 1 MB |
| binary_trees | 18 | 2.389s | 0.650s | 0.3x | 0.660s | 0.3x | 48 MB |
| fannkuch | 11 | 1.772s | 1.790s | 1.0x | 1.820s | 1.0x | 1 MB |
| spectral_norm | 3000 | 0.224s | 0.220s | 1.0x | 0.220s | 1.0x | 1 MB |

The step 18 columns are copied from that section; Rust is re-timed. A/B in one container
(`~/zt-native/tools/ab.sh`, best of 3, two rounds): nbody 0.311/0.314 -> 0.2595/0.2595s; fannkuch 1.735/1.756 ->
1.730/1.757, spectral_norm 0.217/0.217 -> 0.216/0.218, word_freq 0.212/0.213 -> 0.211/0.215, binary_trees
0.645/0.647 -> 0.645/0.652, fib(38) 0.131/0.133 -> 0.132/0.135, all within noise. nbody output is bit-identical.

Strategy check before building it (C, `-ffp-contract=off`): gcc with scalars in registers 0.29s, hand-written x/y
NEON pairs 0.247s; clang's own SLP vectoriser chose the same x/y pairing (`fsub.2d`/`fmul.2d`/`faddp`) and paired
neither `sqrt` nor the division.

What changed:
- `compiler/types.zt`: new `Float2`, a pair of floats in one q register. Nothing else in the front end changes;
  the type only appears after the pass below.
- `compiler/ir.zt`: ops `Pack([a, b])` (`zip1`, or `dup` when both lanes are the same value), `Lane { value, lane }`
  and `PairSum` (`faddp`). Existing ops typed Float2 are the paired forms: `Arith` (rhs may be a Float for `*`, a
  by-element `fmul`), `sqrt`, `Field base.k` (fields k and k+1 in one q load) and `SetField base.k = pair` (fields k
  and k+1 in one q store). The IR interpreter does not run the new ops; the pass is native only.
- `compiler/slp.zt` `pair_float_operations` runs right after RC insertion, block by block. Seeds are two consecutive
  `set_field r.k = a; set_field r'.(k+1) = b` (r' used once) and Float additions (horizontal sums). From a seed's
  two lanes a tree is built bottom-up: same-op `+ - * /` (operands of `+`/`*` reoriented towards existing or
  same-shape pairs), `sqrt`, two adjacent field loads of one base with only reads in between, else a gather. Lanes
  must be Floats defined in the block, independent of each other, not already owned by another pair and not a summed
  result. A seed is kept only if the gain (fused nodes + store pairs - emitted gathers - lane extractions, where a
  splat feeding `*` is free) strictly rises and the rewritten block still schedules: a Kahn order keyed by original
  position, with non-movable instructions chained in their old order and a pair load at its first field's position.
  A cycle (a pinned use of a lane that comes before a pinned input of the other lane) rejects the seed.
- `compiler/`: Float2 values get only v16..v31 and are spilled when they cross a call (prologues save only the low
  64 bits of v8..v15). Each Float2 value id is followed by two padding ids, so its stack slot rounds up to 16 bytes.
  New encodings `fadd/fsub/fmul/fdiv/fsqrt .2d`, by-element `fmul`, `faddp`, `zip1`, `dup`, `mov .16b`,
  `ldr/str/ldur/stur q`, checked against clang in `encodings_match_clang`.
- nbody's `advance`: 10 `faddp`, `set_field` 30 -> 20, `field` 35 -> 25, no gathers or lane extractions.
- Fixture `tests/native/float_pairs.zt` (80 pass): pair stores at even and odd field offsets, splat by-element and
  splat division, a gather, a sqrt pair, lane extraction, a pair live across a call, rejected trees (mixed ops, a
  scheduling cycle with output order, a crossed subtraction, non-adjacent stores), horizontal sums. Mutations
  (`2026-11-16-zontan-mutate19.py`): 12/18 caught. Four survived the first run (dropping the
  schedule check, dropping the pinned chain, treating `-` as commutative, pairing non-adjacent stores); the
  `ordered`, `flipped` and `skip_field` cases were added for them. Survivors: three cost-model mutations (no
  extraction cost, accepting equal gain, letting a summed result be a lane: its tree always pays two gathers), the
  independence check (a dependent pair forms a cycle that the schedule rejects), the reads-only check between paired
  loads (element forwarding sinks writes to block end, and an in-place write needs the base dead), and an unrounded
  pair slot (arm64 allows unaligned q accesses).

Known limits:
- Block-local only, and pairs never stay in registers across blocks or calls.
- Seeds are only adjacent field stores and horizontal sums; no `Make` seeds, no list-element seeds.
- No pairing across interactions the way rustc does (it keeps all 5 bodies in registers inside `main` and pairs
  `sqrt`/division across body pairs).

Reading (nbody): 0.27s against Rust's 0.21s. The remaining gap is the whole-state-in-registers specialisation
described in step 16 plus the unpaired `sqrt`/division per interaction. Next candidates: count the spills left in
`advance`, fannkuch's per-flip allocation and copy, word_freq counting.

## Native step 20, 2026-11-16 (advance overhead: known-length bounds, constant offsets, wider float pool)
Same machine and VM, same command as step 15 with the large sizes.
| program | size | rust | step 19 native | step 19 native/rust | step 20 native | step 20 native/rust | native peak |
|---|---|---|---|---|---|---|---|
| word_freq | 5000000 | 0.200s | 0.210s | 1.0x | 0.200s | 1.0x | 256 MB |
| nbody | 10000000 | 0.200s | 0.270s | 1.2x | 0.230s | 1.1x | 1 MB |
| binary_trees | 18 | 2.256s | 0.660s | 0.3x | 0.630s | 0.3x | 48 MB |
| fannkuch | 11 | 1.666s | 1.820s | 1.0x | 1.710s | 1.0x | 1 MB |
| spectral_norm | 3000 | 0.211s | 0.220s | 1.0x | 0.220s | 1.0x | 1 MB |

The step 19 columns are copied from that section; Rust is re-timed (this run of the VM was ~5% faster across the
board, so compare the A/B below). A/B in one container (`~/zt-native/tools/ab.sh`, best of 3, two rounds):
nbody 0.258/0.260 -> 0.239/0.234s; fannkuch 1.711/1.729 -> 1.709/1.723, spectral_norm 0.215/0.217 -> 0.216/0.218,
word_freq 0.211/0.214 -> 0.210/0.211, binary_trees 0.646/0.651 -> 0.634/0.642, fib(38) 0.132/0.133 ->
0.130/0.131, all within noise except nbody. nbody output is bit-identical.

Per change, nbody best of 5: 0.254 -> float pairs in v8..v15 0.256 -> known-length bounds 0.249 -> in-place put
root ~same -> constant offsets + dead pure instructions 0.236 -> v3..v7 in the float pool 0.230s. `advance`:
502 -> 391 instructions, stack accesses 66 -> 17 (14 of them are the prologue and epilogue).

What changed:
- `compiler/regalloc.zt`: Float2 values may also take v8..v15 (AAPCS64 only requires the low halves of d8..d15
  to be kept; the prologue already saves them with `stp d`, and a Float2 still never crosses a call). The argument
  registers v3..v7 join the Float/Float2 pool (after v16..v31, before v8..v15) for values whose span touches no
  call point, `Return` terminator or the entry point, because argument, result and parameter moves are sequential
  (`Boundaries { calls, moves }`, `touches`). Codegen scratch is v0..v2 and `rt.zt` uses no FP registers.
- `compiler/lengths.zt`: the fixpoint is split into `solve`, and `known_list_lengths(program)` returns the Known
  lengths per user function. `proven_in_bounds` proves a constant index c on a list of known length L when
  0 <= c < L. Runtime functions get empty maps (their roots are external entries).
- `set_index`: a take/put whose value is a chain of in-place `set_field`s on the taken item follows the
  chain to its root (`in_place_root`), so the put of the same pointer emits no store; the clone-stub lookup uses the
  root.
- Constant list indices: `Index`, `SetIndex` and `Take` with a constant index in 0..4096 address
  `[list, #16+8c]` directly (`item_offset`), including the release of a heap element in `set_index`. The bounds
  check helpers return only the list register. A folded constant has use count 0 and gets no register
  (`allocate(.., needs_home)`); `use_x` materialises it with `mov` where a bounds check or a stub still needs it.
- `is_pure`: constants, `Compare`, `Not`, `Field`, `Tag`, `Pack`, `Lane`, `PairSum` and Float/Float2
  `Arith` with no uses are not emitted (Int `Arith` stays: it can trap on overflow). This removed nbody's dead
  `cmp/cset/str`.
- Fixtures `step20.zt` (constant indices on lists of unknown length, constant `set_index` on `List[Str]`, multi
  `set_field` on elements of a shared list and on a shared element, a high-pressure float leaf with a recursive
  permuted call), `float_pool.zt` (20 float parameters with a permuted recursive call, 6-float results returned
  from a block with 17+ live floats, in two orders) and `abort_const_index.zt` (83 pass). Mutations
  (`2026-11-16-zontan-mutate20.py`): 5/10 caught (proven bounds for any constant, item offset
  +8, `use_x` without the folded constant, Int `Arith` treated as pure, ignoring `touches_moves`; the last one
  survived the first run and `float_pool.zt` was added for it). Survivors: both `in_place_root` mutations (the
  fallback `store_item` stores the same pointer, so only the store is extra), `needs_home` always true (a folded
  constant then gets an unused register), dropping the entry point from the move points (parameters are scanned
  first, so register parameters always land in v16..v31, and stack parameters are loaded after the register moves)
  and starting the pool at v2 (v2 is only the scratch for a spilled second lane of a gathered `Pack`, which needs
  more than 30 live floats; two attempts did not get SLP to form such a gather).

Known limits:
- The entry-point and v2 rules are defensive: no fixture reaches them.
- Constant offsets stop at index 4095; the lengths analysis still runs before branch folding (step 18 limit).

Reading (nbody): 0.23s against Rust's 0.20s (A/B 0.234 vs 0.22 in the step 19 container). `advance` no longer
spills. The remaining gap is per-call field loads and stores plus 5 RC checks per call, because rustc keeps the
whole state in registers inside `main`. Next candidates: fannkuch's per-flip allocation and copy, word_freq
counting.

## Native step 21, 2026-11-16 (four new programs, then the worst gaps)

Twenty steps were tuned against the five programs above, so step 21 added four programs that exercise other paths
(table above) and measured them before changing anything for speed. Two of them did not build: the backend lacked
`is_alpha`/`is_digit`/`is_space` and `enumerate`. Adding them (codegen: one length test plus a byte range test or a
bit mask; `closures.zt`: an `enumerate` helper) is the "before" column. Writing tokenize also exposed a wrong-code
bug from step 10: `&&`/`||` threading jumped past a merge block whose other parameters were used further down
(`if kind == 2 || next(mut rng, 3) == 0` lost the `mut` write-back, so the loop reused a stale `Rng`).
`merge.zt` now threads only when no parameter of the tested block is used outside its own branch.

`python3 bench/perf/run.py interp tokenize sort_structs grid --skip python,zontan`, best of 3:

| program | size | rust | before | after | before/rust | after/rust | after peak |
|---|---|---|---|---|---|---|---|
| interp | 20000 | 0.573s | 0.400s | 0.400s | 0.7x | 0.7x | 1 MB |
| tokenize | 5000000 | 0.172s | 0.890s | 0.720s | 5.2x | 4.3x | 429 MB (was 905) |
| sort_structs | 1000000 | 0.227s | 0.920s | 0.650s | 4.1x | 2.9x | 161 MB |
| grid | 7000 | 0.196s | 0.400s | 0.400s | 2.0x | 2.0x | 438 MB |

A/B in one container (`~/zt-native/tools/ab.sh`, now with the new programs) of step 20 vs step 21, best of 3 x 2
rounds: nbody 0.233/0.232, fannkuch 1.70/1.71, spectral_norm 0.217/0.216, word_freq 0.210/0.204, binary_trees
0.640/0.642, fib 0.131/0.131, interp 0.400/0.400, grid 0.400/0.398: no regressions.

Changes:
- `chars()` returns static one-character strings for ASCII (a 128-entry table with a static RC, new `ascii_char`
  builtin used by `runtime.zt`): no allocation per character, half the peak memory on tokenize.
- `sort_by` is a runtime routine (`rt.zt` `list_sort_by`): copy the list once (one RC increment per element),
  bottom-up merge sort into one scratch buffer, moving pointers without RC traffic, comparator called like
  `list_map`. The IR merge sort it replaces called `take`/`drop`/`concat` at every level (20 copies and 40 RC
  updates per element at 1M). `inline.zt` treats `sort_by` like `map` (a builtin that calls back) so the caller
  keeps its frame in abort traces.
- `str_cmp` compares the tail as one masked word and finds the first differing byte with `rev`, instead of a byte
  loop (small gain, names are 2-5 bytes).
- Fixture `text_and_sorting.zt` (char classes on ASCII, empty, two-char and non-ASCII strings; a `mut` call on the
  right of `||` in a loop; stable two-key `sort_by` on structs with shared prefixes, empty and one-element lists;
  `enumerate` on lists of Str, structs and an empty list): 84 pass.

Tried and reverted:
- Branchless merge (`csel` on the comparator result): 0.66s -> 0.90s. With pointers to scattered structs the
  predicted branch lets the CPU start loading the next element during the comparator call; `csel` serialises it.
- Counting `for x in range(a, b)` without building the list (`len` -> `max(b - a, 0)`, `index` -> `a + k`): grid
  0.39s -> 0.43s, because `bounds.zt` derives element bounds from the range list and could not see through
  `max(len + 1 - 1, 0)`, so every bounds check in the DP loop came back. Needs the bounds analysis to learn the
  counted form first.

Reading:
- tokenize (4.3x): no single cause left. Ordered iteration of a 550k-key `Map` sorts the keys (str_cmp + sort
  ~13%, Rust's `HashMap` iteration is unordered), `list_push` as a call ~8%, dropping the 25M-entry chars list
  ~10%, `char_count` for `len` ~5%.
- sort_structs (2.9x): comparator calls through `blr` with owned arguments (two RC increments in the sort and two
  decrements in the lambda per comparison) and one more indirection than Rust (list of pointers to structs).
- grid (2.0x): `push` as a runtime call (20% of the profile), a `range` list per outer iteration, and copy-on-write
  of the rows of `zeros` (the same work as Rust's `vec![row; n]`).
- interp beats Rust because of the size-class free lists (as binary_trees).

## Native step 22, 2026-11-17 (inline `push`, counted `range` loops, constant-offset bounds)

Step 21's code changes were checked by mutation first (`2026-11-17-zontan-mutate21.py`, 13
mutants: char-class masks and ranges, `params_escape`, the ASCII table, merge stability, `dup_items`, RC increments
around the comparator, the `str_cmp` tail shift and `rev`, `enters_code` without `sort_by`): all 13 caught by the
existing fixtures.

`python3 bench/perf/run.py interp tokenize sort_structs grid --skip python,zontan`, best of 3:

| program | size | rust | step 21 | step 22 | step 21/rust | step 22/rust | peak |
|---|---|---|---|---|---|---|---|
| interp | 20000 | 0.580s | 0.400s | 0.410s | 0.7x | 0.7x | 1 MB |
| tokenize | 5000000 | 0.175s | 0.720s | 0.700s | 4.3x | 4.0x | 429 MB |
| sort_structs | 1000000 | 0.234s | 0.650s | 0.650s | 2.9x | 2.8x | 161 MB |
| grid | 7000 | 0.190s | 0.400s | 0.310s | 2.0x | 1.6x | 438 MB |

A/B in one container of step 21 vs step 22, best of 3 x 2 rounds: grid 0.412/0.308, tokenize 0.760/0.707,
word_freq 0.213/0.207; nbody, fannkuch, spectral_norm, fib, interp, sort_structs unchanged; binary_trees
0.651/0.667 (+2%; it uses neither `push` nor `range`, the binary is the same size and only the runtime moved, so
this reads as code placement). Per change: `push` alone gave grid -6%, tokenize -5%, word_freq -4%; counted loops
gave grid another -14%; the offset bounds rule another -5%.

Changes:
- `push` on a list is inline (`codegen.zt` `push`): load the RC word, unique (`lsl #8; cmp #0x100`) and
  `(len + 3) * 8 <= 1 << size_class` -> store the item, `len += 1`, result is the same list. Otherwise a
  `SlowPush` stub calls `rt.list_push` out of line and branches back. Only x9-x13 are used, inside what
  `calls_code` already allowed for `push`.
- `for x in range(a, b)` lowers without a list (`lower.zt` `range_bounds`): the loop counter starts at `a`, the
  header tests `x < b`, the element is the counter itself. The step 21 draft rewrote `len`/`index` of the range
  list after lowering (`max(b - a, 0)`, `a + k`); lowering directly keeps `x < b` as a branch fact, so `x + 1` needs
  no overflow check (`x < b <= i64::MAX`) and `x` is non-negative whenever `a` is. No list is allocated per outer
  iteration. Same semantics: `a` and `b` are evaluated once, in order; an empty range runs no iteration; a range
  bound by a user function named `range` is not a builtin and keeps the list path.
- Bounds checks see through constant offsets (`bounds.zt` `int_offsets`, `codegen.zt` `proven_in_bounds`):
  `xs[x + s]` is in bounds when it is non-negative and `x < len(xs) + e` with `e + s <= 0`. This removes the checks
  on `a[i - 1]`/`b[j - 1]` in grid's DP loops (`i < a.len() + 1`).
- Fixtures: `counted_ranges.zt` (shifted indexes, negative start, `continue`/`break`, nested ranges, empty range,
  a range ending at `i64::MAX`, a range still used as a list), `abort_offset_over.zt` (`range(1, len + 2)` with
  `xs[i - 1]`), `abort_offset_under.zt` (`range(0, len + 1)` with `xs[i - 1]`), `abort_offset_shift.zt`
  (`range(0, len)` with `xs[i + 1]`). The abort fixtures call a recursive helper on a `range` list so it is neither
  inlined nor of constant length (otherwise `len` folds to a constant and the new rule is never used). 88 pass.
- Mutation (`2026-11-17-zontan-mutate22.py`, 8 mutants): `push` without the unique test, with
  capacity off by one, without the length store; offset rule with slack 1, ignoring the limit's offset, ignoring
  the index's offset, without the non-negative test: all caught (the last four only after the abort fixtures used
  recursive helpers). Survivor: `Sub` offsets not negated, which only makes the rule more conservative (fewer
  checks removed); no output can show it.

Reading:
- grid (1.6x): the DP loops now index `a`/`b` without checks; `table[i][j]` still checks (rows of unknown length)
  and copies each row of `zeros` on first write (copy-on-write, as Rust's `vec![row; n]` clones).
- tokenize (4.0x) and sort_structs (2.8x): unchanged causes from step 21 (ordered key sort, chars list drop;
  owned closure arguments).

## Native step 23, 2026-11-17 (borrowed comparator args, runtime sorts, `Str.len`, selects)

Each candidate from step 22 was profiled first (`zt-perf`; the symbol map now also names thunks
and drop routines, which used to be charged to the last runtime function, e.g. `big_mul_small`).

`python3 bench/perf/run.py interp tokenize sort_structs grid word_freq --skip python,zontan`, best of 3:

| program | size | rust | step 22 | step 23 | step 22/rust | step 23/rust | peak |
|---|---|---|---|---|---|---|---|
| interp | 20000 | 0.550s | 0.410s | 0.400s | 0.7x | 0.7x | 1 MB |
| tokenize | 5000000 | 0.166s | 0.700s | 0.550s | 4.0x | 3.3x | 437 MB |
| sort_structs | 1000000 | 0.223s | 0.650s | 0.610s | 2.8x | 2.7x | 161 MB |
| grid | 7000 | 0.184s | 0.310s | 0.280s | 1.6x | 1.5x | 438 MB |

A/B in one container of step 22 vs step 23, best of 3 x 2 rounds: tokenize 0.708/0.569 and 0.699/0.569 (-20%),
sort_structs 0.658/0.610 and 0.662/0.614 (-7%), grid 0.305/0.287 and 0.309/0.288 (-6%); nbody, fannkuch,
spectral_norm, word_freq, binary_trees, fib and interp within +-1.6% (noise; word_freq showed -3% after the runtime
sort alone and +-2% after the select pass, which turns its `unwrap_or(0)` into a `csel`).

Changes:
- Borrowed comparator arguments (`rc.zt` `borrow_comparator_args`): a lambda whose closures are only ever the
  second argument of `sort_by` (never called directly, never passed on, never stored, one capture count) gets
  `borrowed_params` = its non-capture parameters. `insert_rc` does not count them as owned: a parameter that is
  only borrowed in the body gets no RC traffic at all; one that is consumed somewhere (passed to a call, pushed,
  returned, a jump argument) gets one `dup` at entry and is then an ordinary owned value. At the `sort_by` site
  codegen passes `x4 = 0` when the closure is such a lambda and `list_sort_by` skips the two increments per
  comparison. sort_structs -6% (0.643 -> 0.605s): the comparators no longer drop both `Person`s on every call.
- `sort` on `List[Int]`/`List[Str]` is a runtime routine. `emit_merge_sort` now emits three bottom-up merge sorts
  from one generator (`Closure` = `sort_by`, `Int`, `Str`); the IR `merge_sort` helper in
  `closures.zt` (`take`/`drop`/`push` at every level, the cost step 21 removed from `sort_by`) is deleted. Ordered
  `Map` iteration sorts its keys with it: tokenize -6%, word_freq -3%.
- `Str` sorts (key, pointer) pairs: the key is the first 8 bytes big-endian (`rev`, bytes past the length
  cleared, 0 for the empty string), compared unsigned; `str_cmp` runs only when the keys are equal. A shorter string
  whose bytes are a prefix of the other compares lower either way, so key order never disagrees with `str_cmp`. The
  merge loop reads keys from one contiguous array instead of chasing two string pointers per comparison: tokenize
  -10 to -13% (0.62 -> 0.555s, 550k identifier keys). The pair buffer costs 32 bytes per key while sorting.
- `Str.len` is an asm leaf `str_chars` (8 bytes per step: a continuation byte has bit 7 set and bit 6 clear,
  `x & (x ^ (x << 1)) & 0x80..80`, summed by one multiply with `0x0101..01`; the tail word is shifted left to drop
  bytes past the length) instead of the byte loop `char_count` in `runtime.zt`: tokenize -3 to -5%.
- If-conversion (`select.zt` `select_small_diamonds`, new `Select`): a `branch c` whose two sides reach the
  same block either directly or through a block with one predecessor, no parameters and only constants, compares
  and `not`, becomes `select c, a, b` per differing `Int`/`Bool` argument plus a jump. Codegen emits `csel`, using
  the flags of a compare that directly precedes the select and has no other use (`feeds_select`); `int_ranges`
  gives a select the hull of both ranges. grid -7% (0.304 -> 0.284s): `if a[i - 1] == b[j - 1] { 0 } else { 1 }`
  in edit_distance was a 25%-taken data-dependent branch.
- Fixtures: `sort_ownership.zt` (comparators that only borrow, that pass both arguments to a recursive function,
  that put them in a list, that capture a struct, a comparator also called directly; `sort` on 1001 generated ints
  and on strings with shared 8-byte prefixes, lengths 7/8/9, non-ASCII and empty; originals unchanged after
  sorting), `str_len.zt` (`len` of 0..18 repetitions of 1-, 2-, 3- and 4-byte characters and mixes crossing the
  word boundary), `selects.zt` (selects on `Int` and `Bool`, a compare used by a select and a branch, a guarded
  index and a guarded `i64::MAX + 1` that must not be speculated, a `Str` diamond that must stay a branch). 91 pass.
- Mutation (`2026-11-17-zontan-mutate23.py`, 21 mutants): no entry `dup` for a consumed
  borrowed parameter, consumption or terminator uses ignored, any closure use counted as a comparator use, direct
  calls not excluded, `sort_by` increments always/never skipped, signed Int order made unsigned, equal keys taken
  left or without the `str_cmp` tie break, no key mask, no `rev`, the `str_chars` `eor`/tail mask/tail, swapped
  `csel`, speculating `index` or `arith`, selecting heap values, fusing a compare that has another use: 20 caught
  (three only after `sort_ownership.zt` gained a comparator whose parameter flows through a jump, a named
  comparator also called directly, heap-allocated empty strings, and `selects.zt` a runtime guard). Survivor: the
  empty-string guard in `prefix_keys`; without it the key is the next block's header read big-endian, whose first
  byte is the small RC count, so it still orders before every printable string. The guard stays: the word past an
  empty string is not guaranteed to be mapped.

Tried and reverted:
- Word-at-a-time `copy_bytes`: tokenize +1 to +3%. Its pieces are 1-5 bytes, so the extra word loop only adds a
  compare.
- lcs_table: hoisting the three loads and writing the update as one `if` expression (0.28 -> 0.34s), or branch-free
  with `max(max(up, left), diag + eq)` (0.35s), both slower: the extra `let`s defeat the `take`/put-back of
  `table[i]`, so if-converting that diamond (which needs tail merging and speculated indexes) is not worth it.

Reading:
- sort_structs: what is left is the merge loop itself (a data-dependent branch per comparison) and loads of
  `Person`s scattered over 40 MB; Rust sorts the structs inline. Calling the comparator without its thunk would save
  about 2.5%.
- tokenize: Rust tokenizes into `&str` slices and counts in an unordered `HashMap`; zontan builds every token and
  iterates the map in key order. The 25M-entry `chars()` list (and its drop, 7%) is the next structural cost.
- grid: lcs_table pays a `take`/put-back of row `i` and a bounds check on `table[i][j]` per cell.

## Native step 24, 2026-11-17 (forwarding the last pushed element)

grid was split into its two halves and each was compared with the same half of `grid.rs` (host Rust): lcs_table
0.142s vs 0.079s, edit_distance 0.150s vs 0.102s. Profiles and hand-transformed variants located the cost before
any compiler change.

Change:
- `compiler/pushed.zt` `forward_pushed_elements`: in a loop whose header has an `Int` counter `j` and a
  `List[Int|Float|Bool]` `xs`, where the single back edge passes `j + 1` and `push(xs, v)` and the single entry edge
  passes a constant `j0` and a list literal of `n >= 1` items, `len(xs) == j + n - j0` holds at the header, so
  `xs[j + n - j0 - 1]` is the last element. Such reads become a new header parameter fed with the literal's last item
  on entry and `v` on the back edge. edit_distance's `current[j - 1] + 1` no longer waits for the previous
  iteration's store to reach the load: edit_distance alone 0.152 -> 0.109s (-28%; the hand-written version with an
  explicit `last` variable runs 0.104s), whole grid 0.278 -> 0.253s (-9%, best of 5 x 3 rounds).
- Fixtures: `pushed.zt` (edit distance with empty sides, a two-item seed read at `j + 1`, `j` and a guarded
  `j - 1`, of which only `j + 1` is the last element; a Fibonacci list read at `j - 1` and `j - 2`; a push on one
  path only; a counter stepping by 2; `Float` and `Bool` lists; a counter starting at 10 read at `j - 8`; a list
  that receives a push onto another list; a loop with two back edges), `abort_pushed_past_end.zt` (`xs[j]` one past
  the end must still abort) and `abort_pushed_step_two.zt` (a step-2 counter outruns the list). 94 pass.
- Mutation (`2026-11-17-zontan-mutate24.py`, 7 mutants: any offset, last offset off by one, `-`
  read as `+`, any counter step, the literal's first item, a push onto any list, the first of several back edges):
  7 caught. Four survived the first fixture version because a wrongly forwarded read either never matched or was
  overwritten before printing; the two abort fixtures and the last two `pushed.zt` loops catch them.
- `select.zt`: the non-short-circuit `fold` over blocks is a plain loop.

`python3 bench/perf/run.py interp tokenize sort_structs grid word_freq --skip python,zontan`, best of 3:

| program | size | rust | step 23 | step 24 | step 23/rust | step 24/rust | peak |
|---|---|---|---|---|---|---|---|
| interp | 20000 | 0.588s | 0.400s | 0.410s | 0.7x | 0.7x | 1 MB |
| tokenize | 5000000 | 0.175s | 0.550s | 0.570s | 3.3x | 3.3x | 437 MB |
| sort_structs | 1000000 | 0.243s | 0.610s | 0.620s | 2.7x | 2.6x | 161 MB |
| grid | 7000 | 0.192s | 0.280s | 0.260s | 1.5x | 1.4x | 438 MB |
| word_freq | 1000000 | 0.046s | 0.040s | 0.040s | 0.9x | 0.9x | 48 MB |

A/B of step 23 vs step 24 in one container (best of 3 x 2 rounds): grid 0.284/0.256 and 0.292/0.277; every other
program within +-1.5%.

Tried and reverted:
- Caller-saved `x1`..`x8` as homes for values whose live range neither crosses nor touches an instruction that may
  use them (calls, runtime calls, `drop`, string compares), with the slow-path stubs of `push`, `take` and
  `set_index` saving and restoring them, and runtime arguments placed by parallel moves. edit_distance's inner loop
  went from five reloads of spilled invariants per cell to one, but no program got faster (grid +-1%, tokenize and
  fannkuch +2%): the loop is bound by the `current[j - 1]` store-to-load chain, not by the reloads.

Measured, not yet done (hand-transformed `lcs_table`, 0.142s):
- Take row `i` out of the table once per outer iteration instead of a `take`/put-back per cell, and read row `i - 1`
  once: 0.122s. Also carry `table[i][j - 1]` in a variable: 0.115s. Also compute both arms and `select`: 0.108s.
  The compiler version needs the hoisted `table[i]` guarded against a zero-trip loop (its bounds check must not be
  speculated), a put-back on the loop exit with the exit's uses renamed, and a `take` that `insert_rc` accepts
  across blocks.

## Native step 25, 2026-11-17 (hoisting the written row out of a loop)

Turns the first of the hand-measured `lcs_table` variants from step 24 into a compiler pass.

Change:
- `compiler/rows.zt` `hoist_written_rows` (after `select_small_diamonds`, before `forward_pushed_elements`): a loop
  with one entry edge, one back edge and one exit (header -> E, E has no other predecessor and no params) whose header
  carries a `List[List[X]]` table `T`. Every `set_index` on `T` (or on values derived from it inside the loop) must
  use the same loop-invariant row `c`; reads `T[c]` become the row itself, reads `T[c + o]` (`o != 0`,
  `|o| <= 2^20`) become rows read once before the loop, and `len(T)` reads the entry table. The entry value of `T`
  must be dead after the loop entry. The loop is cloned unchanged as a fallback; two guard blocks check
  `c + min(o, 0) >= 0` and `c + max(o, 0) < len(T)` and jump to the clone otherwise, so a row that is never written
  (zero-trip loop, a write on a path never taken) still behaves exactly as before. The fast path takes row `c` out
  of the table once (`take`), carries it as a header parameter, and puts it back on the exit edge; header
  parameters used after the loop are passed to E as new params and renamed outside the loop.
- `rc.zt`: an `index` followed by an explicit `take` of its result gets no `dup`. `codegen.zt` `take`: when no
  `set_index` to the same slot follows in the block, the slot is cleared to null (the later put-back's normal path
  skips releasing a null old item).
- An IR verifier, `check_definitions`, run by `zontan build --rc-check` (so by every native fixture): each operand
  must be defined in a dominating block, or earlier in its own block. A pass that hoists a loop-variant value now
  fails the build instead of reading an uninitialised register.
- lcs_table alone 0.141 -> 0.123s (-13%, the hand variant ran 0.122s). A/B of step 24 vs step 25 in one container:
  grid 0.271/0.266 -> 0.237/0.244 (-10%); every other program within noise.
- Fixtures: `rows.zt` (LCS with empty sides; a row past the end that is never written; a never-taken read of
  `row + 1` on the last row; zero-trip loops; reads of the next row with `t.len()` inside the loop; the original
  table kept and printed; a 3-deep list; a negative row with zero trips; the entry table used after the loop; two
  rows written; a row index that varies (`t[j][0]`); `t.len()` with two table lengths; a source row equal to or
  different from the written row), `abort_rows_past_end.zt`, `abort_rows_other_row.zt`. Fixture functions recurse
  through `let inner = f(..., depth - 1)` because a tail `return f(...)` is turned into a loop and the function is
  then inlined into `main` with constant arguments, where nothing reaches the pass. 97 pass.
- Mutation (`2026-11-17-zontan-mutate25.py`, 12 mutants: either guard removed or zeroed, the
  dead-entry check, any row index, any linear base, a loop-variant row, the outside rename, the `len` rewrite, the
  null slot, a `dup` on the taken row): 12 caught. The loop-variant row was caught only by chance (garbage register
  out of range) until the definition check was added.

`python3 bench/perf/run.py interp tokenize sort_structs grid word_freq --skip python,zontan`, best of 3:

| program | size | rust | step 24 | step 25 | step 24/rust | step 25/rust | peak |
|---|---|---|---|---|---|---|---|
| interp | 20000 | 0.601s | 0.410s | 0.420s | 0.7x | 0.7x | 1 MB |
| tokenize | 5000000 | 0.183s | 0.570s | 0.580s | 3.3x | 3.2x | 437 MB |
| sort_structs | 1000000 | 0.241s | 0.620s | 0.620s | 2.6x | 2.6x | 161 MB |
| grid | 7000 | 0.198s | 0.260s | 0.240s | 1.4x | 1.2x | 438 MB |
| word_freq | 1000000 | 0.047s | 0.040s | 0.040s | 0.9x | 0.9x | 48 MB |

Measured, not yet done (hand variants of `lcs_table`): carrying `table[i][j - 1]` from the previous iteration's
store (0.115s) needs the first value `R0[j0 - 1]` read before the loop and guarded like the hoisted rows; computing
both arms and selecting (0.108s) then follows from `select_small_diamonds`.

## Native step 26, 2026-11-17 (carried elements, dominator CSE, scratch registers for short temporaries)

Change:
- `compiler/version.zt`: the loop versioning shared by `rows.zt` and the new pass (single-entry/single-latch loops,
  single exit, member uses of a list header parameter, loop cloning, renaming of exported header parameters on
  the exit, guard-block emission). `rows.zt` now uses it; its output is byte-identical to step 25.
- `compiler/carried.zt` `carry_written_elements` (after `hoist_written_rows`): in a loop with an `Int` counter `j`
  stepping by one and a header list of `Int|Float|Bool` whose every `set_index` (on the list or values derived
  from it in the loop) is at `j` and whose value on the back edge is a `set_index` result on every path (merges
  through block params get a new param for the written value), reads at `j - 1` become a header parameter: the
  previous iteration's written value on the back edge, `R0[j0 - 1]` on entry. The entry read is guarded by
  `0 <= j0 - 1 < len(R0)`, otherwise the unchanged clone runs, so a zero-trip loop or a guarded first read
  keeps its exact behaviour.
- `cse.zt`: blocks are visited in reverse postorder and arithmetic, negation, `not` and scalar comparisons are
  also replaced by an identical computation in a dominating block, keyed by the values of constant operands
  (constants themselves stay block-local: sharing one `int 1` across a function made it a long-lived value and
  cost edit_distance 17%).
- Register allocation: a compare used only by the branch or `select` that follows it (codegen fuses those into
  flags) no longer gets a home, and a value whose live range stays within one block over instructions that
  never call code (constants, scalar arithmetic and compares, `select`, scalar-list `index`, `len`, `max`,
  `min`, `abs`) may live in caller-saved `x1`..`x8`. Before, lcs's inner loop needed ~11 values in the 8
  callee-saved registers and one-instruction temporaries evicted whole live ranges (`table[i - 1]`, the loop
  bound) to the stack; which one lost depended on unrelated IR changes (+-20% swings).
- lcs_table alone 0.126 -> 0.116s (-8%), edit_distance alone 0.108 -> 0.095s (-12%). A/B of step 25 vs step 26 in
  one container: grid 0.242/0.243 -> 0.220/0.224 (-9%), binary_trees -2%, every other program within noise.
- Fixtures: `carried.zt` (running max with negative fix-ups, a guarded `j - 1` read from `j0 = 0`, a write on one
  path only, a step-2 counter, reads at `j - 2` and `j - 1`, two writes at `j`, nested merges, a write at `j + 1`,
  a rewrite of `j - 1` before the read, `Float` and `Bool` lists, zero-trip loops; every function is called with
  two list lengths so the loop is not fully unrolled), `abort_carried_first.zt` (the first read one before the
  start must still abort). 99 pass.
- Mutation (`2026-11-17-zontan-mutate26.py`, 11 mutants: any counter step, writes at any index,
  reads at `j - 2`, either entry guard, a stale carried value, scratch registers across calls, every instruction
  treated as call-free, a compare with two uses treated as flags only, CSE from non-dominating blocks, CSE keys
  ignoring constant values): 11 caught. A first version also checked the written index on the back edge, which
  the all-writes-at-`j` rule already implies (an equivalent mutant), so the check was removed.

`python3 bench/perf/run.py interp tokenize sort_structs grid word_freq --skip python,zontan`, best of 3:

| program | size | rust | step 25 | step 26 | step 25/rust | step 26/rust | peak |
|---|---|---|---|---|---|---|---|
| interp | 20000 | 0.579s | 0.420s | 0.400s | 0.7x | 0.7x | 1 MB |
| tokenize | 5000000 | 0.176s | 0.580s | 0.540s | 3.2x | 3.1x | 437 MB |
| sort_structs | 1000000 | 0.234s | 0.620s | 0.610s | 2.6x | 2.6x | 161 MB |
| grid | 7000 | 0.197s | 0.240s | 0.220s | 1.2x | 1.1x | 438 MB |
| word_freq | 1000000 | 0.045s | 0.040s | 0.040s | 0.9x | 0.9x | 48 MB |

Tried and reverted:
- `x27` (unused by user code) added to the callee-saved pool: lcs -8%, edit_distance +13%; the eviction order
  just moved. Ranking evictions by total weight or by weight / sqrt(length) instead of weight / length: neither
  helped both halves.

Not yet done: if-converting lcs's diamond (hand variant v3 0.112s vs 0.116s) needs the two arms' `set_index` sunk
into the merge block first.

## Native step 27, 2026-11-17 (keyed sort_by: lexicographic comparators sort inline key records)

Change:
- `compiler/sort_keys.zt` `lexicographic_keys`: evaluates a two-parameter comparator symbolically (field paths of
  either parameter, `Int`/`Str` comparisons, `Bool` constants, branches, block params and `select`; `dup`, `drop`
  and inline markers are ignored; any other instruction rejects it, so a comparator that can abort, call code or
  read a capture keeps the closure sort) and accepts exactly `k1(a) < k1(b) || (k1(a) == k1(b) && REST)` where
  REST has the same form or is a final strict comparison or `false`. `>` or swapped operands make a key
  descending. Captured values are extra leading parameters, so capturing closures never match.
- `rt.zt` `emit_keyed_sort` (one routine per distinct key list, emitted after the drop routines): copies the list
  (dup'ing heap elements when shared, as before), builds records `[key words..., element]` (`Int`: the value, or
  `!x` when descending, which reverses signed order with no overflow; `Str`: an 8-byte big-endian prefix and the
  string pointer, prefix inverted when descending) and runs the bottom-up merge on byte cursors, comparing words
  in place and calling `str_cmp` (operands swapped when descending) only on equal prefixes. Ties on every key take
  the left record, so the sort stays stable and matches a comparator returning `false` on full ties.
  `prefix_keys`'s prefix computation became `str_prefix`, and the list copy is shared with `emit_merge_sort`.
- sort_structs 0.60/0.61 -> 0.33/0.34s (-45%); peak 161 -> 219 MB (two record buffers: 24 and 32 bytes per
  element at n = 1M). A/B of step 26 vs step 27 in one container: every other program within noise.
- Fixtures: `keyed_sort.zt` (Int and Str keys ascending and descending, swapped operands, two and three keys,
  a nested path `a.who.name`, `List[Int]`/`List[Str]` elements, `false`, stability through many ties, strings
  sharing 8- and 27-byte prefixes, the empty string, `i64::MAX`, lists of 0, 1, 2, 37 and 200 elements; and
  comparators that must NOT match: `<=`, a capture, `false && ...` as the tie, a same-side comparison, a tie on
  another field), `abort_keyed_index.zt` (a comparator indexing a field list must still abort). 101 pass.
- Fuzzer: record sorts now draw one or two keys with random direction and operand order; seeds 1-3 x 200
  programs, 0 mismatched.
- Mutation (`2026-11-17-zontan-mutate27.py`, 14 mutants: direction ignored, tie check dropped,
  same-side comparisons accepted, `<=` accepted, `true` accepted, a tie on any path, Str descending not swapping
  `str_cmp`, no `str_cmp` on equal prefixes, unsigned Int compare, ties taking the right record, no descending
  flip, only the first field of a path, shared lists not dup'ed): 14 caught.
- the native fixture suite now writes a fixture's stdin from a thread: a fixture printing more than a pipe buffer while
  ignoring its 70 KB stdin deadlocked the interpreter run.

`sh ~/zt-native/tools/ab.sh` (step 26 vs step 27), best of 3, two rounds:

| program | size | rust | step 26 | step 27 | step 27/rust | peak |
|---|---|---|---|---|---|---|
| sort_structs | 1000000 | 0.234s | 0.599/0.610s | 0.333/0.336s | 1.4x | 219 MB |

Tried and reverted:
- Branchless merge (`csel` on the comparator result) on the closure sort: 0.60 -> 0.86s, as in step 21. With
  pointers to scattered structs the branch lets the CPU overlap the next comparison's cache misses; the fix was
  inline keys, not fewer branches.

Found, not changed here: `sort_by` with a comparator that is not a strict weak order gives different orders in
the interpreter (top-down merge splitting at n/2) and natively (bottom-up merge), and a comparator that aborts
only on some pairs can abort in one and not the other, because the two compare different pairs. Next: make the
interpreter's merge bottom-up like the native one and say so in SPEC.

Not yet done: lcs if-conversion (arms hold an overflow-checked `+ 1` and a bounds-checked `up[j]`, speculating
either can abort where the source would not; ~4-7%). tokenize (0.55s, Rust 0.17s) allocates every token where
Rust slices.

## Native step 28, 2026-11-17 (ASCII char views and fused char runs)

Change:
- `compiler/char_views.zt` `view_ascii_chars`, run after `merge_straight_jumps`:
  - View: a `cs = text.chars()` read only through `cs.len()` and `cs[i]` (no other operand, no edge argument, no
    return) becomes `chars_view(text)`, which is `[]` when `text` is ASCII and the char list otherwise; `cs.len()`
    becomes one `text.len()` and `cs[i]` becomes `char_at(text, cs, i)`.
  - Run: a simple loop whose header carries `acc` (entry `""`) and `i` (latch `i + 1`) with latch value
    `acc + char_at(text, cs, i)`, `acc` used once inside the loop and the concat used only on the latch, and whose
    exits all go to one block reached only from the loop, passes `acc` through unchanged and gets
    `char_run(text, cs, start, i)` at the exit (a byte slice for ASCII, the old concatenation otherwise). The
    `char_at` stays in the loop for its bounds check.
  - A `char_at` with an unused result is removed when an identical one dominates it (the tokenize inner loops
    read `cs[i]` in the condition and again in the body).
- `codegen.zt` emits `char_at` inline: `cs.len != 0` takes the list path (bounds check, load, `inc_rc`); the ASCII
  path bounds-checks against the string length, loads the byte and returns the static one-char string from the
  ASCII table. Out-of-bounds messages are the list ones, so aborts match the interpreter.
- tokenize 0.56/0.57 -> 0.54/0.53s, peak 437 -> 313 MB (no 5M-entry `List[Str]` of chars). A/B of step 27 vs
  step 28 in one container: every other program within noise.
- Fixtures: `char_runs.zt` (fused and must-not-fuse loops: acc read inside the loop, `cs[i + 1]`, step 2, acc not
  starting at `""`, `cs` passed to a function or returned; ASCII and non-ASCII text, empty text, start past the end,
  `for c in s.chars()`), `char_run_guards.zt` (acc read before the concat, a concat whose left side is not acc,
  `cs` flowing out through a block argument, the same `cs[i]` read twice and both used, an inner run loop under a
  `continue`), `abort_char_at_ascii.zt`, `abort_char_at_wide.zt`, `abort_char_at_untaken.zt` (an unused `cs[at]`
  after the same read in an untaken branch must still abort). 108 pass.
- Fuzzer: new `text_scan` statement (chars + accumulated runs over random ASCII and non-ASCII text); seeds 1 and 2
  x 200 programs, 0 mismatched; seed 3 has one mismatch that the step 27 binary shows too: a pre-existing
  copy-on-write bug in `compiler/unique.zt`, fixed in its own commit.
- Mutation (`2026-11-17-zontan-mutate28.py`, 16 mutants): 15 caught. `exit_any_preds` (the
  exit block may have predecessors outside the loop) is equivalent today: RC gives every loop exit its own block
  holding the drop of the carried string, so the guard stays as a precondition, not as a tested path.

`sh ~/zt-native/tools/ab.sh` (step 27 vs step 28), best of 3, two rounds:

| program | size | rust | step 27 | step 28 | step 28/rust | peak |
|---|---|---|---|---|---|---|
| tokenize | 5000000 | 0.176s | 0.567/0.561s | 0.541/0.535s | 3.0x | 313 MB |

Profile after (tokenize, n = 5M): `scan` 18.6%, `generate` 17.2%, `copy_bytes` 9.4%, `str_eq` 7.5%,
`drop:List[Str]` 6.8%, map-iteration sort 6.4%, `char_run` 1.3%.

Not yet done: `generate` builds each word with `word + letters[k % 26]` and joins the pieces (Rust appends to one
`String`); every token is still a fresh allocation and copy where Rust slices (`&text[start..i]`), so closing the
rest of the gap needs Str views sharing the parent buffer.

## Wasm step 1, 2026-11-17 (own wasm backend, Node launcher)

`zontan build <file.zt> --target wasm [-o out.wasm] [--rc-check]` writes `out.wasm` plus `out.mjs`, a Node launcher
(`node out.mjs < input`). Same IR pipeline as arm64 up to `insert_rc` (`prepare`), no SLP; the
module is encoded by `compiler/wasm_encode.zt`, control flow is rebuilt from the CFG by `compiler/wasm_structure.zt`
(dominator-tree relooper), code is generated lazily from `start` (`compiler/wasm_codegen.zt`), and the runtime routines
(allocator, strings, lists, buffered I/O, abort traces) are hand-written wasm in `compiler/wasm_rt.zt`. Memory layout,
object headers, reference counting and abort messages/traces match arm64 (calls record their site in a shadow
stack instead of walking return addresses). The launcher runs the instance in a Worker with a 512 MB stack so the
10000-deep call fixtures reach the language's own overflow abort instead of V8's.

the wasm fixture suite builds the native fixture list with `--target wasm --rc-check` and compares stdout, stderr and exit
code with `zontan run`: 92 pass, 17 skipped (`sort` / `sort_by` are not in the wasm runtime yet).

Timings: Node 26 on the macOS host (Apple silicon), best of 3, including about 0.06s of Node startup; the native
column is the latest arm64 number from the sections above (Linux VM on the same machine).

| program | size | wasm (node) | native arm64 | wasm/native |
|---|---|---|---|---|
| fib | 38 | 0.34s | 0.132s | 2.6x |
| nbody | 10000000 | 0.37s | 0.23s | 1.6x |
| spectral_norm | 3000 | 0.63s | 0.22s | 2.9x |

Not yet done: `sort` / `sort_by` routines, then the hot-path work arm64 already has (inline push, keyed sorts,
SLP is not portable to wasm without SIMD).

## Wasm step 2, 2026-11-17 (sort and sort_by)

`compiler/wasm_rt.zt` `sort_routine(Int | Str | By(element))` is the same stable bottom-up merge sort as
arm64's `emit_merge_sort`: copy the input list (dup items when they are heap objects), merge runs between the copy
and one scratch buffer, call the comparator as `less(right, left)` so the call order matches the interpreter, and
inc the two items before each call unless the comparator borrows its arguments (`borrowed_params`). `sort` on
`List[Int]` / `List[Str]` compares inline / through `str_cmp`; keyed sorts (`compiler/sort_keys.zt`) are not ported,
so lexicographic `sort_by` comparators still go through the closure.

the wasm fixture suite: 109 pass, 0 skipped.

| program | size | wasm (node) | native arm64 | wasm/native |
|---|---|---|---|---|
| sort_structs | 1000000 | 1.24s | 0.33s (keyed), 0.60s (closure, before step 27) | 3.8x / 2.1x |

## Wasm step 3, 2026-11-17 (no Liftoff, shared index facts)

`bench/perf/run.py` has a `wasm` column (`zontan build --target wasm` into `target/perf/wasm`, run with `node`).
Measured first on every bench, wasm was 2.2x to 4.3x native outside the call-bound programs. Two causes:

- V8 compiles wasm with Liftoff first and only swaps in TurboFan code on the next call; there is no on-stack
  replacement for wasm, so a hot loop in a function called once (`fannkuch`, `grid`'s `main` loops) ran baseline code
  for the whole run. The Node launcher now sets `--no-liftoff --no-wasm-deopt --no-wasm-inlining-call-indirect` with
  `v8.setFlagsFromString` before starting the worker. `--no-liftoff` alone at runtime crashes V8 (speculative
  inlining and deopts expect Liftoff feedback); keeping V8's direct-call inlining matters for binary_trees (0.31s
  without it, 0.26s with it). Browsers cannot set these flags, so the web target will need its own answer.
- The arm64 codegen skipped bounds checks, copy-on-write checks and overflow checks from IR facts; wasm checked
  everything. The facts are now one shared `IndexChecks` (`compiler/bounds.zt`: entry bounds, int ranges, length
  roots, known lengths, checked indexes, ordered pairs) used by both backends, and wasm tracks uniqueness
  (`compiler/unique.zt`) the same way arm64 does, unsharing loop-carried lists before back edges. With Liftoff
  off, this part alone moves fannkuch 0.28s -> 0.24s and grid 0.44s -> 0.33s.

the wasm fixture suite: 109 pass. Timings: Node 26 on the macOS host, best of 3, including about 0.06s of Node startup.

| program | size | rust | native | wasm before | wasm | wasm/native |
|---|---|---|---|---|---|---|
| nbody | 1000000 | 0.023s | 0.020s | 0.088s | 0.099s | startup-bound |
| binary_trees | 16 | 0.510s | 0.140s | 0.250s | 0.260s | 1.9x |
| fannkuch | 10 | 0.140s | 0.140s | 0.602s | 0.243s | 1.7x |
| spectral_norm | 1000 | 0.025s | 0.020s | 0.120s | 0.101s | startup-bound |
| word_freq | 1000000 | 0.045s | 0.040s | 0.151s | 0.131s | startup-bound |
| interp | 20000 | 0.568s | 0.400s | 0.567s | 0.585s | 1.5x |
| tokenize | 5000000 | 0.173s | 0.510s | 1.139s | 0.821s | 1.6x |
| sort_structs | 1000000 | 0.228s | 0.320s | 1.234s | 1.016s | 3.2x (keyed sorts not ported) |
| grid | 7000 | 0.192s | 0.210s | 0.849s | 0.332s | 1.6x |

## Wasm step 4, 2026-11-17 (keyed sort_by)

The wasm runtime now has the keyed sort that arm64 got in native step 27. `closure_sort_keys`
(`compiler/sort_keys.zt`, shared by both backends) reads a lexicographic comparator off the closure; wasm then calls a
generated `keyed_sort_routine` (`compiler/wasm_rt.zt`) per key list instead of the closure-calling merge sort. It fills one
record per element (an Int key, or a Str key as a big-endian 8-byte prefix plus the string; descending keys flipped
with xor), merge-sorts the records bottom-up comparing words, and writes the elements back. Wasm has no byte swap, so
the prefix is built with two mask-and-shift rounds and a 32-bit rotate.

Ties on a Str prefix used to call `str_cmp`. If the shorter string has at most 8 bytes, the prefixes already compared
all of its bytes, so the order is the order of the lengths; both backends now compare lengths there and call `str_cmp`
only past 8 bytes. In sort_structs, 1M people share 5000 names, so most late-pass comparisons by name tie on the
prefix: the wasm name sort went 0.24s -> 0.16s, native 0.15s -> 0.14s.

the wasm fixture suite 109 pass, the native fixture suite 109 pass. Flipping the length order (wasm) or widening the fast path to
16 bytes (native) fails `tests/native/keyed_sort.zt`.

| program | size | rust | native | wasm before | wasm | wasm/native |
|---|---|---|---|---|---|---|
| sort_structs | 1000000 | 0.233s | 0.310s | 1.016s | 0.437s | 1.4x |

Of the 0.437s, about 0.14s is building the list (with Node startup), 0.13s the sort by age and 0.16s the sort by
name; native spends 0.07s, 0.10s and 0.14s.

## Wasm step 5, 2026-11-17 (tokenize: Str sort by prefix keys, word-wise char count, short copies)

The wasm module now carries a `name` section (function names from the IR and the runtime routines), so
`node --cpu-prof X.mjs` names functions in the worker's profile instead of `wasm-function[N]`; adding
`--no-wasm-inlining` keeps callees apart. In tokenize, three things stood out next to native.

- Iterating a map sorts its keys first. `sort` on a `List[Str]` called `str_cmp` per comparison (0.17s for 550k
  identifiers). It now goes through the keyed sort with one ascending Str key on the element itself (8-byte prefix,
  length order on short ties), as native does; `Str` is gone.
- `StrChars` (the char count behind `len` and the ASCII check of a char view) read one byte at a time. It now counts
  UTF-8 continuation bytes eight at a time: `popcnt((w >> 7) & ~(w >> 6) & 0x0101..01)`, the last partial word
  masked. `StrEq` compares the tail as one masked word instead of a byte loop.
- `put_str` (behind `join`) used `memory.copy`, which V8 runs as an out-of-line call; for 1-4 byte pieces that call
  dominated. A `CopyBytes` routine copies up to 16 bytes with a byte loop and hands longer copies to `memory.copy`.
  Skipping empty separators in `join_texts` did not measure.

the wasm fixture suite and the native fixture suite pass. Dropping the `~` in the continuation formula fails the wasm fixture suite.

| program | size | native | wasm before | wasm | wasm/native |
|---|---|---|---|---|---|
| tokenize | 5000000 | 0.51s | 0.825s | 0.659s | 1.3x |

word_freq (0.131s -> 0.128s) and interp did not move. What is left in tokenize is spread out: `scan` 0.11s,
`generate` 0.07s, `CopyBytes` 0.05s, drops 0.05s, the keyed sort 0.04s.

## Wasm step 6, 2026-11-17 (binary_trees: fields kept across a drop, inlinable allocation)

In binary_trees, `count` takes its tree by value, so matching `Node { left, right }` produced `dup left; dup right;
drop tree`: two increments, then the drop function decremented both children again before freeing the node. A pass
after `insert_rc` (`compiler/drop_keeping.zt`) turns `drop v` into `drop v keeping f1, f2` when `v`'s fields were
projected and dup'd earlier in the block and nothing in between mentions them or `v`. Both backends emit:

- `v` unique: release the heap fields of that variant that were not kept, free `v`'s block; the kept fields inherit
  `v`'s references.
- `v` shared: decrement `v`, increment the kept fields.

The same op serves native, so native binary_trees moved too. `Alloc` in wasm was too large for V8 to inline (it held
the bump and `memory.grow` path); that path is now a separate `Bump` routine, so the free-list pop is inlined and
the size class folds to a constant at each `make`.

`tests/native/drop_keeping.zt` covers kept plus released fields, unique and shared trees, under `--rc-check`.
Not releasing the fields that are not kept, or not incrementing the kept ones on the shared path, fails
the wasm fixture suite. The native fuzzer matches the interpreter.

| program | size | native before | native | wasm before | wasm | wasm/native |
|---|---|---|---|---|---|---|
| binary_trees | 16 | 0.14s | 0.12s | 0.26s | 0.23s | 1.9x |

The remaining wasm cost in binary_trees is per call: V8's frame and stack check, spills around calls, and the
depth counter plus call-site record kept in globals and the shadow stack (removing those measured 5%).

## Wasm step 7, 2026-11-17 (call depth in a parameter, inline push, eager compilation)

Reading the TurboFan code showed where the wasm-to-native gap still was, and that much of it is fixed cost: Node
starts in ~45 ms, the 512 MB-stack worker adds ~15 ms, and lazy TurboFan compilation of the first called functions
another ~7 ms. With that subtracted, fannkuch was already 1.15x native, so the work went to costs paid per call or
per element:

- Call depth was a mutable global: every user call loaded it, checked it, stored `depth + 1` and stored it back
  after the call, all through the instance's globals area and with a spill across the call. Every function now takes
  the depth as a hidden first `i32` parameter; a tracked call checks it, records the site at `SHADOW[depth]` and
  passes `depth + 1`, and thunks take it after `site`. `Abort` takes the depth as a parameter. The global remains only
  for runtime routines that call closures (`map`, `sort_by` comparators): the caller stores its depth there first.
  interp 0.59 -> 0.51 s.
- `push` inlines its fast path (unique list with room: store the item, bump the length) and calls `ListPush` only
  otherwise, as native does since step 22. grid 0.34 -> 0.29 s.
- Item addresses are computed in `i32` (`wrap(list) + (wrap(index) << 3)`), which saves V8's zero-extension per
  access.
- The live-object counter in `Alloc`/`Free` is emitted only under `--rc-check`, its one reader.
- The host compiles the whole module eagerly and synchronously (`--no-wasm-lazy-compilation`,
  `new WebAssembly.Module`), so TurboFan compiles functions in parallel before `start` (~4 ms less per run).

Tried and dropped: copying small `Clone`s word by word instead of `memory.copy` (no change on fannkuch).

the wasm fixture suite (110 fixtures under `--rc-check`, including `depth_closure`, `depth_map`, `depth_inlined`,
`abort_in_map` and `abort_in_comparator`, compared on stdout, stderr and exit code) passes.

| program | wasm before | wasm | native | wasm/native |
|---|---|---|---|---|
| binary_trees | 0.23s | 0.21s | 0.12s | 1.8x |
| fannkuch | 0.24s | 0.24s | 0.14s | 1.7x |
| grid | 0.35s | 0.29s | 0.22s | 1.3x |
| interp | 0.59s | 0.51s | 0.40s | 1.3x |
| sort_structs | 0.45s | 0.42s | 0.32s | 1.3x |
| tokenize | 0.69s | 0.64s | 0.55s | 1.2x |
| word_freq | 0.13s | 0.12s | 0.04s | 3.1x |

Wasm times include ~0.07 s of Node and worker startup; without it grid and fannkuch compute within 1.0-1.15x of
native. The shadow-stack site record is still stored per call (3% of interp).

## Wasm step 8, 2026-11-17 (traces from V8 frames instead of a shadow stack)

Every tracked call stored its site id at `SHADOW[depth]` so that an abort could print `called from` lines. That
store is gone; the trace now comes from the engine's own stack, the wasm counterpart of native step 17's
return-address walk:

- The encoder records the module byte offset of every call instruction that has a site (tracked user calls, closure
  `call_indirect`s, and calls into the `map` / `sort_by` routines) and writes the offset-to-site pairs as
  little-endian `u32`s into a `zontan.call_sites` custom section.
- `Abort` calls a new `env.trace(ptr, depth)` import. The host captures `new Error()` with a structured
  `prepareStackTrace`, maps each wasm frame's `getPosition()` (the offset of the call it is suspended in) through the
  section, keeps the outermost `depth` matches and writes them as `i64` site ids into the trace list. Keeping only
  `depth` entries reproduces the old walk over `SHADOW[0..depth)`: a depth overflow detected inside a thunk must not
  list the closure call that entered it.
- The `SHADOW` area (80 KB) is no longer reserved.

Exact depth counting is unchanged. All 89 `tests/native` fixtures print the same traces as `zontan run`, including
`depth_closure`, `depth_map` and `depth_inlined` (10000-frame overflow), `abort_in_map` and
`abort_in_comparator`; the wasm fixture suite passes.

| program | wasm before | wasm |
|---|---|---|
| binary_trees | 0.211s | 0.207s |
| interp | 0.513s | 0.502s |

## Step 9, 2026-11-17 (borrowed parameters for direct calls, both backends)

Every argument of a direct call was owned: `eval(tree, vars)` dup'd `vars` per node and the shared tree paid a
`drop keeping` per node (decrement the node, increment its children), the RC dance the interp profile pointed at.
`infer_borrowed_params` now marks parameters borrowed, as Lean and Perceus do, before `insert_rc`:

- Candidates are the heap parameters of every user function except `main` and closure targets (thunks keep the
  owned convention; `sort_by` comparators keep their own rule).
- Within a function a value is borrowed if it is a borrowed parameter, a field / variant field / item of a borrowed
  value, or a block parameter whose every incoming argument is borrowed, and it is never consumed: not returned, not
  stored, not passed to an owned parameter or to an owned block parameter. A greatest fixed point over the function
  finds the set; borrowed values carry no RC at all.
- A parameter stays borrowed only if it and everything projected from it are borrowed, so functions that move a
  child into a new node (`simplify`) keep owning their argument and their reuse of unique nodes. The whole program
  iterates to a fixed point, since borrowing a callee's parameter turns call arguments into borrows.
- Call sites borrow those arguments: no `dup` before, the caller drops after its last use.

In interp `eval` and `size` lose every RC instruction (the tail-call loop over `Cond` branches is a block parameter fed
by projections, so it stays borrowed); `main` drops the tree once after the 20 evaluations. tokenize, grid and
sort_structs lose dups and drops outside their hot loops; interleaved A/B runs show no change for them.

`tests/native/borrowed_params.zt` covers a parameter returned on one path, a projection consumed, a mutated parameter,
a borrowed list reused across a loop that mutates it in place. the native fixture suite and the wasm fixture suite (111 fixtures
under `--rc-check`) and the fuzzer (seeds 7 and 8, 300 cases each) pass. The fuzzer now kills any `zontan` process
after 3 s and counts an interpreter killed that way as `runaway` instead of a mismatch: `fuzz_7_171` doubles a string
until memory runs out, and the interpreter had grown to 36 GB before.

| program | native before | native | wasm before | wasm |
|---|---|---|---|---|
| interp | 0.40s | 0.36s | 0.49s | 0.45s |
| binary_trees | 0.14s | 0.14s | 0.20s | 0.20s |

word_freq was the other candidate: its wasm run computes in ~25 ms; the rest is Node and worker startup.

## Step 10, 2026-11-17 (text builders for push-then-join lists, no frees before exit)

tokenize was the widest native/Rust gap (3.3x). Its profile: `generate` builds a `List[Str]` of 5.6M pieces and joins
it once; the join walks the list twice, and the list's drop then frees ~3M cold strings. Rust pushes into one `String`.
Freeing the 4.2M tokens and the 550K-entry map at the end of `main` cost another few percent.

- `build_joined_text` (in `prepare`, so both backends): an empty `List[Str]` literal whose every use, through
  block parameters, is `push` or `join` with one constant separator becomes a `Str`. `push(xs, x)` becomes
  `xs + x + sep`, `join(xs, sep)` drops the trailing separator (`byte_slice` to `max(len - len(sep), 0)`; with an empty
  separator `xs + ""`, which reuses the buffer). The mapping is a value-level homomorphism, so forks of the list and
  joins of intermediate lists keep their meaning; `concat` appends in place into the power-of-two size class, so the
  text grows geometrically. Any other use (`len`, return, a call, a separator that is not a constant) keeps the list.
- `skip_drops_before_exit` (both backends, not under `--rc-check`): `drop`s in blocks of `main` from
  which every path reaches the exit without a call or a loop are removed; the process exits right after, and what
  runs in between is a fixed number of instructions.

`tests/native/joined_text.zt` covers empty and one-piece lists, empty pieces with a separator, multi-byte separators,
pushes in both arms of a branch, a list forked into two pushes plus joins of every version, a list also read by `len`,
and one list joined with two separators. the native fixture suite and the wasm fixture suite pass (112 fixtures each, also without
`--rc-check` for native), and the fuzzer (seeds 7 and 8, 300 cases each) shows no mismatch.

| program | native before | native | wasm before | wasm |
|---|---|---|---|---|
| tokenize | 0.595s | 0.527s | 0.613s | 0.558s |
| grid | 0.255s | 0.247s | 0.286s | 0.284s |
| word_freq | 0.045s | 0.048s | 0.121s | 0.118s |

word_freq also takes the builder (`words.join(" ")`) but its run is too short to measure the difference.

## Step 11, 2026-11-17 (map iteration without a lookup per key)

Iterating tokenize's 550K-entry map cost ~19% of the run (measured by deleting the loop): `map_entries` sorted a copy
of the keys, then hashed and probed every key again to find its value, missing the cache on the table, the key list and
the key text each time.

- `compiler/maps.zt`: `map_entries` builds the entries in insertion order (keys and values are parallel lists) and sorts them
  with `sort_by` and a generated `a.key < b.key` comparator, which both backends turn into the keyed (prefix) sort.
  `map_values` takes the values from the sorted entries. Keys are unique, so stability does not matter.

Tried and dropped: a branchless single-key merge step in the keyed sort (within noise on tokenize, word_freq,
sort_structs). the native fixture suite and the wasm fixture suite pass, and the fuzzer (300 cases) shows no mismatch.

| program | native before | native | wasm before | wasm |
|---|---|---|---|---|
| tokenize | 0.49s | 0.46s | 0.558s | 0.518s |

## Step 12, 2026-11-17 (inline small strings, arm64)

The tokenize profile spread its gap over per-token allocation, copy, `str_eq` and `str_hash` calls, all on strings of
1 to 5 bytes. A `Str` of at most 7 bytes is now the 64-bit word itself on arm64; wasm keeps the heap form.

- Encoding: bit 63 set (a heap pointer never has it), length in bits 56..58, bytes in the low 7 bytes, zero padded.
  The data word therefore equals the first data word of a heap string with the same bytes, so `str_hash` and the
  sort prefix keys give the same value for both forms.
- Inline strings are not required to be canonical: `byte_slice` / `char_run`, `concat`, `str_from_bytes`
  (`to_str` of Int), literals, `char_at` and `ascii_char` produce them, while `join` (via `new_str`) and `read_line`
  may still return short heap strings. `==` compares words when both sides are inline and falls back to bytes on a
  mixed pair.
- `inc_rc`, `dec_rc` and `release` skip a value with bit 63 set (one `tbnz`). Byte-reading routines (`str_cmp`,
  `str_chars`, `print`, `write_str`, the non-inline `concat` path, `find_byte`, `byte_slice`, `put_str`) copy an inline
  operand into a bss box laid out like a static string (`STATIC_RC` header, so a `release` of it is a no-op) and run
  their old code. `concat` of two inline strings that fit stays in registers; `str_hash`, `byte_at`, `byte_len`,
  `char_at` and `is_alpha`/`is_digit`/`is_space` read inline words directly.

`tests/native/inline_strings.zt` covers concatenation across the 7/8-byte boundary, equality and ordering between
inline and heap forms of the same text (including multi-byte UTF-8), maps keyed by both forms, `sort` and keyed
`sort_by`, chars/split/trim/to_int/show on short text, struct fields and closure captures, `read_line` and a short
error message. 113 native fixtures pass under `--rc-check`, wasm fixtures unchanged, fuzzer seeds 7, 8, 9 (300 cases
each) show no mismatch.

A/B in one container, best of 5 (old = step 11):

| program | size | old | new |
|---|---|---|---|
| tokenize | 5000000 | 0.475s | 0.378s |
| word_freq | 5000000 | 0.207s | 0.155s |
| sort_structs | 1000000 | 0.338s | 0.282s |
| interp, binary_trees, grid, nbody, fannkuch, spectral_norm | | | within 2% |

tokenize is now 2.1x Rust (0.176s). Profile after: `scan` 26%, `generate` 23%, map-iteration keyed sort 11%,
`concat` 6.4%, `parse_int` 4.4%, `str_chars` 4.3%, `str_eq` 1.6%.

## Step 13, 2026-11-18 (inline-string fast paths for tokenize)

Step 12 left tokenize spending its non-user time in calls that handle the general case for inputs that are almost
always short inline strings or long ASCII text.

- `parse_defaults.zt` fuses `to_int(s).unwrap_or(d)` (the Option used by nothing else but drops) into a
  `to_int_or(s, d)` builtin, so no Option is allocated. Native parses an inline string of 1 to 7 ASCII digits in
  registers and calls the new runtime `parse_int_or` for everything else; wasm always calls `parse_int_or`.
- `to_str` / interpolation of an Int in 0..=9999999 builds the inline word directly (`small_int_text`, a `udiv`
  loop) instead of filling a 20-word list and copying it; other values still go through `int_text`.
- `len` of an inline ASCII string is its length field, checked at the call site. `str_chars` first ORs all words of
  the text 16 bytes at a time and returns the byte length when no byte has the high bit, so `chars_view` on 25 MB of
  ASCII no longer runs the continuation-byte count.
- `concat` of two inline strings that fit is emitted at the call site (shared `concat_inline` with the routine).
  Appending an inline string to a unique heap string with 8 spare bytes stores the data word once instead of boxing
  the operand and copying byte by byte.

`tests/native/inline_strings.zt` adds `to_str` at 9999999 / 10000000 / Int min, `len` of 1..40-byte strings with a
multi-byte character in the middle or at the end, and `to_int(..).unwrap_or(..)` on signs, empty text, leading
zeros, 8-byte digits, junk, Int max/min and overflow, plus an Option kept for `is_some`. 113 native fixtures pass under
`--rc-check`, the full test suite passes, fuzzer seeds 7, 8, 9 (300 cases each) show no mismatch.

A/B in one container, best of 5 (old = step 12):

| program | size | old | new |
|---|---|---|---|
| tokenize | 5000000 | 0.375s | 0.340s |
| word_freq | 5000000 | 0.153s | 0.143s |
| sort_structs | 1000000 | 0.285s | 0.278s |
| interp | 20000 | 0.365s | 0.365s |
| binary_trees | 16 | 0.145s | 0.148s |
| grid | 7000 | 0.230s | 0.240s |

grid and binary_trees run no string code in their loops; their user code is unchanged apart from call offsets, so
the difference comes from the runtime routines moving. tokenize is now 1.9x Rust (0.176s). Profile after: `scan` 32%,
`generate` 29%, map-iteration keyed sort 9%. In `scan` each `char_at` still re-checks the chars view, the text form
and the bound, and each `is_alpha` / `is_digit` / `is_space` re-decodes the char tag; versioning the function on an
empty chars view (ASCII text) so these become byte reads is the next step.

## Step 14, 2026-11-18 (ASCII versioning of chars views)

`chars_view` returns an empty list when the text is ASCII, but every `char_at` still tested that list, the text form
and the bound, and every `is_alpha` / `is_digit` / `is_space` re-decoded the char tag to reach its byte.

- `view_ascii_chars` now versions the first `chars_view` in a function that is not inside a loop (code after it at
  most 400 instructions): the block is split after the view, everything reachable from the rest is cloned, and the
  block branches on `len(view) == 0` into the clone.
- In the ASCII clone `len(text)` is `byte_len(text)`, `char_at(text, view, i)` is `checked_byte_at(text, i)` plus
  `ascii_char`, `char_run` is an inline `byte_slice`, and class tests on an `ascii_char` take the byte directly
  (Int overload of `is_alpha` / `is_digit` / `is_space` in both backends). Chars no one reads are removed.
- `checked_byte_at` skips its bound when `IndexChecks` proves `i < byte_len(text)`; `byte_len` results now count as
  known lengths there, so the loop condition proves the read.
- RC treats `ascii_char` results as non-heap (inline word on arm64, static string on wasm), so they get no dup/drop.

`tests/native/ascii_scan.zt` runs a scan-shaped function over empty, one-char, mixed ASCII and multi-byte texts.
114 native fixtures pass under `--rc-check`, the full test suite passes, fuzzer seeds 7, 8, 9 (300 cases each)
show no mismatch.

A/B in one container, best of 5 (old = step 13): tokenize 5000000 0.320s -> 0.290s (1.6x Rust 0.176s), word_freq
5000000 0.140s -> 0.138s, sort_structs 1000000 0.26s -> 0.26s. Wasm tokenize in Node 0.484s -> 0.436s. Profile after:
`generate` 33%, `scan` 26%, map-iteration keyed sort 11%. What remains in `scan` is the text form test per byte read
and spilled loop bounds.

## Step 15, 2026-11-18 (symbols, wide power-of-two divisors, fused byte tests)

The `ZT_DUMP` label dump is gone, so profiles had no names. Native executables now carry a
`.symtab` (section headers after the data segment, nothing loaded): user functions under their own name, runtime IR
functions as `runtime.<name>`, assembly routines as `rt.<name>`, plus `drop`, `thunk.<name>` and `rt.keyed_sort`.
`perf report` and `objdump --disassemble=<name>` work on them directly.

The profile then showed three things in `generate` and `scan`:

- `n / 65536` compiled to `sdiv`: the shift path for power-of-two divisors only saw constants below 4096 (the
  immediate-operand set). It now takes any constant divisor, so `/` and `%` by 65536 or 2^31 are shifts.
- `is_alpha` / `is_digit` on a byte computed a 0/1 with `cset` and then branched on it with `cbz`. When the result
  only feeds the block's branch (or a select) it now sets flags like a comparison does, and a compare followed only
  by dead `int` / `bool` / `unit` constants (left by `&&` lowering) still fuses with the branch, so the inner
  `while i < len && cs[i].is_alpha()` test of each loop is one `cmp` + `b.cond` each.
- After a char run fuses into one slice, the loop still carried the unused `word` string; trivial block params are
  now removed right after the fusion.

`tests/native/byte_tests.zt` covers fused byte tests (branch, select, `&&` loop) and `/` / `%` by 2^12, 2^16, 2^20,
2^31 on negative and positive values. Native golden 188/188 with and without `--no-opt`, fuzzer seeds 1..5 x 200 show
no mismatch, bootstrap reaches stage2 == stage3.

A/B in one container (hyperfine, min of 15, old = step 14): tokenize 0.284s -> 0.280s, grid 0.223s -> 0.214s, interp
0.355s -> 0.350s, the rest within noise. Rust built inside the same Linux container runs tokenize in 0.198s (the macOS
host binary takes 0.176s), so tokenize is 1.5x Rust there. The remaining gap: `rt.keyed_sort` (11%, map iteration is
ordered by key per SPEC, Rust iterates its hash table unordered), checked `*` / `+` in the RNG, and three
unpredictable branches per piece that Rust pays too.

## Step 16, 2026-11-18 (agent-shaped benches, short float text, string hash finalizer)

Three new programs look like code an agent writes rather than a tuned kernel: `json` (render 200000 generated records,
parse them back with a `Parser { cs: List[Str], pos }`, render again, tally, group by first tag), `ledger` (2M
get-modify-put transactions over 20000 `acct-N` keys in a `Map[Str, Account]`, then entries / filter / sort_by /
fold) and `report` (fixed-width lines with `pad_left` / `pad_right`, money formatting, `to_str` of `qty / 8.0`, CSV
join then split / `to_int` / group by category). Each has `.zt` / `.rs` / `.py` versions with identical output.

First run (run.py, host Rust): json 2.1x, ledger 6.1x, report 4.3x Rust. Profiles:

- report: 66% in `big_cmp` / `big_mul_small` / `big_add` / `big_sub`. Float `to_str` always ran the bignum shortest
  algorithm. It now tries `n = round(|x| * 10^d)` for d = 0..22 first and accepts the first d where `n < 10^15` and
  `n / 10^d == |x|` (both operands exact, IEEE division correctly rounded, so this is the round-trip test itself).
  At most one decimal with 15 or fewer significant digits rounds to a given double, and a valid candidate is never
  missed (the scaled product is within 0.23 of it), so the output is the same as the exact algorithm's. Subnormals and
  values needing more digits keep the bignum path. 300000 mixed values (`a / 8`, `a / b`, `sqrt`, powers of ten and
  two) print identically before and after.
- ledger: 54% in `rt.str_eq`. The string hash mixes with `(h ^ word) * M` and folds `h ^ (h >> 32)`; a multiply only
  carries bits upward, so the low 16 bits the table uses never saw bytes 6 and 7 of the last word. The 20000
  `acct-N` keys landed in 218 distinct home slots, 65 probes per lookup on average (worst 500). The finalizer now
  folds, multiplies and folds again (native and wasm): 17260 distinct slots, 1.22 probes on average.
- json: `rt.copy_bytes` 13%, alloc / free 14%. The copies come from `"[" + items.map(render).join(",") + "]"` at
  every nesting level (each level copies its subtree text three times); not changed yet.

A/B in one container (hyperfine, old = 525e516): report 1.176s -> 0.260s, ledger 1.302s -> 0.292s, json and
word_freq unchanged. Native golden 188/188 with and without `--no-opt`, wasm golden 188/188, fuzzer seeds 1..5 x 200
show no mismatch, bootstrap reaches stage2 == stage3. The runtime fingerprint tests in `compiler/rt.zt` were updated
for the two extra instructions in `rt.str_hash`.

## Step 17, 2026-11-18 (wrapped joins, reserved chars lists, inline string equality, static enum objects)

json profile before: `rt.copy_bytes` 13%, `rt.alloc` / `rt.free` 14%, `rt.copy_words` 6% (half of it `list_push`
growth inside `chars_list`), `rt.str_eq` 4%. Four changes, each general:

- `pre + xs.join(sep) + post` (either side optional, any `Str` operands) becomes one call to the runtime's
  `join_wrapped(pre, items, sep, post)`, which sizes the text once. The rewrite runs at the end of
  `build_joined_text` (`compiler/joined.zt`), only inside one block and only when each intermediate text has a single
  use. Before, `"[" + items.map(render).join(",") + "]"` copied each subtree's text twice per nesting level.
- `chars_list` starts from `reserved_texts(s.len())`, a new `std.native` primitive returning an empty `List[Str]` with
  that capacity (native and wasm), so the 17 MB text no longer regrows its 17M-entry list.
- String `==` / `!=` on arm64 decides inline at the call site when both operands are equal words or both are inline
  strings (an inline string's encoding is unique), and calls `rt.str_eq` otherwise.
- An enum variant whose fields are all `Int` / `Bool` / `Unit` constants (`Ok(())`, `Null`, `Line(7)`) is a static
  object with `STATIC_RC` in the data section instead of an allocation (native and wasm). Struct literals stay
  allocated since they can be field-assigned in place.

A/B in one container (hyperfine, old = 3f05fa6): json 0.547s -> 0.446s, 611 MB -> 358 MB; binary_trees 0.151s ->
0.099s (its `Leaf` is now static); tokenize, word_freq, ledger, report, interp, sort_structs, grid, nbody, fannkuch,
spectral_norm unchanged. Wasm json 0.88s -> 0.80s. `tests/native/wrapped_join.zt` covers empty / one-sided /
reused wrapped joins, a Unicode `chars()` and static variants. Native golden 189/189 with and without `--no-opt`,
wasm golden 189/189, fuzzer seeds 1..5 x 200 show no mismatch, bootstrap reaches stage2 == stage3.

## Step 18, 2026-11-18 (known variants through joins, ordered map entries, parallel golden)

json profile before: `rt.copy_bytes` 13% (`join_wrapped` once per nesting level, inherent to rendering bottom-up),
`rt.alloc` / `rt.free` 13% spread thinly, `rt.keyed_sort` 4% plus `map_entries` 3%, `group_key` 3%. Two changes,
each general:

- `compiler/known_variants.zt` runs before each `merge_straight_jumps` (passes 9, 12, 15). A block whose only work is
  `tag p == K` on its single parameter, where every incoming edge (directly or through empty forwarding blocks such
  as the joins of `let x = if .. else if ..`) passes a value built by `make`, is bypassed: each source jumps straight
  to the arm its variant takes. An arm reached only from the test block has the parameter renamed in the region it
  dominates (a new block parameter when two or more sources land there), and the test's own `tag` / `cmp` are
  copied into the arm when CSE made later tests reuse them. Then `tag (make V ..)` becomes `int V`,
  `variant_field (make V xs) as V.i` becomes `xs[i]`, and unused `make`s are dropped. An inlined `m.get(k)` matched
  with `Some(..)` / `None` no longer allocates the `Some`.
- `map_entries` checks whether the keys are already ascending (insertion order, as for maps parsed from rendered
  text) and returns the collected entries without `sort_by` when they are.

A/B in one container (hyperfine, old = d25051f): json 0.443s -> 0.418s; the other eleven benches unchanged within
noise. Wasm json 0.80s -> 0.76s. Self-build 4.70s -> 4.79s (node, wasm compiler). `tests/native/known_variants.zt`
covers map lookups, if-chains with two sources per arm, guarded `Option` arms and three-arm `show`s (the first
fuzzer run found the reused-`tag` case). Native golden 190/190 with and without `--no-opt`, wasm golden 190/190,
fuzzer seeds 1..12 x 200 show no mismatch, bootstrap reaches stage2 == stage3.

`tests/golden.sh` now runs its checks four at a time (`GOLDEN_JOBS`), each in its own work directory, and prints
the report in the serial order; with the fuzzer seeds also run four at a time, the full verify takes 1.5 minutes
(was 3-4) and wasm golden 66 s (was about 4 minutes).

## Step 19, 2026-11-19 (unwrap_or defaults through joins, dominating map slots, branchless int text)

ledger profile before: `apply` 19% (mostly mispredicts on `kind` and `balance < amount`, which Rust pays too),
`rt.small_int_text` 14% (from `"acct-${id}"` in `generate`), `rt.str_eq` 13% (map probes), `rt.alloc` / `rt.free` /
`rt.clone` 15% (a `fresh()` account and a `Some` built on every lookup, then a copy-on-write clone). Four changes:

- `compiler/known_variants.zt` `thread_unwrap_or_defaults`, run after each `merge_straight_jumps` (passes 9, 12,
  15): `unwrap_or(o, d)` where `o` is a block parameter and every incoming edge passes a `make` becomes a new block
  parameter. Edges passing `Some(x)` / `Ok(x)` pass `x`; edges passing `None` / `Err(..)` pass `d` rebuilt in the
  source block, allowed when `d` and what it uses in the join are `int` / `float` / `bool` / `unit` / `make`. A
  parameter `o` left unused is removed, so the `Some` and the default `make` disappear. On the hit path of
  `m.get(k).unwrap_or(fresh())` nothing is allocated, and the map value is no longer shared with a `Some`, so the
  later `set_field` clones less often (`rt.clone` 3.7% -> 0.7%).
- `compiler/maps.zt` memoizes `map_find` along the dominator tree instead of per block, keyed by field paths
  (`field v0.0` read twice names the same map, `t.from` read twice the same key). A get-modify-put on one key
  probes once: `apply` went from five `map_find` calls to two.
- `rt.small_int_text` (0..9999999) is branchless: split into two 4-digit lanes (`* 0xD1B71759 >> 45`), divide
  lanes by 100 and then 10 with SWAR multiplies, count digits with six `cmp` / `cset`, add `'0'` to every byte and
  shift the leading zeros out. The loop exit used to mispredict when 4- and 5-digit ids alternated.
- `rt.concat` of two inline strings longer than 7 bytes together (at most 14) allocates 16 data bytes and writes
  two words instead of boxing both sides and calling `copy_bytes` twice. Once the digit loop was gone, the
  `copy_bytes` exits it had been training started to mispredict (5% -> 15%).

A/B in one container (hyperfine, old = 60105e9): ledger 0.286s -> 0.221s, json 0.435s -> 0.414s, report 0.263s
-> 0.250s; tokenize, word_freq, interp, sort_structs and binary_trees unchanged within noise. run.py: ledger
native 0.220s = 1.0x Rust (was 1.4x), wasm 0.352s; json 1.6x, report 0.9x Rust. Self-build 4.0s, unchanged.
`tests/native/unwrap_or_defaults.zt` covers map get-modify-put, `Option` from an `if` with a computed default,
and `Result`. `tests/native/small_int_text.zt` checks `to_str` against digit recursion at every power of ten and
along a geometric walk, plus inline-pair concats. Native golden 192/192 with and without `--no-opt`, wasm golden
192/192, fuzzer seeds 1..12 x 200 show no mismatch, bootstrap reaches stage2 == stage3.

## Pipeline baseline, 2026-11-19 (chains build every intermediate list)

`pipeline` measures what [pipeline fusion](../../docs/optimizations.md#deferred-pipeline-fusion) would buy. Each
chain (`orders.filter(f).map(g).sum()`, eight of them in a `for` over regions, plus `filter.filter.len`,
`map.filter.fold` on Int and Float) builds a list per stage in Zontan; Rust iterators and Python generators fuse.

| program | size | rust | native | wasm | python | native/rust | wasm/rust | python/rust | native peak |
|---|---|---|---|---|---|---|---|---|---|
| pipeline | 2000000 | 0.038s | 0.230s | 0.343s | 2.436s | 6.1x | 9.0x | 64.3x | 178 MB |

The same program with each chain rewritten by hand as its own `for` loop (same number of passes over `orders`,
same output) runs in 0.11s native (157 MB peak) against 0.22-0.24s for the chains: the intermediate lists are
half the run time. The rest (0.11s vs Rust 0.038s) is generating the 2M orders and the loops themselves.

## Pipeline fusion, 2026-11-19

[Pipeline fusion](../../docs/optimizations.md#pipeline-fusion) runs `filter`/`map` chains that end in `len`, `sum`
or `fold` as one loop. Every chain in `pipeline` but the revenue one is fused (its product and its sum can both
overflow, so fusing it could change which abort is reported).

| program | size | rust | native | wasm | python | native/rust | wasm/rust | python/rust | native peak |
|---|---|---|---|---|---|---|---|---|---|
| pipeline | 2000000 | 0.035s | 0.110s | 0.169s | 2.377s | 3.1x | 4.8x | 67.1x | 158 MB |

Native golden 204/204 with and without `--no-opt`, wasm-hosted golden 202/202, x86-64 golden 117/117, fuzzer seeds
1..5 x 200 show no mismatch, bootstrap reaches stage2 == stage3. Found on the way: a runtime call from an abort stub
loaded its arguments in order, so a value homed in `x1` was overwritten by the operator text before it was read
(`x * 4611686018427387` reported `x * <address>`); the stub now stages register arguments through `x9..`.

## Pipeline sum drain, 2026-11-19

The revenue chain (`filter(status).map(qty * price).sum()`) is now fused as well: the product and the sum can both
overflow, so on a sum overflow the fused loop drains the stages over the remaining elements before aborting, and a
later abort of the product is still reported first ([pipeline fusion](../../docs/optimizations.md#pipeline-fusion)).

| program | size | rust | native | wasm | native/rust | wasm/rust | native peak |
|---|---|---|---|---|---|---|---|
| pipeline | 2000000 | 0.034s | 0.100s | 0.153s | 2.9x | 4.5x | 138 MB |

`resources.zt` at 10M (same container): 0.63 -> 0.48s against Rust 0.18-0.21s (3.00x -> 2.67x), peak 738.5 ->
687.6 MB (1.93x -> 1.80x). New fixtures `abort_fused_drain_{map,sum,filter,effects}` cover the map abort after the
overflow, the overflow alone, a dividing filter, and a printing map. Native golden 211/211 with and without
`--no-opt` on Linux and on macOS, wasm-hosted golden 211/211, x86-64 golden 122/122, fuzzer seeds 1..5 x 200 show no
mismatch, bootstrap reaches stage2 == stage3.

## Exact size classes, 2026-11-19

The header's class byte is now 4 * log2 plus a quarter step, so classes are 16, 24, 32, 40, 48, 56, 64, 80, 96,
112, 128, 160, ... bytes (a 192-word table in the runtime gives the size of each). Fixed-size objects (structs,
variants, tuples, closures) take the smallest class that holds them; the class is computed by the compiler and
passed to a new `alloc_class` entry, which skips the size computation. `clone` computes the exact class at run
time. Lists and strings still ask `alloc` for a byte count that it rounds up to a power of two (class a multiple of
4), so every growth path still doubles. Large blocks start at class 80 (1 MB). Wasm does the same (`AllocClass`).

`resources.zt` (same container, Zontan / Rust, sizes as in performance-goals):

| program | peak before | peak after | zontan peak before | zontan peak after |
|---|---|---|---|---|
| pipeline (10M) | 1.80x | 1.60x | 687.6 MB | 611.4 MB |
| ledger | 1.35x | 1.19x | 265.2 MB | 233.9 MB |
| sort_structs | 1.12x | 0.94x | 146.0 MB | 123.1 MB |
| report | 1.04x | 0.95x | 164.5 MB | 150.1 MB |
| json | 0.76x | 0.68x | 358.5 MB | 319.7 MB |
| word_freq (10M) | 0.32x | 0.18x | 144.0 MB | 78.9 MB |

Self-build peak 198 -> 192 MB. A/B against the previous compiler (`zt-ab`, best of 7-11 in one container): pipeline
10M 0.550 -> 0.552s, json 0.508 -> 0.521s (noise, means 0.538 -> 0.533s), binary_trees 0.104 -> 0.098s, ledger
0.242 -> 0.224s; wasm pipeline 2M 0.178 -> 0.179s. hello grows by the table, 76 -> 77 KB. New fixture
`alloc_exact_classes` (struct clones, a closure with captures, a 200k-element list cloned and grown past 1 MB).
Native golden 212/212 with and without `--no-opt` on Linux and on macOS, wasm-hosted golden 212/212, x86-64 golden
123/123, fuzzer seeds 1..5 x 200 show no mismatch, bootstrap reaches stage2 == stage3.

## Branchless fused filters, 2026-11-19

A fused `filter` was a data-dependent branch (keep probability 1/8 to 1/2 in `pipeline`), so about 0.16 s of the
0.26 s spent in the fused loops were mispredicts; Rust uses `csel`. When every stage from the first filter on is
cheap (`may_misbehave` false, no `OMake`/`OList`/`OConcat`, only O(1) builtins) and the reduce is `len`, an Int or
Float `sum`, or a cheap `fold` with an Int/Bool/Float result, `selects_kept_items` in `compiler/pipelines.zt` runs
all stages unconditionally and ANDs the filters: `len` is `select(keep, total + 1, total)`, Int `sum` is
`total + select(keep, item, 0)`, Float `sum` is `total + select(keep, item, -0.0)` (`-0.0` is the exact additive
identity), `fold` is `select(keep, fold(total, item), total)`. Risky stages all sit before the first filter, so the
drain path for a sum overflow is unchanged.

Supporting pieces: new op `OAddOverflows` (`adds` + V flag, fused into the branch; xor-sign test on wasm), so
`checked_sum` is one test and one branch instead of a three-branch sign ladder; `fcsel` encoder in `arm64.zt`,
`FCsel` decode and translation in the x86-64 backend.

Profile of `pipeline` 10M before the change (same container, best of 5): generate 0.20 s (Rust 0.09 s), fused loops
0.26 s (Rust 0.09 s), whole 0.45 s (Rust 0.18 s).

| measurement | before | after |
|---|---|---|
| `zt-ab` pipeline 10M, best of 11 | 0.526 s | 0.389 s |
| `resources.zt` pipeline 10M, Zontan / Rust | 2.67x (0.45 s) | 1.83x (0.330 s vs 0.180 s) |
| peak, pipeline | 535.0 MB | 535.0 MB |
| self-build | 188 MB | 190 MB, 4.58 s |

Other sum/filter users, `zt-ab` against 8b8a709 (best of 11): ledger 0.184 -> 0.178 s, sort_structs 0.238 -> 0.240 s,
report 0.244 -> 0.246 s, json 0.452 -> 0.460 s (noise). The by_region loop is now about 0.95 ns per element, about
59 GB/s: memory bound. After: generate 28%, by_region 19.5%, `alloc_class` 9.5%, revenue 7.6% (still branchy,
`qty * price` can overflow), free and drop about 5%.

New fixtures `fused_selects` (-0.0, NaN and inf sums, a skipped element that would overflow, two filters + `len`,
Bool/Float/Int folds, captures, empty) and `abort_fused_select_drain` (risky map before a cheap filter, sum
overflow then a later mul overflow reports the mul, as unfused). Native golden 219/219 with and without `--no-opt`
on Linux and macOS, wasm-hosted golden 219/219, x86-64 golden 127/127, fuzzer seeds 1..5 x 200 on Linux and seed 1
on macOS show no mismatch, bootstrap stage2 == stage3 on both, `compiler/rt.zt` and arm64/x64_decode/bounds unit
tests pass.

## No tag word in structs and tuples, 2026-11-19

Structs and tuples have one shape, so the tag word after the header was dead. Their fields now start at +8
(`product_field` in `compiler/ir.zt`); enum variants keep the tag and lists the length at +8, with items from +16
(`variant_field`). `OField`, `OSetField` and `OTakeField` only ever address products, so neither backend needs a
type lookup to pick the offset. `ODropKeeping` entries carry their byte offset, keyed sort maps its field path
through `product_field`, and clone copies `product_words(fields)` words. An order in `pipeline` drops from 56 to 48
bytes.

`resources.zt` (same container, Zontan / Rust, sizes as in performance-goals):

| program | peak before | peak after | zontan peak before | zontan peak after |
|---|---|---|---|---|
| pipeline (10M) | 1.60x | 1.40x | 611.4 MB | 535.0 MB |
| ledger | 1.19x | 1.11x | 233.9 MB | 218.2 MB |
| sort_structs | 0.94x | 0.88x | 123.1 MB | 115.4 MB |
| tokenize | 1.07x | 1.03x | 113.7 MB | 109.6 MB |
| report | 0.95x | 0.93x | 150.1 MB | 146.2 MB |
| json | 0.68x | 0.67x | 319.7 MB | 317.7 MB |

Self-build peak 192 -> 188 MB. A/B against 4d19547 (`zt-ab`, best of 11 in one container): json 0.456 -> 0.453s,
pipeline 10M 0.472 -> 0.467s, ledger 0.200 -> 0.194s, sort_structs 0.260 -> 0.252s. New fixture `struct_layout`
(field update through `mut`, update of a shared struct, struct match, structs in enum payloads, an empty struct, a
map of structs, `sort_by` on a nested field). Native golden 217/217 with and without `--no-opt` on Linux and on
macOS, wasm-hosted golden 217/217, x86-64 golden 125/125, fuzzer seeds 1..5 x 200 show no
mismatch, bootstrap reaches stage2 == stage3 on Linux and macOS.

## HTTP baseline, 2026-11-19 (std.net step 3)

`http` is what an agent-written service client does all day: N JSON `POST`s over one keep-alive loopback
connection, each answered by a hand-written server in the same process (single thread, lockstep, so the request
and the response always fit the socket buffers). Every third response is chunked. The Rust and Python versions
write the same request bytes and parse responses the same way (no crates). There is no wasm column: wasm has no
sockets.

run.py times native inside the Linux container but Rust and Python on macOS, which is meaningless for a program
that is mostly syscalls, so both were timed by hand on the same OS (best of 3, size 100000):

| OS | rust | native | python | native/rust |
|---|---|---|---|---|
| Linux arm64 (Colima, `rust:alpine`) | 0.67s | 0.70s | - | 1.04x |
| macOS arm64 | 1.60s | 2.09s | 2.49s | 1.3x |

Each round trip is four syscalls (send, read, send, read); on macOS loopback they cost more than all the parsing.
The Zontan server side splits the head with `split` and `lower` per read; it is benchmark code, not library code.

## Concurrent server baseline, 2026-11-19 (std.task + serve)

`http_server` is the server side of an agent-written service: `serve` with 4 pre-forked worker processes, loaded by
4 client tasks (`spawn`) that each send N/4 JSON `POST`s over one keep-alive connection and checksum the
responses; the parent sums the checksums after `wait` and `stop`s the server. Rust uses 4 accepting threads and 4
client threads, Python `ThreadingHTTPServer` and `http.client` in threads. Timed by hand like `http` (best of 3,
size 40000):

| OS | rust | native | python | native/rust |
|---|---|---|---|---|
| Linux arm64 (Colima, `rust:alpine`, best of 5) | 0.15s | 0.08s | - | 0.53x |
| macOS arm64 | 0.318s | 0.322s | 4.44s | 1.01x |

On Linux the Rust threads (one process) are slower than the forked workers; not investigated.

The handler uses `read_request` + `write_response` since std.net step 4 (it parsed the head by hand before): same
checksum, macOS time unchanged (0.32s vs 0.33s).

Process-per-worker costs nothing once the workers are forked: each request is the same four syscalls as in Rust,
and forking 8 processes is under a millisecond of the run.

## Large blocks, 2026-11-19 (own mmap, munmap on free, mremap on growth)

Blocks of 1 MB and more (size class 20 and up) no longer come from the heap chunk and the class free lists: `alloc`
maps each one, `free` unmaps it, and a unique list that outgrows one in `push` or `+` is moved to the next class
with `mremap(MREMAP_MAYMOVE)` on Linux (arm64 and x86-64), which copies no bytes. macOS has no `mremap`, so it
keeps map-copy-unmap. Wasm is unchanged. Measured with `resources.zt` (same container, Zontan / Rust):

| program | time before | time after | peak before | peak after | zontan peak before | zontan peak after |
|---|---|---|---|---|---|---|
| pipeline (10M) | 3.11x | 3.00x | 2.20x | 1.93x | 840.1 MB | 738.5 MB |
| tokenize | 1.50x | 1.43x | 1.61x | 1.07x | 171.2 MB | 113.7 MB |
| sort_structs | 0.90x | 0.94x | 1.47x | 1.12x | 191.9 MB | 146.0 MB |
| ledger | 0.95x | 0.89x | 1.43x | 1.35x | 279.5 MB | 265.2 MB |

The compiler's self-build peak fell from 269 MB to 198 MB. pipeline stays over 1.5x because each of its 10M
orders is its own 64-byte block (16-byte header plus 40 bytes, rounded up to a power of two): 640 MB against Rust's
400 MB of inline structs. Native golden 207/207 with and without `--no-opt` on Linux and on macOS, x86-64 golden
118/118, fuzzer seeds 1..5 x 200 show no mismatch, bootstrap reaches stage2 == stage3.

## std.json baseline, 2026-11-19

`json_std` is `json` with the hand-written enum, renderer and parser replaced by `std.json` (`json_text`,
`parse_json`); it shares `json.rs` and `json.py` and prints the same line. macOS arm64, 200000 records, best of 3:

| program | time | peak |
|---|---|---|
| json (hand-written, `chars` parser) | 0.37s | 341 MB |
| json_std (`std.json`, byte parser, line/column errors, escapes) | 0.38s | 311 MB |

## Inline structs in lists, 2026-11-20

A struct or tuple of at most 8 scalar fields is stored by value in its list (`inline_words`, stride `words * 8`;
length at +8, items from +8). Index reads are views of the list slot, copied only when the list may change before
the last use (`elide_cross_block_views`, `item_copies` in `compiler/rc.zt`); `push(make S(..))` becomes
`push_fields` (`compiler/inline_items.zt`). Drop, COW unshare and concat need no per-item walk. Design:
[docs/inline-structs.md](../../docs/inline-structs.md).

`resources.zt` (same container, Zontan / Rust, sizes as in performance-goals; before = c98e73a's parent):

| program | time before | time after | peak before | peak after | zontan peak before | zontan peak after |
|---|---|---|---|---|---|---|
| pipeline (10M) | 1.83x | 1.54x | 1.40x | 1.00x | 535.0 MB | 382.5 MB |
| ledger | 0.89x | 1.04x | 1.11x | 1.12x | 218.2 MB | 218.9 MB |
| sort_structs | 0.94x | 0.88x | 0.88x | 0.88x | 115.4 MB | 115.4 MB |
| report | 0.90x | 0.81x | 0.93x | 0.93x | 146.2 MB | 146.2 MB |
| json | 1.17x | 1.25x | 0.67x | 0.67x | 317.7 MB | 317.7 MB |
| tokenize | 1.43x | 1.41x | 1.03x | 1.03x | 109.6 MB | 109.6 MB |

Time deltas outside pipeline are run-to-run noise of the single `resources.zt` pass: A/B (`zt_ab_batch.py`, same
container, pointer layout vs inline) gave ledger 0.90x, pipeline 0.85x and the rest equal. Geomeans over the 15
benches: time 0.80x, peak (benches above 5 MB) 0.72x. Self-build equal to the old compiler (5.99 s, 199 MB).

Verification on c98e73a: Linux golden 231 with and without `--no-opt`, fuzz seeds 1..5 x 200, bootstrap stage2 ==
stage3, Mac golden 232, x64 golden 138, wasm-hosted golden 226. Afterwards `tools/fuzz.sh` against the x86-64
build in an amd64 container (`tools/oracle_x64.sh`, seeds 1 and 2, 240 programs) and against the wasm-hosted
compiler (seeds 1 and 3, 220 programs) found no mismatch. `tools/leak_check.sh` (`tests/leak`): peak RSS is flat
from 1000 to 4000 rounds of `sort_by`, gather, item copies and a map of inline values.

## Streaming input, 2026-11-20

`read_lines(path)` (std.fs) and `read_lines()` / `read_all()` (std.io) read line streams through one 64 KiB buffer
per stream: `scan_byte` finds `\n` 8 bytes at a time, `ascii_range` picks the copy-only path for ASCII lines, other
lines are decoded lossily (U+FFFD per maximal invalid subpart). `read_file` sizes its buffer with `lseek` and sets
the length in place, so the file is held once. Design: [docs/bytes.md](../../docs/bytes.md) stage 1.

`resources.zt none --scenarios wordcount` (same container, wall / cpu / max RSS; `zt` reads stdin with
`read_line()`, `zt_file` loops `for line in read_lines(path)?`, `zt_read_file` and `zt_read_bytes` only call `read_file` and `read_bytes`):

| language | 200 MB | 2 GB |
|---|---|---|
| zt (stdin) | 0.71s / 0.69s / 12 MB | 7.40s / 7.39s / 12 MB |
| zt_file (`read_lines`) | 0.71s / 0.69s / 12 MB | 7.10s / 7.09s / 12 MB |
| Rust (stdin, `BufRead::lines`) | 0.99s / 0.98s / 12 MB | 11.31s / 11.30s / 12 MB |
| Go (stdin, `bufio.Scanner`) | 1.19s / 1.36s / 12 MB | 12.25s / 14.08s / 12 MB |
| zt_read_file (`read_file`) | 0.05s / 0.04s / 191 MB | 0.72s / 0.71s / 1907 MB |
| zt_read_bytes (`read_bytes`, `Bytes`) | 0.05s / 0.04s / 191 MB | 0.41s / 0.40s / 1907 MB |

All streaming versions sit at the container's 12 MB reading for both sizes; on macOS the Zontan streaming
versions peak at 4.6-4.8 MB for 200 MB. `read_file` used to peak at about 2x the file (doubling buffer plus final
copy); it is now 1x. Stdin `read_line()` is unchanged in time (Mac 0.68 -> 0.66 s at 200 MB).

## File writers, 2026-11-20

`create(path)` returns a `File` that buffers 64 KiB; `write`, `write_bytes` and `close` go through it, a dropped
`File` is flushed and closed, and the open files are flushed on every way out. Design: [docs/bytes.md](../../docs/bytes.md)
stage 4. `rt.copy_bytes` now copies 8 bytes per step, and line streams test ASCII once per buffer.

`resources.zt none --scenarios copy` (same container, wall / cpu / max RSS; `bench/perf/copy`: `read_lines` +
`write(out, line + "\n")`, Rust `BufRead::lines` + `BufWriter`, Go `bufio.Scanner` + `bufio.Writer`):

| language | 200 MB | 2 GB | same size |
|---|---|---|---|
| zt | 0.24s / 0.23s / 12 MB | 2.44s / 2.31s / 12 MB | yes |
| Rust | 0.37s / 0.36s / 12 MB | 3.76s / 3.66s / 12 MB | yes |
| Go | 0.18s / 0.19s / 12 MB | 1.77s / 1.88s / 12 MB | yes |

Before the two runtime changes Zontan took 3.45 s at 2 GB. Go stays 1.38x ahead (target 1.1x): per line Zontan copies
the line out of the read buffer, again for `+ "\n"` and again into the write buffer. Same run, wordcount 2 GB: stdin
6.80 s, `read_lines(path)` 6.85 s (was 7.10 s), `read_file` 0.42 s (was 0.72 s), `read_bytes` 0.35 s (was 0.41 s).

## run_loop and run_capture (std.process, 2026-11-20)

`run_loop` starts `true` N times with `run("true", [])` / `exec.Command("true").Output()` / `Command::new("true").output()`
with 0 or 200 MB of live strings in the parent; `run_capture` captures `cat` of a 100 MB file. Linux arm64 container,
`bin/zontan run bench/perf/resources.zt none --scenarios run_loop,run_capture --skip-selfbuild`, best of 3.

| language | us per run, 0 MB heap (wall / cpu) | us per run, 200 MB heap (wall / cpu) | peak MB at 200 MB |
|---|---|---|---|
| Zontan | 197 / 198 | 1035 / 1043 | 220 |
| Rust | 169 / 167 | 158 / 170 | 219 |
| Go | 219 / 280 | 206 / 276 | 190 |

| language | capture 100 MB (wall / cpu / max RSS) |
|---|---|
| Zontan | 0.11 s / 0.09 s / 128 MB |
| Rust | 0.07 s / 0.07 s / 96 MB |
| Go | 0.13 s / 0.16 s / 259 MB |

Goal 4 gap 7 step 1 (2026-11-23): `run` starts with vfork on Linux arm64 and `posix_spawn` on macOS
([process](../../docs/process.md) §8). Same command, best of 3; macOS by hand, best of 5, `true` 1000 times:

| language | us per run, 0 MB heap (wall / cpu) | us per run, 200 MB heap (wall / cpu) | peak MB at 200 MB |
|---|---|---|---|
| Zontan | 170 / 166 | 165 / 173 | 221 |
| Rust | 172 / 168 | 151 / 163 | 219 |
| Go | 215 / 276 | 198 / 270 | 190 |
| Zontan macOS (was 1017 / 1427) | 767 | 781 | |
| Rust / Go macOS | 1013 / 1163 | 947 / 1256 | |

Targets of docs/process.md section 7 are met (0.90x Go and 1.17x Rust per run; 0.85x Go time, 0.49x Go peak). With a 200 MB
heap `run` costs 5x Go and 6.5x Rust because `fork` copies the page tables; the option is the `CLONE_VM | CLONE_VFORK`
start of section 8, not implemented.

## encode (std.crypto stage 1, 2026-11-20)

`bench/perf/encode <file>`: `hex`, `from_hex`, `base64` and `from_base64` of 256 MB of random bytes already in memory,
each timed inside the program, then both round trips checked; Go uses `encoding/hex` and `encoding/base64`
(`StdEncoding`). Kernels from `compiler/rt.zt` (hex 8 bytes per step without a table, base64 6 bytes per step through
tables). Best of 3, seconds. macOS on the M4 Pro (`nice -n 10`); Linux arm64 container with
`bin/zontan run bench/perf/resources.zt none --scenarios encode --langs zt,go --skip-selfbuild`.

| | hex | from_hex | base64 | from_base64 | peak MB |
|---|---|---|---|---|---|
| Zontan macOS | 0.073 | 0.101 | 0.069 | 0.088 | |
| Go macOS | 0.196 | 0.162 | 0.109 | 0.087 | |
| Zontan container | 0.104 | 0.114 | 0.094 | 0.102 | 1625 |
| Go container | 0.263 | 0.173 | 0.139 | 0.104 | 2145 |

Every target of docs/crypto.md section 7 (<= 1.2x Go) is met: 0.37x / 0.62x / 0.63x / 1.01x Go on macOS, 0.40x /
0.66x / 0.68x / 0.98x in the container.

## hash and hmac (std.crypto stage 2, 2026-11-21)

`bench/perf/hash <algorithm> <file> [--stream]` and `bench/perf/hmac <file>` (Zontan and Go, same CLI and output): one
digest of 256 MB of random bytes read whole (timed after reading), `sha256` through `read_chunks` / `io.Copy` including the
reading, and 1,000,000 digests of a 64-byte message (the first 8 bytes of the empty digest plus 56 ASCII characters; the
HMAC one is the first 64 bytes of the file with a 32-byte key). Zontan runs the arm64 kernels of
`compiler/hash_kernels.zt` (one call per digest, the final padding built on the stack).
Seconds; the last two columns are nanoseconds per call. Container: `bin/zontan run bench/perf/resources.zt none --scenarios hash --langs zt,go --skip-selfbuild`
(best of 3).

| | md5 | sha1 | sha256 | sha512 | sha256 streamed | hmac_sha256 | sha256 64 B | hmac 64 B |
|---|---|---|---|---|---|---|---|---|
| Zontan macOS | 0.291 | 0.083 | 0.085 | 0.153 | 0.115 | 0.083 | 33 | 249 |
| Go macOS | 0.299 | 0.083 | 0.082 | 0.150 | 0.104 | 0.084 | 75 | 234 |
| Zontan container | 0.286 | 0.083 | 0.084 | 0.150 | 0.121 | 0.081 | 40 | 242 |
| Go container | 0.295 | 0.080 | 0.081 | 0.145 | 0.108 | 0.081 | 100 | 283 |

Every target of docs/crypto.md section 7 (<= 1.2x Go) is met: 0.97x-1.06x Go on the 256 MB digests in both places, the
streamed file 1.1x (macOS) and 1.12x (container), 64-byte `sha256` 0.44x / 0.40x, 64-byte HMAC 1.06x / 0.85x. Peak
memory: 257 MB against Go's 519 MB for the whole-file runs (the file itself against two copies); streaming a file
stays flat (under 1 MB against Go's 7 MB).

## tls_crypto (TLS T1, 2026-11-21)

`ZONTAN_TLS_BENCH=256 bin/zontan test std.tls_crypto` (the gated last test of the internal module) against
`bench/perf/tls`. `sh bench/perf/tls/build.sh <dir>` copies x/crypto's `chacha20`, `chacha20poly1305`,
`internal/poly1305` and `internal/alias` out of `GOROOT/src/vendor` into a module and builds `tls` and `tls_purego`
(`-tags purego`), which run with the same variable. Both programs time each call inside the program. They seal 256 MB of
zero bytes that were never touched (key 00..0f, nonce 00..0b, no additional data) and then open into a fresh output.
X25519 is 2,000 calls in a row. Go also prints an open in place (`Open(sealed[:0], ...)`), which skips the page faults
of a fresh output. Zontan's AES-GCM runs the arm64 kernels of `compiler/gcm_kernels.zt`; ChaCha20-Poly1305 and X25519
run the ported reference code. macOS: best of 3 on the M4 Pro under `nice -n 10`. Container:
`bin/zontan run bench/perf/resources.zt none --scenarios tls --langs zt,go --skip-selfbuild` (best of 3). Milliseconds, except
X25519 in microseconds per call.

| | AES-128-GCM seal | open | open in place | ChaCha20-Poly1305 seal | open | X25519 | peak MB |
|---|---|---|---|---|---|---|---|
| Zontan macOS | 48.1 | 38.1 | - | 1901.2 | 1891.3 | 160 | |
| Go macOS | 50.5 | 39.5 | 23.8 | 205.4 | 186.1 | 21 | |
| Go purego macOS | 1273.0 | 1265.7 | 1245.3 | 301.5 | 289.7 | 21 | |
| Zontan container | 69.4 | 53.6 | - | 1995.9 | 1971.5 | 171 | 515 |
| Go container | 77.6 | 58.8 | 26.0 | 226.8 | 198.9 | 23 | 775 |
| Go purego container | 1359.6 | 1346.5 | 1316.0 | 332.5 | 302.9 | 22 | 775 |

The AES-GCM targets (crypto §11, at most 1.2x Go) are met in both places:

| Place | Seal | Open |
|---|---|---|
| macOS | 0.95x Go | 0.96x Go |
| Container | 0.89x Go | 0.91x Go |

Before the bench kept `sealed` alive, Zontan's open was 52 ms. A closure takes its argument owned, so the 256 MB input
was freed inside the timed call.

ChaCha20-Poly1305 and X25519 run the 1:1 ports of x/crypto and fiat-crypto with today's codegen. Their targets moved
to stage P1 ([port limits](../../docs/port-limits.md)):

| | Measured (macOS) | Ratio to Go | Target |
|---|---|---|---|
| ChaCha20-Poly1305 | 141 MB/s | 9.3x Go, 6.3x Go purego | at least 500 MB/s |
| X25519 | 160 us | 7.6x Go | at most 66 us |

## tls_crypto after stage P1 (2026-11-22)

Branch `p1` merged with main (682986f), same programs and commands as above. Stage P1 changed codegen only (bit
builtins in place, immediates, a word and carry pass, register allocation, nested inlining,
[port limits](../../docs/port-limits.md) §1); the ported ChaCha20, Poly1305 and X25519 sources are unchanged.
macOS: best of 3 under `nice -n 10`, Go rows from the T1 table above (same machine and Go). Container: two runs of
`resources.zt`, best of 3 each.

| | AES-128-GCM seal | open | ChaCha20-Poly1305 seal | open | X25519 us | peak MB |
|---|---|---|---|---|---|---|
| Zontan macOS | 46.2 | 35.1 | 520.8 | 523.6 | 30 | |
| Zontan container, run 1 | 72.3 | 53.1 | 552.1 | 539.6 | 31 | 514 |
| Zontan container, run 2 | 73.3 | 52.9 | 542.2 | 532.2 | 31 | 514 |
| Go container | 77.8 | 55.5 | 226.9 | 192.4 | 22 | 775 |
| Go purego container | 1370.4 | 1346.3 | 338.7 | 304.4 | 22 | 775 |

On macOS ChaCha20 alone takes 462 ms of the 521 ms seal and Poly1305 alone 66 ms.

| | Before P1 (macOS) | macOS | Container | Target |
|---|---|---|---|---|
| ChaCha20-Poly1305 seal | 141 MB/s | 515 MB/s (2.5x Go) | 486-495 MB/s (2.4x Go, 1.6x Go purego) | at least 500 MB/s |
| X25519 | 160 us | 30 us (1.4x Go) | 31 us (1.4x Go) | at most 66 us |

The macOS targets are met. In the container X25519 is met, but seal is 1-3% under 500 MB/s across two runs. Open
reaches 497-504 MB/s. Go is also 5-10% slower there than on macOS.

## tls_crypto signature verification (TLS T2, 2026-11-22)

Branch `tls2` at 52bd94c. The gated bench (`ZONTAN_TLS_BENCH=1 bin/zontan test std.tls_crypto`) verifies tcId 1 of
`rsa_signature_2048_sha256`, `rsa_signature_4096_sha256`, `rsa_pss_2048_sha256_mgf1_32` and the
`ecdsa_secp{256r1_sha256,384r1_sha384,521r1_sha512}_p1363` Wycheproof files (2,000 / 400 / 2,000 / 1,000 / 200 /
100 calls after one first call); `bench/perf/tls/tls.go` verifies the same hex inputs with `rsa.VerifyPKCS1v15`,
`rsa.VerifyPSS` (`PSSSaltLengthEqualsHash`) and `ecdsa.Verify`, so no signing touches Go's generator tables before
its first ECDSA call. macOS: the M4 Pro under `nice -n 10`. Container: `bin/zontan run bench/perf/resources.zt none
--scenarios tls --langs zt,go --skip-selfbuild`. Microseconds per verify.

| | RSA-2048 PKCS#1 v1.5 | RSA-4096 | RSA-2048 PSS | P-256 | P-384 | P-521 | P-256 first | P-384 first | P-521 first |
|---|---|---|---|---|---|---|---|---|---|
| Zontan macOS | 50 | 173 | 50 | 376 | 1376 | 3573 | | | |
| Go macOS | 23 | 111 | 23 | 42 | 359 | 958 | | 1280 | 3372 |
| Go purego macOS | 28 | 109 | 27 | 113 | 355 | 954 | | 1144 | 3084 |
| Zontan container | 46 | 160 | 46 | 347 | 1295 | 3223 | 445 | 1279 | 3143 |
| Go container | 22 | 103 | 22 | 34 | 327 | 864 | 40 | 1246 | 3140 |
| Go purego container | 26 | 102 | 27 | 107 | 325 | 854 | 129 | 1123 | 2916 |

| Target (crypto §11) | Container | Verdict |
|---|---|---|
| RSA-2048 verify <= 3x Go | 2.1x (PKCS#1 v1.5 and PSS) | met |
| ECDSA P-256 verify <= 3x Go | 10.2x Go, 3.2x Go purego | missed |
| ECDSA P-384 verify <= 1.2x Go | 4.0x steady; 1.03x Go's first call | missed |
| P-521 recorded | 3.7x | - |

Profile (container, `perf record -e cycles:u --call-graph fp`): about 40% of a P-256 or P-384 verify decodes the
curve constant B on every point addition and doubling (Go's `sync.OnceValue`, not ported); a probe with B as a
literal gives P-256 340 -> 205 us and P-384 1230 -> 697 us on macOS. Of the rest, P-256 spends 30% in the allocator
and reference counts (fiat element structs returned in heap blocks), 21% in field multiply and square and 18% in
the bigmod `Exp` inverse; P-384 spends 54% in field multiply and square and 44% of the verify in `[u1]G`, computed
by `ScalarMult` on the generator where Go uses its lazy table (Go: `ScalarMult` 223 us, `ScalarBaseMult` 69 us).
Breakdown and levers in [port limits](../../docs/port-limits.md) §1 "Signature verification".

Stage S2 baselines (2026-11-22, [ECDSA note](../../docs/notes/ecdsa-verify.md) §4) add two ceilings, recorded and
never gated: `bench/perf/ecdsa_rust` verifies the same three samples with RustCrypto's `p256`/`p384`/`p521` 0.13
(`cargo build --release` there, then `target/release/ecdsa_rust`; crates fetched at build time, `Cargo.lock`
committed), and `openssl speed ecdsap256 ecdsap384 ecdsap521`.

## std.tls_ec ECDSA verification (sources S2, 2026-11-23)

Branch `ec` at 336202d. The gated bench (`ZONTAN_TLS_BENCH=1 bin/zontan test std.tls_ec`) verifies tcId 1 of the
three `ecdsa_secp*_p1363` Wycheproof files (1,000 / 200 / 100 calls after one first call); `bench/perf/tls/tls.go` is
unchanged; `bin/zontan run bench/perf/resources.zt none --scenarios tls --langs zt,go --skip-selfbuild` runs both in the
container. Microseconds per verify, best of 3.

| | P-256 | P-384 | P-521 | P-256 first | P-384 first | P-521 first |
|---|---|---|---|---|---|---|
| Zontan macOS | 57 | 173 | 340 | | | |
| Go macOS | 34 | 319 | 846 | | | |
| Go purego macOS | 107 | 321 | 838 | | | |
| Zontan container | 59 | 181 | 365 | 77 | 213 | 429 |
| Go container | 34 | 329 | 870 | 39 | 1199 | 3162 |
| Go purego container | 108 | 327 | 869 | | | |

| Bar | Result | Verdict |
|---|---|---|
| P-256 <= 1.0x Go purego | 0.53-0.55x (1.68-1.74x Go's assembly, recorded) | met |
| P-384 <= 1.0x Go | 0.54-0.55x | met |
| P-521 <= 1.0x Go | 0.40-0.42x | met |
| Code and tables, stripped arm64, below the port's 1,066,016 bytes | 352,832 macOS, 383,368 linux-arm64 | met |
| `build std.tls_x509 --test` below main's | 0.544-0.546 s against 0.548-0.560 s | met |

Against the T2 port the same samples were 376 / 1376 / 3573 us on macOS. Details: [ECDSA note](../../docs/notes/ecdsa-verify.md) §8.

## Zontan, Rust and Go, 2026-11-21 (direction analysis)

main at f90e623, linux/arm64 container on the M4 Pro (Colima), `nice -n 10 bin/zontan run bench/perf/resources.zt --runs 3
--scenarios fanout,server,parallel,burst,spawn_heap --skip-selfbuild`. `rust` is musl static, `rust gnu` glibc
dynamic, `fast rust` the faster of the two. Against the fastest of Rust musl, Rust glibc and Go the time geomean over
the 17 programs is 1.07x (CPU 1.06x); over 1.25x: http_server, pipeline, tokenize, json_std, http, json. Read in
[direction](../../docs/direction.md) section 5.

### Time (best wall)

| program | zontan | rust | rust gnu | go | zt/rs | zt/fast rust | zt/go |
|---|---|---|---|---|---|---|---|
| nbody | 0.229s | 0.227s | 0.226s | 0.304s | 1.01x | 1.01x | 0.75x |
| binary_trees | 0.094s | 0.486s | 0.295s | 0.377s | 0.19x | 0.32x | 0.25x |
| fannkuch | 0.145s | 0.140s | 0.157s | 0.130s | 1.04x | 1.04x | 1.12x |
| spectral_norm | 0.217s | 0.215s | 0.209s | 0.289s | 1.01x | 1.04x | 0.75x |
| word_freq | 0.249s | 0.416s | 0.441s | 0.556s | 0.60x | 0.60x | 0.45x |
| interp | 0.340s | 0.680s | 0.407s | 0.409s | 0.50x | 0.84x | 0.83x |
| tokenize | 0.268s | 0.192s | 0.163s | 0.330s | 1.39x | 1.64x | 0.81x |
| sort_structs | 0.247s | 0.280s | 0.336s | 0.746s | 0.88x | 0.88x | 0.33x |
| grid | 0.237s | 0.376s | 0.192s | 0.351s | 0.63x | 1.23x | 0.68x |
| json | 0.456s | 0.357s | 0.257s | 0.344s | 1.28x | 1.77x | 1.33x |
| json_std | 0.450s | 0.357s | 0.261s | 0.347s | 1.26x | 1.72x | 1.30x |
| ledger | 0.175s | 0.221s | 0.221s | 0.268s | 0.79x | 0.79x | 0.65x |
| report | 0.239s | 0.278s | 0.217s | 0.331s | 0.86x | 1.10x | 0.72x |
| pipeline | 0.291s | 0.191s | 0.190s | 0.430s | 1.52x | 1.53x | 0.68x |
| group_by | 0.242s | 0.346s | 0.245s | 0.454s | 0.70x | 0.99x | 0.53x |
| http | 0.641s | 0.714s | 0.366s | 1.786s | 0.90x | 1.75x | 0.36x |
| http_server | 0.088s | 0.157s | 0.065s | 0.262s | 0.56x | 1.35x | 0.34x |
| hello | 0.001s | 0.000s | 0.001s | 0.001s | 1.09x | 1.09x | 0.61x |
| spawn | 0.116s | 0.088s | 0.087s | 0.001s | 1.33x | 1.33x | 90.19x |
| **geomean** | | | | | 0.84x | 1.08x | 0.82x |

### CPU time (cgroup, best)

| program | zontan | rust | rust gnu | go | zt/rs | zt/fast rust | zt/go |
|---|---|---|---|---|---|---|---|
| nbody | 0.226s | 0.225s | 0.225s | 0.303s | 1.01x | 1.01x | 0.74x |
| binary_trees | 0.091s | 0.483s | 0.290s | 0.623s | 0.19x | 0.31x | 0.15x |
| fannkuch | 0.139s | 0.137s | 0.154s | 0.128s | 1.01x | 1.01x | 1.09x |
| spectral_norm | 0.210s | 0.207s | 0.207s | 0.287s | 1.01x | 1.02x | 0.73x |
| word_freq | 0.245s | 0.413s | 0.431s | 0.638s | 0.59x | 0.59x | 0.38x |
| interp | 0.338s | 0.661s | 0.404s | 0.414s | 0.51x | 0.84x | 0.81x |
| tokenize | 0.258s | 0.187s | 0.159s | 0.471s | 1.38x | 1.63x | 0.55x |
| sort_structs | 0.240s | 0.278s | 0.334s | 0.767s | 0.86x | 0.86x | 0.31x |
| grid | 0.228s | 0.371s | 0.179s | 0.350s | 0.62x | 1.27x | 0.65x |
| json | 0.447s | 0.353s | 0.257s | 0.539s | 1.26x | 1.74x | 0.83x |
| json_std | 0.444s | 0.357s | 0.259s | 0.550s | 1.24x | 1.72x | 0.81x |
| ledger | 0.167s | 0.218s | 0.218s | 0.301s | 0.76x | 0.76x | 0.55x |
| report | 0.234s | 0.278s | 0.216s | 0.365s | 0.84x | 1.08x | 0.64x |
| pipeline | 0.282s | 0.191s | 0.190s | 0.426s | 1.48x | 1.49x | 0.66x |
| group_by | 0.237s | 0.341s | 0.244s | 0.510s | 0.70x | 0.97x | 0.47x |
| http | 0.640s | 0.704s | 0.357s | 1.961s | 0.91x | 1.79x | 0.33x |
| http_server | 0.280s | 0.551s | 0.222s | 0.710s | 0.51x | 1.26x | 0.39x |
| hello | 0.000s | 0.000s | 0.000s | 0.001s | 0.74x | 0.74x | 0.32x |
| spawn | 0.133s | 0.079s | 0.080s | 0.001s | 1.69x | 1.69x | 113.11x |
| **geomean** | | | | | 0.83x | 1.06x | 0.70x |

### Peak memory (cgroup memory.peak, MB; geomean over benches > 5 MB)

| program | zontan | rust | rust gnu | go | zt/rs | zt/fast rust | zt/go |
|---|---|---|---|---|---|---|---|
| nbody | 0.5 | 0.5 | 0.5 | 1.8 | 1.05x | 1.05x | 0.30x |
| binary_trees | 8.4 | 17.7 | 16.4 | 19.7 | 0.47x | 0.51x | 0.42x |
| fannkuch | 0.3 | 0.3 | 0.5 | 1.5 | 1.01x | 1.01x | 0.22x |
| spectral_norm | 0.5 | 0.4 | 0.5 | 2.3 | 1.23x | 1.23x | 0.23x |
| word_freq | 79.4 | 446.3 | 575.9 | 510.6 | 0.18x | 0.18x | 0.16x |
| interp | 0.4 | 1.2 | 0.5 | 7.2 | 0.34x | 0.77x | 0.05x |
| tokenize | 110.1 | 106.5 | 106.8 | 224.1 | 1.03x | 1.03x | 0.49x |
| sort_structs | 116.0 | 131.2 | 158.9 | 115.6 | 0.88x | 0.88x | 1.00x |
| grid | 438.9 | 440.3 | 413.1 | 1091.1 | 1.00x | 1.06x | 0.40x |
| json | 318.5 | 472.8 | 498.6 | 336.9 | 0.67x | 0.67x | 0.95x |
| json_std | 253.6 | 472.7 | 498.6 | 335.9 | 0.54x | 0.54x | 0.76x |
| ledger | 219.6 | 196.1 | 248.2 | 194.5 | 1.12x | 1.12x | 1.13x |
| report | 146.7 | 158.0 | 160.3 | 179.7 | 0.93x | 0.93x | 0.82x |
| pipeline | 383.5 | 382.5 | 382.5 | 384.5 | 1.00x | 1.00x | 1.00x |
| group_by | 117.3 | 128.4 | 124.7 | 164.9 | 0.91x | 0.94x | 0.71x |
| http | 0.4 | 1.2 | 0.5 | 7.9 | 0.32x | 0.72x | 0.05x |
| http_server | 2.0 | 1.8 | 1.8 | 8.5 | 1.08x | 1.08x | 0.23x |
| hello | 0.3 | 0.3 | 0.3 | 1.5 | 1.00x | 1.00x | 0.18x |
| spawn | 11.9 | 4.1 | 5.6 | 1.8 | 2.90x | 2.90x | 6.73x |
| **geomean** | | | | | 0.72x | 0.73x | 0.63x |

### Binary size (KB, stripped in parentheses) and compile

| program | zontan | rust | rust gnu | go | zontan build | rustc | go build | build peak zt/rs/go MB |
|---|---|---|---|---|---|---|---|---|
| nbody | 80 (60) | 4763 (452) | 4543 (389) | 2352 (1580) | 0.04s | 0.47s | 1.74s | 15/250/315 |
| binary_trees | 81 (59) | 4759 (452) | 4475 (325) | 2354 (1580) | 0.04s | 0.12s | 0.08s | 15/73/38 |
| fannkuch | 81 (58) | 4759 (452) | 4475 (325) | 2355 (1580) | 0.05s | 0.13s | 0.08s | 15/73/39 |
| spectral_norm | 81 (60) | 4763 (452) | 4543 (389) | 2350 (1580) | 0.04s | 0.13s | 0.08s | 15/72/38 |
| word_freq | 145 (67) | 4773 (452) | 4553 (389) | 2360 (1580) | 0.04s | 0.17s | 0.08s | 16/86/38 |
| interp | 83 (63) | 4759 (452) | 4476 (325) | 2352 (1580) | 0.04s | 0.14s | 0.08s | 15/72/38 |
| tokenize | 145 (73) | 4771 (452) | 4551 (389) | 2352 (1580) | 0.05s | 0.18s | 0.08s | 16/78/37 |
| sort_structs | 146 (64) | 4766 (452) | 4546 (389) | 2358 (1580) | 0.04s | 0.17s | 0.08s | 16/78/36 |
| grid | 81 (62) | 4759 (452) | 4476 (325) | 2351 (1580) | 0.04s | 0.15s | 0.08s | 15/72/37 |
| json | 151 (102) | 4768 (452) | 4549 (389) | 2441 (1644) | 0.07s | 0.21s | 0.12s | 16/83/42 |
| json_std | 225 (136) | 4769 (452) | 4549 (389) | 2441 (1644) | 0.09s | 0.21s | 0.09s | 18/83/35 |
| ledger | 147 (75) | 4777 (452) | 4557 (389) | 2365 (1580) | 0.04s | 0.21s | 0.08s | 15/83/36 |
| report | 147 (80) | 4774 (452) | 4554 (389) | 2374 (1580) | 0.05s | 0.18s | 0.09s | 16/80/39 |
| pipeline | 82 (64) | 4764 (452) | 4544 (389) | 2351 (1580) | 0.04s | 0.16s | 0.08s | 15/75/37 |
| group_by | 145 (66) | 4776 (452) | 4557 (389) | 2373 (1580) | 0.05s | 0.18s | 0.08s | 15/83/38 |
| http | 224 (164) | 4887 (516) | 4554 (389) | 5293 (3598) | 0.07s | 0.29s | 2.25s | 18/83/324 |
| http_server | 294 (193) | 4913 (516) | 4572 (389) | 8240 (5675) | 0.08s | 0.22s | 0.20s | 19/80/72 |
| hello | 78 (49) | 4689 (388) | 4470 (325) | 2275 (1515) | 0.04s | 0.08s | 0.06s | 14/63/35 |
| spawn | 147 (66) | 4780 (452) | 4555 (389) | 2350 (1580) | 0.03s | 0.15s | 0.08s | 16/71/38 |

startup zt: 0.096 ms wall, 0.083 ms cpu per hello run
startup rs: 0.106 ms wall, 0.096 ms cpu per hello run
startup gnu: 0.223 ms wall, 0.201 ms cpu per hello run
startup go: 0.453 ms wall, 0.543 ms cpu per hello run

### fanout: 1000 concurrent GETs, backend answers after 50 ms (wall / cpu / total peak)

| language | result | output |
|---|---|---|
| zt | 0.12s / 0.20s cpu / 142 MB | 1000 395925459 |
| rs | 0.09s / 0.08s cpu / 38 MB | 1000 395925459 |
| go | 0.11s / 0.07s cpu / 38 MB | 1000 395925459 |

### server: 1000 keep-alive connections, wrk 10 s, server on 2 cores

| language | requests/s | p50 ms | p99 ms | socket errors | cpu us/request | idle MB | 1000 idle conns MB | peak MB |
|---|---|---|---|---|---|---|---|---|
| zt | 295288 | 3.23 | 6.83 | 796 | 6.8 | 104.9 | 128.3 | 133 |
| rs | 276718 | 3.21 | 238.15 | 0 | 7.2 | 0.3 | 97.7 | 102 |
| go | 235467 | 4.03 | 8.42 | 1000 | 7.9 | 1.2 | 22.9 | 40 |

### parallel: Collatz steps over 1..n in chunks (wall / cpu / peak)

| language | sum 1 | sum 4 | speedup | list 1 | list 4 | speedup | list - sum at 4 |
|---|---|---|---|---|---|---|---|
| zt | 0.95s / 0.94s cpu / 1 MB | 0.27s / 1.00s cpu / 1 MB | 3.52x | 1.07s / 1.06s cpu / 63 MB | 0.33s / 1.12s cpu / 63 MB | 3.22x | 0.06s |
| rs | 0.42s / 0.41s cpu / 1 MB | 0.13s / 0.45s cpu / 1 MB | 3.29x | 0.44s / 0.43s cpu / 62 MB | 0.14s / 0.47s cpu / 39 MB | 3.11x | 0.01s |
| go | 0.62s / 0.61s cpu / 2 MB | 0.19s / 0.66s cpu / 2 MB | 3.33x | 0.64s / 0.64s cpu / 63 MB | 0.21s / 0.69s cpu / 119 MB | 3.03x | 0.03s |

### burst: 5 rounds of 1M strings + map, then idle (RSS in MB)

| language | peak (VmHWM) | RSS after rounds | RSS 1 s later | output |
|---|---|---|---|---|
| zt | 102 | 63 | 63 | 126926950 true |
| rs | 149 | 2 | 2 | 126926950 true |
| go | 185 | 152 | 152 | 126926950 true |

### spawn_heap: spawn + wait of a trivial task with a live heap

| language | us per spawn, 0 MB heap (wall / cpu) | us per spawn, 200 MB heap (wall / cpu) | peak MB at 200 MB, 2000 spawns |
|---|---|---|---|
| zt | 62 / 70 | 950 / 951 | 220 |
| rs | 47 / 40 | 45 / 43 | 218 |
| go | 0 / 0 | -2 / -4 | 187 |

## Zontan, C/C++, Rust and Go, 2026-11-21 (goal 4 baselines)

main at e65ea09 plus the C/C++ ports, linux/arm64 container on the M4 Pro (Colima), image with Debian clang 19.1.7,
`nice -n 10 bin/zontan run bench/perf/resources.zt --runs 3 --scenarios fanout,server,parallel,burst,spawn_heap,wordcount,copy
--skip-selfbuild`. New columns: `c` is clang -O2 against glibc (dynamic), `c static` the same with `-static`; C for
the scalar programs (`.c`), C++20 with the STL for programs with strings, maps or sorting (`.cpp`). `best` is the
fastest of c, c static, rust (musl), rust gnu and go. Ceiling columns use `-mcpu=apple-m4` and `target-cpu=apple-m4`
because `native` resolves to a generic CPU inside the VM. Geomeans are over the 17 programs (hello and spawn have their
own lines). Read in [goals](../../docs/goals.md#goal-4-faster-than-cc-rust-and-go).

How the ports were written: same algorithm, data structures and output as the Rust program, std (and POSIX sockets)
only, the form an experienced engineer writes first, no tuning flags or pragmas. Mapping: `Vec` -> `std::vector` or a
realloc'd array, `HashMap` -> `std::unordered_map`, `BTreeMap` -> `std::map`, `String` -> `std::string`, stable sorts ->
`std::stable_sort`, threads -> `std::thread`/pthreads, wrapping arithmetic -> unsigned types. Outputs equal Rust's
byte for byte except nbody and spectral_norm, whose last digits differ because clang contracts `a * b + c` into fused
multiply-adds by default (within the harness's 1e-9). Judgment calls: `wordcount.cpp` reads with POSIX `getline`
(libc++ `std::cin` was 10x slower on macOS); `http.cpp` finds the status line and matches headers without allocating,
which is how C++ code without a `split` reads; `fanout.cpp` sends each request in one `write` (Rust's `write!` makes
about five); `ledger.cpp` uses `accounts[key]`, which copies the key only on insert (Rust's `entry(key.clone())`
clones every time); `grid.c` allocates rows with `calloc` (Rust clones a zero row).

### Time (best wall)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 0.248s | 0.315s | 0.307s | 0.249s | 0.250s | 0.322s | 0.249s (rust) | 1.00x | 0.81x | 1.00x | 0.77x |
| binary_trees | 0.103s | 0.281s | 0.287s | 0.538s | 0.302s | 0.435s | 0.281s (c) | 0.37x | 0.37x | 0.34x | 0.24x |
| fannkuch | 0.151s | 0.141s | 0.140s | 0.149s | 0.166s | 0.139s | 0.139s (go) | 1.09x | 1.08x | 1.01x | 1.09x |
| spectral_norm | 0.219s | 0.265s | 0.267s | 0.223s | 0.220s | 0.304s | 0.220s (rust gnu) | 0.99x | 0.83x | 0.99x | 0.72x |
| word_freq | 0.273s | 0.592s | 0.592s | 0.468s | 0.473s | 0.605s | 0.468s (rust) | 0.58x | 0.46x | 0.58x | 0.45x |
| interp | 0.371s | 0.427s | 0.421s | 0.748s | 0.437s | 0.432s | 0.421s (c static) | 0.88x | 0.88x | 0.85x | 0.86x |
| tokenize | 0.288s | 0.264s | 0.260s | 0.205s | 0.177s | 0.377s | 0.177s (rust gnu) | 1.63x | 1.11x | 1.63x | 0.76x |
| sort_structs | 0.262s | 0.342s | 0.335s | 0.296s | 0.349s | 0.829s | 0.296s (rust) | 0.89x | 0.78x | 0.89x | 0.32x |
| grid | 0.247s | 0.156s | 0.151s | 0.424s | 0.207s | 0.388s | 0.151s (c static) | 1.63x | 1.63x | 1.19x | 0.64x |
| json | 0.495s | 0.331s | 0.322s | 0.407s | 0.297s | 0.367s | 0.297s (rust gnu) | 1.66x | 1.54x | 1.66x | 1.35x |
| json_std | 0.497s | 0.324s | 0.313s | 0.386s | 0.277s | 0.355s | 0.277s (rust gnu) | 1.80x | 1.59x | 1.80x | 1.40x |
| ledger | 0.176s | 0.185s | 0.181s | 0.238s | 0.232s | 0.294s | 0.181s (c static) | 0.97x | 0.97x | 0.76x | 0.60x |
| report | 0.248s | 0.236s | 0.238s | 0.295s | 0.236s | 0.354s | 0.236s (rust gnu) | 1.05x | 1.05x | 1.05x | 0.70x |
| pipeline | 0.304s | 0.265s | 0.271s | 0.196s | 0.200s | 0.443s | 0.196s (rust) | 1.55x | 1.15x | 1.55x | 0.68x |
| group_by | 0.252s | 0.286s | 0.272s | 0.349s | 0.249s | 0.453s | 0.249s (rust gnu) | 1.02x | 0.93x | 1.02x | 0.56x |
| http | 0.665s | 0.300s | 0.300s | 0.732s | 0.368s | 1.793s | 0.300s (c) | 2.22x | 2.22x | 1.81x | 0.37x |
| http_server | 0.074s | 0.071s | 0.061s | 0.157s | 0.073s | 0.251s | 0.061s (c static) | 1.23x | 1.23x | 1.02x | 0.30x |
| hello | 0.001s | 0.001s | 0.000s | 0.000s | 0.001s | 0.001s | 0.000s (c static) | 1.09x | 1.09x | 1.08x | 0.63x |
| spawn | 0.118s | 0.074s | 0.073s | 0.087s | 0.087s | 0.001s | 0.001s (go) | 98.19x | 1.62x | 1.36x | 98.19x |
| **geomean** | | | | | | | | 1.11x | 1.01x | 1.04x | 0.62x |

### CPU time (cgroup, best)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 0.248s | 0.311s | 0.306s | 0.244s | 0.249s | 0.322s | 0.244s (rust) | 1.02x | 0.81x | 1.02x | 0.77x |
| binary_trees | 0.097s | 0.281s | 0.279s | 0.528s | 0.300s | 0.727s | 0.279s (c static) | 0.35x | 0.35x | 0.32x | 0.13x |
| fannkuch | 0.149s | 0.140s | 0.139s | 0.148s | 0.164s | 0.137s | 0.137s (go) | 1.09x | 1.08x | 1.01x | 1.09x |
| spectral_norm | 0.217s | 0.265s | 0.267s | 0.223s | 0.218s | 0.305s | 0.218s (rust gnu) | 1.00x | 0.82x | 1.00x | 0.71x |
| word_freq | 0.265s | 0.585s | 0.586s | 0.458s | 0.473s | 0.688s | 0.458s (rust) | 0.58x | 0.45x | 0.58x | 0.39x |
| interp | 0.370s | 0.425s | 0.421s | 0.736s | 0.437s | 0.441s | 0.421s (c static) | 0.88x | 0.88x | 0.85x | 0.84x |
| tokenize | 0.282s | 0.263s | 0.260s | 0.203s | 0.172s | 0.541s | 0.172s (rust gnu) | 1.63x | 1.08x | 1.63x | 0.52x |
| sort_structs | 0.255s | 0.341s | 0.334s | 0.291s | 0.349s | 0.861s | 0.291s (rust) | 0.88x | 0.76x | 0.88x | 0.30x |
| grid | 0.247s | 0.148s | 0.149s | 0.419s | 0.195s | 0.391s | 0.148s (c) | 1.67x | 1.67x | 1.26x | 0.63x |
| json | 0.494s | 0.322s | 0.320s | 0.398s | 0.289s | 0.593s | 0.289s (rust gnu) | 1.71x | 1.55x | 1.71x | 0.83x |
| json_std | 0.487s | 0.322s | 0.313s | 0.379s | 0.276s | 0.585s | 0.276s (rust gnu) | 1.76x | 1.56x | 1.76x | 0.83x |
| ledger | 0.175s | 0.177s | 0.179s | 0.232s | 0.226s | 0.332s | 0.177s (c) | 0.99x | 0.99x | 0.77x | 0.53x |
| report | 0.240s | 0.235s | 0.233s | 0.292s | 0.228s | 0.386s | 0.228s (rust gnu) | 1.05x | 1.03x | 1.05x | 0.62x |
| pipeline | 0.300s | 0.264s | 0.261s | 0.195s | 0.196s | 0.443s | 0.195s (rust) | 1.54x | 1.15x | 1.54x | 0.68x |
| group_by | 0.245s | 0.285s | 0.271s | 0.346s | 0.247s | 0.511s | 0.247s (rust gnu) | 0.99x | 0.91x | 0.99x | 0.48x |
| http | 0.664s | 0.300s | 0.291s | 0.716s | 0.366s | 1.950s | 0.291s (c static) | 2.28x | 2.28x | 1.81x | 0.34x |
| http_server | 0.282s | 0.197s | 0.190s | 0.547s | 0.220s | 0.691s | 0.190s (c static) | 1.48x | 1.48x | 1.28x | 0.41x |
| hello | 0.000s | 0.000s | 0.000s | 0.000s | 0.000s | 0.001s | 0.000s (rust) | 0.74x | 0.59x | 0.74x | 0.27x |
| spawn | 0.129s | 0.068s | 0.068s | 0.080s | 0.081s | 0.001s | 0.001s (go) | 103.48x | 1.89x | 1.62x | 103.48x |
| **geomean** | | | | | | | | 1.13x | 1.01x | 1.06x | 0.54x |

### Peak memory (cgroup memory.peak, MB; geomean over benches > 5 MB)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 0.3 | 0.5 | 0.4 | 0.5 | 0.3 | 1.6 | 0.3 (rust gnu) | 1.00x | 0.78x | 1.00x | 0.17x |
| binary_trees | 8.4 | 16.4 | 16.3 | 17.7 | 16.5 | 19.3 | 16.3 (c static) | 0.51x | 0.51x | 0.51x | 0.43x |
| fannkuch | 0.3 | 0.3 | 0.3 | 0.5 | 0.5 | 1.5 | 0.3 (c) | 1.24x | 1.24x | 0.67x | 0.22x |
| spectral_norm | 0.3 | 0.5 | 0.3 | 0.5 | 0.5 | 2.4 | 0.3 (c static) | 1.00x | 1.00x | 0.55x | 0.11x |
| word_freq | 79.4 | 366.6 | 366.4 | 446.2 | 575.9 | 511.1 | 366.4 (c static) | 0.22x | 0.22x | 0.18x | 0.16x |
| interp | 0.4 | 0.5 | 0.5 | 1.0 | 0.5 | 7.2 | 0.5 (c static) | 0.83x | 0.83x | 0.80x | 0.06x |
| tokenize | 110.1 | 110.6 | 110.5 | 106.5 | 106.8 | 221.7 | 106.5 (rust) | 1.03x | 1.00x | 1.03x | 0.50x |
| sort_structs | 115.9 | 115.8 | 115.6 | 131.2 | 159.0 | 115.4 | 115.4 (go) | 1.00x | 1.00x | 0.88x | 1.00x |
| grid | 438.9 | 412.9 | 412.8 | 440.1 | 413.0 | 1116.4 | 412.8 (c static) | 1.06x | 1.06x | 1.06x | 0.39x |
| json | 318.5 | 447.4 | 447.3 | 472.8 | 498.4 | 335.2 | 335.2 (go) | 0.95x | 0.71x | 0.67x | 0.95x |
| json_std | 253.6 | 447.4 | 447.3 | 472.8 | 498.5 | 334.4 | 334.4 (go) | 0.76x | 0.57x | 0.54x | 0.76x |
| ledger | 219.7 | 156.3 | 156.1 | 196.1 | 248.2 | 194.3 | 156.1 (c static) | 1.41x | 1.41x | 1.12x | 1.13x |
| report | 146.7 | 164.1 | 163.9 | 158.0 | 160.3 | 179.6 | 158.0 (rust) | 0.93x | 0.90x | 0.93x | 0.82x |
| pipeline | 383.5 | 382.5 | 382.6 | 382.5 | 382.5 | 384.4 | 382.5 (c) | 1.00x | 1.00x | 1.00x | 1.00x |
| group_by | 117.3 | 85.1 | 84.8 | 128.4 | 124.7 | 164.7 | 84.8 (c static) | 1.38x | 1.38x | 0.94x | 0.71x |
| http | 0.4 | 0.5 | 0.3 | 1.1 | 0.5 | 8.0 | 0.3 (c static) | 1.37x | 1.37x | 0.72x | 0.05x |
| http_server | 2.1 | 1.5 | 1.4 | 1.8 | 1.8 | 8.7 | 1.4 (c static) | 1.48x | 1.48x | 1.17x | 0.24x |
| hello | 0.3 | 0.3 | 0.3 | 0.3 | 0.3 | 1.5 | 0.3 (c) | 1.00x | 1.00x | 1.00x | 0.18x |
| spawn | 14.2 | 4.0 | 4.6 | 3.2 | 4.3 | 1.8 | 1.8 (go) | 7.98x | 3.51x | 4.39x | 7.98x |
| **geomean** | | | | | | | | 0.85x | 0.80x | 0.73x | 0.63x |

### Ceiling columns (time, never gated): clang -O3 -mcpu=apple-m4, rustc target-cpu=apple-m4 (glibc); native resolves to generic in the VM

| program | zontan | best | c -O3 m4 | rust m4 | ceiling/best | zt/ceiling |
|---|---|---|---|---|---|---|
| nbody | 0.248s | 0.249s (rust) | 0.231s | 0.253s | 0.93x | 1.08x |
| binary_trees | 0.103s | 0.281s (c) | 0.278s | 0.299s | 0.99x | 0.37x |
| fannkuch | 0.151s | 0.139s (go) | 0.139s | 0.164s | 1.00x | 1.09x |
| spectral_norm | 0.219s | 0.220s (rust gnu) | 0.273s | 0.220s | 1.00x | 1.00x |
| word_freq | 0.273s | 0.468s (rust) | 0.437s | 0.450s | 0.93x | 0.62x |
| interp | 0.371s | 0.421s (c static) | 0.415s | 0.432s | 0.99x | 0.89x |
| tokenize | 0.288s | 0.177s (rust gnu) | 0.276s | 0.172s | 0.97x | 1.68x |
| sort_structs | 0.262s | 0.296s (rust) | 0.343s | 0.308s | 1.04x | 0.85x |
| grid | 0.247s | 0.151s (c static) | 0.152s | 0.195s | 1.01x | 1.63x |
| json | 0.495s | 0.297s (rust gnu) | 0.330s | 0.270s | 0.91x | 1.83x |
| json_std | 0.497s | 0.277s (rust gnu) | 0.320s | 0.270s | 0.98x | 1.84x |
| ledger | 0.176s | 0.181s (c static) | 0.187s | 0.242s | 1.04x | 0.94x |
| report | 0.248s | 0.236s (rust gnu) | 0.229s | 0.234s | 0.97x | 1.08x |
| pipeline | 0.304s | 0.196s (rust) | 0.266s | 0.195s | 1.00x | 1.56x |
| group_by | 0.252s | 0.249s (rust gnu) | 0.286s | 0.249s | 1.00x | 1.01x |
| http | 0.665s | 0.300s (c) | 0.306s | 0.382s | 1.02x | 2.17x |
| http_server | 0.074s | 0.061s (c static) | 0.053s | 0.061s | 0.88x | 1.40x |
| hello | 0.001s | 0.000s (c static) | 0.001s | 0.001s | 1.21x | 0.90x |
| spawn | 0.118s | 0.001s (go) | 0.072s | 0.086s | 60.25x | 1.63x |
| **geomean** | | | | | | 1.14x |

### Binary size (KB, stripped in parentheses) and compile (wall, compiler peak MB)

| program | zontan | c | c static | rust | rust gnu | go | zontan build | c build | rust build | go build |
|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 80 (60) | 69 (66) | 757 (648) | 4763 (452) | 4543 (389) | 2352 (1580) | 0.04s, 15 | 0.07s, 26 | 0.19s, 72 | 1.82s, 316 |
| binary_trees | 81 (59) | 69 (66) | 757 (648) | 4759 (452) | 4475 (325) | 2354 (1580) | 0.04s, 15 | 0.05s, 25 | 0.12s, 71 | 0.08s, 36 |
| fannkuch | 81 (58) | 69 (66) | 757 (648) | 4759 (452) | 4475 (325) | 2355 (1580) | 0.04s, 15 | 0.05s, 25 | 0.15s, 71 | 0.09s, 38 |
| spectral_norm | 81 (60) | 69 (66) | 757 (648) | 4763 (452) | 4543 (389) | 2350 (1580) | 0.04s, 15 | 0.06s, 26 | 0.14s, 72 | 0.08s, 36 |
| word_freq | 145 (67) | 75 (66) | 2265 (1673) | 4773 (452) | 4553 (389) | 2360 (1580) | 0.05s, 16 | 0.41s, 63 | 0.18s, 79 | 0.09s, 37 |
| interp | 83 (63) | 69 (66) | 757 (648) | 4759 (452) | 4476 (325) | 2352 (1580) | 0.04s, 15 | 0.06s, 26 | 0.14s, 72 | 0.09s, 38 |
| tokenize | 145 (73) | 73 (66) | 2263 (1673) | 4771 (452) | 4551 (389) | 2352 (1580) | 0.05s, 16 | 0.35s, 63 | 0.17s, 78 | 0.09s, 35 |
| sort_structs | 146 (64) | 75 (66) | 2265 (1673) | 4766 (452) | 4546 (389) | 2358 (1580) | 0.05s, 15 | 0.53s, 59 | 0.17s, 78 | 0.10s, 36 |
| grid | 81 (62) | 69 (66) | 757 (648) | 4759 (452) | 4476 (325) | 2351 (1580) | 0.04s, 15 | 0.06s, 25 | 0.17s, 72 | 0.09s, 37 |
| json | 151 (102) | 83 (66) | 2271 (1673) | 4768 (452) | 4549 (389) | 2441 (1644) | 0.07s, 16 | 0.67s, 78 | 0.35s, 83 | 0.14s, 42 |
| json_std | 225 (136) | 83 (66) | 2271 (1673) | 4769 (452) | 4549 (389) | 2441 (1644) | 0.09s, 18 | 0.61s, 78 | 0.26s, 83 | 0.10s, 38 |
| ledger | 147 (75) | 75 (66) | 2265 (1673) | 4777 (452) | 4557 (389) | 2365 (1580) | 0.05s, 15 | 0.47s, 65 | 0.21s, 83 | 0.08s, 37 |
| report | 147 (80) | 74 (66) | 2465 (1865) | 4774 (452) | 4554 (389) | 2374 (1580) | 0.05s, 16 | 0.50s, 59 | 0.18s, 80 | 0.09s, 38 |
| pipeline | 82 (64) | 69 (66) | 757 (648) | 4764 (452) | 4544 (389) | 2351 (1580) | 0.05s, 15 | 0.06s, 26 | 0.17s, 75 | 0.08s, 37 |
| group_by | 145 (66) | 77 (66) | 2267 (1673) | 4776 (452) | 4557 (389) | 2373 (1580) | 0.04s, 15 | 0.52s, 69 | 0.18s, 83 | 0.08s, 37 |
| http | 224 (164) | 80 (67) | 2269 (1673) | 4887 (516) | 4554 (389) | 5293 (3598) | 0.07s, 18 | 0.52s, 68 | 0.29s, 82 | 2.27s, 293 |
| http_server | 294 (193) | 77 (67) | 2349 (1737) | 4913 (516) | 4572 (389) | 8240 (5675) | 0.07s, 19 | 0.51s, 75 | 0.22s, 80 | 0.17s, 70 |
| hello | 78 (49) | 69 (66) | 689 (584) | 4689 (388) | 4470 (325) | 2275 (1515) | 0.04s, 14 | 0.03s, 24 | 0.08s, 63 | 0.06s, 35 |
| spawn | 147 (66) | 69 (66) | 841 (712) | 4780 (452) | 4555 (389) | 2350 (1580) | 0.03s, 15 | 0.04s, 25 | 0.16s, 71 | 0.08s, 37 |

startup zt: 0.096 ms wall, 0.086 ms cpu per hello run
startup rs: 0.097 ms wall, 0.086 ms cpu per hello run
startup gnu: 0.210 ms wall, 0.202 ms cpu per hello run
startup c: 0.185 ms wall, 0.171 ms cpu per hello run
startup cs: 0.116 ms wall, 0.105 ms cpu per hello run
startup go: 0.428 ms wall, 0.522 ms cpu per hello run
startup cn: 0.181 ms wall, 0.168 ms cpu per hello run
startup rn: 0.207 ms wall, 0.203 ms cpu per hello run

### fanout: 1000 concurrent GETs, backend answers after 50 ms (wall / cpu / total peak)

| language | result | output |
|---|---|---|
| zt | 0.12s / 0.20s cpu / 139 MB | 1000 395925459 |
| rs | 0.10s / 0.08s cpu / 38 MB | 1000 395925459 |
| c | 0.10s / 0.07s cpu / 47 MB | 1000 395925459 |
| go | 0.12s / 0.07s cpu / 37 MB | 1000 395925459 |

### server: 1000 keep-alive connections, wrk 10 s, server on 2 cores

| language | requests/s | p50 ms | p99 ms | socket errors | cpu us/request | idle MB | 1000 idle conns MB | peak MB |
|---|---|---|---|---|---|---|---|---|
| zt | 279948 | 3.37 | 8.36 | 0 | 7.1 | 104.7 | 128.2 | 133 |
| rs | 264355 | 3.41 | 181.31 | 608 | 7.6 | 0.3 | 97.5 | 102 |
| c | 399590 | 1.19 | 3.03 | 0 | 4.6 | 0.3 | 43.8 | 48 |
| go | 232425 | 4.04 | 8.38 | 0 | 7.9 | 0.9 | 23.1 | 40 |

### parallel: Collatz steps over 1..n in chunks (wall / cpu / peak)

| language | sum 1 | sum 4 | speedup | list 1 | list 4 | speedup | list - sum at 4 |
|---|---|---|---|---|---|---|---|
| zt | 0.98s / 0.97s cpu / 1 MB | 0.28s / 1.01s cpu / 1 MB | 3.54x | 1.14s / 1.12s cpu / 63 MB | 0.35s / 1.19s cpu / 60 MB | 3.22x | 0.08s |
| rs | 0.45s / 0.43s cpu / 1 MB | 0.12s / 0.44s cpu / 1 MB | 3.60x | 0.45s / 0.44s cpu / 62 MB | 0.15s / 0.47s cpu / 39 MB | 3.04x | 0.02s |
| c | 0.42s / 0.42s cpu / 1 MB | 0.13s / 0.44s cpu / 1 MB | 3.35x | 0.45s / 0.43s cpu / 62 MB | 0.14s / 0.46s cpu / 39 MB | 3.25x | 0.01s |
| go | 0.61s / 0.61s cpu / 2 MB | 0.18s / 0.67s cpu / 2 MB | 3.34x | 0.64s / 0.64s cpu / 63 MB | 0.22s / 0.69s cpu / 119 MB | 2.93x | 0.03s |

### burst: 5 rounds of 1M strings + map, then idle (RSS in MB)

| language | peak (VmHWM) | RSS after rounds | RSS 1 s later | output |
|---|---|---|---|---|
| zt | 102 | 63 | 63 | 126926950 true |
| rs | 149 | 2 | 2 | 126926950 true |
| c | 136 | 136 | 136 | 126926950 true |
| go | 189 | 129 | 129 | 126926950 true |

### spawn_heap: spawn + wait of a trivial task with a live heap

| language | us per spawn, 0 MB heap (wall / cpu) | us per spawn, 200 MB heap (wall / cpu) | peak MB at 200 MB, 2000 spawns |
|---|---|---|---|
| zt | 64 / 71 | 975 / 977 | 220 |
| rs | 48 / 43 | 48 / 47 | 217 |
| c | 43 / 36 | 36 / 38 | 188 |
| go | 0 / 0 | -2 / -2 | 182 |

### wordcount: stdin line by line; zt_file: `read_lines(path)`; zt_read_file, zt_read_bytes: `read_file`, `read_bytes` alone (wall / cpu / max RSS)

| language | 200 MB | 2 GB | RSS 2GB / RSS 200MB |
|---|---|---|---|
| zt | 0.69s / 0.68s / 13 MB | 6.92s / 6.87s / 13 MB | 1.00x |
| rs | 1.04s / 1.03s / 13 MB | 10.21s / 10.17s / 13 MB | 1.00x |
| c | 1.82s / 1.81s / 13 MB | 18.43s / 18.41s / 13 MB | 1.00x |
| go | 1.21s / 1.37s / 13 MB | 12.55s / 14.48s / 13 MB | 1.00x |
| zt_file | 0.71s / 0.70s / 13 MB | 6.93s / 6.92s / 13 MB | 1.00x |
| zt_read_file | 0.06s / 0.05s / 191 MB | 0.76s / 0.75s / 1907 MB | 10.00x |
| zt_read_bytes | 0.06s / 0.04s / 191 MB | 0.38s / 0.37s / 1907 MB | 10.00x |

### copy: line-by-line file copy, `read_lines` + `write` / BufWriter / bufio.Writer (wall / cpu / max RSS)

| language | 200 MB | 2 GB | same size |
|---|---|---|---|
| zt | 0.27s / 0.26s / 13 MB | 2.50s / 2.41s / 13 MB | yes |
| rs | 0.40s / 0.39s / 13 MB | 4.03s / 3.61s / 13 MB | yes |
| c | 0.20s / 0.20s / 13 MB | 1.72s / 1.67s / 13 MB | yes |
| go | 0.21s / 0.22s / 13 MB | 1.77s / 1.87s / 13 MB | yes |

## Goal 4 gap 1: the HTTP client path (2026-11-22)

`s.split(sep)[k]` stops after piece k (`split_prefix`), `split_text`/`find_text`/`byte_index`/std.net `next_line`
search with `scan_byte`, std.net compares header names in place and `token_byte` is a table
([optimizations](../../docs/optimizations.md) "Indexed split", [goals](../../docs/goals.md) goal 4 gap 1).

A/B, best of 5 to 15 in one container (`zt_ab_batch.py`, old = main c0edb1e):

| program | old | new | new/old |
|---|---|---|---|
| http (split limit only) | 0.606s | 0.577s | 0.951 |
| http (plus first-byte search) | 0.637s | 0.462s | 0.725 |
| http (plus std.net headers, `next_line`) | 0.647s | 0.422s | 0.652 |
| group_by | 0.259s | 0.248s | 0.961 |
| other 14 benches | | | 0.979-1.021 (noise) |

`resources.zt http http_server --runs 3` after the change (this run's machine was slower overall: C static http
0.317 s against 0.268 s an hour earlier, so read the ratios):

| program | zontan | c static | rust gnu | go | zt/best |
|---|---|---|---|---|---|
| http, wall | 0.461s | 0.317s | 0.399s | 1.945s | 1.45x (was 2.22x) |
| http, CPU | 0.460s | 0.314s | 0.396s | 2.112s | 1.47x |
| http_server, CPU | 0.262s | 0.201s | 0.232s | 0.804s | 1.30x (was 1.48x) |

Where http's time goes now (`perf record -e cycles:u`, user half only; the kernel half is 2 `sendto` + 2 `read` per
round trip, as in C): `lower_text` 14%, `split` pieces in the program's `head_end`/`content_length` 15%,
`concat`/`copy_bytes` 11%, `http_target` 7%.

## Goal 4 gap 2: JSON text destinations (2026-11-22)

json's recursive `render` appends into the caller's text: pass 8 gives each `Str` builder whose result a recursive or
mapped call extends an `.into(..., out)` twin, and `join` over `map(list, closure)` becomes a loop that calls the
closure's twin ([optimizations](../../docs/optimizations.md) "Text destinations"). The concat buffer growth (exact
size classes, ~1.19x apart) did not show in the profile afterwards (`rt.concat`'s reallocating path under 1%), so
`rt.concat` is unchanged.

A/B, best of 7 in one container (`zt_ab_batch.py`, old = main 939d177): json 0.445 -> 0.391 s (0.878), json_std
0.387 -> 0.379 s (0.980); the other 13 benches 0.979-1.030, and sort_structs, pipeline and report compile to identical
binaries (noise).

`resources.zt json json_std report --runs 3 --skip-selfbuild`:

| program | zontan | c static | rust gnu | go | zt/best |
|---|---|---|---|---|---|
| json, wall | 0.397s | 0.314s | 0.274s | 0.385s | 1.45x (was 1.66x) |
| json_std, wall | 0.389s | 0.331s | 0.276s | 0.372s | 1.41x (was 1.80x) |
| json, peak MB | 292.9 | 447.5 | 498.5 | 386.5 | 0.76x of Go |

json profile after (`zt_perf.py --inclusive`): `render` 33% incl (was 39%), parse 27%, drops ~11%, `rt.concat` 8% self
(mostly the in-place inline-word append), `alloc_class` 6%, `chars_list` 5%.

## TLS connections (TLS T5 step 8, 2026-11-23)

`bench/perf/tls_handshake` (`<host> <port> <count>`: sequential `connect_tls` + `close`), `bench/perf/https`
(`get <url> <count>`: `http_get` on a new connection each, Go's `net/http` with keep-alives off; `download <url>
<bytes>`: one `GET /bytes/<n>` read with a `read_bytes` loop; `upload <url> <bytes>`: `POST /sink` in 64 KiB
`write_bytes` calls) and `bench/perf/tls_conns` (`<host> <port> <count>`: hold the connections, print `ready` on
stderr, close after a line on stdin), each with a Go counterpart. The server is the Go fixture of
`tests/tls/fixture` (sites `ecdsa-chain`: P-256 leaf under a P-384 intermediate, `rsa-chain`: RSA-2048 leaf under an
RSA-2048 intermediate; paths `/bytes/<n>` and `/sink`); both clients trust it through `SSL_CERT_FILE` and Go runs
with `CurvePreferences` X25519, the only group Zontan offers. Container: `bin/zontan run bench/perf/resources.zt none
--scenarios tls_handshake,https,tls_conns --langs zt,go --skip-selfbuild` (cgroup CPU of the client only). macOS:
`python3 bench/perf/inside.py none --scenarios tls_handshake,https,tls_conns --langs zt,go` (host mode: CPU and
peak from `wait4`, RSS from `ps`; results in `~/.cache/zontan-native/tls-bench/results.json`, tables with
`resources.zt --report`). Best of 3.

| | ECDSA chain ms (wall / cpu) | RSA chain ms | 1,000 gets s (wall / cpu) | download 1 GB s | upload 1 GB s | peak MB | 100 conns MB |
|---|---|---|---|---|---|---|---|
| Zontan macOS | 2.360 / 2.118 | 1.490 / 0.586 | 1.19 / 0.90 | 1.00 / 0.58 | 0.54 / 0.54 | 3-4 | +1.7 |
| Go macOS | 0.983 / 0.728 | 1.374 / 0.402 | 0.71 / 0.47 | 0.96 / 0.47 | 0.40 / 0.40 | 12-19 | +6.1 |
| Zontan container | 2.265 / 2.141 | 1.671 / 0.561 | 1.07 / 0.86 | 0.95 / 0.61 | 0.50 / 0.48 | 1-2 | +1.8 |
| Go container | 1.178 / 0.748 | 1.917 / 0.411 | 0.88 / 0.48 | 0.94 / 0.43 | 0.35 / 0.34 | 2-9 | +5.2 |

Step 8b (records built once and sealed in place, decrypt from the receive buffer; `--scenarios https` only, best of
3, same session for both languages):

| | 1,000 gets s (wall / cpu) | download 1 GB s | upload 1 GB s | peak MB |
|---|---|---|---|---|
| Zontan macOS | 1.07 / 0.82 | 0.94 / 0.52 | 0.39 / 0.38 | 3-4 |
| Go macOS | 0.67 / 0.44 | 0.95 / 0.48 | 0.34 / 0.34 | 12-19 |
| Zontan container | 1.03 / 0.84 | 0.94 / 0.53 | 0.40 / 0.39 | 1-2 |
| Go container | 0.87 / 0.48 | 0.93 / 0.42 | 0.35 / 0.34 | 3-9 |

After the rebase on S2's `std.tls_ec` (step 11, `--scenarios tls_handshake,https`, best of 3):

| | ECDSA chain ms (wall / cpu) | RSA chain ms | 1,000 gets s (wall / cpu) | download 1 GB s | upload 1 GB s | peak MB |
|---|---|---|---|---|---|---|
| Zontan macOS | 0.586 / 0.414 | 1.140 / 0.286 | 0.41 / 0.25 | 0.97 / 0.53 | 0.39 / 0.39 | 2-3 |
| Go macOS | 0.966 / 0.697 | 1.382 / 0.403 | 0.67 / 0.44 | 0.98 / 0.49 | 0.35 / 0.35 | 12-20 |
| Zontan container | 0.525 / 0.409 | 1.398 / 0.277 | 0.44 / 0.25 | 0.94 / 0.53 | 0.41 / 0.40 | 1-2 |
| Go container | 1.136 / 0.715 | 1.899 / 0.398 | 0.85 / 0.47 | 0.96 / 0.45 | 0.36 / 0.35 | 2-9 |

Verdicts in [tls](../../docs/tls.md) §8: every time and memory row is met. Download peak is the same at 128 MB
and 1 GB. Profiles: macOS `sample <pid> 3` on a running client.

### TLS 1.2 and P-256 (TLS T7 step 9, 2026-11-23)

Branch `tls7` rebased on main 039fb34. `tls_handshake` gains the fixture sites `tls12` (ECDSA P-256 leaf under the
P-384 intermediate, Go server `MaxVersion` TLS 1.2), `tls12-rsa` (the RSA chain) and `p256` (TLS 1.3, the server
takes only P-256: a HelloRetryRequest); `https` gains `tls12 download_1073741824` and `tls12 upload_1073741824` on the
`tls12` site (AES-128-GCM). The Go clients now offer X25519 and P-256 (`CurvePreferences`), as Zontan does; Go sends
one key share, so both clients pay the same HelloRetryRequest on `p256`. Same commands as above, best of 3; the host
load average was 5-7 (other sessions), so the container rows of both languages are slower than at T5.

| | `tls12` ms (wall / cpu) | `tls12-rsa` ms | `p256` (HRR) ms | TLS 1.2 download 1 GB s | TLS 1.2 upload 1 GB s |
|---|---|---|---|---|---|
| Zontan macOS | 0.699 / 0.473 | 1.322 / 0.342 | 0.527 / 0.375 | 0.98 / 0.47 | 0.43 / 0.43 |
| Go macOS | 1.213 / 0.835 | 1.730 / 0.489 | 0.673 / 0.368 | 1.00 / 0.52 | 0.42 / 0.41 |
| Zontan container | 0.717 / 0.467 | 1.284 / 0.324 | 0.555 / 0.395 | 1.29 / 0.44 | 0.60 / 0.34 |
| Go container | 2.004 / 0.816 | 2.677 / 0.505 | 1.290 / 0.404 | 1.21 / 0.36 | 0.54 / 0.27 |

Ratios: TLS 1.2 ECDSA handshake cpu 0.57x on both hosts, RSA chain 0.70x / 0.64x; the HelloRetryRequest handshake
1.02x / 0.98x cpu (P-256 keygen + shared about 135 us against Go's assembly 30 us, offset by the faster ECDSA
verify); TLS 1.2 bulk wall 0.98-1.03x macOS, 1.07-1.10x container (cpu 1.21x download, 1.29x upload; the TLS 1.3
rows of the same container run read 1.23x and 1.06x cpu). Zontan's TLS 1.2 and TLS 1.3 records cost the same within
noise (download 0.44 against 0.48 s cpu, upload 0.34 against 0.32 s).

P-256 ECDH alone (`ZONTAN_TLS_BENCH=1`, `zontan build --test std.tls_ec`): key generation + shared secret 135 us per
pair on macOS, 140 us in the container (key generation alone 43 / 45 us), best of 3. Build and size rows are in
[the T7 note](../../docs/notes/tls12.md) §8.

### https after the list-length fix (2026-11-28, branch https-hang)

The 2026-11-27 container run hung in `tls12 download_1073741824`. Cause: the list-length pass
(`compiler/lengths.zt`) did not treat runtime roots (`called_from_outside`) as entries, so in a program that also
calls `http_get` the `headers` of `write_request` were assumed empty and dropped; the request went out without
`Connection: close`, the fixture kept the connection open and the client waited for EOF. Fixed on branch
`https-hang` (golden `tests/net/request_headers.zt`). macOS host: `python3 bench/perf/inside.py none --scenarios
https --langs zt,go`; container: `bin/zontan run bench/perf/resources.zt --scenarios https --langs zt,go --skip-selfbuild
none` (cgroup CPU of the client only). Best of 3, load average about 5 (other sessions). Wall / cpu / peak:

| case | Zontan macOS | Go macOS | Zontan / Go | Zontan container | Go container | Zontan / Go |
|---|---|---|---|---|---|---|
| 1,000 gets | 0.43 s / 0.25 s / 3 MB | 0.72 s / 0.42 s / 20 MB | 0.60x, 0.60x | 0.62 s / 0.26 s / 1 MB | 1.50 s / 0.49 s / 8 MB | 0.41x, 0.52x |
| download 1 GB | 0.94 s / 0.41 s / 3 MB | 0.97 s / 0.46 s / 13 MB | 0.97x, 0.88x | 1.04 s / 0.42 s / 6 MB | 1.00 s / 0.40 s / 7 MB | 1.04x, 1.06x |
| download 128 MB | 0.12 s / 0.05 s / 3 MB | 0.13 s / 0.07 s / 12 MB | 0.94x, 0.82x | 0.15 s / 0.05 s / 4 MB | 0.15 s / 0.05 s / 5 MB | 0.96x, 0.94x |
| upload 1 GB | 0.37 s / 0.37 s / 3 MB | 0.36 s / 0.36 s / 12 MB | 1.03x, 1.03x | 0.52 s / 0.28 s / 5 MB | 0.49 s / 0.27 s / 6 MB | 1.06x, 1.05x |
| TLS 1.2 download 1 GB | 0.93 s / 0.39 s / 3 MB | 0.97 s / 0.47 s / 13 MB | 0.96x, 0.83x | 1.08 s / 0.43 s / 7 MB | 1.14 s / 0.40 s / 7 MB | 0.95x, 1.07x |
| TLS 1.2 upload 1 GB | 0.39 s / 0.39 s / 4 MB | 0.41 s / 0.40 s / 12 MB | 0.97x, 0.97x | 0.51 s / 0.29 s / 5 MB | 0.55 s / 0.27 s / 6 MB | 0.93x, 1.09x |

Every case ran to the end on both hosts.

## Given-up limits (2026-11-23)

The probes behind [direction](../../docs/direction.md) §6.5: `nice -n 10 python3 bench/perf/limits/run.py
[collatz|math|stats] [--runs N]` on macOS (M4 Pro, main 9d0c96b, best of 3, load average about 3). It needs clang,
Go and rustc on the host. Zontan variants are the same source with one line replaced (`band(x, 1) == 0` for
`x % 2 == 0`, `shr(x, 1)` for `x / 2`, `wrapping_*` for the checked operations); Go "fusion off" is
`go build -gcflags=all=-d=fmahash=n` (no `FMADD` left in `math.sin`, `math.cos`, `math.log`, `math.satan`); scalar C
is `-fno-vectorize -fno-slp-vectorize -ffp-contract=off`.

### collatz: steps of 1..4,000,000 on one core

| build | seconds | ratio |
|---|---|---|
| C -O2 (no checks; `tst` + `csinc`, no branch) | 0.415 | 1.00x |
| C -O2 with Zontan's checks, branches (`tbz`, `smulh`) | 0.530 | 1.28x |
| C -O2 with Zontan's checks, select + one range test (`collatz_select.c`) | 0.445 | 1.07x |
| zt | 0.916 | 2.21x |
| zt, `x % 2` as `band` | 0.753 | 1.81x |
| zt, `band` and `shr` | 0.728 | 1.75x |
| zt, `band`, `shr`, wrapping (no checks) | 0.612 | 1.48x |

An earlier run of the same binaries gave zt 0.992 s (2.40x); the container measures 2.33x.

After gap 12 (2026-11-23, branch gap12 on main 039fb34, best of 7, load average about 4):

| build | seconds | ratio |
|---|---|---|
| C -O2 (no checks) | 0.437 | 1.00x |
| C -O2 with Zontan's checks, branches | 0.557 | 1.28x |
| C -O2 with Zontan's checks, select + one range test | 0.495 | 1.13x |
| zt | 0.551 | 1.26x |
| zt, `band`, `shr`, wrapping (no checks) | 0.468 | 1.07x |

Interleaved single runs the same hour: C 0.43, select prototype 0.49, zt 0.54 (1.25x); an earlier best of 5 gave zt
0.503 = 1.19x. Container (linux-arm64, best of 5): zt 0.55 s, gcc 14 -O2 0.61 s (branches), the select prototype
built by gcc 0.68 s; A/B against main 0.722 -> 0.558 s.

After gap 12 part 2, `tst` (2026-11-23, branch gap12b on main 4b29b8f, best of 7, load from a parallel x64 run):

| build | seconds | ratio |
|---|---|---|
| C -O2 (no checks) | 0.464 | 1.00x |
| C -O2 with Zontan's checks, branches | 0.597 | 1.29x |
| C -O2 with Zontan's checks, select + one range test | 0.507 | 1.09x |
| zt | 0.503 | 1.08x |
| zt, `band`, `shr`, wrapping (no checks) | 0.484 | 1.04x |

Container (linux-arm64, best of 7): A/B against main 0.516 -> 0.464 s = 1.10x the recorded C 0.42 s. The 16 other
programs moved 0.975-1.020x, outputs equal.

### math: 40,000,000 calls each

| function | Go | Go, fusion off | zt | zt / Go | zt / Go fusion off |
|---|---|---|---|---|---|
| exp (assembly in Go on arm64) | 0.141 | 0.145 | 0.454 | 3.22x | 3.13x |
| sin | 0.127 | 0.151 | 0.351 | 2.76x | 2.32x |
| cos | 0.121 | 0.140 | 0.370 | 3.05x | 2.64x |
| log | 0.132 | 0.156 | 0.311 | 2.36x | 1.99x |
| atan2 | 0.169 | 0.173 | 0.353 | 2.09x | 2.04x |
| all five | 0.600 | 0.655 | 1.673 | 2.79x | 2.55x |

`sin`, `cos` and `log` print the same sums in Zontan and in Go with fusion off.

### stats: 1,000,000 items x 300 rounds

| loop | C -O2 | scalar C | Rust -O3 | Go | zt | zt / scalar C |
|---|---|---|---|---|---|---|
| Int `xs.sum()` | 0.026 | 0.076 | 0.026 | 0.080 | 0.089 | 1.17x |
| `xs.map(fn(x) { x * x }).sum()` | 0.053 | 0.081 | 0.054 | 0.086 | 0.157 | 1.94x |
| `for x in xs { best = max(best, x) }` | 0.039 | 0.141 | 0.039 | 0.144 | 0.220 | 1.56x |
| `xs.filter(fn(x) { x % 2 == 0 }).len()` | 0.028 | 0.087 | 0.028 | 0.082 | 0.177 | 2.03x |
| Float dot, index loop | 0.160 | 0.196 | 0.165 | 0.249 | 0.203 | 1.04x (1.23x Rust) |
| `range(0, n).map(fn(i) { fs[i] * a + gs[i] })` | 0.060 | 0.053 | 0.052 | 0.103 | 1.328 | 25.1x |

C's and Rust's vectorizers make the first four loops 1.5-3.6x faster than scalar C, which runs at Go's speed. Rust
neither fuses nor reassociates the dot loop and still runs at C's speed, so the dot gap is loop code, not fusion.

After goal-4 gap 11 steps 2-3 (2026-11-23, same probe, best of 3): `range(0, n).map` 1.328 -> 0.163-0.166 s
(2.7x scalar C at 0.061 s, 1.7x Go); the other five rows within noise of the table. The 100-round program
`bench/perf/stats` in `resources.zt stats --runs 3 --skip-selfbuild`: zt 0.432 s wall, C static 0.321 s (1.35x),
Rust 0.604 s, Go 0.607 s; peak 31.9 MB against C 30.9, Rust 46.4, Go 82.6 (gap start: 1.563 s = 4.87x C).

## JSON byte scans (goal 4 gap 2 part 4, 2026-11-23)

`rt.scan_escape` for std.json's `read_str`/`write_quoted` and the inline-word `put_str` (optimizations.md "Escape
scan and inline puts"). A/B, best of 7 in one container (old = main b4bbdf8): json_std 0.420 -> 0.367 s (0.874; the
escape scan alone 0.956), json 0.411 -> 0.415 s (unchanged: its parser and `render` use neither).

`resources.zt json json_std --runs 3 --skip-selfbuild`:

| program | zontan | c static | rust gnu | go | zt/best |
|---|---|---|---|---|---|
| json, wall | 0.413s | 0.311s | 0.280s | 0.375s | 1.48x (1.45x before, noise) |
| json_std, wall | 0.362s | 0.305s | 0.273s | 0.360s | 1.32x (was 1.41x) |
| json_std, peak MB | 192.6 | 447.3 | 498.5 | 330.6 | 0.58x of Go |

## Char lists in struct fields (goal 4 gap 2 part 5, 2026-11-23)

`view_char_fields` (optimizations.md "Char lists in struct fields"): json's `Parser { cs: text.chars(), pos }` keeps
an empty view, the text and its char count instead of a list of one-char strings, and `parse_string` fuses into one
`char_run`. A/B on macOS, best of 7 (old = main 3eb2663): json 0.397 -> 0.379 s (0.955), peak 291 -> 192 MB;
json_std 0.998 (it does not use `chars()`).

`resources.zt json json_std --runs 3 --skip-selfbuild`:

| program | zontan | c static | rust gnu | go | zt/best |
|---|---|---|---|---|---|
| json, wall | 0.401s (was 0.413s) | 0.307s | 0.271s | 0.369s | 1.48x (Rust measured 0.280s in the last run) |
| json, cpu | 0.391s | 0.304s | 0.270s | 0.568s | 1.45x |
| json_std, wall | 0.352s | 0.311s | 0.273s | 0.363s | 1.29x |
| json, peak MB | 192.7 | 447.3 | 498.4 | 335.6 | 0.57x of Go |

Left in the json profile: `render` 32%, the tree's drops 11%, `rt.free` + `rt.alloc_class` 8%, `expect` (per-char
`is_space` and Str compare through `char_at`) 8%.

## Page-local free lists (goal 4 gap 2 part 6, 2026-11-23)

Classes up to 1024 bytes allocate from 64 KB pages with their own free lists, `s + "lit"` with an inline constant
appends in place, and the runtime's unread live-object counter is gone (optimizations.md "Page-local free lists",
"Constant appends"). A/B in one container, best of 9 (old = main 683d284):

| program | ratio | program | ratio |
|---|---|---|---|
| json | 0.823 | json_std | 0.821 |
| ledger | 0.971 | word_freq | 0.965 |
| report | 1.019 | binary_trees | 1.010 |
| group_by | 1.006 | tokenize | 0.994 |

The rest are within noise. report's +2% is the page free path (a mask, a load and a compare more than a push on a
global list) on a program that frees many small blocks and walks nothing it rebuilt; grid moves by +-5% between
builds with or without the change because its `lcs_table` loop moves by 48 bytes (alignment, not the allocator).
Phase timings of json (container, ms, cumulative) before the change: generate 55 (Rust 93), + render 120 (112),
+ parse 242 (231), + render again 334 (247), full 373 (262): the second `render` and the final walk paid for the parsed
tree's blocks being scattered over the first tree's freed ones.

`resources.zt json json_std --runs 3 --skip-selfbuild`:

| program | zontan | c static | rust gnu | go | zt/best |
|---|---|---|---|---|---|
| json, wall | 0.333s (was 0.401s) | 0.308s | 0.280s | 0.358s | 1.19x (was 1.48x) |
| json, cpu | 0.326s | 0.306s | 0.269s | 0.570s | 1.21x |
| json_std, wall | 0.289s (was 0.352s) | 0.315s | 0.276s | 0.353s | 1.04x (was 1.29x) |
| json, peak MB | 193.2 | 447.3 | 498.5 | 335.5 | 0.58x of Go |
| json, stripped KB | 128 | 1673 | 389 | 1644 | |

Both are under the 1.25x bar, so goal 4 gap 2 is closed. json against the ceiling (Rust -mcpu=m4) is 1.22x;
json_std 1.04x.

## Widening landmarks (goal 4 gap 3, 2026-11-23)

The range analysis widens a growing loop parameter to the nearest landmark from the function's constants instead of
`INT_MIN`/`INT_MAX`, and `x % 2^k` of a non-negative `x` is one `and` (optimizations.md "Widening landmarks"). A/B in
one container, best of 7 (old = main aa48892):

| program | ratio | program | ratio |
|---|---|---|---|
| pipeline | 0.759 | tokenize | 0.947 |
| ledger | 0.943 | word_freq | 0.930 |
| report | 0.969 | spectral_norm | 0.971 |

The rest are within noise (0.97-1.03). Self-build 4.95 s before and after.

`resources.zt pipeline tokenize --runs 3 --scenarios "" --skip-selfbuild`:

| program | zontan | c static | rust gnu | go | zt/best |
|---|---|---|---|---|---|
| pipeline, wall | 0.231s | 0.262s | 0.202s | 0.448s | 1.14x (was 1.55x) |
| pipeline, cpu | 0.228s | 0.262s | 0.202s | 0.448s | 1.13x |
| tokenize, wall | 0.246s | 0.260s | 0.175s | 0.340s | 1.41x (was 1.63x) |
| tokenize, cpu | 0.243s | 0.256s | 0.174s | 0.485s | 1.39x |
| pipeline, peak MB | 383.5 | 382.5 | 382.6 | 384.4 | 1.00x |
| tokenize, peak MB | 110.2 | 110.5 | 106.8 | 185.3 | 1.03x |

pipeline is under the 1.25x bar and 1.06x of the ceiling (Rust -mcpu=m4). tokenize's remainder is gap 4 (`scan`,
keyed sort, the pieces list joined into the text).

## Slot-order map sort (goal 4 gap 4, 2026-11-23)

`map_order` for `Str` and `Int` keys is an LSD radix sort over one 64-bit word per key in the runtime instead of the
keyed merge sort over heap `Entry(key, slot)` records (optimizations.md "Slot-order map sort"). A/B in one container,
best of 7 (old = main 039fb34):

| program | ratio | peak MB |
|---|---|---|
| tokenize | 0.856 | 109 -> 80 |
| json_std | 0.912 | 193 -> 193 |

The rest are within noise (0.99-1.00; group_by 1.024 at 7 runs, 1.002 at 15). Self-build 4.69 s before, 4.65 s after
(macOS).

tokenize's map loop alone (550k distinct keys, `~/.cache/zontan-native/phase-gap4/maploop.zt`), best of 7, ms:

| | old | 8-bit digits | 11-bit digits from 65536 keys |
|---|---|---|---|
| `for e in m` | 55 | 19 | 16 |
| `keys()` | 40 | 21 | 18 |

`resources.zt tokenize --runs 5 --scenarios "" --skip-selfbuild`:

| tokenize | zontan | c static | rust gnu | go | zt/best |
|---|---|---|---|---|---|
| wall | 0.225s | 0.297s | 0.177s | 0.358s | 1.27x (was 1.41x) |
| cpu | 0.215s | 0.289s | 0.175s | 0.512s | 1.23x |
| peak MB | 80.7 | 110.5 | 106.8 | 249.0 | 0.76x (was 1.03x) |

The machine was shared (load 4-5); a 3-run pass gave 1.33x. The remainder is recorded in goals.md gap 4.

## Counted pushes, carried-last min/max, zero-skipping clone (goal 4 gap 5, 2026-11-23)

Four changes (optimizations.md section of the same name): `min`/`max` read their operands from their homes, a
min/max recurrence folds the leaves that depend on the loop parameter last, a counted `push` loop reserves its trips
before the loop and stores at `j + d`, and `rt.clone` into fresh memory skips zero word pairs. Split in the container
(7000, hyperfine, `2026-11-23-zontan-gap5-impl/split.sh`), ms:

| part | C | f1e62c4 | 94c5064 (steps 1-3) | step 4 |
|---|---|---|---|---|
| whole grid | 151 | 237 | 200 | 194 |
| lcs + diagonal | 101 | 145 | 137 | 129 |
| edit_distance | 46 | 109 | 64 | 63 |
| zero table, one write per row | 50 | 88 | 88 | 17 |

`resources.zt grid --runs 5 --scenarios "" --skip-selfbuild`: zontan 0.228 s, C static 0.176 s = 1.30x wall (was
1.63x), 1.24x CPU, peak 439 MB = 1.06x. A/B of all programs against f1e62c4, best of 5: grid 0.771, tokenize 0.936,
the rest within noise (binary_trees: identical instructions, `make`/`count` 16 bytes earlier). Self-build 4.4 s
before and after (macOS).

## Line copy (goal 4 gap 6, 2026-11-24)

Known callbacks, fast paths, side cloning and an inline stream status check (optimizations.md "Known callbacks, fast
paths, side cloning, inline stream status"). `resources.zt --scenarios copy --langs zt,c,go --skip-selfbuild` in the
container (wall / cpu / max RSS):

| language | 200 MB | 2 GB |
|---|---|---|
| zt | 0.22s / 0.21s / 13 MB | 2.58s / 2.30s / 13 MB |
| c | 0.21s / 0.20s / 13 MB | 1.86s / 1.84s / 13 MB |
| go | 0.23s / 0.24s / 13 MB | 4.50s / 2.39s / 13 MB |

A/B of all programs against 9bf926f on the host (best of N): every ratio 0.97-1.03 except ledger 1.06. Self-build
macOS 4.60 -> 4.67 s.

## Math routines (goal 4 gap 13, 2026-11-24)

`bench/perf/limits/math.zt`, 40,000,000 calls each, macOS arm64, best of 5, seconds (base = main ec6f1b2; Go fusion
off = `-gcflags=all=-d=fmahash=n`):

| function | base | runtime passes | + exp by 2^k | + octant leaf, float NaN tests | + literal loads | Go | Go, fusion off | zt / Go | zt / Go fusion off |
|---|---|---|---|---|---|---|---|---|---|
| exp | 0.502 | 0.498 | 0.208 | 0.203 | 0.178 | 0.150 | 0.154 | 1.19x | 1.16x |
| sin | 0.371 | 0.232 | 0.237 | 0.203 | 0.181 | 0.132 | 0.158 | 1.37x | 1.15x |
| cos | 0.368 | 0.236 | 0.234 | 0.202 | 0.181 | 0.125 | 0.146 | 1.45x | 1.24x |
| log | 0.304 | 0.213 | 0.214 | 0.202 | 0.182 | 0.139 | 0.161 | 1.31x | 1.13x |
| atan2 | 0.382 | 0.300 | 0.302 | 0.287 | 0.257 | 0.179 | 0.183 | 1.44x | 1.40x |
| all five | 1.766 | 1.166 | 1.051 | 0.960 | 0.868 | 0.635 | 0.694 | 1.37x | 1.25x |

Outputs are bit-identical to the base at every step (`tests/native/math_bits`: raw bits at specials and six grids).
The 16 goal-4 programs stay within noise at each step (A/B in one container); self-build 4.73 -> 4.80 s.

Tried, no move (within 1%): one `atan_series` call site in `atan2` (four call levels -> two), runtime passes 24
(`infer_borrowed_params`) and 28 (`pair_float_operations`). `to_int` without its range checks (NaN check kept) is
2-3% on exp, sin and cos only. The loop itself is not the gap: with `abs` in place of `log` it runs 0.044 s (Go 0.054).

Literal loads: a C copy of `log` (`-ffp-contract=off`, 40M calls) is 0.14 s with `mov` + 3 `movk` + `fmov` constants
and 0.12 s with loads; independent calls run near the front-end limit, so instruction count matters there. adrp +
add + ldr gave 0.954 -> 0.883 for all five, adrp + ldr 0.859.

## Math routines rewritten (S7 M5, 2026-11-24)

`bench/perf/limits/run.py math` (macOS) and the same programs in `zontan-resources` (container), best of 5, 40,000,000
calls, seconds, load 3.7-4.3. `math_proto/math_proto.c` (constants from `tools/mathgen.py --c constants.h`) is the C
prototype of the same algorithms, built with `clang -O2 -ffp-contract=off` (unfused, prints Zontan's bits) and `=on`.

| function | macOS port | macOS zt | proto unfused | proto fused | Go | container port | container zt | proto unfused | proto fused | Go |
|---|---|---|---|---|---|---|---|---|---|---|
| exp | 0.176 | 0.157 | 0.105 | 0.089 | 0.148 | 0.186 | 0.157 | 0.084 | 0.076 | 0.170 |
| sin | 0.180 | 0.184 | 0.134 | 0.157 | 0.131 | 0.185 | 0.185 | 0.122 | 0.096 | 0.140 |
| cos | 0.179 | 0.193 | 0.132 | 0.155 | 0.124 | 0.178 | 0.188 | 0.123 | 0.097 | 0.132 |
| log | 0.182 | 0.159 | 0.125 | 0.110 | 0.136 | 0.179 | 0.159 | 0.116 | 0.091 | 0.168 |
| atan2 | 0.254 | 0.286 | 0.171 | 0.143 | 0.179 | 0.256 | 0.285 | 0.161 | 0.133 | 0.179 |
| all five | 0.849 | 0.841 | 0.617 | 0.604 | 0.627 | 0.849 | 0.846 | 0.565 | 0.451 | 0.814 |

Zontan is 1.34x Go on all five on macOS and 1.04x in the container (C libm 1.97x and 1.73x). Against the port: exp and
log faster (0.87-0.89x), cos 1.06-1.08x, atan2 1.11-1.13x slower, sin 1.00-1.02x; the new routines are correctly
rounded to 0.8 ulp where the port was off by up to 2289 ulp. The compiler gap (Zontan against the unfused prototype,
same bits) is 1.27-1.67x on macOS and 1.37-1.77x in the container; classification in docs/notes/s7-runtime.md §8.

## Safe-limit loop splitting (goal 4 gap 5 part 2, 2026-11-24)

A counted inner loop that indexes lists defined outside it is cloned: the clone runs while
`j < min(bound, len(x) - c, ...)` with no bounds checks, the original loop (all checks) finishes the rest
(optimizations.md "Safe-limit loop splitting"). Split in the container (7000, hyperfine mean of 10 runs,
`2026-11-23-zontan-gap5-impl/split.sh`), ms (user ms in parentheses):

| part | C | 9bf926f | 4703b58 (9c65505 after rebase) |
|---|---|---|---|
| whole grid | 150 (87) | 194 (133) | 191 (128) |
| lcs + diagonal | 105 (41) | 139 (74) | 133 (68) |
| edit_distance | 46 (45) | 65 (64) | 56 (55) |
| edit_distance written with two swapped rows | | 54 | 45 |
| zero table, one write per row | 59 (7) | 20 (15) | 20 (15) |

`resources.zt grid --runs 5 --scenarios "" --skip-selfbuild`: zontan 0.191 s, C static 0.154 s = 1.23x wall (was
1.30x), 1.22x CPU, peak 439 MB = 1.06x. A/B of all programs against 9bf926f, best of 5: grid 0.952, tokenize 0.941,
the rest within noise. stats reads +4-7% (best of 15): its `map_sum` has the same instructions 64 bytes later, and
stats built by 9bf926f with one or two extra statements in `main` moves between 412 and 450 ms, so this is code
layout. json's binary grows 157 -> 223 KB because 1.7 KB more code crosses a 64 KB segment boundary. Self-build on
macOS 5.01 -> 5.16 s (best of 3), the compiler binary 12.78 -> 12.85 MB.

## HTTP client, gap 1 part 2 (2026-11-24)

Three commits on main af18372: `rt.ascii_case` for `lower`/`upper` plus 16-byte `copy_bytes`, std.net request fast
paths, request building without temporaries. `resources.zt http --runs 5` in the container (langs zt, c, cs):

| build | zontan | C static | ratio |
|---|---|---|---|
| main af18372 | 0.430 s | 0.309 s | 1.39x |
| ascii_case + fast paths | 0.391 s | 0.318 s | 1.23x time, 1.26x CPU |
| no temporaries | 0.374 / 0.373 s | 0.299 / 0.298 s | 1.25x |

Earlier runs of the last build gave 1.26-1.28x when C measured 0.292-0.297 s; it sits on the 1.25x bar, within noise.
A/B of all 16 other programs (old and new `bin/zontan`, 7 runs): 0.977-1.010 except word_freq 0.929 and interp 1.027
(re-runs 1.002 / 1.039; interp touches no string code, so layout noise). Profile: user time is diffuse (slices and
allocations in the program's split, `read_fields`, `chunked_body`); 4 syscalls per iteration like C, kernel about half.
C++ uses `string_view`, so the rest of the gap is slice copies; the next lever is view slices (design-level).

## Web (std.web table app, 2026-11-26)

`bench/perf/web`: the js-framework-benchmark table (rows with id, label, selected flag; buttons create 1,000, create
10,000, append 1,000, update every 10th, clear, swap) in four versions: Zontan (`std.web`, keyed rows), hand-written
keyed JavaScript (one delegated click listener, no framework), React 18.3.1 (keyed, hooks, `memo` rows, production UMD
build) and Elm 0.19.1 (`--optimize`, `Html.Keyed`, minified with terser 5.36.0 as the Elm guide says). Labels come
from the row id, so the four pages produce the same DOM; the harness compares a digest of the table after a fixed
script and the run fails on a mismatch. Packages live in `~/.cache/zontan-native/web-bench/` (`npm install
--save-exact react@18.3.1 react-dom@18.3.1 elm@0.19.1-6 terser@5.36.0`, then `node node_modules/elm/install.js` for
the Elm binary); nothing from them is tracked.

Run: `nice -n 10 sh bench/perf/web/run.sh` (about 7 minutes; quiet machine; builds a tiny Zontan server from
`serve.zt`, which adds the two cross-origin isolation headers, one headless Chrome per page and mode, results back
by POST). `report.js` prints the tables below.

Method:

- One in-page harness (`bench.js`) for all four pages. It replaces `requestAnimationFrame` with a queue it flushes
  itself, so no frame waits for vsync. An operation is: dispatch a click on the real button or row link, wait one
  microtask, flush the frame queue, read `document.body.offsetHeight` (forced style and layout). Time =
  `performance.now()` around that (5 us resolution, the page is cross-origin isolated). Paint is not included.
- Each operation does an untimed setup (clear, or create 1,000 rows) and a 5 ms pause before the timed click; 5
  warm-up runs, then 25 timed runs, the median is reported. The nine operations: create 1,000 (from empty), replace
  1,000, update every 10th, select (row 3), swap (rows 2 and 999), remove (row 3), create 10,000 (from empty),
  append 1,000, clear.
- `view` + diff: on a page of 1,000 rows, 300 clicks alternate the selected row (two rows change per click);
  the harness wraps `web_frame` and `web_apply` of the wasm instance and reports the mean of (frame time minus time
  spent applying patches to the DOM). The time spent in the DOM calls is therefore left out.
- Start: each counter page (one button, "Clicked N times"; everything inline in one `.html`) is loaded 20 times in an
  iframe (3 warm-up rounds, pages interleaved, 100 ms apart); `shown` = `performance.now()` inside the frame when a
  `MutationObserver` first sees the button with its text (the same 3-line snippet is injected into all four copies
  that are timed; the sizes below are of the clean pages); `first paint` = first-contentful-paint. First paint is
  quantised by the 16.7 ms frame, so `shown` is the number to compare.
- Memory: Chrome with `--enable-precise-memory-info --js-flags=--expose-gc`; after `gc()` twice. `agent total` =
  `performance.measureUserAgentSpecificMemory()` (whole page: JS, DOM, wasm as Chrome attributes them); JS heap =
  `performance.memory.usedJSHeapSize`; wasm memory = `memory.buffer.byteLength` of the Zontan instance (allocated
  size, not resident size).
- Sizes: brotli quality 11 (Node's zlib) of the self-contained counter page.

Machine: Apple M4 Pro (macOS), Google Chrome 158.0.8127.37 headless, two full runs agree within 15% on every row except select of hand-written JavaScript (0.03 and 0.04 ms); the
tables are the second run.

| operation (ms, script + layout) | Zontan | JavaScript | React | Elm | Zontan / JS | Zontan / React |
|---|---:|---:|---:|---:|---:|---:|
| create 1,000 | 12.35 | 8.81 | 10.26 | 9.60 | 1.40x | 1.20x |
| replace 1,000 | 16.55 | 9.41 | 13.06 | 10.76 | 1.76x | 1.27x |
| update every 10th | 3.01 | 2.13 | 2.39 | 2.83 | 1.41x | 1.26x |
| select | 1.06 | 0.03 | 0.34 | 0.79 | 30.43x | 3.18x |
| swap | 1.79 | 0.61 | 9.45 | 1.41 | 2.96x | 0.19x |
| remove | 1.75 | 0.57 | 0.89 | 1.38 | 3.04x | 1.98x |
| create 10,000 | 139.45 | 97.68 | 189.88 | 116.12 | 1.43x | 0.73x |
| append 1,000 | 17.14 | 9.99 | 12.26 | 11.46 | 1.72x | 1.40x |
| clear | 3.61 | 1.00 | 2.98 | 1.34 | 3.61x | 1.21x |
| geomean | | | | | 2.73x | 1.12x |

Geomean against hand-written JavaScript: React 2.43x, Elm 1.94x, Zontan 2.73x. `view` + diff of 1,000 rows, two rows
changed: 0.71 ms (earlier measurement of `view` alone: 0.19 ms).

| counter page | raw B | brotli B | shown median ms | shown min ms | first paint median ms | first paint min ms |
|---|---:|---:|---:|---:|---:|---:|
| Zontan | 165,362 | 45,554 | 17.93 | 9.85 | 28.20 | 12.22 |
| JavaScript | 335 | 148 | 4.95 | 2.48 | 13.29 | 9.91 |
| React | 143,005 | 40,374 | 10.05 | 4.52 | 13.06 | 11.26 |
| Elm | 16,853 | 5,898 | 5.76 | 2.62 | 11.70 | 10.33 |

Zontan as separate files: `x.js` 11,874 B (3,413 brotli) + `x.wasm` 114,957 B (31,206 brotli). The `.html` carries the
module as base64, which is why its brotli size is 11 KB above the two files.

| memory (MiB) | Zontan | JavaScript | React | Elm |
|---|---:|---:|---:|---:|
| empty: agent total | 0.6 | 0.5 | 1.0 | 0.6 |
| empty: JS heap | 0.6 | 0.5 | 1.1 | 0.7 |
| empty: wasm memory | 1.3 | 0.0 | 0.0 | 0.0 |
| 1,000 rows: agent total | 1.9 | 1.5 | 3.6 | 3.2 |
| 1,000 rows: JS heap | 1.1 | 0.7 | 2.8 | 2.5 |
| 1,000 rows: wasm memory | 5.0 | 0.0 | 0.0 | 0.0 |
| 10,000 rows: agent total | 13.7 | 9.6 | 24.2 | 25.1 |
| 10,000 rows: JS heap | 5.6 | 1.5 | 16.1 | 17.0 |
| 10,000 rows: wasm memory | 52.0 | 0.0 | 0.0 | 0.0 |

### Stage 7 (2026-11-27, 85ee9b3)

Same method, same four pages, digests equal. Stage 7 changed the compiler, std.web and the host (see
[web](../../docs/notes/web.md) §16); the `.html` now carries the module as mapped text, not base64.

| operation (ms) | Zontan | JavaScript | React | Elm | Zontan / JS | Zontan / React |
|---|---:|---:|---:|---:|---:|---:|
| create 1,000 | 11.44 | 9.30 | 10.85 | 10.84 | 1.23x | 1.05x |
| replace 1,000 | 13.61 | 10.08 | 13.74 | 12.75 | 1.35x | 0.99x |
| update every 10th | 2.95 | 2.26 | 2.41 | 3.24 | 1.30x | 1.22x |
| select | 0.42 | 0.03 | 0.30 | 0.95 | 14.00x | 1.42x |
| swap | 1.26 | 0.68 | 9.63 | 1.68 | 1.85x | 0.13x |
| remove | 1.20 | 0.66 | 0.92 | 1.62 | 1.82x | 1.30x |
| create 10,000 | 123.86 | 101.33 | 225.43 | 99.29 | 1.22x | 0.55x |
| append 1,000 | 14.04 | 10.38 | 12.43 | 12.62 | 1.35x | 1.13x |
| clear | 2.07 | 1.09 | 2.54 | 1.59 | 1.90x | 0.82x |
| geomean | | | | | 1.90x | 0.81x |

Geomean against JavaScript: React 2.33x, Elm 2.07x. `view` + diff, 1,000 rows, two rows change: 0.097 ms.

| counter page | raw B | brotli B | shown median ms | shown min ms | first paint median ms | first paint min ms |
|---|---:|---:|---:|---:|---:|---:|
| Zontan | 110,669 | 27,592 | 3.83 | 3.41 | 13.77 | 11.25 |
| JavaScript | 335 | 148 | 2.55 | 2.23 | 12.64 | 9.75 |
| React | 143,005 | 40,374 | 3.90 | 3.57 | 13.56 | 10.29 |
| Elm | 16,853 | 5,898 | 2.82 | 2.49 | 12.88 | 10.19 |

Zontan as separate files: `x.js` 12,682 B (3,608 brotli) + `x.wasm` 92,435 B (22,445 brotli).

| memory (MiB) | Zontan | JavaScript | React | Elm |
|---|---:|---:|---:|---:|
| empty: agent total | 0.6 | 0.5 | 1.0 | 0.6 |
| empty: JS heap | 0.6 | 0.5 | 1.1 | 0.7 |
| empty: wasm memory | 1.3 | 0.0 | 0.0 | 0.0 |
| 1,000 rows: agent total | 1.9 | 1.5 | 3.6 | 3.2 |
| 1,000 rows: JS heap | 1.2 | 0.7 | 2.8 | 2.5 |
| 1,000 rows: wasm memory | 5.0 | 0.0 | 0.0 | 0.0 |
| 10,000 rows: agent total | 13.8 | 9.6 | 24.2 | 25.1 |
| 10,000 rows: JS heap | 5.7 | 1.5 | 16.1 | 17.0 |
| 10,000 rows: wasm memory | 36.0 | 0.0 | 0.0 | 0.0 |

## Zontan, C/C++, Rust and Go, 2026-11-27 (goal 4 re-measure on main 1350ca2)

`nice -n 10 bin/zontan run bench/perf/resources.zt --runs 3 --scenarios fanout,server,kv_server,hub,parallel,wordcount,copy,burst,spawn_heap,run_loop,run_capture,encode,hash,tls,tls_handshake,tls_conns`, linux-arm64 container on the M4 Pro, best of 3, one Docker at a time. The scenario `https` is not in this run: it hung in the first attempt (`download https://tls12.localhost:<port> 1073741824` idle at 0.1% CPU next to an idle Go fixture), cause open. Geomeans over the 17 goal-4 programs (nbody ... http_server, without `stats`, `hello`, `spawn`): time 0.86x best (0.77x C/C++, 0.81x Rust, 0.48x Go), CPU 0.95x best (0.85x, 0.89x, 0.46x); with `stats` as the 18th: time 0.85x best, CPU 0.97x. The geomean rows in the tables below cover all 20 rows and, for memory, only benches over 5 MB. Self-build 7.49 s and 7.89 s in two runs (498 MB peak, 16,029 KB binary); the 2026-11-18 sections record 4.6-4.8 s. The server table was printed twice: the first is `server`, the second `kv_server` (with `zt_plain`).

#### Time (best wall)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 0.234s | 0.299s | 0.286s | 0.228s | 0.230s | 0.303s | 0.228s (rust) | 1.03x | 0.82x | 1.03x | 0.77x |
| binary_trees | 0.095s | 0.278s | 0.275s | 0.490s | 0.296s | 0.371s | 0.275s (c static) | 0.34x | 0.34x | 0.32x | 0.26x |
| fannkuch | 0.144s | 0.133s | 0.134s | 0.145s | 0.163s | 0.132s | 0.132s (go) | 1.08x | 1.08x | 0.99x | 1.08x |
| spectral_norm | 0.213s | 0.266s | 0.261s | 0.212s | 0.212s | 0.293s | 0.212s (rust) | 1.01x | 0.82x | 1.01x | 0.73x |
| word_freq | 0.233s | 0.573s | 0.555s | 0.440s | 0.451s | 0.584s | 0.440s (rust) | 0.53x | 0.42x | 0.53x | 0.40x |
| interp | 0.341s | 0.404s | 0.399s | 0.692s | 0.418s | 0.410s | 0.399s (c static) | 0.85x | 0.85x | 0.82x | 0.83x |
| tokenize | 0.197s | 0.251s | 0.245s | 0.196s | 0.165s | 0.339s | 0.165s (rust gnu) | 1.19x | 0.81x | 1.19x | 0.58x |
| sort_structs | 0.116s | 0.338s | 0.326s | 0.287s | 0.338s | 0.757s | 0.287s (rust) | 0.41x | 0.36x | 0.41x | 0.15x |
| grid | 0.175s | 0.153s | 0.153s | 0.390s | 0.199s | 0.351s | 0.153s (c static) | 1.15x | 1.15x | 0.88x | 0.50x |
| json | 0.314s | 0.314s | 0.306s | 0.380s | 0.268s | 0.352s | 0.268s (rust gnu) | 1.17x | 1.02x | 1.17x | 0.89x |
| json_std | 0.265s | 0.317s | 0.309s | 0.373s | 0.272s | 0.364s | 0.272s (rust gnu) | 0.97x | 0.86x | 0.97x | 0.73x |
| ledger | 0.150s | 0.181s | 0.178s | 0.229s | 0.229s | 0.277s | 0.178s (c static) | 0.84x | 0.84x | 0.65x | 0.54x |
| report | 0.150s | 0.229s | 0.230s | 0.295s | 0.223s | 0.337s | 0.223s (rust gnu) | 0.67x | 0.66x | 0.67x | 0.45x |
| pipeline | 0.170s | 0.262s | 0.258s | 0.219s | 0.205s | 0.437s | 0.205s (rust gnu) | 0.83x | 0.66x | 0.83x | 0.39x |
| group_by | 0.192s | 0.282s | 0.263s | 0.341s | 0.243s | 0.457s | 0.243s (rust gnu) | 0.79x | 0.73x | 0.79x | 0.42x |
| stats | 0.213s | 0.316s | 0.309s | 0.587s | 0.574s | 0.585s | 0.309s (c static) | 0.69x | 0.69x | 0.37x | 0.36x |
| http | 0.377s | 0.288s | 0.289s | 0.702s | 0.368s | 1.734s | 0.288s (c) | 1.31x | 1.31x | 1.03x | 0.22x |
| http_server | 0.081s | 0.074s | 0.062s | 0.192s | 0.066s | 0.293s | 0.062s (c static) | 1.31x | 1.31x | 1.23x | 0.28x |
| hello | 0.001s | 0.001s | 0.000s | 0.001s | 0.001s | 0.001s | 0.000s (c static) | 1.18x | 1.18x | 1.06x | 0.67x |
| spawn | 0.075s | 0.084s | 0.076s | 0.090s | 0.089s | 0.001s | 0.001s (go) | 56.29x | 0.98x | 0.84x | 56.29x |
| **geomean** | | | | | | | | 0.85x | 0.77x | 0.77x | 0.47x |

#### CPU time (cgroup, best)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 0.229s | 0.287s | 0.286s | 0.228s | 0.229s | 0.304s | 0.228s (rust) | 1.01x | 0.80x | 1.01x | 0.76x |
| binary_trees | 0.092s | 0.274s | 0.273s | 0.487s | 0.292s | 0.636s | 0.273s (c static) | 0.34x | 0.34x | 0.32x | 0.14x |
| fannkuch | 0.139s | 0.132s | 0.132s | 0.141s | 0.158s | 0.132s | 0.132s (c static) | 1.05x | 1.05x | 0.98x | 1.05x |
| spectral_norm | 0.209s | 0.258s | 0.259s | 0.211s | 0.211s | 0.292s | 0.211s (rust gnu) | 0.99x | 0.81x | 0.99x | 0.72x |
| word_freq | 0.226s | 0.572s | 0.545s | 0.437s | 0.442s | 0.664s | 0.437s (rust) | 0.52x | 0.41x | 0.52x | 0.34x |
| interp | 0.335s | 0.401s | 0.397s | 0.669s | 0.411s | 0.413s | 0.397s (c static) | 0.84x | 0.84x | 0.82x | 0.81x |
| tokenize | 0.195s | 0.244s | 0.241s | 0.192s | 0.164s | 0.479s | 0.164s (rust gnu) | 1.19x | 0.81x | 1.19x | 0.41x |
| sort_structs | 0.236s | 0.330s | 0.325s | 0.281s | 0.335s | 0.780s | 0.281s (rust) | 0.84x | 0.73x | 0.84x | 0.30x |
| grid | 0.169s | 0.148s | 0.142s | 0.379s | 0.194s | 0.358s | 0.142s (c static) | 1.19x | 1.19x | 0.87x | 0.47x |
| json | 0.308s | 0.311s | 0.303s | 0.368s | 0.264s | 0.545s | 0.264s (rust gnu) | 1.17x | 1.02x | 1.17x | 0.57x |
| json_std | 0.259s | 0.315s | 0.303s | 0.365s | 0.272s | 0.564s | 0.272s (rust gnu) | 0.95x | 0.86x | 0.95x | 0.46x |
| ledger | 0.153s | 0.179s | 0.176s | 0.219s | 0.227s | 0.308s | 0.176s (c static) | 0.87x | 0.87x | 0.70x | 0.50x |
| report | 0.232s | 0.224s | 0.226s | 0.286s | 0.222s | 0.373s | 0.222s (rust gnu) | 1.05x | 1.04x | 1.05x | 0.62x |
| pipeline | 0.248s | 0.258s | 0.257s | 0.216s | 0.201s | 0.437s | 0.201s (rust gnu) | 1.24x | 0.97x | 1.24x | 0.57x |
| group_by | 0.248s | 0.282s | 0.262s | 0.340s | 0.242s | 0.511s | 0.242s (rust gnu) | 1.03x | 0.95x | 1.03x | 0.49x |
| stats | 0.424s | 0.305s | 0.303s | 0.572s | 0.568s | 0.638s | 0.303s (c static) | 1.40x | 1.40x | 0.75x | 0.66x |
| http | 0.370s | 0.287s | 0.288s | 0.691s | 0.366s | 1.896s | 0.287s (c) | 1.29x | 1.29x | 1.01x | 0.19x |
| http_server | 0.242s | 0.199s | 0.191s | 0.641s | 0.225s | 0.766s | 0.191s (c static) | 1.27x | 1.27x | 1.08x | 0.32x |
| hello | 0.000s | 0.000s | 0.000s | 0.000s | 0.001s | 0.001s | 0.000s (c static) | 0.99x | 0.99x | 0.93x | 0.52x |
| spawn | 0.065s | 0.073s | 0.071s | 0.081s | 0.077s | 0.001s | 0.001s (go) | 48.65x | 0.92x | 0.85x | 48.65x |
| **geomean** | | | | | | | | 0.97x | 0.88x | 0.88x | 0.47x |

#### Peak memory (cgroup memory.peak, MB; geomean over benches > 5 MB)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 0.4 | 0.5 | 0.3 | 0.3 | 0.3 | 1.5 | 0.3 (rust gnu) | 1.41x | 1.32x | 1.41x | 0.25x |
| binary_trees | 8.4 | 16.3 | 16.3 | 17.7 | 16.4 | 19.7 | 16.3 (c static) | 0.52x | 0.52x | 0.51x | 0.43x |
| fannkuch | 0.4 | 0.5 | 0.3 | 0.3 | 0.3 | 1.6 | 0.3 (rust gnu) | 1.43x | 1.12x | 1.43x | 0.25x |
| spectral_norm | 0.5 | 0.3 | 0.4 | 0.5 | 0.5 | 2.1 | 0.3 (c) | 1.91x | 1.91x | 1.03x | 0.24x |
| word_freq | 79.4 | 366.6 | 366.3 | 446.2 | 575.9 | 510.9 | 366.3 (c static) | 0.22x | 0.22x | 0.18x | 0.16x |
| interp | 0.4 | 0.5 | 0.3 | 1.0 | 0.5 | 7.0 | 0.3 (c static) | 1.49x | 1.49x | 0.79x | 0.06x |
| tokenize | 80.7 | 110.5 | 110.5 | 106.6 | 106.8 | 221.4 | 106.6 (rust) | 0.76x | 0.73x | 0.76x | 0.36x |
| sort_structs | 115.6 | 115.8 | 115.6 | 131.2 | 158.9 | 115.4 | 115.4 (go) | 1.00x | 1.00x | 0.88x | 1.00x |
| grid | 438.8 | 412.8 | 412.8 | 440.2 | 413.1 | 1011.2 | 412.8 (c) | 1.06x | 1.06x | 1.06x | 0.43x |
| json | 193.6 | 447.4 | 447.3 | 472.7 | 498.4 | 335.3 | 335.3 (go) | 0.58x | 0.43x | 0.41x | 0.58x |
| json_std | 193.6 | 447.4 | 447.3 | 472.8 | 498.4 | 342.1 | 342.1 (go) | 0.57x | 0.43x | 0.41x | 0.57x |
| ledger | 220.8 | 156.3 | 156.2 | 196.2 | 248.3 | 194.4 | 156.2 (c static) | 1.41x | 1.41x | 1.13x | 1.14x |
| report | 146.9 | 164.1 | 163.9 | 158.0 | 160.3 | 179.5 | 158.0 (rust) | 0.93x | 0.90x | 0.93x | 0.82x |
| pipeline | 384.4 | 382.5 | 382.5 | 382.5 | 382.5 | 384.3 | 382.5 (c) | 1.01x | 1.01x | 1.01x | 1.00x |
| group_by | 117.3 | 85.1 | 84.9 | 128.3 | 124.7 | 166.0 | 84.9 (c static) | 1.38x | 1.38x | 0.94x | 0.71x |
| stats | 32.6 | 30.9 | 30.9 | 46.2 | 46.3 | 85.5 | 30.9 (c) | 1.05x | 1.05x | 0.70x | 0.38x |
| http | 0.5 | 0.6 | 0.3 | 1.3 | 0.3 | 7.7 | 0.3 (c static) | 1.83x | 1.83x | 1.83x | 0.06x |
| http_server | 1.7 | 1.5 | 1.3 | 1.9 | 1.5 | 8.4 | 1.3 (c static) | 1.31x | 1.31x | 1.09x | 0.20x |
| hello | 0.3 | 0.3 | 0.3 | 0.3 | 0.3 | 1.3 | 0.3 (c) | 1.07x | 1.07x | 1.07x | 0.23x |
| spawn | 4.2 | 4.0 | 4.1 | 3.0 | 4.4 | 1.8 | 1.8 (go) | 2.36x | 1.05x | 1.40x | 2.36x |
| **geomean** | | | | | | | | 0.79x | 0.75x | 0.67x | 0.56x |

#### Ceiling columns (time, never gated): clang -O3 -mcpu=apple-m4, rustc target-cpu=apple-m4 (glibc); native resolves to generic in the VM

| program | zontan | best | c -O3 m4 | rust m4 | ceiling/best | zt/ceiling |
|---|---|---|---|---|---|---|
| nbody | 0.234s | 0.228s (rust) | 0.217s | 0.240s | 0.95x | 1.08x |
| binary_trees | 0.095s | 0.275s (c static) | 0.279s | 0.295s | 1.01x | 0.34x |
| fannkuch | 0.144s | 0.132s (go) | 0.132s | 0.155s | 1.00x | 1.09x |
| spectral_norm | 0.213s | 0.212s (rust) | 0.264s | 0.209s | 0.99x | 1.02x |
| word_freq | 0.233s | 0.440s (rust) | 0.427s | 0.443s | 0.97x | 0.55x |
| interp | 0.341s | 0.399s (c static) | 0.395s | 0.411s | 0.99x | 0.86x |
| tokenize | 0.197s | 0.165s (rust gnu) | 0.254s | 0.165s | 1.00x | 1.20x |
| sort_structs | 0.116s | 0.287s (rust) | 0.334s | 0.284s | 0.99x | 0.41x |
| grid | 0.175s | 0.153s (c static) | 0.154s | 0.194s | 1.01x | 1.14x |
| json | 0.314s | 0.268s (rust gnu) | 0.316s | 0.266s | 0.99x | 1.18x |
| json_std | 0.265s | 0.272s (rust gnu) | 0.319s | 0.279s | 1.03x | 0.95x |
| ledger | 0.150s | 0.178s (c static) | 0.181s | 0.238s | 1.02x | 0.83x |
| report | 0.150s | 0.223s (rust gnu) | 0.223s | 0.222s | 0.99x | 0.68x |
| pipeline | 0.170s | 0.205s (rust gnu) | 0.268s | 0.213s | 1.04x | 0.80x |
| group_by | 0.192s | 0.243s (rust gnu) | 0.277s | 0.246s | 1.01x | 0.78x |
| stats | 0.213s | 0.309s (c static) | 0.287s | 0.590s | 0.93x | 0.74x |
| http | 0.377s | 0.288s (c) | 0.306s | 0.369s | 1.06x | 1.23x |
| http_server | 0.081s | 0.062s (c static) | 0.056s | 0.072s | 0.90x | 1.46x |
| hello | 0.001s | 0.000s (c static) | 0.001s | 0.001s | 1.35x | 0.87x |
| spawn | 0.075s | 0.001s (go) | 0.077s | 0.091s | 58.27x | 0.97x |
| **geomean** | | | | | | 0.85x |

#### Binary size (KB, stripped in parentheses) and compile (wall, compiler peak MB)

| program | zontan | c | c static | rust | rust gnu | go | zontan build | c build | rust build | go build |
|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 145 (128) | 69 (66) | 757 (648) | 4763 (452) | 4543 (389) | 2352 (1580) | 0.10s, 28 | 0.07s, 26 | 0.16s, 72 | 1.88s, 320 |
| binary_trees | 146 (128) | 69 (66) | 757 (648) | 4759 (452) | 4475 (325) | 2354 (1580) | 0.09s, 28 | 0.05s, 25 | 0.12s, 71 | 0.10s, 37 |
| fannkuch | 147 (128) | 69 (66) | 757 (648) | 4759 (452) | 4475 (325) | 2355 (1580) | 0.09s, 28 | 0.06s, 25 | 0.13s, 71 | 0.09s, 36 |
| spectral_norm | 147 (128) | 69 (66) | 757 (648) | 4763 (452) | 4543 (389) | 2350 (1580) | 0.09s, 27 | 0.06s, 26 | 0.15s, 72 | 0.09s, 37 |
| word_freq | 150 (128) | 75 (66) | 2265 (1673) | 4773 (452) | 4553 (389) | 2360 (1580) | 0.10s, 28 | 0.39s, 63 | 0.17s, 79 | 0.09s, 35 |
| interp | 148 (128) | 69 (66) | 757 (648) | 4759 (452) | 4476 (325) | 2352 (1580) | 0.09s, 27 | 0.06s, 25 | 0.13s, 72 | 0.08s, 37 |
| tokenize | 149 (128) | 73 (66) | 2263 (1673) | 4771 (452) | 4551 (389) | 2352 (1580) | 0.10s, 27 | 0.33s, 63 | 0.16s, 78 | 0.09s, 38 |
| sort_structs | 148 (128) | 75 (66) | 2265 (1673) | 4766 (452) | 4546 (389) | 2358 (1580) | 0.09s, 28 | 0.50s, 59 | 0.16s, 78 | 0.09s, 38 |
| grid | 145 (128) | 69 (66) | 757 (648) | 4759 (452) | 4476 (325) | 2351 (1580) | 0.09s, 27 | 0.05s, 25 | 0.15s, 72 | 0.08s, 39 |
| json | 218 (192) | 83 (66) | 2271 (1673) | 4768 (452) | 4549 (389) | 2441 (1644) | 0.11s, 29 | 0.56s, 78 | 0.22s, 83 | 0.11s, 42 |
| json_std | 229 (192) | 83 (66) | 2271 (1673) | 4769 (452) | 4549 (389) | 2441 (1644) | 0.13s, 29 | 0.58s, 78 | 0.21s, 83 | 0.10s, 39 |
| ledger | 152 (128) | 75 (66) | 2265 (1673) | 4777 (452) | 4557 (389) | 2365 (1580) | 0.11s, 28 | 0.44s, 65 | 0.20s, 83 | 0.08s, 38 |
| report | 152 (128) | 74 (66) | 2465 (1865) | 4774 (452) | 4554 (389) | 2374 (1580) | 0.10s, 28 | 0.39s, 59 | 0.18s, 80 | 0.09s, 37 |
| pipeline | 147 (128) | 69 (66) | 757 (648) | 4764 (452) | 4544 (389) | 2351 (1580) | 0.09s, 28 | 0.06s, 26 | 0.17s, 75 | 0.08s, 36 |
| group_by | 150 (128) | 77 (66) | 2267 (1673) | 4776 (452) | 4557 (389) | 2373 (1580) | 0.10s, 27 | 0.50s, 69 | 0.17s, 83 | 0.08s, 39 |
| stats | 148 (128) | 69 (66) | 757 (648) | 4764 (452) | 4544 (389) | 2448 (1644) | 0.09s, 28 | 0.06s, 26 | 0.16s, 72 | 0.08s, 35 |
| http | 290 (256) | 80 (67) | 2269 (1673) | 4887 (516) | 4554 (389) | 5293 (3598) | 0.13s, 31 | 0.52s, 69 | 0.30s, 82 | 2.37s, 301 |
| http_server | 360 (320) | 77 (67) | 2349 (1737) | 4913 (516) | 4572 (389) | 8240 (5675) | 0.14s, 33 | 0.53s, 75 | 0.23s, 80 | 0.18s, 72 |
| hello | 144 (128) | 69 (66) | 689 (584) | 4689 (388) | 4470 (325) | 2275 (1515) | 0.08s, 27 | 0.03s, 24 | 0.07s, 64 | 0.07s, 35 |
| spawn | 147 (128) | 69 (66) | 841 (712) | 4780 (452) | 4555 (389) | 2350 (1580) | 0.08s, 27 | 0.05s, 25 | 0.16s, 71 | 0.08s, 37 |

startup zt: 0.091 ms wall, 0.081 ms cpu per hello run
startup rs: 0.099 ms wall, 0.092 ms cpu per hello run
startup gnu: 0.226 ms wall, 0.215 ms cpu per hello run
startup c: 0.201 ms wall, 0.180 ms cpu per hello run
startup cs: 0.123 ms wall, 0.105 ms cpu per hello run
startup go: 0.448 ms wall, 0.543 ms cpu per hello run
startup cn: 0.189 ms wall, 0.178 ms cpu per hello run
startup rn: 0.210 ms wall, 0.203 ms cpu per hello run
self-build: 7.49s, 498 MB peak, binary 16029 KB

#### fanout: 1000 concurrent GETs, backend answers after 50 ms (wall / cpu / total peak)

| language | result | output |
|---|---|---|
| zt | 0.09s / 0.07s cpu / 66 MB | 1000 395925459 |
| rs | 0.09s / 0.07s cpu / 38 MB | 1000 395925459 |
| c | 0.10s / 0.07s cpu / 47 MB | 1000 395925459 |
| go | 0.12s / 0.06s cpu / 37 MB | 1000 395925459 |

#### server: 1000 keep-alive connections, wrk 10 s, server on 2 cores

| language | requests/s | p50 ms | p99 ms | socket errors | cpu us/request | idle MB | 1000 idle conns MB | peak MB |
|---|---|---|---|---|---|---|---|---|
| zt | 412157 | 2.19 | 5.29 | 0 | 4.8 | 0.2 | 66.5 | 74 |
| rs | 290136 | 3.02 | 938.29 | 0 | 6.8 | 0.4 | 97.5 | 102 |
| c | 411509 | 1.13 | 3.43 | 0 | 4.5 | 0.3 | 43.7 | 48 |
| go | 255122 | 3.62 | 8.36 | 996 | 7.3 | 0.9 | 22.9 | 40 |

#### server: 1000 keep-alive connections, wrk 10 s, server on 2 cores

| language | requests/s | p50 ms | p99 ms | socket errors | cpu us/request | idle MB | 1000 idle conns MB | peak MB |
|---|---|---|---|---|---|---|---|---|
| zt | 406798 | 2.21 | 6.63 | 0 | 4.9 | 0.2 | 70.9 | 78 |
| rs | 392868 | 1.99 | 39.76 | 996 | 5.0 | 0.1 | 97.8 | 102 |
| c | 412543 | 1.12 | 2.98 | 0 | 4.3 | 0.6 | 43.8 | 48 |
| go | 258423 | 3.53 | 8.16 | 989 | 7.2 | 0.9 | 23.0 | 44 |
| zt_plain | 413357 | 1.09 | 3.09 | 0 | 4.6 | 0.2 | 66.7 | 75 |

#### hub: 1000 clients, one line per millisecond to all others, 10 s, server on 2 cores

| language | delivered / expected | p50 ms | p99 ms | cpu us/delivery | peak MB |
|---|---|---|---|---|---|
| zt | 9989944 / 9990000 | 30.59 | 150.12 | 1.91 | 165 |
| go | 8590401 / 8590401 | 1.89 | 10.65 | 1.99 | 37 |

#### parallel: Collatz steps over 1..n in chunks (wall / cpu / peak)

| language | sum 1 | sum 4 | speedup | list 1 | list 4 | speedup | list - sum at 4 |
|---|---|---|---|---|---|---|---|
| zt | 0.45s / 0.44s cpu / 1 MB | 0.14s / 0.50s cpu / 1 MB | 3.25x | 0.16s / 0.52s cpu / 62 MB | 0.16s / 0.53s cpu / 54 MB | 1.00x | 0.02s |
| zt natural (`ZONTAN_CPUS` 1 / 4) | - | - | - | 0.47s / 0.46s cpu / 31 MB | 0.14s / 0.51s cpu / 31 MB | 3.25x | - |
| zt natural sum (`ZONTAN_CPUS` 1 / 4) | 0.45s / 0.44s cpu / 0 MB | 0.14s / 0.50s cpu / 1 MB | 3.34x | - | - | - | - |
| rs | 0.41s / 0.41s cpu / 1 MB | 0.13s / 0.46s cpu / 1 MB | 3.16x | 0.44s / 0.43s cpu / 62 MB | 0.14s / 0.48s cpu / 39 MB | 3.04x | 0.01s |
| c | 0.42s / 0.41s cpu / 1 MB | 0.13s / 0.46s cpu / 1 MB | 3.24x | 0.44s / 0.43s cpu / 62 MB | 0.14s / 0.48s cpu / 39 MB | 3.03x | 0.02s |
| go | 0.62s / 0.61s cpu / 2 MB | 0.19s / 0.68s cpu / 2 MB | 3.29x | 0.65s / 0.64s cpu / 63 MB | 0.22s / 0.72s cpu / 119 MB | 2.95x | 0.03s |

#### wordcount: stdin line by line; zt_file: `read_lines(path)`; zt_read_file, zt_read_bytes: `read_file`, `read_bytes` alone (wall / cpu / max RSS)

| language | 200 MB | 2 GB | RSS 2GB / RSS 200MB |
|---|---|---|---|
| zt | 0.68s / 0.66s / 14 MB | 6.48s / 6.47s / 14 MB | 1.00x |
| rs | 1.02s / 1.00s / 14 MB | 9.93s / 9.90s / 14 MB | 1.00x |
| c | 1.77s / 1.76s / 14 MB | 17.52s / 17.51s / 14 MB | 1.00x |
| go | 1.17s / 1.34s / 14 MB | 11.29s / 12.91s / 14 MB | 1.00x |
| zt_file | 0.66s / 0.65s / 14 MB | 6.44s / 6.42s / 14 MB | 1.00x |
| zt_read_file | 0.07s / 0.07s / 191 MB | 0.66s / 0.65s / 1907 MB | 10.00x |
| zt_read_bytes | 0.05s / 0.04s / 191 MB | 0.41s / 0.40s / 1907 MB | 10.00x |

#### copy: line-by-line file copy, `read_lines` + `write` / BufWriter / bufio.Writer (wall / cpu / max RSS)

| language | 200 MB | 2 GB | same size |
|---|---|---|---|
| zt | 0.19s / 0.18s / 14 MB | 1.63s / 1.60s / 14 MB | yes |
| rs | 0.38s / 0.37s / 14 MB | 3.53s / 3.50s / 14 MB | yes |
| c | 0.20s / 0.19s / 14 MB | 2.35s / 1.68s / 14 MB | yes |
| go | 0.21s / 0.21s / 14 MB | 1.76s / 1.85s / 14 MB | yes |

#### burst: 5 rounds of 1M strings + map, then idle (RSS in MB)

| language | peak (VmHWM) | RSS after rounds | RSS 1 s later | output |
|---|---|---|---|---|
| zt | 102 | 102 | 102 | 126926950 true |
| rs | 149 | 2 | 2 | 126926950 true |
| c | 136 | 136 | 136 | 126926950 true |
| go | 184 | 137 | 137 | 126926950 true |

#### spawn_heap: spawn + wait of a trivial task with a live heap

| language | us per spawn, 0 MB heap (wall / cpu) | us per spawn, 200 MB heap (wall / cpu) | peak MB at 200 MB, 2000 spawns |
|---|---|---|---|
| zt | 38 / 32 | 31 / 31 | 222 |
| rs | 46 / 41 | 44 / 43 | 217 |
| c | 38 / 33 | 36 / 37 | 188 |
| go | 0 / 0 | -3 / 1 | 183 |

#### run_loop: run("true") with a live heap

| language | us per run, 0 MB heap (wall / cpu) | us per run, 200 MB heap (wall / cpu) | peak MB at 200 MB, 1000 runs |
|---|---|---|---|
| zt | 168 / 170 | 150 / 160 | 222 |
| rs | 171 / 164 | 162 / 166 | 220 |
| go | 210 / 270 | 213 / 272 | 190 |

#### run_capture: capture `cat` of a 100 MB file (wall / cpu / max RSS)

| language | result | output |
|---|---|---|
| zt | 0.12s / 0.11s / 129 MB | 100000024 0 |
| rs | 0.07s / 0.07s / 96 MB | 100000024 0 |
| go | 0.14s / 0.17s / 259 MB | 100000024 0 |

#### encode: 256 MB of random bytes, best of the runs (seconds, measured inside the program)

| language | hex | from_hex | base64 | from_base64 | peak MB | output |
|---|---|---|---|---|---|---|
| zt | 0.113 | 0.117 | 0.095 | 0.102 | 1625 | checked 268435456 bytes: hex 536870912 base64 357913944 round trips true |
| go | 0.270 | 0.173 | 0.138 | 0.100 | 2144 | checked 268435456 bytes: hex 536870912 base64 357913944 round trips true |

#### hash: 256 MB of random bytes (seconds measured inside the program; ns per call for the 64-byte rows)

| language | md5 | sha1 | sha256 | sha512 | sha256 streamed | hmac_sha256 | sha256 of 64 bytes ns | hmac_sha256 of 64 bytes ns | peak MB | streamed peak MB |
|---|---|---|---|---|---|---|---|---|---|---|---|
| zt | 0.279 | 0.085 | 0.086 | 0.149 | 0.134 | 0.078 | 40 | 226 | 257 | 1 |
| go | 0.287 | 0.078 | 0.079 | 0.142 | 0.122 | 0.079 | 100 | 274 | 519 | 8 |

#### path: 1,000,000 calls of each std.path function against Go's path and path/filepath (base, dir and ext of a cleaned path; under is IsLocal and Join), ns per call measured inside the program (best run)

Linux arm64 container (Colima, 2026-12-11, 3 runs of the harness, clean_messy 0.99x to 1.02x between runs; allocations are not reported: Zontan has no allocation counter):

| language | clean | clean_messy | join | base | dir | ext | relative | under | cpu s |
|---|---|---|---|---|---|---|---|---|---|
| zt | 18 | 64 | 37 | 30 | 30 | 25 | 73 | 102 | 0.387 |
| go | 28 | 63 | 52 | 33 | 50 | 29 | 89 | 150 | 0.535 |
| zt/go | 0.64x | 1.02x | 0.71x | 0.91x | 0.60x | 0.86x | 0.82x | 0.68x | 0.72x |

Linux x86-64 container on the Ubuntu host (2026-12-11, 5 runs): bar missed on three rows.

| language | clean | clean_messy | join | base | dir | ext | relative | under | cpu s |
|---|---|---|---|---|---|---|---|---|---|
| zt | 27 | 107 | 60 | 51 | 51 | 39 | 151 | 178 | 0.671 |
| go | 43 | 92 | 71 | 44 | 66 | 39 | 116 | 218 | 0.744 |
| zt/go | 0.63x | 1.16x | 0.85x | 1.16x | 0.77x | 1.00x | 1.30x | 0.82x | 0.90x |

#### url: 1,000,000 calls of each std.url function against Go's net/url (parse of an 88-byte and of a 19-byte URL, resolve, encode and decode against PathEscape and PathUnescape, pairs and value against ParseQuery and Get, text against Values.Encode), ns per call measured inside the program (best run)

Linux arm64 container (Colima, 2026-12-17, 5 runs, load average 2-6, main and branch `url-parse-perf` in one sitting). Bar missed on one row: encode (cause: one word write per byte). Before the branch the same sitting gave parse 290 (1.72x), parse_short 131 (1.44x), resolve 433 (1.24x). What moved them: `read` checks for control and escape bytes, a plain host and the authority's backslash, space and `@` eight bytes at a time and walks byte by byte only when one is there; `split_url` finds its delimiters eight at a time; `Reading` records where the parts are, so an unchanged URL is not sliced; `without_dots` copies the path up to its first dot segment once. A/B in two rounds: dropping the authority pass costs parse_short about 5 ns, dropping the spans costs resolve 12-20 ns. Allocations are not reported.

| language | parse | parse_short | resolve | encode | decode | pairs | value | text | cpu s |
|---|---|---|---|---|---|---|---|---|---|
| zt | 124 | 76 | 210 | 203 | 177 | 149 | 71 | 96 | 1.134 |
| go | 166 | 92 | 342 | 137 | 197 | 202 | 206 | 192 | 1.663 |
| zt/go | 0.75x | 0.83x | 0.61x | 1.48x | 0.90x | 0.74x | 0.34x | 0.50x | 0.68x |

`resources.zt` reads its work directory from `ZT_RESOURCES_DIR` when set (default `~/.cache/zontan-native/resources`), so a symlinked cache that the Colima VM cannot mount can be bypassed.

#### tls: AEADs over 256 MB (ms measured inside the program, fresh outputs), X25519 us per call

| language | aes-128-gcm seal | aes-128-gcm open | aes-128-gcm open in place | chacha20-poly1305 seal | chacha20-poly1305 open | x25519 us | peak MB |
|---|---|---|---|---|---|---|---|
| zt | 80.4 | 60.0 | - | 560.6 | 547.7 | 30 | 514 |
| go | 84.3 | 64.5 | 25.7 | 229.4 | 188.1 | 22 | 776 |
| go purego | 1366.6 | 1355.2 | 1306.1 | 336.8 | 301.8 | 22 | 776 |

#### tls signatures: us per verify on Wycheproof samples, ECDSA first call in a fresh process

| language | rsa-2048 pkcs1v15 verify | rsa-4096 pkcs1v15 verify | rsa-2048 pss verify | ecdsa p-256 verify | ecdsa p-384 verify | ecdsa p-521 verify | ecdsa p-256 first call | ecdsa p-384 first call | ecdsa p-521 first call |
|---|---|---|---|---|---|---|---|---|---|
| zt | 40 | 144 | 41 | 57 | 179 | 341 | 85 | 209 | 398 |
| go | 21 | 101 | 22 | 33 | 319 | 847 | 42 | 1203 | 2992 |
| go purego | 26 | 101 | 27 | 104 | 321 | 844 | 121 | 1194 | 3051 |

#### tls_handshake: sequential connect_tls + close to the Go fixture, ms per handshake (wall / client cpu)

| language | site | wall ms | cpu ms | peak MB | output |
|---|---|---|---|---|---|
| zt | ecdsa-chain | 0.523 | 0.409 | 1 | 2000 handshakes with ecdsa-chain.localhost |
| zt | rsa-chain | 1.371 | 0.261 | 1 | 2000 handshakes with rsa-chain.localhost |
| zt | tls12 | 0.591 | 0.442 | 1 | 2000 handshakes with tls12.localhost |
| zt | tls12-rsa | 1.152 | 0.298 | 1 | 2000 handshakes with tls12-rsa.localhost |
| zt | p256 | 0.501 | 0.370 | 1 | 2000 handshakes with p256.localhost |
| go | ecdsa-chain | 1.131 | 0.720 | 9 | 2000 handshakes with ecdsa-chain.localhost |
| go | rsa-chain | 1.892 | 0.393 | 9 | 2000 handshakes with rsa-chain.localhost |
| go | tls12 | 1.269 | 0.779 | 8 | 2000 handshakes with tls12.localhost |
| go | tls12-rsa | 1.694 | 0.467 | 9 | 2000 handshakes with tls12-rsa.localhost |
| go | p256 | 0.744 | 0.422 | 9 | 2000 handshakes with p256.localhost |
| zt/go | ecdsa-chain | 0.46x | 0.57x | | |
| zt/go | rsa-chain | 0.72x | 0.66x | | |
| zt/go | tls12 | 0.47x | 0.57x | | |
| zt/go | tls12-rsa | 0.68x | 0.64x | | |
| zt/go | p256 | 0.67x | 0.88x | | |

#### tls_conns: RSS with open TLS connections to the fixture (MB)

| language | 0 connections | 100 connections | added |
|---|---|---|---|
| zt | 0.3 | 1.4 | 1.1 |
| go | 4.0 | 9.4 | 5.3 |


## Zontan at one core, C/C++, Rust and Go, 2026-11-28 (goal 4 programs on main 2974cce plus the bench change)

`nice -n 10 bin/zontan run bench/perf/resources.zt --runs 3 --scenarios "" --skip-selfbuild`, linux-arm64 container on the M4 Pro, best of 3, one Docker job, load 3.78 at the start, no other container at the end. Programs only. The Zontan columns run with `ZONTAN_CPUS=1` (the baselines are single-threaded already), as [d2-parallel](../../docs/notes/d2-parallel.md) §15 and goal 4 require; the last table runs the same binary with every core of the container (D2 on). This section replaces the program rows of the 2026-11-27 section above, whose Zontan wall times included D2 (sort_structs 0.116 s, stats 0.213 s, report 0.150 s, pipeline 0.170 s, group_by 0.192 s against CPU 0.25-0.42 s). The compiler also gained the map-takes fixes (a5917e4, f1348b6) since 1350ca2, which is why both modes are measured in this one run.

Geomeans, Zontan / best (C/C++, Rust, Go): time over the 17 programs 0.91x (0.83x, 0.87x, 0.51x), with `stats` 0.93x; CPU 0.91x (0.83x, 0.87x, 0.45x), with `stats` 0.93x; peak over programs above 5 MB 0.77x (0.72x, 0.66x, 0.58x), with `stats` 0.78x. 2026-11-27 (D2 on, other compiler): time 0.86x, CPU 0.95x, peak 0.79x. Over the bars: time http 1.30x, stats 1.26x (over 1.25x), grid 1.24x, tokenize 1.17x, json 1.14x (over 1.10x); CPU http 1.30x, stats 1.25x, tokenize 1.22x, grid 1.19x, http_server 1.18x. Peak: ledger 1.41x, group_by 1.38x against C++. D2 speeds up five programs (stats 1.73x, sort_structs 1.80x, report 1.47x, pipeline 1.37x, group_by 1.21x wall) at 1.05-1.11x the CPU; the other programs stay within 1.06x.

#### Time (best wall)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 0.231s | 0.290s | 0.299s | 0.228s | 0.231s | 0.311s | 0.228s (rust) | 1.01x | 0.80x | 1.01x | 0.74x |
| binary_trees | 0.101s | 0.278s | 0.276s | 0.499s | 0.302s | 0.431s | 0.276s (c static) | 0.37x | 0.37x | 0.34x | 0.23x |
| fannkuch | 0.142s | 0.135s | 0.133s | 0.146s | 0.170s | 0.137s | 0.133s (c static) | 1.07x | 1.07x | 0.97x | 1.04x |
| spectral_norm | 0.215s | 0.265s | 0.262s | 0.214s | 0.219s | 0.303s | 0.214s (rust) | 1.01x | 0.82x | 1.01x | 0.71x |
| word_freq | 0.238s | 0.571s | 0.567s | 0.463s | 0.467s | 0.591s | 0.463s (rust) | 0.51x | 0.42x | 0.51x | 0.40x |
| interp | 0.349s | 0.420s | 0.407s | 0.706s | 0.423s | 0.425s | 0.407s (c static) | 0.86x | 0.86x | 0.83x | 0.82x |
| tokenize | 0.221s | 0.290s | 0.291s | 0.215s | 0.188s | 0.351s | 0.188s (rust gnu) | 1.17x | 0.76x | 1.17x | 0.63x |
| sort_structs | 0.231s | 0.349s | 0.336s | 0.302s | 0.361s | 0.785s | 0.302s (rust) | 0.76x | 0.69x | 0.76x | 0.29x |
| grid | 0.193s | 0.159s | 0.156s | 0.417s | 0.200s | 0.409s | 0.156s (c static) | 1.24x | 1.24x | 0.97x | 0.47x |
| json | 0.330s | 0.328s | 0.323s | 0.400s | 0.290s | 0.365s | 0.290s (rust gnu) | 1.14x | 1.02x | 1.14x | 0.91x |
| json_std | 0.279s | 0.321s | 0.317s | 0.382s | 0.288s | 0.373s | 0.288s (rust gnu) | 0.97x | 0.88x | 0.97x | 0.75x |
| ledger | 0.159s | 0.193s | 0.192s | 0.229s | 0.249s | 0.290s | 0.192s (c static) | 0.83x | 0.83x | 0.69x | 0.55x |
| report | 0.224s | 0.246s | 0.237s | 0.314s | 0.235s | 0.347s | 0.235s (rust gnu) | 0.95x | 0.95x | 0.95x | 0.65x |
| pipeline | 0.261s | 0.297s | 0.285s | 0.253s | 0.245s | 0.463s | 0.245s (rust gnu) | 1.07x | 0.92x | 1.07x | 0.56x |
| group_by | 0.241s | 0.305s | 0.278s | 0.356s | 0.272s | 0.471s | 0.272s (rust gnu) | 0.89x | 0.87x | 0.89x | 0.51x |
| stats | 0.397s | 0.327s | 0.315s | 0.659s | 0.648s | 0.647s | 0.315s (c static) | 1.26x | 1.26x | 0.61x | 0.61x |
| http | 0.383s | 0.297s | 0.294s | 0.739s | 0.377s | 1.890s | 0.294s (c static) | 1.30x | 1.30x | 1.02x | 0.20x |
| http_server | 0.066s | 0.076s | 0.069s | 0.170s | 0.065s | 0.274s | 0.065s (rust gnu) | 1.02x | 0.95x | 1.02x | 0.24x |
| hello | 0.001s | 0.001s | 0.001s | 0.001s | 0.001s | 0.001s | 0.001s (rust) | 1.12x | 1.05x | 1.12x | 0.67x |
| spawn | 0.073s | 0.076s | 0.075s | 0.088s | 0.089s | 0.001s | 0.001s (go) | 55.78x | 0.98x | 0.83x | 55.78x |
| **geomean** | | | | | | | | 0.93x | 0.85x | 0.85x | 0.52x |

#### CPU time (cgroup, best)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 0.230s | 0.290s | 0.290s | 0.228s | 0.231s | 0.312s | 0.228s (rust) | 1.01x | 0.79x | 1.01x | 0.74x |
| binary_trees | 0.093s | 0.278s | 0.274s | 0.494s | 0.300s | 0.710s | 0.274s (c static) | 0.34x | 0.34x | 0.31x | 0.13x |
| fannkuch | 0.141s | 0.133s | 0.132s | 0.142s | 0.161s | 0.133s | 0.132s (c static) | 1.06x | 1.06x | 0.99x | 1.05x |
| spectral_norm | 0.212s | 0.260s | 0.262s | 0.214s | 0.212s | 0.294s | 0.212s (rust gnu) | 1.00x | 0.81x | 1.00x | 0.72x |
| word_freq | 0.230s | 0.562s | 0.558s | 0.457s | 0.466s | 0.671s | 0.457s (rust) | 0.50x | 0.41x | 0.50x | 0.34x |
| interp | 0.346s | 0.411s | 0.402s | 0.688s | 0.418s | 0.438s | 0.402s (c static) | 0.86x | 0.86x | 0.83x | 0.79x |
| tokenize | 0.220s | 0.279s | 0.288s | 0.206s | 0.180s | 0.503s | 0.180s (rust gnu) | 1.22x | 0.79x | 1.22x | 0.44x |
| sort_structs | 0.225s | 0.340s | 0.336s | 0.297s | 0.360s | 0.812s | 0.297s (rust) | 0.76x | 0.67x | 0.76x | 0.28x |
| grid | 0.186s | 0.159s | 0.156s | 0.405s | 0.193s | 0.409s | 0.156s (c static) | 1.19x | 1.19x | 0.96x | 0.45x |
| json | 0.322s | 0.328s | 0.322s | 0.394s | 0.288s | 0.574s | 0.288s (rust gnu) | 1.12x | 1.00x | 1.12x | 0.56x |
| json_std | 0.269s | 0.320s | 0.317s | 0.378s | 0.285s | 0.576s | 0.285s (rust gnu) | 0.94x | 0.85x | 0.94x | 0.47x |
| ledger | 0.155s | 0.188s | 0.186s | 0.228s | 0.241s | 0.324s | 0.186s (c static) | 0.83x | 0.83x | 0.68x | 0.48x |
| report | 0.223s | 0.245s | 0.237s | 0.304s | 0.232s | 0.396s | 0.232s (rust gnu) | 0.96x | 0.94x | 0.96x | 0.56x |
| pipeline | 0.257s | 0.289s | 0.278s | 0.252s | 0.243s | 0.464s | 0.243s (rust gnu) | 1.06x | 0.93x | 1.06x | 0.55x |
| group_by | 0.241s | 0.295s | 0.272s | 0.352s | 0.261s | 0.534s | 0.261s (rust gnu) | 0.92x | 0.89x | 0.92x | 0.45x |
| stats | 0.394s | 0.319s | 0.315s | 0.645s | 0.638s | 0.733s | 0.315s (c static) | 1.25x | 1.25x | 0.62x | 0.54x |
| http | 0.383s | 0.297s | 0.294s | 0.721s | 0.373s | 2.091s | 0.294s (c static) | 1.30x | 1.30x | 1.03x | 0.18x |
| http_server | 0.251s | 0.222s | 0.214s | 0.569s | 0.212s | 0.737s | 0.212s (rust gnu) | 1.18x | 1.17x | 1.18x | 0.34x |
| hello | 0.000s | 0.000s | 0.000s | 0.000s | 0.001s | 0.001s | 0.000s (c static) | 1.13x | 1.13x | 0.75x | 0.27x |
| spawn | 0.064s | 0.072s | 0.070s | 0.082s | 0.082s | 0.001s | 0.001s (go) | 46.84x | 0.92x | 0.78x | 46.84x |
| **geomean** | | | | | | | | 0.93x | 0.85x | 0.85x | 0.45x |

#### Peak memory (cgroup memory.peak, MB; geomean over benches > 5 MB)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 0.5 | 0.3 | 0.5 | 0.3 | 0.3 | 1.4 | 0.3 (c) | 1.91x | 1.91x | 1.91x | 0.39x |
| binary_trees | 8.4 | 16.4 | 16.3 | 17.7 | 16.3 | 19.7 | 16.3 (c static) | 0.52x | 0.52x | 0.52x | 0.43x |
| fannkuch | 0.4 | 0.3 | 0.4 | 0.3 | 0.3 | 1.5 | 0.3 (rust gnu) | 1.41x | 1.22x | 1.41x | 0.25x |
| spectral_norm | 0.4 | 0.3 | 0.5 | 0.4 | 0.5 | 2.6 | 0.3 (c) | 1.57x | 1.57x | 1.01x | 0.17x |
| word_freq | 79.4 | 366.6 | 366.3 | 446.2 | 575.9 | 510.7 | 366.3 (c static) | 0.22x | 0.22x | 0.18x | 0.16x |
| interp | 0.4 | 0.5 | 0.3 | 1.1 | 0.5 | 7.4 | 0.3 (c static) | 1.47x | 1.47x | 0.78x | 0.05x |
| tokenize | 80.8 | 110.6 | 110.5 | 106.6 | 106.8 | 224.0 | 106.6 (rust) | 0.76x | 0.73x | 0.76x | 0.36x |
| sort_structs | 115.0 | 115.8 | 115.6 | 131.1 | 159.0 | 115.7 | 115.6 (c static) | 0.99x | 0.99x | 0.88x | 0.99x |
| grid | 438.8 | 412.8 | 412.9 | 440.1 | 413.0 | 871.7 | 412.8 (c) | 1.06x | 1.06x | 1.06x | 0.50x |
| json | 193.6 | 447.3 | 447.3 | 472.7 | 498.5 | 344.6 | 344.6 (go) | 0.56x | 0.43x | 0.41x | 0.56x |
| json_std | 193.6 | 447.4 | 447.3 | 472.8 | 498.6 | 335.1 | 335.1 (go) | 0.58x | 0.43x | 0.41x | 0.58x |
| ledger | 220.0 | 156.3 | 156.1 | 196.1 | 248.3 | 194.4 | 156.1 (c static) | 1.41x | 1.41x | 1.12x | 1.13x |
| report | 146.0 | 164.1 | 163.8 | 158.0 | 160.3 | 179.6 | 158.0 (rust) | 0.92x | 0.89x | 0.92x | 0.81x |
| pipeline | 383.6 | 382.5 | 382.5 | 382.5 | 382.6 | 384.3 | 382.5 (c) | 1.00x | 1.00x | 1.00x | 1.00x |
| group_by | 117.4 | 85.1 | 84.8 | 128.3 | 124.8 | 165.6 | 84.8 (c static) | 1.38x | 1.38x | 0.94x | 0.71x |
| stats | 32.0 | 30.9 | 30.9 | 46.2 | 46.3 | 87.0 | 30.9 (c static) | 1.03x | 1.03x | 0.69x | 0.37x |
| http | 0.5 | 0.6 | 0.5 | 1.1 | 0.5 | 7.9 | 0.5 (c static) | 1.00x | 1.00x | 0.96x | 0.06x |
| http_server | 1.5 | 1.5 | 1.3 | 1.9 | 1.8 | 8.5 | 1.3 (c static) | 1.20x | 1.20x | 0.86x | 0.18x |
| hello | 0.3 | 0.3 | 0.3 | 0.3 | 0.3 | 1.5 | 0.3 (c) | 1.00x | 1.00x | 1.00x | 0.18x |
| spawn | 4.8 | 4.1 | 4.6 | 3.3 | 4.4 | 1.8 | 1.8 (go) | 2.68x | 1.16x | 1.46x | 2.68x |
| **geomean** | | | | | | | | 0.78x | 0.75x | 0.66x | 0.56x |

#### Ceiling columns (time, never gated): clang -O3 -mcpu=apple-m4, rustc target-cpu=apple-m4 (glibc); native resolves to generic in the VM

| program | zontan | best | c -O3 m4 | rust m4 | ceiling/best | zt/ceiling |
|---|---|---|---|---|---|---|
| nbody | 0.231s | 0.228s (rust) | 0.223s | 0.242s | 0.98x | 1.04x |
| binary_trees | 0.101s | 0.276s (c static) | 0.279s | 0.296s | 1.01x | 0.36x |
| fannkuch | 0.142s | 0.133s (c static) | 0.139s | 0.158s | 1.05x | 1.02x |
| spectral_norm | 0.215s | 0.214s (rust) | 0.261s | 0.211s | 0.99x | 1.02x |
| word_freq | 0.238s | 0.463s (rust) | 0.442s | 0.451s | 0.95x | 0.54x |
| interp | 0.349s | 0.407s (c static) | 0.407s | 0.422s | 1.00x | 0.86x |
| tokenize | 0.221s | 0.188s (rust gnu) | 0.299s | 0.181s | 0.96x | 1.22x |
| sort_structs | 0.231s | 0.302s (rust) | 0.343s | 0.318s | 1.05x | 0.73x |
| grid | 0.193s | 0.156s (c static) | 0.165s | 0.201s | 1.06x | 1.17x |
| json | 0.330s | 0.290s (rust gnu) | 0.329s | 0.277s | 0.96x | 1.19x |
| json_std | 0.279s | 0.288s (rust gnu) | 0.338s | 0.291s | 1.01x | 0.96x |
| ledger | 0.159s | 0.192s (c static) | 0.193s | 0.257s | 1.01x | 0.82x |
| report | 0.224s | 0.235s (rust gnu) | 0.227s | 0.231s | 0.96x | 0.99x |
| pipeline | 0.261s | 0.245s (rust gnu) | 0.280s | 0.240s | 0.98x | 1.09x |
| group_by | 0.241s | 0.272s (rust gnu) | 0.288s | 0.268s | 0.99x | 0.90x |
| stats | 0.397s | 0.315s (c static) | 0.298s | 0.637s | 0.94x | 1.34x |
| http | 0.383s | 0.294s (c static) | 0.302s | 0.371s | 1.03x | 1.27x |
| http_server | 0.066s | 0.065s (rust gnu) | 0.087s | 0.064s | 0.99x | 1.03x |
| hello | 0.001s | 0.001s (rust) | 0.001s | 0.001s | 1.08x | 1.03x |
| spawn | 0.073s | 0.001s (go) | 0.075s | 0.091s | 56.96x | 0.98x |
| **geomean** | | | | | | 0.93x |

#### Zontan with `ZONTAN_CPUS=1` (the tables above) and on every core of the container (D2 on)

| program | 1 core wall | cpu | peak MB | all cores wall | cpu | peak MB | wall speedup | cpu cost |
|---|---|---|---|---|---|---|---|---|
| nbody | 0.231s | 0.230s | 0.5 | 0.229s | 0.229s | 0.4 | 1.01x | 1.00x |
| binary_trees | 0.101s | 0.093s | 8.4 | 0.096s | 0.095s | 8.3 | 1.06x | 1.02x |
| fannkuch | 0.142s | 0.141s | 0.4 | 0.141s | 0.141s | 0.4 | 1.01x | 1.00x |
| spectral_norm | 0.215s | 0.212s | 0.4 | 0.212s | 0.211s | 0.4 | 1.02x | 1.00x |
| word_freq | 0.238s | 0.230s | 79.4 | 0.230s | 0.227s | 79.4 | 1.04x | 0.99x |
| interp | 0.349s | 0.346s | 0.4 | 0.344s | 0.344s | 0.4 | 1.01x | 1.00x |
| tokenize | 0.221s | 0.220s | 80.8 | 0.213s | 0.208s | 80.6 | 1.03x | 0.94x |
| sort_structs | 0.231s | 0.225s | 115.0 | 0.128s | 0.250s | 115.4 | 1.80x | 1.11x |
| grid | 0.193s | 0.186s | 438.8 | 0.188s | 0.188s | 438.8 | 1.03x | 1.01x |
| json | 0.330s | 0.322s | 193.6 | 0.320s | 0.314s | 193.6 | 1.03x | 0.98x |
| json_std | 0.279s | 0.269s | 193.6 | 0.276s | 0.268s | 193.6 | 1.01x | 0.99x |
| ledger | 0.159s | 0.155s | 220.0 | 0.157s | 0.158s | 220.5 | 1.01x | 1.02x |
| report | 0.224s | 0.223s | 146.0 | 0.152s | 0.235s | 146.5 | 1.47x | 1.05x |
| pipeline | 0.261s | 0.257s | 383.6 | 0.190s | 0.275s | 384.5 | 1.37x | 1.07x |
| group_by | 0.241s | 0.241s | 117.4 | 0.200s | 0.261s | 117.4 | 1.21x | 1.08x |
| stats | 0.397s | 0.394s | 32.0 | 0.230s | 0.439s | 32.6 | 1.73x | 1.11x |
| http | 0.383s | 0.383s | 0.5 | 0.387s | 0.384s | 0.3 | 0.99x | 1.00x |
| http_server | 0.066s | 0.251s | 1.5 | 0.067s | 0.253s | 1.5 | 0.98x | 1.01x |
| hello | 0.001s | 0.000s | 0.3 | 0.001s | 0.000s | 0.3 | 1.09x | 0.96x |
| spawn | 0.073s | 0.064s | 4.8 | 0.069s | 0.061s | 4.0 | 1.06x | 0.95x |
| **geomean** | | | | | | | 1.13x | |

#### Binary size (KB, stripped in parentheses) and compile (wall, compiler peak MB)

| program | zontan | c | c static | rust | rust gnu | go | zontan build | c build | rust build | go build |
|---|---|---|---|---|---|---|---|---|---|---|
| nbody | 145 (128) | 69 (66) | 757 (648) | 4763 (452) | 4543 (389) | 2352 (1580) | 0.08s, 27 | 0.07s, 26 | 0.16s, 72 | 1.90s, 308 |
| binary_trees | 146 (128) | 69 (66) | 757 (648) | 4759 (452) | 4475 (325) | 2354 (1580) | 0.08s, 27 | 0.05s, 25 | 0.13s, 71 | 0.09s, 38 |
| fannkuch | 147 (128) | 69 (66) | 757 (648) | 4759 (452) | 4475 (325) | 2355 (1580) | 0.09s, 27 | 0.07s, 25 | 0.13s, 71 | 0.09s, 37 |
| spectral_norm | 147 (128) | 69 (66) | 757 (648) | 4763 (452) | 4543 (389) | 2350 (1580) | 0.09s, 27 | 0.06s, 26 | 0.14s, 72 | 0.09s, 37 |
| word_freq | 150 (128) | 75 (66) | 2265 (1673) | 4773 (452) | 4553 (389) | 2360 (1580) | 0.10s, 27 | 0.40s, 64 | 0.18s, 80 | 0.09s, 38 |
| interp | 148 (128) | 69 (66) | 757 (648) | 4759 (452) | 4476 (325) | 2352 (1580) | 0.08s, 27 | 0.06s, 26 | 0.14s, 72 | 0.08s, 39 |
| tokenize | 149 (128) | 73 (66) | 2263 (1673) | 4771 (452) | 4551 (389) | 2352 (1580) | 0.10s, 27 | 0.36s, 63 | 0.17s, 78 | 0.08s, 38 |
| sort_structs | 148 (128) | 75 (66) | 2265 (1673) | 4766 (452) | 4546 (389) | 2358 (1580) | 0.09s, 27 | 0.57s, 59 | 0.18s, 78 | 0.10s, 38 |
| grid | 145 (128) | 69 (66) | 757 (648) | 4759 (452) | 4476 (325) | 2351 (1580) | 0.08s, 27 | 0.07s, 25 | 0.16s, 73 | 0.09s, 39 |
| json | 218 (192) | 83 (66) | 2271 (1673) | 4768 (452) | 4549 (389) | 2441 (1644) | 0.14s, 29 | 0.62s, 78 | 0.25s, 82 | 0.13s, 42 |
| json_std | 229 (192) | 83 (66) | 2271 (1673) | 4769 (452) | 4549 (389) | 2441 (1644) | 0.13s, 29 | 0.62s, 78 | 0.22s, 83 | 0.10s, 38 |
| ledger | 152 (128) | 75 (66) | 2265 (1673) | 4777 (452) | 4557 (389) | 2365 (1580) | 0.10s, 28 | 0.48s, 65 | 0.21s, 83 | 0.08s, 38 |
| report | 152 (128) | 74 (66) | 2465 (1865) | 4774 (452) | 4554 (389) | 2374 (1580) | 0.10s, 28 | 0.48s, 59 | 0.19s, 80 | 0.09s, 36 |
| pipeline | 147 (128) | 69 (66) | 757 (648) | 4764 (452) | 4544 (389) | 2351 (1580) | 0.09s, 27 | 0.07s, 25 | 0.25s, 75 | 0.09s, 38 |
| group_by | 150 (128) | 77 (66) | 2267 (1673) | 4776 (452) | 4557 (389) | 2373 (1580) | 0.09s, 27 | 0.57s, 69 | 0.19s, 83 | 0.09s, 38 |
| stats | 148 (128) | 69 (66) | 757 (648) | 4764 (452) | 4544 (389) | 2448 (1644) | 0.09s, 27 | 0.07s, 26 | 0.17s, 73 | 0.09s, 36 |
| http | 290 (256) | 80 (67) | 2269 (1673) | 4887 (516) | 4554 (389) | 5293 (3598) | 0.14s, 30 | 0.56s, 68 | 0.31s, 83 | 2.41s, 300 |
| http_server | 360 (320) | 77 (67) | 2349 (1737) | 4913 (516) | 4572 (389) | 8240 (5675) | 0.14s, 32 | 0.54s, 75 | 0.23s, 80 | 0.19s, 69 |
| hello | 144 (128) | 69 (66) | 689 (584) | 4689 (388) | 4470 (325) | 2275 (1515) | 0.08s, 26 | 0.04s, 24 | 0.08s, 63 | 0.07s, 34 |
| spawn | 147 (128) | 69 (66) | 841 (712) | 4780 (452) | 4555 (389) | 2350 (1580) | 0.08s, 27 | 0.06s, 25 | 0.17s, 71 | 0.09s, 38 |

## aead (std.crypto stage 3, 2026-11-29)

`sh bench/perf/aead/run.sh` builds `aead_zt` and `aead_go` (Go: `cipher.NewGCMWithRandomNonce` for AES-256, the vendored x/crypto
`chacha20poly1305` with a `crypto/rand` nonce in front for ChaCha), checks all four seal/open pairs of each algorithm
across the two programs (`cmp` on 17 MB), then prints nanoseconds per call for 1 KiB, 64 KiB and 16 MiB (256 MiB sealed
and opened per size, `ZONTAN_CPUS=1`). macOS arm64, one run:

| row | Zontan seal | Go seal | Zontan open | Go open |
|---|---|---|---|---|
| AES-256-GCM 1 KiB | 995 | 368 | 284 | 178 |
| AES-256-GCM 64 KiB | 8,604 | 8,511 | 7,469 | 7,796 |
| AES-256-GCM 16 MiB | 2,042,187 | 2,225,619 | 1,886,875 | 2,058,942 |
| ChaCha20-Poly1305 1 KiB | 3,491 | 1,165 | 2,720 | 974 |
| ChaCha20-Poly1305 64 KiB | 130,740 | 46,682 | 129,954 | 46,153 |
| ChaCha20-Poly1305 16 MiB | 33,297,125 | 12,009,507 | 33,181,312 | 12,017,130 |

AES bar (<= 1.0x Go): met at 64 KiB and 16 MiB, missed at 1 KiB (seal 2.7x, open 1.6x). ChaCha 2.8x, recorded, not a gate.
Container (Docker) numbers not taken yet.

### 1 KiB AES after the nonce and DIT fixes

A probe split the 1 KiB seal (1,027 ns): the nonce draw was 726 ns (`getentropy`, 713 ns in C on macOS 26) and the
work every call repeats was 155 ns, of which about 45 ns was writing `PSTATE.DIT` twice (each write waits for the
work in flight). Two fixes: macOS `random_bytes` calls `arc4random_buf` (150 ns in C, what Go's `crypto/rand` calls),
and DIT is set before secret-key work and never cleared (crypto §11). Same bench, macOS arm64 with other load on
the machine (load average 2.8), median of three alternating runs:

| row | Zontan seal | Go seal | Zontan open | Go open |
|---|---|---|---|---|
| AES-256-GCM 1 KiB | 406 | 392 | 241 | 196 |
| AES-256-GCM 64 KiB | 8,268 | 9,659 | 7,524 | 8,236 |
| AES-256-GCM 16 MiB | 2,159,937 | 2,380,091 | 1,928,375 | 2,094,252 |

1 KiB: seal 1.04x, open 1.23x, still over the bar. What is left is the per-call setup that Go does once in
`NewGCMWithRandomNonce` (key schedule, the H power table, seven small buffers): about 120 ns per call against Go's
about 45.

### 1 KiB AES after the fused setup kernel

`gcm_aes_setup` computes the round keys with NEON, H = E_K(0) and E_K(J0) while the keys appear, and the H powers as a
depth-3 tree, in one kernel; framed open opens in place and compares the received tag after copying it. Same bench,
macOS arm64 (M4 Pro, load average about 4), median of three alternating runs, `ZONTAN_CPUS=1`:

| row | Zontan seal | Go seal | Zontan open | Go open |
|---|---|---|---|---|
| AES-256-GCM 1 KiB | 376 | 407 | 192 | 195 |
| AES-256-GCM 64 KiB | 8,527 | 9,463 | 7,776 | 8,526 |
| AES-256-GCM 16 MiB | 2,256,062 | 2,513,158 | 2,039,812 | 2,309,533 |

1 KiB: seal 0.92x, open 0.98x Go. AES bar (<= 1.0x Go) met on all three sizes. The open margin at 1 KiB is thin
(a 16-run alternated check gave 179 vs 179 ns, min 177 vs 174). Verified on 85150f9: Docker `verify: ok` (golden
825/0, wasm 375/0, fuzz 1-5 0 mismatches), x64 golden 1230/0, macOS `verify --mac` ok.

### AES in the container (Docker linux arm64)

Same programs built for linux-arm64 (`GOOS=linux CGO_ENABLED=0` for Go), run in `docker run --platform linux/arm64 alpine`
(kernel 6.8, so Go's `crypto/rand` has no vDSO getrandom, which needs 6.11), `ZONTAN_CPUS=1`, median of three alternating runs:

| row | Zontan seal | Go seal | Zontan open | Go open |
|---|---|---|---|---|
| AES-256-GCM 1 KiB | 455 | 536 | 192 | 247 |
| AES-256-GCM 64 KiB | 8,686 | 10,438 | 7,924 | 9,278 |
| AES-256-GCM 16 MiB | 2,503,168 | 4,455,611 | 2,144,751 | 2,497,876 |

Seal 0.85x, open 0.78x Go at 1 KiB: the AES bar is met in the container on all three sizes. The 1 KiB seal gap
includes Go's syscall `getrandom` on this kernel; the 16 MiB Go seal is noisy (3.6-6.0 ms across runs).

## Goal 4 release measurement, 2026-12-02 (main 991fc3f)

`nice -n 10 bin/zontan run bench/perf/resources.zt --runs 3` (every program, every default scenario, self-build), linux-arm64 container on the M4 Pro (Colima, 6 CPUs), no other container, load 2.2 at the start and 3.3 at the end; Zontan programs at `ZONTAN_CPUS=1`. Then `... grid fannkuch stats http group_by --runs 7 --scenarios "" --skip-selfbuild` for the programs near or over a bar (last tables).

Geomeans, Zontan / best (C/C++, Rust, Go): time over the 17 programs 0.97x (0.89x, 0.88x, 0.56x), with `stats` 0.98x; CPU 0.97x (0.89x, 0.88x, 0.47x), with `stats` 0.98x; peak over programs above 5 MB 0.78x (0.72x, 0.66x, 0.58x), with `stats` 0.80x. The geomean rows in the tables cover all 20 rows.

Two things differ from earlier sections: `http_server` takes about 4x the 2026-11-28 wall time and CPU in every language, so its row compares only within this run (cause: the 6-vCPU VM, see the last subsection); the `tls` table has no Zontan AEAD or X25519 cells (the harness prints only the signature rows for Zontan), so those are not re-measured here. The harness titled both server tables `server` when this section was first committed; the first one (with `zt_plain`) is `kv_server`, and the heading now says so.

#### Time (best wall)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 0.099s | 0.278s | 0.277s | 0.492s | 0.301s | 0.382s | 0.277s (c static) | 0.36x | 0.36x | 0.33x | 0.26x |
| fannkuch | 0.148s | 0.133s | 0.124s | 0.143s | 0.142s | 0.137s | 0.124s (c static) | 1.19x | 1.19x | 1.04x | 1.08x |
| grid | 0.176s | 0.141s | 0.136s | 0.350s | 0.215s | 0.351s | 0.136s (c static) | 1.29x | 1.29x | 0.82x | 0.50x |
| group_by | 0.243s | 0.236s | 0.216s | 0.354s | 0.247s | 0.455s | 0.216s (c static) | 1.13x | 1.13x | 0.99x | 0.53x |
| hello | 0.000s | 0.001s | 0.000s | 0.001s | 0.001s | 0.001s | 0.000s (c static) | 0.96x | 0.96x | 0.84x | 0.47x |
| http | 0.367s | 0.282s | 0.281s | 0.671s | 0.345s | 1.742s | 0.281s (c static) | 1.31x | 1.31x | 1.06x | 0.21x |
| http_server | 0.289s | 0.253s | 0.242s | 0.427s | 0.258s | 0.441s | 0.242s (c static) | 1.19x | 1.19x | 1.12x | 0.65x |
| interp | 0.364s | 0.412s | 0.409s | 0.699s | 0.427s | 0.419s | 0.409s (c static) | 0.89x | 0.89x | 0.85x | 0.87x |
| json | 0.315s | 0.316s | 0.299s | 0.358s | 0.263s | 0.347s | 0.263s (rust gnu) | 1.20x | 1.06x | 1.20x | 0.91x |
| json_std | 0.272s | 0.316s | 0.303s | 0.357s | 0.266s | 0.350s | 0.266s (rust gnu) | 1.02x | 0.90x | 1.02x | 0.78x |
| ledger | 0.154s | 0.157s | 0.154s | 0.221s | 0.213s | 0.276s | 0.154s (c static) | 1.00x | 1.00x | 0.72x | 0.56x |
| nbody | 0.234s | 0.297s | 0.297s | 0.234s | 0.237s | 0.317s | 0.234s (rust) | 1.00x | 0.79x | 1.00x | 0.74x |
| pipeline | 0.219s | 0.267s | 0.264s | 0.201s | 0.205s | 0.439s | 0.201s (rust) | 1.09x | 0.83x | 1.09x | 0.50x |
| report | 0.216s | 0.211s | 0.208s | 0.289s | 0.226s | 0.335s | 0.208s (c static) | 1.04x | 1.04x | 0.95x | 0.65x |
| sort_structs | 0.218s | 0.323s | 0.328s | 0.291s | 0.347s | 0.773s | 0.291s (rust) | 0.75x | 0.67x | 0.75x | 0.28x |
| spawn | 0.069s | 0.077s | 0.075s | 0.086s | 0.090s | 0.001s | 0.001s (go) | 51.32x | 0.91x | 0.80x | 51.32x |
| spectral_norm | 0.218s | 0.266s | 0.271s | 0.223s | 0.223s | 0.301s | 0.223s (rust gnu) | 0.98x | 0.82x | 0.98x | 0.72x |
| stats | 0.383s | 0.303s | 0.311s | 0.548s | 0.533s | 0.563s | 0.303s (c) | 1.27x | 1.27x | 0.72x | 0.68x |
| tokenize | 0.213s | 0.293s | 0.264s | 0.202s | 0.175s | 0.333s | 0.175s (rust gnu) | 1.22x | 0.81x | 1.22x | 0.64x |
| word_freq | 0.238s | 0.444s | 0.443s | 0.449s | 0.459s | 0.573s | 0.443s (c static) | 0.54x | 0.54x | 0.53x | 0.42x |
| **geomean** | | | | | | | | 0.98x | 0.91x | 0.87x | 0.56x |

#### CPU time (cgroup, best)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 0.096s | 0.278s | 0.277s | 0.478s | 0.295s | 0.712s | 0.277s (c static) | 0.35x | 0.35x | 0.33x | 0.14x |
| fannkuch | 0.147s | 0.125s | 0.124s | 0.142s | 0.139s | 0.137s | 0.124s (c static) | 1.19x | 1.19x | 1.06x | 1.07x |
| grid | 0.168s | 0.135s | 0.136s | 0.350s | 0.210s | 0.354s | 0.135s (c) | 1.25x | 1.25x | 0.80x | 0.47x |
| group_by | 0.243s | 0.233s | 0.216s | 0.346s | 0.243s | 0.522s | 0.216s (c static) | 1.13x | 1.13x | 1.00x | 0.47x |
| hello | 0.000s | 0.000s | 0.000s | 0.000s | 0.001s | 0.001s | 0.000s (c static) | 1.04x | 1.04x | 0.82x | 0.38x |
| http | 0.366s | 0.281s | 0.278s | 0.662s | 0.345s | 1.955s | 0.278s (c static) | 1.32x | 1.32x | 1.06x | 0.19x |
| http_server | 0.871s | 0.711s | 0.702s | 1.288s | 0.772s | 1.367s | 0.702s (c static) | 1.24x | 1.24x | 1.13x | 0.64x |
| interp | 0.359s | 0.412s | 0.407s | 0.689s | 0.426s | 0.437s | 0.407s (c static) | 0.88x | 0.88x | 0.84x | 0.82x |
| json | 0.315s | 0.308s | 0.298s | 0.358s | 0.263s | 0.561s | 0.263s (rust gnu) | 1.20x | 1.06x | 1.20x | 0.56x |
| json_std | 0.269s | 0.309s | 0.301s | 0.357s | 0.259s | 0.570s | 0.259s (rust gnu) | 1.04x | 0.89x | 1.04x | 0.47x |
| ledger | 0.151s | 0.157s | 0.152s | 0.214s | 0.213s | 0.318s | 0.152s (c static) | 0.99x | 0.99x | 0.71x | 0.47x |
| nbody | 0.232s | 0.296s | 0.296s | 0.233s | 0.236s | 0.313s | 0.233s (rust) | 0.99x | 0.78x | 0.99x | 0.74x |
| pipeline | 0.218s | 0.257s | 0.254s | 0.200s | 0.201s | 0.437s | 0.200s (rust) | 1.09x | 0.86x | 1.09x | 0.50x |
| report | 0.213s | 0.206s | 0.208s | 0.287s | 0.224s | 0.392s | 0.206s (c) | 1.03x | 1.03x | 0.95x | 0.54x |
| sort_structs | 0.213s | 0.323s | 0.324s | 0.287s | 0.344s | 0.800s | 0.287s (rust) | 0.74x | 0.66x | 0.74x | 0.27x |
| spawn | 0.063s | 0.069s | 0.069s | 0.080s | 0.085s | 0.001s | 0.001s (go) | 43.86x | 0.91x | 0.79x | 43.86x |
| spectral_norm | 0.217s | 0.265s | 0.270s | 0.222s | 0.223s | 0.302s | 0.222s (rust) | 0.98x | 0.82x | 0.98x | 0.72x |
| stats | 0.382s | 0.302s | 0.301s | 0.542s | 0.532s | 0.648s | 0.301s (c static) | 1.27x | 1.27x | 0.72x | 0.59x |
| tokenize | 0.209s | 0.291s | 0.264s | 0.200s | 0.169s | 0.476s | 0.169s (rust gnu) | 1.24x | 0.79x | 1.24x | 0.44x |
| word_freq | 0.235s | 0.439s | 0.442s | 0.437s | 0.458s | 0.667s | 0.437s (rust) | 0.54x | 0.54x | 0.54x | 0.35x |
| **geomean** | | | | | | | | 0.98x | 0.90x | 0.87x | 0.47x |

#### Peak memory (cgroup memory.peak, MB; geomean over benches > 5 MB)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 8.4 | 16.4 | 16.5 | 17.7 | 16.3 | 19.5 | 16.3 (rust gnu) | 0.52x | 0.51x | 0.52x | 0.43x |
| fannkuch | 0.5 | 0.3 | 0.5 | 0.3 | 0.3 | 1.8 | 0.3 (c) | 1.83x | 1.83x | 1.58x | 0.28x |
| grid | 438.8 | 412.8 | 412.8 | 440.2 | 413.0 | 1004.7 | 412.8 (c) | 1.06x | 1.06x | 1.06x | 0.44x |
| group_by | 117.3 | 85.1 | 84.8 | 128.3 | 124.7 | 165.3 | 84.8 (c static) | 1.38x | 1.38x | 0.94x | 0.71x |
| hello | 0.3 | 0.3 | 0.3 | 0.3 | 0.3 | 1.5 | 0.3 (c) | 1.00x | 1.00x | 1.00x | 0.18x |
| http | 0.3 | 0.8 | 0.3 | 1.0 | 0.3 | 8.5 | 0.3 (c static) | 1.00x | 1.00x | 1.00x | 0.03x |
| http_server | 1.5 | 1.8 | 1.5 | 2.4 | 1.8 | 9.4 | 1.5 (c static) | 1.00x | 1.00x | 0.86x | 0.16x |
| interp | 0.4 | 0.5 | 0.4 | 1.0 | 0.5 | 7.8 | 0.4 (c static) | 0.95x | 0.95x | 0.80x | 0.05x |
| json | 193.6 | 447.3 | 447.3 | 472.8 | 498.5 | 291.1 | 291.1 (go) | 0.67x | 0.43x | 0.41x | 0.67x |
| json_std | 193.6 | 447.3 | 447.3 | 472.8 | 498.4 | 328.3 | 328.3 (go) | 0.59x | 0.43x | 0.41x | 0.59x |
| ledger | 220.2 | 156.3 | 156.1 | 196.1 | 248.3 | 194.7 | 156.1 (c static) | 1.41x | 1.41x | 1.12x | 1.13x |
| nbody | 0.4 | 0.3 | 0.3 | 0.3 | 0.5 | 1.8 | 0.3 (c) | 1.41x | 1.41x | 1.41x | 0.22x |
| pipeline | 383.5 | 382.5 | 382.5 | 382.5 | 382.5 | 384.6 | 382.5 (c) | 1.00x | 1.00x | 1.00x | 1.00x |
| report | 146.0 | 164.1 | 163.8 | 158.0 | 160.3 | 180.0 | 158.0 (rust) | 0.92x | 0.89x | 0.92x | 0.81x |
| sort_structs | 115.1 | 115.8 | 115.7 | 131.2 | 159.0 | 116.2 | 115.7 (c static) | 0.99x | 0.99x | 0.88x | 0.99x |
| spawn | 5.8 | 4.8 | 4.9 | 4.6 | 4.4 | 2.0 | 2.0 (go) | 2.86x | 1.21x | 1.31x | 2.86x |
| spectral_norm | 0.4 | 0.5 | 0.5 | 0.4 | 0.5 | 2.5 | 0.4 (rust) | 1.00x | 0.85x | 1.00x | 0.17x |
| stats | 31.9 | 30.9 | 30.9 | 46.2 | 46.3 | 80.9 | 30.9 (c) | 1.03x | 1.03x | 0.69x | 0.39x |
| tokenize | 80.7 | 110.5 | 110.5 | 106.6 | 106.8 | 222.0 | 106.6 (rust) | 0.76x | 0.73x | 0.76x | 0.36x |
| word_freq | 79.4 | 366.6 | 366.3 | 446.3 | 575.9 | 511.2 | 366.3 (c static) | 0.22x | 0.22x | 0.18x | 0.16x |
| **geomean** | | | | | | | | 0.80x | 0.74x | 0.66x | 0.57x |

#### Ceiling columns (time, never gated): clang -O3 -mcpu=apple-m4, rustc target-cpu=apple-m4 (glibc); native resolves to generic in the VM

| program | zontan | best | c -O3 m4 | rust m4 | ceiling/best | zt/ceiling |
|---|---|---|---|---|---|---|
| binary_trees | 0.099s | 0.277s (c static) | 0.286s | 0.305s | 1.03x | 0.35x |
| fannkuch | 0.148s | 0.124s (c static) | 0.123s | 0.138s | 0.99x | 1.20x |
| grid | 0.176s | 0.136s (c static) | 0.145s | 0.218s | 1.07x | 1.21x |
| group_by | 0.243s | 0.216s (c static) | 0.235s | 0.246s | 1.09x | 1.03x |
| hello | 0.000s | 0.000s (c static) | 0.001s | 0.001s | 1.17x | 0.82x |
| http | 0.367s | 0.281s (c static) | 0.282s | 0.344s | 1.00x | 1.30x |
| http_server | 0.289s | 0.242s (c static) | 0.246s | 0.258s | 1.02x | 1.17x |
| interp | 0.364s | 0.409s (c static) | 0.404s | 0.433s | 0.99x | 0.90x |
| json | 0.315s | 0.263s (rust gnu) | 0.307s | 0.265s | 1.01x | 1.19x |
| json_std | 0.272s | 0.266s (rust gnu) | 0.308s | 0.269s | 1.01x | 1.01x |
| ledger | 0.154s | 0.154s (c static) | 0.151s | 0.219s | 0.98x | 1.02x |
| nbody | 0.234s | 0.234s (rust) | 0.224s | 0.243s | 0.96x | 1.05x |
| pipeline | 0.219s | 0.201s (rust) | 0.260s | 0.209s | 1.04x | 1.05x |
| report | 0.216s | 0.208s (c static) | 0.212s | 0.223s | 1.02x | 1.02x |
| sort_structs | 0.218s | 0.291s (rust) | 0.324s | 0.296s | 1.02x | 0.74x |
| spawn | 0.069s | 0.001s (go) | 0.074s | 0.087s | 55.32x | 0.93x |
| spectral_norm | 0.218s | 0.223s (rust gnu) | 0.276s | 0.215s | 0.96x | 1.01x |
| stats | 0.383s | 0.303s (c) | 0.281s | 0.536s | 0.93x | 1.36x |
| tokenize | 0.213s | 0.175s (rust gnu) | 0.275s | 0.167s | 0.95x | 1.28x |
| word_freq | 0.238s | 0.443s (c static) | 0.414s | 0.446s | 0.93x | 0.57x |
| **geomean** | | | | | | 0.98x |

#### Zontan with `ZONTAN_CPUS=1` (the tables above) and on every core of the container (D2 on)

| program | 1 core wall | cpu | peak MB | all cores wall | cpu | peak MB | wall speedup | cpu cost |
|---|---|---|---|---|---|---|---|---|
| binary_trees | 0.099s | 0.096s | 8.4 | 0.104s | 0.097s | 8.4 | 0.95x | 1.00x |
| fannkuch | 0.148s | 0.147s | 0.5 | 0.149s | 0.147s | 0.4 | 0.99x | 1.00x |
| grid | 0.176s | 0.168s | 438.8 | 0.169s | 0.167s | 438.8 | 1.04x | 1.00x |
| group_by | 0.243s | 0.243s | 117.3 | 0.191s | 0.269s | 117.3 | 1.28x | 1.11x |
| hello | 0.000s | 0.000s | 0.3 | 0.000s | 0.000s | 0.3 | 0.90x | 0.77x |
| http | 0.367s | 0.366s | 0.3 | 0.368s | 0.362s | 0.5 | 1.00x | 0.99x |
| http_server | 0.289s | 0.871s | 1.5 | 0.291s | 0.844s | 1.5 | 0.99x | 0.97x |
| interp | 0.364s | 0.359s | 0.4 | 0.357s | 0.356s | 0.5 | 1.02x | 0.99x |
| json | 0.315s | 0.315s | 193.6 | 0.312s | 0.312s | 193.7 | 1.01x | 0.99x |
| json_std | 0.272s | 0.269s | 193.6 | 0.270s | 0.265s | 193.7 | 1.01x | 0.99x |
| ledger | 0.154s | 0.151s | 220.2 | 0.150s | 0.155s | 221.0 | 1.03x | 1.03x |
| nbody | 0.234s | 0.232s | 0.4 | 0.234s | 0.233s | 0.5 | 1.00x | 1.00x |
| pipeline | 0.219s | 0.218s | 383.5 | 0.161s | 0.263s | 385.1 | 1.36x | 1.21x |
| report | 0.216s | 0.213s | 146.0 | 0.143s | 0.235s | 146.9 | 1.51x | 1.11x |
| sort_structs | 0.218s | 0.213s | 115.1 | 0.102s | 0.241s | 116.2 | 2.14x | 1.13x |
| spawn | 0.069s | 0.063s | 5.8 | 0.069s | 0.063s | 6.1 | 1.00x | 0.99x |
| spectral_norm | 0.218s | 0.217s | 0.4 | 0.219s | 0.217s | 0.3 | 0.99x | 1.00x |
| stats | 0.383s | 0.382s | 31.9 | 0.204s | 0.447s | 33.1 | 1.88x | 1.17x |
| tokenize | 0.213s | 0.209s | 80.7 | 0.239s | 0.232s | 80.7 | 0.89x | 1.11x |
| word_freq | 0.238s | 0.235s | 79.4 | 0.235s | 0.233s | 79.4 | 1.01x | 0.99x |
| **geomean** | | | | | | | 1.14x | |

#### Binary size (KB, stripped in parentheses) and compile (wall, compiler peak MB)

| program | zontan | c | c static | rust | rust gnu | go | zontan build | c build | rust build | go build |
|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 146 (128) | 69 (66) | 757 (648) | 4759 (452) | 4475 (325) | 2354 (1580) | 0.10s, 33 | 0.06s, 25 | 0.13s, 71 | 0.08s, 39 |
| fannkuch | 148 (128) | 69 (66) | 757 (648) | 4759 (452) | 4475 (325) | 2355 (1580) | 0.10s, 33 | 0.05s, 25 | 0.14s, 72 | 0.08s, 37 |
| grid | 146 (128) | 69 (66) | 757 (648) | 4759 (452) | 4476 (325) | 2351 (1580) | 0.10s, 33 | 0.05s, 25 | 0.14s, 73 | 0.09s, 38 |
| group_by | 150 (128) | 77 (66) | 2267 (1673) | 4776 (452) | 4557 (389) | 2373 (1580) | 0.11s, 33 | 0.51s, 69 | 0.17s, 83 | 0.09s, 40 |
| hello | 144 (128) | 69 (66) | 689 (584) | 4689 (388) | 4470 (325) | 2275 (1515) | 0.09s, 33 | 0.03s, 24 | 0.07s, 64 | 0.06s, 37 |
| http | 292 (256) | 80 (67) | 2269 (1673) | 4887 (516) | 4554 (389) | 5293 (3598) | 0.15s, 36 | 0.51s, 68 | 0.28s, 83 | 1.82s, 331 |
| http_server | 362 (320) | 77 (67) | 2349 (1737) | 4913 (516) | 4572 (389) | 8240 (5675) | 0.15s, 39 | 0.50s, 75 | 0.21s, 80 | 0.18s, 72 |
| interp | 148 (128) | 69 (66) | 757 (648) | 4759 (452) | 4476 (325) | 2352 (1580) | 0.10s, 33 | 0.05s, 26 | 0.14s, 72 | 0.08s, 38 |
| json | 218 (192) | 83 (66) | 2271 (1673) | 4768 (452) | 4549 (389) | 2441 (1644) | 0.13s, 35 | 0.58s, 79 | 0.21s, 83 | 0.11s, 43 |
| json_std | 230 (192) | 83 (66) | 2271 (1673) | 4769 (452) | 4549 (389) | 2441 (1644) | 0.15s, 35 | 0.57s, 78 | 0.21s, 83 | 0.09s, 39 |
| ledger | 216 (192) | 75 (66) | 2265 (1673) | 4777 (452) | 4557 (389) | 2365 (1580) | 0.11s, 35 | 0.45s, 65 | 0.20s, 83 | 0.08s, 39 |
| nbody | 146 (128) | 69 (66) | 757 (648) | 4763 (452) | 4543 (389) | 2352 (1580) | 0.11s, 33 | 0.08s, 26 | 0.18s, 74 | 1.56s, 305 |
| pipeline | 148 (128) | 69 (66) | 757 (648) | 4764 (452) | 4544 (389) | 2351 (1580) | 0.10s, 33 | 0.06s, 26 | 0.16s, 76 | 0.08s, 37 |
| report | 217 (192) | 74 (66) | 2465 (1865) | 4774 (452) | 4554 (389) | 2374 (1580) | 0.11s, 35 | 0.41s, 59 | 0.17s, 81 | 0.08s, 40 |
| sort_structs | 148 (128) | 75 (66) | 2265 (1673) | 4766 (452) | 4546 (389) | 2358 (1580) | 0.10s, 33 | 0.51s, 59 | 0.16s, 78 | 0.09s, 39 |
| spawn | 147 (128) | 69 (66) | 841 (712) | 4780 (452) | 4555 (389) | 2350 (1580) | 0.09s, 34 | 0.05s, 25 | 0.15s, 71 | 0.08s, 38 |
| spectral_norm | 148 (128) | 69 (66) | 757 (648) | 4763 (452) | 4543 (389) | 2350 (1580) | 0.11s, 33 | 0.06s, 26 | 0.14s, 72 | 0.08s, 39 |
| stats | 148 (128) | 69 (66) | 757 (648) | 4764 (452) | 4544 (389) | 2448 (1644) | 0.10s, 33 | 0.05s, 26 | 0.15s, 73 | 0.08s, 37 |
| tokenize | 149 (128) | 73 (66) | 2263 (1673) | 4771 (452) | 4551 (389) | 2352 (1580) | 0.11s, 33 | 0.34s, 63 | 0.16s, 78 | 0.08s, 39 |
| word_freq | 150 (128) | 75 (66) | 2265 (1673) | 4773 (452) | 4553 (389) | 2360 (1580) | 0.12s, 34 | 0.42s, 64 | 0.18s, 80 | 0.09s, 39 |

```
startup zt: 0.085 ms wall, 0.079 ms cpu per hello run
startup rs: 0.104 ms wall, 0.086 ms cpu per hello run
startup gnu: 0.205 ms wall, 0.194 ms cpu per hello run
startup c: 0.172 ms wall, 0.163 ms cpu per hello run
startup cs: 0.113 ms wall, 0.103 ms cpu per hello run
startup go: 0.494 ms wall, 0.594 ms cpu per hello run
startup cn: 0.170 ms wall, 0.164 ms cpu per hello run
startup rn: 0.207 ms wall, 0.194 ms cpu per hello run
self-build: 6.27s, 609 MB peak, binary 20625 KB
```

#### burst: 5 rounds of 1M strings + map, then idle (RSS in MB)

| language | peak (VmHWM) | RSS after rounds | RSS 1 s later | output |
|---|---|---|---|---|
| zt | 102 | 102 | 0 | 126926950 true |
| rs | 149 | 2 | 2 | 126926950 true |
| c | 136 | 136 | 136 | 126926950 true |
| go | 184 | 139 | 139 | 126926950 true |

#### burst_mid: 5 rounds of mid-size strings (60,000 x 1.5 KB, 6,000 x 16 KB, 800 x 128 KB), then idle (RSS in MB); _keep64 keeps 1 piece in 64 alive

| shape | language | peak (VmHWM) | RSS after rounds | RSS 1 s later | output |
|---|---|---|---|---|---|
| 1.5k | zt | 118 | 118 | 0 | 475800000 true |
| 1.5k | rs | 96 | 1 | 1 | 475800000 true |
| 1.5k | c | 93 | 5 | 5 | 475800000 true |
| 1.5k | go | 183 | 103 | 103 | 475800000 true |
| 16k | zt | 118 | 118 | 0 | 493020000 true |
| 16k | rs | 108 | 0 | 0 | 493020000 true |
| 16k | c | 97 | 3 | 3 | 493020000 true |
| 16k | go | 148 | 148 | 148 | 493020000 true |
| 128k | zt | 103 | 103 | 0 | 524488000 true |
| 128k | rs | 104 | 0 | 0 | 524488000 true |
| 128k | c | 106 | 3 | 3 | 524488000 true |
| 128k | go | 158 | 104 | 104 | 524488000 true |
| 1.5k_keep64 | zt | 126 | 126 | 115 | 475804690 true |
| 1.5k_keep64 | rs | 103 | 8 | 8 | 475804690 true |
| 1.5k_keep64 | c | 101 | 101 | 101 | 475804690 true |
| 1.5k_keep64 | go | 182 | 171 | 163 | 475804690 true |
| 16k_keep64 | zt | 125 | 125 | 18 | 493020470 true |
| 16k_keep64 | rs | 116 | 10 | 10 | 493020470 true |
| 16k_keep64 | c | 104 | 104 | 104 | 493020470 true |
| 16k_keep64 | go | 159 | 129 | 129 | 493020470 true |
| 128k_keep64 | zt | 110 | 110 | 10 | 524488065 true |
| 128k_keep64 | rs | 112 | 9 | 9 | 524488065 true |
| 128k_keep64 | c | 111 | 111 | 111 | 524488065 true |
| 128k_keep64 | go | 180 | 110 | 110 | 524488065 true |

#### copy: line-by-line file copy, `read_lines` + `write` / BufWriter / bufio.Writer (wall / cpu / max RSS)

| language | 200 MB | 2 GB | same size |
|---|---|---|---|
| zt | 0.18s / 0.17s / 14 MB | 1.79s / 1.62s / 14 MB | yes |
| rs | 0.38s / 0.37s / 14 MB | 3.54s / 3.53s / 14 MB | yes |
| c | 0.18s / 0.17s / 14 MB | 1.77s / 1.57s / 14 MB | yes |
| go | 0.19s / 0.20s / 14 MB | 1.78s / 1.85s / 14 MB | yes |

#### download: `http_get_bytes` vs Go `http.Get` + `io.ReadAll` of a 64 MiB body from a Go server on loopback, 10 GETs in one process and 1 GET per process (wall / cpu / peak MB)

| language | case | result | output |
|---|---|---|---|
| zt | chunked x1 | 0.03s / 0.02s cpu / 65 MB | 1 gets, 67108864 bytes, last byte 235 |
| zt | chunked x10 | 0.15s / 0.14s cpu / 73 MB | 10 gets, 671088640 bytes, last byte 235 |
| zt | sized x1 | 0.03s / 0.02s cpu / 65 MB | 1 gets, 67108864 bytes, last byte 235 |
| zt | sized x10 | 0.18s / 0.17s cpu / 65 MB | 10 gets, 671088640 bytes, last byte 235 |
| go | chunked x1 | 0.05s / 0.06s cpu / 162 MB | 1 gets, 67108864 bytes, last byte 235 |
| go | chunked x10 | 0.19s / 0.25s cpu / 324 MB | 10 gets, 671088640 bytes, last byte 235 |
| go | sized x1 | 0.05s / 0.06s cpu / 162 MB | 1 gets, 67108864 bytes, last byte 235 |
| go | sized x10 | 0.18s / 0.24s cpu / 193 MB | 10 gets, 671088640 bytes, last byte 235 |
| zt/go | chunked x1 | 0.56x wall, 0.29x cpu, 0.40x peak | |
| zt/go | chunked x10 | 0.78x wall, 0.56x cpu, 0.23x peak | |
| zt/go | sized x1 | 0.47x wall, 0.30x cpu, 0.40x peak | |
| zt/go | sized x10 | 0.98x wall, 0.70x cpu, 0.33x peak | |

#### encode: 256 MB of random bytes, best of the runs (seconds, measured inside the program)

| language | hex | from_hex | base64 | from_base64 | peak MB | output |
|---|---|---|---|---|---|---|
| zt | 0.101 | 0.115 | 0.092 | 0.103 | 1625 | checked 268435456 bytes: hex 536870912 base64 357913944 round trips true |
| go | 0.247 | 0.174 | 0.137 | 0.100 | 2144 | checked 268435456 bytes: hex 536870912 base64 357913944 round trips true |

#### fanout: 1000 concurrent GETs, backend answers after 50 ms (wall / cpu / total peak)

| language | result | output |
|---|---|---|
| zt | 0.09s / 0.10s cpu / 66 MB | 1000 395925459 |
| rs | 0.10s / 0.10s cpu / 39 MB | 1000 395925459 |
| c | 0.10s / 0.09s cpu / 47 MB | 1000 395925459 |
| go | 0.11s / 0.09s cpu / 38 MB | 1000 395925459 |

#### hash: 256 MB of random bytes (seconds measured inside the program; ns per call for the 64-byte rows)

| language | md5 | sha1 | sha256 | sha512 | sha256 streamed | hmac_sha256 | sha256 of 64 bytes ns | hmac_sha256 of 64 bytes ns | peak MB | streamed peak MB |
|---|---|---|---|---|---|---|---|---|---|---|---|
| zt | 0.286 | 0.085 | 0.085 | 0.150 | 0.130 | 0.079 | 35 | 240 | 257 | 0 |
| go | 0.309 | 0.078 | 0.079 | 0.144 | 0.123 | 0.080 | 91 | 264 | 519 | 8 |

#### https: 1 KB gets on new connections, downloads (`read_bytes` loop), 64 KiB `write_bytes` uploads (wall / cpu / peak MB)

| language | case | result | output |
|---|---|---|---|
| zt | download_1073741824 | 0.93s / 0.33s cpu / 1 MB | downloaded 1073741890 bytes with the head |
| zt | download_134217728 | 0.13s / 0.04s cpu / 1 MB | downloaded 134217793 bytes with the head |
| zt | get | 0.44s / 0.24s cpu / 1 MB | 1000 gets, 1024000 body bytes |
| zt | tls12 download_1073741824 | 0.91s / 0.33s cpu / 1 MB | downloaded 1073741890 bytes with the head |
| zt | tls12 upload_1073741824 | 0.23s / 0.18s cpu / 6 MB | uploaded, server counted 1073741824 |
| zt | upload_1073741824 | 0.24s / 0.22s cpu / 5 MB | uploaded, server counted 1073741824 |
| go | download_1073741824 | 0.94s / 0.42s cpu / 4 MB | downloaded 1073741890 bytes with the head |
| go | download_134217728 | 0.13s / 0.05s cpu / 3 MB | downloaded 134217793 bytes with the head |
| go | get | 0.89s / 0.49s cpu / 9 MB | 1000 gets, 1024000 body bytes |
| go | tls12 download_1073741824 | 0.94s / 0.42s cpu / 5 MB | downloaded 1073741890 bytes with the head |
| go | tls12 upload_1073741824 | 0.24s / 0.20s cpu / 6 MB | uploaded, server counted 1073741824 |
| go | upload_1073741824 | 0.34s / 0.34s cpu / 4 MB | uploaded, server counted 1073741824 |
| zt/go | download_1073741824 | 1.00x wall, 0.79x cpu, 0.42x peak | |
| zt/go | download_134217728 | 0.97x wall, 0.76x cpu, 0.46x peak | |
| zt/go | get | 0.49x wall, 0.49x cpu, 0.11x peak | |
| zt/go | tls12 download_1073741824 | 0.97x wall, 0.79x cpu, 0.28x peak | |
| zt/go | tls12 upload_1073741824 | 0.93x wall, 0.87x cpu, 0.95x peak | |
| zt/go | upload_1073741824 | 0.70x wall, 0.66x cpu, 1.27x peak | |

#### hub: 1000 clients, one line per millisecond to all others, 10 s, server on 2 cores

| language | delivered / expected | p50 ms | p99 ms | cpu us/delivery | peak MB |
|---|---|---|---|---|---|
| zt | 9947930 / 9962028 | 44.82 | 240.29 | 2.05 | 169 |
| c | 8796195 / 8796195 | 3.67 | 37.80 | 2.21 | 89 |
| go | 8384607 / 8384607 | 2.85 | 26.76 | 2.22 | 38 |

#### kv_server: 1000 keep-alive connections, /get and /inc on 100 keys of a shared map, wrk 10 s, server on 2 cores

| language | requests/s | p50 ms | p99 ms | socket errors | cpu us/request | idle MB | 1000 idle conns MB | peak MB |
|---|---|---|---|---|---|---|---|---|
| zt | 418225 | 2.14 | 5.35 | 0 | 4.8 | 0.4 | 70.7 | 78 |
| zt_plain | 365570 | 2.42 | 7.57 | 0 | 5.4 | 0.5 | 66.5 | 75 |
| rs | 421935 | 1.79 | 41.88 | 0 | 4.7 | 0.3 | 97.6 | 102 |
| c | 417731 | 1.13 | 2.79 | 0 | 4.4 | 0.4 | 44.3 | 48 |
| go | 258332 | 3.52 | 8.21 | 0 | 7.1 | 1.4 | 23.0 | 41 |

#### parallel: Collatz steps over 1..n in chunks (wall / cpu / peak)

| language | sum 1 | sum 4 | speedup | list 1 | list 4 | speedup | list - sum at 4 |
|---|---|---|---|---|---|---|---|
| zt | 0.49s / 0.48s cpu / 1 MB | 0.14s / 0.50s cpu / 1 MB | 3.55x | 0.11s / 0.53s cpu / 63 MB | 0.16s / 0.53s cpu / 55 MB | 0.72x | 0.02s |
| zt natural (`ZONTAN_CPUS` 1 / 4) | - | - | - | 0.51s / 0.50s cpu / 31 MB | 0.15s / 0.51s cpu / 31 MB | 3.45x | - |
| zt natural sum (`ZONTAN_CPUS` 1 / 4) | 0.49s / 0.48s cpu / 0 MB | 0.14s / 0.50s cpu / 2 MB | 3.56x | - | - | - | - |
| rs | 0.45s / 0.43s cpu / 1 MB | 0.13s / 0.46s cpu / 1 MB | 3.46x | 0.47s / 0.45s cpu / 62 MB | 0.15s / 0.47s cpu / 39 MB | 3.17x | 0.02s |
| c | 0.43s / 0.42s cpu / 1 MB | 0.13s / 0.45s cpu / 2 MB | 3.38x | 0.46s / 0.45s cpu / 62 MB | 0.14s / 0.48s cpu / 39 MB | 3.19x | 0.02s |
| go | 0.63s / 0.62s cpu / 2 MB | 0.19s / 0.68s cpu / 2 MB | 3.33x | 0.65s / 0.65s cpu / 64 MB | 0.22s / 0.71s cpu / 119 MB | 2.99x | 0.03s |

#### run_capture: capture `cat` of a 100 MB file (wall / cpu / max RSS)

| language | result | output |
|---|---|---|
| zt | 0.13s / 0.11s / 129 MB | 100000024 0 |
| rs | 0.07s / 0.07s / 96 MB | 100000024 0 |
| go | 0.13s / 0.16s / 259 MB | 100000024 0 |

#### run_loop: run("true") with a live heap

| language | us per run, 0 MB heap (wall / cpu) | us per run, 200 MB heap (wall / cpu) | peak MB at 200 MB, 1000 runs |
|---|---|---|---|
| zt | 169 / 161 | 148 / 162 | 222 |
| rs | 164 / 159 | 162 / 168 | 221 |
| go | 210 / 266 | 191 / 260 | 191 |

#### server: 1000 keep-alive connections, wrk 10 s, server on 2 cores

| language | requests/s | p50 ms | p99 ms | socket errors | cpu us/request | idle MB | 1000 idle conns MB | peak MB |
|---|---|---|---|---|---|---|---|---|
| zt | 430666 | 2.29 | 5.18 | 0 | 4.6 | 0.4 | 66.8 | 75 |
| rs | 346151 | 2.48 | 268.99 | 0 | 5.8 | 0.3 | 97.5 | 102 |
| c | 492232 | 0.92 | 2.61 | 0 | 3.8 | 0.5 | 44.0 | 48 |
| go | 261915 | 3.47 | 8.17 | 0 | 7.0 | 1.3 | 23.1 | 40 |

#### spawn_heap: spawn + wait of a trivial task with a live heap

| language | us per spawn, 0 MB heap (wall / cpu) | us per spawn, 200 MB heap (wall / cpu) | peak MB at 200 MB, 2000 spawns |
|---|---|---|---|
| zt | 40 / 32 | 33 / 35 | 222 |
| rs | 56 / 46 | 46 / 42 | 219 |
| c | 40 / 34 | 36 / 38 | 190 |
| go | 0 / 0 | -8 / -1 | 182 |

#### stat_rename: 1,000,000 calls on one file, ns per call measured inside the program (best run)

| language | stat | lstat | rename | cpu s |
|---|---|---|---|---|
| zt | 422 | 422 | 3031 | 3.895 |
| go | 419 | 420 | 3475 | 4.398 |
| zt/go | 1.01x | 1.00x | 0.87x | 0.89x |

#### time_format: 1,000,000 calls of RFC 3339 format (nanosecond fraction), parse and UTC fields, ns per call measured inside the program (best run)

| language | format | parse | utc | cpu s |
|---|---|---|---|---|
| zt | 30 | 23 | 12 | 0.066 |
| go | 37 | 28 | 26 | 0.098 |
| zt/go | 0.81x | 0.82x | 0.46x | 0.68x |

#### tls: AEADs over 256 MB (ms measured inside the program, fresh outputs), X25519 us per call

| language | aes-128-gcm seal | aes-128-gcm open | aes-128-gcm open in place | chacha20-poly1305 seal | chacha20-poly1305 open | x25519 us | peak MB |
|---|---|---|---|---|---|---|---|
| zt | - | - | - | - | - | - | 81 |
| go | 80.3 | 56.9 | 26.7 | 229.9 | 196.9 | 23 | 778 |
| go purego | 1397.1 | 1375.9 | 1346.1 | 343.0 | 317.7 | 23 | 778 |

#### tls signatures: us per verify on Wycheproof samples, ECDSA first call in a fresh process

| language | rsa-2048 pkcs1v15 verify | rsa-4096 pkcs1v15 verify | rsa-2048 pss verify | ecdsa p-256 verify | ecdsa p-384 verify | ecdsa p-521 verify | ecdsa p-256 first call | ecdsa p-384 first call | ecdsa p-521 first call |
|---|---|---|---|---|---|---|---|---|---|
| zt | 15 | 58 | 16 | 61 | 183 | 367 | 90 | 211 | 428 |
| go | 22 | 102 | 22 | 35 | 330 | 871 | 43 | 1243 | 3160 |
| go purego | 25 | 102 | 27 | 108 | 328 | 866 | 130 | 1207 | 3102 |

#### tls_conns: RSS with open TLS connections to the fixture (MB)

| language | 0 connections | 100 connections | added |
|---|---|---|---|
| zt | 0.3 | 1.2 | 0.9 |
| go | 4.0 | 9.2 | 5.1 |

#### tls_handshake: sequential connect_tls + close to the Go fixture, ms per handshake (wall / client cpu)

| language | site | wall ms | cpu ms | peak MB | output |
|---|---|---|---|---|---|
| zt | ecdsa-chain | 0.512 | 0.402 | 1 | 2000 handshakes with ecdsa-chain.localhost |
| zt | p256 | 0.479 | 0.348 | 1 | 2000 handshakes with p256.localhost |
| zt | rsa-chain | 1.321 | 0.196 | 1 | 2000 handshakes with rsa-chain.localhost |
| zt | tls12 | 0.566 | 0.427 | 1 | 2000 handshakes with tls12.localhost |
| zt | tls12-rsa | 1.085 | 0.221 | 1 | 2000 handshakes with tls12-rsa.localhost |
| go | ecdsa-chain | 1.150 | 0.750 | 9 | 2000 handshakes with ecdsa-chain.localhost |
| go | p256 | 0.823 | 0.463 | 9 | 2000 handshakes with p256.localhost |
| go | rsa-chain | 1.892 | 0.433 | 9 | 2000 handshakes with rsa-chain.localhost |
| go | tls12 | 1.201 | 0.814 | 9 | 2000 handshakes with tls12.localhost |
| go | tls12-rsa | 1.680 | 0.493 | 9 | 2000 handshakes with tls12-rsa.localhost |
| zt/go | ecdsa-chain | 0.45x | 0.54x | | |
| zt/go | p256 | 0.58x | 0.75x | | |
| zt/go | rsa-chain | 0.70x | 0.45x | | |
| zt/go | tls12 | 0.47x | 0.52x | | |
| zt/go | tls12-rsa | 0.65x | 0.45x | | |

#### wordcount: stdin line by line; zt_file: `read_lines(path)`; zt_read_file, zt_read_bytes: `read_file`, `read_bytes` alone (wall / cpu / max RSS)

| language | 200 MB | 2 GB | RSS 2GB / RSS 200MB |
|---|---|---|---|
| zt | 0.70s / 0.69s / 14 MB | 6.75s / 6.74s / 14 MB | 1.00x |
| rs | 1.04s / 1.03s / 14 MB | 10.23s / 10.22s / 14 MB | 1.00x |
| c | 1.83s / 1.82s / 14 MB | 18.35s / 18.33s / 14 MB | 1.00x |
| go | 1.24s / 1.47s / 14 MB | 13.33s / 16.24s / 14 MB | 1.00x |
| zt_file | 0.68s / 0.66s / 14 MB | 6.71s / 6.70s / 14 MB | 1.00x |
| zt_read_bytes | 0.05s / 0.04s / 191 MB | 0.34s / 0.33s / 1907 MB | 10.00x |
| zt_read_file | 0.07s / 0.06s / 191 MB | 0.83s / 0.82s / 1907 MB | 10.00x |

#### Confirmation, best of 7: Time (best wall)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| fannkuch | 0.149s | 0.126s | 0.125s | 0.143s | 0.141s | 0.135s | 0.125s (c static) | 1.20x | 1.20x | 1.05x | 1.10x |
| grid | 0.180s | 0.145s | 0.146s | 0.359s | 0.215s | 0.364s | 0.145s (c) | 1.24x | 1.24x | 0.84x | 0.50x |
| group_by | 0.253s | 0.238s | 0.223s | 0.356s | 0.252s | 0.471s | 0.223s (c static) | 1.13x | 1.13x | 1.01x | 0.54x |
| http | 0.375s | 0.286s | 0.281s | 0.666s | 0.352s | 1.738s | 0.281s (c static) | 1.34x | 1.34x | 1.06x | 0.22x |
| stats | 0.389s | 0.311s | 0.311s | 0.557s | 0.549s | 0.580s | 0.311s (c static) | 1.25x | 1.25x | 0.71x | 0.67x |
| **geomean** | | | | | | | | 1.23x | 1.23x | 0.92x | 0.53x |

#### Confirmation, best of 7: CPU time (cgroup, best)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| fannkuch | 0.146s | 0.123s | 0.123s | 0.141s | 0.139s | 0.136s | 0.123s (c) | 1.19x | 1.19x | 1.05x | 1.07x |
| grid | 0.171s | 0.139s | 0.137s | 0.351s | 0.203s | 0.364s | 0.137s (c static) | 1.25x | 1.25x | 0.84x | 0.47x |
| group_by | 0.243s | 0.237s | 0.216s | 0.345s | 0.245s | 0.530s | 0.216s (c static) | 1.13x | 1.13x | 0.99x | 0.46x |
| http | 0.371s | 0.283s | 0.277s | 0.656s | 0.343s | 1.946s | 0.277s (c static) | 1.34x | 1.34x | 1.08x | 0.19x |
| stats | 0.380s | 0.306s | 0.303s | 0.551s | 0.540s | 0.658s | 0.303s (c static) | 1.25x | 1.25x | 0.70x | 0.58x |
| **geomean** | | | | | | | | 1.23x | 1.23x | 0.92x | 0.48x |

#### Confirmation, best of 7: Peak memory (cgroup memory.peak, MB; geomean over benches > 5 MB)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| fannkuch | 0.5 | 0.3 | 0.5 | 0.3 | 0.5 | 1.8 | 0.3 (c) | 1.91x | 1.91x | 1.91x | 0.29x |
| grid | 438.9 | 412.8 | 412.8 | 440.7 | 413.1 | 1035.8 | 412.8 (c static) | 1.06x | 1.06x | 1.06x | 0.42x |
| group_by | 117.3 | 85.1 | 84.8 | 128.4 | 124.7 | 166.2 | 84.8 (c static) | 1.38x | 1.38x | 0.94x | 0.71x |
| http | 0.5 | 0.8 | 0.5 | 1.2 | 0.5 | 8.3 | 0.5 (rust gnu) | 0.99x | 0.95x | 0.99x | 0.06x |
| stats | 31.9 | 31.0 | 31.1 | 46.4 | 46.3 | 84.3 | 31.0 (c) | 1.03x | 1.03x | 0.69x | 0.38x |
| **geomean** | | | | | | | | 1.15x | 1.15x | 0.88x | 0.48x |

### Open rows of the release measurement, profiled 2026-12-02

Raw data in `~/.cache/zontan-native/goal4-prof/` (not in the repo). Same VM as the release run (Colima, 6 vCPUs since 2026-11-30); Zontan at `ZONTAN_CPUS=1`; host load 2.7-3.3, and 5 during the last http_server round because another Zontan process ran on the Mac.

**Server requests/s.** Three more rounds of `server` and `kv_server` (`resources.zt none --scenarios server,kv_server --runs 1`): Zontan / best 0.88x, 0.87x, 0.93x (server, best is C) and 0.87x, 0.82x, 0.94x (kv_server), so the release run's kv_server 0.99x was a good run. Zontan is CPU-bound on its two cores: requests/s = 2 cores / CPU per request (5.41 us gives 370k, 368k measured). CPU per request is 1.11-1.20x C on server and 1.13-1.30x on kv_server; system time is equal, the difference is user time. The cause is the one measured for the p99 row ([d1-threads](../../docs/notes/d1-threads.md) §14 items 5-7): about 0.85 us more user time per request in the std HTTP path (4 KB read buffer, lowered header map, a heap `Result` per line, joined response lines). kv_server adds the `Shared` step (Zontan kv_server / server.zt on the same load 0.88-1.03x), not profiled on its own. 2026-11-27's 1.00x C was a good Zontan run while C was limited by wrk on the 4-vCPU VM.

**fannkuch** (1.19x C static). The Zontan code did not change: the 2026-11-28 compiler (2974cce) and today's give the same time (`zt_ab_batch.py`, best of 7: 1.012x). The C binary is byte-identical to the one in the asm-speed stage A mix (2026-11-28), and it went from 146 ms to 119-125 ms of user time on today's VM, while the 2026-11-28 Zontan binary went from 153 ms to 138-147 ms; the same check on grid and stats moved C by -5% and -10% and Zontan by -9% and -7%. So identical binaries give 1.05x on the 2026-11-28 VM and 1.16x on today's; the row moved with the VM, not with the code. Today's gap (about 23 ms of 147 against 125, `asm_mix.py`): `count_flips(perm)` mutates its copy of the caller's list, so every one of the 3.6M calls clones it on the heap (`rt.clone`, `rt.copy_words`, `rt.alloc_class`, `rt.free`, `drop`: 22 ms) where C copies into a stack array (`memcpy`/`memmove`/plt: 10 ms), plus 11 ms of inline reference counting around the call; spills 7 ms against C's 2.5 ms. Checks cost 1 ms (stage A probe); the mix's 16 ms "check" share is sampling skid of the loop's length loads.

**group_by** (1.13x C++ static). Zontan unchanged (A/B 1.012x). The C++ baseline went from 0.278 s (2026-11-28) to 0.216 s; no 2026-11-28 binary of it was kept, so the identical-binary check above is the evidence that the VM moved. Today: user time Zontan 226-237 ms against C++ 200-211 ms, system time equal (16-29 ms both), page faults 30,084 against 25,422 (`perf stat`). The gap of 22-25 ms: `rt.list_sort_int` 72 ms against `std::stable_sort` 60 ms (both merge sorts over 50 lists of about 40,000 Ints with values 1-1000), and reference counting net of `free` about 15 ms (drops and inline retain/release in `main` and `generate`), which C++ does not have; the allocators are level (Zontan `alloc_class` + `alloc` + `free` 29 ms against glibc `malloc` + `free` 35 ms).

**http_server, 4x wall in every language.** One `zontan-resources` container, the four binaries under `taskset`, 10 rounds, median (best):

| language | 4 CPUs wall | user | system | 6 CPUs wall | user | system |
|---|---|---|---|---|---|---|
| zt | 0.085s (0.073s) | 0.090s | 0.197s | 0.329s (0.258s) | 0.181s | 0.781s |
| c static | 0.071s (0.052s) | 0.022s | 0.191s | 0.258s (0.200s) | 0.063s | 0.667s |
| rust gnu | 0.075s (0.063s) | 0.064s | 0.181s | 0.289s (0.264s) | 0.162s | 0.691s |
| go | 0.399s (0.330s) | 0.740s | 0.351s | 0.542s (0.499s) | 1.059s | 0.622s |

The program is 4 clients and a server with 4 workers in one process doing 40,000 keep-alive round trips over loopback. On 4 CPUs the times are back at the 2026-11-28 level (4-vCPU VM: Zontan 0.066 s); on all 6 the system time grows 3.5-4x in every language, so the 4x is the 6-vCPU VM (wake-ups of idle vCPUs in a ping-pong), not a change in any program. Zontan's ratio to the best depends on that layout (1.02x on 2026-11-28, 1.19x in the release run, 1.2-1.4x on 4 of 6 CPUs, all noisy). What stays the same is user time: Zontan spends about 1.7 us more per round trip than C (client and server both run Zontan's std HTTP path: `write_request`, `read_response`, `read_request`, `write_response`), the server row's cause on both ends, plus reference counting (19 ms in the asm-speed stage A mix).

**Pinned since 2026-12-03.** `inside.py` now runs the `http_server` program under `taskset -c 0-3` in every column, the all-cores and ceiling columns included (`PINNED_CPUS`). Three rounds of `resources.zt http_server --runs 7 --scenarios "" --skip-selfbuild`, best of 7:

| round | zt wall | best wall | zt/best | zt CPU | best CPU | zt/best |
|---|---|---|---|---|---|---|
| 1 | 0.081s | 0.060s (rust gnu) | 1.37x | 0.270s | 0.182s (c static) | 1.48x |
| 2 | 0.070s | 0.056s (c static) | 1.26x | 0.263s | 0.182s (c) | 1.45x |
| 3 | 0.074s | 0.054s (c) | 1.37x | 0.270s | 0.183s (c) | 1.47x |

The ratio is over the 1.25x per-program bar; accepted by the user 2026-12-03 with the user-time cause above.

## Goal 4 on x86-64 and three new shapes (2026-12-04, main fc1aa27b + gate5)

Release gate 5 ([direction](../../docs/direction.md) §8): the goal-4 table on x86-64 as well as arm64, with three programs shaped like the 2026-12-03 head-to-head runs. These numbers were taken before gates 1 and 3 ended; the run after them is [Goal 4 for release 0.2](#goal-4-for-release-02-arm64-and-x86-64-2026-12-05-main-82b3d5bf).

**Method.** `sh zt-x64-goal4/run.sh <repo> --runs 3 --cpus 4-9` rsyncs the repository to the x86-64 Ubuntu host and runs the harness (`resources.zt`, `ZONTAN_CPUS=1`, best of 3) inside an `--platform linux/amd64` container; the harness knows the machine (`inside.py` picks `MUSL_TARGET`, the Dockerfile takes `ARG RUST_MUSL`). Load average 3.5 before and 1.05 after, programs on cpuset 4-9. No Python ports exist for the three new programs, so `run.py` needs `--skip python` for them. `http_server` needs cores 0-3 (`PINNED_CPUS`), so its row comes from a second run on cpuset 0-3 (load 0.7 before, 1.3 after); the first run's `fail` row is replaced by it. The ceiling columns (`-mcpu=apple-m4`) do not exist on x86-64 and are left out. Raw logs: `~/.cache/zontan-native/gate5-x64.log`, `gate5-x64-httpserver.log`, `gate5-x64-results.json`.

**Geomeans, Zontan / best of C/C++, Rust, Go over the 22 programs that ran** (the `http_server` row is not in the geomean rows): time 1.57x, CPU 1.58x, peak memory 0.83x. Over the 1.25x time bar: bytecode 6.05x, calls 3.23x, parser 2.18x, json 1.99x, spectral_norm 1.88x, fannkuch 1.77x, nbody 1.75x, group_by 1.69x, http_server 1.64x, http 1.62x, tokenize 1.48x, stats 1.48x, ledger 1.40x, report 1.40x, grid 1.39x, pipeline 1.35x, interp 1.31x, json_std 1.29x. Met: binary_trees 0.65x, sort_structs 0.92x, word_freq 0.75x. `spawn` is 6.81x against Go goroutines and is reported, not gated. The x86-64 table is much worse than arm64 (0.97x geomean on 2026-12-02); that agrees with the x86-64 backend gaps found in the 2026-12-03 head-to-head (global register map, loop-invariant `Bytes` work, slice copy), so it is not a new fact, and none of its causes is re-analysed here.

**The three new programs** (`bench/perf/calls`, `bytecode`, `parser`; each with `.zt`, `.rs`, `.go`, `.c`; sizes in `run.py`: calls 42, bytecode 30,000,000, parser 2,000,000). Clean room: only the shapes of the 2026-12-03 runs (many small calls with a recursion, a byte-code loop over `Bytes`, a recursive-descent parser over generated text); no code of any other project. The parser regenerates its input with an LCG, so every language reads the same bytes without a file. Outputs equal in all four languages.

| program | arm64 (Mac, Docker, main fc1aa27b) time, best of 3 | x86-64 time | peak MB arm64 / x86-64 |
|---|---|---|---|
| bytecode | 4.97x best (1.023 s against C static 0.205 s) | 6.05x | 0.4 / 0.3 (0.83x) |
| calls | 2.05x (1.005 s against Rust 0.491 s) | 3.23x | 0.5 / 0.8 (3.00x) |
| parser | 1.68x (1.144 s against Rust gnu 0.679 s) | 2.18x | 65.4 (1.27x) / 65.7 (1.28x) |

Likely causes as first written (hypotheses): call overhead (calls), `Bytes` index checks in the dispatch loop (bytecode), field loads and stores in a `mut` struct (parser). Measured on 2026-12-05 in [gate5-causes](../../docs/notes/gate5-causes.md): the `mut` struct hypothesis is refuted for both bytecode and parser; checks are 16-31% of each gap; calls is mostly `fib`'s second recursive call, which rustc turns into a loop. The arm64 log is `~/.cache/zontan-native/gate5-arm64.log` (only the three new programs and `hello` were run).

#### Time (best wall)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 0.188s | 0.310s | 0.290s | 0.739s | 0.348s | 0.524s | 0.290s (c static) | 0.65x | 0.65x | 0.54x | 0.36x |
| bytecode | 1.482s | 0.245s | 0.288s | 0.299s | 0.308s | 0.444s | 0.245s (c) | 6.05x | 6.05x | 4.95x | 3.34x |
| calls | 1.991s | 0.675s | 0.686s | 0.618s | 0.617s | 1.095s | 0.617s (rust gnu) | 3.23x | 2.95x | 3.23x | 1.82x |
| fannkuch | 0.268s | 0.152s | 0.173s | 0.220s | 0.163s | 0.161s | 0.152s (c) | 1.77x | 1.77x | 1.64x | 1.67x |
| grid | 0.431s | 0.312s | 0.310s | 0.613s | 0.351s | 0.540s | 0.310s (c static) | 1.39x | 1.39x | 1.23x | 0.80x |
| group_by | 0.452s | 0.280s | 0.267s | 0.957s | 0.307s | 0.593s | 0.267s (c static) | 1.69x | 1.69x | 1.47x | 0.76x |
| hello | 0.001s | 0.002s | 0.001s | 0.001s | 0.001s | 0.001s | 0.001s (rust) | 0.96x | 0.74x | 0.96x | 0.51x |
| http | 0.611s | 0.390s | 0.378s | 1.023s | 0.508s | 2.431s | 0.378s (c static) | 1.62x | 1.62x | 1.20x | 0.25x |
| http_server | 0.129s | 0.080s | 0.079s | 0.165s | 0.110s | 0.316s | 0.079s (c static) | 1.64x | 1.64x | 1.17x | 0.41x |
| interp | 0.663s | 0.540s | 0.506s | 0.924s | 0.514s | 0.520s | 0.506s (c static) | 1.31x | 1.31x | 1.29x | 1.28x |
| json | 0.801s | 0.466s | 0.457s | 0.784s | 0.403s | 0.475s | 0.403s (rust gnu) | 1.99x | 1.75x | 1.99x | 1.68x |
| json_std | 0.518s | 0.469s | 0.460s | 0.787s | 0.402s | 0.474s | 0.402s (rust gnu) | 1.29x | 1.13x | 1.29x | 1.09x |
| ledger | 0.315s | 0.227s | 0.225s | 0.575s | 0.296s | 0.366s | 0.225s (c static) | 1.40x | 1.40x | 1.06x | 0.86x |
| nbody | 0.510s | 0.364s | 0.357s | 0.291s | 0.292s | 0.570s | 0.291s (rust) | 1.75x | 1.43x | 1.75x | 0.89x |
| parser | 1.866s | 1.014s | 0.982s | 1.659s | 0.856s | 1.138s | 0.856s (rust gnu) | 2.18x | 1.90x | 2.18x | 1.64x |
| pipeline | 0.565s | 0.458s | 0.464s | 0.417s | 0.423s | 0.668s | 0.417s (rust) | 1.35x | 1.23x | 1.35x | 0.85x |
| report | 0.372s | 0.270s | 0.265s | 0.768s | 0.298s | 0.459s | 0.265s (c static) | 1.40x | 1.40x | 1.25x | 0.81x |
| sort_structs | 0.352s | 0.457s | 0.452s | 0.466s | 0.383s | 1.106s | 0.383s (rust gnu) | 0.92x | 0.78x | 0.92x | 0.32x |
| spawn | 0.022s | 0.029s | 0.029s | 0.034s | 0.033s | 0.003s | 0.003s (go) | 6.81x | 0.75x | 0.66x | 6.81x |
| spectral_norm | 0.570s | 0.311s | 0.304s | 0.303s | 0.311s | 0.310s | 0.303s (rust) | 1.88x | 1.88x | 1.88x | 1.84x |
| stats | 0.749s | 0.505s | 0.506s | 0.954s | 0.944s | 0.970s | 0.505s (c) | 1.48x | 1.48x | 0.79x | 0.77x |
| tokenize | 0.319s | 0.294s | 0.289s | 0.333s | 0.216s | 0.420s | 0.216s (rust gnu) | 1.48x | 1.10x | 1.48x | 0.76x |
| word_freq | 0.353s | 0.481s | 0.469s | 0.819s | 0.578s | 0.622s | 0.469s (c static) | 0.75x | 0.75x | 0.61x | 0.57x |
| **geomean** | | | | | | | | 1.57x | 1.47x | 1.40x | 0.93x |

#### CPU time (cgroup, best)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 0.188s | 0.305s | 0.282s | 0.733s | 0.339s | 1.228s | 0.282s (c static) | 0.67x | 0.67x | 0.55x | 0.15x |
| bytecode | 1.474s | 0.236s | 0.285s | 0.293s | 0.299s | 0.438s | 0.236s (c) | 6.24x | 6.24x | 5.03x | 3.36x |
| calls | 1.976s | 0.666s | 0.677s | 0.608s | 0.608s | 1.087s | 0.608s (rust) | 3.25x | 2.97x | 3.25x | 1.82x |
| fannkuch | 0.259s | 0.146s | 0.169s | 0.218s | 0.156s | 0.158s | 0.146s (c) | 1.78x | 1.78x | 1.66x | 1.64x |
| grid | 0.425s | 0.304s | 0.302s | 0.611s | 0.346s | 0.552s | 0.302s (c static) | 1.41x | 1.41x | 1.23x | 0.77x |
| group_by | 0.446s | 0.277s | 0.264s | 0.951s | 0.303s | 0.714s | 0.264s (c static) | 1.69x | 1.69x | 1.47x | 0.62x |
| hello | 0.000s | 0.001s | 0.001s | 0.000s | 0.001s | 0.001s | 0.000s (rust) | 0.92x | 0.74x | 0.92x | 0.51x |
| http | 0.600s | 0.381s | 0.378s | 1.016s | 0.507s | 2.771s | 0.378s (c static) | 1.59x | 1.59x | 1.18x | 0.22x |
| http_server | 0.511s | 0.312s | 0.310s | 0.632s | 0.424s | 1.000s | 0.310s (c static) | 1.65x | 1.65x | 1.21x | 0.51x |
| interp | 0.660s | 0.533s | 0.502s | 0.919s | 0.508s | 0.526s | 0.502s (c static) | 1.32x | 1.32x | 1.30x | 1.26x |
| json | 0.792s | 0.462s | 0.457s | 0.782s | 0.399s | 0.871s | 0.399s (rust gnu) | 1.99x | 1.73x | 1.99x | 0.91x |
| json_std | 0.509s | 0.462s | 0.456s | 0.783s | 0.400s | 0.864s | 0.400s (rust gnu) | 1.27x | 1.12x | 1.27x | 0.59x |
| ledger | 0.309s | 0.221s | 0.220s | 0.569s | 0.295s | 0.411s | 0.220s (c static) | 1.41x | 1.41x | 1.05x | 0.75x |
| nbody | 0.507s | 0.354s | 0.354s | 0.290s | 0.291s | 0.569s | 0.290s (rust) | 1.75x | 1.43x | 1.75x | 0.89x |
| parser | 1.864s | 1.009s | 0.977s | 1.652s | 0.852s | 1.191s | 0.852s (rust gnu) | 2.19x | 1.91x | 2.19x | 1.57x |
| pipeline | 0.558s | 0.451s | 0.455s | 0.414s | 0.416s | 0.669s | 0.414s (rust) | 1.35x | 1.24x | 1.35x | 0.83x |
| report | 0.369s | 0.266s | 0.257s | 0.761s | 0.293s | 0.516s | 0.257s (c static) | 1.44x | 1.44x | 1.26x | 0.71x |
| sort_structs | 0.344s | 0.453s | 0.446s | 0.463s | 0.380s | 1.159s | 0.380s (rust gnu) | 0.90x | 0.77x | 0.90x | 0.30x |
| spawn | 0.027s | 0.036s | 0.033s | 0.040s | 0.038s | 0.003s | 0.003s (go) | 8.02x | 0.81x | 0.69x | 8.02x |
| spectral_norm | 0.568s | 0.302s | 0.302s | 0.302s | 0.302s | 0.303s | 0.302s (c static) | 1.88x | 1.88x | 1.88x | 1.87x |
| stats | 0.746s | 0.497s | 0.498s | 0.947s | 0.938s | 1.092s | 0.497s (c) | 1.50x | 1.50x | 0.80x | 0.68x |
| tokenize | 0.316s | 0.289s | 0.288s | 0.328s | 0.215s | 0.713s | 0.215s (rust gnu) | 1.47x | 1.10x | 1.47x | 0.44x |
| word_freq | 0.350s | 0.481s | 0.465s | 0.818s | 0.574s | 0.759s | 0.465s (c static) | 0.75x | 0.75x | 0.61x | 0.46x |
| **geomean** | | | | | | | | 1.58x | 1.48x | 1.40x | 0.77x |

#### Peak memory (cgroup memory.peak, MB; geomean over benches > 5 MB)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 8.4 | 16.3 | 16.8 | 17.8 | 16.5 | 20.5 | 16.3 (c) | 0.52x | 0.52x | 0.51x | 0.41x |
| bytecode | 0.3 | 0.5 | 0.4 | 0.4 | 0.5 | 1.5 | 0.4 (c static) | 0.83x | 0.83x | 0.80x | 0.19x |
| calls | 0.8 | 0.3 | 0.5 | 0.2 | 0.5 | 1.7 | 0.2 (rust) | 3.00x | 2.34x | 3.00x | 0.43x |
| fannkuch | 0.5 | 0.5 | 0.4 | 0.5 | 0.4 | 1.6 | 0.4 (c static) | 1.42x | 1.42x | 1.13x | 0.32x |
| grid | 438.8 | 413.0 | 412.8 | 439.5 | 413.1 | 890.5 | 412.8 (c static) | 1.06x | 1.06x | 1.06x | 0.49x |
| group_by | 117.3 | 85.3 | 84.9 | 128.6 | 124.9 | 165.4 | 84.9 (c static) | 1.38x | 1.38x | 0.94x | 0.71x |
| hello | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 1.5 | 0.2 (c) | 1.00x | 1.00x | 1.00x | 0.17x |
| http | 0.3 | 0.5 | 0.2 | 0.8 | 0.8 | 8.8 | 0.2 (c static) | 1.22x | 1.22x | 0.41x | 0.03x |
| http_server | 1.7 | 1.7 | 1.5 | 1.9 | 1.7 | 8.7 | 1.5 (c static) | 1.14x | 1.14x | 1.01x | 0.19x |
| interp | 0.3 | 0.8 | 0.4 | 0.5 | 0.5 | 7.8 | 0.4 (c static) | 0.72x | 0.72x | 0.64x | 0.04x |
| json | 193.7 | 447.4 | 447.4 | 472.8 | 498.7 | 290.7 | 290.7 (go) | 0.67x | 0.43x | 0.41x | 0.67x |
| json_std | 193.7 | 447.4 | 447.4 | 472.6 | 498.5 | 313.1 | 313.1 (go) | 0.62x | 0.43x | 0.41x | 0.62x |
| ledger | 220.2 | 156.5 | 156.4 | 196.3 | 248.4 | 193.7 | 156.4 (c static) | 1.41x | 1.41x | 1.12x | 1.14x |
| nbody | 0.3 | 0.4 | 0.5 | 0.5 | 0.3 | 1.8 | 0.3 (rust gnu) | 0.84x | 0.64x | 0.84x | 0.16x |
| parser | 65.7 | 51.8 | 51.5 | 51.6 | 51.8 | 120.7 | 51.5 (c static) | 1.28x | 1.28x | 1.27x | 0.54x |
| pipeline | 383.7 | 382.5 | 382.5 | 382.8 | 382.8 | 384.8 | 382.5 (c static) | 1.00x | 1.00x | 1.00x | 1.00x |
| report | 146.0 | 164.1 | 164.1 | 158.2 | 160.5 | 184.9 | 158.2 (rust) | 0.92x | 0.89x | 0.92x | 0.79x |
| sort_structs | 115.0 | 115.9 | 115.9 | 131.2 | 159.2 | 116.0 | 115.9 (c) | 0.99x | 0.99x | 0.88x | 0.99x |
| spawn | 21.8 | 21.6 | 21.5 | 20.0 | 19.5 | 1.8 | 1.8 (go) | 12.48x | 1.02x | 1.12x | 12.48x |
| spectral_norm | 0.4 | 0.8 | 0.5 | 0.5 | 0.8 | 2.4 | 0.5 (rust) | 0.90x | 0.84x | 0.90x | 0.18x |
| stats | 32.1 | 31.1 | 31.1 | 46.2 | 46.5 | 83.9 | 31.1 (c) | 1.03x | 1.03x | 0.70x | 0.38x |
| tokenize | 81.0 | 110.7 | 110.6 | 106.7 | 106.9 | 222.4 | 106.7 (rust) | 0.76x | 0.73x | 0.76x | 0.36x |
| word_freq | 79.6 | 366.6 | 366.4 | 446.4 | 575.9 | 511.6 | 366.4 (c static) | 0.22x | 0.22x | 0.18x | 0.16x |
| **geomean** | | | | | | | | 0.83x | 0.78x | 0.70x | 0.57x |


## Goal 4 for release 0.2, arm64 and x86-64 (2026-12-05, main 82b3d5bf)

Release gate 5 ([direction](../../docs/direction.md) §9) closed with this run: the goal-4 programs and the three gate-5 shapes (`calls`, `bytecode`, `parser`) measured again after gates 1 and 3 and the gate-5 fixes (parser time, bytecode, `Bytes` remap, calls frame, `write_macho`). If `compiler/` changes before the 0.2 tag, the run is repeated; the version bump alone does not change generated code.

**Method.** arm64: `nice -n 10 bin/zontan run bench/perf/resources.zt --runs 3 --scenarios "" --skip-selfbuild`, linux-arm64 container on the M4 Pro (Colima, 6 CPUs), Docker lock held, no other container, load 2.5 at the start and 3.4 at the end. x86-64: `sh zt-x64-goal4/run.sh <repo> --runs 3 --cpus 4-9` on the Ubuntu host (load 0.0 at the start, 1.1 at the end), then `--cpus 0-3 http_server` for the server row (it needs cores 0-3, `PINNED_CPUS`). Zontan programs at `ZONTAN_CPUS=1`, best of 3, outputs checked equal in every language.

**Geomeans, Zontan / best of C/C++, Rust, Go.** Same program sets as before, so the rows compare with the 2026-12-02 (arm64) and 2026-12-04 (x86-64) runs.

| set | arm64 time | arm64 CPU | x86-64 time | x86-64 CPU |
|---|---|---|---|---|
| 17 programs (without `hello`, `spawn`, `http_server`) | 0.96x (was 0.97x) | 0.96x (was 0.97x) | 1.35x | 1.37x |
| the 17 and the three gate-5 shapes | 1.07x | 1.07x | 1.52x | 1.53x |
| every row the harness geomeans (x86-64 without `http_server`, as on 2026-12-04) | 1.09x | 1.09x | 1.52x (was 1.57x) | 1.53x (was 1.58x) |

Peak memory over the programs above 5 MB: arm64 0.80x (0.82x with `parser`), x86-64 0.81x (0.82x with `parser`); was 0.78x on arm64 and 0.83x on x86-64.

| gate-5 shape | arm64 time (2026-12-04) | arm64 time now | x86-64 time (2026-12-04) | x86-64 time now | peak MB arm64 / x86-64 now |
|---|---|---|---|---|---|
| bytecode | 4.97x | 2.72x (0.546 s against C static 0.201 s) | 6.05x | 4.61x (1.115 s against C 0.242 s) | 0.5 / 0.2 (sub-MB) |
| calls | 2.05x | 2.05x (1.011 s against Rust 0.493 s) | 3.23x | 3.00x (1.851 s against Rust 0.617 s) | 0.3 / 0.3 (was 0.5 / 0.8) |
| parser | 1.68x | 1.39x (0.937 s against Rust gnu 0.675 s) | 2.18x | 1.78x (1.518 s against Rust gnu 0.854 s) | 52.6 / 52.8 = 1.02x (was 65.4 / 65.7) |

Over the 1.25x time bar. arm64: bytecode 2.72x, calls 2.05x, `http_server` 1.72x (the VM row of the 2026-12-02 section, it compares only within a run), parser 1.39x, http 1.34x, stats 1.27x; grid fell to 1.19x. x86-64: the same 18 programs as on 2026-12-04 (bytecode 4.61x, calls 3.00x, json 1.98x, spectral_norm 1.88x, group_by 1.80x, fannkuch 1.78x, parser 1.78x, nbody 1.64x, `http_server` 1.63x, http 1.60x, report 1.47x, stats 1.46x, tokenize 1.45x, ledger 1.41x, pipeline 1.36x, grid 1.35x, json_std 1.29x, interp 1.28x). Each is a decided row of [Missed bars](../../docs/goals.md#missed-bars); group_by moved 1.69x -> 1.80x on x86-64 while arm64 stayed at 1.11x, not analysed. Peak over 1.25x above 1 MB: ledger 1.41x and group_by 1.38x on both, the `Str` layout row; `spawn` against goroutines is reported, not gated.

### arm64 (linux-arm64 container, M4 Pro)

#### Time (best wall)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 0.096s | 0.286s | 0.275s | 0.483s | 0.297s | 0.377s | 0.275s (c static) | 0.35x | 0.35x | 0.32x | 0.25x |
| bytecode | 0.546s | 0.203s | 0.201s | 0.220s | 0.221s | 0.296s | 0.201s (c static) | 2.72x | 2.72x | 2.48x | 1.85x |
| calls | 1.011s | 0.536s | 0.553s | 0.493s | 0.514s | 0.690s | 0.493s (rust) | 2.05x | 1.89x | 2.05x | 1.47x |
| fannkuch | 0.144s | 0.120s | 0.120s | 0.137s | 0.136s | 0.131s | 0.120s (c static) | 1.20x | 1.20x | 1.06x | 1.09x |
| grid | 0.171s | 0.154s | 0.144s | 0.352s | 0.205s | 0.362s | 0.144s (c static) | 1.19x | 1.19x | 0.84x | 0.47x |
| group_by | 0.243s | 0.238s | 0.219s | 0.353s | 0.250s | 0.453s | 0.219s (c static) | 1.11x | 1.11x | 0.97x | 0.54x |
| hello | 0.000s | 0.001s | 0.001s | 0.000s | 0.001s | 0.001s | 0.000s (rust) | 0.95x | 0.80x | 0.95x | 0.42x |
| http | 0.370s | 0.281s | 0.276s | 0.671s | 0.354s | 1.658s | 0.276s (c static) | 1.34x | 1.34x | 1.05x | 0.22x |
| http_server | 0.080s | 0.059s | 0.046s | 0.167s | 0.065s | 0.244s | 0.046s (c static) | 1.72x | 1.72x | 1.22x | 0.33x |
| interp | 0.347s | 0.409s | 0.402s | 0.660s | 0.421s | 0.414s | 0.402s (c static) | 0.86x | 0.86x | 0.82x | 0.84x |
| json | 0.321s | 0.316s | 0.309s | 0.359s | 0.267s | 0.332s | 0.267s (rust gnu) | 1.20x | 1.04x | 1.20x | 0.97x |
| json_std | 0.266s | 0.322s | 0.308s | 0.360s | 0.269s | 0.331s | 0.269s (rust gnu) | 0.99x | 0.87x | 0.99x | 0.80x |
| ledger | 0.159s | 0.161s | 0.156s | 0.221s | 0.221s | 0.283s | 0.156s (c static) | 1.02x | 1.02x | 0.72x | 0.56x |
| nbody | 0.227s | 0.292s | 0.291s | 0.233s | 0.233s | 0.310s | 0.233s (rust) | 0.97x | 0.78x | 0.97x | 0.73x |
| parser | 0.937s | 0.758s | 0.747s | 0.876s | 0.675s | 0.983s | 0.675s (rust gnu) | 1.39x | 1.25x | 1.39x | 0.95x |
| pipeline | 0.222s | 0.259s | 0.258s | 0.215s | 0.235s | 0.438s | 0.215s (rust) | 1.03x | 0.86x | 1.03x | 0.51x |
| report | 0.220s | 0.209s | 0.210s | 0.289s | 0.226s | 0.348s | 0.209s (c) | 1.05x | 1.05x | 0.97x | 0.63x |
| sort_structs | 0.219s | 0.322s | 0.322s | 0.286s | 0.344s | 0.772s | 0.286s (rust) | 0.76x | 0.68x | 0.76x | 0.28x |
| spawn | 0.069s | 0.078s | 0.071s | 0.089s | 0.086s | 0.001s | 0.001s (go) | 52.57x | 0.97x | 0.80x | 52.57x |
| spectral_norm | 0.215s | 0.257s | 0.256s | 0.212s | 0.212s | 0.292s | 0.212s (rust gnu) | 1.02x | 0.84x | 1.02x | 0.74x |
| stats | 0.384s | 0.303s | 0.303s | 0.585s | 0.543s | 0.578s | 0.303s (c static) | 1.27x | 1.27x | 0.71x | 0.66x |
| tokenize | 0.197s | 0.262s | 0.267s | 0.206s | 0.166s | 0.363s | 0.166s (rust gnu) | 1.19x | 0.75x | 1.19x | 0.54x |
| word_freq | 0.217s | 0.434s | 0.428s | 0.429s | 0.451s | 0.568s | 0.428s (c static) | 0.51x | 0.51x | 0.51x | 0.38x |
| **geomean** | | | | | | | | 1.09x | 1.01x | 0.97x | 0.61x |

#### CPU time (cgroup, best)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 0.096s | 0.279s | 0.273s | 0.481s | 0.297s | 0.695s | 0.273s (c static) | 0.35x | 0.35x | 0.32x | 0.14x |
| bytecode | 0.537s | 0.200s | 0.200s | 0.219s | 0.219s | 0.290s | 0.200s (c) | 2.68x | 2.68x | 2.46x | 1.85x |
| calls | 0.999s | 0.521s | 0.543s | 0.484s | 0.501s | 0.676s | 0.484s (rust) | 2.07x | 1.92x | 2.07x | 1.48x |
| fannkuch | 0.143s | 0.120s | 0.119s | 0.135s | 0.135s | 0.131s | 0.119s (c static) | 1.21x | 1.21x | 1.06x | 1.09x |
| grid | 0.167s | 0.153s | 0.138s | 0.351s | 0.205s | 0.375s | 0.138s (c static) | 1.21x | 1.21x | 0.82x | 0.45x |
| group_by | 0.242s | 0.238s | 0.215s | 0.352s | 0.245s | 0.523s | 0.215s (c static) | 1.13x | 1.13x | 0.99x | 0.46x |
| hello | 0.000s | 0.000s | 0.000s | 0.000s | 0.000s | 0.001s | 0.000s (rust) | 0.69x | 0.48x | 0.69x | 0.20x |
| http | 0.364s | 0.281s | 0.272s | 0.663s | 0.352s | 1.832s | 0.272s (c static) | 1.34x | 1.34x | 1.04x | 0.20x |
| http_server | 0.268s | 0.185s | 0.175s | 0.567s | 0.206s | 0.683s | 0.175s (c static) | 1.54x | 1.54x | 1.31x | 0.39x |
| interp | 0.347s | 0.406s | 0.400s | 0.652s | 0.418s | 0.433s | 0.400s (c static) | 0.87x | 0.87x | 0.83x | 0.80x |
| json | 0.312s | 0.314s | 0.307s | 0.359s | 0.267s | 0.542s | 0.267s (rust gnu) | 1.17x | 1.02x | 1.17x | 0.58x |
| json_std | 0.266s | 0.316s | 0.305s | 0.357s | 0.269s | 0.556s | 0.269s (rust gnu) | 0.99x | 0.87x | 0.99x | 0.48x |
| ledger | 0.152s | 0.157s | 0.155s | 0.220s | 0.218s | 0.322s | 0.155s (c static) | 0.98x | 0.98x | 0.70x | 0.47x |
| nbody | 0.227s | 0.291s | 0.290s | 0.229s | 0.233s | 0.310s | 0.229s (rust) | 0.99x | 0.78x | 0.99x | 0.73x |
| parser | 0.923s | 0.751s | 0.747s | 0.868s | 0.670s | 1.006s | 0.670s (rust gnu) | 1.38x | 1.24x | 1.38x | 0.92x |
| pipeline | 0.222s | 0.259s | 0.258s | 0.211s | 0.232s | 0.439s | 0.211s (rust) | 1.05x | 0.86x | 1.05x | 0.50x |
| report | 0.216s | 0.209s | 0.205s | 0.289s | 0.221s | 0.374s | 0.205s (c static) | 1.06x | 1.06x | 0.98x | 0.58x |
| sort_structs | 0.213s | 0.322s | 0.322s | 0.284s | 0.343s | 0.797s | 0.284s (rust) | 0.75x | 0.66x | 0.75x | 0.27x |
| spawn | 0.062s | 0.070s | 0.067s | 0.080s | 0.079s | 0.001s | 0.001s (go) | 49.18x | 0.93x | 0.79x | 49.18x |
| spectral_norm | 0.214s | 0.255s | 0.254s | 0.212s | 0.211s | 0.290s | 0.211s (rust gnu) | 1.01x | 0.84x | 1.01x | 0.74x |
| stats | 0.384s | 0.301s | 0.302s | 0.577s | 0.536s | 0.671s | 0.301s (c) | 1.28x | 1.28x | 0.72x | 0.57x |
| tokenize | 0.193s | 0.254s | 0.258s | 0.200s | 0.166s | 0.521s | 0.166s (rust gnu) | 1.16x | 0.76x | 1.16x | 0.37x |
| word_freq | 0.213s | 0.428s | 0.420s | 0.427s | 0.448s | 0.660s | 0.420s (c static) | 0.51x | 0.51x | 0.50x | 0.32x |
| **geomean** | | | | | | | | 1.09x | 1.01x | 0.97x | 0.53x |

#### Peak memory (cgroup memory.peak, MB; geomean over benches > 5 MB)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 8.3 | 16.3 | 16.5 | 17.7 | 16.3 | 19.8 | 16.3 (c) | 0.51x | 0.51x | 0.51x | 0.42x |
| bytecode | 0.5 | 0.3 | 0.4 | 0.3 | 0.5 | 1.8 | 0.3 (c) | 1.83x | 1.83x | 1.83x | 0.28x |
| calls | 0.3 | 0.3 | 0.3 | 0.3 | 0.3 | 2.0 | 0.3 (c) | 1.00x | 1.00x | 1.00x | 0.14x |
| fannkuch | 0.4 | 0.3 | 0.3 | 0.3 | 0.3 | 1.5 | 0.3 (c) | 1.39x | 1.39x | 1.39x | 0.25x |
| grid | 438.8 | 412.8 | 412.8 | 440.1 | 413.1 | 998.3 | 412.8 (c) | 1.06x | 1.06x | 1.06x | 0.44x |
| group_by | 117.3 | 85.1 | 84.8 | 128.3 | 124.7 | 166.9 | 84.8 (c static) | 1.38x | 1.38x | 0.94x | 0.70x |
| hello | 0.3 | 0.3 | 0.3 | 0.3 | 0.3 | 1.5 | 0.3 (c) | 1.00x | 1.00x | 1.00x | 0.18x |
| http | 0.3 | 0.5 | 0.3 | 1.1 | 0.3 | 8.3 | 0.3 (rust gnu) | 1.00x | 0.93x | 1.00x | 0.03x |
| http_server | 1.5 | 1.6 | 1.5 | 1.9 | 1.9 | 8.7 | 1.5 (c static) | 1.01x | 1.01x | 0.78x | 0.17x |
| interp | 0.4 | 0.5 | 0.4 | 1.1 | 0.5 | 7.7 | 0.4 (c static) | 0.98x | 0.98x | 0.80x | 0.05x |
| json | 177.7 | 447.3 | 447.3 | 472.7 | 498.6 | 291.1 | 291.1 (go) | 0.61x | 0.40x | 0.38x | 0.61x |
| json_std | 193.6 | 447.3 | 447.3 | 472.8 | 498.5 | 281.8 | 281.8 (go) | 0.69x | 0.43x | 0.41x | 0.69x |
| ledger | 220.0 | 156.3 | 156.1 | 196.1 | 248.3 | 194.9 | 156.1 (c static) | 1.41x | 1.41x | 1.12x | 1.13x |
| nbody | 0.4 | 0.3 | 0.3 | 0.3 | 0.3 | 1.8 | 0.3 (c) | 1.37x | 1.37x | 1.37x | 0.21x |
| parser | 52.6 | 51.6 | 51.7 | 51.5 | 51.7 | 180.5 | 51.5 (rust) | 1.02x | 1.02x | 1.02x | 0.29x |
| pipeline | 383.6 | 382.5 | 382.5 | 382.6 | 382.6 | 384.9 | 382.5 (c) | 1.00x | 1.00x | 1.00x | 1.00x |
| report | 146.0 | 164.1 | 163.8 | 158.0 | 160.3 | 180.1 | 158.0 (rust) | 0.92x | 0.89x | 0.92x | 0.81x |
| sort_structs | 114.9 | 115.9 | 115.6 | 131.2 | 158.9 | 116.2 | 115.6 (c static) | 0.99x | 0.99x | 0.88x | 0.99x |
| spawn | 4.5 | 5.2 | 4.8 | 3.8 | 4.5 | 2.0 | 2.0 (go) | 2.23x | 0.94x | 1.18x | 2.23x |
| spectral_norm | 0.3 | 0.3 | 0.3 | 0.4 | 0.5 | 2.6 | 0.3 (c) | 1.00x | 1.00x | 0.64x | 0.10x |
| stats | 31.9 | 30.9 | 30.9 | 46.2 | 46.3 | 81.3 | 30.9 (c) | 1.03x | 1.03x | 0.69x | 0.39x |
| tokenize | 80.6 | 110.6 | 110.5 | 106.5 | 106.8 | 198.7 | 106.5 (rust) | 0.76x | 0.73x | 0.76x | 0.41x |
| word_freq | 79.5 | 366.6 | 366.3 | 446.2 | 575.9 | 511.2 | 366.3 (c static) | 0.22x | 0.22x | 0.18x | 0.16x |
| **geomean** | | | | | | | | 0.82x | 0.76x | 0.68x | 0.54x |


### x86-64 (amd64 container, Ubuntu host; `http_server` row from the cpuset 0-3 run)

#### Time (best wall)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 0.196s | 0.312s | 0.287s | 0.742s | 0.342s | 0.524s | 0.287s (c static) | 0.68x | 0.68x | 0.57x | 0.37x |
| bytecode | 1.115s | 0.242s | 0.287s | 0.295s | 0.304s | 0.443s | 0.242s (c) | 4.61x | 4.61x | 3.78x | 2.51x |
| calls | 1.851s | 0.676s | 0.688s | 0.617s | 0.618s | 1.094s | 0.617s (rust) | 3.00x | 2.74x | 3.00x | 1.69x |
| fannkuch | 0.268s | 0.151s | 0.177s | 0.220s | 0.161s | 0.161s | 0.151s (c) | 1.78x | 1.78x | 1.67x | 1.66x |
| grid | 0.424s | 0.313s | 0.313s | 0.613s | 0.357s | 0.552s | 0.313s (c) | 1.35x | 1.35x | 1.19x | 0.77x |
| group_by | 0.484s | 0.282s | 0.269s | 0.954s | 0.307s | 0.586s | 0.269s (c static) | 1.80x | 1.80x | 1.58x | 0.83x |
| hello | 0.001s | 0.002s | 0.001s | 0.001s | 0.002s | 0.001s | 0.001s (rust) | 1.00x | 0.58x | 1.00x | 0.61x |
| http | 0.607s | 0.387s | 0.380s | 1.018s | 0.511s | 2.384s | 0.380s (c static) | 1.60x | 1.60x | 1.19x | 0.25x |
| http_server | 0.129s | 0.079s | 0.080s | 0.167s | 0.109s | 0.312s | 0.079s (c) | 1.63x | 1.63x | 1.18x | 0.41x |
| interp | 0.648s | 0.540s | 0.508s | 0.928s | 0.513s | 0.516s | 0.508s (c static) | 1.28x | 1.28x | 1.26x | 1.26x |
| json | 0.798s | 0.468s | 0.460s | 0.788s | 0.403s | 0.482s | 0.403s (rust gnu) | 1.98x | 1.73x | 1.98x | 1.66x |
| json_std | 0.524s | 0.467s | 0.461s | 0.786s | 0.406s | 0.482s | 0.406s (rust gnu) | 1.29x | 1.14x | 1.29x | 1.09x |
| ledger | 0.316s | 0.230s | 0.224s | 0.574s | 0.298s | 0.367s | 0.224s (c static) | 1.41x | 1.41x | 1.06x | 0.86x |
| nbody | 0.482s | 0.363s | 0.358s | 0.296s | 0.294s | 0.572s | 0.294s (rust gnu) | 1.64x | 1.34x | 1.64x | 0.84x |
| parser | 1.518s | 1.017s | 0.987s | 1.650s | 0.854s | 1.147s | 0.854s (rust gnu) | 1.78x | 1.54x | 1.78x | 1.32x |
| pipeline | 0.564s | 0.464s | 0.463s | 0.416s | 0.421s | 0.666s | 0.416s (rust) | 1.36x | 1.22x | 1.36x | 0.85x |
| report | 0.381s | 0.274s | 0.259s | 0.764s | 0.302s | 0.457s | 0.259s (c static) | 1.47x | 1.47x | 1.26x | 0.83x |
| sort_structs | 0.346s | 0.457s | 0.450s | 0.465s | 0.384s | 1.107s | 0.384s (rust gnu) | 0.90x | 0.77x | 0.90x | 0.31x |
| spawn | 0.022s | 0.030s | 0.027s | 0.045s | 0.042s | 0.003s | 0.003s (go) | 6.95x | 0.80x | 0.52x | 6.95x |
| spectral_norm | 0.570s | 0.307s | 0.304s | 0.305s | 0.305s | 0.307s | 0.304s (c static) | 1.88x | 1.88x | 1.87x | 1.86x |
| stats | 0.740s | 0.505s | 0.505s | 0.937s | 0.930s | 0.984s | 0.505s (c static) | 1.46x | 1.46x | 0.80x | 0.75x |
| tokenize | 0.314s | 0.292s | 0.292s | 0.334s | 0.216s | 0.433s | 0.216s (rust gnu) | 1.45x | 1.08x | 1.45x | 0.73x |
| word_freq | 0.328s | 0.485s | 0.481s | 0.831s | 0.585s | 0.643s | 0.481s (c static) | 0.68x | 0.68x | 0.56x | 0.51x |
| **geomean** | | | | | | | | 1.52x | 1.43x | 1.36x | 0.89x |

#### CPU time (cgroup, best)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 0.196s | 0.304s | 0.282s | 0.735s | 0.341s | 1.230s | 0.282s (c static) | 0.69x | 0.69x | 0.57x | 0.16x |
| bytecode | 1.113s | 0.237s | 0.285s | 0.294s | 0.299s | 0.437s | 0.237s (c) | 4.70x | 4.70x | 3.79x | 2.55x |
| calls | 1.842s | 0.667s | 0.680s | 0.609s | 0.610s | 1.087s | 0.609s (rust) | 3.03x | 2.76x | 3.03x | 1.70x |
| fannkuch | 0.264s | 0.146s | 0.169s | 0.218s | 0.156s | 0.159s | 0.146s (c) | 1.81x | 1.81x | 1.69x | 1.66x |
| grid | 0.420s | 0.305s | 0.303s | 0.612s | 0.352s | 0.555s | 0.303s (c static) | 1.38x | 1.38x | 1.19x | 0.76x |
| group_by | 0.482s | 0.275s | 0.263s | 0.952s | 0.305s | 0.709s | 0.263s (c static) | 1.83x | 1.83x | 1.58x | 0.68x |
| hello | 0.000s | 0.002s | 0.000s | 0.000s | 0.002s | 0.001s | 0.000s (rust) | 0.79x | 0.75x | 0.79x | 0.42x |
| http | 0.606s | 0.381s | 0.380s | 1.016s | 0.508s | 2.647s | 0.380s (c static) | 1.60x | 1.60x | 1.19x | 0.23x |
| http_server | 0.508s | 0.312s | 0.314s | 0.631s | 0.424s | 0.999s | 0.312s (c) | 1.63x | 1.63x | 1.20x | 0.51x |
| interp | 0.646s | 0.532s | 0.503s | 0.918s | 0.507s | 0.535s | 0.503s (c static) | 1.28x | 1.28x | 1.27x | 1.21x |
| json | 0.792s | 0.463s | 0.459s | 0.784s | 0.399s | 0.881s | 0.399s (rust gnu) | 1.99x | 1.73x | 1.99x | 0.90x |
| json_std | 0.522s | 0.461s | 0.455s | 0.785s | 0.401s | 0.923s | 0.401s (rust gnu) | 1.30x | 1.15x | 1.30x | 0.57x |
| ledger | 0.308s | 0.222s | 0.220s | 0.569s | 0.296s | 0.451s | 0.220s (c static) | 1.40x | 1.40x | 1.04x | 0.68x |
| nbody | 0.480s | 0.354s | 0.354s | 0.291s | 0.290s | 0.569s | 0.290s (rust gnu) | 1.65x | 1.36x | 1.65x | 0.84x |
| parser | 1.516s | 1.010s | 0.979s | 1.647s | 0.852s | 1.197s | 0.852s (rust gnu) | 1.78x | 1.55x | 1.78x | 1.27x |
| pipeline | 0.560s | 0.455s | 0.455s | 0.407s | 0.413s | 0.667s | 0.407s (rust) | 1.37x | 1.23x | 1.37x | 0.84x |
| report | 0.379s | 0.266s | 0.258s | 0.761s | 0.292s | 0.528s | 0.258s (c static) | 1.47x | 1.47x | 1.30x | 0.72x |
| sort_structs | 0.341s | 0.453s | 0.446s | 0.462s | 0.381s | 1.163s | 0.381s (rust gnu) | 0.90x | 0.76x | 0.90x | 0.29x |
| spawn | 0.026s | 0.033s | 0.028s | 0.042s | 0.041s | 0.003s | 0.003s (go) | 8.46x | 0.92x | 0.63x | 8.46x |
| spectral_norm | 0.568s | 0.302s | 0.302s | 0.302s | 0.302s | 0.304s | 0.302s (c static) | 1.88x | 1.88x | 1.88x | 1.87x |
| stats | 0.738s | 0.498s | 0.496s | 0.935s | 0.923s | 1.111s | 0.496s (c static) | 1.49x | 1.49x | 0.80x | 0.66x |
| tokenize | 0.314s | 0.289s | 0.285s | 0.329s | 0.212s | 0.730s | 0.212s (rust gnu) | 1.48x | 1.10x | 1.48x | 0.43x |
| word_freq | 0.326s | 0.479s | 0.474s | 0.825s | 0.583s | 0.847s | 0.474s (c static) | 0.69x | 0.69x | 0.56x | 0.38x |
| **geomean** | | | | | | | | 1.53x | 1.44x | 1.36x | 0.74x |

#### Peak memory (cgroup memory.peak, MB; geomean over benches > 5 MB)

| program | zontan | c | c static | rust | rust gnu | go | best | zt/best | zt/c | zt/rust | zt/go |
|---|---|---|---|---|---|---|---|---|---|---|---|
| binary_trees | 8.4 | 16.5 | 16.5 | 17.8 | 16.3 | 20.1 | 16.3 (rust gnu) | 0.52x | 0.51x | 0.52x | 0.42x |
| bytecode | 0.2 | 0.5 | 0.4 | 0.3 | 0.5 | 1.8 | 0.3 (rust) | 0.91x | 0.70x | 0.91x | 0.14x |
| calls | 0.3 | 0.5 | 0.5 | 0.3 | 0.5 | 1.7 | 0.3 (rust) | 1.16x | 0.70x | 1.16x | 0.21x |
| fannkuch | 0.4 | 0.3 | 0.8 | 0.3 | 0.5 | 1.6 | 0.3 (rust) | 1.28x | 1.20x | 1.28x | 0.25x |
| grid | 438.9 | 412.8 | 413.0 | 439.3 | 413.2 | 924.3 | 412.8 (c) | 1.06x | 1.06x | 1.06x | 0.47x |
| group_by | 117.5 | 85.1 | 85.1 | 128.3 | 125.2 | 161.5 | 85.1 (c static) | 1.38x | 1.38x | 0.94x | 0.73x |
| hello | 0.2 | 0.2 | 0.2 | 0.2 | 0.4 | 1.5 | 0.2 (c) | 1.00x | 1.00x | 1.00x | 0.17x |
| http | 0.5 | 0.8 | 0.5 | 0.8 | 0.5 | 8.9 | 0.5 (c static) | 1.00x | 1.00x | 0.96x | 0.06x |
| http_server | 1.7 | 1.7 | 1.5 | 2.0 | 1.8 | 8.5 | 1.5 (c static) | 1.12x | 1.12x | 0.90x | 0.19x |
| interp | 0.4 | 0.5 | 0.7 | 0.8 | 0.5 | 8.3 | 0.5 (c) | 0.80x | 0.80x | 0.76x | 0.05x |
| json | 177.7 | 447.6 | 447.4 | 472.7 | 498.6 | 274.1 | 274.1 (go) | 0.65x | 0.40x | 0.38x | 0.65x |
| json_std | 193.9 | 447.6 | 447.6 | 472.8 | 498.7 | 270.5 | 270.5 (go) | 0.72x | 0.43x | 0.41x | 0.72x |
| ledger | 220.1 | 156.5 | 156.4 | 196.3 | 248.4 | 194.3 | 156.4 (c static) | 1.41x | 1.41x | 1.12x | 1.13x |
| nbody | 0.5 | 0.4 | 0.5 | 0.5 | 0.3 | 1.5 | 0.3 (rust gnu) | 1.83x | 1.15x | 1.83x | 0.33x |
| parser | 52.8 | 51.8 | 51.6 | 51.9 | 51.8 | 120.5 | 51.6 (c static) | 1.02x | 1.02x | 1.02x | 0.44x |
| pipeline | 383.5 | 382.8 | 382.8 | 382.8 | 382.5 | 384.8 | 382.5 (rust gnu) | 1.00x | 1.00x | 1.00x | 1.00x |
| report | 146.0 | 164.1 | 164.0 | 157.9 | 160.4 | 179.8 | 157.9 (rust) | 0.92x | 0.89x | 0.92x | 0.81x |
| sort_structs | 115.1 | 115.9 | 115.9 | 131.2 | 159.2 | 116.3 | 115.9 (c) | 0.99x | 0.99x | 0.88x | 0.99x |
| spawn | 21.8 | 21.6 | 21.9 | 18.2 | 17.4 | 2.0 | 2.0 (go) | 10.90x | 1.01x | 1.25x | 10.90x |
| spectral_norm | 0.2 | 0.5 | 0.5 | 0.7 | 0.5 | 2.5 | 0.5 (c) | 0.50x | 0.50x | 0.48x | 0.10x |
| stats | 32.0 | 31.0 | 31.1 | 46.4 | 46.5 | 83.6 | 31.0 (c) | 1.03x | 1.03x | 0.69x | 0.38x |
| tokenize | 81.0 | 110.7 | 110.6 | 106.7 | 106.9 | 221.9 | 106.7 (rust) | 0.76x | 0.73x | 0.76x | 0.37x |
| word_freq | 79.4 | 366.6 | 366.6 | 446.2 | 576.1 | 511.5 | 366.6 (c) | 0.22x | 0.22x | 0.18x | 0.16x |
| **geomean** | | | | | | | | 0.82x | 0.76x | 0.68x | 0.56x |
