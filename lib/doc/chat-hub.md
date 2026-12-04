# Program: chat hub over TCP

`chat <port>` serves a chat room on `127.0.0.1:<port>` until it is killed. A client connects with `nc 127.0.0.1 <port>`;
every line it sends reaches every other client, and nothing is echoed back to the sender.

- Each connection runs two tasks: the handler reads lines and the writer, started with `spawn`, sends what is waiting.
  The hub is a `Shared`: its state is text, never connections, because a `Shared` cannot hold a handle.
- The hub keeps one log of lines, each with its sender, and a cursor per member: the index of the first line the member
  has not been given. `say` appends one line; it never touches the members. The writer of a member blocks in
  `wait_until` on a step that returns `Some` only when its cursor is behind the end of the log, takes the new lines of
  the others and moves the cursor; the sender's own lines give it an empty list and move its cursor too. No condition
  variable, no lost wake-up: the runtime tries the step again after every change.
- Do not keep one list per member (`Map[Int, List[Str]]`): reading a list out of a map copies it, so every line then
  copies every member's queue. With 1,000 members that costs 6 times the CPU of this log in the same benchmark.
- When the log passes `2 * LOG_LIMIT` lines its oldest `LOG_LIMIT` lines are cut, and a member whose cursor is behind
  the cut skips to the oldest line left: a slow member loses lines instead of stalling the others.
- Every step is a pure function of the hub, so the `test` block covers entering, leaving, saying and taking without a
  socket. Effects that must follow the order of the state (a log file) use the same shape: steps append to the state and
  one task drains it with `wait_until` and does the I/O.
- A connection that both reads and is written to takes two tasks, because one task cannot wait for a socket and a
  state at once.
- A bad port is a usage error (exit 2); a port that cannot be bound makes `main` return `Err` (exit 1).

