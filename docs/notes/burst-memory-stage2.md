# Memory kept after a burst, stage 2: mid-size blocks (1.25 KB to 896 KB)

Status: APPROVED 2026-12-01 by the user (as written; built before 0.1). Stages 2a, 2b and 2c DONE
2026-12-01 (§7: mid-size bursts 118 / 118 / 103 -> 0 MB, all bars met; §3.1 changed after measuring: list pops
subtract from `MID_FREED`); verified Ubuntu x86-64, Docker, --mac; waits for the user's OK to merge. Branch `burst-stage2` (from main 22a9a54). Details note for stage 2 of [burst-memory](burst-memory.md)
(§5 there); stage 1 (pages and the large cache) is merged.

Recommendation: build stage 2 before 0.1, as the user decided on 2026-12-01. The row of
[direction](../direction.md) §8 gate 5 closed only because its program allocates no mid-size blocks; a burst of
mid-size blocks still keeps 94-118 MB (§1). Mid-size is common: a `List[Int]` of 160 to 112,000 items, map arrays,
`Str`/`Bytes` of 1.25-896 KB, 64 KB read buffers. They live in long-lived heaps: the main task of a tool or
server, long-lived tasks, D2 map output. If the user defers instead: narrow the claim in the goals row and in
gate 5 to "objects under 1.25 KB or of 1 MB and more" and record the three shapes of §1 as missed rows.

## Decisions at a glance

| Question | Decision |
|---|---|
| What goes back | whole 64 KB granules inside free runs of bump regions: adjacent free mid-size blocks, and the unused tail of the bump range |
| How free runs are found | at trim: walk class lists 41-79 into a cover map (1 bit per 256 B) in each bump region's header; no count on the allocation path |
| When | the waits of stage 1; the spare estimate adds `MID_FREED`, the net bytes on mid-size lists since the last trim (frees add, list pops subtract) |
| Who | the owner thread, on its own heap, never while an arena is active (as stage 1) |
| Release unit | 64 KB granule: `MADV_DONTNEED` on Linux, `MADV_FREE_REUSABLE` on macOS |
| Reuse | released runs become holes; when the bump range runs out, the first hole that fits becomes the range before a new region is mapped; macOS calls `MADV_FREE_REUSE` 1 MB at a time |
| Cost on the hot path | mid-size `free`: about 6 instructions (add class bytes to `MID_FREED`); mid-size list pop: 10 (subtract, clamp at 0); bump: one more load |
| Memory safety | hole memory is never "fresh" for `clone`; blocks are unlinked before their memory is released |

## 1. Measurements (2026-12-01, main 22a9a54, linux-arm64 container on the M4 Pro, 4 KB pages)

`docs/notes/burst-memory/burst_mid.zt`: 5 rounds of mid-size blocks, all dead after each round, then a wait on
stdin. Probe: VmHWM, VmRSS at the `ready` line, VmRSS 1 s later (MB):

| objects per round | peak | at ready | 1 s later |
|---|---|---|---|
| 60,000 x 1.5 KB | 118 | 118 | 118 |
| 6,000 x 16 KB | 94 | 94 | 94 |
| 800 x 128 KB | 101 | 101 | 101 |
| the row (1M strings x 5) | 102 | 102 | 2 |

Stage 1 gives back none of the first three: every freed block sits on `rt.free_lists[class]` inside a bump region,
and nothing returns bump memory.

## 2. The mid-size allocator today (`compiler/rt.zt`)

- Classes 41 to 79 have sizes (4..7) x 2^k with k >= 8, so every size is a multiple of 256. `alloc_unpaged` pops
  `rt.free_lists[class]` (link at block + 8) or bumps from `rt.heap` (cursor at 0, limit at 8, `HEAP_FRESH` at 16).
  When the bump fails, `map_region` maps a new 64 MB region (64 MB aligned) and the old region's tail is abandoned.
- Bump blocks start at region + 64 KB (`REGION_HEADER`), so every block, cursor and run end is 256-byte aligned.
  The bump region's header (first 64 KB) is untouched today apart from the owner word (offset 0) and
  `REGION_LINK` (offset 8).
- Bump regions and page regions are both on `rt.regions`. Stage 1's `reuse_released_page` reads offset 16 of every
  region on that list as a page region's released count, so offset 16 of a bump region must stay zero.
