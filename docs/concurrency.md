# Concurrency

Share-nothing tasks for agent-written programs: servers that handle many clients at once, clients that fan out
requests, and CPU work split over cores. Decided 2026-11-19; tasks became threads with D1 (decided 2026-11-23, done
on every native target 2026-11-24, [d1-threads](notes/d1-threads.md)). Until then a task was a forked process whose
result came back encoded over a pipe; the user-visible differences are listed under "Changes from the process model".

## Model: a task is a thread with its own heap

A task runs on its own OS thread, in the program's one address space, with its own heap. The values its work closure
captured are borrowed, not copied: they are immutable, so the task sees what a copy would show, and nothing either
side does afterwards is visible to the other. When the task returns, `wait` rebuilds the result in the waiter's
heap (blocks of about 1 MB and more are moved, not copied) and gives the task's whole heap back, so a program that
spawns per request does not grow. The result is never encoded as text; the copy costs at most what building it did.

Value semantics is what makes this invisible: a program cannot tell a copy from a share, so a task behaves exactly as
the same code run inline, except for effects.

Why it works without atomics or unwinding:

- Only a heap's owner allocates from it or frees into it. Objects a task borrows from an ancestor are marked SHARED
  before the task starts, and the reference-count fast path skips them, so counts are never touched by two threads.
- An abort, `exit` or `stop` in a task discards the task's heap whole: no object is dropped one by one, so no
  unwinding is needed.
- Every per-task runtime word (allocator state, stdout buffer, stdin state, random state, task table, open-file
  table, abort trace) lives in a context block at the low end of the task's stack mapping, found by masking `sp`.

## Surface

```
import std.task (spawn, wait, stop, Task)

pub struct Task[T] { pid: Int }

pub fn spawn[S](work: fn() -> S) -> Task[S] uses task
pub fn wait[T](task: Task[T]) -> Result[T, Str] uses task
pub fn stop[T](task: Task[T]) -> Unit uses task
```

```
import std.net (serve)

pub fn serve(listener: Listener, workers: Int, handle: fn(Conn) -> Unit) -> Unit uses net
```

- `spawn(work)` starts `work` in a new task and returns at once. `work` is usually a lambda, which may use the
  effects of the function it appears in (§7), so a task can do I/O.
- `wait(task)` waits for the task and returns `Ok(result)`, or `Err(report)` when the task did not return a value:
  - it aborted: `report` is the abort report the task would have printed (expression, location, call sites, and the
    `spawn` chain that started it);
  - it called `exit(code)`: `"task exited with code <code>"`;
  - it was stopped: `"task was stopped"`.
  `Result[T, Str]` matches `main`, so `wait(t)?` works there; other functions convert with `map_err`.
- `stop(task)` stops the task and every task it started and did not wait for or stop, then discards their memory.
  Stopping a task that already finished does nothing.
