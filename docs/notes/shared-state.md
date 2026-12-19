# Shared state for concurrent services

Status: decided 2026-11-27 (branch `shared-state`, from main 14aa80b): the user approved all seven decisions of §11 that day. Design only: no compiler, runtime or std
change is made here; the work lands in the stages of §10. §11 lists the decisions that are expensive to reverse, as approved by the
user. It answers finding 2 of the 2026-11-25 general-purpose review: a program cannot keep state in memory and serve
several clients at once.

What was checked for this note: the four programs of §5 pass `zontan check` with today's compiler against stub
declarations of the proposed functions (`docs/notes/shared-state/`, bodies are `unreachable`), and their step
functions pass their tests; one C probe (`bench/perf/limits/shared_state/probe.c`) measured a step under a lock
against a hand-off to an owner thread. Everything else is read from the code and the notes it cites. Go was not
measured.

## Decisions at a glance

| Question | Decision |
|---|---|
| What is added | One handle type and five functions in `std.task`: `share(value) -> Shared[S]`, `inspect`, `change`, `wait_until`, `wait_within`. No syntax, no keyword, no new effect. |
| Model | A `Shared[S]` holds one value. A task reads or changes it by handing over a pure function of the state (a step). Steps of one `Shared` run one at a time, each to its end. What a step captures goes in as a copy and what it returns comes back as a copy, the rules `spawn` and `wait` already have. |
| Waiting | `wait_until(shared, step)` blocks until the step returns `Some`; the runtime tries it again after every change. No condition variable, no channel, no lost wake-up. |
| Value semantics | Unchanged in every function: a step receives a value and returns a value. No alias is visible anywhere; `Shared` joins the handles (`File`, `Conn`, `Listener`, `Task`) as a name for something outside the value world. |
| Checked at compile time | The step is a lambda or a named function with no effects; the state, the captures and the reply hold no function, stream or handle. So a step cannot do I/O, cannot touch another `Shared` (no lock order, no deadlock between two of them) and can be run any number of times. |
| Abort in a step | Ends the program with the trace, like an abort in `main`: the state may be half changed, and nothing can roll it back. |
| Lifetime | A `Shared` belongs to the task that called `share` and ends with it. It can be captured by the tasks that task starts, and cannot be returned from it. |
| Effect | `task`, as for `spawn`: always allowed under a run policy, and `main`'s `uses` list shows it. |
| Runtime | The state has its own heap and a lock. The caller's thread runs the step on the state's own stack and context block, so allocation, reference counts and in-place updates need nothing new. Two generated walks copy captures in and the reply out. No thread per state. |
| Measured | A step under a lock with two 32-byte copies: 35 ns, 97 ns with four threads on one lock. The same request handed to an owner thread and answered: 3,942 ns (macOS); D1 measured 1.6-1.7 us for that hand-off on Linux. |
| Rejected | Channels with select; an owner task with a mailbox; a `Mutex[T]` with guards; an Elm-shaped service with its own event loop (kept for a trigger, §9). |
| Not covered | One task waiting for a socket and a state at once (a connection that both listens and is pushed to takes two tasks); more than about a thousand waiters on one state; state shared between processes. |

## 1. The hole

- `serve` handlers share nothing ([concurrency](../concurrency.md) "serve"), so a server with state in memory is one
  task around `accept` (`zontan doc http-server`): one client that sends slowly holds every other client for up to
  its timeout, and one core does all the work.
- `std.task` has `spawn`, `wait` and `stop`. A value moves between tasks twice: into a task when it starts, out of it
  when it ends. Two running tasks cannot exchange anything.
- Programs that cannot be written: a chat hub, a cache in front of a slow service, a job queue with workers, a server
  with a background ticker, a parent that prints worker results as they finish.

Constraints a design must keep:

