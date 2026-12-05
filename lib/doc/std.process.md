# std.process

```
import std.process (run, command)
```

`Command` and `Output` are imported only when a signature names them.

| Item | Meaning |
|---|---|
| `command(program, args) -> Command` | Pure: a command with defaults; assign the fields you need |
| `run(program, args) -> Result[Output, Str] uses process` | Runs a program and waits for it |
| `run(cmd: Command) -> Result[Output, Str] uses process` | Same, with the fields of `cmd` |

| `Command` field | Default | Meaning |
|---|---|---|
| `program`, `args` | given | The program and its arguments, without the program name |
| `dir` | `""` | Working directory of the child; `""` keeps this program's |
| `env` | `[]` | `"NAME=value"` entries added to this program's environment (a later entry wins) |
| `stdin` | `""` | The child's whole standard input, then end of input |
| `timeout_millis` | `0` | Kill the child after this many milliseconds; `0` is no limit |
| `show_output` | `false` | The child writes straight to this program's stdout and stderr |

| `Output` field | Meaning |
|---|---|
| `status` | Exit code `0..=255`, or 128 + signal number (`137` killed, `139` segmentation fault) |
| `stdout`, `stderr` | Everything the child wrote (`""` with `show_output`) |
| `timed_out` | The timeout ended the run |

- A struct literal names every field, so write `let mut cmd = command(...)` and assign: `cmd.dir = repo`.
- `Err(message)` only when the program did not start (not found, not executable, bad `dir`, bad `env` entry, a NUL
  byte, negative timeout, the OS refused a process). A non-zero `status` is `Ok`: check `out.status`.
  `run(...)?` works in `main` and in any `Result[_, Str]` function.
- A name without `/` is searched in the child's `PATH` (absolute entries only, never the working directory); a name
  with `/` is a path, relative to `dir`. Write `./build.sh` to run a file of the working directory.
- No shell: arguments pass unchanged (no globbing, `$VAR`, pipes). Pass values to `sh` as positional parameters:
  `run("sh", ["-c", "grep -c \"$1\" \"$2\"", "sh", pattern, path])`.
- `stdin` is never this program's own input; the default `""` means the child sees end of input at once.
- `run` flushes stdout and every open `File` first, so text printed before `run` comes before the child's.
- `stdout` and `stderr` are decoded lossily (invalid UTF-8 becomes U+FFFD) and held in memory without a limit.
  Binary output goes through a file: most tools take `-o path`, then `read_bytes`.
- With `timeout_millis > 0` the child gets `SIGKILL` when it has not finished in time; `run` returns `Ok` with
  `timed_out: true`, the output read so far and a non-zero `status`. Programs the child started survive.
- `run` returns when the child exited and closed its stdout and stderr. A background program that keeps them open
  keeps `run` waiting: give a timeout or redirect (`server > log 2>&1 &`).
- To run several programs at once call `run` inside tasks: `spawn(fn() { run(cmd) })` (see `zontan doc std.task`).
- `run` needs the `process` effect; `command` is pure. Building a program that calls `run` for wasm is an error.

## Programs that keep running: `start`

```
import std.process (command, start, start_with_input, next_event, next_event_within, write, close_input, wait, stop, send_signal, Child, ChildEvent)
```

| Item | Meaning |
|---|---|
| `start(cmd) -> Result[Child, Str] uses process` | Starts the program and returns at once; the child reads `cmd.stdin`, then end of input |
| `start_with_input(cmd) -> Result[Child, Str] uses process` | Same, but its input stays open after `cmd.stdin`: `write` sends more, `close_input` ends it |
| `next_event(child) -> ChildEvent uses process` | Blocks until the next line of either stream, or the exit |
| `next_event_within(child, millis) -> Option[ChildEvent] uses process` | Same, `None` when nothing came within `millis` |
| `write(child, text) -> Result[Unit, Str] uses process` | Sends text to the child's input (`Err` on a child from plain `start` or after `close_input`) |
| `close_input(child) -> Unit uses process` | Ends the child's input; calling it twice is fine |
| `wait(child) -> Output uses process` | Waits for the exit; `stdout` and `stderr` hold every line not yet taken |
| `stop(child) -> Unit uses process` | Kills the child (`SIGKILL`) and reaps it; calling it twice is fine |
| `send_signal(child, signal) -> Unit uses process` | Sends a `Signal` of std.env (`Terminate`, `Interrupt`, `Hangup`, ...) |

`enum ChildEvent { Stdout(Str), Stderr(Str), Exited(Int) }`; `Child` has a read-only field `pid`.

- One loop reads both streams: a child never blocks on a full stderr pipe while the program waits for stdout. Each
  line comes without its ending (`\n` or `\r\n`); a last line without a newline comes at the end of the stream;
  invalid UTF-8 becomes U+FFFD. Lines of one stream keep their order; the order between the two streams is the order
  the program saw them, not always the order the child wrote them.
