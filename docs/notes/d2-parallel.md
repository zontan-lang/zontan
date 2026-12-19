# D2: automatic data parallelism

Status: decided 2026-11-25 ([direction](../direction.md) §6.4 D2). Design only; the runtime and compiler changes land
in the stages of §11. D2 builds on D1 as merged through its stage 6 (main 2bbafae, [d1-threads](d1-threads.md)):
tasks are threads in one address space on Linux arm64, x86-64 and macOS, each thread has a context block at the base
of its 1 GB-aligned stack mapping, heaps are owner-aware, bit 53 marks SHARED objects, and the share walk, the claim
walk and the stop signal exist. Nothing in the language changes: no syntax, no annotation, no SPEC rule.

## Decisions at a glance

| Question | Decision |
|---|---|
| What runs in parallel | Lone `map` and `filter` over lists and ranges, fused chains ending in `len` or an Int `sum`, plain Int `sum`, `sort` and `sort_by`, when the callback is a known pure function or lambda and the remaining work is large enough (§1). |
| Purity | Proven by the compiler, never assumed: the callback and every function it can reach have empty effect sets (the checker's sets, carried into IR), make no call through a function-typed value, and hold no OS-state value. Aborts are allowed (§2). |
| Output | Identical to one thread for every input: results by index, the same Float operations per element, the same abort with the same message and trace. The lowest aborting unit wins: the coordinator resumes the site's sequential loop at that unit, and the sequential code aborts exactly as one thread would. Int `sum` keeps its running-sum overflow rule (§3). |
| When | A site goes parallel when the projected remaining work is at least `T_par` (about 100 us, measured per target): a static cost for straight-line callbacks, otherwise a clock probe at doubling counts, remembered per site. Units are claimed dynamically, one fetch-add each (§4). |
| Pool | One per process, P - 1 worker threads, P from affinity, cgroup `cpu.max` and `hw.activecpu`, capped by `ZONTAN_CPUS`; started at the first parallel region, parked between regions. Workers have D1 contexts but are not tasks: no effect, invisible to `wait` and `stop`. One region at a time; any other site runs inline (§5). |
| Memory | One heap, the coordinator's: every participant takes pages from the coordinator's regions, so results are born where they are used; nothing is adopted or copied. Callbacks that allocate or count use D1's SHARED marks: share walk at the start, every participant a borrower, claim walk at the join, marks cleared at the join in programs that never spawn (§6). |
| Atomics | Region bookkeeping only: fetch-add for unit and page claims, compare-and-swap for pool ownership, region entry and new regions. Object headers and the allocator's lists stay non-atomic. |
| Targets | Linux arm64, x86-64 and macOS from stage 1; wasm and `--no-opt` builds have no sites and are byte-identical to today's. |
| Rejected | an explicit `par_map` or annotation; static chunking; work-stealing deques; per-worker heaps adopted at the join; copying results; a pool started with the program; reassociating Float sums; bringing §6.5 of direction forward (§12). |

## 1. Scope

### 1.1 Sites

| Shape | Example | Unit | Stage |
|---|---|---|---|
| lone `map` over a list or a range | `range(0, n).map(fn(i) { steps(i + 1) })`, `xs.map(score)` | chunk of indexes | 1 (level A), 3 (level B) |
| fused chain ending in `len` or Int `sum` | `range(0, n).map(f).sum()`, `xs.filter(p).map(f).sum()` | chunk | 2 (A), 3 (B) |
| plain Int `sum`, `len` of a filter | `xs.sum()`, `xs.filter(p).len()` | chunk | 2 |
| lone `filter` | `people.filter(fn(p) { p.age > 30 })` | chunk | 2 (A), 3 (B) |
| `sort` of Int, Str, Float, Bytes; `sort_by` whose comparator `sort_keys.zt` reads as keys of a total order | `xs.sort()`, `rows.sort_by(fn(a, b) { a.balance > b.balance \|\| (a.balance == b.balance && a.name < b.name) })` | leaf block, split merge | 4 |
| `sort_by` with any other comparator, or Float keys compared with `<` | `xs.sort_by(fn(a, b) { closer(a, b) })` | one merge of the sequential algorithm | 4 |

Levels A and B are §2.2. A site reached from code that is already running in a region (a unit, a comparator) runs
inline: regions do not nest.

### 1.2 Not now, and what would change that

- `fold`, Float `sum` and chains ending in them: their operation order is their result. A map stage in front of one
  could run in parallel into a buffer while the reduction stays in order. Trigger: a measured program spending more
  than 20% of its time in such a map.
- `any`, `all`, `find`: parallel runs past the first hit; the lowest-unit rule of §3.2 would keep them exact. Trigger:
  the same 20% rule.
- Hand loops (`for` with `let mut` state): needs dependence analysis. No trigger planned.
- Callbacks with effects: never; their order is the program's output.

## 2. Eligibility

### 2.1 Purity

A site is eligible when all of these hold:

1. **Known target.** The callback is a lambda literal or a named function, or a function-typed parameter the
   optimizer has already resolved to one.
2. **Empty effects.** A new `Func.effects` (bit set) carries the checker's set for every function: declared, or
   inferred for private functions (check.zt `infer_private_effects`). A lambda inherits its enclosing function's
   effects in the checker (SPEC §7), so its own set is computed in IR from the calls in its body. The callback and
   every function reachable from it must have an empty set.
3. **No call through a function-typed value** in the reachable code: SPEC §7 lets such a call skip the effect check,
   which is the one way an effect could hide behind a pure signature.
4. **No OS-state values** (`File`, `Conn`, `Listener`, `Task`, `Shared`, `Lines`, `Chunks` and the other std handles) in the
   captures, the items or the reachable code: their drops close descriptors and D1 tracks who owns them.
5. **Thread target and optimized build**: not wasm, not `--no-opt` (the no-opt build stays the sequential reference).

A site reached from a step of a `Shared` is decided by this gate like any other: the step runs on the state's own task
context (§15), not forced inline. `Shared` is an OS-state value for rule 4, so no step can be a callback of a site.

Aborts (`requires`, `ensures`, index and overflow checks, `panic`-style user aborts, the depth limit) are not effects
and stay allowed; §3.2 makes them come out right.

### 2.2 Levels

Classified on the outlined unit function after `insert_rc`, together with everything it can reach:

- **Level A**: no allocation, no count update, no uniqueness test. Items and captures are only read; results are
  scalars or, for `filter`, the input items themselves. Stages 1 and 2.
- **Level B**: everything else (callbacks that build strings or structs, copy, or take counted references). Needs §6.3.
  Until stage 3 merges, level-B sites stay sequential.

## 3. What a program observes

The rule: stdout, stderr, the exit status, files written, a task's result and outcome are the same with D2 as with one
core, for every input. Timing, the set of cores used and peak memory are not output.

### 3.1 Results

- `map` writes result slot `i` from item `i`; `filter` keeps the sequential order (§6.4); Int totals combine in chunk
  order, and Int addition gives the same total in any grouping when nothing overflows (§3.3 covers overflow).
- Every element runs the same Float instructions as in the sequential loop, and every thread starts with the default
  FPCR / MXCSR, so Float results per element are bit-identical. No Float reduction is parallel (§1.2).
- Allocation order and addresses differ and are not observable: the language has no identity, map order is key order.

### 3.2 Aborts: the lowest unit wins

- Every unit has a key in sequential order: the chunk index for `map`, `filter` and chains; (pass, merge index) for
  general sorts. Participants claim units in key order.
- A participant whose unit aborts records the unit's key in its own slot and abandons the unit: it writes no message,
  walks no frames, flushes nothing. Nobody starts a unit above the lowest recorded key.
- When every unit below the lowest aborted unit has finished, the region ends. Workers still inside units above it
  are abandoned with D1's stop signal (§5.5), so a unit that would never finish cannot hang a program that one thread
  would have aborted. The coordinator then resumes the site's sequential loop at the start of the lowest aborted unit,
  with the state of all the units before it (filled slots, kept items, the running total).
- The sequential loop aborts at the same element with the same message, the same trace (the coordinator's own frames,
  since the abort now happens in the enclosing function's code) and the same spawn chain and exit path (an abort in
  the main thread exits, in a task it ends the task), because the callback is pure. If it does not abort (only
  resource exhaustion can make a pure unit abort once and not twice) the loop continues sequentially to the end; the
  objects of abandoned units stay unreachable in the coordinator's heap.
- The depth counter (x28 on arm64, its slot on x86-64) of a worker starts each unit at the coordinator's value at the
  site, so the depth limit stops the same element in a worker as in the sequential loop.
- Workers never print and never flush; the coordinator's stdout buffer is flushed by the ordinary abort path.

### 3.3 Int `sum`

The sequential rule stays (SPEC, closures.zt `checked_sum`): the running total aborts with `integer overflow: sum
exceeds Int range at <total> + <item>` at the first item whose addition leaves Int. A chunk records its exact total
and the lowest and highest running total relative to its own start; it adds in 64 bits and switches to a 128-bit path
for the rest of the chunk when its own running total leaves Int (a chunk can do that while the global total stays in
range). The coordinator walks the chunks in order with the exact total `S` so far: the first chunk with `S + high >
max`, `S + low < min` or a recorded abort is where the sequential loop resumes, with total `S`. Whatever comes first
there (an abort in the chain or the sum's own overflow) is what one thread does, with the same message. When
direction §6.5 lands with the vectorizer (overflow only when the total does not fit), the prefix extremes go and the
chunk totals stay.

### 3.4 Sorts

- **Total orders** (`sort` of Int, Str by bytes, Float by IEEE total order, Bytes; keyed `sort_by` whose keys are
  Int, Str, Bytes or Bool): a stable sort under a strict weak order has exactly one result, so any stable parallel
  algorithm gives it. Leaf blocks are sorted by the sequential routine, then runs are merged with merges split by
  co-rank so every participant has work in the last passes. These comparisons cannot abort.
- **Any other comparator**, including Float keys compared with `<`: prelude.md defines the result as what the
  bottom-up algorithm produces ("runs of 1, 2, 4, ... are merged left to right"). D2 runs exactly those merges: leaf
  blocks of 2^m items aligned to multiples of 2^m (passes 1..m done inside the block, in the sequential merge order),
  then pass by pass, the independent merges of a pass in parallel, each merge sequential inside. An inconsistent
  comparator therefore gives the documented result. A comparator abort is ranked by (pass, merge index); the
  coordinator reruns the lowest aborted merge alone with the sequential merge code (its input runs are intact, merges
  write the other buffer), inside the same runtime sort routine and so under the same return sites as one thread; if
  the rerun does not abort, it sorts again from the input sequentially.
- Workers compare and move words only; count changes of a sort stay where the sequential routine does them, on the
  coordinator.

### 3.5 Effects inside callbacks

A callback that prints, reads the clock, the random state or the environment is not eligible (§2.1), so its order is
kept. There is no print that skips the effect system.

## 4. When a site goes parallel

- **P = 1** never runs a region. The first region attempt determines P; P = 1 then sets a process-wide flag that turns
  every later gate into one load and a branch.
- **`T_par`**: one constant per target, measured in stage 1 as the region length at which a P = 4 run with parked
  workers beats the sequential loop by 1.5x; expected 50-150 us. `--parallel-always` sets it to zero.
- **Cost per element `c`**:
  - straight-line callbacks (no loop, no call), plain `sum`, `len`, and sorts of known orders: a static estimate from
    the instruction mix, so the site compiles to `n >= N` with `N = T_par / c`, no clock read;
  - otherwise a per-site word in the context block (sites are numbered at compile time) holds the last measured `c`.
    No estimate yet, every 64th region at the site, or a projection `n * c` between `T_par / 8` and `8 * T_par`:
    probe. Below `T_par / 8`: sequential without a clock read. Above `8 * T_par`: parallel at once.
  - The probe runs the sequential loop in segments ending at element counts 1, 2, 4, 8, ... and reads the clock after
    each; with `e` the time so far, the rest goes parallel when `e / k * (n - k) >= T_par` and at least two elements
    remain, and probing stops when the projection for the whole site falls below `T_par / 2`.
  - Level-B sites add the estimated cost of their walks (§6.3: input objects times the per-object walk cost, objects
    per item taken from the item type) before comparing with `T_par`.
- **Clock**: `cntvct_el0` and `cntfrq_el0` on arm64 (readable at EL0 on Linux, inside the Docker VM, and on macOS);
  `rdtsc` on x86-64 at a nominal 1 GHz (the x86-64 target is checked for output, not timed).
- **Units**: chunks of `k` elements with `k * c` near `min(50 us, remaining / (8 * P))`, at least one element.
  `--parallel-always` uses one element per chunk and one merge per sort unit. Sorts use aligned power-of-two leaf
  blocks of about the same work, then merges.

## 5. The pool

### 5.1 Workers

P - 1 threads started by the first region that passes its gate, with D1's thread start (`clone` on Linux, the
`darwin_thread_start` shim on macOS) and D1's stack mapping and context block. A failed start (`EAGAIN`, a thread
limit) sets P = 1 for the rest of the process. Workers live until the process exits; `exit_group` ends them.