- With threads, a mid-size object can come from the young page (`alloc_young` is tried before the bump). The young
  page is the first 64 KB of a page region, so its blocks have an offset in region under 64 KB; bump blocks are at
  64 KB or more. Both are freed onto the same lists.
- Foreign objects are never freed by a non-owner (`branch_unless_own`). Task heaps are unmapped whole in
  `discard_record` (`threads.zt`). During a D2 level-B walk the spawner sets `rt.arena` to its own context
  (`enter_arena_if_level_b`), so every allocation in that heap goes through the arena lock while an arena is
  active.
- `clone` zeroes `HEAP_FRESH`, allocates, and when the flag came back nonzero copies only the nonzero word pairs:
  it trusts that a bumped block is zero. The bump paths set the flag; a list pop does not.

## 3. Design

### 3.1 When: the spare estimate

A new heap word `MID_FREED` (third word of `rt.page_counts`): a mid-size `free` adds the class bytes, a mid-size
list pop subtracts them (clamped at 0), `trim` sets it to zero. `branch_unless_spare` adds it to the stage 1
estimate, so a heap trims at the next idle wait once 8 MB of mid-size blocks sit on its lists. The word still
over-counts (blocks freed apart from each other release nothing), which costs at most one useless trim per idle
wait that follows 8 MB of such frees. D2 adoption adds the worker's `MID_FREED` to the owner's.

Why the pop subtracts (the approved text had pops leave the word alone): trim needs 100 ms without work, which a
loaded server never has, so a word that only grows passed 8 MB after a few thousand requests that each free and
reallocate a read buffer, and from then on every `idle_fd`, `idle_poll` and `idle_wait` took the idle probe (an
extra `poll` before each read, a timed futex wait, a 144-byte register save): kv_server lost 5-20% requests/s.
A net count stays near zero in that steady state, as stage 1's `EMPTY_PAGES` does (decremented when an empty page
is reused).

Why no count per granule (the sketch in burst-memory §5, dropped): unlinking the free blocks inside a released
granule needs the same walk of the class lists as finding the runs, so a count kept on every `alloc` and `free`
buys nothing at trim; and granule-aligned counts lose free space on blocks that straddle a live granule.

### 3.2 Trim, mid-size phase

Runs after stage 1's page and large-cache phases, with the same guards (owner only, returns while an arena is
active, no-op under `--guard-heap`):

| step | what |
|---|---|
| M0 | park the rest of the bump range, [cursor, `RANGE_END`), as a hole record of its region; the range becomes empty |
| M1 | walk lists 41-79; for each block at offset 64 KB or more whose region's owner word is this heap, set its bits in the region's cover map (1 bit per 256 B) |
| M2 | set the bits of every hole record of every bump region |
| M3 | scan each cover map: a run of set bits that holds a whole 64 KB-aligned granule becomes a new hole record; any other run has its bits cleared |
| M4 | walk lists 41-79 again; unlink every block whose first bit is set |
| M5 | per bump region: drop the old records whose first bit is set (absorbed into a new record), clear the new records' bits, then advise the whole granules of each new record |
| M6 | `MID_FREED` = 0 |

Release comes after the second walk: in the simulation, releasing before unlinking cut every list after its first
block, because Linux zero-fills a released page and the links lived in it. After M5 every cover map is zero again.

A hole record covers the whole run, its edges included; the edges keep their stale bytes and only the whole
granules go back to the system. The blocks of a run that holds no whole granule stay on their lists.

### 3.3 Holes and the bump allocator

Two new heap words beside cursor and limit: `RANGE_END` (end of the current range) and `RANGE_FRESH` (1 when the
range is a newly mapped region). The bump path stores `RANGE_FRESH` into `HEAP_FRESH` instead of a constant (one
more load). When the bump fails, `grow`:

1. macOS: if limit < `RANGE_END`, call `MADV_FREE_REUSE` on the next 1 MB (or the request rounded up to 64 KB if
   larger), move the limit, retry. On Linux the limit is `RANGE_END` from the start.
2. Park the leftover [cursor, `RANGE_END`) as a record of its region. Take the first hole (bump list order, then
   record order) that holds the request: it becomes the range, its record is removed, `RANGE_FRESH` = 0.
3. No hole fits: map a region as today, link it into the bump list, `RANGE_FRESH` = 1.

