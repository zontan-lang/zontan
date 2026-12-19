# D1: tasks as threads

Status: decided 2026-11-23 (goal 4 gap 7, [direction](../direction.md) §6.4 D1). Design only; the runtime changes land
in the stages of §7. Stage 1 (context block) done 2026-11-24: 360,464 bytes at the base of the main thread's
1 GB-aligned mapping (limit 1 MB, then a 64 KB guard), hot words in its first 4 KB, buffers on 4 KB offsets; an
address is `mov x, sp; and x, x, #~(2^30 - 1)` plus at most two `add`s; only `argv_base` and the policy table stay in
bss. A/B geomean 0.994x (no program over 1.009x on a rerun), startup unchanged (0.07-0.08 ms task-clock), compiler
+1.7 KB. Stage 3 (owner-aware heap) done 2026-11-24, see "Stage 3 as built" below. The user-visible contract after D1
is in [concurrency](../concurrency.md) "D1".

Stage 3 as built:

- The heap id is the context block's address (`sp & ~(2^30 - 1)`), so no id word is stored or loaded. A region is
  mapped as 128 MB and trimmed to a 64 MB-aligned 64 MB; its first 64 KB page is the header (owner at +0, the link to
  the heap's previous region at +8, the list head in the context word `regions`). Pages and bump objects start after
  the header page. A large block is mapped 16 bytes longer and the object starts 16 bytes in, the owner at `obj - 16`.
- `STATIC_RC` is `2^53 + 2^52 + 2^51` (bits 55, 54, 53 before str-index stage 1a; wasm keeps that old value): SHARED
  and static in every program, and the static bit survives the decrement `release` makes before its test.
- In programs that call `sys_fork` (every `spawn` and `serve`), `inc`/`dec`/`release` get one `tbnz #55` after the
  header load to a cold stub at the end of the function; the stub saves `x0`/`x30` and calls `rt.shared_inc`,
  `rt.shared_dec` or `rt.shared_release`, which keep every other register and the flags. The uniqueness test's `b.ne`
  goes to a stub calling `rt.unshare` instead of the copy path. Stubs are flushed at each function's end, after each
  runtime routine that counts, and in the middle of code (behind a `b`) when the oldest is 8 KB away, inside the
  32 KB reach of `tbnz`. Programs without `sys_fork` emit exactly the old RC code.
- Test without tasks: a compiler built to mark every new object SHARED (and the test on everywhere) passes golden
  (427 of 428; the miss is the runtime fingerprint test) and reproduces the compiler byte for byte, so the own-heap
  slow paths and the unshare are exercised; the other-heap skip waits for stage 4.
- Numbers (2026-11-24, Linux arm64 container, main 5952550 vs stage 3): the 16 bench programs time geomean 1.001x
  (best of 15; worst 1.018x), peak memory equal in every program. hello: same size, 0.3 ms both. 2000 spawns with a
  1 MB heap 0.212 -> 0.190 s, with a 200 MB heap 2.018 -> 2.034 s (1.008x). Compiler binary 12654688 -> 12726200
  bytes (+0.57%). Verify green: Docker (golden 422, fuzz 1-5), macOS (421, wasm 322), x86-64 golden 666.

## Decisions at a glance

| Question | Decision |
|---|---|
| What a task is | An OS thread in the program's address space. `spawn`, `wait`, `stop`, `serve`, the `task` effect and share-nothing stay as they are. |
| Memory | One heap per task. At `wait` the waiter adopts the finished task's heap, so the result is not copied or encoded. An abort, `exit` or `stop` ends only the task and discards its heap without unwinding. |
| Captures | Borrowed, never copied: `spawn` marks every heap object the closure reaches as SHARED (header bit 53). Only the heap that owns an object writes its header; any other thread treats it as immutable and skips its reference counts. RC stays non-atomic, and the runtime uses no atomic read-modify-write instruction. |
| Results | The waiter counts the result's references into its own SHARED objects (the claim walk); everything else in the result already belongs to the adopted heap. |
| Runtime globals | Allocator state, stdout and stdin buffers, the trace, scratch boxes, task and file tables, random state and CA store move into one context block per thread at the base of its 1 GB stack mapping, found by masking `sp`. |
| `stop` | A signal whose handler redirects the thread to the task's exit path; short critical sections defer it. A stopped task's own tasks are stopped with it. |
| `serve` | Worker threads are started on demand, up to `workers`; a handler abort ends its worker only. |
| Targets | Linux arm64 and x86-64 (the translator's register slots become `fs`-relative), then macOS (`pthread_create` through libSystem). wasm stays a build error. |
| Rejected | (a) processes with pre-forked task workers; (c) green threads over an event loop; atomic reference counts on shared objects (Lean 4, Koka); copying captures into the task. |

## 1. What processes cost (measured)

Probes in `bench/perf/limits/d1` (`python3 bench/perf/limits/d1/run.py [spawn] [units] [mark] [server]`), run in the
zontan-resources container (Linux arm64, clang -O2) on 2026-11-23; memory is cgroup v2 `memory.current`, which
includes kernel memory.

Start + wait of a trivial unit, best of 3 runs of 2000, pinned to one core:

| Unit | 0 MB heap | 200 MB heap |
|---|---|---|
| `fork` + pipe + `wait` (a task today) | 49.8 us | 1132 us |
| `pthread_create` + join (glibc, 8 MB stack) | 7.5 us | 7.8 us |
| raw `clone` + futex join, fresh 8 MB stack | 7.1 us | 6.5 us |
| raw `clone`, stack reused (the design) | 6.2 us | 5.4 us |
| pthread that maps a 64 MB heap, touches 8 pages and unmaps it | 15.8 us | 16.8 us |
| work handed to a parked pool thread (what D2 would pay) | 1.7 us | 1.6 us |

macOS (loaded machine, same probe): `fork` 378 / 2478 us, pthread 15 / 16 us, pool 7.0 / 3.8 us. A heap mapped per
task costs more than the thread itself, so the design hands each task a region from the spawner's cache.

1000 units blocked at once:

| Units | Memory | CPU to start them |
|---|---|---|
| processes, nothing touched | 107 MB | 66 ms |
| processes, 8 heap pages and 16 KB of stack touched | 146 MB | 93 ms |
| threads, nothing touched | 37 MB | 39 ms |
| threads, 8 heap pages and 16 KB of stack | 73 MB | 47 ms |
| threads with 256 KB stacks, same touches | 69 MB | 61 ms |

The same C server (keep-alive, one small JSON reply) with 1000 connections from `wrk -t2 -c1000 -d10s` on two other
cores, the server on two cores:

| Server | requests/s | p50 | p99 | CPU per request | idle | 1000 idle connections |
|---|---|---|---|---|---|---|
| 1000 pre-forked processes (Zontan's `serve` today) | 203k | 4.7 ms | 11.4 ms | 9.8 us | 111 MB | 128 MB |
| 1000 pre-started threads | 296k | 2.5 ms | 13.2 ms | 6.7 us | 34 MB | 44 MB |
| a thread per connection | 288k | 2.5 ms | 14.8 ms | 6.7 us | 0.4 MB | 44 MB |

For the same handler, processes lose about a third of the requests/s (203k against 288-296k), take 47% more CPU per
request (9.8 against 6.7 us) and hold their memory when idle.

Marking (mark.c, 1.6M records of 112 bytes): setting a header bit on each takes 4.2-5.5 ms (2.6-3.4 ns per object);
a later spawn over the same graph stops at its marked root (the probe's second pass, which re-tests every object,
takes 3.7-4.7 ms); the claim walk over a result of that size 4.3-5.7 ms; copying the records 31-36 ms. Marking costs
about a seventh of a copy, once per capture rather than once per spawn.

The SHARED test (a `tbnz #55` after the header load of `inc`, `dec` and `release`, never taken; 269 sites in hello,
compiler binary 12,645,027 -> 13,140,387 bytes, +3.9%), A/B over the 16 goal-4 programs with
`zt_ab_batch.py`, best of 5: time geomean 1.006x, every program within 0.989-1.012x except stats at 1.056x (1.063x
again with 15 runs), whose inner loops are mostly count updates. Hence §3.3 "Where the test is emitted".

## 2. Options

**(a) Keep processes, shrink their cost.** A pool of pre-forked task processes receiving the closure and its encoded
captures over a pipe. Spawn latency becomes a pipe round trip, but a capture has to be encoded and decoded, so the
cost grows with the capture (a 200 MB capture is copied twice), where `fork` only copies page tables today. The idle
and per-connection memory of a process stays (page tables, kernel structures, the copied-on-write pages it touches),
the server keeps paying address-space switches, and D2 gains nothing: a parallel `map` would encode its results.

**(c) Green threads over an event loop** (Go). Cheapest unit (a few KB, sub-microsecond switches), but it needs
everything (b) needs, because multi-core servers and D2 still run on OS threads, plus a scheduler, an I/O poller under
every blocking std call, preemption of CPU-bound tasks and growable or relocatable stacks (the abort trace walks the
frame-pointer chain on one contiguous stack). The goal-4 server is won by threads, not by green threads: C++ thread
per connection is the best at 400k requests/s, Go 232k.

**(b) Threads with one heap per task.** Three ways to share captures were weighed:

| | Copy captures into the task | Atomic RC on shared objects (Lean 4, Koka) | Borrowed, owner-written (chosen) |
|---|---|---|---|
| Spawn with a large capture | copies it (O(bytes), every spawn) | marks it once (O(objects)), later spawns stop at the marked root | as atomic |
| RC fast path | unchanged | one `tbnz` | one `tbnz` |
| Atomic instructions | none | on every count change of a shared object; remote frees into other heaps | none |
| A task that aborts or is stopped | its heap is discarded, nothing leaks | its references into the parent's objects leak (counts never released without unwinding) | nothing leaks: the task never counted them |
| `wait` | copies the result back or adopts | adopts | adopts, then counts the result's references into the waiter's SHARED objects (O(result objects)) |
| x86-64 translator | nothing new | atomic RMW forms | nothing new beyond `ldar`/`stlr` |

Copying violates the [direction](../direction.md) §6.5 requirement (a large immutable capture is handed over without
copying). Atomic counts leak
on every abort and need remote frees and atomics in every backend. The borrowed form keeps every write to a header
on the owning thread, so neither the counts nor the allocator need atomics, and an abort discards exactly the task's
own memory.

## 3. The model

### 3.1 Threads, stacks and the context block

- Every thread, the main thread included, runs on a 1 GB `MAP_NORESERVE` stack mapping aligned to 1 GB, as the main
  thread's stack is sized today, so the depth limit (`MAX_DEPTH`) means the same in a task. Virtual space is not the
  limit: macOS maps 20,000 such regions and Linux arm64 has 256 TB.
- The context block sits at the low end of the mapping, below a guard page: `ctx = sp & ~(2^30 - 1)`, two
  instructions (`mov x, sp; and x, x, #mask`), the same count as the `adrp` + `add` pair that addresses bss today. It
  needs no reserved register, so register allocation is unchanged, and a signal handler or a kernel that uses every
  register still finds it.
- It holds everything that is per process today: allocator state (free lists, current and available pages, regions,
  the large-block cache), the stdout buffer and its length, the stdin buffer and stream state, the abort trace, the
  two scratch boxes, the path buffer, the task table, the open-file table, the random state, the CA store
  slot, the abort record, the heap id and the stop flag. Hot words come first; buffers are touched only when used.
  Words written once before any task starts and only read afterwards (`argv_base`, the run policy table) stay in bss.
- Linux: `clone(CLONE_VM | CLONE_FS | CLONE_FILES | CLONE_SIGHAND | CLONE_THREAD | CLONE_SYSVSEM | CLONE_SETTLS |
  CLONE_PARENT_SETTID | CLONE_CHILD_CLEARTID)`; the kernel clears and futex-wakes the tid word when the thread exits,
  which is the join. macOS: `pthread_create` with `pthread_attr_setstack` on the same mapping, `pthread_join`.
- The waiter keeps finished stack mappings (with their context blocks) for the next `spawn`, so a spawn is a `clone`
  and a join, not an `mmap` and `munmap` of 1 GB.

### 3.2 Heaps

- A heap is the allocator state in one context block plus the memory it owns. Pages and bump chunks are carved from
  64 MB regions aligned to 64 MB whose first words hold the owner heap id and region links; a large block (its own
  mapping) carries the owner in a prefix word. `owner(obj)` is `[obj & ~(2^26 - 1)]` for classes below the large
  ones and `[obj - 16]` for large blocks.
- A task starts with an empty heap whose first region the spawner hands over from its cache. Only its own thread
  allocates from it or frees into it; no free ever crosses heaps, because only an owner drops a count to zero.
- **Adopt** (normal end, at `wait`): the waiter rewrites the owner word of each of the task's regions and large
  blocks and splices the task's page and free lists into its own (O(regions + size classes)).
  Superseded by §13: `wait` copies the result and discards the task's heap.
- **Discard** (abort, `exit`, `stop`): the waiter returns the task's regions to its cache after `madvise(DONTNEED)`
  (or unmaps them) and unmaps its large blocks. Nothing is dropped object by object, so no unwinding is needed.

### 3.3 The SHARED bit

The header stays `class << 56 | count`. Bit 53 means SHARED (bit 55 before str-index stage 1a; the layout since then is
in docs/notes/str-index.md §3.2: class 56-63, text 54-55, SHARED 53, STATIC 52, claim mark 51, count 0-50).

- **Invariant**: every heap object reachable from a SHARED object is SHARED. The share walk establishes it; nothing
  mutates a SHARED object in place, so it cannot be broken.
- **Who writes**: a header of a SHARED object is written only by the thread whose heap owns it. Static objects are
  built with SHARED set, so in a program that can spawn no thread writes them.
- **Counts**: `inc`, `dec` and `release` test bit 53 after the header load they already do (one `tbnz`). On the slow
  path a static object is skipped, an object owned by the running heap gets the ordinary non-atomic update (borrowers
  only read its header, and an aligned 64-bit store is seen whole, old or new, with SHARED and the class unchanged),
  and any other object is skipped: the running task borrows it, and the borrow is safe because the task record holds
  the spawned closure, whose counted references keep the whole marked graph alive and immutable until the task has
  ended.
- **Uniqueness**: the existing test (`header << 8 == 256`) already fails for a SHARED object, so an in-place update
  copies it first; copies made by a borrower hold uncounted references, which is consistent because their drops are
  skipped the same way. Before copying, the slow path unshares instead when the object is the running heap's own and
  its count is 1: the update reached it through unique references starting at a local variable, so no object, and
  therefore no running task's captured graph, references it (while a task runs, every object it can reach keeps a
  counted reference from that graph, which nothing can mutate). Clearing happens only top-down along such a path, so
  the invariant holds; a count of 1 seen anywhere else (an `inc` or `dec`) proves nothing and clears nothing.
- **Where the test is emitted**: only in programs that can spawn (`spawn` or `serve` reachable; whole-program builds
  know), because it costs up to 6% in loops made of count updates (§1). Programs that never spawn keep today's code.
  Within a spawning program only code that can run in a task needs it: an owner may update its own SHARED objects'
  counts on the fast path, since borrowers only read headers. Emitting it per function is a refinement for stage 4
  to measure, not a requirement.

### 3.4 spawn and wait

- `spawn(work)`: flush stdout (as today), run the closure's share walk (generated per closure, reached through a new
  closure word next to the drop routine; it stops at objects already SHARED and at objects another heap owns), copy
  the inherited per-task state (unread stdin bytes, random state, the CA store pointer), record the descriptors the
  walk met as lent (§3.6), take a cached stack, store the closure in the task record and start the thread. The
  task's results never pass through text: `encode_T` / `decode_T` and `float_from_bits` go.
- `wait(task)`: join; on a normal end adopt the heap and run the claim walk of `T` (generated per result type where
  `encode_T` is today): an object owned by the waiter gets one count per reference (the task held it uncounted), an
  adopted object is descended once (a walk mark, since values may share substructure) and its SHARED bit cleared
  (its borrowers, the task's own tasks, have ended), an object owned by an ancestor is left borrowed. On an abort,
  `exit` or `stop`, copy the report and discard the heap. Then release the closure and return `Ok` or `Err` exactly
  as today.
  Superseded by §13 (the claim walk became the move walk; adoption is gone, so §12.2's "adoption skips a current
  page" no longer applies).

### 3.5 abort, exit and stop

- An abort or `exit(code)` in a task renders the report as today, flushes the task's stdout and open files, stops the
  task's own unwaited tasks (they borrow from its heap), closes the descriptors it owns, stores the report or code in
  its record and ends the thread (`exit`, not `exit_group`; macOS `pthread_exit`). In `main` both stay as today.
- `stop(task)` sets the task's stop flag and signals its thread (`tgkill`; macOS `pthread_kill`). The handler
  rewrites the saved `pc` and `sp` in the signal frame so the thread resumes in the task exit path on a clean stack;
  a thread inside a critical section (between a descriptor-creating syscall and its registration, during an
  adoption) sets a pending flag that the section's end honours. The stopper joins and discards. A thread blocked in a
  syscall is interrupted by the signal, so blocking reads, `accept` and `poll` stop as promptly as under `SIGKILL`.
- When `main` ends or aborts, `exit_group` ends every task, as the kernel ends every task process today.

### 3.6 Per-task state and descriptors

- stdout: one buffer per task, flushed when full and when the task ends; concurrent output still interleaves in whole
  buffers. stdin: the task starts with a copy of the parent's unread buffered bytes. Random: the task continues the
  parent's generator from the point of `spawn`. CA store: the task starts with the parent's (borrowed);
  `set_ca_certs` in a task changes only that task's store.
- Descriptors: the descriptor table is shared, so the runtime keeps fork's rules by bookkeeping. A descriptor opened
  by a task belongs to it and is closed when the task ends, however it ends. A descriptor the task captured from its
  parent is lent: `close` in the task hides it from the task only, and `close` in the parent while a task that
  captured it still runs takes effect when the last such task has ended (the parent's own later uses fail as after a
  close). The share walk recognizes `File`, `Conn` and `Listener` values by type.
- `exec` (std.env, undocumented, used by `zontan run`) in a task aborts: it would replace every task's process.

### 3.7 serve

`serve(listener, workers, handle)` runs in the calling task. Workers are threads started on demand: the serving
thread `accept`s and hands each connection to an idle worker, starting a new worker while fewer than `workers` exist
and none is idle; a worker publishes its idleness in a word only it writes, so no atomic is needed. A handler that
aborts ends its worker only (its connection is closed, its heap discarded, the report goes to stderr); the serving
thread starts another when needed. Stopping the serving task stops its workers. The death pipe goes away. Idle memory
is the serving thread and one worker.

### 3.8 Sandbox and capabilities

The run policy and the OS sandbox are per process and stay so. The Landlock domain and the seccomp filter are applied
by the main thread at start, before any task exists, and every thread created afterwards inherits both. The filter
only refuses ([sandbox](../sandbox.md) "Decisions at a glance": socket families, `io_uring_setup`, terminal ioctls,
SysV IPC, keyrings), so the thread system calls need no rule, and Landlock's signal scope allows signals within the
process. The macOS profile covers every thread. Effects do not change: `spawn` needs `task`, `serve` needs `net`.

### 3.9 Targets

- **Linux arm64**: as above, no libc.
- **x86-64** (translated arm64): the translator's register slots, `RDX_SAVE`, `FLAGS_SAVE`, `SPARE` and the syscall
  staging area move from bss to the thread's `fs` segment (`CLONE_SETTLS` on `clone`, `arch_prctl(ARCH_SET_FS)` for the
  main thread). New: `ldar`/`stlr` (plain moves on x86), the `clone` argument order (x86-64 swaps `tls` and
  `child_tid`), syscall numbers (`futex` 98 -> 202, `tgkill` 131 -> 234, `exit` 93 -> 60, `rt_sigaction` 134 -> 13,
  `rt_sigreturn` 139 -> 15, `rt_sigprocmask` 135 -> 14, `gettid` 178 -> 186), the signal-frame offsets of `rip`/`rsp`,
  and `SA_RESTORER` with a stub calling `rt_sigreturn`, which x86-64 requires (arm64 returns through the vDSO). Once
  slots are per thread, the `CLONE_VM | CLONE_VFORK` start of `std.process` can also be enabled on x86-64, the child
  getting its own slot area through `CLONE_SETTLS`.
- **macOS**: `pthread_create`, `pthread_join`, `pthread_kill` and `sigaction` through libSystem shims; the frame
  offsets of `__pc`/`__sp` in `mcontext64`.
- **wasm**: `std.task` and `serve` stay build errors.

## 4. What it costs to build

| Part | Work | Risk and its guard |
|---|---|---|
| Runtime globals | the bss list of `new_rt` and the std tables move into the context block; each `adrp` + `add` becomes `mov` + `and` (+ offset) | measured by the stage 1 A/B; nothing else changes |
| Allocator | 64 MB-aligned regions with an owner word, large blocks with a prefix word; adopt and discard; a task's first region from the spawner's cache | per-task page overhead in the fanout (§5); stage 8 if needed |
| RC | one `tbnz` per count change site in programs that can spawn, slow path out of line | up to 6% in count-update loops (§1); programs without tasks pay nothing |
| Walks | a share walk per closure, a claim walk per result type, generated where `encode_T` / `decode_T` are today, which they replace | a composite the walks miss is a use-after-free in a borrower: the fuzzer gets task shapes (every composite kind captured and returned) |
| Abort path | renders as today, then ends the thread instead of the process | none: no unwinding, the heap is discarded whole |
| `stop` | signal handler, frame redirect, critical sections around descriptor creation and adoption | a missed section leaks a descriptor: a stop-in-a-loop test counts open descriptors |
| Descriptors | an owned list per task, lent counts per process | replaces what `fork` gave for free; tests for each rule of §3.6 |
| x86-64 | slots to `fs`, `ldar`/`stlr`, `clone` argument order, syscall numbers, frame offsets | the slots are the translator's only shared state |
| macOS | libSystem shims for pthread and `sigaction`, `mcontext64` offsets | public API only; no raw `bsdthread_create` |
| Sandbox | none: new threads inherit the Landlock domain and the seccomp filter, which only refuses | the sandbox tests gain a task under each policy |

## 5. Estimates per goal-4 row

From §1 and the goal-4 table ([goals](../goals.md) item 7); stage 7 measures each.

| Row (target) | Today | After D1 (estimate) | Why |
|---|---|---|---|
| Task spawn + wait (<= 1.25x the fastest thread spawn) | 64 us (C 43 us); 975 us with a 200 MB heap (C 36 us) | C's at both heaps, 0.9-1.15x | a cached-stack `clone` is 5.4-6.2 us against glibc's 7.5-7.8 us, plus 1-2 us of task setup; the heap size no longer matters |
| Server (requests/s >= best, p99 <= 1.25x best, idle <= 10 MB) | 280k = 0.70x C++, p99 8.4 ms (C++ 3.0), idle 105 MB | 380-410k = 0.95-1.03x; p99 near C++'s; idle about 1 MB | the probe's process-to-thread gain (1.42-1.46x) applied to today's 280k; on-demand workers hold one thread when idle |
| Fanout (CPU and peak <= 1.25x best) | CPU 0.20 s = 2.9x, peak 139 MB = 3.8x (Go 0.07 s, 37 MB) | CPU 0.08-0.10 s = 1.1-1.4x; peak 60-80 MB = 1.6-2.2x after stage 4, 45-50 MB = 1.2-1.35x after stage 8 | a blocked thread is about 37 KB with its kernel memory (§1), plus one touched page per size class the task uses; Rust's thread-per-GET fanout peaks at 38 MB and C's at 47 MB (glibc's per-thread arenas), so the target leaves about 9 KB of heap per task, which is stage 8's job |
| http_server CPU (1.30x) | 1.30x | 1.1-1.2x | process switches and wake-ups lead its profile after parsing |
| Memory after a burst (<= 10 MB) | 63 MB | unchanged | size classes never return pages: gap 8, not D1 |

## 6. What D2 gets

D2 (automatic parallel `map`, `filter`, Int `sum` and sorts over pure lambdas) needs exactly the pieces above: threads
in one address space, an input list borrowed without copying (marking a scalar list is O(1); a list of heap objects
is marked once), per-worker heaps adopted at the join, the claim walk for results that reference input elements
(`filter`), and no atomics (each worker writes its own result slot; the join is a futex). D2 adds a pool of
per-core workers (dispatch to a parked worker 1.6 us against 5.4-7.5 us for a thread start, §1), chunking,
cancellation of later chunks through a flag polled at chunk boundaries, and the lowest-index abort rule. With
processes D2 would encode every result; with green threads it would still need OS threads.

## 7. Stages

One session per stage, each merged on its own. Every stage keeps verify.sh, verify.sh --mac, the x86-64 golden,
`tests/net/tasks.zt` and `tests/net/serve.zt` green with unchanged output, and none may move a goal-4 time or memory
row past its target. Stages 1-3 change no behaviour; the documented changes of [concurrency](../concurrency.md) "D1"
land in stages 4-6 (the user approved them on 2026-11-23).

| Stage | Content | Files | Bar | Model |
|---|---|---|---|---|
| 1. Context block | The main thread's stack mapping aligned to 1 GB; every per-process runtime word and buffer (the bss list of `new_rt`, the std tables behind `task_slots`, `file_table`, `tls_slots`, the random state; `argv_base` and `policy_table` stay) moves into the context block, addressed by masking `sp`. All targets. | compiler/rt.zt, codegen (bss addressing), lib/native.zt intrinsics, the Mach-O and ELF writers (smaller bss) | outputs identical; goal-4 time geomean <= 1.01x, no program > 1.02x (zt_ab_batch); startup <= 0.10 ms; binary <= +1% | large high |
| 2. x86-64 per-thread slots | The translator's register slots, `RDX_SAVE`, `FLAGS_SAVE`, `SPARE`, `FSPARE` and the syscall staging area move to the `fs` segment (`arch_prctl(ARCH_SET_FS)` at start); `ldar`/`stlr`; the `clone` argument order; syscall numbers and signal-frame offsets of §3.9. Enables the `CLONE_VM \| CLONE_VFORK` process start on x86-64 (the child gets its own slot area through `CLONE_SETTLS`). | compiler/x64_translate*.zt, compiler/rt.zt | x64 golden (incl. tests/net); x86-64 time geomean of the golden programs <= 1.02x; `run_loop` x86-64 <= 1.25x Rust | large high |
| 3. Owner-aware heap | 64 MB-aligned regions with an owner word, large blocks with an owner prefix; the SHARED bit test in `inc`/`dec`/`release` with the slow path of §3.3; statics built SHARED; unshare on unique. Still processes. | compiler/rt.zt (allocator, RC), codegen (static headers) | outputs identical; the SHARED test only in programs that can spawn (§3.3), so the goal-4 programs keep time geomean <= 1.01x; peak memory geomean <= 1.01x | large high |
| 4. Threads on Linux | spawn/wait/stop/abort/exit on threads for arm64 and x86-64: the share walk and claim walk (generated in compiler/tasks.zt where `encode_T` is), the closure walker word, the task record, `clone` + futex join, the stack cache, adopt and discard, the `stop` signal with its redirect and critical sections, per-task stdout/stdin/random/CA store, descriptors owned by a task closed at its end. Encoding stays for macOS until stage 6. | compiler/tasks.zt, compiler/rt.zt, lib/runtime.zt, lib/native.zt, lib/std/task.zt | tests/net/tasks.zt output unchanged, plus a test of each D1 change; spawn + wait <= 1.25x C pthread at 0 MB and 200 MB heaps; fanout CPU and peak measured (target <= 1.25x Go); fuzz 100 shapes on both Linux targets | large high |
| 5. Descriptors and `serve` | Lent descriptors (§3.6) and the other items of §8.6, which remove stage 4's resource fallback; `exec` aborts in a task, a task under each sandbox policy, `serve` on threads started on demand (§3.7), the death pipe removed. | lib/runtime.zt, lib/std/net.zt, lib/std/fs.zt, compiler/rt.zt | tests/net/serve.zt output unchanged; server: requests/s >= best, p99 <= 1.25x best, idle <= 10 MB; http_server CPU measured. DONE (§9): idle met, requests/s 0.85-0.90x C and p99 missed | large high |
| 6. macOS, delete processes | `pthread_create`/`pthread_join`/`pthread_kill`/`sigaction` through libSystem shims, the `mcontext64` offsets; the process runtime goes (`encode_T`/`decode_T`, `float_from_bits`, task pipes, `set_abort_fd`, `task_slots`); [concurrency](../concurrency.md) restated as the model. | compiler/tasks.zt, compiler/rt.zt, compiler/macho*.zt, lib/runtime.zt, docs/concurrency.md | verify.sh --mac green; tests/net output on macOS identical to Linux; spawn on macOS <= 1.25x C pthread. DONE (§10): all met, spawn 0.77x / 0.59x C | large high |
| 7. Numbers | goal-4 rows server, fanout, spawn, burst, http_server; the agent evals that use tasks rerun; goals.md item 7 closed or re-split. | docs/goals.md, docs/direction.md, bench/perf | none (measurement) | mid medium |
| 8. Compact task heaps (if needed) | Only if fanout peak stays above 1.25x Go after stage 7: size classes of a young task share pages until the task outgrows them (§5). | compiler/rt.zt | fanout peak <= 1.25x best; every other memory row unchanged | large high; top high if it reopens the page layout |

Order and overlap. Stages 1 and 2 are independent and can run at the same time: stage 1 changes how the runtime
addresses its own state, stage 2 only the translator (its slot area, its `clone` and syscall tables, its entry code),
and stage 1 owns any translator support its new instructions need (`mov x, sp`, `and` with the 1 GB mask). Stage 3
follows stage 1, since both rewrite the allocator's state accesses. Stage 4 needs 1-3. After stage 4 four pieces can
run at once: stage 5; the macOS thread runtime of stage 6, which keeps the process runtime until stage 5 has merged
and deletes it as its last step; stage 8 when stage 4's fanout peak already misses; and D2's design, which needs the
threads, the walks and adoption, nothing from stages 5-6. Stage 7 comes last.

## 8. Stage 4 as built

1. Share and claim walks are per-type assembly routines generated in codegen like `gen_drop` (no RC instructions in
   the walks); tasks.zt only emits the builtins `task_spawn`, `task_join`, `task_take`, `task_report`,
   `task_stop_thread`.
2. Closure layout in programs that can spawn: header, code +8, drop +16, share +24, captures from +32. The share
   routine is a stored word because the x86-64 translator maps only labels, not offset code addresses.
3. One generic child entry in assembly: the abort trace takes the spawn site from the task block and the parent's
   frames from the LR snapshot taken at `spawn`.
4. Claim walk in two passes before `rt.task_adopt` rewrites owners: pass 0 counts the waiter's own objects, marks
   (bit 51) and unshares the child's, skips statics and ancestors' objects; pass 1 clears the marks.
5. No region cache yet: discard unmaps regions, and a task maps its first region when it first allocates.
6. **Resource fallback.** A program whose spawned closure captures a `File`, `Conn`, `Listener`, `Task`, `Lines`,
   `Chunks` or a function value (its captures are unknown), or that calls `serve`, keeps process tasks
   (`tasks_hold_resources` in compiler/tasks.zt). With threads such a task shares the parent's descriptor and the
   objects behind it: tests/net/serve.zt broke because `main`'s `close_listener` closed the serving task's listener
   (the lent rule of §3.6), and tests/tls/connect.zt because the task passed the TLS session's `getpid` check and wrote
   into the parent's heap. Stage 5 removes the fallback once these hold on threads:
   - lent descriptors (§3.6); the share walk stops at objects already SHARED, so a descriptor reached through a
     container a second task captures is not met again: the lending needs another route than the walk alone;
   - the TLS session check needs a task identity (`gettid` on Linux, the context base once processes are gone), and
     the hooks must not take, poke or mutate the parent's session from another task;
   - `File` and stream state is updated in place through raw stores (`poke`), so a captured one must not be written
     by a borrower;
   - a `Task` captured by a sibling: `rt.task_record` traps on a record it does not own (a process got an error).
7. **Owned descriptors.** Each context block has a byte per descriptor below 65536 (`rt.owned_fds`, 64 KB, virtual
   until touched) and a high-water word (task block +112). `open_path`, `sys_openat`, `sys_openat2`, `sys_socket`,
   `sys_accept` and `sys_pipe` register their result inside a critical section; `sys_close` and dropped streams go
   through `rt.close_owned`; `rt.task_end` closes the rest after stopping the task's own tasks and clears the bytes, so
   a cached context starts clean. Not registered: `fcntl(F_DUPFD)` (only when descriptors 0-2 are closed) and the
   pipes made inside runtime routines (test runner, exec error pipe). Descriptors from 65536 up are not tracked.
8. **Stop and blocking calls.** `rt.stop_record` re-sends signal 33 every 10 ms (a timed futex wait on the TID word)
   until the thread is gone: a stop that lands between a critical section's increment and a blocking `svc` (`accept`)
   only sets the pending flag, and the next signal interrupts the call.
9. **x86-64 (F).** The translator handles three things the arm64 code cannot express for x86:
   - a `clone` that already sets `CLONE_SETTLS` (the thread clone, tls = child context + `rt.translator_area`) gets
     the parent's slot area copied to the tls address and its `SELF` word pointed there; a `CLONE_VM` clone without
     it (the `std.process` vfork) keeps getting the area's second half, as before;
   - `rt_sigaction` with an action gets `SA_RESTORER` and the address of a translator stub
     (`mov eax, 15; syscall`), which the x86-64 kernel requires;
   - the stop handler is emitted in x86 at the handler's label (`asm.stop_handler` names the label, the redirect
     target and the three task-word offsets): the kernel passes `rdi`/`rsi`/`rdx` and returns through the stack,
     while translated code returns through `x30` and keeps spilled registers in the interrupted thread's slot area.
     The handler uses only `rax` and `r11` (the kernel restores both) and writes `rt.task_stopped` into
     `ucontext + 168` (`rip`).
   The owned pipe code reads both descriptors with one 64-bit load, since the translator has no 32-bit `ldr`.
   Checked: x64 golden 670/670 (tests/net/tasks.zt and threads.zt included), the clone probe, threads.zt and
   tasks.zt 10/10 in a row on x86-64.
10. **Fuzz.** tools/fuzz.zt has a task shape: `main` spawns a closure over any visible variables that returns a value
    of a random type, takes `Ok` into a new mutable variable and prints the report of `Err`.
11. **One threads decision.** `expand_tasks` (pass 3) sets `IrProgram.threads` to whether it lowered a `spawn` as a
    thread, and codegen takes `asm.threads` from it (`shared_test` follows). Codegen used to look for `task_spawn`
    after the optimizer: the first fuzz run with the task shape had 6 of 1000 programs whose only `spawn` sat in a
    dead branch, so the optimizer deleted it, codegen chose the process layout and never emitted the thread routines,
    but the thread-lowered `wait` helper (still compiled, codegen emits every function) called `rt.task_adopt`: an
    unbound label on arm64, `index -1` in the x86-64 translator. tests/net/dead_spawn.zt keeps that shape.
12. **Checked (macOS arm64, 2026-11-24, rebased on main 070e0fd).**
    - `resources.zt --runs 3 --scenarios fanout,spawn_heap` (measured before the rebase; the rebase only added
      `ascii_case` and the http fast paths):

      | scenario | zt | C | Go | Rust | bar | result |
      |---|---|---|---|---|---|---|
      | spawn + wait, 0 MB heap (wall) | 48 us | 51 us | 0 us | 55 us | <= 1.25x C | met, 0.94x C |
      | spawn + wait, 200 MB heap (wall) | 52 us | 46 us | 3 us | 42 us | <= 1.25x C | met, 1.13x C |
      | peak at 200 MB, 2000 spawns | 221 MB | 186 MB | 186 MB | 217 MB | | 1.19x C |
      | fanout cpu | 0.15 s | 0.07 s | 0.08 s | 0.08 s | <= 1.25x Go | MISSED, 1.9x Go (was 2.9x) |
      | fanout peak | 116 MB | 46 MB | 38 MB | 38 MB | <= 1.25x Go | MISSED, 3.1x Go (was 3.8x) |

      Spawn is now thread-priced (975 us -> 52 us at 200 MB). The fanout misses are not tuned here: while
      `tasks_hold_resources` keeps any task that captures a descriptor a process, fanout (each task owns a socket)
      still runs as processes; stage 5 (lent descriptors, serve on threads) is where it moves.
    - A/B against main, `zt_ab_batch.py`, 16 benches: geomean 0.998x, worst grid 1.040x (437 MB peak equal), best
      pipeline 0.928x; peaks equal everywhere. Bar <= 1.01x met.
    - `verify.sh --mac`: bootstrap, native 425/425, no-opt 425/425, wasm 324/324, ok. Docker verify: golden
      425/425 native and no-opt, fuzz 5 x 200 with 0 mismatched; the only failure was the four rt.zt fingerprints,
      updated after the rebase (code 3138, labels 350: main's `ascii_case` plus the task and fd routines).

## 9. Stage 5 as built

1. **Lent descriptors without the share walk.** `rt.owned_fds` is 8 bytes per descriptor below 65536 (context block
   974,848 bytes, limit 1 MB): low 32 bits = the owner's spawn count when it opened the descriptor + 1 (0 = not
   owned), high 32 bits = the spawn count when its close was requested + 1 (0 = no close pending). The task block grew
   to 160 bytes: `TASK_SPAWNS` (+120), `TASK_SPAWN_INDEX` (+128, set by the parent before `clone`),
   `TASK_PENDING_CLOSES` (+136), `TASK_NOTIFY` (+144). `rt.close_owned`: a descriptor not owned by the calling task is
   borrowed, so the close only hides it (returns 0); an owned one (or one inherited by `main`) with a live child
   (TID word != 0) whose `opened <= spawn index < now` becomes pending (a second close gets EBADF); otherwise it is
   closed. `rt.fd_borrowed` scans the caller's task table; `rt.settle_closes` runs after `task_join` and in
   `task_stop` and closes the pending descriptors no live child borrows. This is fork's rule (a child holds every
   descriptor open at its spawn), so no walk is needed and the "SHARED stops the walk" problem of §8.6 does not
   arise. Limit: spawn counts are 32-bit.
2. **serve on threads.** `serve_threads` in lib/runtime.zt; `serve_forever` stays for macOS processes until stage 6;
   compiler/zontan.zt `runtime_for` picks the root (`SERVE_ON_THREADS` / `SERVE_ON_PROCESSES`). Deviation from §3.7,
   decided: one task per accepted connection, not persistent workers, at most `workers` running; while full only the
   notify pipe is polled. The serving thread accepts, spawns `connection_task(work, notify)` and calls `disown_fd`; the
   task starts with `own_fd`, so the connection closes when the task ends however it ends. `rt.task_end` writes its
   4-byte TID to `TASK_NOTIFY - 1` before closing owned descriptors; the serving thread reads the TIDs, reaps exactly
   those tasks (`serve_reap` = join + report) and writes abort reports to stderr. Stopping the serving task stops the
   connection tasks (lifetime rule). The death pipe and forked workers are gone on Linux. `expand_tasks` makes a
   program with `serve` a thread program even without `spawn`.
3. **TLS.** `conn.tls` has 3 words; slot 2 = the owner's `task_identity()` (context base on threads, `getpid` on
   processes; the `sys_getpid` intrinsic was renamed). Hooks and runtime glue check it before touching the session or
   the pending record; a borrower gets the old "cannot be used from another task" error. `Session.pid` removed.
