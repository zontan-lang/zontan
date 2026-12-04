# std.env

```
import std.env (args, exit, getenv)
import std.env (wait_signal, wait_signal_within, Signal)
```

| Item | Meaning |
|---|---|
| `args() -> List[Str] uses env` | The program arguments, without the program name |
| `exit(code: Int) -> T uses env` | Ends the program at once with `code`; fits any type, like `unreachable` |
| `getenv(name: Str) -> Option[Str] uses env` | The environment variable, `None` when unset |
| `enum Signal { Interrupt, Terminate, Hangup, User1, User2 }` | SIGINT (Ctrl-C), SIGTERM, SIGHUP, SIGUSR1, SIGUSR2 |
| `wait_signal(signals: List[Signal]) -> Signal uses env` | Waits until one of `signals` arrives and returns it |
| `wait_signal_within(signals: List[Signal], millis: Int) -> Option[Signal] uses env` | The same, or `None` after `millis` |

- `zontan run f.zt a b` and `./f a b` (a built program) give `args() == ["a", "b"]`.
- `exit(code)` flushes stdout and ends the program with that exit code; a code outside `0..=255` aborts, and so does
  `exit` inside a test. Call it as `exit(2)`: the result type comes from where the call stands, so it can be the value
  of a function, a `match` arm or a `let`:
  ```
  fn usage(reason: Str) -> Options uses io, env {
      eprint("usage: tool [--top N] <file>: ${reason}")
      exit(2)
  }
  ```
  As a statement, give it a type: `let _: Unit = exit(3)`.
- `main` returning `Err(message)` prints `error: message` to stderr and exits with `1`; use `exit` for any other code.

## Signals

- A signal from outside ends the whole program, until a task first waits for it. The first `wait_signal` or
  `wait_signal_within` that names a signal claims it for the rest of the run: from then on each arrival is kept until
  a waiter takes it, and it no longer ends the program. To claim before any other work (so a SIGTERM that comes
  early is not fatal), call `wait_signal_within([Interrupt, Terminate], 0)` at the top of `main`.
- One arrival goes to one waiter. A signal that arrives twice before anyone takes it is kept once (the kernel merges
  them too). With several kept, the wait returns the first in its own list's order and leaves the others kept.
- An empty list or a negative `millis` aborts at the call site.
- Only these five signals exist: SIGKILL and SIGSTOP cannot be caught, SIGQUIT (Ctrl-\) keeps ending the program, a
  write to a closed pipe or socket is an error value, and a child is waited for with `std.process`.
- `stop(task)` ends a task that waits for a signal, as any other blocked task. A test sends a signal to its own
  program with `run("sh", ["-c", "kill -TERM $PPID"])` (`std.process`).
- No thread, descriptor or callback is added: the handler only records the arrival. A blocked `read`, `accept` or
  `sleep_millis` in another task is not cut short by a claimed signal.
- Not on wasm or web pages (E0304).

A service that reloads on SIGHUP and stops on SIGTERM or Ctrl-C (`zontan doc signals` has the whole program):

```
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
```

A job loop uses the timed form as its pause, so a signal cuts the pause and never a job:

```
while true {
    run_job()?
    match wait_signal_within([Interrupt, Terminate], 60000) {
        Some(_) => break,
        None => {},
    }
}
```