- Waiting for or stopping a task that was already waited for or stopped aborts ("task <id> was already waited for
  or stopped").
- `T` must not contain a function type (checked, like `==`). `Task[T]` itself may be captured by another task; only
  one of them may wait for or stop it.
- `Task.pid` holds a thread id.
- Tasks exchange values only through a `Shared` (§ "Shared state" below).
- `spawn` aborts if the OS refuses a thread or its stack, and when more than 4096 tasks of one task are running
  without `wait` or `stop`.
- Effect `task`: starting and stopping tasks is observable and can fail, so it is not hidden in pure code. `serve`
  only declares `net`: its tasks are an implementation detail of serving a listener.

### serve

`serve(listener, workers, handle)` is the server case, built in because a correct server needs things a program
cannot express with `spawn` / `wait` alone (reap whichever handler ends first):

- It accepts connections and starts one task per connection, at most `workers` running at once (`1..=1024`,
  otherwise it aborts); while all are busy it accepts nothing. An idle server holds no handler task. It never returns:
  a server runs until it is stopped (Ctrl-C, `stop` of the task running it, or the program ending).
- Each connection task calls `handle(conn)` and closes the connection. The handler does not close it. `handle`
  returns `Unit`, so errors are the handler's business (match on its `Result` and `eprint`, or ignore).
- A handler that aborts ends only its own task: the abort report goes to stderr, the connection is closed and the
  server keeps answering. One bad request never takes the server down.
- Handlers share nothing on their own. State that several requests read or change lives in a `Shared` that `main`
  makes and each handler captures (§ "Shared state"); state that must outlive the process lives in a file or another
  service.
- `stop` of the task running `serve` stops its connection tasks.

## Shared state

Decided 2026-11-27, built in two stages ([shared-state](notes/shared-state.md)): a `Shared[S]` holds one value that
running tasks read and change by handing over a step, a pure function of the state. No locks, atomics, references or
channels reach the program, so value semantics holds in every function.

```
import std.task (Shared, Change, share, inspect, change, wait_until, wait_within, made_here)

pub struct Shared[S] { id: Int }
pub struct Change[S, R] { state: S, reply: R }

pub fn share[S](value: S) -> Shared[S] uses task
pub fn inspect[S, R](shared: Shared[S], read: fn(S) -> R) -> R uses task
pub fn change[S, R](shared: Shared[S], step: fn(S) -> Change[S, R]) -> R uses task
pub fn wait_until[S, R](shared: Shared[S], step: fn(S) -> Option[Change[S, R]]) -> R uses task
pub fn wait_within[S, R](shared: Shared[S], millis: Int, step: fn(S) -> Option[Change[S, R]]) -> Option[R] uses task
pub fn made_here[S](shared: Shared[S]) -> Bool uses task
```

- Steps of one `Shared` run one at a time, each to its end. What a step captures goes in as a copy and the reply comes
  back as a copy, the rules `spawn` and `wait` have.
- A step is a lambda literal or a named function with no effect, and the state, the captures and the reply hold no
  function, stream or handle (`File`, `Conn`, `Listener`, `Task`, `Shared`; E0224). So a step cannot do I/O or touch
  another `Shared`: no lock order, no deadlock between two states, no lock held across I/O, and a step can be run any
  number of times.
- `wait_until` blocks until its step returns `Some`; the runtime tries it again after every change, waiters in the
  order they began to wait. `wait_within` gives up after `millis`.
- An abort in a step ends the program with the trace, like an abort in `main`: unique values are changed in place, so
  nothing can roll the state back. Return bad input as a reply.
- A `Shared` belongs to the task that called `share` and ends with it; tasks that task starts may capture it, nothing
  can return it. A task holds at most 4,096. `stop` of a task inside a step takes effect when the step ends; a task
  stopped while it waits leaves the wait.
- When every task of the program is blocked in `wait_until` or in `wait` for a task, the program aborts with "every
  task is waiting". The report names the wait of the task that detected it, not every blocked wait, and output still
  in other tasks' buffers is lost (as after any abort that discards task heaps). A task in I/O, a sleep or
  `wait_within` is not counted, so the report is never wrong; like Go's, it does not see a partial deadlock.
- `made_here` is true in the task that called `share` and false in the tasks it started: a library that keeps a
  session in a `Shared` refuses the others with it ([shared-one-task](notes/shared-one-task.md), `zontan doc
  std.task`). A program that calls `share` and neither `spawn` nor `serve` does not test reference counts for shared
  objects outside parallel regions.
- Effect `task`, as for `spawn`: always allowed under a run policy, listed in `main`'s `uses`. Native targets only.
- Not covered: one task waiting for a socket and a state at once (a connection that both listens and is pushed to
  takes two tasks, `zontan doc chat-hub`), more than about a thousand waiters on one state, state shared between
  processes. Rejected: channels with select, an owner task with a mailbox, a `Mutex[T]` with guards.

Runtime: the state is a task without a thread. It has its own heap, stack mapping and a lock word; the caller's
thread runs the step on the state's stack and context block, so allocation, reference counts and in-place updates need
nothing new, and two generated walks copy the captures in and the reply out. A step with scalar captures and reply is a
lock, two stack switches and a call. `compiler/tasks.zt` rewrites the five calls; `compiler/rt.zt` and
`compiler/threads.zt` hold the lock, the waiter pass and the census behind "every task is waiting".

## Semantics in detail

- **stdout**: `spawn` flushes the parent's stdout buffer and open files first, so nothing is printed out of order.
  Each task has its own stdout buffer, flushed when it fills and when the task ends; output of concurrent tasks
  interleaves in whole buffers. A stopped task's unflushed output is lost. For ordered output, return text from the
  task and print it after `wait`.
- **stdin**: a task starts with a copy of its parent's unread buffered bytes; reading stdin in more than one task
  gives unspecified splits. Read input before spawning.
- **Random numbers**: a task continues its parent's generator from the point of `spawn`, so two tasks spawned back to
  back draw the same numbers. Call `seed_random` in each task (for example with its index) when that matters.
- **TLS roots**: a task starts with its parent's CA store; `set_ca_certs` in a task changes only that task's store.
- **Lifetime**: a task or `main` that finishes in any way other than being stopped (returns, aborts, calls `exit`)
  stops every task it spawned and did not wait for or stop. When `main` ends, every task ends with it. A forgotten
  server task never outlives the program or the test that started it.
- **Signals**: a signal from outside (`kill`, the OOM killer) ends the whole program; a single task cannot be killed
  alone.
- **Descriptors** keep fork's rules. A descriptor a task opened is closed when the task ends, however it ends. A
  descriptor captured from the parent stays usable in the task until the task closes it, and a `close` on either side
  does not close it for the other: a borrower's `close` only hides it from the borrower, and an owner's `close` is
  held back until every task spawned while it was open has ended. Descriptor numbers come from the program's one
  table, so a task and its parent never see the same number for different descriptors.
- **Files**: a `File` captured by a task is written straight to the descriptor (no buffer) and its `close` is a no-op
  that returns `Ok`. `Lines` and `Chunks` cannot be captured (E0247).
- **TLS connections** belong to the task that made them; using one from another task returns the "cannot be used
  from another task" error.
- **exec** (std.env) in a task aborts: it would replace every task, not one.
- **Sandbox**: the run policy and the OS sandbox apply to the whole program; every task runs under them.
- **Determinism**: `spawn` + `wait` of work that does not print or read input gives the same result as calling `work`
  inline, on every native target. Golden tests print only from the parent, after `wait`.
- **wasm**: the host has no threads. Building a program that uses `std.task` (or `serve`) for wasm is a build error,
  as `std.net` already is.

## Changes from the process model

Approved by the user 2026-11-23, landed with D1 stages 4-6:

1. Stopping a task also stops the tasks it started and did not wait for or stop. Before, they ran to completion on
   their own and could outlive the program.
2. A task can no longer be killed alone from outside, so `wait` no longer returns `"task was killed by signal <n>"`.
3. `serve` no longer forks `workers` processes up front; it starts one task per accepted connection, at most
   `workers` at once.
4. `Task.pid` holds a thread id.
5. A task and its parent share one descriptor table (numbers never collide); the close rules above keep fork's
   behaviour.
6. `exec` in a task aborts.

## Runtime

`compiler/tasks.zt` rewrites `spawn` / `wait` / `stop` before `legalize` expands composites: `spawn` becomes the
`task_spawn` builtin plus a `Task` value, `wait` becomes `task_join` and a per-result-type helper that takes the
result (`task_take`) or builds the report (`task_report`, `task_failure_text`), `stop` becomes `task_stop_thread`.
A program that spawns or serves is a thread program (`IrProgram.threads`); only thread programs pay for the SHARED
test in reference counting.

The thread runtime is assembly in `compiler/threads.zt` and `compiler/rt.zt`:

- Stacks: every thread, `main` included, runs on a 1 GB `MAP_NORESERVE` mapping aligned to 1 GB with the context
  block at its low end; finished mappings are cached for the next `spawn`.
- Start: Linux arm64 and x86-64 use `clone` with `CLONE_CHILD_CLEARTID` and a futex join; macOS uses
  `pthread_create` on the same mapping (`pthread_attr_setstack`), a Mach semaphore to wait and `pthread_join`.
- `spawn` runs the closure's share walk (marks captured objects SHARED), copies the inherited per-task state, records
  the spawn index for descriptor lending and starts the thread. `wait` joins, then on a normal end runs the move
  walk of `T` (copies each task-owned object into the waiter's heap once, moves large blocks to the waiter's list)
  and discards the task's heap; on an abort, `exit` or `stop` it only discards it.
- `stop` sets the task's stop flag and signals its thread (`tgkill`; macOS `pthread_kill` with `SIGURG`, so that
  `SIGUSR1` stays free for `wait_signal`); the
  handler redirects the saved `pc` to the task exit path, and critical sections (descriptor creation, adoption, thread
  start) defer the stop to their end.