4. **File.** A borrower's `write` goes straight to the descriptor (`write_fully`), its `close` is a no-op returning
   `Ok`. `task_spawn` flushes open files as the process `sys_fork` path did (tests/native/file_writers.zt needs the
   order). `Lines`/`Chunks` cannot be captured at all (checker E0247), so no stream check exists.
5. **exec in a task** aborts: "exec: a task cannot replace the program, which runs every task; call exec in main"
   (`running_task()` intrinsic).
6. **A `Task` captured by a sibling**: `task_wait_problem` already aborts ("was already waited for or stopped");
   tested in tests/net/lent_files.zt.
7. **Scalar and Unit results**: `rt.task_take_scalar` discards the task heap instead of adopting it, otherwise every
   served connection would add a region to the serving heap.
8. **Traces**: a nested task's snapshot appends the parent's `TASK_SITE` (tagged with bit 63) and the parent's
   snapshot, so traces show the whole spawn chain as fork did; `connection_task` uses a hidden site (-1).
   tests/net/serve.zt stderr is unchanged.
9. **Bug fixed on the way**: the `thunk_for` key `pair_key(pair_key(p, func), captures)` overflowed for any closure
   in the runtime program (p = 1); runtime.zt had none before `serve_threads`.
10. `tasks_hold_resources` (the stage 4 fallback) is deleted.
11. **Correction to §8.12**: fanout already ran on threads in stage 4 (its tasks capture only Ints), so the 1.9x CPU /
    3.1x peak there are thread numbers. Stage 5 does not move fanout; its peak is stage 8's job.
