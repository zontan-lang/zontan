# std.task

```
import std.task (spawn, wait, stop, Task, Shared, Change, share, inspect, change, wait_until, wait_within, made_here)
```

| Item | Meaning |
|---|---|
| `struct Task[T] { pid: Int }` | A running task that will produce a `T`; only `spawn` makes one, its fields are read-only |
| `spawn(work: fn() -> T) -> Task[T] uses task` | Starts `work()` in a new task and returns at once |
| `wait(task: Task[T]) -> Result[T, Str] uses task` | Waits for the task and returns its result |
| `stop(task: Task[T]) -> Unit uses task` | Kills a running task |
| `struct Shared[S] { id: Int }` | State that several tasks read and change through steps; only `share` makes one, its fields are read-only |
| `struct Change[S, R] { state: S, reply: R }` | What a step returns: the new state and the reply for the caller |
| `share(value: S) -> Shared[S] uses task` | Makes a `Shared` that holds `value` |
| `inspect(shared: Shared[S], read: fn(S) -> R) -> R uses task` | Returns `read(state)`; the state stays as it is |
| `change(shared: Shared[S], step: fn(S) -> Change[S, R]) -> R uses task` | Calls `step(state)`, keeps `.state` as the new state, returns `.reply` |
| `wait_until(shared: Shared[S], step: fn(S) -> Option[Change[S, R]]) -> R uses task` | As `change` once the step returns `Some`; on `None` it sleeps and the step is tried again after every change |
| `wait_within(shared: Shared[S], millis: Int, step: fn(S) -> Option[Change[S, R]]) -> Option[R] uses task` | As `wait_until`, gives up with `None` after `millis`; `millis <= 0` is one try |
| `made_here(shared: Shared[S]) -> Bool uses task` | True in the task that called `share`, false in the tasks it started and in theirs |

- Tasks run in parallel and share nothing (each runs on its own thread with its own heap). The lambda sees a copy of everything it captured;
  nothing it changes is seen by the caller, so return the result and read it from `wait`.
- `wait(task)` returns `Ok(result)` or `Err(report)`: the abort report, `"task exited with code <n>"`,
  `"task was stopped"` or `"task was killed by signal <n>"`. Waiting for or stopping a task twice aborts.
- The result type must not contain a function, a `File`, a `Conn` or a `Listener`: open those in the caller, or
  return what the task read. The lambda may capture them (the task gets a copy of each open descriptor), but not a
  stream (`Lines`, `Chunks`): pass a path and open it inside.
- `spawn` flushes stdout first. Output of tasks running at once interleaves, so return text and print it after
  `wait`. A process that ends stops every task it did not wait for or stop.
- A task is a process: start a bounded number at a time (a window of `--workers`), not one per item of a large input.
- Building a program that uses `std.task` or `serve` for wasm is an error.

## Shared state

Tasks share nothing, so two running tasks cannot exchange values. A `Shared[S]` is the one place they can: it holds
one value, and a task reads or changes it by handing over a step, a pure function of the state.

```
fn bump(count: Int) -> Change[Int, Int] {
    Change { state: count + 1, reply: count + 1 }
}

let counter = share(0)
let seen = counter.change(bump)
```

- Steps of one `Shared` run one at a time, in one order, each on the state the one before it left. Steps of different
  `Shared` values are independent.
- A step is a lambda literal or a named function and uses no effect: no I/O, no `change` of another `Shared`, no
  `spawn`. Make the call before or after the step and pass its result in. A `Shared` can therefore never deadlock with
  another, and no lock is held across I/O.
- The state, everything the step captures and the reply hold plain data: no function, `File`, `Conn`, `Listener`,
  `Task`, `Shared` or stream (E0224). The step sees a copy of what it captured and the caller gets a copy of the
  reply, as with `spawn` and `wait`. The cost of a step is the size of what it captures and returns, not the size
  of the state; `state = step(state)` inside it changes the state in place.
- `wait_until` and `wait_within` try their step again after every change another task makes; waiters are tried in the
  order they began to wait. The number of tries is unspecified, which a pure step cannot show.
- To keep a decision and its update in one step, put both in it: a read in one `change` and a write in another leave a
  gap in which another task can act. A bad request is a reply (`Change { state: votes, reply: Err("...") }`); an abort
  in a step ends the program with the trace, as in `main`, and the state may be half changed.
- A `Shared` belongs to the task that called `share` and ends with it. Tasks that task starts may capture it; it
  cannot be returned from the task, held in another `Shared` or sent in a reply. A task holds at most 4,096.
- A task stopped inside a step is stopped when the step ends; a task stopped while it waits leaves the wait.
- When every task of the program is blocked in `wait_until` or in `wait` for a task, the program aborts with "every
  task is waiting" and the site of the wait that found it. A task in I/O, a sleep or `wait_within` is not counted.
  Output still in the buffers of other tasks is lost.
- Effects that must follow the order of the state (a journal, ordered output): steps append to a list in the state and
  one task drains it with `wait_until` and does the I/O.
- Not covered: one task waiting for a socket and a state at once (use two tasks), more than about a thousand waiters on
  one state, state shared between processes.

## A handle that keeps a session

A client library (a database, a cache server, a mail server) keeps state that every copy of its handle must see, a
lambda's copy included, and that one task at a time may use. Put the plain state in a `Shared` and the `Conn` beside
it, since a `Shared` holds no `Conn`, and begin every public function with `made_here`:

```
import std.net (connect, write_bytes, Conn)
import std.task (Shared, Change, share, change, made_here)

pub struct Client {
    conn: Conn,
    sent: Shared[Int],
}

pub fn open_client(host: Str, port: Int) -> Result[Client, Str] uses net, task {
    let conn = connect(host, port).map_err(fn(e) { "${e}" })?
    Ok(Client { conn: conn, sent: share(0) })
}

fn counted(sent: Int) -> Change[Int, Int] {
    Change { state: sent + 1, reply: sent + 1 }
}

pub fn send_line(client: Client, line: Str) -> Result[Int, Str] uses net, task {
    if !made_here(client.sent) {
        return Err("the client was opened by another task; open it in the task that uses it")
    }
    write_bytes(client.conn, "${line}\n".to_bytes()).map_err(fn(e) { "${e}" })?
    Ok(change(client.sent, counted))
}
```

A step does no I/O, so a call that talks to the server takes the session out with one `change`, marks it in use, and
puts it back with a second one. Return the refusal as an `Err`, not an abort, so the caller can handle it.

`zontan doc parallel` is a whole program that splits work over tasks, `zontan doc http-server` a server whose handlers
share a poll, `zontan doc chat-hub` a hub whose connections wait for each other's lines.
