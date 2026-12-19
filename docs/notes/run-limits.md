# Note: memory and CPU limits for a run

Status: APPROVED by the user 2026-12-03, all six points of §12 as written; stages 1 to 4 all before 0.1.
Stages 1 to 4 are done and merged: CPU time and flags, heap (§9.1), stacks (§9.2), docs (capabilities §4.9,
`zontan doc tooling`, process.md §2, goals.md). Opened by the safety review
of 2026-12-02, weak point 2: nothing bounds what a program takes from the machine, under a policy or without one.
The user picked this item on 2026-12-03 for before 0.1.

The flag names, the manifest lines and the two messages are public from the first build, so this note comes first.

## Decisions at a glance

| Question | Decision |
|---|---|
| Flags | `--max-memory=<size>` and `--max-cpu-time=<seconds>` on `zontan run`, `test` and `build`, in any order with the policy flags (§3) |
| Tied to `--sandbox` | no: a limit does not turn the policy on, and a policy does not need a limit (§3) |
| Built programs | `build` embeds the limits in `zontan.manifest`; the binary always enforces them and nothing at run time loosens them, as for the policy (§3) |
| What `--max-memory` counts | memory the runtime hands to the program: heap pages, bump ranges, large blocks and stacks, of every task together, counted by the runtime in 64 KB steps (§4) |
| Not counted | the binary image and its static data, kernel memory used for the program (socket buffers, page tables, threads), child programs (§4.5) |
| Who enforces memory | the runtime's own count, on every target. No OS mechanism can: §1 measures it |
| At the memory limit | the heap that asked first gives back what it holds free, then the task aborts with `out of memory: over --max-memory=256m` at the allocation or the call that needed the memory (§5) |
| Tasks | one budget for the process. A task that hits the limit ends alone, like every abort; its heap and stack go back to the budget (§5) |
| CPU | `RLIMIT_CPU` set at start to the CPU already used plus the limit; at the limit one line `zontan: stopped: over --max-cpu-time=10` on stderr and exit code 1 (§6) |
| Child programs (`--allow-run`) | memory: not bound. CPU: each started process inherits the limit as its own budget. A cgroup is the tool for a tree (§7) |
| Cost without a flag | none: the image is byte-identical to today's (§9) |
| wasm, web | a usage error, like the policy flags |
| Not in this note | wall-clock time, disk space, descriptor count, task count, output volume (§11) |

## 1. Measurements (2026-12-03)

Machines: macOS 26.7.3 arm64 (M4 Pro, 16 KB pages); Ubuntu 26.04 x86-64, kernel 7.0.0-44 (4 KB
pages). Zontan from main eb3300c. Probe programs: `hello` prints one line; `big` doubles a `Str` 26 times to
512 MiB; `tasks` spawns 1,000 tasks and waits for them; `stack` recurses 9,000 deep in a function with 1,500 live
`Int` locals and allocates nothing.

What programs take today:

| program | Linux peak RSS | macOS peak RSS |
|---|---|---|
| `hello` | 0.4 MB | 1.3 MB |
| `big` | 787 MB | not run |
| `tasks` | 12 MB | 100 MB (footprint 133 MB) |
| `stack` | 458 MB | 544 MB |

`stack` is the number that decides §4: one task reaches about 0.5 GB of stack without one heap allocation. A
frame over 16 KB is checked against the task's 1 GB stack mapping (`check_stack_room` in `compiler/codegen.zt`),
and the mapping leaves about 600 MB for frames.

What the OS offers:

| mechanism | Linux | macOS |
|---|---|---|
| `RLIMIT_AS` (`ulimit -v`) at 1 GiB and 2 GiB | every Zontan program, `hello` included, dies at start with SIGSEGV: the start maps 2 GB to align the 1 GB stack | `setrlimit` fails with `EINVAL` for 256 MiB, 8 GiB and 64 GiB |
| `RLIMIT_AS` at 4 GiB | `hello` runs; `big` runs and holds 787 MB; `tasks` aborts with `cannot start a task: Cannot allocate memory (os error 12)` | 1 TiB is the smallest value tried that is accepted; it bounds address space only |
| `RLIMIT_DATA` | counts mapped bytes, so the same 64 MB regions and 1 GB stacks | `EINVAL` below 1 TiB, as `RLIMIT_AS` |
| `RLIMIT_RSS` | no effect on current kernels (setrlimit(2); not run) | the same constant as `RLIMIT_AS` |
| cgroup v2 `memory.max` | `systemd-run --user --scope -p MemoryMax=128M` works on this host: `stack` is killed by signal 9 at 130 MB, no message, no location. The session's own cgroup is owned by root, so a program cannot set this for itself | none |
| `RLIMIT_CPU`, soft 1 s, hard 2 s | SIGXCPU after 0.99 s of user CPU; a forked child inherits it | the same |