12. **Sandbox**: tests/capabilities/task_policy.zt, a task reading, writing, reading env, listening and running a
    program inside its grant and refused outside it; linux-arm64 (threads) and macOS (processes) print the same
    lines. `--sandbox` in a task stays covered by task_inherits.zt: the static gate (E0302) refuses `fs`, `net` and
    `process` in `main` under `--sandbox`, so only `env` can be tried there.
13. Tests: tests/net/lent.zt (a task closes a captured conn and the parent keeps using it; the parent closes while the
    task writes and the peer sees the data, then EOF), tests/net/lent_files.zt (sibling wait, borrowed `File` write,
    `exec` in a task).
14. **Checked (2026-11-24, on main b611da7).** Docker verify: golden 429/429 native and no-opt, fuzz 5 x 200 with 0
    mismatched; `verify.sh --mac`: native 428/428, no-opt 428/428, wasm 324/324; x86-64 golden 680/680 (task_policy
    has `.x64` expectations: the emulator has no Landlock, so `--allow-run` starts nothing, as in run_rules).
    - `resources.zt --runs 3 --scenarios server,fanout,spawn_heap` plus the http_server program (linux-arm64
      container). The server scenario runs once per call, so it was run three times; the machine was loaded during
      runs 2-3 (C fell from 378k to about 300k):

      | scenario | zt | C | Go | bar | result |
      |---|---|---|---|---|---|
      | server requests/s (3 runs) | 337k / 259k / 267k | 378k / 304k / 297k | 231k / 173k / 165k | >= best | MISSED, 0.85-0.90x C (was 0.70x) |
      | server p99 (3 runs) | 6.5 / 11.5 / 158.6 ms | 3.1 / 14.9 / 15.2 ms | 8.6 / 12.6 / 14.2 ms | <= 1.25x best | MISSED: 2.1x C in run 1; run 3's 158.6 ms is unexplained |
      | server idle | 0.2-0.4 MB | 0.3-0.6 MB | 0.9-1.2 MB | <= 10 MB | met (was 105 MB) |
      | server, 1000 idle connections | 114.5 MB | 43.8 MB | 22.9 MB | | 2.6x C, about 114 KB per connection task |
      | server cpu per request | 5.9-7.7 us | 4.9-6.5 us | 7.9-11.2 us | | 1.15-1.2x C |
      | http_server wall / cpu | 0.076 s / 0.252 s | 0.066 s / 0.188 s | 0.307 s / 0.832 s | measured | 1.16x / 1.34x C |
      | spawn + wait, 0 / 200 MB heap (wall) | 38 / 32 us | 44 / 36 us | 0 / 1 us | <= 1.25x C | met, 0.86x / 0.89x C |
      | fanout wall / cpu / peak | 0.10 s / 0.10 s / 118 MB | 0.09 s / 0.07 s / 47 MB | 0.11 s / 0.06 s / 38 MB | | unchanged (item 11) |

      Socket errors came and went in every language (C 682 and Rust 730 in run 1, zt 921 in run 2), so they are not
      counted against zt. The requests/s gap follows the CPU per request (1.15-1.2x C), which is the request path
      (`read_request` / `write_response`, goal-4 gap 1 http), not the thread model; the p99 bar and the memory of
      held connections stay open for stage 7.
    - A/B against main, `zt_ab_batch.py`, 16 benches: geomean 1.001x, worst grid 1.031x (stage 4: 1.040x, peak 437
      MB equal), best json_std 0.971x; peaks equal everywhere. Bar <= 1.01x met.