```
module chat

import std.io (eprint)
import std.env (args, exit)
import std.net (listen, serve, read, write, Conn)
import std.task (Shared, Change, share, change, wait_until, spawn, stop)

const LOG_LIMIT: Int = 256

struct Line {
    from: Int,
    text: Str,
}

struct Hub {
    next_id: Int,
    first: Int,
    lines: List[Line],
    cursors: Map[Int, Int],
}

struct Split {
    complete: List[Str],
    pending: Str,
}

fn parse_port(argv: List[Str]) -> Result[Int, Str] {
    match argv {
        [text] => {
            let port = to_int(text).ok_or("port must be a number")?
            if port < 1 || port > 65535 {
                return Err("port must be 1 to 65535")
            }
            Ok(port)
        }
        _ => Err("expected one argument"),
    }
}

fn usage(reason: Str) -> Int uses io, env {
    eprint("usage: chat <port>: ${reason}")
    exit(2)
}

fn enter(hub: Hub) -> Change[Hub, Int] {
    let mut next = hub
    let id = next.next_id
    next.next_id += 1
    next.cursors[id] = next.first + next.lines.len()
    Change { state: next, reply: id }
}

fn leave(hub: Hub, id: Int) -> Change[Hub, Unit] {
    let mut next = hub
    next.cursors = next.cursors.remove(id)
    Change { state: next, reply: () }
}

fn say(hub: Hub, from: Int, text: Str) -> Change[Hub, Unit] {
    let mut next = hub
    next.lines = next.lines.push(Line { from: from, text: text })
    if next.lines.len() > 2 * LOG_LIMIT {
        next.lines = next.lines.drop(LOG_LIMIT)
        next.first += LOG_LIMIT
    }
    Change { state: next, reply: () }
}

fn take_outbox(hub: Hub, id: Int) -> Option[Change[Hub, List[Str]]] {
    let end = hub.first + hub.lines.len()
    let cursor = max(hub.cursors.get(id).unwrap_or(end), hub.first)
    if cursor >= end {
        return None
    }
    let mut waiting: List[Str] = []
    for line in hub.lines.slice(cursor - hub.first, hub.lines.len()) {
        if line.from != id {
            waiting = waiting.push(line.text)
        }
    }
    let mut next = hub
    next.cursors[id] = end
    Some(Change { state: next, reply: waiting })
}

fn split_lines(pending: Str, text: Str) -> Split {
    let parts = (pending + text).split("\n")
    Split { complete: parts.take(parts.len() - 1), pending: parts[parts.len() - 1] }
}

fn deliver(conn: Conn, hub: Shared[Hub], id: Int) -> Unit uses net, task {
    while true {
        for line in hub.wait_until(fn(h) { take_outbox(h, id) }) {
            if write(conn, "${line}\n").is_err() {
                return
            }
        }
    }
}

fn handle(conn: Conn, hub: Shared[Hub]) -> Unit uses net, task {
    let id = hub.change(enter)
    let writer = spawn(fn() { deliver(conn, hub, id) })
    let mut pending = ""
    while true {
        match read(conn) {
            Ok(text) if text != "" => {
                let split = split_lines(pending, text)
                pending = split.pending
                for line in split.complete {
                    hub.change(fn(h) { say(h, id, line) })
                }
            }
            _ => break,
        }
    }
    hub.change(fn(h) { leave(h, id) })
    stop(writer)
}

fn main() -> Result[Unit, Str] uses io, env, net, task {
    let port = match parse_port(args()) {
        Ok(p) => p,
        Err(reason) => usage(reason),
    }
    let listener = listen("127.0.0.1", port).map_err(fn(e) { "cannot listen on port ${port}: ${to_str(e)}" })?
    eprint("listening on 127.0.0.1:${listener.port}")
    let empty: Map[Int, Int] = empty_map()
    let hub = share(Hub { next_id: 1, first: 0, lines: [], cursors: empty })
    serve(listener, 256, fn(conn) { handle(conn, hub) })
    Ok(())
}

test "members enter, hear the others and leave" {
    let empty: Map[Int, Int] = empty_map()
    let start = Hub { next_id: 1, first: 0, lines: [], cursors: empty }
    let first = enter(start)
    let second = enter(first.state)
    assert first.reply == 1 && second.reply == 2
    let said = say(second.state, 1, "hello")
    assert take_outbox(said.state, 1).map(fn(c) { c.reply }) == Some([])
    let taken = take_outbox(said.state, 2)
    assert taken.map(fn(c) { c.reply }) == Some(["hello"])
    assert taken.map(fn(c) { take_outbox(c.state, 2) }) == Some(None)
    assert leave(said.state, 2).state.cursors.len() == 1
}

test "a member that falls behind loses the oldest lines and the log stays short" {
    let empty: Map[Int, Int] = empty_map()
    let mut state = Hub { next_id: 3, first: 0, lines: [], cursors: empty.insert(1, 0).insert(2, 0) }
    for k in range(0, 4 * LOG_LIMIT) {
        state = say(state, 1, "line ${k}").state
    }
    assert state.lines.len() <= 2 * LOG_LIMIT
    let heard = take_outbox(state, 2).map(fn(c) { c.reply }).unwrap_or([])
    assert heard.len() >= LOG_LIMIT && heard.len() <= 2 * LOG_LIMIT
    assert heard[heard.len() - 1] == "line ${4 * LOG_LIMIT - 1}"
    assert take_outbox(state, 1).map(fn(c) { c.reply }) == Some([])
}

test "lines are cut at newlines and the rest waits" {
    assert split_lines("", "a\nb\nc") == Split { complete: ["a", "b"], pending: "c" }
    assert split_lines("c", "d\n") == Split { complete: ["cd"], pending: "" }
    assert split_lines("", "") == Split { complete: [], pending: "" }
}

test "ports" {
    assert parse_port(["8080"]) == Ok(8080)
    assert parse_port(["0"]) == Err("port must be 1 to 65535")
    assert parse_port(["x"]) == Err("port must be a number")
    assert parse_port([]) == Err("expected one argument")
}
```