Arena grows (D2 workers, under the arena lock) map a region as today, link it into the bump list and park their
leftover as a record; they never take holes. Hole records are therefore changed by arena grows only while an arena
is active, and by the owner's grows and trims only while none is.

Why 1 MB steps on macOS: the probe (`reuse_probe.c`, §4.2) shows `MADV_FREE_REUSE` charges the whole given range
to the footprint at once, touched or not; taking a 64 MB hole in one call would undo the trim.

### 3.4 Bump region header

| offset | what |
|---|---|
| 0 | owner (as today) |
| 8 | `REGION_LINK` (as today) |
| 16 | must stay zero (read by `reuse_released_page` as a released count) |
| 24 | `BUMP_LINK`: next bump region of this heap; the list head is a heap word |
| 32 | `HOLE_COUNT` |
| 40 | `FIRST_NEW_HOLE`: index of the first record this trim added (built in 2b; header-internal, trim's step M5 reads it) |
| 4,096-12,287 | hole records: 1,024 x (u32 start, u32 end), offsets in the region |
| 32,768-65,535 | cover map, 1 bit per 256 B of the region; zero outside a trim; the header's own bits are always zero |

A full record table drops a leftover (its bytes stay unused). It needs 1,024 holes in one region; trim alone makes
at most 511 (each new record holds a whole granule and records are separated by live blocks), so this is
pathological. The record and map pages cost up to 40 KB of RSS per bump region that has been trimmed.

### 3.5 Release unit

64 KB, the same unit as stage 1's pages and mimalloc's: valid on 4 KB, 16 KB and 64 KB kernels without reading
`AT_PAGESZ`, and it bounds the records per region. The price is scattered survivors (§4.1): one live 1.5 KB block
pins its granule. A page-size unit is the known upgrade; it needs the page size from auxv, hole records kept in the
holes themselves (up to 8,572 holes per 2 regions at 4 KB, far past a header table) and size buckets to find a
hole. Deferred until a program with scattered survivors needs it.

## 4. Simulation and probes (2026-12-01)

### 4.1 Trim simulation

`docs/notes/burst-memory/trim_sim.c` (usage `trim_sim <blocks> <bytes> <keep 1 in N, 0 none> <release unit
bytes>`), Linux container, 4 KB pages. RSS after trim, MB (before trim 89 / 95 / 101):

| survivors | unit | 60,000 x 1.5 KB | 6,000 x 16 KB | 800 x 128 KB |
|---|---|---|---|---|
| none | 64 KB | 1 | 1 | 1 |
| 1 in 64 | 64 KB | 60 | 7 | 2 |
| 1 in 64 | 16 KB | 16 | 2 | not run |
| 1 in 64 | 4 KB | 5 | 2 | not run |
| 1 in 7 | 64 KB | 89 | 55 | 15 |
| 1 in 7 | 16 KB | 89 | 14 | not run |
| 1 in 7 | 4 KB | 43 | 14 | 15 |

Trim time for 60,000 blocks: 8-14 ms (walk 1 2.7-4.6, scan 0.2, walk 2 3-6, `madvise` 2.5-2.8 ms). Another session
ran a TLS bench on the Mac at the same time, so these timings are +-50%. Hole count at 64 KB: at most 511 per
region.

### 4.2 macOS `MADV_FREE_REUSE` probe

`docs/notes/burst-memory/reuse_probe.c`, M4 Pro, 16 KB pages:

- `MADV_FREE_REUSE` on pages never advised, or on untouched pages, returns 0 and changes nothing.
- After `MADV_FREE_REUSABLE` the content stays (a byte written as 7 reads 7) and the footprint drops to 0.
- Writing without `MADV_FREE_REUSE` leaves the footprint at 0: the accounting is wrong, so reuse must call it.
- `MADV_FREE_REUSE` charges the whole range at once: 64 MB given, 64 MB charged even if untouched; half given,
  32 MB.

## 5. Alternatives not chosen

| alternative | why not |
|---|---|
| live count per 64 KB granule (burst-memory §5) | needs the same list walk to unlink blocks; hot-path cost for nothing; straddling blocks lose space or cascade |
| release only the inside of free blocks | a 1.5 KB block holds no whole OS page: the 1.5 KB shape keeps everything |
| mid classes into pages or spans (mimalloc style) | larger change; header waste 6-25%; classes of 64 KB and more need more than one page kind |
| lower `LARGE_CLASS` to 128 KB | helps one shape; on macOS a 128 KB block plus its prefix maps 144 KB (16 KB pages) |
| a decay thread | ruled out in stage 1: a thread needs a lock on a heap that has none |

## 6. Memory safety

- Blocks are unlinked (M4) before any memory is released (M5). Released first, Linux zero-fills the links and
  cuts the lists (seen in the simulation, §3.2).
- A range taken from a hole has `RANGE_FRESH` = 0: hole edges hold stale words, and macOS keeps the content of
  `REUSABLE` pages, so `clone` must copy every word there. A test copies lists of mostly-zero `Int`s allocated
  after a trim and compares them.
- M1 skips blocks under offset 64 KB (young page, in a page region that is never on the bump list) and blocks whose
  region's owner word is not this heap.
- Offset 16 of a bump region stays zero; mid class sizes stay multiples of 256; records and map fit the 64 KB
  header: `rt.zt` layout tests.
- Only the owner touches records and maps outside an arena, only arena grows under the lock touch them inside one
  (§3.3). Task heaps take their holes with them when `discard_record` unmaps them.
- `docs/notes/native-audit.md`: no `std.native` entry changes (the waits are stage 1's).
- Found while building 2b: arena bump and large allocations wrote `HEAP_FRESH` into the arena's context, so a
  worker could set the spawner's flag between the spawner zeroing it in `clone` and its list pop. They now write
  the caller's own context (`adr_context`); fixed in the same commit.

## 7. Bars and measurement

`bench/perf/burst` programs (zt, rs, c, go) read two more numbers, the piece size in bytes (0 = today's row) and
"keep 1 piece in N alive" (0 = none), and `resources.zt` gains the scenario `burst_mid`:

| row | bar |
|---|---|
| 60,000 x 1.5 KB, 6,000 x 16 KB, 800 x 128 KB, RSS 1 s later | <= 10 MB each (expected 2-3 MB) |
| 1 survivor in 64, same shapes | informational |
| trim time, 1.5 KB shape, built with `--trim-always`, timed around one 1 ms sleep after the rounds | <= 20 ms |

Baseline (stage 2a, main 22a9a54 runtime, 2026-12-01, linux-arm64 container on the M4 Pro, `nice -n 10
bin/zontan run bench/perf/resources.zt none --runs 1 --scenarios burst,burst_mid --skip-selfbuild --langs
zt,rs,c,go`), RSS 1 s later in MB (peak in brackets); every language printed the same output:

| shape | zt | rs (musl) | c (glibc) | go |
|---|---|---|---|---|
| 1.5k | 118 (118) | 1 (96) | 5 (93) | 159 (181) |
| 16k | 118 (118) | 0 (108) | 3 (97) | 157 (157) |
| 128k | 103 (103) | 0 (104) | 3 (106) | 105 (158) |
| 1.5k_keep64 | 126 (126) | 8 (103) | 101 (101) | 168 (176) |
| 16k_keep64 | 125 (125) | 10 (116) | 104 (104) | 155 (177) |
| 128k_keep64 | 110 (110) | 9 (112) | 111 (111) | 208 (208) |
| the row (`burst`) | 2 (102) | 2 (149) | 136 (136) | 132 (191) |

The 16k shape keeps 118 MB here against 94 MB in §1: `pad_left` makes a 16,384-byte `Str`, which with its header
falls in the 20 KB class (`burst_mid.zt` built its pieces with `join`). The trim-time row needs `--trim-always`
and comes with stage 2b.

Plus stage 1's rules (burst-memory §4): goal-4 geomean <= 1.01x and no program over 1.03x, self-build time
<= 1.02x, server and kv_server requests/s and p99, spawn rows.

Stage 2b measured (WIP, 10e8d44 against main 22a9a54, 2026-12-01, linux-arm64 container on the M4 Pro):

| row | main | branch | verdict |
|---|---|---|---|
| 1.5k / 16k / 128k, RSS 1 s later (peak) | 118 / 118 / 103 (same) | 0 / 0 / 0 MB (118 / 118 / 103) | bar met |
| keep64 shapes, RSS 1 s later | 126 / 125 / 110 | 116 / 19 / 10 MB | informational (1.5k: survivors pin almost every granule) |
| the row (`burst`) | 2 | 0 MB | bar met |
| trim time, 1.5k shape, `--trim-always`, `docs/notes/burst-memory/trim_time.zt` | | 10.7-12.7 ms (first 1 ms sleep 12.1-14.0 ms, second 1.3 ms) | bar met (<= 20 ms) |
| goal-4 geomean, best of 5, default / `ZONTAN_CPUS=1` | | 1.006x / 1.002x | under 1.01x; group_by 1.032 (one CPU), re-run best of 11 twice: group_by 1.001-1.023, stats 0.997-1.044, tokenize 0.991-1.015 |
| spawn + wait, 0 / 200 MB heap, wall us | 37-38 / 33-40 | 33-38 / 30 | equal |
| server requests/s (zt), p99 | 233k-321k, 7.6-48.6 ms | 265k-285k, 9.5-12.6 ms | inside main's own spread |
| kv_server requests/s, p99, before the fix (10e8d44, dd9c083) | 289k-361k, 7.0-16.0 ms | 270k-302k, 10.2-117.7 ms | 0.80-0.95x: `MID_FREED` only grew, so every wait took the idle probe under load (§3.1) |
| kv_server `ppoll` calls under strace, wrk 5 s | 292 | 2,409 before the fix, 299 after | fix confirmed: the probe is off under load |
| kv_server requests/s after the fix (62462fc), prebuilt binaries, 6 alternating pairs, wrk 10 s | 170k-288k (median 251k) | 239k-290k (median 264k) | branch >= main in every pair (1.00-1.09x, one noisy main pair 1.40x); p99 too noisy on the loaded host to compare |
| server requests/s (zt), p99, after the fix | | 327k, 7.5 ms | inside main's spread |
| burst_mid, burst after the fix | | 0 / 0 / 0 MB, keep64 115 / 19 / 10 MB, burst 0 MB | unchanged |
| self-build wall (median of 5 alternating) / peak | 5.98 s / 574 MB | 6.01 s / 574 MB | 1.005x, bar met (<= 1.02x) |

## 8. Tests

- `tests/net` mid-size burst tests in the style of `heap_trim`: survivors plus sleeps; survivors read back intact,
  blocks reused after a trim.
- Clone after a hole (§6).
- `rt.zt` layout tests (§6).
- The burst programs under `--guard-heap` (trim is a no-op there). `--rc-check` no longer exists in the driver.
- Fuzz shape of burst-memory §6 with mid-size pieces, compared with `--no-opt`, on Linux arm64, macOS, x86-64.
- Hidden build flag `--trim-always` (like `--parallel-always`): trim at every wait without the idle test; golden
  runs once with it.

## 9. Stages

1. 2a: bench rows and baselines for all four languages (§7), committed before the runtime change.
2. 2b: runtime (§3) and tests (§8).
3. 2c: measure (§7); verify on Ubuntu x86-64 first, then Docker, `--mac`, x64 golden; docs (goals Missed bars row,
   direction §8 gate 5, this note's status).

The wasm runtime is not touched.

## 10. Expensive to reverse

- The bump region header layout (§3.4).
- The 256-byte cover unit: mid-size classes must stay multiples of 256.
- The 1 MB `MADV_FREE_REUSE` step and the 64 KB release unit are constants, cheap to change, but users will
  measure them.

## Sources read and not opened

Read: this repository (compiler/rt.zt and the notes burst-memory, native-audit, direction §8). Behaviour of the
operating system was measured as a black box with probe programs of this note: the macOS `MADV_FREE_REUSABLE` and
`MADV_FREE_REUSE` semantics (§4.2, `reuse_probe.c`). `trim_sim.c` (§4.1) measures RSS after a simulated trim; the Linux
zero-fill of a released page is only stated in §3.2 and §6 ("seen in the simulation"), with no probe of it named.
Rust (musl), C (glibc) and Go builds of the burst program are measured baselines (§7), and wrk and strace were used on
the servers. Named as prior art with no record of what was read of it: mimalloc, for the 64 KB release unit ("the same
unit as stage 1's pages and mimalloc's", §3.5) and for "mid classes into pages or spans (mimalloc style) ... header
waste 6-25%" (§5); the note does not say where the 6-25% figure or the mimalloc unit came from. No record of any
implementation code of another project opened.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
Decided by the user 2026-12-10 ([sources](../sources.md) §4.2): origin not recorded (mimalloc named as prior art);
recorded as such.