15. **Reap before accept (found after the rebase on 3eedf41).** tests/net/serve.zt lost the "boom" abort report about
    1 run in 25 on linux-arm64: `rt.task_end` writes the notify byte before the thread exits, so the serving thread
    often found the task not yet done, drained the byte and accepted the next connection; `main` then stopped the
    server before a later notify reaped the aborted task. A first fix (432684c) counted the drained bytes and spun
    with `poll` timeout 0 until that many tasks were done; it hung x86-64 about 1 run in 7: two tasks ended together,
    one sweep reaped both against one drained byte, `max(0, ...)` dropped the difference, and the second byte left the
    count at 1 with nothing to reap, so the server never accepted again (seen as an unaccepted "boom" connection
    with 4 bytes queued). Now each task writes its TID as the notify record (4 bytes, atomic on a pipe; at most
    `TASK_LIMIT` records fit in 16 KB), and the serving thread joins exactly the announced tasks before it accepts:
    no count, no spin, no sweep of every running task (`task_done` is gone). The record is written before the
    connection closes, so a client that saw the close cannot be accepted before the report is on stderr. 0 hangs and
    0 mismatches in 200 runs each on linux-arm64 and x86-64 (opt and no-opt).

## 10. Stage 6 as built

1. **macOS on threads.** `program.threads` no longer depends on the target: `expand_tasks` lowers every `spawn` /
   `wait` / `stop` to the thread runtime and sets `IrProgram.threads` when the program spawns or serves. The macOS
   runtime is the `asm.darwin` branches of compiler/threads.zt:
   - start: `start_darwin_thread` stores TID = context base >> 30 (fits the 4-byte serve notify record) and
     `TASK_CRITICAL = 1`, then calls the `darwin_thread_start` shim (compiler/rt.zt: `pthread_attr_setstack` on the
     cached 1 GB mapping above the context block and guard, `pthread_create(&TASK_THREAD, attr, in_child, base)`).
     `in_child` leaves the critical section first, so a stop that lands while libpthread still starts the thread (sp
     on the 1 GB boundary, where masking gives the next context) is only recorded and honoured in our code.
   - end: `stlr 0` to the TID word, `semaphore_signal(join_semaphore)`, `pthread_exit`.
   - wait: `semaphore_wait` while TID != 0 (KERN_ABORTED on a signal is retried), then `pthread_join` inside a
     critical section. `stop_record` joins before it discards.
   - stop: `pthread_kill(thread, SIGURG)` (SIGUSR1 until signals stage 1, [os-primitives](os-primitives.md) §1.3),
     resent after a 10 ms `semaphore_timedwait`; the handler rewrites `__pc` at `*(ucontext + 48) + 272`;
     `sigaction` with `SA_SIGINFO`; `task_self_trap()` cached in bss.
   - New words: `TASK_THREAD` (task block +152, block still 160 bytes), `rt.join_semaphore` (context word after
     `owned_fds`, kept across `reset_child_context`, created in `map_task_stack` for fresh stacks), `rt.mach_task`.