| Source | Constraint |
|---|---|
| [direction](../direction.md) §6.3, §6.4 | no locks, atomics or shared maps in user code; no references, no `async`; a change may make more programs compile and never changes what a running program prints |
| [d1-threads](d1-threads.md) §3 | one heap per task, written only by its owner; reference counts are not atomic; a value another thread can see is immutable; an abort discards a heap without unwinding |
| [capabilities](../capabilities.md) | `main`'s `uses` list bounds the program; `task` reaches nothing outside the process |
| [memory-safety](memory-safety.md) §5.1 | every runtime slot has one type and one sharing rule; a record that crosses tasks carries the identity of its type |
| goal 1 | the writer is an agent: every rule to plan around costs thinking tokens (2.3x Go's today) |
| goal 4 | the natural program must not lose to Go's `sync.Mutex` around a map |

## 2. Options

The same server (the `votes` program of `zontan doc http-server`, handlers in parallel) in each option:

| | A. `Shared` with pure steps (proposed) | B. Channels and select | C. Owner task with a mailbox | D. Elm-shaped service |
|---|---|---|---|---|
| Shape | `votes.change(fn(v) { answer(v, request) })` in the handler | an owner task loops on a request channel; each request carries a reply channel | `ask(owner, message)`; the owner is `update(state, message)` | the runtime reads requests and calls `update(state, event) -> Step`; replies and later calls are commands |
| What the writer adds to the cookbook program | one 5-line function and one call | the owner loop, a request struct, a reply channel per request, closing rules | a message enum, one reply type for all messages, an `unreachable` arm at each call | the whole server becomes a state machine: one message variant and one pending table per call that answers later |
| New ways to fail | a decision split over two steps (a logic race, §8) | deadlock, a send nobody receives, a forgotten close, a leaked task | as B without select | a reply never issued; none in memory |
| Blocking style kept | yes | yes | yes | no: handlers disappear |
| Typed reply per call | yes, inferred from the lambda | yes, through the reply channel's type | no without sum types per call | no |
| Tested without sockets | the step functions are ordinary pure functions | only by running tasks | `update` is a pure function | `update` is a pure function, later answers need a driver |
| Value crossing live heaps | copy in, copy out, both under the lock | copy into the channel, copy out | as B | none (one task) |
| Cost of one read of the state | a lock: 35-97 ns measured | two hand-offs between threads: 2 x 1.6 us on Linux, 2 x 3.9 us on macOS | as B, or as A when the runtime runs `update` under a lock | none, but every socket goes through a poller the runtime does not have |
| Runtime to build | a lock, a stack switch, two walks, a wait list | queues, the same walks, select over several queues | as B | readiness polling under `std.net`, timers, a driver, a second way to write servers |
| Fits wasm later | no (needs tasks) | no | no | yes |

Reading:

- **B and C pay for threads twice.** D1 chose OS threads, so a message that another thread must answer costs a
  wake-up in each direction. Go's channels are cheap because goroutines are; with threads the same program is 45
  to 110 times dearer per state access than a lock (probe, §7). Go's own practice for a map behind handlers is a
  mutex, not a channel.
- **C with the lock trick is A with a heavier surface.** If the runtime runs `update` on the caller's thread, C
  costs what A costs, and what remains is the difference for the writer: message and reply enums against a lambda.
- **D is the most restrictive and the most scalable.** It is what `std.web` does, and its `update` is exactly a step
  function of A. It needs an event loop under the network calls, which D1 rejected as option (c) for the whole
  runtime, and it makes multi-step I/O a hand-written state machine. It stays the answer if connections outgrow
  threads (§9).
- **A `Mutex[T]` with a guard** (Rust, Go) needs a reference to the protected value, which value semantics does not
  have. Without the guard it becomes A.

## 3. The design

### 3.1 Surface

```
import std.task (Shared, Change, share, inspect, change, wait_until, wait_within)

pub struct Shared[S] { id: Int }
pub struct Change[S, R] { state: S, reply: R }

pub fn share[S](value: S) -> Shared[S] uses task
pub fn inspect[S, R](shared: Shared[S], read: fn(S) -> R) -> R uses task
pub fn change[S, R](shared: Shared[S], step: fn(S) -> Change[S, R]) -> R uses task
pub fn wait_until[S, R](shared: Shared[S], step: fn(S) -> Option[Change[S, R]]) -> R uses task
pub fn wait_within[S, R](shared: Shared[S], millis: Int, step: fn(S) -> Option[Change[S, R]]) -> Option[R] uses task
```

- `share(value)` makes a `Shared` that holds `value`. Only `share` makes one; its field is read-only (E0247, as
  `Task`).
- `inspect(shared, read)` returns `read(state)`; the state stays as it is.
- `change(shared, step)` calls `step(state)`, keeps `.state` as the new state and returns `.reply`.
- `wait_until(shared, step)`: as `change` when the step returns `Some`. On `None` the caller sleeps and the step is
  tried again after each change another task makes. Waiters are tried in the order they began to wait.
- `wait_within(shared, millis, step)` gives up after `millis` and returns `None`; `millis <= 0` is one try.
- The names are provisional until the SPEC row lands: they avoid the prelude (`get`, `take`, `join`), `std.net`
  (`read`, `write`) and the names agents give their own functions (`update`, `apply`, `handle`, `step`, `peek` in
  parsers), because imported and own names share one namespace (SPEC §1). The eval of stage 4 may rename them.

### 3.2 Rules

1. **One at a time.** The steps of one `Shared` run in one order, each on the state the one before it left. Steps of
   different `Shared` values are independent.
2. **A step is pure.** The argument is a lambda literal or a named function, and it uses no effect. Inside a
   function with effects a lambda may normally use them (SPEC §7); a step may not. The diagnostic names the call and
   says to make it before or after the step and pass its result in.
3. **Plain data only.** The type of the state, of every captured value and of the reply holds no function, no
   stream and no handle (`File`, `Conn`, `Listener`, `Task`, `Shared`). This is the checker's `SendableType`
   constraint (compiler/body.zt, E0224) that `wait` already puts on a task's result, with `Task` and `Shared` added,
   applied to three places. It is also what makes rule 2 sound: SPEC §7 lets a call through a function-typed value
   skip the effect check, and no such value can enter a step.
4. **Copies in and out.** The step sees a copy of what it captured and the caller gets a copy of the reply, as
   `spawn` and `wait` promise today. Nothing the caller does afterwards is seen by the state, and the reverse.
5. **A step may run more than once.** For `wait_until` and `wait_within` the number of tries is unspecified. Purity
   makes that invisible except through time and aborts.
6. **Abort.** An abort in a step ends the program, as an abort in `main` does: the report shows the step's frames,
   then the call sites of the task that asked. The state may be half changed, because unique values are changed in
   place (SPEC §11); [web](web.md) §3.1 has the same rule for a page. A step returns bad input as a reply
   (`Change { state: votes, reply: Err("...") }`); an abort is a bug.
7. **Lifetime.** A `Shared` belongs to the task that called `share` and is discarded when that task ends, however it
   ends. Rule 3 keeps it from leaving upward (not in a task's result, not in another state, not in a reply), and
   every task that captured it was started by the owner or its tasks, which end first
   ([concurrency](../concurrency.md) "Lifetime"). A task holds at most 4,096, like running tasks.
8. **`stop`.** A task stopped inside a step is stopped when the step ends. A task stopped while it waits leaves the
   wait: its step was applied whole or not at all, and its reply is lost.
9. **Everyone waits.** When every task of the program is blocked in `wait_until` or in `wait` for a task, the
   program aborts with "every task is waiting" and the site of each wait. A task blocked in I/O, a sleep or
   `wait_within` is not counted, so the report is never wrong; like Go's, it does not see a partial deadlock.
10. **Targets.** Native targets only. Using these functions under `--target wasm` or `--target web` is the build
    error `std.task` already is.
11. **D2.** A parallel site reached from a step is decided by D2's gate as in any task: the step runs on the state's
    own task context ([d2-parallel](d2-parallel.md) §15), so the site is not forced inline (corrected in stage 3).
    `Shared` joins D2's list of OS-state values (§2.1 rule 4).

Cost model, one sentence for SPEC §11: a step costs the size of what it captures and returns, not the size of the
state; `state = step(state)` inside it changes the state in place as everywhere else.

### 3.3 Effects and capabilities

- All five functions need `task`. A server that shares state lists `task` beside `net`, which `serve` alone does not
  need: the signature of `main` tells a reader that tasks exchange state.
- `task` stays always allowed under a run policy ([capabilities](../capabilities.md) §1): a `Shared` reaches nothing
  outside the process. The static gate, the manifest and `zontan effects` do not change.
- The run-time calls are futex or semaphore waits and `mmap`, which D1 and D2 already make under every policy and
  both kernel sandboxes.
- No new effect: a `state` effect would add a word to SPEC §7 and to every policy table for a distinction no runner
  acts on.

### 3.4 What stays impossible, by construction

- A data race: no object is reachable from two tasks unless it is immutable.
- A deadlock between two states: a step cannot call `change`, which has an effect.
- A lock held across I/O: a step has no effects.
- A lost wake-up: the runtime tries every waiter after every change.
- A `Shared` used after its owner ended: rule 7.

## 4. What it costs the writer

The cookbook server (`zontan doc http-server`) keeps `route`, its tests and its replies. It loses the `accept` loop
and gains parallel handlers:

```
fn answer(votes: Map[Str, Int], request: HttpRequest) -> Change[Map[Str, Int], Reply] {
    let mut next = votes
    let reply = route(request, mut next)
    Change { state: next, reply: reply }
}

fn handle(conn: Conn, votes: Shared[Map[Str, Int]]) -> Unit uses net, task {
    match set_timeout(conn, 2000).and_then(fn(_) { read_request(conn) }) {
        Ok(request) => {
            let reply = votes.change(fn(v) { answer(v, request) })
            let _ = write_response(conn, reply.status, ["Content-Type: text/plain; charset=utf-8"], reply.body)
        }
        Err(_) => {}
    }
}

fn main() -> Result[Unit, Str] uses io, net, task {
    let listener = listen("127.0.0.1", 8080).map_err(fn(e) { "cannot listen: ${to_str(e)}" })?
    let empty: Map[Str, Int] = empty_map()
    let votes = share(empty)
    serve(listener, 64, fn(conn) { handle(conn, votes) })
    Ok(())
}
```

- What the agent must plan: which decisions belong in one step (§8 item 1), and what the step captures.
- What it need not plan: locking, lock order, wake-ups, who owns a value, how long the state lives.
- A step function is tested like any pure function: `assert answer(empty, request).reply == Reply { ... }`.

## 5. Test programs

All four are in `docs/notes/shared-state/` and pass `zontan check` against `shared.zt`, the stub declarations; the
tests of their step functions pass. They cannot run until stage 1.

| Program | Shape | What it uses |
|---|---|---|
| `votes.zt` | server with state, handlers in parallel (eval task 022's shape) | `share`, `change` |
| `cache.zt` | read-through cache with a time to live, a sweeper task every 5 s, a server | `inspect`, `change`, `spawn` of a ticker before `serve` |
| `queue.zt` | bounded job queue, two workers, the parent prints results as they finish and gives up after 5 s of silence, a ticker | `wait_until` to offer and to claim, `wait_within` |
| `hub.zt` | chat hub over TCP: a line from one client reaches every other client; a slow client loses lines, never stalls the hub | `change`, `wait_until`, one reader and one writer task per connection |

The hub is the hardest of them. Its state is text, not connections; each connection drains its own outbox:

```
struct Hub {
    next_id: Int,
    outboxes: Map[Int, List[Str]],
}

fn say(hub: Hub, from: Int, text: Str) -> Change[Hub, Unit] {
    let mut next = hub
    for id in hub.outboxes.keys() {
        if id != from && next.outboxes[id].len() < OUTBOX_LIMIT {
            next.outboxes[id] = next.outboxes[id].push(text)
        }
    }
    Change { state: next, reply: () }
}

fn take_outbox(hub: Hub, id: Int) -> Option[Change[Hub, List[Str]]] {
    let waiting = hub.outboxes.get(id).unwrap_or([])
    if waiting.len() == 0 {
        return None
    }
    let mut next = hub
    next.outboxes[id] = []
    Some(Change { state: next, reply: waiting })
}

fn deliver(conn: Conn, hub: Shared[Hub], id: Int) -> Unit uses net, task {
    while true {
        for text in hub.wait_until(fn(h) { take_outbox(h, id) }) {
            if write(conn, text).is_err() {
                return
            }
        }
    }
}

fn handle(conn: Conn, hub: Shared[Hub]) -> Unit uses net, task {
    let id = hub.change(enter)
    let writer = spawn(fn() { deliver(conn, hub, id) })
    while true {
        match read(conn) {
            Ok(text) if text != "" => hub.change(fn(h) { say(h, id, text) }),
            _ => break,
        }
    }
    hub.change(fn(h) { leave(h, id) })
    stop(writer)
}
```

Effects that must follow the order of the state (a journal file, ordered output) use the same shape as `deliver`:
steps append to a list in the state, and one task drains it with `wait_until` and does the I/O.

## 6. Runtime

Nothing here is visible to a program, so all of it can change after measurement.

### 6.1 The state as a task without a thread

- `share` takes a stack mapping from D1's cache (1 GB `MAP_NORESERVE`, context block at its base,
  [d1-threads](d1-threads.md) §3.1) and deep-copies the value into the heap of that context. The record of the state
  holds a lock word, the root of the value, the identity of `S` ([memory-safety](memory-safety.md) §5.1, as for a
  task record), the wait list and the owner task.
- A step: take the lock; set `sp` to the state's stack; copy the closure with its captures into the state's heap;
  call it on the root; store the new root. Back on the caller's stack, copy the reply into the caller's heap; on the
  state's stack again, drop the closure copy and the reply, and run the waiter pass if there are waiters; release
  the lock.
- Because the context block is found by masking `sp`, the step allocates from the state's heap, frees into it and
  counts its objects as their owner with the code every function already has. The state's objects are never marked
  SHARED: no other heap ever holds a reference to them. `state = step(state)` updates in place because the runtime
  uses the root linearly, as a page's model is ([web](web.md) §3.1).
- The caller's objects are only read (by the copy-in walk) while the caller is blocked in the call. The state's
  objects are only read by the copy-out walk, under the lock.
- Copies known to be empty are not emitted: scalar or `Unit` captures and replies need no walk, so
  `counter.change(bump)` is a lock, two changes of `sp` and a call.
- An abort in a step finds the state's context, renders the report, appends the caller's snapshot as a nested task
  does for its parent (d1-threads §9 item 8) and ends the process.
- Lock: one word, taken with the compare-and-swap routines D2 added; a waiter sleeps on a futex on Linux and on a
  Mach semaphore on macOS, the calls D1's join uses.
- The owner's exit path discards the state's heap and returns the mapping to the cache, as for a stopped task.

### 6.2 Waiting

- `wait_until` tries its step like `change`. On `None` it leaves a wait record in the state's heap (the closure
  copy, a slot for the reply, a wake word), releases the lock and sleeps.
- After a step that changed the state, the changing thread, still under the lock, calls the waiters' closures in
  order. A `Some` is applied, its reply is kept in the record, and the waiter is marked. Waiters tried before the
  last applied step of the pass are tried once more; the pass ends when a round applies nothing.
- The marked waiters are woken after the lock is released. Each takes the lock, copies its reply out and drops its
  record.
- A timeout or a `stop` takes the lock and either finds the reply (the step was applied) or unlinks the record.
- `inspect` changes nothing and starts no pass.
- Cost: one pure call per waiter per change. §8 item 2 is the limit this sets.

### 6.3 The two walks

Generated per type in codegen, like the share and claim walks of D1 (d1-threads §8 item 1): a routine that
deep-copies a value into the running heap, skipping static objects. Copy-in runs on the state's stack and reads the
caller's objects; copy-out runs on the caller's stack and reads the state's. A composite a walk gets wrong is a
dangling reference, so the fuzzer and the guard-page heap get states, captures and replies of every composite kind,
as D1's stage 4 did for tasks.

### 6.4 Targets and other runtime parts

- x86-64: the stack switch is register moves; the atomic routines exist since D2. macOS: the same, through the
  libSystem calls already imported.
- Programs that never call `share` are built exactly as today.
- D1b (stops at safepoints): a step is a section without polls.
- Trusted base after the memory-safety stages: the lock, the stack switch and the two walk generators join the
  assembly runtime and the code generator's templates; step bodies are ordinary IR for the checker.

## 7. Speed

`bench/perf/limits/shared_state/probe.c` (`clang -O2`, M4 Pro, macOS 26.7.3, best of 3, one run under `nice`):

| Operation | Time |
|---|---|
| lock, a counter update, unlock, plus a 32-byte allocation and copy on each side; one thread | 34.9 ns |
| the same from 4 threads on one lock (wall time over all steps) | 97.4 ns |
| hand the request to an owner thread and wait for its answer (mutex and two condition variables) | 3,942 ns |

D1 measured the hand-off to a parked thread at 1.6-1.7 us in the Linux container and 3.8-7.0 us on macOS
(d1-threads §1). A request of the `serve` benchmark costs 5.9-7.7 us of CPU (d1-threads §9), so one step per request
adds about 1%, and one question to an owner thread would add 25-60%.

Bars for the numbers stage (estimates until then, none is a claim):

| Row | Bar |
|---|---|
| a program without `share` | byte-identical build |
| `kv_server` (new in `bench/perf`: `serve`, one shared `Map`, a `change` or `inspect` per request) against the same server without state | requests/s and CPU per request within 1.05x |
| `kv_server` against Go (`net/http`, `sync.Mutex`), Rust (threads, `Mutex<HashMap>`) and C++ | the goal-4 rule: no worse than the plain server row is against them today |
| one `change` with an `Int` capture and reply, 1 and 4 threads | <= 1.25x the best of the three with a mutex |
| an empty `Shared` | <= 100 KB resident |
| hub with 1,000 clients, one line per millisecond | measured against Go; expected to lose on CPU, because each delivery wakes a thread (about 1.6 us on Linux) where Go wakes a goroutine. An explained loss unless §9's trigger fires |

## 8. Weak points

1. **A decision split over two steps is a race in logic.** `inspect` then `change` lets another task act in between
   (two handlers both find a seat free). Every lock-based language has this; here the fix is always the same, put
   the decision in one step, and the cookbook shows it. `cache.zt` does split on purpose: two tasks may fetch the
   same page, which is harmless.
2. **A change costs one call per waiter.** Fine for a hub of a thousand clients where every line goes to everyone;
   wasteful when one change concerns one waiter of ten thousand. Later, if measured: waits keyed by a value that a
   change names.
3. **Two tasks per pushed connection**, because a task cannot wait for a socket and a state at once. A connection
   task holds about 114 KB (d1-threads §9); `serve` caps handlers at 1,024.
4. **A long step holds every user of that state.** It can only compute, not block, but sorting a large table inside
   a step is time under the lock.
5. **A large reply is copied.** Returning a whole table costs its size. Later, if measured: an immutable snapshot
   borrowed under D1's SHARED rule instead of a copy.
6. **A bug in a step ends the server.** "One bad request never takes the server down" now holds for handler code
   only. The alternatives are worse: a server that keeps answering from a half-changed state, or one that refuses
   every request without exiting.
7. **`reply: ()`** on steps that only change. A shorthand taking `fn(S) -> S` is easy to add and is left out so that
   answering from the same step stays the path of least effort; the eval decides.

## 9. Not now, and what would change that

- **Channels, select, mailboxes**: nothing in §5 needs them. Trigger: a program shape from the eval or a real
  request that the steps cannot express.
- **An Elm-shaped native service** (one `update`, the runtime owns the sockets, no thread per connection). Trigger:
  a measured program bound by connection tasks (memory or the 1,024 cap). Step functions written for a `Shared`
  are already its `update` arms.
- **Keyed waits, borrowed snapshots, readers in parallel**: each on a missed bar of §7.
- **State in a `Shared` that holds handles** (a registry of connections): refused, because a descriptor is lent
  only from a task to the tasks it starts (d1-threads §9 item 1), and a sibling writing to a number its owner
  already closed would reach another peer.
- **Persistence, state across processes**: files and other services, as today.

## 10. Stages

| Stage | Content | Bar | Model |
|---|---|---|---|
| 1. Steps | `share`, `inspect`, `change` in lib/std/task.zt; checker rules 2 and 3 with their diagnostics and fixtures; compiler/tasks.zt builtins; the state record, lock, stack switch, copy walks, abort path and owner exit in compiler/rt.zt, compiler/threads.zt, codegen; Linux arm64, x86-64, macOS | `votes.zt` and `cache.zt` run with the same output on the three targets; tests/net/shared.zt; fuzz shapes; guard-heap and leak fixtures; golden unchanged | large high |
| 2. Waiting | `wait_until`, `wait_within`, the waiter pass, timeout, `stop` of a waiter, rule 9 | `queue.zt` and `hub.zt` run; 200 runs without a hang or a mismatch on Linux arm64 and x86-64 | large high |
| 3. Documents | SPEC §3 (handles), §9 (the `std.task` row), §11 (the cost sentence); `zontan doc std.task`; `http-server` rewritten on `serve` and `share`; one new program topic (the hub or the queue); concurrency.md; direction.md §6.1, §6.3, §6.4 and the glance rows; goals.md checklist; capabilities.md §4.7; d2-parallel.md §2.1 | docs tests green | mid medium |
| 4. Numbers and eval | `kv_server`, the hub and the step probe against Go, Rust and C++; eval tasks for a hub and a job queue against Go, with goal 1's targets; names settled | §7 | mid medium |
| 5. Only on a missed bar | keyed waits, borrowed snapshots or readers in parallel | the missed row | large high |

## 11. Expensive to reverse: approved 2026-11-27

The user approved all seven points on 2026-11-27 ("đồng ý cả 7 điểm §11"). Changing any of them later follows the
evolution rule of [direction](../direction.md) §6.4.

1. **User programs get shared state**, as a handle whose value is reached only through pure steps run one at a
   time. [direction](../direction.md) §6.4 rejects "references or shared mutable state"; the wording becomes
   "references or shared mutable memory", and §6.3's give-up (no locks, atomics or shared maps in user code) stays
   true as written. Evolution rule: only additions to `std.task`; no program that compiles today changes meaning.
2. **Steps are pure and carry plain data**, enforced by the checker (rules 2 and 3).
3. **An abort in a step ends the program** (rule 6).
4. **A `Shared` belongs to the task that made it** and cannot leave it upward (rule 7).
5. **The effect is `task`**; no new effect.
6. **No channels, select or mailboxes now** (§9).
7. **The names** `Shared`, `Change`, `share`, `inspect`, `change`, `wait_until`, `wait_within`: cheap to change
   until stage 3 writes them into SPEC, expensive after.

## 12. Stage 1 implementation plan (2026-11-27)

Settled from reading the code on 510ad2d; nothing below is built yet. Items marked "verify" were not read.

### 12.1 Front end

1. **Declarations.** `Shared`, `Change`, `share`, `inspect`, `change` go into lib/std/task.zt beside `spawn`, with
   empty bodies as today (`{}`), using the type parameter names of §3.1.
2. **Rule 3 through the existing constraint table.** compiler/types.zt `constraint_for_builtin_param` maps the
   parameter name `S` to `SendableType`; no std function uses a parameter named `R` (grep of lib/std, compiler/stdlib.zt),
   so `R` maps to a new `PlainType`. compiler/body.zt `finish`: `SendableType` keeps `[file, conn, listener]` plus
   `shared` (refusing a `Shared` in a task result breaks no existing program); `PlainType` refuses
   `[file, conn, listener, task, shared]` and functions. `share[S]`'s `S` therefore refuses `Shared` but not `Task`:
   rename the state parameter of the five functions to `R`-style plain names only if the user's §3.1 names may
   change; otherwise add `Task` to the state check at the call site (item 4). New builtin ids `builtins.task` and
   `builtins.shared` beside `builtins.file` (verify where `builtins` is filled).
3. **Rule 2.** The step argument of `inspect` / `change` must be a lambda literal or a path to a named function;
   anything else is a new error. The lambda body is checked with an empty effect set even inside a function with
   effects (verify how compiler/body.zt carries the allowed effects into a lambda; the stream check
   `watch_stream` / `report_stream_uses`, E0247, is the model for a check keyed to one call's argument). Diagnostic
   codes: next free in the E02xx body family (E0224 and E0247 are taken; grep `"E02` for the highest), one for "the
   step must be a lambda or a named function", one for "a step cannot use effect `x`: make the call before or after
   the step and pass its result in". Fixtures in the error-fixture suite (compiler/error_fixtures.zt and its
   directory, verify) for both codes and for each refused type of rule 3 (state, capture, reply).
4. **Captures.** The checker sees the lambda's captured variables (verify where captures are computed: compiler/
   closures.zt runs after the checker, so the check may have to run on the IR in compiler/tasks.zt instead, where
   `OClosure { target, captures }` gives the capture values and `value_types` their types; a type error found
   there is reported as a diagnostic, not an abort). A named function has no captures.
