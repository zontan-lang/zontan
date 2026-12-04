# Program: a service that reloads and stops on signals

`greeter <config_file> [--port N]` serves the first line of `config_file` as the body of every HTTP response on
`127.0.0.1:N` (default 8080). SIGHUP reloads the file; SIGTERM or Ctrl-C (SIGINT) stops the server, writes
`greeter.state` and exits 0.

- `wait_signal_within([Hangup, Interrupt, Terminate], 0)` first: it claims the three signals before the port opens,
  so an early SIGTERM is a clean stop and not a kill.
- `main` serves in a task and itself only waits for signals; `wait_signal` returns a `Signal`, and the `match` names
  each case.
- A reload that fails (missing file, empty first line) keeps the old greeting and says why on stderr; the service
  goes on.
- A reload stops the server task and starts a new one on the same listener, with the new greeting captured by the
  handler. A connection already accepted by the old task may be cut; a client retries.
- On stop, the state file is written after the server task is stopped, so nothing changes it any more.

```
module main

import std.io (print, eprint)
import std.env (args, exit, wait_signal, wait_signal_within, Signal)
import std.fs (read_file, write_file, FsError)
import std.net (listen, serve, read_request, write_response, close, Conn, Listener, NetError)
import std.task (spawn, stop, Task)

struct Options {
    config: Str,
    port: Int,
}

fn parse_options(argv: List[Str]) -> Result[Options, Str] {
    match argv {
        [config] => Ok(Options { config: config, port: 8080 }),
        [config, "--port", port] => {
            let n = to_int(port).ok_or("--port needs a number, got `${port}`")?
            if n < 1 || n > 65535 { Err("--port must be 1 to 65535") } else { Ok(Options { config: config, port: n }) }
        }
        _ => Err("expected <config_file> [--port N]"),
    }
}

fn usage(reason: Str) -> Options uses io, env {
    eprint("usage: greeter <config_file> [--port N]: ${reason}")
    exit(2)
}

fn fs_text(e: FsError) -> Str {
    match e {
        NotFound(path) => "${path}: not found",
        PermissionDenied(path) => "${path}: permission denied",
        Other(reason) => reason,
    }
}

fn net_text(e: NetError) -> Str {
    "${e}"
}

fn load_greeting(path: Str) -> Result[Str, Str] uses fs {
    let text = read_file(path).map_err(fs_text)?
    let first = trim(text.split("\n")[0])
    if first == "" { Err("${path}: the first line is empty") } else { Ok(first) }
}

fn answer(conn: Conn, greeting: Str) -> Unit uses net {
    match read_request(conn) {
        Ok(_) => {
            let _ = write_response(conn, 200, ["Content-Type: text/plain"], greeting)
        },
        Err(_) => {},
    }
    close(conn)
}

fn start(listener: Listener, greeting: Str) -> Task[Unit] uses task {
    spawn(fn() { serve(listener, 64, fn(conn) { answer(conn, greeting) }) })
}

fn main() -> Result[Unit, Str] uses io, env, fs, net, task {
    let _ = wait_signal_within([Hangup, Interrupt, Terminate], 0)
    let options = match parse_options(args()) {
        Ok(found) => found,
        Err(reason) => usage(reason),
    }
    let mut greeting = load_greeting(options.config)?
    let listener = listen("127.0.0.1", options.port).map_err(net_text)?
    let mut server = start(listener, greeting)
    let mut reloads = 0
    print("serving on port ${listener.port}")
    while true {
        match wait_signal([Hangup, Interrupt, Terminate]) {
            Hangup => match load_greeting(options.config) {
                Ok(fresh) => {
                    greeting = fresh
                    stop(server)
                    server = start(listener, greeting)
                    reloads += 1
                    print("reloaded")
                },
                Err(reason) => eprint("reload failed, keeping the old greeting: ${reason}"),
            },
            _ => break,
        }
    }
    stop(server)
    write_file("greeter.state", "reloads ${reloads}\ngreeting ${greeting}\n").map_err(fs_text)?
    print("stopped")
    Ok(())
}
```

A job loop uses `wait_signal_within` as its pause between jobs, so a signal ends the pause and never a job:

```
while true {
    run_job()?
    match wait_signal_within([Interrupt, Terminate], 60000) {
        Some(_) => break,
        None => {},
    }
}
```