2. **Descriptors on macOS.** `sys_pipe` and the `sys_openat` of `beneath` register the descriptor they create
   (`owned_pipe_code`, `fd_enter` / `fd_owned`); without it a task's `close` only hid the descriptor and
   std.process `failure_word` hung. `connection_task_for` clears `O_NONBLOCK` on accepted sockets (macOS hands it on
   from the listener).
3. **The process runtime is deleted** on every target: compiler/tasks.zt keeps only the thread rewrite and the
   per-type `wait` helper (`encode_T` / `decode_T`, `spawn_T`, `TASK_FORK` / `TASK_FINISH` / `TASK_WAIT` /
   `TASK_STOP` / `TASK_INT_AT` / `TASK_SKIP` gone; 515 -> 164 lines); lib/runtime.zt loses `task_fork_pid`,
   `task_finish`, `task_wait_result`, `task_stop_pid`, `task_outcome`, `task_int_at`, `task_skip`,
   `leave_parent_tasks`, `serve_forever` and its workers; lib/native.zt loses `sys_fork`, `set_abort_fd` and
   `process_exit`; `rt.abort_fd` is gone (the abort routine writes to its constant descriptor), and `rt.stop_tasks`
   is a bare `ret` in programs that never spawn (their task table is always empty). Kept, against the §7 row:
   `float_from_bits` (the S7 math runtime uses it) and `task_slots` (the thread task table has the same layout and
   `task_wait_problem` reads it). `task_identity` is the context base on every program. `shared_test` follows
   `asm.threads` alone. [concurrency](../concurrency.md) now describes threads as the model and lists the six
   changes from the process model.
