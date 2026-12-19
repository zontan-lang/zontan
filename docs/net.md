# std.net

TCP for agent-written programs: clients that talk to a service and small servers, with every failure a value.

## Surface (step 1)

```
import std.net (connect, listen, accept, read, read_all, write, set_timeout, close, close_listener, Conn, Listener, NetError)

pub struct Conn { fd: Int, peer: Str }
pub struct Listener { fd: Int, port: Int }
pub enum NetError {
    Refused(Str),
    Timeout(Str),
    Closed(Str),
    AddressInUse(Str),
    Unreachable(Str),
    BadAddress(Str),
    NetOther(Str),
}

pub fn connect(host: Str, port: Int) -> Result[Conn, NetError] uses net
pub fn listen(host: Str, port: Int) -> Result[Listener, NetError] uses net
pub fn accept(listener: Listener) -> Result[Conn, NetError] uses net
pub fn read(conn: Conn) -> Result[Str, NetError] uses net
pub fn read_all(conn: Conn) -> Result[Str, NetError] uses net
pub fn write(conn: Conn, text: Str) -> Result[Unit, NetError] uses net
pub fn set_timeout(conn: Conn, millis: Int) -> Result[Unit, NetError] uses net
pub fn close(conn: Conn) -> Unit uses net
pub fn close_listener(listener: Listener) -> Unit uses net
```

- The catch-all variant is `NetOther`, not `Other`: variants share the module namespace (§1), and a program that
  imports both `FsError` and `NetError` must not collide on `Other`.
