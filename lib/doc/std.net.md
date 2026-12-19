# std.net

```
import std.net (http_get, http_post, http_request, HttpResponse, NetError)
import std.net (http_follow, http_follow_bytes, Followed, HttpResponse, HttpResponseBytes, NetError)
import std.net (connect_tls, start_tls, set_ca_certs, write_request, read_response, close, Conn, NetError)
import std.net (listen, accept, read_request, write_response, set_timeout, close, serve, Conn, Listener, HttpRequest, NetError)
import std.net (http_get_bytes, read_request_bytes, write_response_bytes, HttpResponseBytes, HttpRequestBytes, NetError)
import std.net (udp_bind, udp_connect, send, send_to, receive_from, set_timeout, close, UdpSocket, Datagram, NetError)
import std.net (connect_unix, listen_unix, accept, read, write, close, close_listener, Conn, Listener, NetError)
```

| Item | Meaning |
|---|---|
| `struct Conn { fd: Int, peer: Str }` | An open TCP connection; only `connect` and `accept` make one, its fields are read-only |
| `struct Listener { fd: Int, port: Int }` | A listening socket; `port` is the port actually bound; only `listen` makes one, its fields are read-only |
| `struct HttpResponse { status: Int, headers: Map[Str, Str], body: Str }` | A response read by the client |
| `struct HttpRequest { method: Str, path: Str, query: Str, headers: Map[Str, Str], body: Str, keep_alive: Bool }` | A request read by a server |
| `enum NetError { Refused(Str), Timeout(Str), Closed(Str), AddressInUse(Str), Unreachable(Str), BadAddress(Str), BadRequest(Str), BadResponse(Str), NetOther(Str), BadCertificate(Str) }` | Every failure of this module |
| `connect(host: Str, port: Int) -> Result[Conn, NetError] uses net` | Opens a TCP connection |
| `connect_tls(host: Str, port: Int) -> Result[Conn, NetError] uses net` | Opens a TCP connection and runs a TLS handshake (1.3, or 1.2 when the server has no 1.3) with `host` |
| `start_tls(conn: Conn, host: Str) -> Result[Conn, NetError] uses net` | Runs a TLS handshake with `host` on an open `Conn` (SMTP `STARTTLS`, PostgreSQL `SSLRequest`) and returns the secured `Conn`; the old value is not used again. Nothing may be buffered behind the peer's last plaintext byte, or the result is `BadResponse`; a `Conn` that is already TLS gives `NetOther` |
| `set_ca_certs(pem: Str) -> Result[Unit, NetError] uses net` | Trusts exactly the CA certificates in `pem` from now on; `""` goes back to the default roots |
| `listen(host: Str, port: Int) -> Result[Listener, NetError] uses net` | Binds and listens; port `0` picks a free one |
| `accept(listener: Listener) -> Result[Conn, NetError] uses net` | Waits for the next connection |
| `read(conn: Conn) -> Result[Str, NetError] uses net` | Some text, `""` once the peer closed |
| `read_all(conn: Conn) -> Result[Str, NetError] uses net` | Everything until the peer closes |
| `write(conn: Conn, text: Str) -> Result[Unit, NetError] uses net` | Sends the whole text |
| `read_bytes(conn: Conn) -> Result[Bytes, NetError] uses net` | Some bytes, empty once the peer closed |
| `write_bytes(conn: Conn, data: Bytes) -> Result[Unit, NetError] uses net` | Sends all the bytes |
| `set_timeout(conn: Conn, millis: Int) -> Result[Unit, NetError] uses net` | Bounds each later read and write; `0` removes the bound |
| `close(conn: Conn) -> Unit uses net` | Closes the connection |
| `close_listener(listener: Listener) -> Unit uses net` | Stops listening |
| `http_get(url: Str) -> Result[HttpResponse, NetError] uses net` | One GET request |
| `http_post(url: Str, content_type: Str, body: Str) -> Result[HttpResponse, NetError] uses net` | One POST request |
| `http_follow(url: Str) -> Result[Followed[HttpResponse], NetError] uses net` | A GET that follows redirects |
| `http_follow(url: Str, headers: List[Str]) -> Result[Followed[HttpResponse], NetError] uses net` | The same with `"Name: value"` headers, sent only to the host and port of `url` |
| `http_follow_bytes(url: Str) -> Result[Followed[HttpResponseBytes], NetError] uses net` | `http_follow` with a `Bytes` body; also takes `headers` |
| `struct Followed[R] { url: Str, response: R }` | The last response and the URL it came from, without a fragment |
| `http_request(method: Str, url: Str, headers: List[Str], body: Str) -> Result[HttpResponse, NetError] uses net` | Any request |
| `write_request(conn: Conn, method: Str, url: Str, headers: List[Str], body: Str) -> Result[Unit, NetError] uses net` | Sends a request over an open connection |
| `read_response(conn: Conn, method: Str) -> Result[HttpResponse, NetError] uses net` | Reads the response to it |
| `read_request(conn: Conn) -> Result[HttpRequest, NetError] uses net` | Reads one request (server side) |
| `write_response(conn: Conn, status: Int, headers: List[Str], body: Str) -> Result[Unit, NetError] uses net` | Writes one response |
| `serve(listener: Listener, workers: Int, handle: fn(Conn) -> Unit) -> Unit uses net` | Runs one task per connection; never returns |
| `struct UdpSocket { fd: Int, port: Int, peer: Str }` | A UDP socket; `port` is the local port, `peer` is `""` after `udp_bind` and `host:port` after `udp_connect`; only those two make one, and a task's result cannot hold one |
| `struct Datagram { data: Bytes, host: Str, port: Int }` | One datagram received; `host` is the sender's address as text, never a name |
| `udp_bind(host: Str, port: Int) -> Result[UdpSocket, NetError] uses net` | A socket bound to `host:port` (port `0` picks one); use `send_to` and `receive_from` |
| `udp_connect(host: Str, port: Int) -> Result[UdpSocket, NetError] uses net` | A socket with a fixed peer, the name looked up once; use `send` and `receive_from` |
| `send(socket: UdpSocket, data: Bytes) -> Result[Unit, NetError] uses net` | One datagram to the peer of a `udp_connect` socket |
| `send_to(socket: UdpSocket, host: Str, port: Int, data: Bytes) -> Result[Unit, NetError] uses net` | One datagram from a `udp_bind` socket |
| `receive_from(socket: UdpSocket) -> Result[Datagram, NetError] uses net` | Waits for the next datagram, never cut |
| `set_timeout(socket: UdpSocket, millis: Int) -> Result[Unit, NetError] uses net` | Bounds each later `receive_from`; `0` removes the bound |
| `close(socket: UdpSocket) -> Unit uses net` | Closes the socket |
| `connect_unix(path: Str) -> Result[Conn, NetError] uses net` | Connects to a unix stream socket; the `Conn` works with every `Conn` function |
| `listen_unix(path: Str) -> Result[Listener, NetError] uses net` | Makes the socket file at `path` and listens; `close_listener` removes it |