5. **Field `id` read-only** (E0247, as `Task.pid`): find where `Task` is special-cased and add `Shared`.

### 12.2 Lowering (compiler/tasks.zt)

`expand_tasks` already rewrites `spawn` / `wait` / `stop` and sets `program.threads`; `share`, `inspect` and
`change` are rewritten there too, and any of them sets `threads` (a state needs the stack cache).

- `share(v)` -> `id = OBuiltin SHARED_MAKE []` (maps a stack, returns the record address), then
  `OBuiltin SHARED_ENTER [id, seed_k, v]`, then `OMake Shared { id }`. `seed_k(v)` is a generated function that
  returns `copy(v)`; it runs on the state's stack, so the copy is allocated in the state's heap and becomes the root.
- `change(sh, step)` with `step` defined by `OClosure { target, captures: [c1..cn] }` in the same function (the same
  lookup `borrows_args` in codegen.zt does): emit `OBuiltin SHARED_LOCK [id]`, then
  `reply_s = OBuiltin SHARED_ENTER [id, side_k, c1..cn]`, `reply = copy(reply_s)` (caller's stack),
  `OBuiltin SHARED_ENTER [id, drop_k, reply_s]`, `OBuiltin SHARED_UNLOCK [id]`. A named function is the case n = 0.
- `side_k(c1..cn)`, generated per call site, all parameters borrowed (`Func.borrowed_params`), so no count of a
  caller object changes and none reaches zero on the state's stack:
  `cl = OClosure { target, [copy(c1)..copy(cn)] }`, `root = OBuiltin SHARED_ROOT [id]` (moves the root out, no
  increment), `ch = call cl(root)`, `OBuiltin SHARED_SET_ROOT [id, ch.state]`, return `ch.reply`. `inspect` is the
  same with `read` returning the reply and the root put back unchanged.
- `copy(x)` is `OBuiltin SHARED_COPY [x]` typed `T -> T`; scalar and `Unit` types emit nothing (§6.1).
- The helper functions are reserved with `reserve` / `g.funcs` exactly as `wait_helper` is.
- More than 7 captures: pack them into a tuple before `SHARED_ENTER` (verify the argument-register limit of
  builtins in codegen).

### 12.3 Runtime and codegen

- **Record** (allocated in the state's context block, so it dies with it): lock word, root, owner context base,
  `S`'s type identity (memory-safety §5.1), waiter list head (stage 2, zero now). `id` is the record's address.
- `SHARED_MAKE`: `rt.map_task_stack` (compiler/threads.zt, D1's cache), `reset_child_context`, register the record in
  the owner's task table so `rt.task_end` discards the context like a stopped child (owner exit, rule 7; verify that
  the table can hold a non-thread entry, else a separate per-task list).
- `SHARED_ENTER [id, label, args...]`: save `sp` and `fp`, set `sp` to the top of the state's stack (the context is
  found by masking `sp`, so allocation, frees and owner checks are the state's), call `label` with the arguments,
  restore. The depth register x28 and the stack-overflow check stay valid because the state's stack has the same
  layout as a task's. x86-64: the translator maps the `mov sp` like any other (verify there is no sp-alias table
  keyed to task entry).
- `SHARED_LOCK` / `SHARED_UNLOCK`: a compare-and-swap loop with D2's routines (verify their labels in
  compiler/parallel.zt or regions.zt), sleeping on a futex (Linux) / the context's `join_semaphore` (macOS) after a
  bounded spin; the caller sits in a critical section (`critical_enter` / `critical_leave`) while it holds the lock,
  so `stop` lands after the step (rule 8).
