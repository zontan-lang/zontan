# Program: HTTP server with in-memory state

`votes <port>` serves a poll on `127.0.0.1:<port>` until it is killed:

| Request | Reply |
|---|---|
| `POST /vote?option=<name>` | `200`, the option's new count; `400` unless `name` is 1 to 32 lowercase letters or digits |
| `GET /results` | `200`, one `<name> <count>` line per option, most votes first, then by name |
| `GET /results?option=<name>` | `200` with that count, `404` when nobody voted for it |
| another method on these paths | `405` |
| any other path | `404` |

- `serve` runs the handlers in parallel, one task per connection and share nothing on their own, so the poll lives in a
  `Shared` (`zontan doc std.task`): `main` makes it with `share` and each handler changes it with one `change`. The
  step `answer` is a pure function of the state and the request; it is the old `route`, wrapped to return a `Change`.
- A step is one decision: the route reads and updates the votes inside the same step. Reading in one `change` and
  writing in another would let two clients interleave between them.
- `set_timeout(conn, 2000)` first in the handler, so a client that sends nothing holds only its own task.
- Routing is a pure function of the request (`method`, `path`, `query`) and the state, so the `test` block covers it
  without a socket; an error on one connection ends that handler only, and `serve` closes the connection.
- Progress goes to stderr: stdout is buffered until the program ends, and a server ends by being killed.
- A bad port is a usage error (exit 2); a port that cannot be bound makes `main` return `Err` (exit 1).

```
module main

import std.io (eprint)
import std.env (args, exit)
import std.net (listen, serve, set_timeout, read_request, write_response, Conn, HttpRequest)
import std.task (Shared, Change, share, change)

struct Reply {
    status: Int,
    body: Str,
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
    eprint("usage: votes <port>: ${reason}")
    exit(2)
}

fn query_value(query: Str, key: Str) -> Option[Str] {
    for pair in query.split("&") {
        if pair.starts_with("${key}=") {
            return Some(pair.slice(key.len() + 1, pair.len()))
        }
    }
    None
}

fn valid_option(name: Str) -> Bool {
    let size = name.len()
    size >= 1 && size <= 32 && name.chars().all(fn(c) { c.is_digit() || (c.is_alpha() && c == c.lower()) })
}

fn results(votes: Map[Str, Int]) -> Str {
    let sorted = votes.entries().sort_by(fn(a, b) { a.value > b.value || (a.value == b.value && a.key < b.key) })
    sorted.map(fn(e) { "${e.key} ${e.value}\n" }).join("")
}

fn route(request: HttpRequest, votes: mut Map[Str, Int]) -> Reply {
    let option = query_value(request.query, "option")
    match request.path {
        "/vote" => {
            if request.method != "POST" {
                return Reply { status: 405, body: "method not allowed\n" }
            }
            match option {
                Some(name) if valid_option(name) => {
                    votes[name] = votes.get(name).unwrap_or(0) + 1
                    Reply { status: 200, body: "${votes[name]}\n" }
                }
                _ => Reply { status: 400, body: "option must be 1 to 32 lowercase letters or digits\n" },
            }
        }
        "/results" => {
            if request.method != "GET" {
                return Reply { status: 405, body: "method not allowed\n" }
            }
            match option {
                None => Reply { status: 200, body: results(votes) },
                Some(name) => match votes.get(name) {
                    Some(count) => Reply { status: 200, body: "${count}\n" },
                    None => Reply { status: 404, body: "no votes for ${name}\n" },
                },
            }
        }
        _ => Reply { status: 404, body: "not found\n" },
    }
}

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

fn main() -> Result[Unit, Str] uses io, env, net, task {
    let port = match parse_port(args()) {
        Ok(p) => p,
        Err(reason) => usage(reason),
    }
    let listener = listen("127.0.0.1", port).map_err(fn(e) { "cannot listen on port ${port}: ${to_str(e)}" })?
    eprint("listening on 127.0.0.1:${listener.port}")
    let empty: Map[Str, Int] = empty_map()
    let votes = share(empty)
    serve(listener, 64, fn(conn) { handle(conn, votes) })
    Ok(())
}

fn request(method: Str, path: Str, query: Str) -> HttpRequest {
    HttpRequest { method: method, path: path, query: query, headers: empty_map(), body: "", keep_alive: false }
}

test "routes votes and results" {
    let mut votes: Map[Str, Int] = empty_map()
    assert route(request("POST", "/vote", "option=tea"), mut votes) == Reply { status: 200, body: "1\n" }
    assert route(request("POST", "/vote", "x=1&option=tea"), mut votes) == Reply { status: 200, body: "2\n" }
    assert route(request("POST", "/vote", "option=cocoa"), mut votes).status == 200
    assert route(request("POST", "/vote", "option=Tea"), mut votes).status == 400
    assert route(request("POST", "/vote", ""), mut votes).status == 400
    assert route(request("GET", "/vote", "option=tea"), mut votes).status == 405
    assert route(request("GET", "/results", ""), mut votes) == Reply { status: 200, body: "tea 2\ncocoa 1\n" }
    assert route(request("GET", "/results", "option=cocoa"), mut votes).body == "1\n"
    assert route(request("GET", "/results", "option=milk"), mut votes).status == 404
    assert route(request("GET", "/other", ""), mut votes).status == 404
}

test "a step returns the new state and the reply" {
    let empty: Map[Str, Int] = empty_map()
    let first = answer(empty, request("POST", "/vote", "option=tea"))
    assert first.reply == Reply { status: 200, body: "1\n" }
    assert answer(first.state, request("GET", "/results", "option=tea")).reply.body == "1\n"
    assert answer(empty, request("POST", "/vote", "option=Tea")).state == empty
}

test "ports" {
    assert parse_port(["8080"]) == Ok(8080)
    assert parse_port(["0"]) == Err("port must be 1 to 65535")
    assert parse_port(["x"]) == Err("port must be a number")
    assert parse_port([]) == Err("expected one argument")
}