## TCP

- `host` is an IPv4 or IPv6 literal (`"127.0.0.1"`, `"::1"`, `"[::1]"`) or a host name, looked up in `/etc/hosts` and
  then over DNS; `connect` tries each address found until one answers. A name that does not exist or is not a valid
  host name, and a port outside `0..=65535`, is `BadAddress`; a DNS server that does not answer is `Timeout`.
- `read` waits for some bytes and returns them, `""` once the peer has closed; it never splits a character, and bytes
  that are not UTF-8 are `NetOther`. `read_all` reads until the peer closes; `write` sends the whole text.
- `set_timeout(conn, millis)` bounds each later `read` and `write`; running out of time is `Timeout`. Nothing has a
  timeout by default.
- Payloads name the endpoint as given (`Refused("127.0.0.1:8080")`, `BadAddress("db.internal:5432: no such host")`).
  `Closed` covers reset and broken pipe, which never kill the program.
- The wasm target has no sockets: building a program for wasm that reaches a `std.net` call, or passes one as a function
  value, is E0304 at that place. Importing `std.net` alone is fine.

## UDP

- `udp_bind("0.0.0.0", 0)` then `send_to` and `receive_from` is the general client; `udp_bind(host, port)` is a
  service. `udp_connect(host, port)` resolves and checks the peer once, so each `send` is one system call (a
  metrics client); its `receive_from` returns only the peer's datagrams. `send` on a `udp_bind` socket and
  `send_to` on a `udp_connect` socket are `BadAddress`, whose text names the other function.
- A datagram is at most 65,507 bytes; a longer one is `BadRequest` before anything is sent. `receive_from` never
  cuts a datagram, and a 0-byte datagram is a `Datagram` with empty `data`. UDP may drop or reorder datagrams
  between hosts: a protocol that needs every one retries on `Timeout`.
- No broadcast, multicast or socket options. A `UdpSocket` stays in the task that made it.

```
let socket = udp_bind("0.0.0.0", 0)?
set_timeout(socket, 2000)?
send_to(socket, "127.0.0.1", 8125, b"requests:1|c")?
let reply = receive_from(socket)?
print("${reply.data.len()} bytes from ${reply.host}:${reply.port}")
close(socket)
```