So `docs/capabilities.md` §1 is wrong today where it says the OS has the mechanism for memory: `ulimit -v` cannot
be used with a Zontan program at all, and on macOS there is no mechanism. A cgroup works where the runner has
systemd and gives a kill without a message. CPU is the opposite case: the kernel's limit works on both systems.

## 2. What the limit is for

The runner of [capabilities](../capabilities.md) §1 runs a program an agent wrote. Two cases:

- **The accident.** A loop that grows a list or a `Str` without end. Today the machine swaps until the kernel
  kills something (exit 137 in the review's probe, after many GB). With a limit the task aborts with a location,
  which an agent can act on.
- **The hostile program.** It takes memory in whatever form is not counted. `stack` above shows that a count of
  heap bytes alone bounds nothing: 0.5 GB per task, and a task may run 4,096 tasks.

The claim after this work: under `--max-memory=N`, the heap and stack memory of the program never passes N, on
every native target, and the program learns it by an abort, not by a kill. The claim is not "the process's
resident memory never passes N": §4.5 lists what lies outside and measures it.

## 3. Flags, manifest, visibility

```
zontan run   [<policy>] [--max-memory=<size>] [--max-cpu-time=<seconds>] [--no-opt] <file> [args...]
zontan test  (the same flags) <file> [--json]
zontan build (the same flags) <file> [-o <out>] [--target ...]
```

- `<size>` is a whole number followed by `k`, `m` or `g` (either case): KiB, MiB, GiB. A number without a unit
  is a usage error that names the three forms: Docker reads it as bytes and Node as megabytes, so a guess would
  be wrong for half the writers. The smallest value is `1m`. The value is rounded down to a multiple of 64 KB.
- `<seconds>` is a whole number from 1, with an optional `s`.
- Each flag may be given once; a second one is a usage error (exit 2), as a malformed value is.
- Why `--max-cpu-time` and not `--max-cpu`: Docker's `--cpus` and systemd's `CPUQuota` are a share of cores, so
  `--max-cpu=2` reads as two cores.
- Why not part of the policy: a limit takes nothing away that the program could name (no file, host or variable),
  it needs no static gate, and a developer wants it without a sandbox (a runaway test on a laptop). A policy
  without a limit keeps today's meaning.
- With `--target wasm` or `--target web`, and with `--guard-heap`, a limit flag is a usage error: the wasm engine
  and the guard heap have their own allocators.
- Manifest: two more lines after the policy lines, values as the runner wrote them: `max-memory 256m`,
  `max-cpu-time 10`. The header stays `zontan-manifest 1`: no released reader exists, and a reader that skips the
  lines shows fewer bounds than are enforced, never more.
- `zontan effects <binary>` prints one more line when a limit is set, `limits --max-memory=256m
  --max-cpu-time=10`; `--json` gains `"limits": null` or the list of flags.
- `zontan test`: each test runs in its own process (`spawn_test`), so each test has the whole budget.
- `zontan run` compiles in the same process and then replaces it with the program; the limits start with the
  program (§6 says how CPU already used is left out).

## 4. What `--max-memory` counts

One process-wide word, `charged`, changed only by an atomic add (`atomic_add` in `compiler/arm64.zt`, which
`--guard-heap` already uses for its counters). Memory is charged when the runtime takes it for use and
uncharged when the runtime gives it back to the system. Every such point is a slow path today; no instruction is
added to `alloc` or `free` of an object.

### 4.1 Heap

| what | charged | uncharged |
|---|---|---|
| a 64 KB page of the small classes (16 B to 1 KB) | `carve_page`, also when it reuses a released page | `trim` releases the page |
| the young page of a task heap | when the task heap is set up | with the heap |
| bump ranges of the mid-size classes (1.25 KB to 1 MB) | when the bump limit moves: in 1 MB steps, or the request rounded up to 64 KB when larger. macOS moves the limit this way today (`grow`); under a limit Linux does the same instead of taking the whole range at once | `trim` releases the granules of a hole |
| a large block (1 MB and more) | its mapped size, before the `mmap` | when it is unmapped; a block in the large cache stays charged |
| growing a large block in place | the added bytes | |
| a region mapped by a D2 worker through the arena | as above, under the same word | |
| a whole task heap | | `discard_record`: the heap's own total (one new heap word, kept beside the count) is taken off at once |

A heap adopted at `wait` moves its total to the waiter's heap; `charged` does not change.

Free slots inside a charged page and freed mid-size blocks on their lists stay charged: they are resident. That
is the difference from a count of live object bytes, and it is why the limit runs `trim` before it gives up (§5).

A large block is charged by its mapped size, not by the bytes the program has written into it, and `Str` concat
keeps twice the needed capacity: a 16 MB `Str` built by doubling is charged about 52 MB while 27 MB is resident.

### 4.2 Stacks

The stack of each task is charged as it grows, in 64 KB steps, and uncharged when the task ends. A task's stack
never shrinks while the task runs, so main's deepest recursion stays charged for the rest of the run.

**Built as:** a shifted depth counter with a requirement computed from depth, in images with `--max-memory` only.
Without the flag the images are byte-identical to main.

- Every function already starts with `cmp x28, #12288; b.hs overflow` (`check_depth`), where `x28` is the call
  depth counter. Under a limit the branch goes to a stub, `rt.depth_step`, which takes `LEVELS_PER_GRANT` (8)
  levels at once: it lowers `x28` and the span's shift word `B` by that step and calls `rt.stack_grow`. The next
  8 calls pass the check with no work. The real depth is `x28 - B - (12288 - DEPTH_BASE)`.
- `rt.stack_grow` keeps one number per span, `STACK_REQUIRED`: the bytes from the top of the span the charge must
  cover. It is `max(REQUIRED + step * L, bytes used by sp + 8 KB reserve + the levels not yet seen * L)`, with
  `L = 6 KB` per level (`LEVEL_BYTES`). When REQUIRED passes the charged size it charges in 64 KB steps; a refused
  charge runs `trim` once, then aborts (§5). While aborting, grants are not charged, so the abort itself can run.
- A frame over `CHARGED_FRAME_BYTES` (2048) calls `rt.stack_grow` in its prologue with its own size plus 8 KB, so
  one deep frame is charged at once and not as a number of levels.
- Per-span words: `STACK_CHARGED` 32, `STACK_ABORTING` 40, `STACK_SHIFT` 48, `STACK_REQUIRED` 56.

**Why not the first two designs.**

- *Check `sp` against a low mark at every 16th depth* (first prototype): a frame over 1 KB needs the slow path,
  and the hot functions of the goal-4 programs have 1-2 KB frames (json `parse_value` 1,776 B, ledger `apply`
  1,872 B, http `next_line` 1,152 B, crypto `aes_ctr_xor`). It failed the time bar.
- *Shifted depth alone*: `x28` stays lowered after returns, so it is a high-water mark in depth and not in
  bytes. Deep recursion with tiny frames, a return, then recursion with frames just under the threshold: no
  trigger, and the stack is far below the charge. So the trigger charges by depth, and REQUIRED is what the
  charge must cover; every observation of `sp` plus the levels still to come is a lower bound for it.

**Constants.** T = 2,048 so that the 1-2 KB hot frames take no prologue call; N = 8 so that the first grant
(8 * 6 KB) fits the 64 KB the task is charged at start; L = 6 KB is `FRAMES_PER_LEVEL` (3) frames of T: a level is
the charge for the frames the counter does not see one by one. The price is an overcharge of up to L per level of depth reached: 10,000 levels
cost 60 MB charged against about 10 MB resident. The charge is an upper bound (§4.4), not a measure.

**Foreign entries.** The depth counter is per span (a task, or a Shared record), and some code enters a span from
outside: `Shared` enter, a waiter that receives a delivery, a D2 unit run by a worker, a closure called by the
runtime (`rt map`, sort comparator, which use `check_depth_ceiling`). Each entry starts an empty span:
`start_empty_span` sets the shift and REQUIRED to 0. `deliver` saves the shift and REQUIRED in its own frame
(`DELIVER_SHIFT` 24, `DELIVER_REQUIRED` 32) and restores them; `run_unit` pushes 32 bytes (critical, B, REQUIRED) under a limit and restores
them on every exit, the abandon path included. The soundness rule: restore only when the nested frames are gone,
reset only on an empty span; a missed restore can only overcharge. Before this was found (fdf3201), each entry
kept the span's REQUIRED and its first `depth_step` added 48 KB for good: 3 tasks of 100,000 `Shared` changes
charged 14.7 GB, and `busy_owner` aborted under `--max-memory=64g`. `tests/capabilities/memory_reentry` is the
golden (5,000 changes from a task, 300 parallel maps, 64m). Its maps part does not fail on the old code by
output, since a refused D2 unit falls back silently; its evidence is the charged high mark (178 MB before, 1.3 MB
after).

A task is charged its first 64 KB of stack when it starts and its whole stack charge goes back when it ends. A
cached stack mapping keeps at most its first 64 KB resident: the part beyond is given back with `madvise` before
the mapping enters the cache.

### 4.3 What a task costs

A task that does nothing is charged about 66 KB: its first stack step of 64 KB and a small remainder. Measured on
Linux arm64 with `idle` (n tasks that sleep 300 ms): 1,000 tasks, charged high mark 67.0 MB, peak RSS 7.7 MB
(plain build 7.8 MB); 4,000 tasks, 263.7 MB charged, peak RSS 32.0 MB (plain 31.9 MB). Resident is about 8 KB
per task, so the charge runs about 8 times ahead of what an idle task holds. A server holding 1,000 idle
connections is charged about 67 MB before any work, and 4,000 about 264 MB: the runner sets the limit with that
in mind. §12 point 3 and §13 were approved with 128 KB; the measured figure is half of that.

### 4.4 The count is an upper bound

For every program, at every moment: resident heap and stack memory <= `charged`. The steps (64 KB pages, 1 MB
bump steps, whole large blocks) are charged before they are touched, so `charged` runs ahead of the resident
size by the untouched part of the last step of each kind in each heap.

**macOS exception, measured in stage 2.** When many threads touch fresh pages right after pages touched by many
threads were unmapped, the kernel's peak counters (`ru_maxrss`, footprint peak) show for a moment up to about
twice the memory the process holds. The current footprint afterwards is right.

- The runtime's count is right: an interposer on `mmap`, `munmap` and `madvise` shows that the probe
  (`range(0, n).map(fn(j) { j })` twice, n = 2,000,000) maps one 16 MB block at a time, the charged high mark.
- It needs D2 workers: the probe peaks at 32-33 MB by default and 17.6 MB with `ZONTAN_CPUS=1`.
- Plain C does the same: 12 threads fill a fresh 64 MB mapping, unmap it, and fill a new one; the footprint peak
  is 89-119 MB, and 117-167 MB over 30 rounds. One thread in either round: no excess.
- No release form avoids it (`MADV_FREE_REUSABLE`, `MADV_DONTNEED`, `MADV_FREE`, `MAP_FIXED` over the mapping
  before `munmap`). A `getrusage` or a 100 us sleep after the `munmap` removes it in C, not in the Zontan probe,
  where only 300 ms of idle does. Whether the pages are physically held or only counted could not be told apart.

It is the kernel's, outside the count, like the image baseline of §4.5. The macOS row of the bound bar is run with
`ZONTAN_CPUS=1` (`ZONTAN_CPUS=1 sh tools/limits_bound.sh`); the D2 arena paths are checked by the Linux rows.

### 4.5 Not counted

| what | size | why outside |
|---|---|---|
| the image, its static data, the runtime's tables | `hello` peaks at 0.4 MB on Linux and 1.3 MB on macOS | fixed by the build, not by what the program does |
| the context block of each task and what the kernel keeps per thread | measured in stage 3 (§4.3); [d1-threads](d1-threads.md) §5 puts a blocked thread near 37 KB with its kernel memory | bounded by the task count, which the 66 KB charge per task bounds (§4.3); peak RSS of 4,000 idle tasks is 8 KB per task, with the kernel's thread memory |
| kernel memory for the program's sockets, pipes and files | bounded by the descriptor limit of the process | only the kernel can count it |
| child programs | unbounded (§7) | another process |

A runner that needs the resident size of the whole tree bounded, kernel memory included, still needs a cgroup.
The docs say so.

## 5. At the memory limit

A charge that would pass the limit is not made. The heap that asked runs `trim` at once (empty pages, the large
cache, mid-size holes: the same routine the idle waits call), then tries the charge again. Other tasks' heaps
are not touched: only the owner thread may trim a heap.

If the second try fails, the task aborts:

```
big.zt:8:16: out of memory: over --max-memory=256m
```

- The report has the shape of today's `out of memory: allocation too large`: same site text, the limit as the
  detail, the location of the allocation; for a stack charge, the location of the call.
- It is an abort like any other ([concurrency](../concurrency.md)): in a task it ends that task, `wait` returns
  the report as its `Err`, the task's heap and stack are uncharged; in `main` the program exits with 1.
- A request larger than the whole limit fails before any `mmap`. This is the review's 16 GiB `Str`.
- The task that aborts is the one that asked, which need not be the one that holds the most.
- A D2 worker that fails its charge inside the arena leaves the arena lock before the abort is raised; the
  refused `mmap` paths of today end in a trap (`trap_if_negative`) and are not a model for this.
- A `mmap` the kernel refuses stays a trap. Making it an abort is separate work.

**Measured deviation (stage 2).** The abort has no innermost `file:line:col`: the runtime calls that allocate are
not return sites, as for today's `allocation too large`. The outer callers appear as `called from` lines; in
`main` with no outer call, stderr is exactly `out of memory: over --max-memory=16m`. A later fix may add return
sites for allocating runtime calls under a limit.

The same cause makes the optimized build lose `called from` lines when the allocating call sits in an inlined
function: `memory_tasks` showed one line optimized and two with `--no-opt`. This is older than the limit: on main,
a too large `range` in an inlined function reports no caller lines at all. It breaks the one-line-per-call rule of
[optimizations](../optimizations.md) and is open; `memory_tasks` prints only the first line of the report.

## 6. CPU time

At start, before the sandbox layer is applied, the runtime reads the CPU time the process has used
(`getrusage`), rounds it up to a second and sets `RLIMIT_CPU`: soft limit = used + N, hard limit = soft + 1.
`zontan run` compiles in the same process before the program starts, and the kernel counts from the start of the
process; without the offset a slow compile would eat the program's budget.

- The kernel counts all threads of the process together: eight busy tasks use a budget of 10 s in 1.25 s.
- At the soft limit the kernel sends SIGXCPU. The handler writes `zontan: stopped: over --max-cpu-time=10` to
  stderr and ends the process with exit code 1. It calls only `write` and `exit_group`.
- Output a task still holds in its stdout buffer is lost, as with a kill: a signal handler cannot flush a buffer
  another thread may be writing.
- At the hard limit, one second later, the kernel kills the process. That is the backstop when the handler
  cannot run.
- No location: the program is wherever it was.

Why not a timer (`setitimer(ITIMER_PROF)`) or a watcher thread: both need runtime code that the kernel already
has, and neither has the hard limit behind it.

## 7. Child programs

| | memory | CPU |
|---|---|---|
| the program and its tasks | bound (§4) | bound (§6) |
| a program started with `run` under `--allow-run` | not bound | inherits `RLIMIT_CPU`: its own budget of at least N seconds |
| what that program starts | not bound | each process again its own budget |

A granted `sh` can start processes without end, each within its budget, so the tree has no total. Capabilities §4.6 already tells the runner to grant a program only when it would run that program itself with
arguments the program chooses; the same rule now covers resources. No memory rlimit is passed to children: `RLIMIT_AS` at the size of a memory limit stops a Go or a
JVM program at start, as it stops a Zontan one (§1), and macOS refuses the value.

The docs will say: with `--allow-run`, the limits bind the Zontan program only; bound the tree with a cgroup.

## 8. Alternatives not chosen

| Option | Why not |
|---|---|
| `RLIMIT_AS` or `RLIMIT_DATA` set by the runtime | §1: kills every program at start on Linux below 4 GiB, bounds nothing above it, `EINVAL` on macOS |
| a cgroup made by the runtime | the process cannot write its own cgroup (§1); nothing on macOS; a kill, not an abort |
| reading the resident size from the kernel at each slow path | memory is handed out before it is touched: a 16 GiB block is mapped while the resident size is still small and then filled with no further event; a deep recursion has no event at all |
| counting live object bytes in `alloc` and `free` | instructions on the hottest path (the page count of [burst-memory](burst-memory.md) §4 cost up to 3% for three), a counter per thread with batches to a shared one, and it misses free slots that are still resident |
| charging a fixed stack allowance per task | sound only with the allowance as the stack's size: a task that recurses deeper would abort under a limit and run without one |
| charging stacks from a SIGSEGV handler over a protected stack | no cost per call, but a system call that writes into an uncharged part of the stack returns `EFAULT` instead of faulting, and it needs an alternate signal stack per thread on three targets |
| heap only, stacks left out | §1: 0.5 GB per task from `stack` |
| limits read from the environment at run time | the program's runner is not always the binary's builder, but an environment variable can be unset by whoever starts the binary; the manifest is what `zontan effects` shows |

## 9. Bars

| what | how | bar |
|---|---|---|
| no flag | build the goal-4 programs and the compiler on the branch and on main | images byte-identical |
| `big` under `--max-memory=256m` | Linux x86-64, Linux arm64, macOS | the abort of §5, exit 1; peak RSS <= 256 MiB + 2 MiB |
| `stack` under `--max-memory=64m` | the same | the abort of §5 at the call; peak RSS <= 64 MiB + 2 MiB |
| a task that passes the limit | a test in `tests/` | `wait` returns the report; the program goes on and a second task of the same size runs |
| the count is an upper bound (§4.4) | golden and fuzz programs built with `--max-memory=64g`; the harness reads peak RSS (`VmHWM`, `/usr/bin/time -l`) and the final `charged` high mark, which the runtime prints under a test-only environment switch | peak RSS <= high mark + 2 MiB (slack 2048 KB in the harness), on every program |
| time with `--max-memory` | `zt_ab_batch.py`, flag against no flag, best of 5, default and `ZONTAN_CPUS=1` | goal-4 time geomean <= 1.01x, no program over 1.03x |
| spawn and wait, server, kv_server with `--max-memory` | `resources.zt` | us per spawn <= 1.05x; requests/s >= 0.98x |
| `--max-cpu-time=1` on a busy loop | all three targets | the line of §6, exit 1, between 1 and 2 s of CPU |
| `--max-cpu-time=2` on eight busy tasks | the same | stopped after 2 s of CPU summed over the tasks |
| `zontan effects` | `tests/capabilities/` | the `limits` line and the JSON field |

### 9.1 Stage 2 results (2026-12-03)

Heap only. Compiler at 1337afa. Linux arm64 is Docker on the M4 Pro (6 CPUs), x86-64 the Ubuntu host.

| bar | result |
|---|---|
| no flag, images byte-identical | met: `nbody`, `task_policy`, `effects_mixed` and `build --test compiler/rt.zt` on linux-arm64, linux-x86-64, macos-arm64 |
| `big` under `--max-memory=256m` | met: the abort, exit 1; peak RSS 98.9 MB Linux arm64, 98.9 MB x86-64, 102.7 MB macOS; charged high mark 203 MB |
| a task that passes the limit | met: `memory_tasks` |
| count is an upper bound (`tools/limits_bound.sh`) | heap met; every program over is deep recursion, which is stack and belongs to stage 3 (§9.2). Linux arm64: 395 within, 3 over. Ubuntu x86-64: 395 within, 3 over. macOS, `ZONTAN_CPUS=1`, 20 fuzz cases: 312 within, 6 over (§4.4) |
| time with the flag, `zt_ab_batch.py`, Linux arm64, best of 5 | met: default geomean 0.997x, max 1.021x (`word_freq`, `json`; `fannkuch` 1.018x); `ZONTAN_CPUS=1` geomean 0.998x, max 1.011x |
| us per spawn with the flag (`micro/spawn`, `spawn_heap`, n = 200,000) | met: `spawn` 1.013x and 0.956x, `spawn_heap` 1.012x and 1.004x |
| requests/s with the flag (`--max-memory=64g`, 1,000 connections, 10 s runs, Linux arm64) | met: `server` median 309.1k against 305.9k, 1.01x (6 alternating rounds, 0.99-1.04x); `kv_server` median pair 1.01x (3 rounds, 0.99-1.11x) |

### 9.2 Stage 3 results (2026-12-03)

Stacks. Compiler at fdf3201 (WIP chain over 81bdc4f). Linux arm64 is Docker on the M4 Pro (6 CPUs).

| bar | result |
|---|---|
| no flag, images byte-identical | met: `nbody`, `task_policy`, `effects_mixed`, `build --test compiler/rt.zt` on linux-arm64, linux-x86-64, macos-arm64 (12 of 12, re-checked after fdf3201) |
| `stack` under `--max-memory=64m` | met: abort at the call (`out of memory: over --max-memory=64m`), exit 1; peak RSS 46.7 MB macOS, 30.8 MB Linux arm64, 31.1 MB Linux x86-64 (a second x86-64 host, bar 66 MB) |
| re-descent (`tests/native/stack_redescent.zt`, 928 B frames) | sound: peak RSS 9.8 MB, charged high mark 55.4 MB (9,000 levels of 6 KB: the overcharge of §4.2) |
| count is an upper bound | met: Linux arm64 399 within, 0 over (the 3 deep recursions of §9.1 now within); Linux x86-64 (a second x86-64 host) 399 within, 0 over; macOS, `ZONTAN_CPUS=1`, 20 fuzz cases: 319 within, 0 over |
| time with the flag, Linux arm64, best of 5 | met: default geomean 0.9965x, max 1.015x (`report`, `stats`); `ZONTAN_CPUS=1` geomean 0.9999x, max 1.017x (`spectral_norm`) |
| us per spawn | met: `spawn` 0.997x, `spawn_heap` (64 MB heap, 100,000 spawns) 1.000x |
| requests/s, 1,000 connections, 10 s, 3 alternating rounds | met: `server` median 317.1k against 317.3k (0.999x; pairs 1.04, 0.95, 1.00); `kv_server` median 285.1k against 290.4k (0.982x; pairs 1.00, 0.98, 1.00). The kv bar of 0.98x holds by 0.002: noise is wider than that |
| per-task figures | §4.3 |

Costs left: the first descent of each task (one `depth_step` per 8 levels) and a prologue charge for frames over
2 KB (`nbody` `advance` 10,480 B, `energy` 3,952 B; `tokenize` `scan` 2,272 B, `generate` 2,560 B; `json`).
None moved a time row by more than noise.

Found on the way: a foreign entry kept the span's STACK_REQUIRED (fdf3201, §4.2); `memory_stack` depths lowered
to 397 because 997 levels of 6 KB pass 4 MB, expected file unchanged; golden `tests/capabilities/memory_reentry`.

Verify: Docker arm64 `tools/verify.sh` ok (native and `--no-opt` golden 949/0, wasm 426/0, fuzz 5 seeds 0 mismatched);
`--mac` ok (native 958/0, `--no-opt` 949/0, wasm 426/0).

x86-64 (a second x86-64 host, 12 cores; the usual verify box did not answer): the first run failed 15 limit cases, because
the x86-64 translator cannot model flags that return from a call and the stubs branched on `b.hs` after `bl`
(`condition 2 after flags of kind 0`). `rt.depth_step` and `rt.stack_grow` now return their status in `x9` (0 granted,
1 overflow, 2 refused). After that: `memory_stack` byte-identical to the expected file on x86-64, and the Ubuntu
verify fails only `tests/compress/sweep` (host-only, needs a newer Go than the 1.18 on that host; no relation to
limits); fuzz 5 seeds 0 mismatched, wasm 426/0.

Re-verified on 47f678a6 (after the status change in `x9`): Docker verify ok, `--mac` verify ok, x86-64 bound and
`stack` rows above. The time bar was measured before that change (flags to `cbz`, same instruction count in the stub;
re-measure only if a rerun looks off). Nothing open for stage 3 except the merge.

## 10. Stages

| Stage | Content | Files | Model, effort |
|---|---|---|---|
| 1 | Flags, usage errors, manifest lines, `zontan effects`, the usage text; `--max-cpu-time` whole (§6) with its tests | `compiler/zontan.zt`, `lib/runtime.zt`, `compiler/rt.zt` (SIGXCPU handler, start), `tests/capabilities/` | large, high |
| 2 | `--max-memory` for the heap (§4.1, §5): `charged`, the per-heap total, the hooks, trim-then-abort, task discard and adoption, D2 arena; `big`, the task test, the upper-bound harness; time and server bars | `compiler/rt.zt`, `compiler/threads.zt`, `compiler/codegen.zt`, `tools/` | large, high |
| 3 | Stacks (§4.2): shifted depth counter with a depth-based requirement (the every-16th check failed the time bar), the 2 KB frame threshold, foreign entries, stack release at task end; `stack` bar, the per-task figures of §4.3 and §4.5; the fallback only if a bar fails | `compiler/codegen.zt`, `compiler/rt.zt`, `compiler/threads.zt` | large, high |
| 4 | Docs: capabilities §1 (the out-of-scope bullet and the table row, with the `ulimit` correction of §1 here), `zontan doc tooling`, process.md §2, goals.md row; SPEC core unchanged | docs | mid, medium |

Each stage: Ubuntu verify, then Docker and `--mac` because the runtime changes on arm64 and macOS.

## 11. Not covered

- **Wall-clock time.** A program that sleeps uses no CPU. Every runner can stop a process after a time
  (`timeout`, a subprocess deadline); nothing in the runtime is needed for it.
- **Disk space** under a write grant, **descriptor count**, **task count** beyond the 4,096 per task, **output
  volume**. Each would be its own flag in the same family (`--max-*`); none is proposed here.
- **A refused `mmap`** ends in a trap, as today.
- **The kernel layer** of [sandbox](../sandbox.md) is unchanged: Landlock, seccomp and Seatbelt have no memory or
  CPU rule.

## 12. For the user

Approved 2026-12-03, all six as written; for point 6 the user chose stages 1 to 4 before 0.1.

1. The two flag names and the value forms of §3 (a unit is required for memory).
2. Limits are separate from `--sandbox` (§3).
3. `--max-memory` counts heap and stacks by the runtime's own count, in 64 KB steps; an idle task is charged
   128 KB (§4).
4. At the memory limit the task aborts, not the process (§5).
5. Child programs are not bound for memory and get their own CPU budget (§7).
6. Stages 1 to 4 all before 0.1 (§10). The alternative is stages 1 and 2 before 0.1 with the stack gap written
   in the docs.

## 13. Expensive to reverse

- The flag names, the size forms, the manifest lines and the `limits` line of `zontan effects`.
- The two messages (`out of memory: over --max-memory=...`, `zontan: stopped: over --max-cpu-time=...`) and exit
  code 1 for both: harnesses will match on them.
- "The task aborts, not the process" at the memory limit.
- What is counted (§4): a program tuned to pass under a limit depends on the 64 KB steps and the per-task charge (66 KB measured, 128 KB when approved) and the 6 KB per level of stack depth.

## Sources read and not opened

Read: the setrlimit(2) manual page for `RLIMIT_RSS` (§1 table: "no effect on current kernels (setrlimit(2); not run)").
The operating-system mechanisms of §1 (`RLIMIT_AS`, `RLIMIT_DATA`, `RLIMIT_CPU`, cgroup v2 `memory.max` through
`systemd-run`) were run as probes on macOS 26.7.3 and Ubuntu 26.04, and the macOS peak-counter effect of §4.4 was probed
with an interposer on `mmap`, `munmap` and `madvise` and with a plain C program: black-box measurements. Named in §3
with no record of what was read of each: Docker (a size without a unit is read as bytes; `--cpus`), Node (a size without
a unit is read as megabytes), systemd (`CPUQuota`). Named in §7 as stopped at start by `RLIMIT_AS`, with no record of a
measurement or a reading: Go and the JVM. The other references are to notes of this repository (d1-threads,
burst-memory, capabilities, sandbox, concurrency, optimizations). No record of any implementation code of another
project opened.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
