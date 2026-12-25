# Memory kept after a burst: giving freed memory back to the system

Status: stage 1 MERGED into main 22a9a54 (2026-12-01; measured §4, verified Ubuntu x86-64, Docker, --mac, x64
golden). APPROVED 2026-12-01 by the user (stage 1 as written; stage 2 built before 0.1, its details note approved
separately after the stage 1 numbers). Stage 2 details: [burst-memory-stage2](burst-memory-stage2.md), APPROVED
2026-12-01; stage 2 built, measured and verified on branch `burst-stage2` (mid-size bursts 118 MB -> 0 MB).
Stage 1 (§3) closes the row of [direction](../direction.md) §8 gate 5; stage 2 (§5) is the same problem for
objects of 1.25 KB to 1 MB, which the row's program does not allocate.

Why: the user decided on 2026-12-01 that memory kept after a burst is fixed before 0.1, not accepted. The bar is
<= 10 MB kept 1 s after the burst ([goals](../goals.md), goal 4 table). Zontan keeps 102 MB; Rust (musl) keeps 2 MB,
C (glibc) 136 MB, Go 137-163 MB. A program that handles a burst and then waits (a server between spikes, a tool
waiting for its next input) holds its peak for the rest of its life.

## Decisions at a glance

| Question | Decision |
|---|---|
| What goes back | empty 64 KB pages of the small classes (16 B to 1 KB) and the large-block cache (blocks of 1 MB and more); stage 2 adds the bump regions of 1.25 KB to 1 MB |
| How a page is known empty | a live-object count in each page header, kept by `alloc` and `free` |
| When | at a wait: before a blocking read, `accept`, `poll`, sleep or task join, if the heap holds more than 8 MB it could give back and nothing arrives within 100 ms |
| Who | the thread that owns the heap, on its own heap only: no lock, no thread, no signal |
| How, Linux | `madvise(MADV_DONTNEED)`: RSS drops at once, the page reads as zeros when touched again |
| How, macOS | `madvise(MADV_FREE_REUSABLE)`, and `MADV_FREE_REUSE` when a page is used again (what libmalloc and Go do) |
| Reuse | a released page goes back through `carve_page`, lowest address first, before any new region is mapped |
| Cost on the hot path | `alloc` from a page: load, add, store of the count; `free` to a page: load, subtract, store, one branch not taken |

## 1. Measurements (2026-12-01, main 31af61a, linux-arm64 container on the M4 Pro, 4 KB pages)

`bin/zontan run bench/perf/resources.zt none --runs 1 --scenarios burst --skip-selfbuild --langs zt,rs,c,go`:

| language | peak (VmHWM) | RSS after rounds | RSS 1 s later |
|---|---|---|---|
| zt | 102 | 102 | 102 |
| rs | 149 | 2 | 2 |
| c | 136 | 136 | 136 |
| go | 186 | 163 | 163 |