## Unix sockets

- `connect_unix(path)` and `listen_unix(path)` give the `Conn` and `Listener` of TCP, so `read`, `write`,
  `set_timeout`, `accept`, `serve`, `write_request` and `read_response` all work (an HTTP API on a unix socket:
  `write_request(conn, "GET", "http://localhost/containers/json", [], "")`). A unix `Listener` has `port` 0, and
  `Conn.peer` is the path on both sides.
- `listen_unix` on a path that exists is `AddressInUse`: remove a stale socket with `remove_file` first.
  `close_listener` removes the path it made. A path is at most 103 bytes; an empty path, a longer one and a Linux
  abstract name (a NUL byte) are `BadAddress`. `connect_unix` to a missing path is `NetOther` naming it.
- Run policy: `--allow-net=unix:<path>` grants one socket path; a bare `--allow-net` and no file grant reaches a unix
  socket. On Linux, under a unix grant the programs of `--allow-run` will not start (the kernel cannot hold a
  child to the granted socket alone); the program itself runs.

## HTTP client

- HTTP/1.1 only; `https://` URLs use TLS 1.3 or 1.2. `http_get(url)`, `http_post(url, content_type, body)` and
  `http_request(method, url, headers, body)` connect, send one request with `Connection: close`, and return the
  response; each read and write may take 30 s.
- `url` is `http://host[:port][/path][?query]` or `https://...` (port 443), the fragment is dropped, and spaces and
  non-ASCII bytes are percent-encoded.
- `headers` are `"Name: value"` lines; `Host` is added unless given and `Content-Length` comes from the body.
- Any status, 404 and 500 included, is an `Ok` response: check `response.status`. These functions do not follow
  redirects: a 3xx response comes back as it is (§ Redirects).
- `headers` of the response maps lowercase names to values, repeated headers joined with `", "`:
  `response.headers.get("content-type")`. The body is decoded from `Content-Length`, chunked transfer encoding, or
  the stream up to close, and must be UTF-8; for a binary body (an image, an archive) call the twin `http_get_bytes`
  (§ Binary bodies).
- A malformed URL, method or header (a value with CR or LF, a `Content-Length`) is `BadRequest`; a reply that breaks
  HTTP/1.1 or whose body is not UTF-8 is `BadResponse`.
- `write_request(conn, ...)` and `read_response(conn, method)` do the two halves over a connection the program opened,
  for keep-alive; `read_response` needs the method because a `HEAD` response has no body.

## Redirects

`http_follow(url)` is `http_get` that follows redirects. It returns `Followed { url, response }`: resolve the links of
a page against `page.url`, not against the URL you asked for.

```
let page = http_follow("https://example.com/docs")?
let next = resolve_url(page.url, href)
```

- Statuses 301, 302, 303, 307 and 308 with a `location` header are followed, at most 10 in one call. Any other
  response is the result. An eleventh redirect, or a loop, is `BadResponse`.
- `headers` go to the host and port of the first URL only (its own step from `http` on port 80 to `https` on port 443
  counts as the same place). After a hop to any other host or port no later request of the call carries them, also
  not one back to the first host. So a token given for one API never reaches the storage host it redirects to; when
  that host needs a header, read the 3xx from `http_request` and send the second request yourself.
- `https` to `http` is refused (`BadResponse`). So is a `location` that is not an `http` or `https` URL with a host,
  or that carries user info.
- Every hop is a request like `http_get`: its own connection and certificate check, and the same `--allow-net` check.
  A redirect to a host that is not granted is the denial a direct call gets, and nothing is sent there.
- GET only, no cookies. To follow a POST, read its 3xx and give its `location` header to
  `resolve_url(url, location)` (`zontan doc std.url`).

## HTTP server

- `read_request(conn)` returns `HttpRequest { method, path, query, headers, body, keep_alive }`: `path` and `query`
  are the target split at the first `?` (`query` is `""` when there is none), raw (not percent-decoded); an
  absolute-form target keeps only its path; headers are read as in responses; the body comes from chunked encoding,
  `Content-Length`, or is empty, and must be UTF-8 (`read_request_bytes` takes any bytes); `Expect: 100-continue` is answered before the body is read;
  `keep_alive` follows the HTTP version and `Connection`. A peer that closes before the first byte is `Closed`; any
  other malformed or truncated request is `BadRequest`.