- `SHARED_COPY`: a new walk kind `WALK_COPY` in codegen beside `WALK_SHARE` / `WALK_CLAIM`, reusing `children_of`:
  inline values and objects with `STATIC_BIT` return unchanged; otherwise `class = header >> 56`,
  `rt.alloc_class` with that class (sets header `class << 56 | 1`), copy `class_bytes` minus the header word,
  then for each heap child slot call the child's copy routine and store the result. Sharing inside a value is not
  kept (a DAG becomes a tree); values stay equal, which is all value semantics promises. `TyMap` must be handled:
  `walk_label` errors on it today, so find how maps are laid out (compiler/maps.zt) or lower maps before the walk.
- **Abort in a step**: the abort routine renders the state's context (sp is on the state's stack); append the
  caller's frames as `append_parent_chain` does for a nested task (verify how the abort routine finds the trace
  root when sp is not a task's own stack) and end the process.

### 12.4 Bars of stage 1 and order of work

1. Front end with fixtures; `zontan check` of docs/notes/shared-state/votes.zt and cache.zt with `std.task`.
2. `share` + `inspect` + `change` with Int state and no captures (lock, enter, root), one target (linux-arm64 in
   Docker), then the copy walk, then captures.
3. tests/net/shared.zt: several tasks bumping one counter and one `Map[Str, List[Str]]`, final value printed; a step
   abort; a `Shared` whose owner ends. macOS and x86-64 golden; fuzz shape (a `share` of a random value, a `change`
   capturing random visible variables); guard-heap and leak fixtures.
4. votes.zt and cache.zt as golden programs with `std.task`.

### 12.5 Corrections found while building (2026-11-27)

Front end, done in 2876dc1:

- Rule 3 is keyed to the function, not the parameter name: `step_functions()` in compiler/types.zt (`share`,
  `inspect`, `change`) gives every type parameter of those functions `PlainType`, so the names of §3.1 stay.
  `PlainType` refuses functions and `File`, `Conn`, `Listener`, `Shared`, `Task`, `Lines`, `Chunks`.
  `SendableType` also refuses `Shared` now; its text names shared states (three E0224 fixtures and capabilities.md H4
  updated). `builtins.task` already existed; `builtins.shared` is new and is a handle (E0247 literal, E0234 field).
- Captures are found in the checker, not on the IR: `check_step` sets `step_frame` to the frame the step lambda will
  push, and `name_expr` gives `PlainType` to any local whose frame is below it (once per name).
- Codes: E0249 (the step is not a lambda or a named function; `inspect` / `change` taken as a value), E0250 (an
  effect inside a step, reported from `require_effects` while `step_frame` is set; a named step with effects is
  caught by `function_value`).

Runtime and lowering, settled by reading the code, nothing built:

- The stack switch cannot be an `OCall` in the caller: frame slots are `SP`-relative (`slot_of`, `st`), the inliner
  (pass 7) would inline it and reachability counts `OCall` only. `shared_enter` is an `OBuiltin`
  `[record, OInt(fid), args...]`; codegen reads `fid` with `folded_int` (verify: `folded_int` needs
  `use_counts[value] == 0`; if the constant is materialised, encode `fid` another way) and calls
  `func_labels[p][fid]`. Each side function id goes into `program.called_from_outside`, which keeps it reachable and
  makes it an entry point, so `infer_borrowed_params` (rc.zt) leaves the preset `borrowed_params` alone.
- Builtins borrow their arguments unless `builtin_consumes` (rc.zt) says otherwise. `shared_set_root` must consume
  index 1, and the reply drop on the state's stack is a separate builtin `shared_discard [record, reply]` that
  consumes index 1, or the caller's RC drops the state's reply on the caller's heap.
- The side function calls the step target directly, `OCall { target, [copy(c1)..copy(cn), root] }`: closure targets
  take captures first and consume every argument (`gen_thunk`). For `inspect` the root is used twice (call, then
  `shared_set_root`); RC (pass 25) inserts the increment.
- Record: the state's own context block, `id` = its base. Its task record is otherwise unused: `TASK_STATE` is the
  lock word (three-state futex mutex with `ldaxr` / `stlxr`), `TASK_RESULT` the root. The stack top is
  `base + CONTEXT_SPAN - 16`. Enter: save `sp` and x28 on the state's stack, x28 = `DEPTH_BASE`, `bl`, restore.
- The owner's list of states needs a context slot: `TASK_BLOCK_BYTES` is full (`TASK_THREAD` = 152 is the last
  field). Reserve it only when the program uses `share` (as `guard_heap` reserves its words), after `unit_words` so
  no other offset moves, and zero it in `reset_child_context` only then.
- `stop` during a step needs nothing in the state: the handler finds the context by masking `sp`, sees the state's
  `TASK_STOP` = 0 and ignores the signal; the stopper resends every 10 ms (`STOP_RESEND_NANOS`). The caller holds
  `critical_enter` from before the lock to after the unlock, so the resent signal sets its `TASK_PENDING` and lands at
  `critical_leave` (rule 8).
- Owner exit (in `task_end`, not in `main`): treat each state as a stopped child, with the adopt sequence of
  `emit_task_adopt` (`adopt_regions`, `adopt_large_blocks`, `adopt_pages`, `adopt_free_lists`) and
  `give_stacks_back`. The state's objects leak as a stopped task's do; good enough for stage 1.

Built on linux-arm64 (5150b6d, 2208317):

- Lowering as planned, with one more side function per `share` (`share.seed`, copies the value on the state's stack
  and stores it with `shared_set_root`) and one per non-scalar reply (`change.discard`, entered with
  `shared_discard`, which consumes its value so the caller's RC does not drop the state's reply). The side function
  id is an `OInt` argument; codegen reads it from `int_values`, so it need not be folded.
- `TyMap` is not a problem for the walks: `lower_maps` (pass 5) retypes every map to a tuple of lists before codegen.
- `WALK_COPY` clones each object with `rt.clone` at its size-class words (`class_sizes[header >> 56] / 8`), then
  copies its children in place; inline and static values are returned as they are.
- Lock, unlock, make and enter are emitted inline in the builtin (threads.zt `emit_shared_*`), so a program without
  `share` builds byte-identical to main (checked on four tests/net programs). The lock is a three-state futex mutex
  with `FUTEX_PRIVATE`; macOS has no lock yet.
- Not done: owner exit (the state's context is never given back), abort in a step, macOS, x86-64, more than 7
  captures (codegen stops with `unreachable`), tests/net/shared.zt, fuzz shape, leak fixtures.

Built on linux-arm64, second session (e8a4661, 2084570, dcffd0c):

- Owner exit: a context slot `owned_states` (reserved only when `IrProgram.shares`, copied to `Asm.shares` before
  `new_rt`) heads a list linked through each state's `TASK_NEXT_FREE`; `task_end` pops each state after
  `stop_tasks` and calls `discard_record`, which unmaps the state's heap rather than adopting it (nothing can still
  reference it). 300 owners of a 50,000-string state: 8.5 MB RSS, 1.07 GB before.
- Abort in a step: `share` stores the owner's context base in the state's `TASK_SITE` (`SHARED_OWNER`); the abort
  routine sees no task closure and an owner, moves `sp` back to the caller's saved stack and renders from there, so
  the trace has the step's frames, the caller's and the asking task's spawn sites, and the caller's buffered output
  is flushed. That path ends the process without `stop_tasks`: a child waiting on the held lock would never end.
- `share` without `spawn` did not build: `task_fork_problem` is now an optional root of `shared_make` too.
- tests/net/shared.zt is golden (stdout, stderr, exit 1). It will fail on macOS and x86-64 until those have the lock.
- Seen, not changed: a task's stack cache starts empty (`reset_child_context` zeroes `TASK_CACHE`), so every
  grandchild maps a fresh 1 GB context and contexts are never unmapped: 40,000 rounds of spawn-inside-spawn reach
  84 TB of virtual size. D1 behaviour, not shared state.

Built on macOS and x86-64, third session (5294475, 7e43ae1):

- macOS lock: `wait_for_unlock` / `wake_one_waiter` (compiler/threads.zt) call `_semaphore_wait` /
  `_semaphore_signal` on the state context's `join_semaphore` when the target is Darwin, the futex otherwise. The
  Darwin shims save x1-x17, so the lock's x14 and x15 survive the call. A signal sent with nobody waiting is kept by
  the Mach semaphore; it causes one spurious retry later, also when the context is reused as a task, because join and
  park loops re-check their word.
- x86-64: the unlock stored XZR with `stlxr`, which compiler/x64_translate.zt refuses (`emit_store_exclusive`); it
  stores a zeroed x12 now. The futex lock translates as it is.
- Inliner: `enters_code` (compiler/inline.zt) did not count `SHARED_ENTER` / `SHARED_DISCARD`, which take a side
  function index rather than a closure, so a function asking a step was inlined as a leaf and the abort trace lost
  its frame under opt only. They count as calls now; tests/net/expected/shared.stderr has the full chain.
- Checked natively on macOS (tests/net/shared.zt equals golden, eight probe programs in opt and `--no-opt`) and with
  zt-x64-golden `shared` (3 pass) plus six probes in Docker amd64.

Seen, not shared state (both also on main without `share`):

- `--guard-heap` on macOS stops with "guard heap full" after about 1,500 spawn/wait rounds (`noshare1500.zt` fails
  with main's compiler on macOS, passes on Linux). Whether it is the 30k-object cap or a refused mapping is not
  known. Belongs to memory-safety stage 2.
- Peak RSS grows linearly with spawned tasks on both platforms: Linux 3.7 MB at 300 rounds and 18 MB at 1,500;
  macOS about 6x more (16 KB pages). It is D1's context cache above (grandchildren map fresh contexts, never
  unmapped). Owner exit does free states on macOS: the owner probe peaks at 63 MB (Linux 15.8 MB), against 1.07 GB
  on Linux before e8a4661.

