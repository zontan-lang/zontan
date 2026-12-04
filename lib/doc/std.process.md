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

A whole program:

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