- `Exited(status)` comes after every line; `status` is `run`'s. After it, `next_event` returns it again. Output a
  grandchild writes after the child's exit is dropped, so `sh -c 'server &'` cannot hold the program.
- Memory stays bounded however long the child runs: nothing is read between calls, so a child that writes more
  than a pipe holds (64 KiB) waits until the program asks for the next event. Read in a task when the program has
  other work.
- `start` then `wait` gives the same `Output` as `run`. `timeout_millis` is an `Err` with `start`: use
  `next_event_within`, then `stop`. A gentle stop is `send_signal(child, Terminate)`, then `next_event_within`,
  then `stop` if it did not exit.
- A child belongs to the task that started it: using it from another task aborts at that call. When a task or
  `main` ends in any way (return, `exit`, abort, `stop` of the task), the children it did not wait for are killed
  and reaped. No child outlives the program, unless the program itself is killed by `SIGKILL`.
- A task's result cannot hold a `Child` (E0224). At most 1024 children run at once without `wait` or `stop`.
- With `show_output: true` the child writes to this program's stdout and stderr; the only event is `Exited`.

A whole program with `run`:

```
module main

import std.io (print)
import std.env (exit)
import std.process (run, command)

struct Job {
    name: Str,
    program: Str,
    args: List[Str],
}

fn verdict(job: Job) -> Str uses process {
    let mut cmd = command(job.program, job.args)
    cmd.timeout_millis = 2000
    return match run(cmd) {
        Ok(out) => {
            if out.timed_out {
                "${job.name}: timeout"
            } else if out.status == 0 {
                "${job.name}: ok ${out.stdout.trim()}"
            } else {
                "${job.name}: failed (${out.status}) ${out.stderr.trim()}"
            }
        },
        Err(message) => "${job.name}: not started: ${message}",
    }
}

fn main() -> Result[Unit, Str] uses io, process, env {
    let jobs = [
        Job { name: "echo", program: "echo", args: ["hello"] },
        Job { name: "false", program: "false", args: [] },
        Job { name: "hang", program: "sleep", args: ["30"] },
        Job { name: "missing", program: "no-such-program", args: [] },
    ]
    let mut failures = 0
    for job in jobs {
        let line = verdict(job)
        print(line)
        if !line.contains(": ok") {
            failures += 1
        }
    }
    print("${jobs.len() - failures} of ${jobs.len()} passed")
    if failures > 0 {
        exit(1)
    }
    return Ok(())
}
```

A supervisor: two programs at once, their lines prefixed, one restarted when it exits, both stopped at the end:

```
module supervisor

import std.io (print)
import std.env (Signal)
import std.task (spawn, wait)
import std.process (command, start, start_with_input, next_event, next_event_within, write, wait, stop, send_signal, Child, ChildEvent, Command)

const RESTARTS: Int = 2

fn prefixed(name: Str, event: ChildEvent) -> Str {
    match event {
        Stdout(line) => "[${name}] ${line}",
        Stderr(line) => "[${name} err] ${line}",
        Exited(status) => "[${name}] exited ${status}",
    }
}

fn is_exit(event: ChildEvent) -> Bool {
    match event {
        Exited(_) => true,
        _ => false,
    }
}

fn until_exit(name: Str, child: Child) -> List[Str] uses process {
    let mut lines = []
    let mut done = false
    while !done {
        let event = next_event(child)
        lines = lines.push(prefixed(name, event))
        done = is_exit(event)
    }
    lines
}

fn worker() -> Command {
    command("sh", ["-c", "echo working; echo 'disk almost full' >&2; exit 1"])
}

fn supervise_worker() -> Result[List[Str], Str] uses process {
    let mut lines = []
    for run in range(0, RESTARTS + 1) {
        let child = start(worker())?
        lines = lines.concat(until_exit("worker", child))
        if run < RESTARTS {
            lines = lines.push("restarting worker")
        }
    }
    Ok(lines)
}

fn ask(echo: Child, text: Str) -> Result[Str, Str] uses process {
    write(echo, "${text}\n")?
    match next_event_within(echo, 2000) {
        Some(event) => Ok(prefixed("echo", event)),
        None => Err("echo did not answer within 2 s"),
    }
}

fn supervise_echo() -> Result[List[Str], Str] uses process {
    let echo = start_with_input(command("cat", []))?
    let mut lines = []
    for text in ["ping 1", "ping 2"] {
        lines = lines.push(ask(echo, text)?)
    }
    send_signal(echo, Terminate)
    match next_event_within(echo, 2000) {
        Some(event) => lines = lines.push(prefixed("echo", event)),
        None => stop(echo),
    }
    Ok(lines)
}

fn main() -> Result[Unit, Str] uses io, process, task {
    let workers = spawn(fn() { supervise_worker() })
    let echoes = spawn(fn() { supervise_echo() })
    for line in wait(workers)?? {
        print(line)
    }
    for line in wait(echoes)?? {
        print(line)
    }
    Ok(())
}
```