Fourth session (7be666d, d3f9602):

- Docker and `--mac` verify passed on 423ba5e except one fuzz case whose `--guard-heap` side hit the 10 s limit
  under load; its guard binary is byte-identical to main's and the plain side takes 7 s too.
- More than 7 captures: `step_code` packs them into one `OTuple` before the lock and the side function reads them
  back with `OField`, so `shared_enter` passes at most the record and one value. tests/net/shared_captures.zt
  covers 9 Int captures, 8 mixed ones, 8 inside spawned tasks.
- A state that is a `Map` itself (votes.zt, cache.zt) stopped `lower_maps`: `shared_copy` has a map as its first
  argument and was taken for a map builtin. It is excluded there and goes through the tuple retyping like any value.
- Bytes: `expand_tasks` runs before `erase_bytes`, so `is_heap(TyBytes)` is false there. `share` kept the caller's
  object as the root and steps did not borrow Bytes parameters: a use after free, found by the new fuzz shape
  (5 of 200 cases). `needs_copy` counts `TyBytes`; shared_captures.zt has a `sha256` state that aborted before.
- Fuzz shape (tools/fuzz.zt `shared_round_trip`, in `main` only): `share` of a random value, a `change` and an
  `inspect` whose bodies use any visible variable except function-typed ones (rule 3 refuses those). 400 cases on
  macOS after the fix: 0 mismatched.
- tests/net/votes.zt and tests/net/cache.zt are the note's programs on `std.task`, each with its servers in spawned
  tasks on port 0 and clients in the same program; cache.zt adds an upstream counted by a second `Shared[Int]`.
  Same output on macOS, linux-arm64 and x86-64, in opt, `--no-opt` and `--guard-heap`.
- tests/leak/shared_state_leak.zt: one state, rounds of `change` with a bounded `Map[Str, List[Str]]` and an
  `inspect` returning a list. Flat peak RSS: macOS 1,584 KB at 1,000 and 4,000 rounds, linux-arm64 640 -> 768 KB,
  x86-64 1,176 KB both. Under `--guard-heap` it grows (1.0 -> 1.9 MB arm64), as the guard heap does not reuse.

### 12.6 Stage 2 built (2026-11-27)

Commits 897710a (front end), a39900d (lowering and runtime), fc9c428 (queue and hub golden), 618a611 (rule 9),
780a158 (pass return site), 245648e (fuzz shape, leak fixture).

- Front end: `wait_until` and `wait_within` in lib/std/task.zt; rules 2 and 3 apply to their steps as to `change`
  (fixtures e0224_wait_reply_conn, e0249_wait_local_fn, e0250_wait_within_effect).
- Lowering: each wait site gets side functions (the attempt, the finish); the waiter record lives in the waiting
  task's context, not in the state's heap as §6.2 first said, so a stopped or timed-out waiter unlinks a record it
  owns. After every `change` that applied, and after a wait's own try that applied, the changing thread runs the
  waiter pass under the lock. Sleep is the futex on Linux and the context's Mach semaphore on macOS, with a timeout
  for `wait_within`.
- Rule 9: a bss `census` word, tasks alive other than main in the high 32 bits and blocked tasks in the low 32 bits,
  each update one exclusive load/store pair. The update that can create the state (blocked + 1 or alive - 1) checks
  `low == high + 1` on the value it wrote. Counted: untimed `wait_until` sleeps and `wait` for a task; not counted:
  `wait_within`, I/O, sleeps, `stop`'s own join. A join hands its count over through a per-task `joined` word
  (free, waited, ended) so a child ending while its parent joins takes the parent's count off in the same update as
  its own alive - 1. The first detector swaps bss `everyone_waits` to 1 and aborts without `stop_tasks`.
  Golden: tests/net/everyone_waits.zt (a sleep detects), everyone_waits_end.zt (a task end detects),
  everyone_waits_join.zt (a join detects).
- Abort in a wait step run by another task's pass: the trace shows the step's frames, the `wait_until` call whose
  step ran, then the `change` that ran the pass and that task's spawn site (tests/net/wait_abort.zt). The pass call
  is a return site carrying the `change` site since 780a158; before, the `change` line was missing. Rule 6 reads
  "the task that asked": for a wait step run by a pass this is the changing task, with the waiter's call named once.

Gaps against §3.2, rules unchanged:

- Rule 9 says "the site of each wait". The report names the detecting task's wait (or none when a task end
  detects). Naming every blocked wait needs a registry of blocked tasks and their sites; later work.
- Output still in other tasks' buffers is lost on this report, as on an abort in a step: a stopped task does not
  flush (D1 behaviour; the main abort path with `stop_tasks` was tried and did not help).

Checked:

- tests/net/queue.zt and hub.zt: 200 runs each without a mismatch or hang on linux-arm64, x86-64 and macOS, before
  and after rule 9.
- At a539d69: Docker verify ok (native and `--no-opt` golden 746/0, wasm 344/0, fuzz seeds 1-5 x 200, 0
  mismatched), `--mac` verify ok (753/0, 745/0, wasm 344/0, stage2 == stage3), zt-x64-golden 1,121/0, compiler/rt.zt
  tests 7/0 (the pass and sleep labels are made only under `asm.shares`, so fingerprints stay as on main), and 8
  programs without `share` build byte-identical to main's on macOS, linux-arm64 and linux-x86-64.
- macOS opt and `--no-opt`: shared, votes, cache, shared_captures, queue, hub, the three everyone_waits programs and
  wait_abort equal their expected files; wait_abort also on linux-arm64 and x86-64 (5 runs each).
- Fuzz: `shared_round_trip` now ends in `change`, `wait_until` (step always `Some`) or `wait_within(0, ...)` (step
  `None` on a random condition), a third each; seeds 7-9 x 80 cases on macOS, 0 invalid, 0 mismatched.
- tests/leak/shared_wait_leak.zt: a worker blocked in `wait_until` and woken by `change`, a `wait_within(0)` that
  refuses, a `wait_until` that applies at once and a `wait_within(1)` that times out, replies `List[Str]`. macOS
  peak 1,664 KB at 1,000 and 4,000 rounds; `--guard-heap` 300 rounds runs.

Seen, not shared state: a task whose result holds heap objects (`List[Str]`, or a `Str` built from a reply) grows
macOS peak RSS by one 16 KB page per spawn/wait round, 17.5 MB at 1,000 and 65.5 MB at 4,000; a task returning
`"x${i}"` or an `Int` stays flat. Same numbers with main 9165051's compiler and no `share`. This is narrower than
§12.5's "context cache" reading of RSS growth; it belongs to D1 (cause not looked at; a guess: how `wait` takes over the child's result).

### 12.7 Stage 3 written (2026-11-27)

Branch `shared-docs` from main ce9a138. Names unchanged: `Shared`, `Change`, `share`, `inspect`, `change`,
`wait_until`, `wait_within` are now in SPEC and in `zontan doc std.task`, so changing them follows direction §6.4.

Written:

- SPEC §3 (`Shared` joins the handles), §7 (the step is the one lambda that may use no effect), §9 (the `std.task` row),
  §11 (the cost sentence).
- `lib/doc/std.task.md`: the table, a "Shared state" section with the rules; `lib/doc/std.net.md`: the `serve` paragraph
  no longer sends in-memory state to an `accept` loop.
- `lib/doc/http-server.md` rewritten on `serve` and `share` (the `answer` step, handlers in parallel, one new test);
  new topic `lib/doc/chat-hub.md` (the hub, one reader and one writer task per connection, four tests), listed in
  `lib/doc/topics`; `compiler/stdlib.zt` regenerated with `tools/embed.zt`.
- docs/concurrency.md (a "Shared state" section, the `serve` handler rule, "Not now", tests), docs/direction.md (§6.3,
  §6.4 "shared mutable memory", the glance row, the Windows ordering sentence, the give-up table row), docs/goals.md
  (checklist row), docs/capabilities.md §4.7, docs/notes/d2-parallel.md §2.1 (`Shared` is an OS-state value; a site
  reached from a step is decided by the gate). Rule 11 of §3.2 above is corrected the same way.

Known gaps stated in the docs: rule 9 names only the detecting wait; output in other tasks' buffers is lost on that
report. Not in the docs, not shared state: a task returning a heap `List[Str]` grows macOS peak RSS 16 KB per
spawn/wait round (§12.6).

Checked: a compiler built from this tree (`build compiler/zontan.zt`) passes the golden doc jobs for SPEC.md, every
`lib/doc/*.md` and `doc_cli` on macOS; the `http-server` program serves votes by curl and the `chat-hub` program
delivers a line between two `nc` clients. verify.sh was not run (documents and the embedded stdlib only).

### 12.8 Stage 4 numbers, part 1 (2026-11-27)

Branch `shared-numbers` from main 7390f2f. Part 1 only: the `kv_server` rows and the step probe. The hub row, the eval
tasks and the empty-`Shared` size are not measured yet.

`kv_server` (`bench/perf/kv_server`, scenario `kv_server` of `bench/perf/resources.zt`): one shared `Map[Str, Int]`, wrk
with `mixed.lua` (half `/get/<k>` read, half `/inc/<k>` update, 100 keys), 1000 keep-alive connections, 10 s, server on
2 cores, linux-arm64 container, one run:

| | requests/s | p50 ms | p99 ms | cpu us/request | peak MB |
|---|---|---|---|---|---|
| zontan, `Shared` | 361,616 | 2.48 | 10.1 | 5.5 | 79 |
| zontan, `server` (no state) | 354,801 | 2.57 | 5.47 | 5.6 | 75 |
| rust, `Mutex<HashMap>` | 352,090 | 1.91 | 41.58 | 5.6 | 102 |
| c++, `std::mutex` | 368,246 | 1.30 | 3.31 | 4.9 | 48 |
| go, `sync.Mutex` | 232,607 | 3.99 | 8.85 | 7.9 | 47 |

- Bar "within 1.05x of the same server without state": met (1.02x requests/s, 0.98x CPU per request; p99 differs between
  single runs, 10.1 against 5.5 ms, and one run cannot say whether that is noise).
- Bar "no worse than the plain server row is against C++, Rust and Go": met on requests/s (0.98x C++, 1.03x Rust, 1.55x
  Go) and CPU (1.12x C++, 0.98x Rust, 0.70x Go).