4. **Checked (2026-11-24, rebased on main 98f02c7).**
   - `verify.sh --mac`: native 432/432, no-opt 432/432, wasm 326/326. Docker verify (before and after the
     deletion): golden 433/433 native and no-opt, fuzz 5 x 200 with 0 mismatched. x86-64 golden 684/684.
     `zontan test compiler/rt.zt` 7/7 with new fingerprints (code 3138 -> 3113 words, labels 353 -> 351).
   - tests/net on macOS: 15/15 identical to the Linux expectations; serve, tasks, threads and lent 0/200 failures
     each after the deletion.
   - spawn + wait on macOS (host, not a container; bench/perf/spawn_heap, best of 7 runs of 2000 minus 0 spawns,
     clang -O2 C with `pthread_create` + join, load about 3.8):

     | heap | zt | C | ratio | bar |
     |---|---|---|---|---|
     | 0 MB | 9.1 us | 11.8 us | 0.77x | <= 1.25x C, met |
     | 200 MB | 8.8 us | 14.9 us | 0.59x | <= 1.25x C, met |

## 11. Stage 7 numbers

Measured 2026-11-25 on main 2bbafae, linux-arm64 container (`bench/perf/resources.zt`), machine load 2.8-4.4 (above
the quiet bar; ratios are indicative). The server ran three times; the other scenarios 3 runs, best.

