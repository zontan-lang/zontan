# Operating-system primitives: the core removes the ceiling

Status: APPROVED by the user 2026-11-30 (the ten points of §10 and the stage order of §9), on branch `core-ceiling`
(from main 296aa4c). Stage 1 (signals) is built and merged (5edfe6f); stages 2 to 6 follow the pilot library of
[direction](../direction.md) §8, gate 3 (order changed 2026-11-30). Stages 2 to 5 are merged; stage 6 (numbers,
audit, documents) is §7.5 and §8.1, with the missed bars in [goals](../goals.md#missed-bars). §11 is a separate proposal and is not approved.

Why: four shapes of the [catalog](../shapes.md) are tagged `none`: no program can write them, because the
operating-system capability is not reachable from std and there is no FFI (S32 signals, S34 UDP and unix sockets,
S38 raw terminal, S40 child pipes). A fifth capability, reading and writing a file at an offset with sync and
locks, is what a `sqlite` library outside the repository needs before its first line. A library has no `std.native`
([subdir-import](subdir-import.md) §6), so these five are things only the core can give. This is step 1 of the order
in [goals](../goals.md#general-purpose-coverage).

What it does not do: step 1 takes "writable" from 85.7% to 90.5% (95 of 105), not to 100%. The `beyond` rows remain:
S33 `tls server`, S41 `image codecs`, S42 `archives`, S43 `sqlite`.

Every design point was decided for agents; the reason follows the pick. §10 lists what is expensive to reverse.

## Decisions at a glance

| Question | Decision |
|---|---|
| Signals, model | a signal is a value a task waits for; no callback, no Zontan code ever runs in a handler |
| Signals, surface | `std.env`: `enum Signal`, `wait_signal(signals) -> Signal`, `wait_signal_within(signals, millis) -> Option[Signal]`, effect `env` |
| Signals, default action | unchanged until the first wait that names a signal; from then on that signal no longer ends the program |
| Child pipes, surface | `std.process`: `start(cmd) -> Result[Child, Str]`, `next_event(child) -> ChildEvent` (a line of stdout, a line of stderr, or the exit), `write`, `close_input`, `wait`, `stop`, `send_signal` |
| Child pipes, two streams | one runtime poll loop behind `next_event`: the program never chooses which pipe to read, so it cannot deadlock on the other |
| UDP | `std.net`: `udp_bind`, `udp_connect`, `send`, `send_to`, `receive_from`, with `UdpSocket` and `Datagram` |
| Unix sockets | `connect_unix(path)` and `listen_unix(path)` return the existing `Conn` and `Listener`, so `read`, `write`, `serve` and the HTTP functions work on them unchanged |
| Unix sockets, policy | a grant of its own, `--allow-net=unix:<path>`; a bare `--allow-net` and file grants never open one |
| Raw terminal | `std.io`: `raw_mode(on)`, `read_key() -> Key`, `read_key_within(millis)`, `terminal_size()`; a resize arrives as a `Key`; the runtime restores the terminal on every exit path |
| File offsets | `std.fs`: `open(path)`, `read_at`, `write_at`, `size`, `truncate`, `sync`, `sync_dir`, `try_lock`, `try_lock_shared`, `unlock` on the existing `File` |
| Locks | byte ranges, never blocking, bound to the open file (not to the process), so two tasks exclude each other and a `sqlite` library meets the `sqlite3` program on the same bytes |
| Effects | no new effect: `env`, `process`, `net`, `io`, `fs` |
| wasm, web | every new function is a build error, as `std.net` and `std.task` are |
| Bars | time and resources against the best of C/C++, Rust and Go, not Go alone (§7) |
| Memory safety | new intrinsics are total from the start (they check their own buffer bounds); a stage is done only under `--guard-heap`, a fuzz shape and a re-run of the `std.native` audit (§8) |
| Order | signals, child pipes, UDP and unix sockets, raw terminal, file offsets, then numbers and documents (§9) |

## 1. Signals (S32)

### 1.1 Surface

```
module env

pub enum Signal { Interrupt, Terminate, Hangup, User1, User2 }

pub fn wait_signal(signals: List[Signal]) -> Signal uses env {}
pub fn wait_signal_within(signals: List[Signal], millis: Int) -> Option[Signal] uses env {}
```

`Interrupt` is SIGINT (Ctrl-C), `Terminate` SIGTERM, `Hangup` SIGHUP, `User1` and `User2` SIGUSR1 and SIGUSR2.

```
fn main() -> Result[Unit, Str] uses net, task, env, io {
    let listener = listen("0.0.0.0", 8080).map_err(net_text)?
    let mut config = load_config()?
    let mut server = spawn(fn() { serve(listener, 64, fn(conn) { handle(conn, config) }) })
    while true {
        match wait_signal([Hangup, Interrupt, Terminate]) {
            Hangup => {
                config = load_config()?
                stop(server)
                server = spawn(fn() { serve(listener, 64, fn(conn) { handle(conn, config) }) })
            },
            _ => break,
        }
    }
    stop(server)
    print("stopped")
    Ok(())
}
```

A job loop uses the timed form as its sleep, so a signal cuts the pause and never the job:

```
while true {
    run_job()?
    match wait_signal_within([Interrupt, Terminate], 60000) {
        Some(_) => break,
        None => {},
    }
}
```

### 1.2 Decisions

1. **A value a task waits for, not a callback.** A callback would run Zontan code at an arbitrary instruction of an
   arbitrary task: reference counts are not atomic, each task allocates from its own heap, and the context block is
   found by masking `sp`. Nothing in the language could make such code safe, and a callback could not change the
   program's state anyway (values, no references). Waiting keeps every rule of [concurrency](../concurrency.md) as it
   is. It is also what a model writes in Go (`<-sigs`).
2. **Module `std.env`, effect `env`.** `std.env` holds what the outside hands the program and how the program ends
   (`args`, `getenv`, `exit`); a signal is the outside asking it to stop or reload. `env` never trips the static gate
   and `args()` and `exit()` are always allowed under a run policy; receiving a signal joins them, since it reaches
   nothing outside the process. Rejected: a ninth effect `signal` (a new word in SPEC §7, in every manifest and in
   every `uses` list of a service, to say something no run policy would ever deny); `process` (its gate wants
   `--allow-run`, so a sandboxed server could not shut down cleanly); `task` (a single-task job loop would declare
   `task`). A model's first guess is `import std.signal` or `std.process`: the E0204 text and the unknown-name hint
   name `std.env`, and `SIGTERM`, `SIGINT`, `SIGHUP` get a hint to the variant.
3. **An enum, not numbers.** `wait_signal([9])` cannot be written; a `match` on the result is checked; numbers
   differ between Linux and macOS (SIGUSR1 is 10 and 30) and the program never sees them.
4. **The claim is the first wait.** Until a task first waits for a signal, that signal does what it does today
   (SPEC: a signal from outside ends the whole program). The first `wait_signal` or `wait_signal_within` naming it
   claims it for the rest of the run: arrivals are remembered (one pending mark per signal, as the kernel itself
   coalesces them) and handed to a waiter. No third function to "register": a model forgets it, and then the
   first wait would race the first signal. The cost is the window between program start and the first wait, in which
   SIGTERM still ends the program; `wait_signal_within(signals, 0)` at the top of `main` claims early when that
   matters (documented with the pattern).
5. **One waiter gets each arrival.** With several pending, the wait returns the first in its own list's order. Two
   tasks waiting for the same signal: one of them gets it, unspecified which.
6. **Wrong calls abort at the call site**, as wrong `serve` and `wait` calls do: an empty list, a negative `millis`.
7. **No `Resize`, no `Child`, no `Pipe`.** A terminal resize arrives through `read_key` (§4), because a program
   blocked on a key could not also wait for a signal; children are waited for by handle (§2); a write to a closed
   pipe or socket stays an error value. SIGQUIT keeps its default, so Ctrl-\ still ends a program that claimed
   Ctrl-C and then hung.
8. **`stop` of a waiting task works** as for any blocked task. In tests, `run("sh", ["-c", "kill -TERM $PPID"])`
   sends the signal; no `raise` and no `kill(pid)` is added (other processes are protected,
   [capabilities](../capabilities.md) §1).

### 1.3 Runtime

As built in stage 1 (the first draft of this section planned Mach semaphores and a "mutual" mask; both changed, see
below).

- **Code**: `compiler/signals.zt` emits four routines, only when the program calls `wait_signal` or
  `wait_signal_within` (`asm.signals`, set from the called builtins): the handler, `signal_claim`, `signal_take` and
  `signal_sleep`, called by `bl` from the `std.native` intrinsics `sys_signal_claim`, `signal_take` and
  `signal_sleep`. The wait loop is Zontan, at the end of `lib/runtime.zt` (`signal_before`). A program that claims
  nothing is byte-identical to one built before stage 1 (checked on macOS, Linux arm64 and x86-64), except that
  macOS thread programs carry the new stop-signal number.
- **One word**: the pending word in `.bss` holds bit `1 << signo`. Every signal used (HUP 1, INT 2, TERM 15, USR1
  10 or 30, USR2 12 or 31, and WINCH 28 for §4) is below 32, so one 32-bit futex word holds them all. The runtime maps
  the enum to the number of the target OS; the program never sees a number.
- **Handler**: an atomic OR of the signal's bit into the word, then a wake of every waiter on it. Linux arm64: `futex`
  wake (`FUTEX_WAKE_PRIVATE`, all waiters). x86-64: the handler is native code emitted by the translator at the
  handler's word (`lock cmpxchg` loop, `futex` wake), because translated arm64 would use the interrupted thread's
  spill area. macOS: `__ulock_wake(UL_COMPARE_AND_WAIT | ULF_WAKE_ALL)` through a shim that saves and restores
  `errno`. It touches no heap, no count and no context block.
- **macOS uses `__ulock_wait` / `__ulock_wake`, not Mach semaphores.** A semaphore cannot wake every waiter without
  losing a wakeup: a `signal_all` before the waiter blocks is lost, and a counted signal wakes the wrong waiter and
  then ping-pongs. The ulock calls have futex semantics (compare the word, then sleep); libc++'s atomic wait uses the
  same exports of libsystem_kernel.
- **Claim**: `signal_claim(signo)` returns at once when the signal is installed; otherwise it ORs the bit into
  `claimed` (read by the spawn path), calls `sigaction` with `SA_RESTART` and the runtime's stop signal in the mask,
  and ORs the bit into `installed`.
- **Waiter**: for each signal in the list's order, take its bit out of the word (`signal_take` clears the bits asked
  for and returns the old word); the first one found is the result, and the bits of the others stay pending (item 5
  of §1.2). If a wanted bit arrived between two takes, take again; otherwise sleep on the word with the old value
  (`futex` wait, `__ulock_wait` in microseconds) in chunks of at most 3,600,000 ms, and loop. No thread, no pipe and
  no descriptor is added to the program.
- **A waiter stopped between `signal_take` and its return loses that signal.** `signal_take` clears the bit before
  the result reaches the caller, and `stop` can land in that window. Decision: accepted and not guarded. A critical
  section around the take would add a runtime cost to every wait for a window of a few instructions, and the lost
  signal only matters when the stopped task was the one waiting for it; a program that stops its signal waiter
  (the reload pattern in `lib/doc/signals.md` stops the server task, not the waiter) re-claims on the next wait.
  Revisit if D1b safepoints make the section free.
- **macOS stop signal moved from SIGUSR1 to SIGURG.** `stop` signalled a task's thread with SIGUSR1, which would
  swallow `User1`. SIGURG is ignored by default and has no other use here (Go made the same choice for its preemption
  signal). Linux keeps 33.
- **Masks**: this handler has the stop signal in its mask, so a `stop` that redirects the saved `pc`
  ([d1-threads](d1-threads.md)) never lands inside it. The stop handler's own mask is left as it was: this handler
  running inside the stop handler touches one word and is harmless. Under D1b (stops at safepoints, memory
  `project-d1b-safepoint-stop`) the handler is a section without polls and nothing else changes.
- **Interrupted system calls.** The handler runs on whichever thread the kernel picks. `SA_RESTART` restarts `read`,
  `write`, `accept`, `connect` and `wait4`, but not `poll`, a `futex` or ulock wait, a Mach wait, nor `recv` and
  `send` on a socket with `SO_RCVTIMEO` / `SO_SNDTIMEO` on Linux. Audit of every blocking call site of
  `lib/runtime.zt`, `lib/std/tls.zt` and the assembly runtime: the `poll` callers (`serve_threads`, `pipe_through`,
  `reaped_before`, `sleep_for_millis`, TLS `wait_readable`), every futex and Mach semaphore wait of
  `compiler/threads.zt` and `compiler/regions.zt` sit in loops that re-check their state, so an `EINTR` costs one turn
  of the loop. The one leak was `recv` and `send` on a socket with a timeout: `NetOther("...: Unknown error 4")`
  reached the program (`tests/net/signals_interrupt.zt` failed 3 of 3 runs on Linux arm64). Fix: `sys_read`,
  `sys_write` and `sys_send` retry on `EINTR` when `asm.signals` is set (the retry label sits before the argument
  loads, because the macOS libc call clobbers `x0`-`x3`). `accept` is not retried: it has no socket timeout and
  `SA_RESTART` restarts it. `connect` is not restarted on macOS (the storm test found `Unknown error 4` from
  `connect` in 133 of 150 rounds): the handshake goes on in the kernel, so the runtime waits for the descriptor to
  become writable with `poll` and asks `connect` again; `EISCONN` counts as done only after `poll` reported the
  descriptor ready, because on macOS a connecting socket also answers `EISCONN`, and `poll` itself is cut short
  by the storm (`connect_through_signals` in `lib/runtime.zt`).
  Known trade-off: a retried `recv` restarts its timeout, so a continuous storm of signals can stretch a
  `set_timeout` read beyond its time; macOS `SA_RESTART` behaves the same way. Test: a signal storm (10,000 signals
  while the net, task and process suites' programs run) must change no output.
- **`sys_spawn`** ([process](../process.md) §8) said "no signal mask: the runtime installs no handler that runs
  code". That is no longer true when a signal is claimed, and the vfork child must not run this handler (memory is
  shared, so it would set the parent's pending bit). On Linux, when `claimed != 0`, the parent blocks all signals
  around the `CLONE_VM | CLONE_VFORK` start (`rt_sigprocmask`, 135; x86-64 14); the child sets `SIG_DFL` for each
  claimed signal only (an unclaimed signal keeps what it inherited, such as `nohup`'s `SIG_IGN`) and restores the old
  mask before `execve`, since the mask survives `execve`; the parent restores it after the clone. A program that
  claims nothing pays one load and branch. macOS `posix_spawn` needs nothing: `execve` resets caught signals.
- **Run policy and sandbox**: always allowed; no flag. `rt_sigaction` and `futex` pass the seccomp filter today;
  Landlock's signal scope restricts sending, not receiving.
- **Targets**: Linux arm64 `rt_sigaction` 134, `futex` 98; x86-64 13 and 202 through the translator, with the
  `sa_restorer` the x86-64 kernel requires (as the stop handler has); macOS `_sigaction`, `___ulock_wait`,
  `___ulock_wake`. wasm: `wasm_binary` refuses `wait_signal`; web: `wait_signal` and `wait_signal_within` join the
  blocking list of E0304.

## 2. Child pipes (S40)

### 2.1 Surface

```
module process

pub struct Child { pid: Int, state: List[Int] }
pub enum ChildEvent { Stdout(Str), Stderr(Str), Exited(Int) }

pub fn start(cmd: Command) -> Result[Child, Str] uses process {}
pub fn start_with_input(cmd: Command) -> Result[Child, Str] uses process {}
pub fn next_event(child: Child) -> ChildEvent uses process {}
pub fn next_event_within(child: Child, millis: Int) -> Option[ChildEvent] uses process {}
pub fn write(child: Child, text: Str) -> Result[Unit, Str] uses process {}
pub fn close_input(child: Child) -> Unit uses process {}
pub fn wait(child: Child) -> Output uses process {}
pub fn stop(child: Child) -> Unit uses process {}
pub fn send_signal(child: Child, signal: Signal) -> Unit uses process {}
```

```
fn supervise(name: Str, cmd: Command) -> Unit uses process, io, time {
    while true {
        match start(cmd) {
            Err(why) => eprint("${name}: ${why}"),
            Ok(child) => while true {
                match next_event(child) {
                    Stdout(line) => print("[${name}] ${line}"),
                    Stderr(line) => eprint("[${name}] ${line}"),
                    Exited(status) => {
                        eprint("${name} exited ${status}")
                        break
                    },
                }
            },
        }
        sleep_millis(1000)
    }
}
```

### 2.2 Decisions

1. **Events, not two streams.** [process](../process.md) §8 planned `read_lines(child)` over stdout. A child has two
   output pipes and Zontan has no `select` ([shared-state](shared-state.md) §9): a program reading one pipe blocks
   while the other fills, and the line a task waits for ("listening on ...") is as often on stderr as on stdout.
   One function returns the next thing that happened, a line of either stream or the exit, from one poll loop in the
   runtime. The program cannot deadlock, cannot forget to reap, and sees the streams apart (a child speaking a
   protocol on stdout and logging on stderr stays readable). `serve` is built in for the same reason: a correct loop
   needs what a program cannot express.
2. **Lines.** `Stdout(line)` and `Stderr(line)` carry one line without its ending, under the rules of `Lines`
   ([bytes](../bytes.md) §1): a last line without a newline is delivered at the end of the stream; invalid UTF-8
   becomes U+FFFD as in `run`. Binary or prompt-shaped output (no newline) is "Later" (§2.4).
3. **Memory is bounded.** The runtime reads a pipe (64 KiB at a time) only when that stream has no complete line
   queued, so a `Child` holds at most one read plus its longest line per stream, however long the child runs.
   Nothing is read between calls: a program that stops calling `next_event` lets the child block on a full pipe, as
   in every language; the documents say to drain in a task.
4. **`Exited(status)`** comes when the child has exited and what its pipes held is delivered. The status is `run`'s
   (128 + the signal number when killed). Output a grandchild writes after the child's exit is dropped and the pipes
   are closed, so `sh -c 'sleep 100 &'` cannot hold the program. After `Exited`, `next_event` returns it again.
5. **`show_output: true`** gives the child this program's stdout and stderr; the only event is `Exited`.
6. **Standard input.** `start` keeps `run`'s rule: the child reads `Command.stdin`, then end of input (at once by
   default), so a child that reads its input never hangs the program. `start_with_input` keeps the input open after
   that text: `write` sends more, `close_input` ends it. `write` on a child from plain `start` is an `Err` that names
   `start_with_input`: the mistake fails loudly instead of hanging. Two functions and not a `Command` field: a new
   field breaks every `Command { .. }` literal.
7. **`write` never deadlocks**: while the child's input pipe is full the runtime keeps draining its output into the
   event queue (this is the one place the bound of item 3 grows, by what the child writes during that call).
8. **`wait(child) -> Output`** blocks until the exit and returns the status with every line not yet taken, so
   `start` then `wait` equals `run`. **`stop(child)`** kills (SIGKILL), reaps and returns; calling it twice is fine.
   The names are std.task's because the meaning is the same; std functions are picked by the first argument's type
   (SPEC §9). A gentle stop is `send_signal(child, Terminate)`, then `next_event_within`, then `stop`.
9. **`timeout_millis` with `start` is an `Err`** that names `next_event_within` and `stop`: a deadline needs
   someone waiting, and a silent one would kill only when the program next looks.
10. **Lifetime, as for tasks.** A child belongs to the task that started it; using it from another task aborts at
    the call site. A task or `main` that ends in any way stops the children it started and did not wait for. No
    child outlives the program's normal end or its abort. (Killed by SIGKILL itself, the program leaves them, as on
    every system; Linux's parent-death signal is not used because macOS has no equal.)
11. **`send_signal`** reaches only this program's own children; a child that has exited is not an error. Process
    groups stay "Later": S40 does not need them.

### 2.3 Runtime

- `start` is `run`'s start: the same checks, lookup, pipes, `sys_spawn` and messages. Under a run policy it passes
  the same wrapper as `run` (`--allow-run` match without `PATH` search, environment filter, `dir` check), and the
  child is bound by the kernel layer ([sandbox](../sandbox.md)). Nothing new is granted.
- **Exit without polling the clock.** `run` with a deadline sleeps 1 to 50 ms between `wait4(WNOHANG)` calls. A
  `Child` instead holds a descriptor that becomes readable at exit and sits in the same poll as the pipes: Linux
  `pidfd_open` (434 on both architectures; `ENOSYS` before 5.3 falls back to `run`'s backoff), macOS a `kqueue` with
  `EVFILT_PROC` and `NOTE_EXIT`. `run` with a deadline moves onto the same mechanism (its 50 ms worst case goes
  away). Probe done in stage 2 (C program, macOS 26 arm64): `poll` on a kqueue descriptor that watches `NOTE_EXIT`
  reports `POLLIN` at the child's exit, so the pipes stay in `poll` and the kqueue is one more entry; registering an
  already-exited (zombie) pid fails with `ESRCH`, which falls back to `run`'s `wait4(WNOHANG)` backoff, as `ENOSYS`
  does on Linux; a new kqueue descriptor is already close-on-exec.
- **State**: one child table for the whole program in `.bss` (`CHILD_LIMIT` words), not one per task. An entry is
  `context_base | pid`: contexts are aligned to `CONTEXT_SPAN` (2^30), so owner and pid share one word, and claim
  (compare-and-swap of an empty word) and clear are single-word atomics. Reason: in threads mode `main`'s end only
  calls `exit_group`, and "no child outlives the program" needs `main`'s end to reach the children of every task.
  The `Child` value holds no index or generation: its `state` is one shared list (owner, the runtime's I/O record,
  final status), so every copy sees the final status and a stale copy cannot be misdirected. Descriptors are
  close-on-exec.
- **Tasks**: the exit path of a task (return, abort, `exit`, `stop`) already closes the descriptors it owns; it now
  also kills and reaps its children (its own table entries). `main`'s end and an abort that ends the program kill and
  reap every entry. Using a `Child` from a task that did not start it aborts at the user's call site (each child
  function checks the owner first). The abort path was checked by hand only, in both modes: no golden test can run a
  check after an abort (a `.cmd` file stops at a non-zero exit, and a program cannot learn its own path to restart
  itself); `tests/capabilities/child_end.cmd` covers return, `exit` and a task still running at `main`'s end.
- New system calls: Linux `pidfd_open`; macOS `_kqueue`, `_kevent`. `send_signal` is the existing `sys_kill`.
- **`FROM scratch`**: unchanged cost. S40 is tagged `process` like S36 (a program that starts other programs needs
  them in its image); it raises "std and `std.process`" and "writable", not the std number.

### 2.4 Later, each with its trigger

- Bytes from a child (`Chunks`-like events, exact-count reads for framed protocols such as LSP): a task that pipes
  binary data through a program. Newline-delimited protocols (MCP over stdio) work in step 1.
- A process group per child and killing its tree: a supervisor whose children start their own.
- Merged stderr, an empty environment, a pseudo-terminal for the child: a concrete task.

## 3. UDP and unix sockets (S34)

### 3.1 Surface

```
module net

pub struct UdpSocket { fd: Int, port: Int, peer: Str }
pub struct Datagram { data: Bytes, host: Str, port: Int }

pub fn udp_bind(host: Str, port: Int) -> Result[UdpSocket, NetError] uses net {}
pub fn udp_connect(host: Str, port: Int) -> Result[UdpSocket, NetError] uses net {}
pub fn send(socket: UdpSocket, data: Bytes) -> Result[Unit, NetError] uses net {}
pub fn send_to(socket: UdpSocket, host: Str, port: Int, data: Bytes) -> Result[Unit, NetError] uses net {}
pub fn receive_from(socket: UdpSocket) -> Result[Datagram, NetError] uses net {}
pub fn set_timeout(socket: UdpSocket, millis: Int) -> Result[Unit, NetError] uses net {}
pub fn close(socket: UdpSocket) -> Unit uses net {}

pub fn connect_unix(path: Str) -> Result[Conn, NetError] uses net {}
pub fn listen_unix(path: Str) -> Result[Listener, NetError] uses net {}
```

### 3.2 Decisions

1. **UDP: one socket type, two ways to make it.** `udp_bind(host, port)` is the service and the general client
   (`udp_bind("0.0.0.0", 0)`, then `send_to` and `receive_from`). `udp_connect(host, port)` fixes the peer: the name
   is resolved once and the policy is checked once, so a metrics client pays one `send` per datagram (StatsD's hot
   path). `send` on a socket without a peer and `send_to` on one with a peer are `Err(BadAddress)`. `receive_from`
   on a connected socket returns only the peer's datagrams (the kernel filters).
2. **Datagrams are `Bytes`.** A datagram longer than 65,507 bytes is `Err(BadRequest)` before any system call;
   `receive_from` uses a 65,536-byte buffer, so nothing is ever cut. `Datagram.host` is the sender's address as
   text, never a name (no reverse lookup).
3. **Not now**: broadcast, multicast, socket options; unix datagram sockets (`/dev/log`): syslog over UDP covers
   the shape. Trigger: a task that names one of them.
4. **Unix sockets return `Conn` and `Listener`.** Everything a program knows about a connection then works:
   `read`, `write`, `read_bytes`, `set_timeout`, `accept`, `serve`, and `write_request` and `read_response` (the
   Docker and containerd APIs are HTTP over a unix socket). `Listener.port` is 0 and `Conn.peer` is the path.
5. **`listen_unix`** on a path that exists is `Err(AddressInUse)`, as in Go; the program removes a stale socket
   with `remove_file`. `close_listener` removes the path it made. A path longer than the system's limit (103 bytes
   on macOS, 107 on Linux; the rule is the smaller, on both) and Linux abstract names are `Err(BadAddress)`.
6. **TLS over a unix socket** is not offered (`start_tls` works on any `Conn` already, for the rare case).

### 3.3 Run policy and sandbox

- **UDP** uses the grants TCP uses: `udp_connect` and every `send_to` are checked on the host as written, before
  any DNS query, against `--allow-net=<host[:port]>`; `udp_bind` is checked as `listen`. A grant does not say TCP or
  UDP (nor does Deno's). `receive_from` acts on a handle the program holds.
- **Unix sockets get their own grant: `--allow-net=unix:<path>`.** One effect keeps one flag, so the static gate
  E0302 is unchanged. A bare `--allow-net` does not grant them, and no `--allow-read` or `--allow-write` does:
  [sandbox](../sandbox.md) §3.5 already refuses to let a network grant open `docker.sock`. The path is compared as
  text after dropping `.` and empty components, like a path grant of `--allow-run`; a unix grant beneath a
  `--allow-write` grant is a usage error for the same reason as there (the program could put a link to another
  socket in its place).
- **Linux kernel layer.** seccomp refuses `socket(AF_UNIX)` today; it is allowed only when the policy holds a unix
  grant. Landlock up to ABI 6 does not mediate `connect` on a pathname socket (to re-check against the kernel
  documents when stage 3 starts, and to use the right if a later ABI reports one). Until then a policy with both a
  unix grant and `--allow-run` does not start granted programs (the "unavailable" behaviour of sandbox §5): a child
  is bound by the kernel layer alone and would reach every socket the file modes allow. UDP adds no hole: the
  filter already lets `AF_INET` datagram sockets through under any net grant (the resolver needs them).
- **macOS**: per unix grant `(allow network-outbound (remote unix-socket (path-literal "P")))` and
  `(allow network-bind network-inbound (local unix-socket (path-literal "P")))`; per net grant the UDP twins of the
  TCP rules (`remote udp "H:p"`, `local udp "H:p"`).
- The verdict matrix (`tests/capabilities/matrix`) gains the UDP and unix operations. As built (stage 3): that
  file is the file-scope walk matrix, so the UDP and unix verdicts are capability fixtures instead:
  `udp_unix_denied` (`send_to` and `udp_connect` to an ungranted host, `udp_bind` on `0.0.0.0`, `connect_unix` and
  `listen_unix` without a unix grant, each with its `zontan: denied` line), `unix_granted` (a granted socket works, a
  sibling is denied) and `kernel_linux_unix_run` (the `--allow-run` refusal under a unix grant); usage errors
  `usage_unix_under_write` and `usage_unix_empty`. Decided for agents (stage 3), not a change of rule.
- **Seatbelt, found in stage 3**: `bind` of a unix socket creates its node, which Seatbelt checks as a file write;
  without `(allow file-write* (literal "P"))` per unix grant (and its canonical spelling, `/tmp` -> `/private/tmp`)
  `listen_unix` fails with `EPERM` under the profile.

### 3.4 Runtime

`sys_socket` takes the kind already; new intrinsics `sys_sendto(fd, data, address)` and
`sys_recvfrom(fd, buffer, address)` (as built: smaller than the six-argument form first written, and total, since
every length comes from the objects' own length words; `address` `""` is a null address, and `recvfrom` refuses an
inline or shorter than 8-byte address buffer with `-EINVAL`): Linux arm64 206 and 207, x86-64 44 and 45, macOS
`_sendto` and `_recvfrom`. Both retry on `EINTR` and `recvfrom` waits through the task scheduler's idle poll first,
as `read` does. macOS UDP sockets get `SO_SNDBUF` 65,536: the default (`net.inet.udp.maxdgram` 9,216) made a
65,507-byte `send` fail with `EMSGSIZE`. Unix addresses are built in `lib/runtime.zt` (family 1, the path, a NUL); `connect`, `bind`, `listen`
and `accept` exist. The 16-bit family and the length byte of macOS's `sockaddr` go through the shim that already
converts `sockaddr_in`. wasm: build error.

### 3.5 Points left open, decided at stage start (2026-12-04)

1. **`UdpSocket` carries `peer: Str`** (`""` after `udp_bind`, the peer as text after `udp_connect`), beside `fd` and
   `port`, as `Conn` does. Reason: item 1 of §3.2 needs the runtime to know whether a socket has a peer, and the
   kernels disagree (Linux sends a `sendto` with an address on a connected UDP socket to that address, macOS answers
   `EISCONN`); a field costs nothing, a `getpeername` per send costs a system call. `UdpSocket` is opaque like
   `Child`: only `udp_bind` and `udp_connect` make one, and a task's result cannot hold one (H4).
2. **`close_listener` finds the path itself**: a unix `Listener` has `port` 0 (a TCP listener never does, its port is
   read back after `bind`), and `getsockname` returns the path, so `Listener` gains no field.
3. **Landlock, re-checked**: a right for `connect` on a pathname socket exists upstream
   (`LANDLOCK_ACCESS_FS_RESOLVE_UNIX`, patch series of 2026, ABI 8 or 9: the revisions disagree, unverified). No
   verify host runs a kernel that has it (Ubuntu 22.04, the Colima VM), so stage 3 keeps the "unavailable" rule
   of §3.3 for a unix grant with `--allow-run`. Trigger to use it: a verify host whose `landlock_create_ruleset`
   version reports it.
4. **Landlock rights of a unix grant**: `LANDLOCK_ACCESS_FS_MAKE_SOCK` (512) on the grant's parent directory, so
   `listen_unix` can `bind`; nothing else. `REMOVE_FILE` there would let the program delete any file beside the
   socket, so under the Linux kernel layer the removal by `close_listener` can fail; it is best-effort, and the
   `AddressInUse` text of `listen_unix` names a stale socket and says to remove it outside the program.
5. **seccomp** gains `socket(AF_UNIX)` only when the policy holds a unix grant (`seccomp_program(x86, net, unix)`);
   `AF_UNIX` with any other kind than a stream stays refused (no unix datagrams, §3.2 item 3).
6. **The usage error** for a unix grant inside `--allow-write` sits beside the `--allow-run` one in `zontan.zt`.

### 3.6 Proofs, stage 3 (2026-12-04)

- Probe `bench/shapes/s34-datagram`: a StatsD-like UDP service and its client in two tasks (`udp_connect` + `send`,
  `udp_bind` + `receive_from` + `send_to`), and an HTTP request over a unix socket to the program's own `serve`. S34
  is `std` (meter: std 79.0%, std and `std.process` 82.9%, writable 92.4%).
- `--guard-heap`: `tests/net/udp.zt`, `tests/net/unix.zt` and the probe print the same as without it.
- Fuzz shape `datagram` in `tools/fuzz.zt` (one main in ten): two generated `Bytes` and one of 0, 1, 65,507, 65,508 or
  2..2,000 bytes go through a connected pair on loopback and must come back equal, the 65,508-byte one as
  `BadRequest`. Seed 31 x40 with the shape in every program: 0 mismatched; 25 rounds reached and checked by hand,
  all intact (the other 7 sat in programs that aborted first).
- [native-audit](native-audit.md): contract rows for `sys_sendto` and `sys_recvfrom`; probe
  `probes/recvfrom_address.sh` catches the mutant that drops the address-length compare (8 instead of -22).
- `EINTR`: `sendto` and `recvfrom` retry in the intrinsic; `connect_unix` goes through `connect_through_signals`;
  `bind` and `listen` do not block; `accept` is the existing one.
- Rename hints: `recvfrom`, `recv_from`, `sendto`, `listen_udp`, `bind_udp`, `dial_udp`, `connect_udp`,
  `unix_connect`, `dial_unix`, `unix_listen`, `bind_unix`. SPEC §9 names: +147 bytes.

## 4. Raw terminal (S38)

### 4.1 Surface

```
module io

pub enum Key {
    Char(Str), Enter, Tab, Backspace, Escape, Delete, Insert,
    Up, Down, Left, Right, Home, End, PageUp, PageDown,
    Function(Int), Ctrl(Str), Alt(Str),
    Resized, EndOfInput, Unknown(Bytes),
}
pub struct TerminalSize { columns: Int, rows: Int }

pub fn raw_mode(on: Bool) -> Result[Unit, Str] uses io {}
pub fn read_key() -> Key uses io {}
pub fn read_key_within(millis: Int) -> Option[Key] uses io {}
pub fn terminal_size() -> Option[TerminalSize] uses io {}
```

### 4.2 Decisions

1. **`std.io`, effect `io`**: it is standard input and output. No new module: four functions.
2. **`raw_mode(on)`, no state value.** Go and Python hand the old settings to the program, which must restore them
   on every path; a model forgets one. The runtime saves the settings at the first `raw_mode(true)` and restores
   them at `raw_mode(false)` and on every way out: `main` returning, `exit`, an abort, and a death by `Interrupt`,
   `Terminate` or `Hangup` (while raw mode is on the runtime holds those three with a handler that only makes the
   `ioctl`, resets the default action and raises the signal again; a program that claimed them with `wait_signal`
   gets them as usual). `Err` when standard input is not a terminal.
3. **Raw means input.** Echo, line editing and signal keys are off, so Ctrl-C arrives as `Ctrl("c")`. Output
   translation stays on: `print` still ends a line at the left margin. Go's `MakeRaw` turns that off and every
   first program draws a staircase.
4. **`read_key` decodes.** The byte sequences of the keys above are those of xterm and the VT family, which every
   terminal in use sends; they are a fixed table in the runtime. No terminfo: that is a data file outside the
   program (memory `feedback-self-contained-no-download`). A sequence the table does not know is `Unknown(bytes)`,
   so a library outside the repository can add mouse or paste handling on top. `Char` holds one whole character
   (UTF-8 is assembled). A lone ESC is told from a sequence by a 50 ms wait. `read_key` flushes this task's stdout
   first, so what the program drew is visible before it waits.
5. **`Resized` is a key.** A program waiting for a key cannot also wait for a signal, so the window-change signal
   ends the wait and `read_key` returns `Resized`; the program then asks `terminal_size()`. This is why `Signal` has
   no such variant.
6. **`EndOfInput`** is a variant so that `read_key_within` can keep `None` for "no key in time".
7. **Drawing** (cursor moves, colours, the alternate screen) is text the program prints: an outside library, not
   std. `terminal_size()` is `None` when standard output is not a terminal.
8. One task reads keys; raw mode belongs to the process. Calling `read_key` outside raw mode works on a terminal's
   cooked input (keys arrive after Enter) and on a pipe, which is how tests feed it.

### 4.3 Runtime

`sys_terminal(fd, request, buffer)`: Linux `ioctl` 29 (x86-64 16) with `TCGETS`, `TCSETS`, `TIOCGWINSZ`; macOS
`_ioctl` with `TIOCGETA`, `TIOCSETA`, `TIOCGWINSZ`. The two `termios` layouts differ (flag words are 32-bit on
Linux, 64-bit on macOS); the runtime edits flags by offset per target and never interprets the rest. The window
signal (28 on both) uses §1's handler and word; `read_key` waits in `sys_poll` on descriptor 0 and wakes on `EINTR`.
The seccomp filter refuses only `TIOCSTI` and `TIOCLINUX`, so nothing changes there; stage 4 first probes that
macOS's `sandbox_init` profile lets these `ioctl`s through on an inherited terminal and adds the rule if not. wasm
and web: build error. Tests run the program under the host's `script` command (a pseudo-terminal from util-linux
and from macOS, a dev-only dependency) and check the settings before, during and after, on each way out.

### 4.4 Points left open, decided at stage start (2026-12-04)

Probed on macOS 26 with a C program under `script` (2026-12-04): `poll` and `kqueue` both report a pseudo-terminal
readable; `kqueue`'s `EVFILT_SIGNAL` records a `SIGWINCH` whatever thread takes it and whether or not a handler is
installed; under the run policy's `(deny default)` profile `TIOCGETA` and `TIOCGWINSZ` pass and `TIOCSETA` is refused.

1. **One input buffer.** `read_key` reads through the buffer of `stdin_lines()`, the one `read_line`, `read_lines`,
   `read_all` and `read_chunks` use: bytes `read_line` buffered reach `read_key` first, and bytes `read_key` read but
   did not use stay for the next `read_line`. A sequence cut by the end of the buffer is moved to its front and the
   next read appends after it, so a key split over two reads (or over a pipe's writes) is assembled. A decode that
   waited for more bytes always consumes at least the bytes it had, so what stays is a suffix of the last read.
2. **Resize wake-up, Linux.** A program that calls `raw_mode`, `read_key` or `read_key_within` blocks `SIGWINCH` in
   its first thread at start, before any other thread exists, so every thread inherits the block. `read_key` waits
   in `ppoll` with a mask that unblocks `SIGWINCH` alone: the signal is delivered to the reading thread, whichever
   task it runs, §1's handler sets its bit, `ppoll` returns `EINTR`, and `read_key` returns `Resized`. A resize while
   no `read_key` waits stays pending in the kernel and arrives at the next wait, so none is lost and no wait races
   the bit. The `sys_spawn` child and `exec` unblock `SIGWINCH` before `execve` (the mask survives `execve`), only in
   such programs; others are byte-identical.
3. **Resize wake-up, macOS.** No `ppoll`, and which thread takes a signal is the kernel's choice. `SIGWINCH` is
   claimed with §1's handler (so a resize between two calls sets the bit and is kept); `read_key` opens a `kqueue`,
   registers `EVFILT_READ` on descriptor 0 and `EVFILT_SIGNAL` on `SIGWINCH`, then takes the bit, then waits in
   `kevent`. A resize after the registration wakes `kevent`; one before it is in the bit. The `kqueue` is closed
   before `read_key` returns: no descriptor is kept between calls (three system calls more per key, for a person
   typing).
4. **Restore paths.** The saved settings (80 bytes) and an armed word are in `.bss`, emitted only in programs that
   call a terminal function. One assembly routine, `terminal_restore`, sets the saved settings on descriptor 0 when
   armed. It runs before every system call that ends the process (`main` returning, `exit`, an abort that ends the
   program, the broken-pipe end, `exec`) and in the restore handler. A task's abort that does not end the program
   restores nothing.
5. **Death by signal.** At `raw_mode(true)` the runtime installs a restore handler for each of `Interrupt`,
   `Terminate` and `Hangup` that the program has not claimed and whose action is the default (an inherited ignore,
   as under `nohup`, stays: that signal cannot end the program). The handler restores the settings, sets the default
   action and sends the signal to the process again, so the parent sees a death by that signal. A later
   `wait_signal` on one of them replaces the restore handler (the claim installs §1's handler as usual, and that
   program ends through `main` or `exit`, which restore). `raw_mode(false)` restores the settings, disarms, and puts
   the default action back on the signals it held. x86-64 gets the restore handler as native code from the
   translator, as §1's handler. A death by `SIGKILL` or a crash cannot be caught: `stty sane` is the user's way back.
6. **Fuzz shape `keys`.** A generated program prints every key `read_key` returns until `EndOfInput`, with stdin a
   generated byte file (sequences of the table, the same cut short, invalid UTF-8, random bytes). `run`, `run
   --no-opt` and the C oracle decoder of §6 must print the same.
7. **`script` forms.** util-linux: `script -qec "<command>" /dev/null`; macOS: `script -q /dev/null <command>`. The
   test harness picks the form from `script --version` (only util-linux answers) and reads the settings with `stty -a`
   on `/dev/tty` (`-F` on Linux, `-f` on macOS) from inside the session.
8. **macOS sandbox.** The run policy's profile gains `(allow file-ioctl (require-all (regex #"^/dev/ttys[0-9]+$")
   (ioctl-command TIOCSETA)))`: a pseudo-terminal's settings, nothing else (no `TIOCSTI`). Linux needs nothing: its
   seccomp filter refuses only `TIOCSTI` and `TIOCLINUX`.
9. **`sys_terminal(fd, request, buffer)`** takes request 0 (get settings), 1 (set settings) or 2 (window size), maps
   it to the target's number, and checks that the buffer holds 80 bytes (get, set) or 8 (size) before the call; the
   flag edits of §4.2 item 3 are Zontan code in `lib/runtime.zt`, by offset per target.

### 4.5 Proofs, stage 4 (2026-12-04)

As built, §4.3 and §4.4 hold; the intrinsics are `sys_terminal`, `terminal_keep` (copies the settings `raw_mode` read
into `.bss` and arms the restore, first call only), `terminal_restore`, `terminal_hold` and `key_wait` (`ppoll` on
Linux, `kqueue` on macOS, with the SIGWINCH wake-up), emitted only in programs that call `raw_mode`, `read_key` or
`read_key_within`. The key decoder and the flag edits are Zontan code at the end of `lib/runtime.zt`.

- `tests/terminal/run.sh` (golden job `terminal`): piped key table, a sequence cut by a pause, no terminal at all; under
  `script`, `stty -a` before, during and after raw mode on each way out (return, also built with `--sandbox`, `exit`,
  abort, `Interrupt`, `Terminate`, `Hangup`), typed keys, Ctrl-C and a resize. macOS arm64 and Linux x86-64 (Ubuntu 22.04) ok; on Linux arm64 the Docker image
  has no `script` or `perl`, so only the piped cases run there. The resize case changes one dimension: GNU `stty`
  sets columns and rows with one `ioctl` each, and the first of the two left the size at zero rows.
- Probe `bench/shapes/s38-keys`: a todo list over `read_key` and `terminal_size`. The meter pipes its stdin instead of
  running it under `script`. S38 is `std` (meter: std 80.0%, std and `std.process` 83.8%, writable 93.3%).
- `--guard-heap`: every `tests/terminal` program (the whole `run.sh`, opt and `--no-opt`) and the probe print the
  same as without it (macOS arm64).
- Fuzz shape `keys` (`tools/keys/`, the `keys_pass` of `tools/fuzz.sh`): generated byte files (table sequences, the
  same cut short, valid and invalid UTF-8, random bytes, CSI past the 32-byte limit, Alt, ESC ESC; one in five past
  the 64 KiB stdin buffer, so sequences straddle a refill) through a printer built opt, `--no-opt` and
  `--guard-heap`, and the C oracle `tools/keys/decode.c`. Seeds 1-10 x 40 = 400 inputs (6.5 MB): 0 mismatched; 83
  guard-heap sides hit the 30,000 guarded objects cap (about 10,000 keys) and are counted as skipped. The mutant
  `ESC [ 8 ~` not `End` in the oracle is caught in 14 of 30 inputs.
- [native-audit](native-audit.md): contract rows for `sys_terminal`, `terminal_keep` and the address-free three;
  probe `probes/terminal_bounds.sh` catches one mutant per bound (request, settings size, window size, inline
  buffer, `terminal_keep` size).
- wasm and web: build error (`tests` `terminal_refused`, web gate reads `read_key`).
- Rename hints: `getch`, `getkey`, `get_key`, `read_char`, `read_keypress`, `enable_raw_mode`, `set_raw_mode`, `raw`,
  `get_terminal_size`, `terminal_dimensions`, `window_size`, `get_size`. SPEC §9 names: +177 bytes.

## 5. Files at an offset, sync, locks

### 5.1 Surface

```
module fs

pub fn open(path: Str) -> Result[File, FsError] uses fs {}
pub fn read_at(file: File, offset: Int, count: Int) -> Result[Bytes, FsError] uses fs {}
pub fn write_at(file: File, offset: Int, data: Bytes) -> Result[Unit, FsError] uses fs {}
pub fn size(file: File) -> Result[Int, FsError] uses fs {}
pub fn truncate(file: File, size: Int) -> Result[Unit, FsError] uses fs {}
pub fn sync(file: File) -> Result[Unit, FsError] uses fs {}
pub fn sync_dir(path: Str) -> Result[Unit, FsError] uses fs {}
pub fn try_lock(file: File) -> Result[Bool, FsError] uses fs {}
pub fn try_lock(file: File, offset: Int, length: Int) -> Result[Bool, FsError] uses fs {}
pub fn try_lock_shared(file: File) -> Result[Bool, FsError] uses fs {}
pub fn try_lock_shared(file: File, offset: Int, length: Int) -> Result[Bool, FsError] uses fs {}
pub fn unlock(file: File) -> Result[Unit, FsError] uses fs {}
pub fn unlock(file: File, offset: Int, length: Int) -> Result[Unit, FsError] uses fs {}
```

### 5.2 Decisions

1. **`open(path)` opens an existing file for reading and writing**, and for reading only when the file or the run
   policy does not allow writing (a later `write_at` is then `PermissionDenied`). No mode argument: a model has to
   look one up, and falling back to read-only is what a database does anyway. A missing file is `NotFound`;
   `create(path)` still makes or empties one, and a `File` from `create` now takes every function here as well.
2. **Offsets do not move anything.** `read_at` and `write_at` are `pread` and `pwrite`. The sequential `write(file,
   text)` keeps its own position, which after `open` is the end of the file, so it appends and never overwrites.
   Every function here first flushes what sequential writes buffered.
3. **`read_at` returns `count` bytes or fewer only at the end of the file**; at or past the end it returns empty
   `Bytes`. `write_at` writes all of `data` or fails; past the end it extends the file. A negative offset, count or
   length aborts at the call site (a wrong call, not a state of the world).
4. **`sync` means on the disk.** Linux `fsync`; macOS `fcntl(F_FULLFSYNC)`, falling back to `fsync` where the file
   system refuses it (what Go's `Sync` does), because plain `fsync` on macOS leaves data in the drive's cache.
   `sync_dir(path)` syncs a directory, which makes a created or renamed name survive a crash.
5. **Locks are tries.** `try_lock` (exclusive) and `try_lock_shared` return `Ok(false)` when someone else holds a
   conflicting lock; a program that wants to wait sleeps and tries again, as SQLite does. A blocking lock is left
   out: it deadlocks silently and would need a story for `stop`. Trigger: a program that must queue fairly.
6. **Byte ranges, bound to the open file.** The one-argument forms lock the whole file. The range forms exist
   because SQLite's protocol is ranges at fixed offsets, and a library that speaks it shares a database with the
   `sqlite3` program. The lock belongs to the `File` (Linux `F_OFD_SETLK`), not to the process: two tasks that each
   `open` the file exclude each other, and closing one `File` drops only its own locks. Classic POSIX locks fail
   both (tasks are threads of one process) and are the best-known trap of the interface. They share one lock space
   with `F_OFD_SETLK`, so other programs see the locks. Closing the `File`, or the end of the task that owns it,
   releases them.
7. **A `File` captured by a task** keeps today's rule for sequential writes; `read_at` and `write_at` are safe from
   several tasks, since no position is shared.
8. **Not now**: memory-mapped files (a mapping is a reference into mutable shared memory, which the language does
   not have); `fdatasync`; preallocation. Trigger for the last two: the `sqlite` library's numbers.

### 5.3 Runtime

| Intrinsic | Linux arm64 | x86-64 | macOS |
|---|---|---|---|
| `sys_pread(fd, buffer, at, count, offset)` | 67 | 17 | `_pread` |
| `sys_pwrite(fd, data, at, count, offset)` | 68 | 18 | `_pwrite` |
| `sys_ftruncate(fd, size)` | 46 | 77 | `_ftruncate` |
| `sys_fsync(fd)` | 82 | 74 | `_fcntl(F_FULLFSYNC = 51)`, then `_fsync` |
| `sys_file_lock(fd, kind, offset, length)` | `fcntl` 25 with `F_OFD_SETLK` 37 | 72 | `_fcntl` with `F_OFD_SETLK` 90 |

The size is the existing `sys_stat_at` on the descriptor; `sync_dir` opens the directory and calls `sys_fsync`.
macOS's open-file locks are to be confirmed on macOS 11 (the binaries' floor) before stage 5 builds on them; if they
are missing there, macOS falls back to classic locks plus a per-process table of locked inodes (conflicts between
tasks are settled in the table, and a descriptor on a locked inode is closed only when its last lock goes).
`read_at` allocates `min(count, size - offset)` bytes, so a hostile `count` cannot ask the allocator for more than
the file holds ([native-audit](native-audit.md) F1). Policy: `open` passes the read wrapper, and the write wrapper
too when it opens for writing; the other functions act on a handle the program holds. `sync_dir` passes the read
wrapper. wasm: build error.

### 5.4 Points left open, decided at stage start (2026-12-04)

1. **macOS open-file locks exist on the floor.** The macOS 11 kernel (xnu-7195.81.3, `bsd/kern/kern_descrip.c`)
   handles `F_OFD_SETLK` (90): the lock is taken on the open file (`fp_glob`) with `F_OFD_LOCK`, dropped on its last
   close, and refuses an exclusive lock on a descriptor not open for writing and a shared one on a descriptor not
   open for reading with `EBADF`, as Linux does. The command is in the kernel's header since xnu-4570 (macOS 10.13),
   marked private until the SDK published it. No fallback table is built.
2. **`sys_file_lock(fd, kind, offset, length)`**: kind 0 shared, 1 exclusive, 2 unlock, mapped to the target's
   `F_RDLCK`/`F_WRLCK`/`F_UNLCK` (Linux 0/1/2, macOS 1/3/2). The intrinsic builds `struct flock` in its own frame
   (Linux 32 bytes: type, whence `SEEK_SET`, start, length, `l_pid` 0 as `F_OFD_SETLK` requires; macOS 24 bytes:
   start, length, pid 0, type, whence), so it takes no buffer and has no bound to check beyond `kind <= 2`. The
   one-argument forms are offset 0, length 0 (to the end and past it, so a later extension is covered).
3. **What a lock call returns.** `EAGAIN` and `EACCES` (Linux may answer either for a conflict; macOS's 35 is
   already translated to 11) are `Ok(false)`. `EBADF` from a lock that does not match the open mode (an exclusive
   lock on a `File` `open` had to open read-only) is `PermissionDenied`, as `write_at` on such a file is. Others are
   `Other`.
4. **`open` and `create`.** `open` asks for `O_RDWR`, then `O_RDONLY` when that fails with `EACCES`, `EPERM` or
   `EROFS`; it never creates. A directory fails with `EISDIR` (no fallback). After `open` the descriptor's position
   is set to the end with `lseek`, which is what lets the sequential `write` append; `O_APPEND` is not used, because
   Linux's `pwrite` ignores the offset on such a descriptor. `create` now asks for `O_RDWR` too (so its `File` takes
   `read_at`), and `O_WRONLY` when the file exists but cannot be read; `write_file`, `write_bytes` and
   `append_file` keep `O_WRONLY`. A program that calls `create` gains a few instructions; one that calls none of
   `create` and §5.1 stays byte-identical.
5. **Run policy.** Two operations are added to the policy walk: open read-write (no create) and create read-write.
   `checked_open` passes the read grant first; when the write grant covers the path it opens read-write beneath
   it, otherwise read-only beneath the read grant, so a program given `--allow-read=data` alone gets a read-only
   `File` and `write_at` answers `PermissionDenied`. `sync_dir` passes the read grant; the functions on a `File` act
   on a handle the program holds and are not checked again.
6. **Size.** A new intrinsic `sys_fstat(fd, buffer)`: Linux `statx(fd, "", AT_EMPTY_PATH, STATX_BASIC_STATS)`
   (x86-64 332, arm64 291), macOS `_fstat`; it checks the buffer holds the 256 bytes `info_of` reads. `sys_stat_at`
   cannot serve: macOS's `AT_FDONLY` is newer than the floor, and `lseek` to the end would move the sequential
   position.
7. **`read_at` allocation.** A `count` up to 64 KiB is allocated as asked (no extra system call, the bar's 4 KiB
   case); a larger one first takes the size with `sys_fstat` and allocates `min(count, size - offset)`. The read
   loops over short reads until `count` or the end; the `Bytes` length is set to what was read. A file that grows
   during a large `read_at` returns what fit at the size it had when the call began.
8. **Wrong calls.** A negative `offset`, `count` or `length` aborts at the call site through a `*_problem` routine
   (the `read_key_within` pattern), naming the function and the value. A closed `File` is `Other(path: file is
   closed)`, as `write` is.
9. **Flush first.** Every §5.1 function on a `File` the running task owns first writes what `write` buffered; on a
   `File` captured from another task there is no buffer to flush (its writes go straight to the descriptor).
10. **`sync` on macOS.** `F_FULLFSYNC`, and on any error `fsync` (Go's rule); the intrinsic does both, so the Zontan
    side is one call.
11. **wasm and web**: every §5.1 name is a build error, as §4's are.

### 5.5 Proofs, stage 5 (2026-12-04)

As built, §5.3 and §5.4 hold.

- `tests/fs/run.sh` (golden job `fs`): `pages.zt`, a page file with a write-ahead journal killed at every step: 39 kill
  points recovered, opt and `--no-opt`; the C oracle for `pread`, `pwrite` and the lock calls agrees; the `sqlite3`
  program holding a transaction and Zontan trying SQLite's lock bytes exclude each other, and the reverse (macOS
  arm64, 23 s; Linux arm64 and x86-64 in the verify runs).
- Fuzz shape `fileat` (`tools/fileat/`, the `fileat_pass` of `tools/fuzz.sh`): generated operation files (`tools/fileat/generate.zt`)
  replayed by a Zontan program (`replay.zt`) built opt, `--no-opt` and `--guard-heap`, and by the C oracle
  `tools/fileat/replay.c`. Seeds 1-10 x 40 = 400 operation files: 0 mismatched, 0 guard heap full.
- [native-audit](native-audit.md): contract rows for `sys_pread`, `sys_pwrite`, `sys_ftruncate`, `sys_fsync`,
  `sys_fstat` and `sys_file_lock`. Linux arm64 mutants (Docker): none, 27 passed; the negative-count mutant is caught in 2
  tests; the negative-length `truncate` mutant is not caught because the kernel refuses a negative length before it
  looks at the descriptor (`do_sys_ftruncate`), so the check is defended twice.
- x86-64 golden (Rosetta container, d558e88b): 1403 pass, 3 fail, the 3 being `tests_net.child_pipes.plain.*`; the
  same 3 fail on main fc1aa27b. Rosetta turns `vfork` into `fork`, so `std.process` cannot be tested there; real
  x86-64 is covered by the Ubuntu verify.
- `--mac` verify of 489371b3: bootstrap 41 s, native golden 980/0, no-opt 971/0, wasm fixed point
  seed-native == stage2, wasm golden 430/0.
- Ubuntu x86-64 verify of caabcd45 (192.168.0.140): the first run failed `tests/net/signals_storm.zt` once (opt, exit
  139); the second run passed everything (golden native 684/0, no-opt 684/0, wasm 431/0, fuzz seeds 1-5 0 mismatched), and
  390 runs of the same binary alone and under 16 parallel copies did not fail. Recorded as a rare flake, cause unknown;
  not ruled out as the branch (it changes `codegen.zt` and `x64_translate.zt`).
- wasm and web: every §5.1 name is a build error (`tests/wasm_build/file_at_refused`; the web gate refuses the `fs`
  effect as a whole).
- Rename hints (17): `pread`, `read_at_offset`, `pwrite`, `write_at_offset`, `ftruncate`, `set_len`, `fsync`,
  `sync_all`, `sync_data`, `fsync_dir`, `flock`, `lock_file`, `try_lock_exclusive`, `lock_shared`, `unlock_file`,
  `open_file`, `fopen`; `tests/errors/e0200_pread_alias.zt`. SPEC §9 names: +313 bytes (37,398 to 37,711).
- No probe shape and no `std` row: S43 stays `gap`, `beyond` until the library exists.

## 6. Proofs: probes, oracles, eval

| Item | Probe under `bench/shapes/` | Oracle | Row after the stage |
|---|---|---|---|
| signals | `s32-service`: a server task, `Hangup` reloads, `Terminate` ends with a flushed file; the signals come from `sh -c 'kill ... $PPID'` | a C program with the same waits, compared on scripted signal sequences (coalescing, order, during a blocked read in another task); the signal storm of §1.3 | S32 `std` |
| child pipes | `s40-supervisor`: starts two programs, prefixes their lines, restarts one that exits, stops both | Go's `os/exec` with a scanner per pipe on generated children (line lengths to 1 MiB, stderr and stdout interleaved, exit before end of output, a grandchild holding the pipe) | S40 `process` |
| udp unix | `s34-datagram`: a UDP echo service and client in two tasks, and an HTTP request over a unix socket to its own `serve` | Go's `net` as the other end, both directions, every datagram size to 65,507 | S34 `std` |
| raw terminal | `s38-keys`: fed through `script`, prints the keys it read and the size, exits on `q` | a C program with the same settings and key table over a corpus of sequences; `stty -a` before and after | S38 `std` |
| file offsets | none (no row closes alone); `tests/fs/pages.zt`, a page file with a write-ahead journal that survives a kill at every step | C `pread`/`pwrite`/`fcntl` on the same files; the `sqlite3` program holding a transaction while Zontan tries its lock bytes, and the reverse | S43 stays `gap`, `beyond` until the library exists |

Eval: one task for the heaviest shape, S32 (weight 2): a service that drains and writes its state on `Terminate` and
reloads on `Hangup`, with a Go reference and hidden cases that send the signals. Built in stage 1; its agent runs
wait for the user's word, like 039 and 040. Documents: a `signals` topic and a `supervisor` topic for `zontan doc`,
and the tables of `std.env`, `std.process`, `std.net`, `std.io` and `std.fs`. SPEC grows by the names only (§9's
module table); it is 13.0k tokens against a budget of 11.5k already, so the stage that adds names reports the new
size and trims nothing else silently.

## 7. Bars

Speed, resources and memory safety are deliverables of the core (the user, 2026-11-30), so each primitive has bars
against the best of C/C++, Rust and Go, measured in the resources container on one core
([goal 4](../goals.md#goal-4-faster-than-cc-rust-and-go)). These calls are bound by the kernel, so the time bar is
`<= 1.0x` the best, not goal 4's 1.25x. A missed bar is recorded in the Missed bars table with its cause; it does
not hold the stage back, but a miss caused by generated code is compiler work, not something to accept.

| Item | Time, `<= 1.0x` the best | Resources |
|---|---|---|
| signals | from `kill` to the waiter running, median and p99 over 100,000 signals | no thread, no descriptor and no page beyond one `.bss` word; idle CPU 0 while waiting |
| child pipes | 10 million lines through `next_event`; time from `start` to the first line | peak memory flat however much the child writes (item 3 of §2.2); no thread per child; at most 4 descriptors per child |
| udp | round trip of a 64-byte datagram; 1 million sends on a connected socket | peak memory flat over 1 million `receive_from` calls |
| unix | round trip of a 64-byte message; the `http_server` scenario over a unix socket | as TCP |
| raw terminal | none (a person types); `read_key` must not wake while idle | idle CPU 0 |
| file offsets | 4 KiB `read_at` and `write_at` at random offsets of a 1 GiB file; a `try_lock` and `unlock` pair; `sync` of one page | peak memory flat over 1 million `read_at` calls (the page buffer must be reused; if it is not, that is a compiler gap) |
| all | | stripped size a program gains by importing the item `<= 0.5x` what the smallest static baseline gains; a program that imports none of it is byte-identical to today's (hello stays 128 KB, startup 0.093 ms); A/B geomean of the goal-4 programs `<= 1.005x` |

The one bar expected to be hard is `read_at`: C reads into a buffer it reuses, and Zontan returns a fresh `Bytes`
per call. The bar is kept at 1.0x on purpose; the lever is the allocator handing back the block the previous page
just freed (the take-as-pop path), not a second API with a `mut` buffer.

### 7.1 Numbers, child pipes (2026-12-04, branch child-pipes 05c29313)

`bench/perf/child_lines` (Zontan, C, Rust, Go; `run.sh` inside the `zontan-resources` container, one core with `taskset -c 0`,
best of 3, wall / user / sys / max RSS). The child is `seq`; the baselines read its stdout only and count lines in place.

| Measure | C | Rust | Go | Zontan | Zontan / best |
|---|---|---|---|---|---|
| 10 million lines, wall | 0.07 s | 0.08 s | 0.13 s | 0.26 s | 3.7x (miss) |
| 40 million lines, wall | 0.36 s | 0.41 s | 0.58 s | 1.15 s | 3.2x (miss) |
| 10,000 x (`start` `echo`, first line, reap), wall | 1.48 s | 1.21 s | 1.46 s | 1.22 s | 1.01x (tie; wall resolution 10 ms) |
| peak memory, 10M and 40M lines | 1.4 MB | 1.2 MB | 2.2 MB | 1.3 MB, equal at both sizes | flat, met |
| threads with one child held | 1 | 1 | 3 | 1 | met |
| descriptors with one child held (stdio included) | 4 | 4 | 8 | 6 (3 per child) | met, <= 4 |

The line-rate miss: a profile of the 10 million lines run shows no single hot spot: `__wake_up_sync_key` (kernel, 9.6%),
`memcpy`, `rt.alloc_class`, `rt.free`, `rt.str_from`, `rt.ascii_range`, `runtime.child_event`, each 2 to 6%. The cost is one `Str` per
line. This is recorded in the Missed bars table of [goals](../goals.md#missed-bars); it was not accepted then (the
decision of 2026-12-05 is in §7.6).

**Line rate after the box removal (2026-12-04, branch child-lines).** A second profile (perf at 20 kHz, 10 million
lines) put 85% of the samples in the program's own code, not in the kernel: about 1,200 `read` and 1,200 `poll` calls
in all (64 KiB a read) and fewer context switches than C. Each line built three boxes besides its `Str`:
`next_child_line` returned `Option[Str]`, `ready_event` wrapped the event in `Option[ChildEvent]`, `next_event`
unwrapped it; and each line paid its own `ascii_range` call. Now `next_event` returns the `ChildEvent` itself
(`next_event_within` maps an internal timed-out status to `None`), a line is cut by position, and each read chunk is
ASCII-checked once (`ChildStream.wide_until`: a line that starts after the last chunk holding a non-ASCII byte skips
the check). A line now costs its event box and, past 7 bytes, its `Str` (shorter ones are inline words). Mean of 9
runs (`perf stat`, one container): 10 million lines 0.299 s before, 0.213 s after; C 0.095 s.

`bench/perf/child_lines` gained an `owned` mode: each baseline hands the program one owned string per line, the work
`next_event` does (C `malloc` + `memcpy` + `free`, Rust `BufRead::lines`, Go `ReadString`). Zontan runs the same
`count_lines` in both modes. `run.sh`, best of 3, same day (the Mac was not idle, so every column is slower than
the table above):

| Measure | C | Rust | Go | Zontan | Zontan / best |
|---|---|---|---|---|---|
| 10 million lines, baselines count in place | 0.10 s | 0.12 s | 0.17 s | 0.20 s | 2.0x (reported, not the bar) |
| 40 million lines, baselines count in place | 0.50 s | 0.56 s | 0.76 s | 0.99 s | 1.98x (reported, not the bar) |
| 10 million lines, one owned string per line | 0.18 s | 0.28 s | 0.22 s | 0.21 s | 1.17x C (miss); 0.95x Go, 0.75x Rust |
| 40 million lines, one owned string per line | 0.79 s | 1.28 s | 1.08 s | 1.01 s | 1.28x C (miss); 0.94x Go, 0.79x Rust |
| peak memory | 1.4 MB | 1.3 MB | 2.2 MB in place, 7.4 MB owned | 1.3 MB | flat, met |

The line-rate bar compares against the `owned` baselines (user, 2026-12-04): they do the work `next_event` does.
The in-place rows stay as reported numbers. The bar is still missed.

Most of the in-place gap is the surface: a string per line costs C itself 0.08 s of its 0.18 s. Against the owned
baselines Zontan is ahead of Rust and Go and 1.17x C. The branch profile has no hot spot: `taken_line` 13%,
`child_event` 11%, `rt.str_from` 10% (a byte loop for inline strings up to 7 bytes), `io_event` 10%, the event's
`alloc_class` + `free` + `drop` 10%, `child_task_problem` 5%, `rt.scan_byte` 4%, `seq` about 15%. What is left is
compiler work: the event box (enum payloads are boxed), the call chain (runtime functions are not inlined into the
program, so `next_event` is five calls per line), and the short-string copy in `rt.str_from` (changing it changes
every program's bytes, so it is its own item).

**Size and byte identity (stage 6, 2026-12-04).** Size and the unchanged-program bar of the "all" row for child pipes are in §7.5.

### 7.2 Numbers, udp and unix sockets (2026-12-04, branch udp-unix 795551b1)

`bench/perf/datagrams` (Zontan, C, Rust, Go; `run.sh` inside the `zontan-resources` container, one core with `taskset -c 0`,
best of 3, wall; `unix_rtt` at 1 million rounds is best of 5). Messages are 64 bytes on the loopback interface.

| Measure | C | Rust | Go | Zontan | Zontan / best |
|---|---|---|---|---|---|
| udp, 200,000 round trips (`send`, `receive_from`, `send_to`, `receive_from`) | 0.28 s | 0.28 s | 0.40 s | 0.40 s | 1.43x (miss) |
| udp, 1 million `send` on a connected socket | 0.52 s | 0.57 s | 0.72 s | 0.48 s | 0.92x, met |
| udp, 1 million `send` + `receive_from` pairs | 0.72 s | 0.76 s | 0.96 s | 0.82 s | 1.14x (reported) |
| udp, max RSS at 100,000 and 1 million `receive_from` | 1,280 KB | 1,152 KB | 2,432 KB | 1,152 KB at both | flat, met |
| unix, 200,000 round trips | 0.17 s | 0.16 s | 0.22 s | 0.18 s | 1.13x (10 ms resolution) |
| unix, 1 million round trips | 0.86 s | 0.83 s | 1.04 s | 0.89 s | 1.07x (miss) |

Both misses are user time; kernel time equals C's. `udp_rtt` (user 0.16 s against C's 0.03 s): a profile gives 38% of the
samples to the program, spread over `send_to` parsing the host text and building its error label on every call
(`given_endpoint`, `decimal_part`, `concat`) and `receive_from` building the sender's host `Str` and the result for every
datagram (`address_host`, `new_list`, `free`). C and Go pass the address back as bytes. This is std code behind the
`host: Str` surface, not generated code. `unix_rtt` (user 0.18 s against 0.15-0.16 s) is the read and write path that TCP
connections share. The size and unchanged-program bars of the "all" row are in §7.5.

**UDP round-trip fix (branch udp-rtt, 2026-12-05, no API change).** `send_to` with a canonical IPv4 literal and a port in
range parses the text straight into an 8-byte-word sockaddr and makes one `sendto`; the error label is built only on an
error, and every other host takes the old resolver path. `receive_from` writes an IPv4 sender's host as two 8-byte words
into one `Str`. Nothing is kept between calls and nothing is shared between tasks. Error texts and hosts are the same as
before (tests/net/udp.zt, a probe of 16 hosts and ports, and IPv4 senders 127.x.y.z with one to three digits per part on
Linux). Same container, one core, alternating rounds, best wall / user / sys:

| Measure | C | Rust | Go | Zontan before | Zontan after | after / best |
|---|---|---|---|---|---|---|
| udp, 200,000 round trips (best of 9) | 0.28 s | 0.29 s | 0.40 s | 0.40 s | 0.30 s | 1.07x |
| udp, 1 million round trips (best of 7) | 1.41 / 0.16 / 1.24 s | 1.44 / 0.18 / 1.25 s | | 2.04 / 0.77 / 1.26 s | 1.51 / 0.24 / 1.27 s | 1.07x |
| udp, 1 million `send` + `receive_from` pairs (best of 9) | 0.73 s | 0.76 s | 0.95 s | 0.83 s | 0.78 s | 1.07x |
| udp, 1 million `send` (best of 9) | 0.53 s | 0.57 s | 0.71 s | 0.48 s | 0.48 s | 0.91x |

Kernel time equals C's; the rest is user time. A profile of the fixed round trip gives about 7% of the samples to user
code outside the system calls: freeing and allocating the received datagram, its host `Str` and the result (about 2%),
parsing the literal (1.6%), formatting the host (1.4%). C and Rust receive into a stack buffer and pass the address back
as bytes; the `host: Str` and owned `data` of `Datagram` are what is left.

**`http_server` over a unix socket (stage 6, 2026-12-04).** `bench/perf/http_unix` is the `http_server` scenario (4
workers, 4 keep-alive client tasks, 40,000 requests) with a unix socket in place of the loopback port, in the
resources container, one core, best of 5, wall / user / sys / max RSS; all four print the same checksum.

| Measure | C++ | Rust | Go | Zontan | Zontan / best |
|---|---|---|---|---|---|
| unix, wall | 0.11 s | 0.17 s | 0.42 s | 0.18 s | 1.64x C++ (miss); 1.06x Rust |
| unix, user / sys | 0.02 / 0.08 s | 0.07 / 0.09 s | 0.35 / 0.07 s | 0.07 / 0.10 s | |
| TCP, same day and same loop, wall | 0.17 s | 0.23 s | 0.50 s | 0.25 s | 1.47x C++ |
| max RSS (unix) | 3,456 KB | 1,152 KB | 10,880 KB | 1,152 KB | met |

Over a unix socket every server gains about the same kernel time, so the ratio to C++ grows from 1.47x to 1.64x while
the cause stays the one of the TCP scenario: user time in the HTTP functions of std (0.07 s against 0.02 s).

### 7.3 Numbers, raw terminal (2026-12-04, branch raw-terminal)

| Measure | Value | Bar |
|---|---|---|
| idle CPU in `read_key_within(60000)` under `script`, 11 s, ended by `Terminate` | macOS arm64: 0.00 s user, 0.00 s sys (`/usr/bin/time -l`); Linux x86-64 (Ubuntu 22.04): 0.00 s user, 0.00 s sys, 2 voluntary context switches (`/usr/bin/time -v`) | met |
| programs that call none of it, built by main 54c3308b and by the branch | hello, the 18 goal-4 programs and 15 shape probes, each for macos-arm64, linux-arm64 and linux-x86-64: 102 of 102 byte-identical | met; so hello stays 128 KB, startup and the A/B geomean of the goal-4 programs are unchanged (1.000x, same bytes) |
| stripped text + data gained by a program that prints every key (`raw_mode`, `terminal_size`, `read_key`) over hello | linux-arm64: Zontan +30,380 B, C +32,144 B: 0.95x; linux-x86-64: Zontan +60,030 B, C +22,336 B: 2.69x; macOS arm64 (page-rounded): Zontan +32 KiB, C +16 KiB | `<= 0.5x`: **missed** |

The size baseline is C with musl, `gcc -static -Os`, stripped (`rust:alpine`): `tools/keys/decode.c` with a `main` that
sets raw mode, restores at exit and on the three signals, catches SIGWINCH, waits in `poll` and asks `TIOCGWINSZ`,
against a `printf` hello. Rust and Go were not built: their static binaries are larger, so C is the smallest
baseline. Byte identity needed one fix: the new `import std.native` line in `lib/runtime.zt` moved every line below it,
and abort sites carry `runtime.zt:<line>`, so 99 of 99 programs differed by about 130 bytes of site text; the names
went onto the existing `sys_spawn` import line. The x86-64 gain is twice the arm64 one, as for hello (149,790 against
74,462 B): the translator's expansion. The arm64 gain is not broken down by function yet.

### 7.4 Numbers, file offsets (2026-12-04, branch file-offsets)

`bench/perf/file_offsets` sources (Zontan, C with `clang -O3`, Rust musl, Go; `run.sh` inside the `zontan-resources` container, one
core with `taskset -c 0`, a 1 GiB random file in the container's `/tmp`). Best of 6 (two runs of best of 3), wall.
4 KiB pages at pseudo-random offsets; the lock row is `try_lock` and `unlock` on the whole file.

| Measure | C | Rust | Go | Zontan | Zontan / best |
|---|---|---|---|---|---|
| `read_at`, 100,000 reads | 0.07 s | 0.07 s | 0.08 s | 0.08 s | 1.14x (one 10 ms tick) |
| `read_at`, 1 million reads | 0.76 s | 0.79 s | 0.82 s | 0.76 s | 1.00x, met |
| `write_at`, 1 million writes | 1.12 s | 1.15 s | 1.21 s | 1.16 s | 1.04x |
| `try_lock` + `unlock`, 1 million pairs | 0.51 s | 0.50 s | 0.57 s | 0.52 s | 1.04x |
| `sync` of one page, 2,000 | 0.14 s | 0.14 s | 0.14 s | 0.13 s | 0.93x, met |
| max RSS at 100,000 and 1 million reads | 1,280 KB | 1,152 KB | 1,920 KB | 1,152 KB at both | flat, met |

The two runs of the same binary differ by up to 0.17 s (C, `read_at` 1 million: 0.93 s and 0.76 s), more than any gap in the
table, and kernel time is 90% of every row; the four ratios above 1.00x are inside that spread. User time, where Zontan
differs: `read_at` 1 million 0.08-0.09 s against C's 0.03-0.05 s; lock pairs 0.14 s against 0.10-0.12 s. The page
buffer is reused (flat memory), so the generated-code lever of §7's last paragraph was not needed.

| Measure | Value | Bar |
|---|---|---|
| programs that call no `create` and none of §5.1, built by main fc1aa27b and by the branch | hello, the 18 goal-4 programs and 15 shape probes, macos-arm64, linux-arm64 and linux-x86-64: 105 of 108 byte-identical; the 3 that differ are `s42-archives`, which calls `create` (+80, +144 and +144 bytes, §5.4 item 4) | met; hello stays 128 KB, startup and the A/B geomean of the goal-4 programs are unchanged (same bytes) |
| stripped text + data gained by a program using `open`, `read_at`, `write_at`, `size`, `truncate`, `try_lock`, `unlock`, `sync` over hello | linux-arm64: Zontan +26,388 B, C +7,060 B: 3.74x; linux-x86-64: Zontan +48,947 B, C +6,931 B: 7.06x | `<= 0.5x`: **missed** |

The size baseline is C with musl, `gcc -static -Os`, stripped (`rust:alpine`), over a hello that calls `write`: `open`,
`pread`, `pwrite`, `fstat`, `ftruncate`, `fcntl` lock and unlock, `fsync`. Dropping the error `Str` formatting from the
Zontan program saves only 912 B, so the gain is the std code behind the `Result[Bytes, FsError]` surface (the `Bytes`
allocation and length handling, the `FsError` mapping, the run-policy walk for `open`), not the intrinsics. It is not
broken down by function yet.

### 7.5 Numbers, signals, and the "all" row of stages 1 to 3 (stage 6, 2026-12-04, branch os-primitives-stage6)

`bench/perf/signals` (`run.sh` inside the `zontan-resources` container). One C driver starts each waiter (C with
`sigwaitinfo`, Rust with `sigwaitinfo`, Go with `signal.Notify`, Zontan with `wait_signal`), sends 100,000 `SIGUSR1`
one at a time and times from `kill` to the first byte the woken waiter writes. Driver and waiter share one core. Then
it watches the idle waiter for 10 s. Best of 3.

| Measure | C | Rust | Go | Zontan | Zontan / best |
|---|---|---|---|---|---|
| `kill` to waiter, median | 1.83 us | 1.83 us | 4.83 us | 2.54 us | 1.39x (miss) |
| `kill` to waiter, p99 | 2.67 us | 3.00 us | 12.83 us | 3.79 us | 1.42x (miss) |
| threads / descriptors (stdio included) | 1 / 3 | 1 / 3 | 5-6 / 4 | 1 / 3 | met |
| peak memory | 756 KB | 396 KB | 1,864 KB | 124 KB | met |
| idle CPU and wake-ups over 10 s | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | met |

The latency miss is the design of §1.3, not generated code: per arrival (`strace`) Zontan runs a handler, a futex wake
inside it and `rt_sigreturn`, and the interrupted futex wait returns to a loop that takes the bit; `sigwaitinfo`
returns the signal from one system call. `sigwaitinfo` needs the signal blocked in every thread and one waiting
thread per set, which is not what §1.2 gives (any task waits, an unclaimed signal keeps its default). Seen while
tracing: `eprint` writes a line with two system calls (the text, then the newline).

**Size.** Stripped text + data gained over hello, against C with musl (`gcc -static -Os -s`) over a hello that calls
`write` (signals: `sigwaitinfo`; child pipes: `fork`, `execlp`, `poll`; udp: bind, connect, `send`, `recvfrom`,
`sendto`; unix: listen, connect, accept, one message each way). Bar `<= 0.5x`: **missed** in every cell.

| Item | linux-arm64: Zontan / C | linux-x86-64: Zontan / C |
|---|---|---|
| signals | +3,344 / +620 B: 5.4x | +7,110 / +511 B: 13.9x |
| child pipes | +50,980 / +6,608 B: 7.7x | +151,104 / +6,073 B: 24.9x |
| udp | +72,532 / +2,116 B: 34x | +137,450 / +2,069 B: 66x |
| unix | +41,328 / +1,116 B: 37x | +78,754 / +1,052 B: 75x |

As for stages 4 and 5 (§7.3, §7.4), the gain is the std code behind the `Result` surfaces and, on x86-64, the
translator's expansion; it is not broken down by function.

**Programs that use none of it.** Builds by the commit before the work and the commit that merged it
(`zt-byte-identity`: hello, the goal-4 programs and the shape probes, macos-arm64, linux-arm64, linux-x86-64).

| | signals (`e94e1659` to `5edfe6fc`, 32 programs) | child pipes, udp, unix (`7426dc02` to `54c3308b`, 35 programs) |
|---|---|---|
| each Linux target | 10 identical, 18 differ only in `runtime.zt:<line>` text, 3 differ in code (`http`, `http_server`, `s44-download`) | 10 identical, 18 differ only in `runtime.zt:<line>` text, 5 differ in code (the same 3, `s32-service`, `s42-archives`) |
| macos-arm64 | 10 identical, 21 differ (`fannkuch` read: line numbers in text and immediates) | all 33 differ: the macOS shim's errno translation table, which every program carries, grew (read on hello) |

The byte-identity bar is **missed** for these stages (stages 4 and 5 met it, §7.3, §7.4): both inserted lines in the
middle of `lib/runtime.zt`, whose line numbers abort sites embed. A/B of the two goal-4 programs whose code changed,
old and new alternated 40 times each in both orders on one core: `http_server` 235 to 236 ms (signals) and 259 to
262 ms (pipes, udp, unix), medians equal; `http` 0.99-1.01x (`zt-ab-batch`, best of 31). So the A/B geomean bar
(`<= 1.005x`) is met. `zt-ab-batch` alone cannot judge `http_server`: the same binary against itself gave 1.23x.

### 7.6 Decisions on the misses (the user, 2026-12-05)

Each miss of §7.1 to §7.5 is a decided row of [Missed bars](../goals.md#missed-bars), as gate 1 of
[direction](../direction.md) §9 asks.

| Miss | Decision |
|---|---|
| UDP round trip (§7.2) | to fix in std, no API change, then re-measured. Done on branch udp-rtt 2026-12-05 without a cache (no state kept between calls or shared between tasks): an IPv4 literal goes straight into a sockaddr, the error label is built only on an error, the IPv4 host is written in one pass; 1.43x -> 1.07x C; the remainder accepted by the user 2026-12-05 (per-datagram `data`, host `Str` and result, §7.2) |
| child pipes line rate (§7.1) | accepted for 0.2, an exception to the rule of §7 that a miss caused by generated code is compiler work: 0.95x Go and 0.75x Rust; the event box, the runtime call chain and `rt.str_from`'s short copy are compiler items after 0.2 |
| unix round trip (§7.2) | accepted: about 60 ns of user time per round trip in the read and write path shared with TCP |
| `http_server` over a unix socket (§7.2) | accepted with the cause of the TCP `http_server` rows; the server allocation fix is not a gate of 0.2 |
| signals latency (§7.5) | accepted: the design of §1.3, 0.7 us per signal; `sigwaitinfo` would break §1.2 |
| stripped size gained, every item (§7.3 to §7.5) | accepted: the `<= 0.5x` budget against C musl's system-call wrappers was a guess; the x86-64 part is the translator, decided for 0.2 |
| byte identity of stages 1 to 3 (§7.5) | accepted: already shipped; stages 4 and 5 met it |

## 8. Memory safety

Step 1 adds raw descriptors, signal delivery, file locks and offset I/O to `compiler/rt.zt`, `compiler/threads.zt`
and `std.native`: the only place unsafe code can enter a language without `unsafe`. Rules for every stage:

1. **New intrinsics are total.** Each `sys_*` added here checks `at`, `count` and the address buffer against the
   object it was given before the system call, and returns an error number otherwise. This is the form
   [memory-safety](memory-safety.md) §5.1 asks of every primitive in its stage 3 ("syscall buffers"), applied now so
   that stage has nothing to redo here. It settles §9.4 of that note for the new entries only; the existing ones
   still wait for their stage.
2. **Done means**: the item's suites pass under `--guard-heap` (`build --rc-check` no longer exists); `tools/fuzz.sh` has a
   shape for it (events of generated children; datagrams; `read_at` and `write_at` against a model file; signals
   during generated task programs); [native-audit](native-audit.md)'s contract table has a row per new intrinsic
   with its call sites, and its mutation run catches a mutant of each bound.
3. **Signals**: the handler is 20 to 30 instructions that touch one word. It is reviewed as part of the assembly
   runtime (memory-safety §8 item 5) and has the storm test. No stage of the memory-safety plan is a prerequisite:
   stage 2 (`--guard-heap`) is done and used; stages 3 to 8 neither block step 1 nor are blocked by it. The task
   record's type identity word (§9.5 there) is not needed: no `Child`, `UdpSocket` or `Signal` crosses a task as a
   result (H4 extends to `Child` and `UdpSocket`: a task's result cannot hold one).
4. **Hostile peers**: a child, a datagram sender and a file are outside the program. Lengths they supply are never
   trusted: a line is bounded by `Lines`' rule, a datagram by its buffer, `read_at` by the file's size.
5. **Libraries outside the repository** gain nothing unsafe: they call these functions, declare their effects, and
   the run policy binds them ([subdir-import](subdir-import.md) §6).

### 8.1 "Done means", checked at stage 6 (2026-12-04)

| Item | `--guard-heap` | Fuzz shape | native-audit row and mutant |
|---|---|---|---|
| signals | `tests/net/signals*.zt` and the probe `s32-service`: same output as without it (macOS arm64), except `signals_storm`, which passes the guarded-objects cap and stops with `guard heap full` | `signals_during_task` in `tools/fuzz.zt` (one main in ten), added at stage 6: one to four signals sent to itself while a task computes. Seed 41 x40 with it in every program: 0 mismatched, the 7 printed results all true | row; no bound to mutate |
| child pipes | `tests/net/child_pipes.zt` and `s40-supervisor`: same output (macOS arm64), run at stage 6 | `child_round` | rows; `child_enter` bound caught |
| udp, unix | §3.6 | `datagram_round` (§3.6) | rows; §3.6 |
| raw terminal | §4.5 | `keys` (§4.5) | rows; §4.5 |
| file offsets | §5.5 | `fileat` (§5.5) | rows; §5.5 |

Verify of 218ce424 on Ubuntu x86-64 (2026-12-05): `verify: ok` (native golden 684/0, no-opt 684/0,
wasm 431/0, fuzz seeds 1-5 x200 0 mismatched; third-party check skipped, not a git checkout).

## 9. Stages

One compiler branch at a time ([direction](../direction.md) §7 item 5); `archives`, `database` and the latency
thread are open in other worktrees, so each stage starts from main after checking what merged. Each stage: tests
first, then the build on Linux arm64, macOS and x86-64 (golden only), `verify.sh` Docker and `--mac`, the meter and
goals.md numbers, and the documents of its functions.

| Stage | Content | Closes | Model |
|---|---|---|---|
| 1 | signals: handler, waits, the macOS stop-signal move, the `EINTR` audit and storm test, the `sys_spawn` mask, probe, eval task (not run) | S32 | large high |
| 2 | child pipes: `start` to `send_signal`, exit descriptors, task exit path, `run`'s deadline on the same mechanism, probe | S40 | large high |
| 3 | UDP and unix sockets: functions, `unix:` grants, seccomp and SBPL rules, matrix rows, probe | S34 | large high |
| 4 | raw terminal: settings, key table, restore paths, `script` tests, probe | S38 | large high |
| 5 | file offsets, sync and locks; the page-file test; the `sqlite3` lock oracle | (enables S43 outside std) | large high |
| 6 | numbers against the three baselines, Missed bars rows, native-audit re-run, memory-safety and capabilities text | | mid medium |

Signals go first: the heaviest row, and stages 2 and 4 use its handler and its `sys_spawn` mask. File offsets go
last among the five only because nothing in the catalog closes on them alone; if the `sqlite` library of step 2 is
to start early, stage 5 can swap with stage 3 (it shares nothing with the others).

Order changed 2026-11-30, approved by the user: after stage 1 the pilot library goes first
([direction](../direction.md) §8, gate 3). Stages 2 to 6 only add functions, so none of them gates release 0.1.

## 10. Expensive to reverse: approved 2026-11-30

1. **Signals are values a task waits for**; the claim is the first wait; they live in `std.env` under `env`.
2. **`Signal` has five variants**; a resize is a `Key`.
3. **A child is read as events** (`ChildEvent`), line by line, both streams through one function; `start` closes
   the child's input, `start_with_input` keeps it open.
4. **`stop(child)` kills at once**, as `stop(task)` does; a task's end stops its children.
5. **Unix sockets are `Conn` and `Listener`**, granted only by `--allow-net=unix:<path>`.
6. **Raw mode is restored by the runtime**, keeps output translation, and `read_key` decodes a fixed table.
7. **`open` picks read-write or read-only itself**; locks are tries on byte ranges bound to the `File`.
8. **No new effect and no new module.**
9. **The macOS stop signal becomes SIGURG** (invisible to programs, but it changes D1's runtime).
10. **Bars are against the best of C/C++, Rust and Go at 1.0x**, with resource bars beside them (§7), and the
    done-rule of §8.

## 11. Beside step 1: proposed, not part of this approval

The user's two additions of 2026-11-30 (speed and performance, then resources and memory safety, as deliverables of
the core) also reach code that exists. Proposed as a second track, one branch at a time and never beside a stage of
§9 that touches the compiler:

- the compiler and runtime rows of [Missed bars](../goals.md#missed-bars): server p99 (1.54x C), memory kept after
  a burst (102 MB against 10 MB), http (1.30x), stats (1.26x), `http_server` binary size (0.62x against 0.5x), and
  the code-size misses the std stages recorded (gzip, archives, the web page). Fanout peak (1.78x Go) is recorded
  there as accepted with a kernel cause; it would be reopened only with a new idea;
- the vectorizer, whose trigger is met ([direction](../direction.md) §7 item 8), moved from step 4 into this track;
- the approved plan [asm-speed](asm-speed.md) (stage A done, §10 there) is the vehicle: it resumes, no new plan.

This lifts, for core code only, the freeze on speed threads of the focus order of 2026-11-28. Step 3 (the parity
check) is how the same demand reaches libraries: they get speed from the compiler alone.

## Sources read and not opened

Read: no outside document is recorded as read. Named, with no record of what was read: the system-call numbers, flags
and kernel behaviour the note gives for Linux (arm64, x86-64) and macOS (§1.3, §3.4, §4.3, §5.3); Landlock (§3.3 says
"to re-check against the kernel documents when stage 3 starts", §3.5 item 3 cites an upstream "patch series of 2026"
whose "revisions disagree, unverified"); the xterm and VT key sequences (§4.2 item 4, no document named); SQLite's
byte-range lock protocol (§5.2 item 6). The note cites xnu kernel source and header files in §5.4 item 1: the macOS 11
kernel "(xnu-7195.81.3, `bsd/kern/kern_descrip.c`)", its internal names `fp_glob` and `F_OFD_LOCK`, and "the kernel's
header since xnu-4570". No reader session (docs/sources.md §4) is recorded for it. §5.5 also names the Linux kernel
function `do_sys_ftruncate` with no recorded origin.
Black box: Go's `os/exec` and `net`, C programs and the `sqlite3` program as oracles (§5.5, §6); C, Rust and Go programs
as measured baselines (§7); a C probe of poll, kqueue and Seatbelt on macOS 26 (§2.3, §4.4). Named as prior art with no
record of what was read of each: Go (§1.2 item 1, §1.3 SIGURG, §3.2 item 5, §4.2 items 2 and 3, §5.2 item 4), Python
(§4.2 item 2), Deno (§3.3), libc++'s atomic wait (§1.3), StatsD (§3.2 item 1), SQLite (§5.2 items 5 and 6).
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
Decided by the user 2026-12-10 ([sources](../sources.md) §4.2): recorded as kernel code read outside the reader session.
The floor fact of §5.4 item 1 (macOS 11 has the locks) was read, not run. Runs that exist: `tests/fs` against a C oracle
(macOS 26, Linux), `tests/native/file_at.zt` (a lock is dropped at close) and `tests/capabilities/file_open_grants` (a
lock on a read-only file is refused).