### 5.2 P

Linux: the CPUs in `sched_getaffinity`, lowered to `ceil(quota / period)` of cgroup v2 `cpu.max` (the process's own
cgroup path from `/proc/self/cgroup`, every level up to the root, as Go 1.25 does; a read the sandbox refuses leaves
the affinity count). macOS: `hw.activecpu`, which counts both core kinds; dynamic claims absorb the speed gap between
performance and efficiency cores. Then `P = min(P, ZONTAN_CPUS)` when that variable is set: the runtime reads it from
the start-up environment block itself, under every run policy, as it reads its own arguments; it changes timing only.
It is how the single-thread tables, the A/B runs and loaded CI machines get P = 1 (`ZONTAN_CPUS=1`), on macOS too,
where no affinity call exists.

### 5.3 Not tasks

Workers have no task record, need no effect, and are invisible to `wait`, `stop`, the task table and `serve`'s
accounting. They inherit the sandbox like every thread (Landlock and seccomp follow `clone`) and make only futex or
semaphore calls, `mmap` for regions, and clock reads, all allowed under every policy.

### 5.4 Parking and ownership

- Between regions a worker polls the pool's generation word for about 2 us, then sleeps: `futex` on that word on Linux
  (no lost wake-up, since the wait compares the word), one Mach semaphore per worker on macOS (D1's join uses the
  same calls). The coordinator bumps the generation and wakes sleepers, then starts on units at once, so a worker that
  wakes late only loses its share. The spin length is set in stage 1 against the CPU bar of §9.
- One region at a time per process: a coordinator takes the pool with one compare-and-swap on its owner word and gives
  it back with a release store. A site that finds the pool taken (another task's region, a `serve` handler, a site
  inside a unit) runs inline.
- A worker enters a region with one compare-and-swap on the region's state word (entered count and a closed bit) and
  leaves with a release store; the coordinator closes the state and waits until every entered worker has left, so a
  late worker never touches a finished region.
- On x86-64 the atomic operations are native routines, as D1's stop handler is; the arm64 code uses `ldaxr`/`stlxr`
  loops (no LSE requirement).

### 5.5 Tasks, `serve`, `stop`

Any thread can coordinate: the main thread, a task, a `serve` handler. A coordinator task that is stopped or ends
while it coordinates first abandons its region: its exit path sends D1's stop signal to every worker still in the
region, whose handler sees a worker context and redirects to the worker's abandon path (D1's critical sections defer
it, as for tasks), waits until all have left, then continues as D1 does. A worker never ends a task or the process.
If D1b (safepoint stops) replaces the signal first, abandoning uses its polls instead.

## 6. Memory

### 6.1 One heap, many allocators

D1 gives every task its own heap and adopts it at `wait`. D2 does not: a program may run hundreds of regions a second
(stats runs 800 in 0.4 s), and per-worker heaps adopted at each join would map regions per worker per region, rewrite
owner words, leave partly used 64 MB regions behind in the coordinator's heap, and push the mapping count toward
`vm.max_map_count` (65,530). Instead the coordinator's heap serves every participant:

- At the region start every participant switches its allocator to arena mode: the coordinator sets its own per-class
  state aside (`current_pages`, `avail_pages`, `free_lists`, the bump range), the workers start empty.
- A participant that needs a page claims the next 64 KB page of the coordinator's page range (`page_region`, what
  `carve_page` cuts from today) with one fetch-add; when the range is used up, the participant maps a new region with
  the coordinator as owner and installs it with one compare-and-swap. Objects above the paged classes are bumped from
  spans claimed the same way; large blocks are mapped with the coordinator as owner and listed per participant.
- Frees during a region go to the freeing participant's lists, as today (`emit_free` uses the running context). A
  participant only frees objects it allocated in the region (§6.3), so no list ever holds another participant's page.
- At the join the coordinator restores its own state and appends each participant's pages (current and available per
  class), free lists, spans and large blocks: O(size classes) per participant, and nothing a region claimed is
  stranded. The rest of the page range stays the coordinator's.

Everything a region allocates is owned by the coordinator from birth, so a task that coordinates hands its results to
its waiter through D1's adoption unchanged.

### 6.2 Level A

No allocation and no counts in the unit code, so arena mode, walks and SHARED tests are all skipped. A `filter` of
heap items writes uncounted references into its output; the coordinator adds one count per kept item at the join,
while it closes the gaps (§6.4).

### 6.3 Level B

- **Share walk** at the region start over the input and the captures: D1's walk, generated per type, stopping at
  objects already SHARED.
- **Borrowers only**: while it runs a unit, every participant, the coordinator included, treats every SHARED object as
  borrowed. The slow paths of `inc`, `dec`, `release` and `unshare` already test the owner; they also test a context
  word set during units. No participant writes the header of an object that existed before the region, an in-place
  update of one copies it, and a borrowed reference that a unit stores into a result is uncounted.
- **SHARED test** in the unit function and in every function it can reach. Programs that spawn have it everywhere
  already; other programs get it only there, so code that never runs in a region keeps today's RC code.