- `write_response(conn, status, headers, body)` writes `HTTP/1.1 NNN <reason>`, the `"Name: value"` headers (checked
  as for requests) and `Content-Length`; a status outside `100..=599` or a body on 1xx, 204 or 304 is `BadRequest`.
  Bytes after one request are dropped (no pipelining); no timeout is set, so call `set_timeout` after `accept`.
- `serve(listener, workers, handle)` accepts connections and runs `handle(conn)` in one task per connection, at
  most `workers` at once (`1..=1024`, otherwise it aborts), closes each connection after its handler, and never
  returns. A handler that aborts prints its report on stderr and ends only its own task. Handlers share nothing by
  themselves: state that several requests read or change lives in a `Shared` that `main` makes and each handler
  captures (`zontan doc std.task`, `zontan doc http-server`), state that must outlive the process in a file or another
  service; `stop` of the task running `serve` stops its connection tasks.

## Binary bodies

Every HTTP function above that carries a body has a twin named `<name>_bytes` whose bodies are `Bytes`, and the two
structs have twins `HttpResponseBytes` and `HttpRequestBytes` (same fields, `body: Bytes`):

```
http_get_bytes(url: Str) -> Result[HttpResponseBytes, NetError] uses net
http_post_bytes(url: Str, content_type: Str, body: Bytes) -> Result[HttpResponseBytes, NetError] uses net
http_request_bytes(method: Str, url: Str, headers: List[Str], body: Bytes) -> Result[HttpResponseBytes, NetError] uses net
write_request_bytes(conn: Conn, method: Str, url: Str, headers: List[Str], body: Bytes) -> Result[Unit, NetError] uses net
read_response_bytes(conn: Conn, method: Str) -> Result[HttpResponseBytes, NetError] uses net
read_request_bytes(conn: Conn) -> Result[HttpRequestBytes, NetError] uses net
write_response_bytes(conn: Conn, status: Int, headers: List[Str], body: Bytes) -> Result[Unit, NetError] uses net
```

- A twin sends and reads exactly what its text function does (URL rules, headers, `Content-Length`, chunked
  decoding, timeouts, statuses, errors); only the UTF-8 check of the body is gone. `to_text(response.body)` gives the
  text back without a copy (`zontan doc bytes`).
- The halves mix: `write_request` then `read_response_bytes`, or `write_request_bytes` then `read_response`.
- The body is returned as sent: `Content-Encoding` (gzip) is not decoded, and std sends no `Accept-Encoding`.
- Bodies are held in memory, both ways.
- A download: `let r = http_get_bytes(url)?` then, when `r.status == 200`, `write_bytes(path, r.body)?` (std.fs) and
  `sha256(r.body).hex()` (std.crypto) to check it.

## TLS

- `https://` URLs and `connect_tls(host, port)` speak TLS 1.3, or TLS 1.2 with a server that lacks 1.3, and check the server's certificate chain against
  the build machine's CA bundle, embedded in the binary by `zontan build`, and its names against `host`. A TLS `Conn` works with every function above
  (`read`, `write_bytes`, `set_timeout`, `write_request`, ...); the handshake may take 30 s, then there is no timeout
  until `set_timeout`. `close` sends `close_notify`.
- `set_ca_certs(read_file(ca_path)?)?` once in `main` trusts a private CA (or a self-signed development
  certificate) instead of the default roots, for every later handshake and in tasks spawned after it; the text holds
  one or more `-----BEGIN CERTIFICATE-----` blocks. Without a call, the roots are, in order: the bundle file named by
  `SSL_CERT_FILE` at run time; the roots embedded at build time (`SSL_CERT_FILE` set for `zontan build` picks that
  bundle, else the system one); the system bundle when nothing was embedded. Verification cannot be turned off.
- `BadCertificate(text)`: the server's identity could not be checked; do not retry, fix the trust, the name or the
  clock. The text says which: `localhost:8443: certificate chain for localhost ends at "CN=Dev CA", which is not a
  trusted root; pass that CA to set_ca_certs to trust it`, `... certificate is for *.other.net, not api.example.com`,
  `... expired on 2026-10-01 (now 2026-11-21)`.
- `BadResponse`: the server broke or refused TLS (an alert, TLS 1.1 or older, plain HTTP on the port). `Closed`,
  `Timeout`: the network, maybe retry.
- TLS 1.2 and 1.3 (TLS 1.2 needs ECDHE, an AEAD suite and the extended master secret), no client certificates, no session resumption. A TLS connection belongs to the task that opened it:
  using it in a task spawned later is `NetOther`.

`zontan doc http-client` and `zontan doc http-server` are whole programs; http-client ends with https and a private
CA over one kept-alive `connect_tls` connection.