- `host` is an IPv4 or IPv6 literal (`"127.0.0.1"`, `"::1"`, `"[::1]"`) or a host name (step 2, see "Name
  resolution"). A port outside `0..=65535` is `BadAddress`, because ports usually come from input.
- `listen(host, 0)` picks a free port; `listener.port` is the port actually bound, so tests never race on fixed ports.
- `read` blocks until some bytes arrive and returns them; `""` means the peer closed. `Str` is UTF-8, so a read that
  ends inside a character waits for the rest of that character; bytes that are not UTF-8 are `NetOther`. Binary
  protocols are out of scope until a `List[Int]` or byte-buffer type earns its place.
- `read_all` reads until the peer closes. `write` sends the whole text or fails.
- `set_timeout(conn, millis)` bounds every later `read` and `write` on `conn`; `0` removes the bound. A read or write
  that runs out of time is `Timeout`. `connect` itself has no timeout yet (needs non-blocking connect + poll).
- Error payloads name the endpoint as the program gave it: `Refused("127.0.0.1:8080")`, `Refused("db.internal:5432")`,
  `BadAddress("db.internal:5432: no such host")`. `conn.peer` is always the address actually connected
  (`"10.0.0.7:5432"`).
- `Closed` covers reset, broken pipe and abort; writing to a closed peer never kills the process (MSG_NOSIGNAL on
  Linux, SO_NOSIGPIPE on macOS).
- Every socket is close-on-exec on Linux and has TCP_NODELAY, so request/response protocols do not stall on Nagle.
- wasm has no sockets: compiling for wasm a program that reaches a `std.net` call (also as a function value) is E0304 at
  that place; an import alone is fine.

## Name resolution (step 2)

Our own stub resolver in `lib/runtime.zt`, no libc, the same on Linux and macOS:

1. An IP literal is used as is.
2. Names are case-insensitive and may end in `.`. A name that is not a valid host name (labels of 1..=63 bytes from
   `a-z 0-9 - _`, at most 253 bytes, last label not all digits, so `127.0.0.256` is rejected rather than looked up) is
   `BadAddress(".. not an IP address or a valid host name")`.
3. RFC 6761: `localhost` and `*.localhost` are `127.0.0.1` without asking anyone; `*.invalid` is `no such host`.
   Tests use these, so they never touch the network.
4. `/etc/hosts`: every line naming the host, in file order.
5. DNS over UDP port 53 to the `nameserver`s of `/etc/resolv.conf` (first 3; `127.0.0.1` when none). `search` /
   `domain` and `options ndots:n` work as in glibc: a name with fewer than `ndots` dots tries the search domains
   first, a name ending in `.` tries none. Each name asks for A records and, only when there are none, AAAA, so IPv4
   wins when both exist. Each server gets 5 s, and the whole server list is tried twice.
6. `connect` tries the addresses in order and returns the last error if none answers. `listen` uses the first.

Outcomes: NXDOMAIN or no address after all search names is `BadAddress("<host>:<port>: no such host")`; no answer is
`Timeout("<host>:<port>: no answer from DNS server 10.0.0.2:53")`; SERVFAIL, a refused query, a malformed or
truncated reply (no DNS over TCP) is `NetOther` naming the server.

The resolver opens a UDP socket, `connect`s it to the server so only that server's datagrams arrive, and reuses
`sys_send` / `sys_read`; replies whose ID differs are dropped. Owner names in the answer are skipped (pointer or
labels), not decoded: every A/AAAA record in the answer section counts, which also follows CNAME chains. The query ID
comes from the monotonic clock, not `std.rand`, so seeded programs keep their random sequence.

macOS keeps `/etc/resolv.conf` in sync with its own configuration for the primary interface; per-domain resolvers
(VPN split DNS in `scutil --dns`) are not consulted.

## HTTP/1.1 client (step 3)

```
import std.net (http_get, http_post, http_request, write_request, read_response, HttpResponse, NetError)

pub struct HttpResponse { status: Int, headers: Map[Str, Str], body: Str }

pub fn http_get(url: Str) -> Result[HttpResponse, NetError] uses net
pub fn http_post(url: Str, content_type: Str, body: Str) -> Result[HttpResponse, NetError] uses net
pub fn http_request(method: Str, url: Str, headers: List[Str], body: Str) -> Result[HttpResponse, NetError] uses net
pub fn write_request(conn: Conn, method: Str, url: Str, headers: List[Str], body: Str) -> Result[Unit, NetError] uses net
pub fn read_response(conn: Conn, method: Str) -> Result[HttpResponse, NetError] uses net
```

- It lives in `std.net`, not a `std.http` module: std modules are declarations whose bodies are the runtime, they
  cannot import each other, and HTTP needs the byte-level reads only the runtime has (a chunk boundary may split a
  UTF-8 character, which `read` never returns). Names are `http_*` because `get` is a prelude function.
- `NetError` gained `BadRequest(Str)` (the program asked for something malformed: the URL, the method or a header)
  and `BadResponse(Str)` (the server broke HTTP/1.1, or the body is not UTF-8). One error type keeps `?` working
  across `connect`, `read` and `http_get` in the same function.
- A status that is not 2xx is an `Ok` response: the program decides what 404 means. These functions do not
  follow redirects: the 3xx response with its `location` header comes back as is. `http_follow` follows them (below).
- URL: `http://host[:port][/path][?query][#fragment]`, scheme case-insensitive, IPv6 hosts in brackets. `https://`
  URLs default to port 443 and connect with TLS 1.3 ([tls](tls.md) §1); user info
  (`me:pw@`) is `BadRequest` that points to an `Authorization` header. The fragment is dropped; spaces and non-ASCII
  bytes in the path and query are percent-encoded (so `?q=café` works without an encoder in the stdlib); a control
  character is `BadRequest`.
- Request headers are `"Name: value"` lines as in `curl -H`: one expression, no map to build. The name must be a
  token, the value must not contain CR, LF or other controls (no header injection), and `Content-Length` /
  `Transfer-Encoding` are refused because the body sets them. `Host` is added unless given; `Content-Length` is sent
  when the body is not empty or the method is POST, PUT or PATCH. `http_post` adds `Content-Type`.
- `http_request` connects, sets a 30 s timeout on every read and write, sends `Connection: close` (unless given),
  reads one response and closes. No `Accept-Encoding` is sent, so servers answer uncompressed.
- Response: status line `HTTP/1.x NNN`, informational 1xx responses (except 101) are skipped, header names are
  lowercased in `headers`, repeated headers are joined with `", "`, obsolete line folding becomes a space. No body
  for `HEAD`, 1xx, 204 and 304; otherwise chunked (final coding `chunked`, extensions and trailers dropped), then
  `Content-Length`, then until the peer closes. A head over 64 KiB, a short body, a bad chunk size or a body that is
  not UTF-8 is `BadResponse("<peer>: <reason>")`.
- `write_request` / `read_response` run the same code over a `Conn` the program opened: keep-alive (several requests
  on one connection, no `Connection: close` added) and tests that serve the response from the same thread. Bytes the
  server sends after one response are dropped, so pipelining is not supported.
- Tests: `tests/net/http_client.zt` serves hand-written replies from a listener in the same program (sized, chunked,
  100 Continue, HEAD, 204, until-close, folding, keep-alive, malformed replies, every `BadRequest`). A chunk that
  splits a character was checked against a Python server by hand, since a `Str` cannot hold half a character.
- The runtime builds the headers `Map`, so `prepare_runtime` now runs `lower_maps` on the runtime too (a no-op for
  every other runtime function).

## Redirects (2026-12-17)

`http_follow(url)`, `http_follow(url, headers)` and their `_bytes` twins are a GET that follows redirects and returns
`Followed[R] { url, response }`. Design and reasons: [path-url](notes/path-url.md) §5. They are new names because a
program that reads a 3xx from `http_get` must keep its meaning ([direction](direction.md) §6.4).

- The follower is plain Zontan, `lib/std/net_follow.zt`, published under `std.net` as `calendar.zt` is under
  `std.time`. It imports only `std.net` and `std.url` (a test in `compiler/check.zt` pins that), so it can send only
  through the checked one-hop functions: every hop passes the run policy. A program that does not name it does not
  load it and builds to the same bytes.
- Rules: 301, 302, 303, 307 and 308; at most 10 redirects; no hop from `https` to `http`; the program's headers only
  to the first host and port, and never again after a hop elsewhere; intermediate bodies are read and dropped.
- Tests: `tests/net/http_follow.zt` (each rule, with the headers every hop received), `tests/tls/https_follow.zt`
  (the downgrade and a hop's certificate), `tests/capabilities/follow_denied.zt` (a granted host that redirects to a
  denied one), `tools/mutants/redirects.jsonl` (15 mutants, all killed).

## HTTP/1.1 server (step 4)

```
import std.net (read_request, write_response, HttpRequest, NetError)

pub struct HttpRequest { method: Str, path: Str, query: Str, headers: Map[Str, Str], body: Str, keep_alive: Bool }

pub fn read_request(conn: Conn) -> Result[HttpRequest, NetError] uses net
pub fn write_response(conn: Conn, status: Int, headers: List[Str], body: Str) -> Result[Unit, NetError] uses net
```

A keep-alive handler for `serve` is one loop:

```
fn answer(conn: Conn) -> Result[Bool, NetError] uses net {
    let request = read_request(conn)?
    write_response(conn, 200, ["Content-Type: application/json"], "{\"path\": \"${request.path}\"}")?
    Ok(request.keep_alive)
}

fn handle(conn: Conn) -> Unit uses net {
    while answer(conn).unwrap_or(false) {}
}
```

- `read_request`: a peer that closes before sending a byte is `Closed(peer)`, so the loop above just stops. Any
  other malformed or truncated request is `BadRequest("<peer>: <reason>")` (the program may answer 400). Read
  errors are the usual `NetError`s; no timeout is set (call `set_timeout`).
- Request line `METHOD target HTTP/1.x`, leading empty lines skipped. The method must be a token; the target must
  not contain blanks, controls or invalid UTF-8 and is origin-form (`/path?query`), `*`, or absolute-form
  (`http://host/path`, the path is kept, an empty path becomes `/`). `path` and `query` are split at the first `?`
  and stay raw: no percent-decoding (`query` is `""` without a `?`).
- Headers are read like response headers: lowercased names, repeats joined with `", "`, folding becomes a space, the
  head is at most 64 KiB.
- Body: chunked when `Transfer-Encoding` ends in `chunked` (any other `Transfer-Encoding` is `BadRequest`), else
  `Content-Length`, else empty. It must be UTF-8. With `Expect: 100-continue` on HTTP/1.1 and a body, the runtime
  writes `HTTP/1.1 100 Continue` before reading the body.
- `keep_alive`: HTTP/1.1 unless `Connection` has the token `close`; HTTP/1.0 only with `keep-alive`.
- One buffer per call, as in `read_response`: bytes after the request are dropped, so pipelining is not supported.
- `write_response`: status line `HTTP/1.1 NNN <reason>` (reason phrases for the common codes, empty for others),
  the given `"Name: value"` headers checked like request headers (token name, no CR/LF, no `Content-Length` /
  `Transfer-Encoding`), then `Content-Length` from the body. A status outside `100..=599` or a body on 1xx, 204 or
  304 is `BadRequest` and nothing is written; those statuses get no `Content-Length`. No `Date` header. A `HEAD`
  response passes `""` as the body.
- Tests: `tests/net/http_server.zt` writes raw requests from a client conn in the same program (query,
  absolute-form, `*`, leading CRLF, bare LF, sized, chunked, 100-continue, keep-alive rules, closed and truncated
  peers, every `BadRequest`), checks `write_response` bytes and refusals, and round-trips `write_request` /
  `read_request` / `write_response` / `read_response` on one keep-alive connection.
- `bench/perf/http_server` answers with `read_request` + `write_response`: same output and time as the hand-parsed
  version it replaced.

## Binary bodies (`http bytes`, 2026-11-29)

Every HTTP function with a body has a twin named `<name>_bytes` whose bodies are `Bytes` (`http_get_bytes`,
`http_post_bytes`, `http_request_bytes`, `write_request_bytes`, `read_response_bytes`, `read_request_bytes`,
`write_response_bytes`), with the structs `HttpResponseBytes` and `HttpRequestBytes`; design in
[http-bytes](notes/http-bytes.md). The twins share the decoders; only the UTF-8 check of the body differs, and the
text functions keep their behavior and their `BadResponse` text.

- Receiving: a sized body that does not fit the 4 KiB head buffer is received straight into a buffer of its
  `Content-Length` (allocated up front up to 64 MiB, so a lying header costs no more), with no final copy. Chunked and
  until-close bodies are decoded into a body buffer that doubles, while the head buffer stays a small window
  (compacted once half of it is consumed). The text functions use the same path.
- Speed (`bench/perf/download`, 64 MiB from a Go server on loopback, against Go `http.Get` + `io.ReadAll`): see
  [http-bytes](notes/http-bytes.md) §9.
- Oracle `tests/http_oracle/run.sh` (Go `net/http` as server and client, lengths 0, 1, 4095-4097, 65535-65537 and
  64 MiB, sized, uneven chunked, until-close, by length and SHA-256); `--mutant` breaks the buffer compaction and
  must be caught.

## Implementation

- `std.native` gets thin syscall intrinsics (`sys_socket`, `sys_connect`, `sys_bind`, `sys_listen`, `sys_accept`,
  `sys_setsockopt`, `sys_getsockname`, `sys_send`); reads reuse `sys_read`, closes `sys_close`.
- Everything else lives in `lib/runtime.zt`: address parsing, sockaddr bytes, socket option constants and errno
  mapping. Linux and macOS differ in sockaddr layout (`sin_len` + 1-byte family on Darwin), `AF_INET6`,
  `SOL_SOCKET` and option numbers; the runtime picks them by `target()`, so the macOS shims stay plain symbol calls.
- Darwin errnos are renamed to Linux numbers in the shim (`linux_errno`), so the runtime matches one set.
- The x86-64 translator maps each new arm64 syscall number to its x86-64 number.

## Later steps

- TLS (https): designed in [tls](tls.md).
- Pipelining, when an agent task needs it.
- Bodies larger than memory (open): every body, text or `Bytes`, request or response, is held in memory. A streaming
  form (`Chunks` out of a response, or `download(url, path)`) is a later item.
- Concurrency (servers): designed in docs/concurrency.md (`serve(listener, workers, handle)` with pre-forked worker
  processes, and `std.task` spawn / join / stop); the blocking single-connection API above does not stand in the way.