Step probe (`bench/perf/limits/shared_state/step.{zt,go,rs,cpp}`, macOS M4 Pro, native, 1,000,000 steps per task, `nice`,
best of 3, ns per step over wall time; each step adds a small `Int`):

| Tasks | zontan | go | rust | c++ | zontan / best |
|---|---|---|---|---|---|
| 1 | 8 | 1 | 4 | 4 | 8x (2x the best of Rust and C++) |
| 4 | 24 | 64 | 15 | 17 | 1.6x |

Bar "<= 1.25x the best of the three with a mutex, 1 and 4 threads": MISSED at both. Go's 1 ns is a loop the Go compiler
reduces below a real lock cost; the honest 1-thread comparison is Rust and C++, 2x. A step costs the lock plus the stack
switch and the copy walks of the capture and the reply, which `probe.c` priced at 35 ns for a 32-byte payload and which
is 8 ns here for an `Int`. Stage 5's three items (keyed waits, borrowed snapshots, parallel readers) do not shrink the
cost of one `Int` step, so the miss needs its own decision.

### 12.9 Stage 4 numbers, part 2 (2026-11-27)

Hub (`bench/perf/hub`: `hub.zt` adapted from `tests/net/hub.zt` (port and connection count read from stdin), `hub.go` with one goroutine per connection and a channel outbox,
`load.go`; scenario `hub` of `bench/perf/resources.zt`): the load program opens N clients, sends one line per
millisecond round-robin, counts the lines every client receives, and takes the latency of marked lines at every 50th
client. Server on 2 cores, load on the other 2, linux-arm64 container, 10 s, one run:

| clients | | delivered / expected | p50 ms | p99 ms | cpu us/delivery | peak MB |
|---|---|---|---|---|---|---|
| 1000 | zontan | 1,040,357 / 8,187,804 | 3690 | 10008 | 12.85 | 187 |
| 1000 | go | 8,615,376 / 8,615,376 | 3.11 | 18.04 | 2.17 | 38 |
| 100 | zontan | 989,604 / 989,604 | 1.20 | 5.28 | 12.29 | 16 |
| 100 | go | 868,032 / 868,032 | 0.17 | 0.60 | 3.53 | 8 |

- First version (one outbox list per client in a `Map[Int, List[Str]]`, the shape of `tests/net/hub.zt` and
  `lib/doc/chat-hub.md`): missed. It costs 12-13 us per delivery (5.9x Go at 1,000 clients) and saturates at about
  100,000 deliveries per second, one eighth of the load; lines are dropped at `OUTBOX_LIMIT` and the lag reaches
  seconds. The 100-client run keeps up but still costs 12.3 us (Go 3.5).
- Profile (`perf record --call-graph fp` in the container, load generator in the same container): at 1,000 clients 88%
  of the server's CPU is `rt.dup_items` and `drop` called from the `say` step. Reading a list out of a map
  (`next.outboxes[id].len()`, `next.outboxes[id].push(text)`) copies the list, up to 256 strings, once per recipient per
  line. Taking the key list first and moving `hub` into `next` before the loop changed nothing (still 88%). At 100
  clients, where the queues stay short, the profile is the cost of the design instead: 27% kernel wake-ups
  (`futex_wake` from `wait_until` and `rt.task_take_scalar`), about 32% the waiter pass (`take_outbox`'s copies,
  `dup_items`, `drop`), the rest `write` and TCP. The estimate of 1.6 us per wake covered only the first part.
- Second version (one shared log `List[Line]` with a first-index offset and a cursor per client in a `Map[Int, Int]`;
  a line is appended once, a waiter copies only the lines new to it, the log is cut by `LOG_LIMIT` lines when it
  passes twice that; this is `bench/perf/hub/hub.zt` now):

| 1,000 clients | delivered / expected | p50 ms | p99 ms | cpu us/delivery | peak MB |
|---|---|---|---|---|---|
| zontan, log | 9,975,842 / 9,979,011 | 51.8 | 237.9 | 2.01 | 171 |
| go | 8,570,421 / 8,570,421 | 2.79 | 15.52 | 2.17 | 38 |

- Bar "an explained loss on CPU": **better than the bar on CPU** (0.93x Go per delivery, one run) and lost on latency
  (p50 19x, p99 15x) and memory (171 MB against 38). Latency is the waiter pass: every line is applied to every waiter
  one after another under the lock, so the last client waits for 999 steps. 0.03% of the lines were dropped by the log
  cut.
- What this says: the cost was the program's list copying, not the runtime. It is also a trap for agents: a
  `Map[K, List[T]]` read copies the list, and the natural outbox hub is the slow one. `lib/doc/chat-hub.md` and
  `tests/net/hub.zt` now use the log form (topic text warns against a list per member; compiler built from the tree, golden
  761/0 on macOS, `tests/net/hub.zt` output unchanged in 5 runs, `nc` clients exchange lines). A language answer to the
  copy (a borrowed read of a map value) is open.