- Abort and `exit` in a task render the report, flush the task's stdout and files, stop its own tasks, close the
  descriptors it owns, store the outcome in its task record and end the thread.

`serve_threads` in `lib/runtime.zt` is the server loop: it polls the listener and a notify pipe, accepts while fewer
than `workers` connection tasks run, and joins exactly the tasks that wrote their id to the notify pipe when they
ended, writing abort reports to stderr. The problem builders that make wrong `wait` / `stop` / `serve` calls abort at
the call site are there too.

`wait` is not called `join` because the prelude's `join` (on `List[Str]`) cannot be shadowed by an import.

## Not now

- **Channels between running tasks**: a `Shared` with `wait_until` is the queue (`tests/net/queue.zt`) and the hub
  (`tests/net/hub.zt`); channels and select are rejected ([shared-state](notes/shared-state.md) §2, §9).
- **Parallel `map` over pure lambdas** (docs/optimizations.md, Rul row): needs a purity check on the lambda and a
  chunking rule; float reductions must keep source order. Agents can write it with `spawn` over chunks today.
- **`wait_any` / timeouts on `wait`**: add when a program needs to react to whichever task ends first.

## Tests and benchmark

- `tests/net/tasks.zt`: round trip of every shape through `wait` (nested structs, enums, recursive enums, lists, maps,
  inline and heap strings, NaN and `-0.0`), an aborting task whose report comes back as `Err`, `exit` in a task,
  `stop` of a running task, a task that spawns tasks, and the lifetime rule. `tests/net/threads.zt` covers each D1
  change; `tests/net/lent.zt` and `tests/net/lent_files.zt` the descriptor rules.
- `tests/net/shared.zt`, `shared_captures.zt`, `votes.zt`, `cache.zt`, `queue.zt`, `hub.zt`, `wait_abort.zt` and
  `everyone_waits*.zt`: steps with every kind of capture and reply, the server with a poll, a cache with a sweeper, a
  job queue with two workers, a chat hub, an abort in a step and the three ways rule 9 is detected.
- `tests/net/serve.zt`: a server task with 2 workers; one client holds a connection open while a second is served
  (impossible with one worker), a request whose handler aborts (report on stderr, server still answering), then
  `stop`.
- `bench/perf/http_server`: a `serve` server and N client tasks doing keep-alive requests, against Rust (threads) and
  Python (`ThreadingHTTPServer` + threads). `bench/perf/limits/d1` measures spawn + wait against C pthreads.