- **Claim walk** at the join over the results of the finished units: a SHARED object owned by the coordinator gets one
  count per reference; an object without the bit was allocated in the region and is descended once (D1's walk mark);
  a SHARED object of another heap, or a static one, is left as it is.
- **Marks cleared** at the join in programs that never spawn: the bit is cleared on every non-static object reachable
  from the input and the captures, so code without the SHARED test never meets a marked object (it would never free
  it and would copy it on every update). Programs that spawn keep the marks, as after a `spawn`.
- **Cost**: the share walk and the clearing are O(input objects), the claim walk O(objects in the results), all on the
  coordinator; the gate counts them (§4). Lever if a bar misses: split the walks across the participants by item
  range.

### 6.4 Outputs

- `map`: the unfilled list the sequential lone map fills today (optimizations.md "Lone map and filter stages"); each
  unit fills its own slots.
- `filter`: the same unfilled list of capacity `n` as the sequential lone filter; a chunk writes its kept items from
  its own first index; at the join the coordinator moves them down in chunk order (O(kept)) and sets the length.
- Chains ending in `sum` or `len`: one record per chunk (total, prefix extremes, count, abort key).
- Sorts: the buffers the sequential routines already use.

### 6.5 Peak

A worker touches a few pages of its context block and stack. At the join a participant hands over at most one partly
used page per size class and one span, which the coordinator fills next. Bars in §9; `tests/leak` gets fixtures that
run level-A and level-B regions in a loop.

## 7. A region step by step

Coordinator, running site S of function E:

1. The gate passes (§4). Take the pool (compare-and-swap); taken, or P = 1, means inline. Start the workers on first
   use.
2. Level B: share walk. Arena mode on (§6.1).
3. Fill the region record: unit function, range `[k, n)` (k from the probe), unit size and count, input, captures,
   output, the depth counter at S; bump the generation; wake sleepers.
4. Run units like a worker.
5. Close the region and wait for entered workers to leave; on an abort, abandon those in units above the lowest key.
6. Join: allocator hand-over; level B claim walk and clearing; outputs (filter gaps, the ordered sum scan).
7. Give the pool back. Return the resume index to E's sequential loop: `n` when every unit finished, else the start of
   the unit where the loop must resume (§3.2, §3.3). The loop continues from there with no further probing.

Worker: poll, sleep, wake; enter; claim a unit with fetch-add; stop when the units are exhausted or the unit is above
the lowest abort key; run it with the site's depth; on an abort record the key and reset the stack to the worker loop;
leave.

## 8. Where the time goes today

Measured on the macOS host (M4 Pro, 12 cores = 8 performance + 4 efficiency) on 2026-11-24, one thread, approximate
(the host was running a verify). The ideal assumes the eligible part runs 3.6x faster at P = 4 and nothing else
changes.

| Program | Eligible part | Share | Sites | Ideal at P = 4 | Bar (§9) |
|---|---|---|---|---|---|
| parallel scenario, natural form (`range(0, n).map(f)` and `.sum()`, n = 4M) | Collatz steps, 0.51 s | ~100% | map, chain + sum | 3.6x | >= 3.0x list, >= 3.2x sum |
| stats | map/sum chains 280 ms of ~400 ms (hand loops 119 ms) | 70% | map, filter, chains + sum | 2.0x | >= 1.5x |
| sort_structs | `sort_by` 147 ms (70 + 77) of 197 ms, filter/map ~20 ms | 84% | keyed sorts, filter, map | 2.5x | >= 1.8x |
| report | formatting maps 125 ms (format 106, csv 19) of 205 ms; parse 62 ms stays | 61% | level-B maps | 1.8x | >= 1.5x |
| pipeline | chains 22 ms of ~49 ms (generate 24 ms) | 45% | filter, map, chains + sum | 1.5x | >= 1.3x |
| ledger, word_freq, json, group_by, fannkuch, spectral_norm | small or per-group sites (keyed sorts of entries, `render`'s maps, per-group `sort`, list initialisers) | small | | ~1x | not slower |

The remaining goal-4 programs have no site and compile to identical binaries.

## 9. Bars

D2 off means `ZONTAN_CPUS=1` (or the compiler before stage 1 for A/B); D2 on means `ZONTAN_CPUS=4` in the Linux
arm64 container, all cores on the macOS host.

Single core (D2 off, against the compiler before stage 1, zt_ab_batch, best of 15):

- programs without a site: byte-identical binaries (hello included);
- programs with sites: time geomean <= 1.01x, no program > 1.02x; peak <= 1.01x; binary <= +2%;
- self-build pinned to one core <= 1.02x; verify.sh wall and CPU <= 1.05x (verify sets `ZONTAN_CPUS=1` for its
  compiler processes if parallel jobs make it miss).

Parallel (D2 on against D2 off, best of 7):

| Row | Bar | Stage |
|---|---|---|
| parallel, natural list form | >= 3.0x; wall <= 1.25x the best explicit 4-thread list (C 0.14 s); CPU <= 1.10x | 1 |
| parallel, natural sum form | >= 3.2x; wall <= 1.25x the best explicit 4-thread sum (C 0.13 s); CPU <= 1.10x | 2 |
| stats | >= 1.5x | 2 |
| pipeline | >= 1.3x | 2 |
| report | >= 1.5x | 3 |
| sort_structs | >= 1.8x | 4 |
| 1M Int `sort`; 1M `sort_by` with a general comparator | >= 2.5x; >= 2.2x | 4 |
| every other goal-4 program | time <= 1.02x, peak <= 1.10x, CPU <= 1.10x | 1-4 |
| macOS host, natural sum form, load < 1 | >= 6x | 5 |

The goal-4 time and memory table keeps comparing single-threaded programs: Zontan runs with `ZONTAN_CPUS=1`, C, Rust
and Go as today. D2 gets its own table (wall, CPU, peak per program, D2 on and off), as direction §6.4 asks. Stage 5
may add hand-parallel Go versions (goroutines over chunks) of stats and sort_structs to that table, reported, not
gated.

## 10. Tests

- **References**: `--no-opt` is the sequential program. A hidden `--parallel-always` build forces a pool of three
  workers whatever P is, `T_par` = 0, one-element chunks and one-merge sort units, to maximise interleavings.
- **Golden**: verify.sh builds the golden programs that have sites a third time with `--parallel-always`, on every
  verify (Docker, `--mac`, the x86-64 golden).
- **tests/parallel/**, each run 200 times in each mode on linux-arm64, macOS and x86-64 without a failure:
  abort order (two aborting elements far apart, different messages), an abort below an endless unit (must abort, not
  hang), trace identity (an abort in a named callback inside a spawned task; the trace and spawn chain equal
  `--no-opt`), the depth limit inside a callback, sum overflow (inside a chunk, at a chunk boundary, a chunk whose own
  total leaves Int while the global total does not, negative overflow), filter order and counts of heap items, level-B
  maps (strings, structs, captured map lookups), sorts (NaN and -0.0, ties under keys, an inconsistent comparator, a
  comparator abort in an early and a late pass), nested sites, two tasks with regions at once, a coordinator task
  stopped mid-region, a region in a `serve` handler, a region under `--sandbox`, and `ZONTAN_CPUS=1` (no thread
  started).
- **Leaks**: `tests/leak` fixtures with level-A and level-B regions in a loop (tools/leak_check.sh).
- **Fuzz**: tools/fuzz.sh adds a third build, `--parallel-always`, compared with `--no-opt`; new shapes: map, filter
  and sum chains with aborting callbacks, sorts with odd comparators.
- **Mutation adequacy** (a Zontan tool, per the tools rule): the first-recorded abort instead of the lowest key; claims
  that continue above the lowest key; the worker depth not continued; the sum prefix extremes or the 128-bit path
  removed; filter gap closing off by one; the claim walk skipped; the coordinator not a borrower; the marks not
  cleared; split merges used for a general comparator. Each must be killed by the tests above.

## 11. Stages

One session per stage, each merged on its own. Every stage keeps verify.sh, verify.sh --mac, the x86-64 golden,
tests/net and tests/parallel green with outputs identical, meets the single-core bars of §9, and moves no goal-4 time
or memory row past its target.

| Stage | Content | Files | Bar | Model |
|---|---|---|---|---|
| 1. Pool and level-A maps | `Func.effects`; the eligibility pass and levels (§2); lone `map` over lists and ranges at level A, outlined unit functions; the gate with static costs, the probe and the per-site word (§4); the pool (§5) with P, `ZONTAN_CPUS`, parking, ownership and entry, atomic routines (x86-64 native); the abort protocol and resume (§3.2) and the abandon path; `--parallel-always`; tests/parallel for maps; fuzz third build; the natural-form rows in bench/perf/parallel and resources.zt; Linux arm64, x86-64, macOS | compiler/parallel.zt (new), compiler/ir.zt, compiler/check.zt, compiler/pipelines.zt, compiler/zontan.zt, compiler/codegen.zt, compiler/threads.zt, compiler/rt.zt, compiler/x64_translate*.zt, tools/fuzz.sh, tests/parallel, bench/perf | §9 single-core bars; natural list form row; mutation adequacy for the abort rule and the depth | large high |
| 2. Reductions and filter | Chains ending in `len` and Int `sum` with the ordered prefix check and the 128-bit path (§3.3); plain Int `sum`; level-A `filter` with gap closing and counts of kept heap items (§6.2, §6.4) | compiler/parallel.zt, compiler/pipelines.zt, compiler/closures.zt, compiler/rt.zt | natural sum form, stats, pipeline rows; the overflow message identical at every chunk boundary | large high |
| 3. Allocating and counting callbacks | Level B: arena mode and the hand-over at the join (§6.1), share walk, borrowers, SHARED tests per function, claim walk, clearing marks (§6.3); walk costs in the gate | compiler/parallel.zt, compiler/rt.zt, compiler/threads.zt, compiler/tasks.zt (walk generators), compiler/codegen.zt (RC emission per function) | report row; peak <= 1.10x on every row; leak fixtures; a test build that marks every object SHARED passes golden (as D1 stage 3 did) | large high; top high if it reopens the page or region layout |
| 4. Sorts | Total orders: leaf blocks and split merges; other comparators: the sequential merges pass by pass, (pass, merge) keys, rerun of the lowest aborted merge (§3.4); level-B comparators once stage 3 has merged | compiler/parallel.zt, compiler/rt.zt (`emit_merge_sort`, `rt_emit_keyed_sort`), compiler/sort_keys.zt | sort_structs and the 1M sort rows; an inconsistent comparator gives `--no-opt`'s result | large high |
| 5. Numbers and docs | The D2 table and the macOS row, goal-4 table under `ZONTAN_CPUS=1`; `zontan doc` topics (prelude note: these calls may use several cores with identical results; parallel.md: write the natural pipeline, keep effects out of hot callbacks, do not hand-chunk pure CPU work into tasks), concurrency.md "D2", optimizations.md, direction §6.4 and goals.md; an agent eval of a CPU-bound task (natural Zontan against goroutines in Go) | docs/, lib/doc/, bench/perf/README.md, bench/perf/resources.zt | none (measurement); the bars of stages 1-4 measured again | mid medium |

Order and overlap. Stage 1 can start now: it needs D1's threads on all three targets, merged with D1 stage 6. After
stage 1, stages 2 and 4 can run at the same time: stage 2 lives in the pipeline and closure lowering, stage 4 in the
merge-sort runtime and `sort_keys.zt`; both add region kinds to compiler/parallel.zt, and the second to merge rebases.
Stage 3 follows stage 2 (it reuses the filter join and changes RC emission per function) and must not run alongside
D1 stage 8, since both change the allocator in compiler/rt.zt. Stage 4 ships general comparators at level A if stage 3
has not merged; level-B comparators follow stage 3. Stage 5 comes last. D1 stage 7 (numbers) blocks nothing; it and
stage 1 both touch bench/perf/resources.zt, so the second rebases.

## 12. Alternatives rejected

- **Explicit API** (`par_map`, a `parallel` block, an annotation): every agent would have to decide where parallelism
  pays, size chunks and keep effects out, which is the opposite of goal 1; with identical output there is nothing for
  the writer to opt into.
- **Static chunking** (n / P items per participant): performance and efficiency cores and loaded machines make equal
  shares finish far apart; a fetch-add per unit costs well under 1% at 5-50 us units.
- **Work-stealing deques** (Rayon, TBB): needed for nested fork-join; regions do not nest, so one counter per region is
  enough.
- **Per-worker heaps adopted at the join** (D1's `wait`): region churn and mapping growth (§6.1).
- **Copying results** into the coordinator's heap: an extra pass over every result; the arena makes it unnecessary.
- **A pool started with the program**: costs every program with a site P - 1 thread starts, though most runs never
  pass a gate.
- **A compile-time switch or a per-site opt-out**: output never changes, so only resources could justify one, and
  `ZONTAN_CPUS`, affinity and cgroups already bound them without touching the program.
- **Reassociated or blocked Float sums**: change results; the evolution rule (direction §6.4) forbids that for running
  programs.
- **Bringing direction §6.5 forward** (Int `sum` aborts only when the total does not fit): the ordered prefix check
  keeps today's semantics at O(1) per chunk.
- **Atomic reference counts on shared objects**: rejected in D1 for the same reasons; the borrower rule keeps every
  header single-writer.
- **Trace capture in workers** (copying the message and linking worker frames into the coordinator's chain): the
  resume rule of §3.2 produces the identical abort with the ordinary sequential code and needs neither.

## 13. Stage 1 as built

Branch d2s1r, merged into main 2026-11-25. Stage 1 as §11 lists it: `Func.effects`, eligible lone `map` over lists and
ranges outlined into unit functions behind `OParallel` (compiler/parallel.zt), the region runtime and pool
(compiler/regions.zt, compiler/threads.zt; Linux futexes, macOS Mach semaphores and a parked word), x86-64 translation
of the region atomics, `--parallel-always` on `build`, `run` and `ir`, tests/parallel, the golden `parallel` kind, the
fuzz third run, tools/region_mutants.zt and the natural-form row in bench/perf/parallel + resources.zt.

### 13.1 Fixes found on the way

- **Static constant lists stay level A** (c4f751c): `insert_rc` put a drop on a `const_list` value, which made every
  unit that indexes a constant list level B, so no such site survived. The drop is skipped for constant lists.
- **Resume index range** (9bab21b): `bounds.zt` `evaluate` had no range for `OParallel`, so the sequential loop after
  a site (it starts at the region's resume index) lost safe-limit splitting and bounds-check removal; stats ran 1.125x
  at `ZONTAN_CPUS=1` (map_each +88%, range_map +40%). `OParallel` now gives [0, count.hi].
- **Units entered from outside**: scalarize, words and lengths treat an `OParallel` unit like a closure target (its
  signature is fixed by the region runtime); a codegen guard rejects a unit whose signature changed.
- **Docs**: `zontan doc` (std.task, std.net `serve`, std.fs, http-server) and docs/bytes.md still described tasks as
  forked processes, stale since D1 stage 6; reworded after docs/concurrency.md.

### 13.2 Writing tests that reach a region

Every case in tests/parallel is checked with `bin/zontan ir <file> --passes 40 --parallel-always | grep 'parallel f'`
(plain `ir` builds with D2 off and shows no site). What keeps a site from surviving: `.map(f).len()` is rewritten to
`map_len` and opens no region (index the result or pass it to `sum` / a digest); a unit body must be level A (a
literal list `[x][i]` allocates, a static constant list does not); `sum` is a prelude name. Expected files come from
`--no-opt` at `ZONTAN_CPUS=1`; `.stdout`, `.stderr` and `.exit` are compared separately.

### 13.3 Mutation adequacy

`bin/zontan run tools/region_mutants.zt <compiler> <target> <work dir> <runs>` breaks one piece of the region runtime
per mutant and runs tests/parallel/stress.sh against it (gated and `--parallel-always` against `--no-opt`, 20 s
timeout per run). macOS, 3 runs: **14 of 15 killed, 1 equivalent**.

| Mutant | Killed by |
|---|---|
| abort_first_recorded | first_abort.zt (a slow low element against a fast high one with another message) |
| abort_last_recorded | abort_order.zt "upper half" |
| probe_abort_ignored | abort_order.zt "first element" (gated) |
| resume_one_unit_late, resume_at_end | abort_order.zt |
| claims_above_lowest, upper_units_not_cancelled, units_run_critical, coordinator_not_cancelled | endless.zt (hang) |
| worker_depth_restarted | depth.zt (site under 500 nested calls; 500 + 9_700 overflows, 500 + 9_400 does not) |
| unit_end_not_clamped | clamp.zt (prime sizes, endless past `limit`; gated only) |
| probe_skips_an_element, region_never_closed, no_wait_for_workers | killed (the run's log did not keep which case) |
| stop_in_unit_ignored | **equivalent** (below) |

`stop_in_unit_ignored` drops the `UNIT_STOPPED` result of a unit. A real stop inside a unit goes through
`abandon_stopped_unit` (threads.zt), which stores `TASK_PENDING = 1` before returning `UNIT_STOPPED`; the claim path
stores `LOWEST = 0` (kept by the mutant), and `wait_for_workers` sets `stopped` itself when `TASK_STOP == 1`. Without
the result code the coordinator goes to `finish`: `clear_cancel_request` leaves `TASK_STOP == 1` alone, then
`critical_leave` (CRITICAL -> 0, PENDING = 1) jumps to `task_stopped`. The probe path ends the same way
(`probe_failed` -> `finish` -> `critical_leave`). The result code only shortens the path.

### 13.4 Numbers (Docker arm64, 4 CPUs)

| Bar (§9) | Result | |
|---|---|---|
| natural list form >= 3.0x | 0.46-0.47 s at `ZONTAN_CPUS=1`, 0.15 s at 4: 3.12-3.21x | met |
| natural list wall <= 1.25x C list_4 (0.14 s) | 0.15 s = 1.07x | met |
| natural list CPU <= 1.10x | 0.52 / 0.45-0.46 s = 1.13-1.16x | missed, platform (below) |
| no-site binaries byte-identical | 12 programs (nbody, binary_trees, word_freq, interp, tokenize, grid, json, json_std, ledger, report, pipeline, group_by) | met |
| site programs geomean <= 1.01x, none > 1.02x | stats 1.013, fannkuch 1.001, spectral_norm 0.997, sort_structs 1.008: geomean 1.005 | met |
| peak <= 1.01x; binary <= +2% | peaks equal; binaries +0.9-1.0% | met |
| self-build pinned to one core <= 1.02x | same input (main's compiler/): 1.008-1.016x; own source: 1.040-1.046x | met for the compiler's speed; the rest is compiler/ growing 1.7% (+1,600 lines), 1.021x with the old compiler |

A/B: zt_ab_batch against main 20071d5, `ZONTAN_CPUS=1`, best of 15; the no-site spread 0.994-1.024 is the noise
floor. Self-build: `docker run --cpuset-cpus=0`, hyperfine best of 10 and 15, host load 3.7-4.

**CPU bar, classified platform.** Four concurrent `ZONTAN_CPUS=1` copies of the same binary cost 509-520 ms task-clock
each against 452-485 ms alone (1.12x): the VM's cores slow each other down by about what the region costs. D2's own
CPU cost is about 1%. The explicit D1 4-task list on main costs 1.14x CPU (527 against 461 ms), C's list 1.07x, C and
Rust sums 1.10x. The VM exposes no hardware counters, so the split cannot be measured more finely.

### 13.5 Verification

All green on the merged tree (rebased on main 4103c76, seeds refreshed):

- verify.sh (Docker): golden 692 native + 692 `--no-opt` + 332 wasm, fuzz, checks: ok.
- verify.sh `--mac`: golden 691 native + 691 `--no-opt` + 332 wasm: ok.
- x86-64 golden (`zt-x64-golden`, includes tests/net and the `always` mode): 1039 pass, 0 fail.
- tests/net runs inside each golden above.
- tests/parallel/stress.sh, every one of the 11 programs, gated and `--parallel-always` against `--no-opt`: linux-arm64
  200 runs, macOS 200 runs (`ZONTAN_CPUS=6`), x86-64 40 runs (amd64 container under emulation): 0 differences. Three
  programs (endless, first_abort, stop_task) take about 1.5 s a run because their spins are sized to kill mutants;
  a full arm64 pass takes about 40 minutes.

### 13.6 Open points

- **Hand-chunked tasks regress**, fixed in stage 2 (§14.1): `list 4` in bench/perf/parallel (four tasks each
  running a site) took 150.2 ms on main and 182.2 ms with D2 on (1.21x wall, same CPU; 148.8 ms at
  `ZONTAN_CPUS=1`). One task takes the pool's three workers, the other three run their sites inline: seven threads on
  four CPUs, and the inline tasks finish last on three cores (a model predicts 1.19x). One task (`list 1`) goes
  parallel as intended (0.15 against 0.44 s). Adopted rule: a site declines the pool while running task threads >= P
  (a thread blocked in `wait` not counted). Stage 5 docs already say not to hand-chunk pure CPU work into tasks.
- **`T_par`** is frequency / 10_000 = 100 us (`T_PAR_DIVISOR` in compiler/regions.zt; `T_PAR` there is the context
  offset), a first guess, not the 1.5x crossover §4 asks to measure.
- **`SPIN_ROUNDS` 512** before parking, a first guess; the CPU row above is within the platform's own 1.12x.
- **No every-64th re-probe**: the probe runs on every call with `n >= min_n`, not as §4 describes.
- **x86-64 counter** is `rdtsc` at a nominal 1 GHz, as §4 says; the x86-64 target is checked for output only.

## 14. Stage 2 as built

Branch d2s2. Stage 2 as §11 lists it: chains ending in `len` and Int `sum`, plain Int `sum`, range sources for fused
chains, level-A `filter` with gap closing and counts of kept heap items, plus the task-aware decline of §13.6.
Builds with D2 off (`--no-opt`, wasm, the default `ir`) keep the old IR exactly.

### 14.1 Design as built

- **Keyed units and records.** A unit whose parameter count is the site's argument count + 2 is keyed: the runtime
  passes a record pointer as parameter 2. The records live in the coordinator's context block
  (`(PROBE_SLOTS + KEYED_UNITS) * RECORD_BYTES` = (64 + 960) * 32 bytes); a record is (end, total, low, high). Probe
  segment s writes slot s, claimed unit u writes slot `probes + u`; a keyed region returns the completed slot count
  instead of the resume index. Keyed regions cap units at 960 (`KEYED_UNITS`), so `--parallel-always` chunks are one
  element only up to 960 elements.
- **Builtins** (all level A): `unit_record`, `region_end` / `region_total` / `region_low` / `region_high` (0 when no
  pool ran), `region_start` (the end of the record before, 0 for slot 0), `region_gather` (moves a chunk's kept words
  down, consumes its list), `region_adopt` (adds one count per kept heap item and sets the length). The last two and
  `region_filled` test their counts against the list's capacity and die of a trap on a bad one
  ([safe-ir-ownership](safe-ir-ownership.md) §16.4). bounds.zt gives `region_start` and `region_end` the range
  [0, LENGTHS_HI].
- **Chains** (compiler/pipelines.zt): `plain_sum` turns `xs.sum()` on `List[Int]` into a zero-stage chain;
  `ranged_chain` lets `range(a, b)` feed a fused chain without building the list; `chain_in_parallel` accepts chains
  ending in `len` or Int `sum` whose stage callbacks are all pure. A sum unit records its relative total with its
  minimum and maximum prefix (low <= 0 <= high); the join scans the records in order with the exact total S and stops
  at the first record with `S + high` or `S + low` outside Int, where the sequential loop resumes with total S. The
  unit's first pass keeps only the total and the bitwise OR of the summed items; a chunk without a negative item
  records (total, 0, total), which is its exact prefix range. Only a chunk with a negative item walks its range a
  second time (the stages are pure) to compute the exact low and high, so the records and messages are those of the
  one-pass design. A `len` unit keeps only its count.
- **Unit bounds.** Units over a list walk `[max(lo, 0), min(hi, len(list)))` instead of `[lo, hi)`. The runtime
  always passes `0 <= lo <= hi <= len`, so the clamp changes nothing but lets bounds.zt (which now gives `min` and
  `max` of two Int ranges their range) drop the index check, as in the sequential loop. The record keeps the
  unclamped `hi`. Range sources are not clamped.
- **No 128-bit path** (deviation from §3.3): a unit whose own running total leaves Int gives up, as an abort does,
  so the sequential loop resumes at that chunk and decides what one thread would. Exact like the 128-bit path, much
  less code; it costs speed only for inputs whose partial sums leave Int while the total does not.
- **Filter** (§6.4): a unit stores its kept items from its own first index; the join gathers chunks in slot order.
  Heap items are written uncounted; the join's `region_adopt` adds the counts (§6.2).
- **Task-aware decline** (§13.6): pool word `RUNNING` counts task threads that are running. `spawn` adds 1, a task's
  end subtracts 1, and a join subtracts 1 before it blocks (futex on Linux, `_semaphore_wait` on macOS) and adds 1
  after (`add_running` in compiler/threads.zt, an ldaxr/stlxr loop). `region_take` (regions.zt `emit_take`, only when
  the program has threads) declines when `RUNNING >= WORKERS`: it releases the pool and runs the site inline.

### 14.2 Fixes found on the way

- **Spill weights in region scan loops** (fe135a9): stats ran 1.058x at `ZONTAN_CPUS=1` on the Mac. In `filter_each`
  the join's scan loop (counting up to the slot count an `OParallel` returns) keeps more than nine values live across
  `region_gather`; linear scan evicted the long-lived list, limit and length for their whole span, so the hot
  sequential loop reloaded three words per element. regalloc.zt `loop_depths` now marks a loop whose header compares
  against an `OParallel` result as a region scan, and a block weighs `8^hot / 8^region_scans` (a top-level scan
  weighs 0). Binaries without a site do not change. Stats: 395.2 ms on main, 405.9 before, 391.2 after (Mac, best
  of 15).
- **Unit loops cost more per element than the sequential loop** (stats 1.47x, pipeline 1.22x on Docker against
  bars 1.5x and 1.3x; not bandwidth: a C spin pool with the same loops scales 2.9x at 3 threads). Seen in `objdump`:
  - `unit_store` stored its unused Unit result to the stack every element; one such store makes a C replica 3.3x
    slower (ffb262b). fs.map at 4 CPUs 49.8 -> 25.3 ms.
  - `sum_unit` ran 19 instructions per element: an index check (the unit's bounds are parameters, so bounds.zt
    could not prove them), the `OArith` add re-checked after the explicit overflow guard, and the prefix min/max with
    three phi moves. Now 10: the unit bounds clamp above, `checked_sum` adds with `wrapping_add` after its own guard
    (this also removes a dead check from every sequential Int sum loop), and the sign-OR first pass. `filter_len_unit`
    lost its index check the same way (9 per element, as the sequential loop).
- **Darwin thread-count harness** (tests/parallel/stress.sh): `threads.opt hold busy` hung once. Two threads were
  blocked in `read` on the same fifo; on macOS closing the writer wakes only one of them with EOF, the other waits for
  a new writer (a two-thread C program hangs the same way, 13 of 30 runs). The busy mode now has a single stdin
  reader: the blocked task keeps the process alive through `wait`, without `hold`.
- **Fuzz** (tools/fuzz.sh): the `--parallel-always` build now also runs for cases with `.filter(` or `.sum(`, not only
  `.map(`. The generator already emits filters and Int sums over any `List[Int]`.
- **x86-64 hang in every program that spawns a task** (38e5854): 27 x86-64 golden cases (tests/parallel, tests/net
  tasks and young_heap, crypto_random, tls) hit the 120 s timeout in optimized and `--parallel-always` builds;
  `--no-opt` builds (no pool, so no `RUNNING` word) passed. The translator turned `stlxr` into `lock cmpxchg` whose
  comparand was the `ldaxr` destination register read at the `stlxr`. `add_running` loads, adds and stores back
  through one register, so the comparand was already the new value, `cmpxchg` always failed and the retry loop spun
  at the first `spawn`. The existing ldaxr/stlxr loops in regions.zt keep the loaded value in its own register, which
  hid the gap. `ldaxr` now also saves the loaded value in a per-thread area slot (`EXCLUSIVE_VALUE`) and `stlxr`
  compares with that; a translator test covers the load-add-store shape.

### 14.3 Tests

- tests/parallel/sum_overflow.zt (16 sites) and filters.zt (14 sites), each case a real site under
  `--parallel-always`: positive and negative overflow at every chunk boundary, a chunk whose own total leaves Int while
  the global total does not, near-max totals, an abort in a mapped stage before and after an overflow, filter order
  with Int, Str and `List[Int]` items, aborts in predicates. Expected files from `--no-opt` at `ZONTAN_CPUS=1`; gated
  and `--parallel-always` builds equal them at 2, 4 and 8 CPUs.
- tests/parallel/threads.zt now `uses task`, with three modes that stress.sh checks on Linux (`/proc/self/task`) and
  macOS (`ps -M`) at `ZONTAN_CPUS=2`: `busy` (a task blocked in `read_line` counts as running, so the site declines:
  2 threads), `inside` (a task runs the site while main waits: it takes the pool, 2 threads), `after` (an ended task
  is not counted: 2 threads).
- Facts for writing such tests: a `requires` contract in a callback makes the unit level B (its abort path builds a
  string), so it opens no site; abort with `[0][x + 1]` instead. A closure stored in a `let` and then passed to `map`
  is not fused; write the lambda inline. `map` builds its whole list before `sum` runs, so an abort in a map beats any
  sum overflow, even an earlier one; the fused chain keeps that order.

### 14.4 Mutation adequacy

tools/region_mutants.zt gained 13 mutants. All 28 on macOS, 3 runs (13 minutes): 26 killed, `stop_in_unit_ignored`
survives as the equivalent of §13.3, `join_counted_linux` is unchanged on macOS and was killed by hand in the Linux
container (the unmutated build gives 2 threads in `inside`, the mutant 1). Kills below checked per program at 2 and
4 CPUs.

| Mutant | Killed by |
|---|---|
| sum_high_test_skipped, sum_resumes_one_slot_late | sum_overflow.zt (gated and `--parallel-always`) |
| sum_low_test_skipped, sum_extremes_are_the_total, chunk_give_up_ignored | sum_overflow.zt (`--parallel-always` only) |
| negative_chunk_not_rewalked | sum_overflow.zt (`--parallel-always` only: peak and dip inside a chunk) |
| filter_gather_off_by_one | filters.zt; also sum_overflow.zt (`--parallel-always`) |
| filter_adopt_skipped, filter_adopt_without_dup | filters.zt |
| decline_skipped, spawn_not_counted | threads.zt `busy` (3 threads) |
| task_end_not_counted | threads.zt `after` (1 thread) |
| join_counted_darwin, join_counted_linux | threads.zt `inside` and `after` (1 thread) |

### 14.5 Numbers (Docker arm64, 4 CPUs)

Idle VM, `zt-cpus-rounds` (`ZONTAN_CPUS` 1 against 4, 8 interleaved rounds of 5), compiler at 5052cf3.

| Bar (§9) | Result | |
|---|---|---|
| natural sum form >= 3.2x | 3.81x | met |
| natural sum wall <= 1.25x C sum_4 (0.13 s) | 127 ms against 162.5 ms | met |
| natural sum CPU <= 1.10x | 1.04x | met |
| stats >= 1.5x | 1.75x (CPU 1.16x) | met |
| pipeline >= 1.3x | 1.27x (CPU 1.18x) | missed: serial share (below) |
| natural list form >= 3.0x (stage 1 row) | 3.60x | met |
| single core: site programs geomean <= 1.01x, none > 1.02x, peak <= 1.01x | geomean 0.999, peaks equal on all 16 rows | met |

**Pipeline.** `generate` builds the orders on one thread and takes about half of the program's single-core time, so
the parallel half cannot lift the whole past about 1.6x at 4 CPUs even with free regions; 1.27x is what remains after
the region costs. Decided 2026-11-26: the bar stays 1.3x and the miss is recorded here; no core change for it.

**Single core.** zt_ab_batch, main 9a418cb against d2s2, `ZONTAN_CPUS=1`, best of 11: geomean 0.999. tokenize
(1.033) and sort_structs (1.021) were above 1.02x in that batch and at 1.000/0.996 and 1.006/1.012 in two
rechecks of 31 runs: noise.

**Unit loops** (A/B ffb262b against 5052cf3, stats split into its parts, 3 rounds): parts 1 and 2 at 4 CPUs 1.31x
and 1.37x faster (27 -> 20 ms, 32 -> 23 ms), parts 4 and 5 unchanged, every part at 1 CPU 0.99-1.02x.

**Hand-chunked tasks** (§13.6): `list 4` in bench/perf/parallel 194 -> 156 ms at 4 CPUs with the decline, 158 ms at
`ZONTAN_CPUS=1`; with the stage 2 units 150 ms at both CPU counts.


### 14.6 Verification

Full runs on the stage 2 tree before the rebase (compiler at 38e5854), then a quick run and stress on the tree rebased
on main 61220cf (web stage 4):

- verify.sh (Docker), before the rebase: golden 694 native + 694 `--no-opt` + 332 wasm, fuzz 5 seeds x 200 cases, 0 mismatched: ok.
- verify.sh `--mac`, before the rebase: golden 693 native + 693 `--no-opt` + 332 wasm: ok.
- x86-64 golden (`zt-x64-golden`, includes tests/net and the `always` mode), before the rebase: 1045 pass, 0 fail. It was not rerun
  after the rebase.
- verify.sh `--quick` (Docker), after the rebase on 61220cf: golden 722 native, fuzz 1 seed x 100 cases, 0 mismatched: ok;
  `--mac --quick`: golden 727 native: ok. Seeds refreshed (chain point 55d620a, `chain.sh --last` ok). The stress runs below
  used binaries built at the rebase on 702e43b.
- Clone probe (arm64 and x86-64): ok.
- tests/parallel/stress.sh, all 13 programs, gated and `--parallel-always` against `--no-opt`: macOS 200 runs (`ZONTAN_CPUS=6`,
  binaries built before the rebase); after the rebase linux-arm64 50 runs and x86-64 20 runs (amd64 container under emulation).
  0 differences everywhere. Stage 1 ran 200 and 40; the shorter runs after the rebase were chosen on 2026-11-26 because
  the rebase only merged unrelated main changes, and the full arm64 pass takes about 40 minutes.
- Compiler test change in 1beeaa0: the word-mask check counts bands at least twice, because the unit loop splitter leaves
  a remainder loop. The x86-64 fix of §14.2 has its own test in x64_translate.zt.

## 15. Stage 3 design (level B)

Draft 2026-11-26, written before the first edit. It settles §6.1 and §6.3 against the runtime as stages 1-2 built
it. Deviations from §6 are marked.

### 15.1 One context word: `ARENA`

A new context word, 0 outside level-B regions, otherwise the coordinator's context base. It means two things at
once: allocate through the arena (§15.2) and borrow every SHARED object (§15.4). The coordinator sets its own
`ARENA` right after `open_region` and clears it after `wait_for_workers`; a worker sets it to `COORD_CTX` when it
enters a level-B region and clears it when it leaves. Probe segments run before it is set, so they count as the
sequential loop does and their slots `[0, k)` need no walk. Level-A regions never set it, so stage 1-2 code paths do
not change.

### 15.2 Arena allocation (deviation: a lock, and no set-aside)

- **Shared through the arena**, under one lock word in the pool (`ARENA_LOCK`, CAS 0 -> 1 with an `ldaxr`/`stlxr`
  loop, release with `stlr`), taken inside a critical section (`TASK_CRITICAL`) so the abandon signal never lands while
  it is held:
  - carving a page from the arena's `page_region`;
  - mapping a new region: owner word = the arena's context base, linked into the arena's `regions` list;
  - the unpaged bump range (classes 41-79, 1,280 B to 896 KB): every participant bumps the arena's `heap` range, so
    no participant holds a private span and nothing is left over at the join;
  - large blocks (class >= 80): owner prefix = the arena; in thread programs linked and unlinked on the arena's
    `TASK_LARGE` list; the large cache is bypassed (fresh `mmap`, `munmap` on free).
  A page claim is one lock per 64 KB of objects and the unpaged and large classes are at least 1,280 B, so the lock
  costs less than §6.1's fetch-add design needs in code (a fetch-add cannot install a new region's base and limit
  together).
- **Private to each participant**, as today: the paged classes' current and available pages and every free list
  (paged loose lists and unpaged lists). Frees in a region go to the freeing participant's lists, which only hold
  objects that participant allocated in the region (§6.1).
- **Young pages** (`alloc_young`) are skipped while `ARENA != 0`: the young page maps a region of the running heap.
- **The coordinator keeps its own state** (deviation from "sets its own per-class state aside"): no other participant
  reads its lists, so only its carves, bumps and large blocks change (they take the lock, against its own context).
- Emitted only in programs with a level-B site (a compile-time flag on `Asm`); other binaries are byte-identical.

### 15.3 Hand-over at the join

After every worker has left and before the walks, the coordinator walks the pool's worker contexts (`CONTEXTS`):

- per paged class: the worker's current page goes onto the coordinator's available list. A page there must have a
  non-empty free list (a later free would push it again: the D1 stage 8 cycle), so a current page whose free list is
  empty but whose bump range has room first moves one bump slot onto its free list; a full one is dropped (its next
  free lists it). The worker's available list is spliced in front of the coordinator's (walk to its tail).
- every free list (80 classes) is spliced the same way;
- the worker's words are zeroed, so its next region, maybe under another coordinator, starts empty.

**Aborts and stops**: when `LOWEST < UNITS` or the region was stopped, the workers' words are zeroed without the
hand-over (a signalled worker may have stopped between two list stores). Their pages hold only results of finished
units, which the coordinator owns through the region owner word; a later free lists a page again. The cost is memory
in runs that abort anyway, as §3.2 already accepts for abandoned units.

### 15.4 Borrowers

- The slow paths `shared_inc`, `shared_dec`, `shared_release` and `unshare` test `ARENA` first: non-zero means
  borrowed (skip the count, never unshare, so an in-place update copies). This also covers the coordinator, whose
  own pre-region objects the share walk marked.
- **Where the SHARED test is emitted** (`asm.shared_test`): per function, `program.threads || reach_b[f]`, where
  `reach_b` marks level-B unit functions and everything they can reach; the runtime routines and the per-type drop
  routines (emitted once, called from units and from other code) get it in every program with a level-B site, and
  the slow-path routines are emitted then. If a single-core bar misses, the lever is a second drop routine per type
  for unit code (drop labels keyed by `shared_test`).
- Statics already carry SHARED (`STATIC_RC`), so units never write their headers.

### 15.5 Walks

Codegen emits, next to `unit_entry`, a `walk_entry` per level-B site; `region_run` calls it through a new pool word
`WALKS` (0 = level A) with `x0` = mode, after the gate has passed and the workers are started:

| Mode | When | What |
|---|---|---|
| SHARE | before `open_region` | D1's share walk over every heap argument in `REGION_ARGS` except the output list (units fill it with raw stores) |
| GATHER | after the hand-over, `x1` = `BASE`, `x2` = the resume index | map sites only: two passes over output slots `[x1, x2)` with the new gather walk |
| CLEAR | after GATHER, programs without threads only | the new clear walk over the same arguments as SHARE |

- **Gather walk** (new kind `WALK_GATHER`, D1's claim walk does not fit: every region object is owned by the
  coordinator, so ownership cannot tell region objects from borrowed ones; the SHARED bit can): inline or static ->
  done; SHARED -> pass 0 adds one count when the owner is the running context, otherwise done; not SHARED -> born in
  the region: pass 0 marks (bit 51) and descends, pass 1 unmarks and descends.
- **Clear walk** (`WALK_CLEAR`): SHARED and not static -> clear bit 53 and descend; otherwise done. Clearing is its
  own visited mark.
- **Filter** keeps input items, which `region_adopt` already counts (its `dup` takes the slow path for SHARED items):
  no gather. **Chains** (`sum`, `len`) produce scalars: SHARE and CLEAR only.
- Slots at and above the resume index are refilled by the sequential loop; objects of units above the lowest abort
  stay unreachable (§3.2).
- **Eligibility added**: the argument types and the output item type must be walkable: no `Map`, type parameter or
  function type anywhere inside (`walk_label` refuses maps; closures carry no share word outside thread programs).
  Such sites stay sequential; captured map lookups are therefore not covered by stage 3 (limit, recorded).
- **Walk depth** (added after stage 3, 15.15): every argument, and the item type of a list argument, may nest at most
  one list of objects; deeper or recursive types stay sequential, because the gate prices walks per item, not per
  object.

### 15.6 Gate

For a level-B site the probe's parallel test becomes `e / k * (n - k) >= T_par + (n - k) * WALK_TICKS`, with
`WALK_TICKS` a per-item constant measured in this stage (share plus clear plus gather of one item of a struct of
strings). `ZONTAN_CPUS=1` never reaches a region, so the single-core cost is only the SHARED tests of §15.4.

### 15.7 Carrying the level to codegen

`settle_parallel_sites` keeps a site whose unit is level B when §15.5's eligibility holds and records it in a new
`IrProgram.level_b_units: List[Bool]` (or a field on `OParallel`); codegen reads it for `WALKS`, `walk_entry`,
`reach_b` and the arena flag. `--no-opt`, wasm and builds with D2 off keep the old IR exactly.

### 15.8 Tests and checks

- tests/parallel/level_b.zt, every case a real site under `--parallel-always` (check with `ir --passes 40
  --parallel-always | grep 'parallel f'`): maps building strings and structs of strings from struct items, nested
  lists, results that reference input strings (borrowed, counted by gather) and new strings, a filter with an
  allocating predicate, a chain with an allocating map stage, a `requires` contract in a callback, an abort in an
  allocating callback at a unit boundary, large (>= 1 MB) and unpaged (1,280 B+) results, a region in a task
  (thread program: owner checks, marks kept), the same site 1,000 times in a loop (hand-over).
- tests/leak fixtures: level-A and level-B regions in a loop (tools/leak_check.sh); peak <= 1.10x on every row.
- A hidden build flag that makes every allocation SHARED with the test everywhere: golden plus tests/parallel with
  `--parallel-always` give identical output (D1 stage 3's check; memory is not compared).
- Mutants (tools/region_mutants.zt): gather skipped, gather counts region objects, coordinator not a borrower,
  marks not cleared, hand-over skipped, current page dropped at the hand-over, lock not taken.
- Fuzz: the `--parallel-always` third build already runs for `.map(` cases; the generator's string and struct maps
  now reach level-B sites.

### 15.9 Order of work

1. Eligibility, `level_b_units`, and tests/parallel/level_b.zt expected files from `--no-opt` (sites still
   sequential, so outputs already match).
2. `ARENA` word, borrow test in the slow paths, per-function `shared_test`.
3. Arena allocation, lock, hand-over; x86-64 translator test for the lock loop.
4. Walk kinds and `walk_entry`; `region_run` calls; gate term.
5. Leak fixtures, the all-SHARED build, mutants, fuzz.
6. Numbers (report row, peaks, single core), verify, stress, §15.10-15.14 as built.


### 15.10 As built

Branch d2s3r, rebased on main 6b9a262 (stage 4 merged first). As 15.1-15.7, with these points found while building it:

- **Arena spare** (deviation from 15.3). Workers started every level-B region with empty lists and the join handed
  all their pages and free lists to the coordinator, which then reused only its own 1/P share of the next region's
  churn: a filter with an allocating predicate grew by about 280 KB per region (297 MB peak after 1,000 regions at 4
  CPUs, 1.9 MB at 1 CPU). Now the coordinator lends its available pages and its unpaged free lists to a spare in its
  context (80 words, `rt.arena_lend`, after the SHARE walk and before `open_region`); every participant pops the
  spare under the arena lock before it carves a page or bumps the unpaged range, and `hand_over_arena` gives the rest
  back (`rt.arena_return`, on both the adopt and the forget path). Every leak fixture stays flat (about 2 MB).
- **`--guard-heap` drops level B.** `guard_alloc` ignores the arena, so a guarded build keeps level-B sites
  sequential (`settle_parallel_sites` tests `program.guard_heap`); level-A sites are unchanged.
- **`Func.effects` was always empty.** `finish_fn` reset every lowered function's effects and lambdas never got
  any, so callbacks that print, draw random numbers or spawn tasks looked pure; level-B sites ran them in parallel
  (lost and reordered output). Declared effects are kept now and effectful builtins called directly are recorded.
- **`walkable` kept no seen set through tuples**, so a recursive type reached through a tuple (std.json values)
  overflowed the compiler's stack in `settle_parallel_sites`. Found by the all-SHARED golden run.
- **Borrowed-return callbacks were never parallel.** `rc.zt infer_borrowed_params` drops a heap parameter whose
  projection is consumed ("dirty", a move-out preference). For an OParallel unit whose callback returns a field of
  its item (`item.name`, a struct holding `item.name`), that made the list parameter owned, and
  `settle_parallel_sites` demoted the site to sequential (`!borrows_every_heap_param`). So until 991aca1 the
  "results that reference input strings" of 15.8 never reached a region, and three of the nine mutants of 15.12
  survived. OParallel operands are borrowed in RC, so units now ignore the dirty rule; callers are unaffected.
  Level B therefore covers every map whose callback returns parts of its item.
- **Sort regions clear `WALKS`.** Stage 4's sort regions call `region_run` with the static flag and never wrote
  `WALKS`, so after a level-B site a sort ran as level B: arena on, and the previous site's walks over the sort's
  arguments (tests/parallel/sorts.zt crashed after the rebase: it builds strings with a level-B map before its
  string sort). Static regions are level A: `region_run` clears `WALKS` when the static flag is set.
- **Gate.** `WALK_TICKS` is `T_par / T_PAR_PER_WALKED_ITEM` per item left after the probe. Measured with a
  map from a struct of strings to a pair of its strings (share, gather and clear of one item; excess of the
  `--parallel-always` time over a quarter of the one-core time, slope over n from 25,000 to 400,000): about 29 ns per
  item on the Mac, 31 ns in Docker, against about 1.6 ns of sequential work per item. `T_PAR_PER_WALKED_ITEM` stays
  3,000 (about 33 ns at `T_par` 100 us): the gate leaves out the (1 - 1/P) factor, so rounding up stays on the safe
  side (exact at P = 4 would be 2,585).
- **Probe floor.** The probe stopped once it had spent `MIN_PROBE_TICKS` (8 ticks, 333 ns on the 24 MHz counter).
  For `range(0, n).map(fn(i) { Item { ... } })` at n = 800,000 two cold items took that long, so the probe estimated
  about 167 ns per item (real: about 14), passed the gate and chose chunks of 300. The output was then laid out in
  runs of about 350 items from four participants, below one 16 KB page, and every later pass over it lost the
  prefetcher: reading it took 38-48% longer than reading a sequential copy (830-885 against 606-610 us at 4 CPUs;
  both about 610 us at 1 CPU), a map over it 22% longer, and a declined level-B map over it looked 5-20% slower at
  4 CPUs than at 1 (it was not: the same map over a list built by a `for` loop showed no difference). The probe now
  also needs `spent >= T_par / 32` (about 3 us; `MIN_PROBE_T_PAR_SHIFT`). That site now declines (14 ns per item is
  below the 33 ns walk term): the build takes 11.6 ms at 1 and 4 CPUs (before: 8.6 ms at 4 CPUs, a 1.33x bought with
  the bad layout), and later passes cost the same at 1 and 4 CPUs. No mutant: outputs are equal either way.
  Open points:
  - the walk term is one constant per item, so a range-sourced map with no heap arguments (gather only, about 7 ns
    per item of real overhead) is declined and loses its 1.33x build; the lever is a per-site walk weight from the
    site's walked arguments and the gather;
  - participants carve 64 KB pages one at a time from the shared page region, so even large chunks interleave
    (chunks 8 times larger: later reads still +15-18%; chunk = the balance cap n/32: +28%); the lever is
    per-participant page spans, which reopens the page layout (an expensive-to-reverse decision);
  - settle stores `SITE_MIN` without the walk term, so a declined large level-B site probes again at every call
    (measured: no cost).
- **Field take beside a borrowed sibling** (rc.zt, not D2 code, found by the self-build bar). In
  `flush_count_stubs(fg.cg.rt, mut fg.cg.asm)` the call borrows `fg.cg.rt`, and `reads_other_field` rejected the
  taken value `fg.cg.asm` itself as an operand because it is a projection of the same base. So the field was dup'd
  instead of taken; the callee cloned the `Asm` and its first push copied the whole code and fixup lists, once per
  call. That costs only when the compiler emits count stubs, which it does once its own source has level-B sites:
  the d2s3r compiler built itself 1.6-1.85x slower than main on one core. The search now receives the taken value
  and accepts it as an operand; the consumed base, the base itself and any other projection of the same field still
  stop it. 80,000 such calls: 2.59 s -> 0.00 s; the compiler's IR has 25 fewer dups. Self-build is now 0.855x of
  main (§15.13): the fix also speeds up code shaped like main's. Test: tests/native/field_take_past_reads.zt
  (`emit_beside`, `note_word`, checked to be a `take` in its `_takes` output).
- **All-SHARED build** (15.8). Build-time env var `ZONTAN_ALL_SHARED` (hidden, for checks): every allocation gets
  SHARED and every function the SHARED test. Two rules make it model a real program rather than a different one:
  - allocation sets SHARED only while `ARENA` is 0: inside a region SHARED means borrowed, so region-born objects
    marked SHARED were never counted or freed (level_b.zt's repeated `+` copied quadratically, about 34 GB);
  - pass 1 of the gather walk sets SHARED on region-born survivors. A level-B map's output list is allocated
    before `ARENA` is set, so in this build it carried SHARED while the items units stored into it did not, and
    D1's share walk (which stops at SHARED objects) never reached them at a later `spawn`; tasks then counted them
    through the unsynchronized fast path (level_b_tasks wrong or SIGSEGV in 9 of 40 runs). A normal build cannot
    reach that mix: SHARED is set only by share walks, which descend, and by statics, and the output list is never
    SHARED while units fill it (an in-place update of a SHARED object goes through `unshare`, which copies). Normal
    binaries are byte-identical before and after both rules.
- **Not covered** (limits kept from 15.5): sites whose arguments or result hold a `Map`, a type parameter or a
  function type, hence captured map lookups.

### 15.11 Tests

- tests/parallel/level_b.zt, 40,000 struct items: maps building strings and structs of strings, borrowed-return
  maps (`pick_name`, `fn(item) { item.name }`, `to_line`), list results (nested lists stay sequential since 15.15), a captured string, a filter with an
  allocating predicate, chains ending in `sum` and `len` with an allocating stage, a `requires` contract in a
  callback, unpaged (1,300-2,000 B) and large (1.1 MB) results, the same site 1,000 times, the input intact after.
- tests/parallel/level_b_tasks.zt: level-B maps inside five tasks, structs returned through `wait`, an abort in an
  allocating callback seen as a `wait` error, the same site 300 times in one task, task-owned and shared inputs.
- tests/parallel/level_b_rounds.zt: every level-B shape in a round loop with a fresh input per round, and
  stress.sh's memory check (peak of the `--parallel-always` build at 100 against 1,000 rounds, 4 CPUs, fail above
  8 MB growth). Mac: about 2.8 MB at both.
- tests/parallel/effects.zt: printing, random and spawning callbacks stay sequential.
- tests/leak/parallel_regions_leak.zt: level-A and level-B regions in a loop (tools/leak_check.sh).
- All-SHARED golden (`ZONTAN_ALL_SHARED=1`, tests/golden.sh, which also builds `--parallel-always`): 740 pass, 0 fail at c3b9aef (normal golden 740/0 too).

### 15.12 Mutation adequacy

tools/region_mutants.zt gained 10 mutants of stage 3. All 17 region mutants that touch level B or sorts (these 10
and the 7 of §16.4) on macOS with the compiler at c3b9aef, 2 runs each: 17 killed. The kills below come from one
run of tests/parallel/stress.sh per mutant at `ZONTAN_CPUS=4`, every program run to the end.

| Mutant | What it breaks | Killed by |
|---|---|---|
| gather_skipped | the join never runs the gather walk | level_b, level_b_rounds, level_b_tasks (outputs); memory check (run fails) |
| gather_counts_region_objects | gather counts region-born objects as borrowed | level_b_rounds memory check (22 MB at 100 rounds, 205 MB at 1,000) |
| coordinator_not_a_borrower | the coordinator's own objects are not seen as borrowed | level_b_rounds memory check (5.6 MB, 38 MB) |
| marks_not_cleared | the clear walk is skipped | level_b_rounds memory check (21 MB, 192 MB) |
| hand_over_skipped | the join keeps the participants' arena pages | level_b, level_b_tasks, sorts, filters, level_b_rounds (outputs); memory check (run fails) |
| current_page_dropped | the hand-over loses each participant's current page | level_b_rounds memory check (81 MB, 787 MB) |
| lock_not_taken | arena allocation without the arena lock | level_b, level_b_rounds, level_b_tasks, sorts, filters, nested (outputs); memory check (run hangs) |
| spare_not_lent | the coordinator lends no spare | level_b_rounds memory check (80 MB, 785 MB) |
| spare_not_returned | the join keeps the spare | level_b_rounds memory check (57 MB, 546 MB) |
| static_region_keeps_walks | a sort region after a level-B site keeps its walks | sorts.zt (gated and `--parallel-always`) |

The memory check carries six of the ten: those mutants leak but never change an output. Three of them
(gather_counts_region_objects, coordinator_not_a_borrower, marks_not_cleared) survived until 991aca1 made
borrowed-return sites parallel and level_b_rounds got a fresh input per round. `lock_not_taken` made a
level_b_rounds run spin forever, and the memory check, whose limit killed `/usr/bin/time` but not the program, hung
with it; stress.sh now runs the limit inside `time` and fails the check on a timeout (91f807f).

### 15.13 Numbers (Docker arm64, 4 CPUs)

Idle VM, compiler at c3b9aef. `zt-cpus-rounds` (`ZONTAN_CPUS` 1 against 4, 8 interleaved rounds of 5) for the
rows with a bar of their own; zt_ab_batch against main 6b9a262 (best of 10) for the rest.

| Bar (§9) | Result | |
|---|---|---|
| report >= 1.5x | 1.46x (219.5 -> 150.0 ms, CPU 1.07x) | missed: serial share (below) |
| sort_structs >= 1.8x (stage 4 row) | 1.94x (224.6 -> 116.1 ms, CPU 1.08x) | met |
| every other goal-4 program at 4 CPUs against main: time <= 1.02x, peak <= 1.10x | highest sort_structs 1.020, json_std 1.013; report 0.700; peaks equal on all 16 rows | met |
| single core: geomean <= 1.01x, none > 1.02x, peak <= 1.01x | geomean 1.002, peaks equal; sort_structs 1.026 in the batch, 0.996 in a recheck of 20 runs | met |
| self-build pinned to one core <= 1.02x | 0.855x (d2s3r 5.42-5.50 s, main 6.40-6.42 s, main's compiler source, 6 alternations, Mac) | met |

**Report.** `generate` builds the items, and the two `join`s and `parse_csv` run on one thread; only the two maps
that format lines are level-B sites. The row was 1.44x at 33b4e16 and is 1.46x now. Recorded as a miss, like the
stage 2 pipeline row; no core change for it.

**Single core.** The 1-CPU batch gave json_std 1.016 and report 1.015 as well; the earlier batch at 4c31d15 gave
sort_structs 1.003, json_std 1.016, report 1.015. sort_structs at 1.026 was one batch; 20 runs on the idle VM gave
0.996.

**Self-build.** Before the field-take fix of 15.10 the d2s3r compiler built itself 1.6-1.85x slower than main on one
core; the fix brings it to 0.855x of main.

**Cheapest level-B map** (not a goal-4 program). The probe program of 15.10's gate bullet (`xs.map(pair)` over n
struct items, 20 calls, items built by a declined site) as a whole program against main, which keeps the site
sequential because its callback allocates: at 1 CPU equal (n = 100,000 0.97x, 400,000 1.00x on minimums); at 4 CPUs
n = 100,000 1.01x, n = 400,000 1.02-1.05x on medians over 4 alternations of 21 runs, CPU 1.08-1.12x. The real work is
about 4 ns per item, far below the 33 ns walk term, yet worker threads are running during the map calls (the build
site alone starts none): settle does not count the walk term (third open point of the probe floor), so the site
probes again at every call, and now and then a probe passes the gate and runs a region that costs more than it
saves (probably a probe slowed by first touches of the fresh output list; not profiled). Threads were sampled at
30 ms in 10 runs at n = 1,600,000: 4 threads in 3 runs, 1 in the rest. Lever: count the walk term in settle, so a level-B site whose
per-item work is below its walk term stops probing, or let a level-B probe confirm its estimate over one more
doubling before it opens a region.

### 15.14 Verification

On the tree rebased on main 6b9a262 (compiler at c3b9aef; 91f807f changes stress.sh only):

- verify.sh (Docker): golden 732 native + 732 `--no-opt` + 339 wasm, fuzz 5 seeds x 200 cases, 0 mismatched: ok.
- verify.sh `--mac`: golden 739 native + 731 `--no-opt` + 339 wasm: ok.
- x86-64 golden (`zt-x64-golden`, includes tests/net and the `always` mode): 1095 pass, 0 fail.
- Golden with `ZONTAN_ALL_SHARED=1` (macOS, also builds `--parallel-always`): 740 pass, 0 fail; normal golden 740/0.
- tests/parallel/stress.sh, all 18 programs, gated and `--parallel-always` against `--no-opt`: macOS 2 runs at 2, 4
  and 8 CPUs, normal and all-SHARED builds (108 lines); linux-arm64 50 runs; x86-64 20 runs (amd64 container under
  emulation). 0 differences; level_b_rounds memory 2.7-2.8 MB on macOS, 0.8 MB on arm64, 1.8-1.9 MB on x86-64 at
  both 100 and 1,000 rounds.
- Mutants: 17 of 17 killed (§15.12). Fuzz `tools/fuzz.sh` seed 7 x 200 on macOS: 200 compared, 0 mismatched.
- Seeds not refreshed: both bootstraps passed with the seeds in bootstrap/.

After the rebase on main 9165051 (shared-state stage 1; 19 commits rebased by keeping both sides of every conflict, plus
the new tests/parallel/level_b_shared.zt), compiler built from the rebased sources, self-build fixed point z2 == z3:

- verify.sh (Docker): golden 745 native + 745 `--no-opt` + 344 wasm, fuzz 5 seeds x 200 cases, 0 mismatched: ok.
  `--mac`: golden 752 native + 744 `--no-opt` + 344 wasm: ok. x86-64 golden: 1123 pass, 0 fail.
- Golden on macOS: 754 pass, 0 fail, also with `ZONTAN_ALL_SHARED=1`.
- tests/parallel/stress.sh, all 19 programs: macOS 2 runs at 2, 4 and 8 CPUs, normal and all-SHARED builds (114 lines);
  linux-arm64 50 runs; x86-64 20 runs. 0 differences; level_b_rounds memory 2.7 MB on macOS, 0.8 MB on arm64, 2.0 MB
  on x86-64, equal at 100 and 1,000 rounds. Mutants: 17 of 17 killed.
- The single-core A/B against main 9165051 was not re-run: the rebase only merged field lists, imports and kind numbers.
- level_b_shared.zt covers level-B maps inside `change` and `inspect` steps, four tasks doing region steps on one state,
  `change` inside a map callback, and a struct holding a `Shared[Int]` through level-B maps. Output equals `--no-opt`
  under `--parallel-always` at ZONTAN_CPUS 1, 2, 4 and 8.
- A `change` in a callback is covered by the effects: `in_order` is true under `--parallel-always`, so that site stays
  sequential. `Shared[S]` is a plain `{ id: Int }` struct, so `walkable` accepts it; this is harmless because every
  operation on it needs `task` and makes the callback impure, so walkable does not refuse it (unlike Map).
- A site reached from a step is not forced inline: the step runs on the state's own context (a full task context, with
  the unit words and the arena at 0 outside regions), so the gate decides as in any task. Output is equal either way,
  only time differs. shared-state.md rule 11 and §2.1 above were reworded in shared-state stage 3.

### 15.15 Walk depth (self-build regression)

Found when the container self-build went from 4.6-4.8 s (2026-11-18) to 7.5-7.9 s (2026-11-27).

- **Cause.** About 0.7 s is input growth (compiler/ 3.99 -> 4.79 MB; on a fixed input the compilers 92e2a17..bec0bab
  stay within 6%). The rest is level-B regions in the compiler's own maps over `program.funcs` and similar lists,
  first run at c7d98e8 (1.70x on a fixed input, about 1.10-1.16x at 1350ca2 after the later stage 3 fixes). The
  1350ca2 compiler built with level B off gives byte-identical output 1.37x faster; pinned to one CPU it equals
  that build (6.23 against 6.19 s, Docker), at 4 CPUs it is 8.26 against 6.17 s. So the SHARED tests of 15.4 cost
  about 0.6%; the cost is regions that run. Mac `sample`: share, clear and gather walks about 1.6 s, spread over
  `call_borrows` (rc.zt), `level_a_funcs`, `merge_straight_jumps`, `inline_small_leaves`, `word_summaries` and
  others, each losing about its walk cost.
- **Why the gate passed them.** The walk term of 15.6 is one constant per item (33 ns, measured on a struct of
  strings), but the walks visit the whole heap graph of every unit argument. A `Func` item (blocks -> insts) walks
  the whole function's IR, so its real walk cost is unbounded against a constant price.
- **Rule** (`walk_per_item_is_bounded` in parallel.zt, `nests_lists_at_most` in types.zt): a level-B unit argument,
  or the item type of a list argument (the output list included), may nest at most one list of objects
  (`WALKED_LIST_LEVELS_PER_ITEM = 1`); lists of scalars count as one object, and a recursive type fails. Deeper
  sites stay sequential. In IR a `Map[K, V]` is a tuple `(List[K], List[V], List[Int])`, so a captured
  `Map[Str, Str]` stays level B and a `Map[Str, List[Str]]` does not.
- **Rejected: a measured walk weight per site** (the second site word holds the walk ticks of the last region, the
  gate takes the larger of that and the constant). Mac self-build 6.45 s against main 7.2 s: most of the
  compiler's sites run once or a few times per compile, so the first region of each site already pays the full walk.
- **Changed sites.** The compiler source keeps 55 level-B sites; the gate declines all of them during a self-build.
  Of 337 test and bench programs built for linux-arm64, 333 are byte-identical, every bench/perf program among them.
  The four that differ each lose one site: tests/parallel/level_b.zt (`nested`, items `List[List[Str]]`),
  tests/native/json_roundtrip.zt (`List[Json]`, recursive), tests/native/text_destinations.zt (`List[Tree]`,
  recursive), tests/net/shared.zt (a captured struct holding `Map[Str, List[Str]]`). level_b.zt gained a
  `list results` line (items `List[Str]`) that stays level B; compiler test "a unit whose result items nest one
  list of objects becomes level B, two nested lists stay sequential".
- **Numbers.** Mac self-build (main's compiler source): main 7.25-7.49 s, this rule 5.59-5.82 s, a compiler with no
  level B at all 5.53-5.64 s; the fixed point holds. Docker arm64, main's compiler source as input,
  best of 5 alternations: main's compiler 7.49 s at 4 CPUs and 5.82 s on one CPU (`taskset -c 0`), this rule 5.67 s
  and 5.88 s. `resources.zt hello --scenarios fanout` (the README self-build row, its own source): 6.22 and 6.24 s,
  against 7.5-7.9 s on 2026-11-27. The rest of the gap to 4.6-4.8 s is the input growth above.
- **Checks.** verify.sh (Docker): golden 767 native + 767 `--no-opt` + 350 wasm, fuzz 5 seeds x 200, 0 mismatched;
  `--mac`: 774 + 766 + 350; x86-64 golden 1155 pass, 0 fail; the 10 level-B mutants of 15.12 on macOS, 2 runs each:
  10 killed. After the merge (main 141be13): tests/parallel/stress.sh, all 19 programs, macOS 2 runs at 2, 4 and 8 CPUs,
  normal and all-SHARED builds, and linux-arm64 50 runs at 4 CPUs: 0 differences; level_b_rounds memory 2.7-2.8 MB
  on macOS, 0.8 MB on arm64, equal at 100 and 1,000 rounds. Golden with `ZONTAN_ALL_SHARED=1` on macOS: 766 pass,
  0 fail.
- **Open.**
  - The first region of a shallow site still pays its walk at the constant price; items with one long inner list
    (a `List[Str]` of 10,000 strings per item) pass the rule and are underpriced the same way.
  - The 55 shallow sites keep `asm.arena` on in the compiler, so it pays the runtime-wide SHARED tests (about 1-2%,
    the single-core cost of 15.4; lever there: a second drop routine per type).

## 16. Stage 4 as built

Branch d2s4. Sorts as §3.4 and §11 row 4 list them, general comparators at level A (level-B comparators wait for
stage 3). Written before the first edit as the design delta; the subsections after 16.1 are filled in as the stage
lands.

### 16.1 Design delta

- **Sites without IR.** A sort stays an `OBuiltin` (`sort`, `sort_by`). Codegen decides per call site and passes a
  mode in x5 to the runtime routine: 0 sequential, 1 general comparator, 2 total order. Eligible, in user code of a
  build with D2 on: `sort` of `List[Int]` and `List[Str]` and keyed `sort_by` (mode 2); `sort_by` whose comparator is
  a closure over a function that is pure (§2.1), level A and borrows its heap parameters, called without owned
  arguments (mode 1). `List[Float].sort()` lowers to `sort_by` over the compiler-made `float_total_less` and runs as
  mode 1, not 2: IR function names are not qualified, so a user function of the same name cannot be told apart, and
  the merge passes of mode 1 give the same result for a total order. Its key reads `float_bits`, now a level-A
  builtin. A program with an
  eligible sort gets the pool exactly as a program with an `OParallel` site does. Programs without a pool emit the
  sort routines and their call sites byte for byte as before.
- **Gate.** Static (§4): `n >= 4096` gated, `n >= 2` under `--parallel-always`, and `n >= SITE_MIN` of one shared
  site word pair, which the first `region_take` sets to never when P = 1. No probe: a comparator call costs at least
  an Int comparison, so the static bound of the known orders is also safe for general comparators.
- **Regions.** `region_run` gains a static flag (bit 1 of x4, beside the keyed bit): no probe, one unit per chunk.
  A sort runs one region per phase from a shared runtime driver (`rt.sort_regions`): the leaf phase over aligned
  blocks of `2^m` items, each block doing passes 1..m in the sequential merge order (a partial last block runs all m
  passes too, so every block ends in the same buffer), then one region per remaining pass. Units read their kind
  (leaf, pass, split), the buffers, the width and the split factor from `REGION_ARGS`. `m` is 1 under
  `--parallel-always`, else `floor(log2(n / (4 * participants)))` clamped to 1..14.
- **Split merges (total orders only).** A pass with fewer merges than `4 * participants` splits each merge into
  `S = ceil(4 * participants / merges)` output segments (at most `2 * width`). Output position `t` takes `i` items
  from run A (length `na`) and `t - i` from run B (length `nb`): `i` is the smallest in
  `[max(0, t - nb), min(t, na))` with `B[t - i - 1] < A[i]`, else `min(t, na)` (binary search; ties take A first, as
  the sequential merge does). Each segment merges sequentially from its two co-ranks, which gives exactly the
  output of the sequential merge for a strict weak order. General comparators never split: each merge runs whole in one unit.
- **Aborts and incomplete regions: rerun from the input** (deviation from §3.4). When a region returns before all
  its units finished (a comparator abort; the pool taken by another site or declined between two phases; workers
  that failed to start), the driver reports failure and the routine restores its input buffer (Int and closure
  orders copy the words again from the argument list; Str and keyed orders rebuild their key pairs or records from
  the untouched result list) and runs the unchanged sequential pass loop from width 1. The comparator is pure, so
  that loop is the one-thread execution: it aborts at the same comparison, inside the same routine and under the same
  return sites, with the same message and trace; if it does not abort, its result is the one-thread result. No
  (pass, merge) key is ranked: the abort costs one sequential sort, on a path that ends the program or task.
- **Counts.** Workers compare and move words only: owned comparator arguments make a site ineligible, and the item
  counts that `copy_list_for_sort` adds stay on the coordinator before the first region.
- **Code shape.** The merge loops of `emit_merge_sort` and `rt_emit_keyed_sort` become shared emitters used by both
  the sequential routine and a unit routine per order (`rt.sort_unit_int`, `_str`, `_by`, one per key set), so the
  units run the same comparisons and moves as the sequential passes.

### 16.2 As built

As 16.1, with these points found while building it:

- **Float sorts.** `float_bits` was not a level-A builtin, so the key of `float_total_less` made `List[Float].sort()`
  sequential (mode 0). It is level A now and Float sorts run as mode 1.
- **Take failing between phases.** The driver takes the pool once per phase. When another site or task holds it at
  the next phase (or the decline of §13.6 fires), the region reports failure and the routine restores its input and
  sorts sequentially from width 1. This repeats the passes already done in parallel: a cost on a contended path, not a
  wrong result. Keeping the pool across phases would remove it and is left for later.
- **Keyed sorts are weaker.** The record fill before the leaf phase and the write-back of the sorted records into the
  result list run on the coordinator. On the Mac at 1M items keyed `sort_by` goes from 29 to 19 ms at 4 CPUs (1.5x),
  against Int 12 -> 3 ms, general 49 -> 15 ms, Str 90 -> 37 ms.
- **Golden and fuzz.** tests/golden.sh and tools/fuzz.sh also build the `--parallel-always` mode for sources with
  `.sort(` or `.sort_by(`.

### 16.3 Tests

- tests/parallel/sorts.zt, sizes 0, 1, 2, 3, 7, 33, 4 095, 4 096, 4 097, 10 007, 65 536, 65 537 and 300 001: Int with
  and without duplicates, Str, Float with negative zero and NaN, keyed `sort_by` on one and two keys (ascending and
  descending), general comparators (digit order, nearness, struct field modulo), inconsistent comparators (a
  comparator that is not a strict weak order must give the sequential result too), and comparator aborts inside
  spawned tasks at several comparison counts, including a late low pair after an early high one. Expected output from
  main `--no-opt`; the gated and `--parallel-always` builds equal it at `ZONTAN_CPUS` 1, 2, 3, 4 and 8.
- compiler/zontan.zt test "Int and Str sorts and keyed comparators are total orders, Float and pure level-A
  comparators general, allocating ones sequential": the modes codegen picks per call site.
- The 22 golden programs that sort (tests/native, tests/ir, tests/parallel) pass optimized and `--parallel-always`.

### 16.4 Mutation adequacy

tools/region_mutants.zt gained 7 mutants of the sort runtime (`rt(...)`). macOS, 3 runs each: 7 killed, all by
tests/parallel/sorts.zt.

| Mutant | What it breaks |
|---|---|
| sort_split_for_general | general comparators split merges by co-rank |
| sort_restore_skipped | an incomplete region falls back without restoring the input |
| sort_region_result_ignored | the driver treats an incomplete region as done |
| sort_block_end_not_clamped | the partial last leaf block reads past the end |
| sort_corank_off_by_one | the co-rank search compares one item too far |
| sort_parity_ignored, keyed_sort_parity_ignored | the result is taken from the wrong buffer after an odd pass count |

The static-flag mutant (probe instead of no probe) was not added: it changes timing only, its outputs are equal.

### 16.5 Numbers (Docker arm64, 4 CPUs)

Idle VM, `zt-cpus-rounds` (`ZONTAN_CPUS` 1 against 4, 8 interleaved rounds of 5), compiler at dc49ba9 (rebased on
main 62175df). bench/perf/parallel/sorts.zt reads n and `int` or `general`, builds the list with `range(0, n).map`,
sorts and prints a checksum.

| Bar (§9) | Result | |
|---|---|---|
| sort_structs >= 1.8x | 1.97x (214 -> 109 ms, CPU 1.09x) | met |
| 1M `sort_by`, general comparator >= 2.2x | 2.36x (55.7 -> 23.6 ms, CPU 1.20x) | met |
| 1M Int `sort` >= 2.5x | sort alone 2.5x (14.1 -> 5.6 ms); whole program 1.69x (19.8 -> 11.7 ms, CPU 1.47x) | met at the bar |
| single core: geomean <= 1.01x, none > 1.02x, peak <= 1.01x | geomean 1.000, max 1.016 (ledger), peaks equal on all 16 rows | met |

**Int sort.** The rest of the program (list build and checksum, measured as the same program without the sort, 6
rounds) takes 5.2 ms at 1 CPU and 5.7 ms at 4, so it is a quarter of the one-core time and does not shrink. The sort
itself goes from 14.1 to 5.6 ms (medians; 2.64x on minimums). On the Mac host the same sort goes from 12 to 3 ms. The
Docker gap is probably the wake-up of each phase (one region for the leaf phase and one per remaining pass), which
costs more in the VM; not profiled. Keeping the pool across phases (16.2) is the lever if the margin matters later.

**Single core.** zt_ab_batch, main 62175df against d2s4, `ZONTAN_CPUS=1`, best of 15, all 16 benches: geomean
1.000, ledger 1.016 highest. sort_structs read 1.035 in one batch while another session's verify ran in the VM;
two rechecks of 31 runs on the idle VM gave 1.010 and 0.983. sorts.zt `int` 0.957 / 0.998, `general` 0.995 / 0.990.

### 16.6 Verification

On the tree rebased on main 62175df (compiler at dc49ba9; later commits change the note only):

- verify.sh (Docker): golden 723 native + 723 `--no-opt` + 338 wasm, fuzz 5 seeds x 200 cases, 0 mismatched: ok.
- verify.sh `--mac`: golden 728 native + 722 `--no-opt` + 338 wasm: ok.
- x86-64 golden (`zt-x64-golden`, includes tests/net and the `always` mode, now also for sorts): 1075 pass, 0 fail.
- tests/parallel/stress.sh, all 14 programs (sorts.zt new), gated and `--parallel-always` against `--no-opt`: macOS
  200 runs (`ZONTAN_CPUS=6`), linux-arm64 50 runs, x86-64 20 runs (amd64 container under emulation): 0 differences.
- Self-build pinned to one core (`ZONTAN_CPUS=1`, same source, 6 interleaved runs each): main 6.25 s, d2s4 6.33 s
  (1.013x on minimums, medians 6.60 and 6.50 s): met. The sort eligibility check runs twice per build.
- After a second rebase on main 8d18f84 (compiler/web_page.zt only): verify.sh `--quick` (Docker) golden 723 native,
  fuzz 1 seed x 100, 0 mismatched: ok; `--mac --quick` golden 728 native: ok.
- Seeds not refreshed: compiler/ uses nothing the seeds at 55d620a cannot build (both bootstraps passed).

## 17. Fixes found after stage 4 (CI flake on x86-64)

**Symptom.** The `ci` job `linux-x86-64` (`verify.sh --host`, 2-CPU `ubuntu-24.04` runner) went red in the golden for
tests/parallel/filters and sum_overflow, not every run. The cloud the runner lands on decides it (header lines
`Cloud:` / `Region:` of `gh run view --log`, all 26 finished `ci` runs on main up to 6feb1bf):

| Runner cloud | Runs | Runs with a parallel failure |
|---|---|---|
| AWS | 7 | 5 (45795128092, 45930139217, 46146917111, 46252395239, 46264292762) |
| Azure | 19 | 0 |

No local machine showed it: 40 rounds of the parallel and web golden on 2-CPU Docker arm64 (`--cpuset-cpus 0,1`),
1,512 stress loops, and every diagnostic run on CI (all on Azure) were clean. Inferred, not measured: a cancel signal
to a thread on another CPU arrives by IPI; where that IPI traps to a hypervisor (Docker on macOS, Hyper-V) the target
stops before the sender is back in user code, so the signal is always early; on AWS Nitro it is cheap and the
coordinator runs on for a few hundred ns, long enough to reach the window below.

**The hole: `clear_cancel_request` cleared `TASK_PENDING` before it cleared `TASK_STOP`.** A worker that aborts a
unit below the coordinator's current unit stores `CANCEL_REQUEST` (2) into the coordinator's `TASK_STOP` and signals
it. When that signal landed between the coordinator's `TASK_PENDING = 0` and its swap of `TASK_STOP` 2 -> 0, the
handler saw `TASK_STOP = 2` and `TASK_CRITICAL = 1` and set `TASK_PENDING = 1`; the swap then cleared the cancel, and
`critical_leave` found the stale pending flag and ended the whole task as stopped. Signature: exit 0, empty stderr,
an outcome reads `err task was stopped` in place of the abort message and its trace. Now the swap comes first; on
success `TASK_PENDING` is cleared and `TASK_STOP` read again with `ldar`, so a real stop that arrives between the swap
and the clear still sets it. A signal before the swap sets the flag that the clear then removes; after the swap the
handler sees 0 and ignores it.

Check: a scratch build sends the coordinator its own stop signal at a chosen point (`pthread_kill` on macOS,
`tgkill` on Linux). At the old window, macOS arm64: filters 2 outcomes `task was stopped` (3 with
`--parallel-always`); Linux arm64 Docker: the same for filters, and sum_overflow `--parallel-always` changes only the
digest of `map abort beats a sum overflow before it 2000`. With the fix and the signal before the swap, between the
swap and the clear, and after the clear: filters and sum_overflow equal expected/ in normal and `--parallel-always`
builds, macOS arm64 and Linux arm64 (3 rounds). Not yet confirmed on the runner: only green runs on AWS can show it.

**Restore order in `rt.region_unit`.** `restore` popped the saved `TASK_CRITICAL` before storing it back, while
`TASK_CRITICAL` was still 0 and `unit_stack` still set. A cancel signal there redirected to `abandon_unit`, which
resets SP to `unit_stack` and reads the same slot again; on Linux arm64 (no red zone) the kernel's signal frame had
just overwritten it, so `TASK_CRITICAL` became a stack address and the thread could never be stopped again. Now
`restore` reads the slot without popping, stores `TASK_CRITICAL`, clears `unit_stack`, then pops. Check: a scratch
Linux arm64 build sets `TASK_STOP = 2` and signals itself between the load and the store (once per unit, after the
workers started) and traps when the restored word is not 0 or 1: filters, sum_overflow and threads trapped before,
ran clean after (3 rounds each).

**Open, by reading only.** `cancel_coordinator` reads the coordinator's `current_unit` after lowering `LOWEST`, and
`emit_claim` stores `current_unit` after reading `LOWEST`, with no re-check on either side: a coordinator unit
claimed in that interleaving runs uncancelled above the aborted one. Harmless when the unit ends; a hang when it
never ends. A fix is a second `LOWEST` load in `emit_claim` after the `current_unit` store (`stlr`/`ldar` on both
sides); it touches the claim hot path and is not built.

Verification of both fixes (on 6feb1bf): verify.sh (Docker) golden 833 native + 833 `--no-opt` + 379 wasm, fuzz
5 seeds x 200, 0 mismatched: ok; verify.sh `--mac` golden 842 native + 833 `--no-opt` + 379 wasm: ok; x86-64 golden
(`zt-x64-golden`, with the `always` mode): 1242 pass, 0 fail.

## Sources read and not opened

Read: this repository (SPEC, direction §6.4, d1-threads, prelude.md, its compiler and runtime code) and measurements
made here (§8, §13-§17). No specification, paper or manual is named as read; the cycle counters (`cntvct_el0`, `rdtsc`,
§4) and the Linux and macOS thread and futex calls (§5) are used with no record of the document read. Named as prior art
with no record of what was read of each: work-stealing deques of Rayon and TBB (§12, rejected), and Go 1.25's use of the
cgroup v2 `cpu.max` quota to size its processor count (§5.2, "as Go 1.25 does"; the note does not say whether this came
from documentation, release notes or code). C, Rust and Go programs are measured as baselines (§9, §13.4, §14.5) and Go
goroutines are planned as a reported comparison (§9, stage 5); neither is a reading of their sources. No record of what
was not opened. Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note
kept no reading list.