Empty `Shared` (`bench/perf/limits/shared_state/empty_{without,shared,shared_many}.zt`, macOS native, `/usr/bin/time -l`,
3 runs each): a program with one `share` of an empty `Map` peaks at 1.49-1.52 MB against 1.34 MB without it (+0.15-0.18
MB, which includes the first use of the runtime's lock and step stack); 1,000 `Shared` values peak at 99.8 MB, so one
costs 98 KB. Bar "<= 100 KB resident": met per value, with 2% to spare. What the 98 KB holds is not measured.

Eval tasks (`bench/tasks/029-chat-hub`, `030-job-queue`; `bench/README.md` program-task table): `task.md` in the
language-neutral form, hidden black-box tests in `cases.py`, references in Zontan, Go and Python. All three references of
each task pass `blackbox.grade` (the Python ones also through `bench/verify_refs.py`). `Server` in `bench/blackbox.py`
takes extra arguments for the job queue's worker count.

Agent eval (2026-11-27, Large as the harness runs it, 8 runs per cell, `bench/results/run-shared-state-eval.jsonl`):

| task | language | passed | first attempt | output tokens per pass (thinking) | doc calls | check calls |
|---|---|---|---|---|---|---|
| 029-chat-hub | zontan | 8/8 | 8/8 | 4632 (674) | 3.0 | 1.0 |
| 029-chat-hub | go | 8/8 | 8/8 | 4124 (686) | - | 1.5 |
| 029-chat-hub | python | 8/8 | 8/8 | 7018 (1640) | - | 1.4 |
| 030-job-queue | zontan | 8/8 | 8/8 | 8798 (2333) | 3.0 | 1.1 |
| 030-job-queue | go | 8/8 | 8/8 | 6350 (1253) | - | 1.1 |
| 030-job-queue | python | 8/8 | 8/8 | 7502 (1626) | - | 1.0 |

Zontan / Go output tokens: 1.12x (hub), 1.39x (queue), 1.28x over both (target <= 1.6x, met); thinking 0.98x and 1.86x.
Pass and first-attempt rates equal Go (16/16 each). No episode needed a second attempt. The runs
started after the `chat-hub` topic moved to the log form; the forms the agents chose were not inspected.

### 12.10 Map values in struct fields: two in-place losses (2026-11-27)

After stage 4 the user chose to fix the compiler before touching the step path. The step probe bar (<= 1.25x the
best mutex, §7) stays missed with an explanation: a step is about 1% of a `kv_server` request's CPU, and `kv_server`
met its bars. It is revisited only when a measured program is bound by step cost.

The 5.9x Go loss of the outbox hub (§12.9) is not a missing language feature. SPEC §11 already promises that
`m[k] = m[k].push(x)` is in place, also through a struct, and that a copy happens only when the old value is still
used. The `.len()` read of `next.outboxes[id]` already borrows. Two compiler gaps break the promise in the outbox
hub's two steps. Found with `zt-linearity` and `zontan ir --passes 30` on main 1350ca2:

| Shape | In place today |
|---|---|
| `next.outboxes[id] = next.outboxes[id].push(t)` alone, or in a loop | yes |
| the same on a bare `Map` with an `if m[id].len() < N` guard | yes |
| `if next.outboxes[id].len() < N { next.outboxes[id] = next.outboxes[id].push(t) }`, loop or not (`say`) | no: values array and list copied |
| `let w = hub.outboxes.get(id).unwrap_or([])`, then `let mut next = hub; next.outboxes[id] = []` | yes |
| the same with `if w.len() == 0 { return None }` between (`take_outbox`) | no: values array copied |
| the same early return on a bare `Map` | yes |

1. **Wrong lookup paired (compiler/map_takes.zt).** `take_in_func` pairs a put-back with the first lookup of the
   same map path and key that dominates it (`later_puts`, `all_put_back`). In the guarded `say` shape the guard's read
   takes the slot (used by `len`, then dropped), so the struct stays alive on the else path and every field is
   duplicated before `set_index`, which then copies the whole values list; the read on the right of `=` is left a
   plain read, so `push` copies the outbox list. Fix: pair a put with the nearest lookup. Skip a lookup when another
   movable lookup with the same names is dominated by it and dominates all of its puts. Rejected: allow a take only
   when the taken value flows into the put; that loses `let old = m[k]; m[k] = []`.
2. **A path where the struct only dies refuses the field take (compiler/rc.zt `reaches_put_back`).** A field take
   (`take v3 from v0.1`) needs every path from the read to put the field back with `set_field`. On the early-return
   path of `take_outbox` the struct is only dropped, so the take is refused, the map is duplicated, and the hole
   written by the map take copies the values list once per waiter per change. Fix: accept a path on which the base
   dies with no use besides its drop. Codegen already stores zero into a field taken without a put-back in the same
   block (`take_field_code`); whether the drop of such a struct skips the zero field must be checked first. This
   gap changes RC decisions in many programs, so the full verify, fuzz and guard-heap runs are the bar.

Bars: linearity clean and outputs unchanged on the six shapes above (fixtures); Docker and `--mac` verify, x64
golden; no regression in an A/B over `bench/perf`; the outbox hub of d19b521 measured again against the log form and
Go at 1,000 clients (`bench/perf/resources.zt`, scenario `hub`). The `chat-hub` topic keeps the log form unless the
outbox form reaches it.

### 12.11 Both gaps fixed, numbers (2026-11-27)

Gap 1: `compiler/map_takes.zt` `nearer_lookup_takes` (a5917e4). Gap 2: `compiler/rc.zt` `reaches_put_back` accepts a
successor where the base is not live-in, and the drop of a struct with a field take in the function now releases its
heap fields inline, skipping a taken field when it is zero (`compiler/codegen.zt` `fields_taken_from`, the same skip in
`drop_keeping_code`; wasm the same with `i64.eqz`). Before that, the plain drop routine released the zero field: a
segfault on arm64, a silent decrement of address 0 on wasm. Fixture `tests/native/map_values_in_fields.zt` covers the
six shapes; IR golden job `field_takes map_values` lists their `take`s (every struct shape takes the field `.1` and
the slot `[]`).

Checks: Docker verify golden 755/0, noopt 755/0, wasm 346/0, fuzz 1000 programs with one `--guard-heap` timeout under
load (seed 5 case 14: old and new compiler both run it in 2.7 s alone, seed 5 again alone 0 mismatched); `--mac`
verify ok (golden 762/0); x64 golden 1139/0; A/B over the 16 `bench/perf` programs against main 1350ca2: 0.97x to
1.02x, the four above 1.01x again with 15 runs: 0.995x to 1.008x.

Hub, same container and load as §12.9, one run each unless noted:

| clients | form | delivered / expected | p50 ms | p99 ms | cpu us/delivery | peak MB |
|---|---|---|---|---|---|---|
| 1000 | outbox (d19b521), before | 1,040,357 / 8,187,804 | 3690 | 10008 | 12.85 | 187 |
| 1000 | outbox, now (2 runs) | 9,284,030 / 9,983,007; 9,481,502 / 9,986,004 | 120.7; 108.9 | 551.1; 474.5 | 2.02; 2.05 | 176; 175 |
| 1000 | log, now | 9,983,166 / 9,985,005 | 50.1 | 232.8 | 1.98 | 171 |
| 1000 | go | 8,591,400 / 8,591,400 | 3.58 | 29.83 | 2.20 | 38 |
| 100 | outbox, now | 989,901 / 989,901 | 1.22 | 5.54 | 12.26 | 16 |
| 100 | log, now | 989,802 / 989,802 | 0.61 | 2.33 | 12.65 | 16 |
| 100 | go | 869,913 / 869,913 | 0.17 | 0.61 | 3.51 | 8 |

- The outbox hub's CPU per delivery fell 6.3x and now equals the log form (0.92x Go). The steps update in place.
- It still loses to the log form at 1,000 clients on delivery (5-7% of the lines dropped at `OUTBOX_LIMIT` 256) and
  latency (p50 2.2-2.4x). An outbox step pushes one line into 999 lists under the lock; the log form appends once.
  So the `chat-hub` topic and `tests/net/hub.zt` keep the log form.
- At 100 clients nothing changed: the queues stay short and the cost is the wake-ups (§12.9).

## 13. Waiter cost (design, 2026-11-27)

Branch `wakeup` from main 2e33b06. Design only; nothing in compiler/ changes here. Question: why does the hub cost
3.6x Go per delivery at 100 clients and 14-19x Go's p50 at 1,000, and what in the runtime fixes it.

### 13.1 Measured

New tool `zt-hub-prof/hub_prof.sh` (builds on the Mac, runs in the `zt-perf` image, server on cores
0-1 and load on 2-3 as `resources.zt` does, `perf stat` with futex tracepoints split by op, or `perf record -g fp`).
New reference `bench/perf/hub/hub.c`: the same log hub with one reader and one writer thread per connection, a mutex,
one futex word per writer, wake-ups issued after the unlock, the writer copying its lines under the lock. It is the
best a one-OS-thread-per-task runtime can do with this program shape. One run each, same container, 10 s:

| clients | program | cpu us/delivery (user, sys) | p50 ms | p99 ms | peak MB (VmHWM) |
|---|---|---|---|---|---|
| 100 | zontan | 13.83 (4.77, 9.06); 14.29 with `perf stat` | 0.65 | 2.44 | 7 |
| 100 | C threads | 5.89 (0.73, 5.16) | 0.34 | 39.33 | 3 |
| 100 | go | 3.24 (0.77, 2.47) | 0.16 | 0.56 | 8 |
| 1000 | zontan | 1.97 (0.31, 1.66) | 48.17 | 198.72 | 76 |
| 1000 | C threads | 2.21 (0.33, 1.88) | 2.90 | 34.61 | 27 |
| 1000 | go | 2.13 (0.52, 1.61) | 2.21 | 18.26 | 33 |

Peak here is the server's VmHWM; `resources.zt` reports the cgroup peak (171 MB at 1,000 clients), which also holds
socket buffers.

Counts per delivery at 100 clients (`perf stat`): 2.10 `FUTEX_WAKE`, 2.19 `FUTEX_WAIT`, 2.30 context switches, 1.00
`sendto`. A thread-per-connection program needs one wake, one wait and two switches.

Profile at 100 clients (`perf record`, self time):

| Where | Share | What it is |
|---|---|---|
| `rt.task_take_scalar` | 27.2% | not that routine: the pass and the sleep follow it in the image and have no symbol of their own. 89% of the samples are the walk to the tail of the waiter list in `shared_sleep` (one record per waiting task, each in its own 1 GB context, so every step of the walk misses): about 24% of the server, 3.3 us per delivery |
| `try_to_wake_up` from `futex_wake` | 21.4% | the pass's `FUTEX_WAKE` per applied waiter, issued under the lock, plus the lock's own wake-ups |
| `__wake_up_sync_key` (TCP) and the rest of the kernel | ~35% | `sendto`, loopback TCP, scheduler |
| steps (`wait.step`, `take_outbox`, `wait_until`) | 7% | the pure work |

At 1,000 clients no runtime routine stands out (`rt.task_take_scalar` 2.7%): waiters are behind, each wake carries
many lines, so CPU per delivery equals Go's. The latency is serialization: each line's pass runs 999 steps and issues
999 `FUTEX_WAKE` calls while it holds the lock (§6.2 says the waiters are woken after the release; the code wakes in
the pass); every woken writer then takes the lock again to copy its reply out (`wait.finish`), finds it held, sleeps
on the lock word and is woken by an unlock: the second wake and wait per delivery counted above. The C program,
whose wake-ups happen after the unlock and whose writers need the lock once, has p50 2.9 ms on the same load.

### 13.2 Options

| | Saves (100 clients) | Latency at 1,000 | Writer sees | Cost and risk |
|---|---|---|---|---|
| A. Tail link for the waiter list | the 24% walk | less time under the lock per re-wait | nothing | one word in the state record; the pass and the timeout unlink keep it |
| B. Wake after the unlock | nothing on CPU | the 999 wakes leave the critical section | nothing | the applied waiters are chained under the lock and woken after it; a waiter that applied may not reuse its record until its waker is done with it (an APPLIED word set under the lock, the wake word DONE set by the waker after it read the chain link) |
| C. Deliver the reply in the pass | one wake, one wait and two switches per delivery | the woken writer needs no lock | nothing (still a copy, rule 4) | the pass copies the reply into the waiter's heap by running the copy walk on the waiter's stack, far below the stack pointer it saved before it slept; the state-side reply and the kept captures are dropped in the pass; the waiter returns at once on DONE |
| D. One broadcast wake per pass | syscall entries only (`el0_svc` 2.8%); `try_to_wake_up` runs per thread anyway | as B | nothing | wakes waiters whose step said `None` (a job queue wakes every worker for one job) |
| E. Skip waiters whose part did not change | step calls only (7%); every hub waiter changes | none for the hub | needs keys named by the program: a language change | §8 item 2, §9 trigger |
| F. Steps outside the lock or in parallel | at most the 7% of steps | small on 2 cores | nothing | steps allocate in the state's one heap and change it in place; breaks rule 1's order or needs snapshots |
| G. The waiter copies out without the lock, the drop deferred | as C | as C | nothing | the reply is immutable while it waits, but its drop needs the lock later: leaks on `stop` (the hub stops every writer) and on task end unless both paths learn to drop it |

### 13.3 Pick: A + B + C

Together they make the runtime do what the C program does, minus nothing: one wake and one wait per delivery, no
wake-up under the lock, no second lock round trip for the reply, an O(1) re-wait. D, E and F save little or nothing
on this profile; G removes the same work as C with two new leak paths.

Mechanics (linux-arm64 first; nothing visible to programs, so none of it is expensive to reverse):

1. State record: `SHARED_WAITERS_TAIL` (address of the last `WAITER_NEXT`, or of the head) and `SHARED_WOKEN` (head of
   the chain of waiters applied by the running pass). Append is `*tail = waiter; tail = &waiter.next`; every unlink
   that removes the last record moves `tail` back.
2. Waiter record: `WAITER_APPLIED` (set under the lock by the pass or by the waiter's own first try),
   `WAITER_WAKE_NEXT` (the chain), `WAITER_SP` (stored by the wait helper before `shared_lock`), `WAITER_DELIVER`
   (address of the site's deliver routine, beside `WAITER_TRY`).
3. `wait.step` on `Some` sets the root, then delivers: a new builtin switches `sp` to `WAITER_SP - 64 KB` (room for
   `shared_sleep`'s frame, libSystem's frames on macOS and a signal frame; there is no `sigaltstack`), sets x28 to
   `DEPTH_BASE`, runs `WALK_COPY` of the reply type (it allocates in the running context, found by masking `sp`: the
   waiter's), stores the copy in `WAITER_REPLY` and switches back. The state-side reply and the kept captures are
   dropped by RC on the state's stack. The rule this adds to memory-safety §5.1: another thread allocates in a task's
   heap only while that task is parked in `shared_sleep` (or blocked in its own call, for its first try) and the state's
   lock is held; the task touches its heap again only after it sees DONE or takes that lock.
4. The pass links each applied waiter into `SHARED_WOKEN` instead of waking it, uncounts it for rule 9 as now, and sets
   APPLIED. `shared_unlock` (only in programs that wait) reads and clears `SHARED_WOKEN` under the lock, releases the
   lock, then for each record reads `WAITER_WAKE_NEXT`, stores DONE with release and wakes its futex (or signals its
   Mach semaphore); after the DONE store the waker reads nothing more from the record (a late wake on a reused record
   is a spurious wake, which every sleep loop already re-checks). `critical_leave` comes after the loop, so a `stop` of
   the waker cannot strand a waiter.
5. `shared_sleep` returns "applied" without the lock when it sees DONE. On a timeout or `TASK_PENDING` it takes the
   lock; if APPLIED is set it releases the lock, waits for DONE (its waker is past the unlock and does not block) and
   returns "applied"; otherwise it unlinks its record as now. The helper's done path reads `WAITER_REPLY` (already in
   its heap) and unlocks only when it came from its own first try. `wait.finish` and the waiter-side `SHARED_COPY` /
   `SHARED_DISCARD` go away.

Kept as they are: rule 1 (every step, wait steps included, runs under the lock in one order), rule 4 (the reply is a
copy), rule 5, rule 8 (a waiter stopped after its step applied loses a reply that is already in its heap), rule 9's
counting points, the abort path of a wait step (the pass is still a return site of the `change`). An abort inside the
deliver walk (out of memory only) would render from the waiter's context; it ends the process either way.

Targets: macOS uses the per-waiter semaphore for both the wake and the APPLIED-but-not-DONE wait; x86-64 gets the
same arm64 code through compiler/x64_translate.zt (no new instruction forms: loads, stores, `ldar`/`stlr`, `svc`); wasm
has no tasks (rule 10).

### 13.4 Bars

| Row | Bar | Reference |
|---|---|---|
| hub, 100 clients, CPU per delivery | <= 1.15x the C thread hub (about 6.8 us) | today 2.35x C; Go at 1.0x is out of reach with one OS thread per task: the C program is 1.8x Go |
| hub, 100 clients, latency | p50 <= 3x Go, p99 not above today's 2.4 ms | C 2.1x Go p50 |
| hub, 1,000 clients, CPU per delivery | <= 1.0x Go (kept) | today 0.92x |
| hub, 1,000 clients, latency | p50 <= 2x Go, p99 <= 3x Go | C 1.3x and 1.9x; today 22x and 11x |
| hub, 1,000 clients, delivered | 100% of expected (no cut lines) | today 99.97% |
| per delivery, 100 clients | about 1 `FUTEX_WAKE`, 1 `FUTEX_WAIT`, 2 switches (`perf stat`) | today 2.1, 2.2, 2.3 |
| `kv_server`, step probe, `tests/net/shared.zt` | unchanged within noise (no waiters: the new paths are not reached) | §12.8 |
| programs without `share`, and with `share` but no wait | byte-identical to main | §12.6 |

Not a bar: peak memory at 1,000 clients (76 MB VmHWM against C 27 and Go 33) is the cost of 2,000 task contexts
(d1-threads §9), not of waiting.

The 100-client CPU loss against Go stays an explained loss after this design. Removing it needs tasks that are not
OS threads (D1's decision, or §9's Elm-shaped service); that is not proposed here.

### 13.5 Stages and checks

| Stage | Content | Model |
|---|---|---|
| W1 | linux-arm64: items 1-5 of §13.3; `shared_pass` and `shared_sleep` get their own symbols (`rt.shared_pass`, `rt.shared_sleep`) so profiles stop naming `rt.task_take_scalar` | large high |
| W2 | macOS and x86-64; numbers (hub_prof at 100 and 1,000 clients for zontan, C, Go in one sitting; `resources.zt` hub and kv_server) and this section's results | large high, numbers mid medium |

Checks for each stage: Docker verify and `--mac` verify (fuzz shape `shared_round_trip` included), zt-x64-golden
`run.sh` only for x86-64; 200 runs each of tests/net/queue.zt, hub.zt, wait_abort.zt and the three everyone_waits
programs on linux-arm64, x86-64 and macOS with 0 mismatched and 0 hangs; tests/leak/shared_wait_leak.zt flat at 1,000
and 4,000 rounds; a new golden program where a waiter is stopped and another times out while a pass that applied
both is still waking (a `change` that applies hundreds of waiters, with `stop` and `wait_within(1)` racing it).

### 13.6 W1 built (2026-11-28)

Commit fc44815 on `wakeup`: items 1-5 of §13.3 on linux-arm64, with the darwin paths written (semaphore wake) and
checked on macOS. Two choices differ from the design text: the waiter record has no `WAITER_DELIVER` (`wait.step` is
per site and knows the reply type, so it runs the deliver walk itself), and the deliver runs on the waiter's own x28
instead of `DEPTH_BASE`, which keeps its frame budget. The link words are `rt.shared_links` (TAIL at 0, WOKEN at 8)
in the state record, reserved before `hot_end` so `reset_child_context` zeroes them.

Deviation from the §13.4 row "with `share` but no wait: byte-identical to main": such programs lose the old pass and
sleep routines and the 56 waiter bytes, because the `waits` flag (`share` and a wait site) now gates them. The change
is removal of unused code. Programs without `share` are byte-identical: 11 programs (net_echo, tasks, threads,
young_heap, serve, process_show, dead_spawn, inline_items_task, lent, net_bytes, http_server) x 3 targets (macos-arm64,
linux-arm64, linux-x86-64), main against `wakeup`, 33 of 33 equal.

Checks:

| Check | Result |
|---|---|
| Docker verify | ok: golden 756/0, noopt 756/0, wasm 346/0, fuzz seeds 1-5 200 each, 0 mismatched |
| `--mac` verify | ok: golden 763/0, noopt 755/0, wasm 346/0 |
| 200 runs each: queue, hub, wait_abort, everyone_waits{,_end,_join}, wake_race | macOS and linux-arm64 (Docker): 0 mismatched, 0 hangs, every program |
| `tests/leak/shared_wait_leak.zt` | peak 1,753,088 B at 1,000 and 4,000 rounds; `--guard-heap` 300 rounds ok |
| x86-64 | not run (W2: zt-x64-golden `run.sh` and the 200 runs) |

hub_prof, linux-arm64 in `zt-perf`, 10 s, one run each, against the §13.1 rows (zontan before, C, Go):

| clients | cpu us/delivery (user, sys) | p50 ms | p99 ms | peak MB |
|---|---|---|---|---|
| 100 | 5.58 (1.50, 4.08); 8.48 under `perf stat` | 0.22 | 0.84 | 7 |
| 1000 | 2.06 (0.29, 1.78) | 53.84 | 313.68 | 89 |

Per delivery at 100 clients (`perf stat`): 1.09 `FUTEX_WAKE`, 1.03 `FUTEX_WAIT`, 1.12 context switches, 1.00
`sendto` (before: 2.10, 2.19, 2.30).

Bars (§13.4):

| Row | Bar | Now | |
|---|---|---|---|
| 100 clients, CPU | <= 1.15x C (6.8 us) | 5.58 us = 0.95x C (was 2.35x) | met |
| 100 clients, p50 | <= 3x Go (0.16 ms) | 0.22 ms = 1.4x | met |
| 100 clients, p99 | not above 2.44 ms | 0.84 ms | met |
| 1,000 clients, CPU | <= 1.0x Go (2.13 us) | 2.06 us = 0.97x | met |
| 1,000 clients, p50 | <= 2x Go | 53.84 ms, 24x Go (2.21 ms); was 48.17 | missed, not better |
| 1,000 clients, p99 | <= 3x Go | 313.68 ms, 17x Go (18.26 ms); was 198.72 | missed, worse |
| 1,000 clients, delivered | 100% of expected | not measured (9,886,441 delivered; hub_prof does not print the expected count) | open |
| wakes, waits, switches per delivery | about 1, 1, 2 | 1.09, 1.03, 1.12 | met |
| no `share`: byte-identical | equal | 33 of 33 builds equal | met |

The 1,000-client latency did not move with the wake-up changes: at that load waiters are behind, each wake carries many
lines (0.02 futex calls per delivery), and the CPU is already at Go's. The remaining cost is queueing, not wake-ups;
W1 does not explain it. The 1,000-client numbers are one run each and fluctuate (second run under `perf stat`: p50
65.97 ms, p99 431.98 ms); the C and Go rows were not re-run in this sitting (W2 does that).

### 13.7 W2 checks and same-sitting numbers (2026-11-28)

x86-64 (`--target linux-x86-64`, amd64 Docker, emulated): zt-x64-golden 1141 pass, 0 fail; 200 runs each of queue, hub,
wait_abort, everyone_waits, everyone_waits_end, everyone_waits_join, wake_race: 0 mismatched, 0 hangs.

hub_prof, linux-arm64 in `zt-perf`, 10 s, one run each, all six in one sitting (nothing else on Docker):

| Clients | Lang | CPU us/delivery (user, sys) | p50 ms | p99 ms | peak MB |
|---|---|---|---|---|---|
| 100 | zontan | 5.50 (1.76, 3.75) | 0.32 | 2.96 | 7 |
| 100 | C | 4.84 (0.67, 4.17) | 0.34 | 39.14 | 3 |
| 100 | Go | 2.63 (0.63, 2.00) | 0.18 | 2.12 | 8 |
| 1000 | zontan | 2.05 (0.27, 1.79) | 47.09 | 233.58 | 84 |
| 1000 | C | 2.25 (0.34, 1.91) | 3.68 | 37.07 | 27 |
| 1000 | Go | 2.26 (0.50, 1.76) | 4.56 | 45.20 | 34 |

Against the §13.4 bars: 100 clients CPU 1.14x C (bar 1.15x, met, narrowly; 5.58 in the W1 run was 0.95x against an
older C number), p50 1.8x Go (bar 3x, met), p99 2.96 ms (not above 2.44 ms: missed in this run by 0.5 ms; C was 39 ms
in the same sitting). 1,000 clients CPU 0.91x Go (met); p50 10x Go and p99 5x Go (bars 2x, 3x: missed, as in W1).

Delivered vs expected, 1,000 clients, zontan (hub_prof now prints `expected`): 9,204,740 of 9,957,033 = 92.4% in a
second run (p50 89.11 ms, p99 449.70 ms, so latency varies 47-89 ms between runs). The shortfall is messages still
queued when the 10 s window ends, which is the same queueing as the latency miss, not lost deliveries; not checked by a
drained run.

## Sources read and not opened

Read: this repository (SPEC, direction §6.3-§6.4, d1-threads, d2-parallel, memory-safety §5.1, web §3.1, capabilities,
its compiler and runtime code); the opening of the note ("What was checked for this note") lists what was run, namely
the stubs and four programs in `docs/notes/shared-state/` and the C probe `probe.c`. No specification, paper or manual
is named as read. Named as prior art with no record of what was read of each: Go's channels, goroutines, `sync.Mutex`
practice and deadlock detector (§2 Reading, §3.2 rule 9), the `Mutex[T]` guard of Rust and Go (§2), and Elm's
architecture behind option D (§2, §9). Go, Rust and C++ are measured as black boxes in programs written here
(`step.{go,rs,cpp}`, `hub.go`, `hub.c`, with `wrk` and `perf`; §12.8-§13.7), although the opening says Go was not
measured. No record of what was not opened. Section added 2026-12-10 from the note's text and its commit messages; the
sessions that wrote the note kept no reading list.