Unchanged from 2026-11-27 (1350ca2). Where the 102 MB sits, from `/proc/<pid>/smaps` at the `ready` line
(probe in `~/.cache/zontan-native/burstprobe`, burst program of `bench/perf/burst` built with today's compiler):

| rounds | RSS | small-object page region | large blocks (8 MB each, in the cache) | bump region (1.25 KB to 1 MB) |
|---|---|---|---|---|
| 1 | 88 MB | 61 MB | 3 x 7 MB | 2 MB |
| 2 | 105 MB | 61 + 18 MB | 3 x 7 MB | 2 MB |
| 5 | 105 MB | 77 MB | 3 x 7 MB | 2 MB |

Every object of a round is dead when `round_checksum` returns, so all of the 77 MB is free slots in pages and all
of the 21 MB is the large cache (`LARGE_CACHE_BYTES`, 64 MB) holding the names list and the map arrays. Nothing is
ever returned: `rt.zt` has no `madvise`, and only blocks of 1 MB and more are ever unmapped.

Bursts of mid-size objects (`burst_mid.zt` in the same probe directory, 5 rounds, then idle):

| objects per round | peak | kept |
|---|---|---|
| 60,000 x 1.5 KB | 118 MB | 118 MB |
| 6,000 x 16 KB | 94 MB | 94 MB |
| 800 x 128 KB | 101 MB | 101 MB |

macOS (M4 Pro, 16 KB pages, a C probe that touches 64 MB and then advises it):

| advice | resident | footprint (Activity Monitor, jetsam) |
|---|---|---|
| `MADV_DONTNEED` | 65 MB | 65 MB |
| `MADV_FREE` | 65 MB | 65 MB |
| `MADV_FREE_REUSABLE` | 65 MB | 1 MB |
| `mmap(MAP_FIXED)` over it | 1 MB | 1 MB |

## 2. The allocator today (`compiler/rt.zt`)

- Classes 16 to 40 (16 B to 1 KB) live in 64 KB pages carved from 64 MB page regions (`carve_page`). A page header
  (64 bytes) holds `PAGE_FREE` (in-page free list), `PAGE_BUMP`, `PAGE_LAST`, `PAGE_NEXT`. Each class has a
  current page and a singly linked list of pages with free slots (`avail_pages`). `free` finds the page by masking
  the address and pushes the slot on the page's list; a page that gets its first free slot joins `avail_pages`.
  No count of live objects exists, so nothing knows that a page is empty.
- Classes 41 to 79 (1.25 KB to 896 KB) are bumped from 64 MB bump regions and freed to one list per class; no
  coalescing.
- Classes 80 and up (1 MB and more) get their own `mmap`; a class freed once and mapped again becomes recycled, and
  its freed blocks are cached (up to 64 MB) instead of unmapped.
- With threads (D1) each task has its own heap, touched only by its own thread; the first region of a task heap
  starts with a young page in the region header. D2 workers allocate into the spawner's heap through an arena
  under a lock.

## 3. Stage 1: pages and the large cache

### 3.1 Live count

`PAGE_LIVE` (header offset 24, unused today: a page sits at offset 64 KB or more of its region, the young page
never uses the count). `alloc_from_page` adds one on both paths (pop and bump); `free` of a paged object subtracts
one. When the count reaches zero and the page is not the class's current page, the heap's `empty_pages` word goes
up by one; a page taken from `avail_pages` with a zero count (refill) takes one off. The word is an estimate that
`trim` resets: arena adoption can move a worker's empty current page into `avail_pages` without counting it, which
only delays a trim.

Why a count and not a walk at trim time: a walk of the in-page free lists costs one cache miss per free slot (1M
slots after this burst, more after a larger one), at the moment a server is about to wait; the count makes `trim`
O(pages). mimalloc keeps the same count (`page->used`).

### 3.2 When: idle waits

A heap gives memory back only when its owner is about to wait and nothing arrives for 100 ms (`IDLE_MILLIS`), and
only when its estimate `empty_pages * 64 KB + cached large bytes` is over 8 MB (`SPARE_LIMIT`):

| wait | site | idle test |
|---|---|---|
| `sys_read` | codegen native lowering | `poll` of the fd for input, 100 ms |
| `sys_accept` | codegen native lowering | `poll` of the listener, 100 ms |
| `sys_poll` (sleep, `wait_signal`, child events) | codegen native lowering | the same `poll` with at most 100 ms; a result that is not a timeout is returned as the call's result, a timeout trims and the call goes on with the time left |
| task join, `Shared` waits | `threads.zt` futex (Linux), semaphore (macOS) | the same wait with a 100 ms limit |

Why not at `free`: a program that churns (frees a round, builds the next) would release and fault back every
round; the 100 ms test separates a pause from churn. Why not a timer or a thread: an idle program runs no code, a
thread would need a lock on a heap that today has none, and a signal cannot touch the heap in the middle of an
`alloc`. The only programs that keep memory are those that never wait after a burst (they still hold the same
memory as today) and `sys_wait4` (a child process), left out until a program needs it.

Built (2026-12-01): a `poll` that reports `EINTR` is returned as the result of the read, accept or poll it
stands for, so the retry and stop paths see the same result as before; any other `poll` result runs the real call.
A read or accept on a socket with a receive timeout waits up to 100 ms longer once, when the idle `poll` runs
out and trims (the next wait finds the spare under 8 MB). A join or `Shared` wait whose timed wait is woken
returns to its loop, which checks again before waiting.

A task parked in `wait_until` is the one waiter whose heap another thread writes: the task whose `change` lets it go
copies the reply into the waiter's heap. Until 2026-12-24 the idle trim ran beside that copy, and a `change` about
100 ms after the wait began could hand over a wrong reply or crash (releases 0.1.0 to 0.3.1). Now a word in the
waiter's record, `WAITER_HEAP`, lets one side in at a time:

| value | set by | meaning |
|---|---|---|
| 0 | the waiter, before it joins the state's list | nobody uses the heap |
| `HEAP_TRIMMING` | the waiter, only from 0 | the trim runs |
| `HEAP_DELIVERING` | the task that delivers | from 0: no trim starts any more; from `HEAP_TRIMMING`: the deliverer sleeps until the trim is over |
| `HEAP_TRIMMED` | the waiter, after its trim | the trim is over; a wait trims at most once |

The waiter never sleeps on this word, so the deliverer is the only sleeper, and the state's lock allows one deliverer
per state: on macOS it sleeps on the wait semaphore of the state's own context. Trimming under the state's lock was
built first and dropped: it held up every `change` of the state, 19 to 38 ms at worst with 12 waiters of 96 MB on
x86-64, against under 0.1 ms with the word for a `change` that lets nobody go. A `change` that lets go a waiter in
mid-trim waits, with the lock held, for the rest of that trim (up to 2.9 ms measured on macOS, 5.6 ms on Linux arm64).
A `--trim-always` build trims before the waiter joins the list. Test:
`tests/net/idle_waiters.zt`, which failed 12 of 12 runs on x86-64, 12 of 14 on macOS and 6 of 9 on Linux arm64 before
the fix.

An idle wait saves its registers in a frame of 144 bytes, pushed on arm64 by one instruction. The x86-64 translator
stored FP and LR first and lowered the stack pointer after, so for a few instructions the two lay up to 144 bytes below
it, and the kernel keeps only 128 bytes there when it delivers a signal. Until 2026-12-25 a signal at that point could
overwrite them and the return went to a wrong address (releases 0.1.0 to 0.3.1; the memory charge of a `--max-memory`
build pushes the same frame). Now a pre-index store lowers the stack pointer first, at every offset.

- What the kernel overwrites, measured on the i5-10400 host (no protection keys): the low half of FP when the stack
  pointer is 16 mod 64, nothing otherwise. With the 8 bytes of protection-key state the frame moves by 8 and the low
  half of LR goes too; that is computed, and would explain why only the i5-13500 host crashed.
- `tests/net/signals_storm.zt`, `--trim-always`, i5-10400, 800 runs a side at the same time, with the frame widened to
  208 bytes so that LR is hit on this host too: 10 segfaults with the old order, 0 with the new one.
- The default build of that test never passes 8 MB of spare. The crashes once recorded for the default and `--no-opt`
  golden jobs fit the `--trim-always` run that golden does inside both; their logs do not say which run it was.
- No store below 128 bytes is left in the x86-64 builds of the compiler, of this test and of one wasm engine program
  (scan of the disassembly).

Cost when the heap is under 8 MB of spare (servers at steady state: each connection task's heap is small): one
load, compare and branch before each of these system calls. Over 8 MB while busy: one extra `poll` per wait until
the program pauses for 100 ms.

### 3.3 Trim

`trim` (runtime routine, owner thread only, returns at once while an arena is active):

1. For each paged class, walk `avail_pages`; unlink each page with a zero count, set its bit in the region's
   released bitmap and give it back. Pages next to each other in the walk (the usual order after a burst) go in
   one `madvise` call.
2. Unmap every block of the large cache (`unmap_cached_blocks`, which exists).
3. Set `empty_pages` to zero.

Released bitmap: 1023 bits (16 words) at offset 64 of each page region's header, and a released count at offset
16. In the young region the header is also the young page, so the young page's first slot moves from offset 64 to
192. `carve_page` takes the lowest released page of the first region with a nonzero count before carving a new
one (the heap's `released_pages` word skips the walk when zero); on macOS it calls `MADV_FREE_REUSE` on that page.
A page region whose 1023 pages are all released stays mapped (address space only); unmapping it waits for a
program that needs it.

Advice: Linux (arm64 and x86-64) `MADV_DONTNEED` (syscall 233 on arm64, 28 on x86-64 through `x64_translate`),
whose zero-fill on next touch is never relied on: `carve_page` writes the header and slots are written before
use. macOS `MADV_FREE_REUSABLE` plus `MADV_FREE_REUSE` on reuse, through a new `_madvise` import. `MADV_FREE` on
Linux is not used: its pages stay in RSS until the kernel is short of memory. `mmap(MAP_FIXED)` is not used:
it rebuilds the mapping and takes the address-space lock for writing.

Expected: the row's program keeps live data (under 1 MB), the bump region's touched part (2 MB, holding the
input buffer) and the current page of each class it used, about 3-4 MB against the bar of 10 MB.

## 4. Bars that must not move, and how stage 1 is measured

| what | how | stop rule |
|---|---|---|
| goal-4 time and CPU geomeans | `zt_ab_batch.py` main vs branch, best of 5, `ZONTAN_CPUS=1` and default | geomean over 1.01x or any program over 1.03x: find the cause before going on |
| spawn and wait | `resources.zt --scenarios spawn,spawn_heap` | us per spawn over 1.05x |
| server | `resources.zt --scenarios server,kv_server` | requests/s under 0.98x, or p99 worse |
| the row | `resources.zt --scenarios burst` | RSS 1 s later <= 10 MB |
| self-build | `zontan build compiler/zontan.zt` time and peak | over 1.02x |

The count costs three instructions on each page `alloc` and four on each page `free`. Count-only prototype
(no trim) against main 078b2e0, `zt_ab_batch.py`, linux-arm64 container on the M4 Pro, 2026-12-01:

| run | geomean | over 1.03x |
|---|---|---|
| default, best of 5 | 1.007x | binary_trees 1.032, ledger 1.040, report 1.042, group_by 1.038 |
| `ZONTAN_CPUS=1`, best of 5 | 1.006x | binary_trees 1.033 |
| the four again, best of 11, twice | | binary_trees 1.035 / 1.029; ledger 1.042 / 0.992, report 1.007 / 1.027, group_by 1.033 / 1.014 |

Cause: binary_trees does nothing but page `alloc` and `free`, and each now adds a load, add and store of
`PAGE_LIVE`; the other three move by up to 5% between identical runs. Tried and dropped: loading and storing
`PAGE_LIVE` together with `PAGE_FREE` (`ldp`/`stp` at offset 24) made binary_trees 1.08-1.09x, since a 16-byte
load that spans two separate 8-byte stores is not forwarded. binary_trees at about 1.03x is the price of the
count (mimalloc pays the same `page->used` update).

Stage 1 measured on 342ff9d against main c51010d, 2026-12-01, linux-arm64 container on the M4 Pro (noise between
identical runs is about 10% for the server rows, so each pair was run twice in both orders):

| row | main | branch | verdict |
|---|---|---|---|
| burst, RSS 1 s later | 102 MB (peak 102) | 2 MB (peak 102) | bar met (<= 10 MB) |
| spawn + wait, 0 MB heap, wall / cpu us | 38-39 / 31-33 | 37-41 / 31-32 | equal |
| spawn + wait, 200 MB heap | 29-34 / 31 | 29-31 / 30-33 | equal |
| server requests/s (zt) | 263k-308k, p99 12.7-16.9 ms | 275k-315k, p99 8.1-14.1 ms | equal within noise, p99 not worse |
| kv_server requests/s | 269k-345k | 325k-336k | equal within noise |
| self-build wall, peak | 5.94 / 5.94 / 6.11 s, 538 MB | 6.02 / 6.28 / 6.19 s, 543 MB | time 1.01-1.04x (over the 1.02x rule on the median), peak 1.008x, binary +139 KB |
| goal-4 geomean, best of 5, default | | 0.997x | under 1.01x; ledger 1.051, others under 1.03 |
| goal-4 geomean, best of 5, `ZONTAN_CPUS=1` | | 1.010x | at the 1.01x line; group_by 1.035, ledger 1.047 (both moved 0.99-1.04 in earlier identical runs) |

binary_trees came out 1.013x (default) and 0.994x (one CPU): inside the 1.03x line, so the earlier 1.03x is not
reproduced here. Self-build time is the one number over its rule and it is within run-to-run noise (main itself
spans 5.94-6.11 s); it needs a decision with the user.

## 5. Stage 2: the bump regions (1.25 KB to 1 MB)

Stage 1 gives back none of the mid-size bursts of §1 (94-118 MB kept, re-measured on 22a9a54). The row's program
does not allocate them, so the row closes without stage 2, but "Zontan gives memory back after a burst" is false
for a burst of HTTP bodies, JSON documents or file chunks until stage 2 is built.

Details: [burst-memory-stage2](burst-memory-stage2.md). Free runs are found at trim time by walking the class lists
into a cover map; no count on the allocation path. The live count per 64 KB granule sketched here before is
dropped: unlinking the blocks inside a released granule needs the same list walk, so the count would buy nothing.

## 6. Memory safety

- A released page is never in an `avail_pages` list, a current-page slot or a worker's lent lists; `trim` refuses
  to run while an arena is active, and only the owner thread runs it.
- The released bitmap and the young page's moved first slot get a `rt.zt` test each (layout constants), and the
  burst program runs under `--guard-heap` (pages are bypassed there, so it checks that trim is a no-op);
  `--rc-check` no longer exists in the driver.
- Fuzz shape: a program that alternates bursts, waits on a pipe with a 200 ms gap and re-reads every surviving
  object, compared with `--no-opt`; run on Linux arm64, macOS and x86-64.
- `docs/notes/native-audit.md`: no `std.native` entry changes in stage 1 (the waits are inside existing entries).

## 7. Stages

1. Count, `trim` of pages and the large cache, idle waits; A/B against §4; Ubuntu (or CI x86-64), Docker, `--mac`
   verify. Update the Missed bars row and direction §8 gate 5.
2. Stage 2: details note [burst-memory-stage2](burst-memory-stage2.md) (approved 2026-12-01), then build (before 0.1, user 2026-12-01): bench rows, runtime, measure and verify (stage 2 note §9).

## 8. Expensive to reverse

- Page header offset 24 as `PAGE_LIVE` and offsets 16 and 64-191 of a page region's header as released count and
  bitmap; the young page starting at 192.
- `SPARE_LIMIT` 8 MB and `IDLE_MILLIS` 100 ms are the policy a program sees (memory kept while busy, given back
  after 100 ms idle). Both are constants, cheap to change, but users will measure them.

## Sources read and not opened

Read: this repository (compiler/rt.zt, compiler/threads.zt, the notes direction §8, native-audit, burst-memory-stage2).
Operating-system behaviour was measured as a black box: `/proc/<pid>/smaps` and VmHWM on Linux, and a C probe on macOS
that touches 64 MB and then advises it with `MADV_DONTNEED`, `MADV_FREE`, `MADV_FREE_REUSABLE` and `mmap(MAP_FIXED)`
(§1). Rust (musl), C (glibc) and Go builds of the burst program are measured baselines (§1). Named as prior art, with no
record of what was read of each: mimalloc, for keeping a live count per page ("mimalloc keeps the same count
(`page->used`)", §3.1, and "mimalloc pays the same `page->used` update", §4); libmalloc and Go, for using
`MADV_FREE_REUSABLE` and `MADV_FREE_REUSE` ("what libmalloc and Go do", Decisions at a glance). The note does not say
whether the `page->used` field name came from mimalloc's documentation or paper or from its source. No record of any
implementation code of another project opened.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
Decided by the user 2026-12-10 ([sources](../sources.md) §4.2): origin not recorded (mimalloc, libmalloc and Go named as
prior art); recorded as such.