1. **server** (1000 keep-alive connections, 2 cores):

   | run | zt req/s | C req/s | ratio | zt p99 ms | C p99 ms | zt cpu us/req | C cpu us/req |
   |---|---|---|---|---|---|---|---|
   | 1 | 327103 | 353565 | 0.93x | 50.88 (1 socket error) | 3.98 | 6.1 | 5.3 |
   | 2 | 295900 | 376552 | 0.79x | 13.15 | 3.31 | 6.7 | 4.9 |
   | 3 | 294818 | 346942 | 0.85x | 12.69 | 3.35 | 6.8 | 5.5 |

   Idle 0.2-0.5 MB (met), 1000 idle connections 114.3-114.5 MB (C 44 MB = 2.6x, Go 23 MB), peak 122 MB. Bars
   requests/s >= best and p99 <= 1.25x best MISSED (p99 3.8-4.0x C; the 2.1x of §9.14 did not reproduce).
2. **fanout**: wall 0.10 s, CPU 0.09 s (Go 0.07 s = 1.29x, 0.01 s resolution), peak 117 MB (Go 37 MB = 3.2x). CPU
   near the bar, peak MISSED: stage 8.
3. **spawn_heap**: 41 / 33 us at 0 MB (C 45 / 36 = 0.91x wall), 35 / 35 us at 200 MB (C 44 / 42 = 0.80x); peak 221 MB
   (C 188). Bar met. macOS: 0.77x / 0.59x (§10.4).
4. **burst**: 102 MB kept 1 s later (bar <= 10 MB MISSED; C 136, Go 133, Rust 2). It was 63 MB before D1: per-task
   heaps or the thread runtime changed the page reuse; not investigated.
5. **http_server**: wall 0.075 s = 1.14x C, CPU 0.259 s = 1.28x C (C static 0.202), peak 2.1 MB (C 1.6), binary
   360 KB (320 stripped).

What stays open: server requests/s and p99 (request path, gap 1), held-connection memory (114 KB per connection task),
fanout peak (stage 8), burst (new regression, to be profiled). Agent evals using tasks: see below.

6. **Agent evals with tasks** (`bench/results/run-d1s7-small.jsonl`, Small effort low, CLI agent, 2
   runs, tasks 022 and 023, the only ones with `serve` / `std.task`): zontan 4/4 passed, all on the first attempt,
   1.2 check calls; go 4/4. Output tokens Zontan / Go: 022 2.01x (10564 / 5250), 023 1.60x (8818 / 5512), together
   1.80x. Last recorded (goals.md, core SPEC eval): 022 1.63x, 023 1.56x. Pass rates are unchanged; 022 is above its
   old ratio with n=2 and one model, within the noise seen between runs of this harness. The thread model did not
   change what an agent writes: the SPEC and `zontan doc` topics for tasks and `serve` needed no edit.

## 12. Stage 8 as built

Commit cbe5f61 on branch d1s8 (from main 4bfc1d4).

1. **Where fanout's peak went** (1000 blocked tasks, cgroup `memory.stat` 2 s into a 3 s backend delay, linux-arm64
   container): anon 68 MB, page tables 21 MB, kernel stacks 16 MB, slab 14 MB = 121 MB. Rust's thread-per-GET:
   anon 4.5, page tables 4, kernel stacks 16, slab 14 = 39 MB. Per task (smaps + pagemap): two 64 MB regions
   (paged classes 32 KB = header page + 7 class pages; bump classes 8 KB), context block 20 KB (hot page, plus one
   page each for the task table count, the open-file count, the parent-frame snapshot and the task's `owned_fds`
   entry), stack 8 KB; page tables about 21 KB (a PMD table per 1 GB stack span, PTE tables for the context block,
   the stack top and each region).
2. **What changed** (compiler/rt.zt, compiler/threads.zt, compiler/arm64.zt):
   - Young page: a task starts young (`rt.young` = 1). Its first allocation maps its region and uses the region's
     first 64 KB as one page shared by every size class, paged and bump, until an allocation does not fit; then the
     task allocates as before (from base + 64 KB on). Page header fields moved from offsets 0-24 to 32-56 so this
     page shares its first OS page with the region's owner word and link. Its `PAGE_FREE` holds a mark (bit 0), so
     a free of a paged-class object there goes to the per-class loose list (`free_lists[c]`, unused for paged
     classes before); refill pops the loose list before avail pages, and adoption splices loose lists of every
     class. Emitted only in programs that can spawn; others keep the runtime they had (fingerprints moved only by
     the header offsets and the context size).
   - Context block: the task and open-file table counts are cleared only when non-zero (an untouched page stays
     untouched), the snapshot sits right after the hot words (`reserve_context_packed`).
   - Bug fix found by tests/net/young_heap.zt: adopting a task pushed its current page onto the waiter's avail list
     even with no free slots; the waiter's next free in that page pushed it again, and the next nested adopt walked
     a cycle forever (main hangs on the test; also hangs with young pages disabled and the fix removed, passes with
     the fix alone). Adoption now skips a current page with an empty free list; a later free lists it.
3. **After**: per task anon 20 KB (context 8 = hot page + `owned_fds` page, stack 8, heap 4), page tables 16.6 KB.
   `resources.zt --runs 3` (load 3.3-8.5):

   | scenario | zt | C | Go | Rust | bar | result |
   |---|---|---|---|---|---|---|
   | fanout peak | 66 MB (was 117) | 47 MB | 39 MB | 38 MB | <= 1.25x best | MISSED, 1.74x (was 3.1x) |
   | fanout cpu | 0.08 s (was 0.09) | 0.08 s | 0.08 s | 0.08 s | <= 1.25x best | met, 1.0x |
   | spawn + wait 0 / 200 MB (wall) | 40 / 37 us | 39 / 49 us | | 50 / 47 us | <= 1.25x C | met, 1.03x / 0.76x |
   | burst kept after 1 s | 102 MB | 136 | 177 | 2 | <= 10 MB | unchanged (§11.4) |

   A/B against main (`zt_ab_batch.py`, 16 benches, 5 runs): new/old 0.977-1.019, geomean 1.000x; peaks equal.
   Docker verify 434/434 native and no-opt, fuzz 5 x 200 0 mismatched; `--mac` 433/433 + wasm 326; x86-64 golden
   686/686. Loops: tests/net/tasks, serve, young_heap 200x each on linux-arm64 (Docker) and linux-x86-64 (amd64
   container), stdout equal to expected every run, no hang, 0 failures of 1200.
4. **Why the bar is out of reach in this layout**: kernel stacks + slab are about 30 KB per thread for any
   thread-per-task runtime, so 1.25x Rust (47.5 MB) leaves about 17 KB per task for anon and page tables. Page
   tables alone are 16 KB here: a PMD table per task because every stack span is 1 GB aligned (§3.1), separate PTE
   tables for the context block (low end of the span) and the stack top (high end), and one for the heap region.
   Rust spends about 4 KB. Reaching the bar needs a layout change: smaller spans than 1 GB with the context block
   and stack top in one 2 MB range, and a young heap that shares that range, or an `owned_fds` that is not
   indexed by descriptor number (4 KB per task). That reopens §3.1-3.2 (stage 1's addressing and `MAX_DEPTH`'s
   meaning in a task); it is a design question for a separate session, not part of stage 8.

## 13. wait copies the result (region leak fixed)

1. **The leak**: adoption kept every region a task ever touched. Nothing counted live objects per region or page,
   adoption never took the task's unused `page_region` / `heap` cursors, and the next task had its own heap, so the
   waiter never reused a grown task's freed memory. Peak RSS on main ca37646 (macOS, 1000 / 4000 rounds of
   spawn + wait): a 20-item List, a long Str, a struct and a Bytes result each 17.5 / 65.5 MB (16 KB per round); a
   task that builds 3000 strings and returns 3000 or 2 of them 179 / 902 MB (about 200 KB per round).
2. **Decision**: at `wait`, a generated move walk rebuilds the result in the waiter's heap, then the task's whole
   heap is discarded by the scalar path (`rt.task_take_scalar`: `forget_record`, `discard_record`). Nothing of a task
   survives `wait` except large blocks, which are moved. Rejected: copying only for young tasks (grown tasks still
   leak 200 KB per round), live counts per region (a cost on every alloc and free, and freeing a region needs every
   free list purged of its slots), retiring adopted regions with counts from the claim walk (one kept string of
   each result keeps its whole region, the task's garbage included). The copy costs at most what building the result
   did; the result exists twice until the discard.
3. **Move walk** (`gen_move_body`, x0 = object, x1 = child record, returns the new pointer; `walk_children` stores
   each child's new pointer back as the `Shared` copy walk does):
   - inline or static: unchanged.
   - owned by the waiter (a captured object the task returned, or a large block already moved): count + 1.
   - owned by neither (an ancestor's object): unchanged, stays borrowed.
   - owned by the child with mark bit 51: already copied, the new address is at `old + 8`; its count + 1.
   - owned by the child, class >= `LARGE_CLASS`: `rt.adopt_large` unlinks the block from the record's large list,
     links it into the waiter's, writes the waiter into the owner prefix and sets the header to `class << 56 | 1`
     (inside a critical section); then its children are walked in place.
   - owned by the child, smaller: `rt.clone`, set bit 51 in the old header and store the new address at `old + 8`
     (every object is >= 16 bytes, the old heap dies right after); then the new object's children are walked.
   Counts come out right by construction: a copy starts at 1 and gets + 1 per later reference. Under `--guard-heap`
   on Linux each copied original is uncounted (`uncount_discarded_guarded`), since the discard never frees it; on
   macOS the guard count already keeps freed objects, so a copy doubles a task result's guarded allocations there
   (p_struct, 3 objects per result, fills the 30,000 cap at 6000 rounds on macOS; Linux runs 12,000).
4. **Removed**: `emit_task_adopt`, `adopt_regions`, `adopt_pages`, `adopt_free_lists`, `adopt_large_blocks`,
   `splice_linked`; the `task_adopt` routine slot is now `adopt_large`. `link_large` and `unlink_large_for` are pub.
5. **Numbers** (macOS, peak RSS at 1000 / 4000 rounds, time per 1000 rounds):

   | probe | main ca37646 | move walk |
   |---|---|---|
   | List of 20 Int | 17.5 / 65.5 MB, 0.03 s | 1.5 / 1.5 MB, 0.03 s |
   | long Str | 17.5 / 65.5 MB | 1.5 / 1.6 MB |
   | struct | 17.5 / 65.5 MB | 1.5 / 1.5 MB |
   | Bytes | 17.5 / 65.5 MB | 1.5 / 1.5 MB |
   | builds 3000 Str, returns 3000 | 179 / 902 MB, 0.11 s | 3.1 / 3.6 MB (3.9 at 16,000), 0.12 s |
   | builds 3000 Str, returns 2 | 179 / 902 MB | 3.1 / 3.4 MB |
   | tests/leak/task_result_leak.zt | 344 / 1376 MB | 3.1 / 3.2 MB |

   `resources.zt --runs 3 --scenarios fanout,spawn_heap,burst` (linux-arm64, Docker):

   | scenario | zt | C | Go | Rust | bar | result |
   |---|---|---|---|---|---|---|
   | spawn + wait 0 / 200 MB (wall) | 37 / 30 us (was 40 / 37) | 42 / 32 us | | 48 / 42 us | <= 1.25x C | met, 0.88x / 0.94x |
   | fanout peak | 66 MB | 47 MB | 38 MB | 38 MB | <= 1.25x best | MISSED, 1.74x (unchanged) |
   | burst kept after 1 s | 102 MB | 136 | 176 | 2 | <= 10 MB | unchanged: no task in it, one heap keeps its pages |

   No region cache in the spawner is needed: `mmap` + `munmap` of a region per task does not show in spawn + wait.
6. **Verified**: `tools/leak_check.sh` 7/7 ok (task_result_leak LEAK on main); Docker verify ok (golden 770/770
   native and no-opt, wasm 350, fuzz 5 x 200 0 mismatched); `--mac` ok (777/0, no-opt 769/0, wasm 350/0); x86-64
   golden 1160/0; tests/net/tasks, serve, young_heap and the new task_results 200x each on linux-arm64 and
   linux-x86-64 (Docker), 0 of 1600 differ, plus 200x tasks, young_heap, task_results on macOS. task_results covers
   one object twice in a result, captured values of the waiter, a grandchild's result with an ancestor's objects,
   a 1.6 MB list of heap strings and a list holding one 1.2 MB row twice, enum variants, Bytes, Map, short Str.


## 14. Server p99 profile (2026-12-02)

The one profile session of the gate-5 row "Server p99, 1000 keep-alive" ([goals](../goals.md) Missed bars). Main
71563a9, linux-arm64 container (Colima, 6 vCPUs, kernel 6.8), machine load 2-4.6. Tool:
`zt-server-prof` (server on cores 0-1, wrk on 2-3 and the 1000-idle-connection warm phase as
`resources.zt` does; perf stat, record and sched; 10 s per run).

1. **Re-measure** (`resources.zt --scenarios server,kv_server`, one run): server zt 341k requests/s, p99 8.48 ms; C
   424k, 2.86 ms (2.97x). kv_server zt 317k, 8.67 ms; C 353k, 3.33 ms (2.6x); `zt_plain` 389k, 3.54 ms. With the tool,
   eight runs per side over the session: zt 319-343k, p99 7.8-9.7 ms; C 388-397k, 3.1-4.5 ms.
2. **Not a regression**: `server.zt` built by the compiler of 1350ca2 (that commit's `compiler/` and `lib/` built by
   today's compiler), three interleaved rounds: 318-360k, p99 7.35-7.65 ms, against main 320-338k, 7.85-9.67 ms. The
   2026-11-27 values (412k = 1.00x C, p99 5.29 ms) were a good run, not today's level of either compiler.
3. **Same system work per request** (`perf stat`): zt 0.87 `read` and 0.87 context switches, C 0.90 `read`, 0.90
   `write` and 0.90 switches (zt sends with `sendto`); neither calls `mmap`, `munmap`, `madvise` or `futex` or takes a
   page fault in the window. The listen backlog (128 against C's `SOMAXCONN`) is not it: 4096 changed nothing.
4. **Both saturate their two cores and both are fair** (`perf sched`, 1 s): server threads run 1823 ms (zt) and
   1691 ms (C) of 2000, idle 64 and 150 ms. Switch-ins per thread in that second: zt min 219, median 250, max 269; C
   277, 314, 342. No connection starves on either side.
5. **CPU per request** zt 5.95-6.3 us, C 4.9-5.1 us: user 1.2-1.44 against 0.45-0.5 us (2.7x), system 4.7-4.9
   against 4.5-4.6 us. At 100 connections both user times fall by the same factor (zt 0.87-0.91, C 0.32-0.33 us), so
   the extra is instructions in the runtime's HTTP path, not the locality of 1000 task heaps. `perf record` (user
   about 18% of the server): `runtime.first_request_line` 8% (two loads of the `Result` that `next_line` returns),
   `rt.alloc_class` 2.3%, `runtime.conn_chunk` 1.7%, `runtime.request_line` 1.7%, `rt.free` 1.5%,
   `runtime.net_write_result` 1.4%. Per request the path allocates a 4 KB buffer, a header map of lowered names, a
   `Result` per line and a list of response lines that it joins.
6. **The load generator saturates on C only.** wrk on two cores uses 1.99 cores against C (391k, wrk-bound) and 1.87
   against zt (332k, server-bound). wrk starts a request's clock at its write, so the part of each closed-loop cycle
   between a response and the next write is not in the sample; when wrk is the bottleneck the queueing sits there.
   C's p50 (1.25-1.42 ms) is half its closed-loop mean (1000 / 391k = 2.56 ms). With wrk on four cores (2.2-2.5 used,
   neither side wrk-bound): C p50 2.75 ms against zt 3.19-3.25 (1.17x), p75 1.18x, p90 1.12x, requests/s 0.83x, the
   CPU ratio; p99 was VM noise on both sides (C 17 and 110 ms, zt 12 and 141 ms).
7. **Result: accepted, no fix.** In this closed loop latency follows CPU per request (mean = connections /
   requests/s); zt's HTTP path costs about 0.85 us more user time per request (1.2x total CPU), and the two-core wrk
   hides C's queueing, which turns 1.2x into 2-3x at p99. Lever if the row is reopened: fewer allocations in
   `read_request` and `write_response` (one buffer per connection, header lookup without lowered copies, lines
   without a heap `Result`). A p99 bar that measures the server needs one offered load for every side (an open-loop
   generator) or an unsaturated wrk.

## Sources read and not opened

Read: this repository (SPEC, direction §6.4-§6.5, concurrency.md, sandbox.md, its compiler and runtime code) and probes
written for the note (`bench/perf/limits/d1`, §1). No specification, paper or manual is named as read; `clone` and futex
use (§3.1), the signal-frame offsets (§3.9) and the libSystem calls (§4, "public API only") carry no record of the
document read. Named as prior art with no record of what was read of each: Lean 4 and Koka for atomic reference counts
on shared objects (§2 table, rejected) and Go for green threads (§2 (c)). Measured as black boxes: glibc
`pthread_create` (§1), C, Go, Rust and C++ servers and fanout programs (§1, §2, §5, §9-§12), with `wrk`. No record of
what was not opened. Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the
note kept no reading list.
