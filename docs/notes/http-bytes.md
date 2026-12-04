# std.net: HTTP bodies as `Bytes`

Status: APPROVED by the user 2026-11-28 (branch `http-bytes` from main 8def146). Build step 1 DONE 983dfd6 (twins, golden, capabilities cases); oracle, speed, probe, eval and documents open. Gap row 3 of
[goals](../goals.md#general-purpose-coverage), shape S44 of [shapes](../shapes.md).

Why: `http_get` on a PNG answers `Err(BadResponse("<peer>: the body is not UTF-8 text"))`, and so does every other
HTTP reader of `std.net`. A program cannot download an image or an archive, nor accept an upload, from std. The
decoding in `lib/runtime.zt` is already byte-clean; only the last step (`utf8_body`) refuses the body.

## Decisions at a glance

Each point was decided for agents; the reason is in the section named.

| Question | Decision |
|---|---|
| Shape | One rule: every `std.net` HTTP function that carries a body has a twin named `<name>_bytes` whose bodies are `Bytes`; the two structs gain the suffix `Bytes` (§1) |
| How many twins | All seven, not the smallest three (§2) |
| Text functions | Unchanged, the `BadResponse` text included (§3) |
| Pointer to the twin | In `zontan doc std.net` and the SPEC row, not in the error text (§3) |
| Run policy | The three one-shot twins pass the same `--allow-net` gate as `http_get`, `http_post`, `http_request` (§4) |
| `std.web` | No twin of `fetch`; the web and wasm targets have no `Bytes` (§4) |
| Body size | In memory, as today; a body larger than memory is a later item (§6) |
| Speed | A sized body is received straight into a buffer of its exact length; the text functions share the path (§5) |
| Eval task | `033-download-verify` for S44 (032 went to `flags`) (§7) |

## 1. API

```
import std.net (http_get_bytes, HttpResponseBytes, NetError)

pub struct HttpResponseBytes { status: Int, headers: Map[Str, Str], body: Bytes }
pub struct HttpRequestBytes { method: Str, path: Str, query: Str, headers: Map[Str, Str], body: Bytes, keep_alive: Bool }

pub fn http_get_bytes(url: Str) -> Result[HttpResponseBytes, NetError] uses net
pub fn http_post_bytes(url: Str, content_type: Str, body: Bytes) -> Result[HttpResponseBytes, NetError] uses net
pub fn http_request_bytes(method: Str, url: Str, headers: List[Str], body: Bytes) -> Result[HttpResponseBytes, NetError] uses net
pub fn write_request_bytes(conn: Conn, method: Str, url: Str, headers: List[Str], body: Bytes) -> Result[Unit, NetError] uses net
pub fn read_response_bytes(conn: Conn, method: Str) -> Result[HttpResponseBytes, NetError] uses net
pub fn read_request_bytes(conn: Conn) -> Result[HttpRequestBytes, NetError] uses net
pub fn write_response_bytes(conn: Conn, status: Int, headers: List[Str], body: Bytes) -> Result[Unit, NetError] uses net
```

Rules:

- A twin does what its text function does, byte for byte on the wire, with every body in its signature a `Bytes`:
  the same URL rules, headers, `Content-Length`, chunked decoding, timeouts, statuses and `NetError` values. The only
  difference is that no body is checked for UTF-8, so "the body is not UTF-8 text" never comes from a twin.
- Equivalence, asserted by a test: `http_get(url)` equals `http_get_bytes(url)` followed by `to_text(body)`, with
  `None` turned into that `BadResponse`. `to_text` and `to_bytes` copy nothing ([bytes](../bytes.md)), so a program
  that wants text from a twin (binary upload, JSON reply) pays one call.
- The two halves over an open connection mix freely: `write_request` (text) then `read_response_bytes` is a `GET`
  with headers and a binary reply; `write_request_bytes` then `read_response` is a binary upload with a text reply.
  The one-shot forms do not mix: with `http_request_bytes` an empty body is `b""`.
- `Content-Encoding` is not decoded, as today: the bytes are those the server sent. Std sends no `Accept-Encoding`.

The download of S44, whole:

```
let response = http_get_bytes(url).map_err(fn(e) { "GET ${url}: ${e}" })?
if response.status != 200 {
    return Err("GET ${url}: status ${response.status}")
}
write_bytes(path, response.body).map_err(fn(e) { "${path}: ${e}" })?
```

## 2. Seven twins, not three

The smallest set that removes the gap is `http_get_bytes`, `http_request_bytes` and `read_request_bytes`. Chosen:
all seven. An agent that has seen one twin derives the others from the rule, and a derived name that does not exist
costs a compile round and a doc lookup; with seven, every name the rule produces exists. The cost is small: Bytes is
a `Str` inside the runtime, so the three writers (`write_request_bytes`, `write_response_bytes` and the request side
of the one-shot twins) reuse the text functions' code as `net_write_bytes` reuses `net_write_result`, and the readers
are the existing decoders without `utf8_body`. The SPEC row grows by one phrase, not seven names.

Rejected:

- A `body_bytes` field on `HttpResponse`, or `http_get` returning a lossy or empty `body` for a binary reply: a
  program that runs today would print something else ([direction](../direction.md) §6.4), and every program that
  builds an `HttpResponse` would stop compiling.
- `HttpResponse[B]` with a type parameter: one more thing to write in every signature that mentions a response, for
  two instances.
- An overload `write_response(conn, status, headers, body: Bytes)`: user overloads resolve on the first argument's
  type, and `conn` is first in both.
- `download(url, path)` that streams to a file: it ties the `net` gate to file scopes and is the answer to bodies
  larger than memory, which is the later item of §6, not this one.

## 3. The text functions stay, message included

`http_get` and the six others keep their behavior and their error text. Adding "use `http_get_bytes`" to the text
would change what a running program prints when it shows the error, which the evolution rule of direction §6.4
forbids. The pointer goes where an agent looks after that error: the sentence of `zontan doc std.net` that says the
body must be UTF-8 names the twin, and the SPEC §9 row lists `http_get_bytes`, which is in the agent's context
before it writes the first call.

Names stay `HttpResponseBytes` and `HttpRequestBytes`: the suffix rule covers functions and structs alike, so there
is one thing to remember.

## 4. Run policy and targets

- `http_get_bytes`, `http_post_bytes` and `http_request_bytes` join `http_get`, `http_post` and `http_request` in the
  run-policy gate (`compiler/ir.zt`, runtime `checked_http_*`): same host and port check, same refusal text, same
  manifest effect `net`. The four connection twins need no gate of their own, as their text functions need none: the
  connection was already gated by `connect`, `connect_tls` or `listen`. [capabilities](../capabilities.md) lists the
  new names.
- `--target wasm`: `std.net` is refused as a whole, twins included. `--target web`: the twins join the waiting-call
  list of `compiler/web_gate.zt` and get the same message as `http_get` (use `fetch`). `fetch` gets no twin: those
  targets have no `Bytes` (deferred 2026-11-24), so a binary `fetch` waits for wasm `Bytes`.
- `compiler/` stays `Bytes`-free; the twins are names in builtin tables there, nothing more. No seed refresh.

## 5. Speed

Bar ([shapes](../shapes.md) §5): `http_get_bytes` of a 64 MB body within 1.0x Go's `http.Get` plus `io.ReadAll`.

Measured today on the text path, the closest thing that runs (macOS arm64, loopback, Go server, 10 GETs of 64 MB of
ASCII in one process, best of 3):

| Body | Zontan `http_get` | Go | Ratio |
|---|---|---|---|
| `Content-Length` | 0.44 s (user 0.18, sys 0.25) | 0.11 s (user 0.04, sys 0.10) | 3.8x |
| chunked | 0.41 s (user 0.17, sys 0.23) | 0.10 s (user 0.04, sys 0.09) | 4.1x |

So removing the UTF-8 scan alone will not meet the bar. Suspected causes, to be measured before any is fixed: the
receive buffer starts at 64 KB and doubles (each step a copy and fresh pages), `raw_byte_slice` then copies the whole
body out of it, and each request maps and unmaps its large blocks. Plan, in this order, stopping when the bar is met:

1. Sized body: once the head is parsed, allocate a `Str` of exactly `Content-Length`, move the body bytes that
   arrived with the head (at most one buffer) into it, and receive the rest straight into it. No growth, no final
   copy.
2. Chunked and until-close bodies: decode chunks in place in the receive buffer, or grow by a larger factor; decided
   by the profile.
3. The text functions use the same path and then validate, so `http_get` gets the same gain. That changes time only.

The bar is measured as the other bars are: Linux arm64 Docker, `ZONTAN_CPUS=1`, one GET per process as well as ten,
a scenario under `bench/perf/http`. If it is still missed after steps 1 and 2, the miss gets a row in the "Missed
bars" table of goals.md and the stage ends; the focus order (breadth first, speed threads frozen) does not allow a
longer chase here.

## 6. Limits kept

- Bodies are held in memory, request and response. A download larger than memory needs a streaming form (`Chunks`
  out of a response, or `download(url, path)`); that is a separate item, listed as open in net.md when this lands.
- Redirects are not followed (item `url`). A gzip-encoded body is returned as sent (item `deflate` brings `gunzip`).
- TLS, timeouts and keep-alive behave as in the text functions; nothing new.

## 7. Tests, oracle, probe, eval

- Golden `tests/net/http_bytes.zt`, self-contained (a `serve` task and a client in one program, no Go), so every
  verify run has it on every native target: a body of all 256 byte values through each of the seven twins, sized and
  chunked, empty, on a `HEAD`, mixed halves, the equivalence of §1, and `http_get` still answering `BadResponse` on
  that body.
- Capabilities: `tests/capabilities` cases for the three gated twins, denied and granted, beside those of `http_get`.
- Oracle `tests/http_oracle/run.sh`, Go as a development-only tool like `tests/time_oracle`: Go's `net/http` server
  with bodies of every byte value, lengths 0, 1 and around the buffer edges (65,535 to 65,537 and 64 MB), sized,
  chunked with uneven chunks and until-close, read by the Zontan twins and compared by length and SHA-256; and Go's
  client against a Zontan server built on `read_request_bytes` and `write_response_bytes`. One mutant of the decoder
  must be caught.
- x86-64: golden only, through `zt-x64-golden`.
- Probe `bench/shapes/s44-download`: serves a binary file from a task, downloads it with `http_get_bytes`, saves it,
  prints its length and SHA-256. S44 moves to `std`, the meter's numbers go into goals.md.
- Eval task `bench/tasks/033-download-verify` (shapes decision 8, S44 is the only shape this stage closes): standard
  input lists `url sha256` lines; the program downloads each body, checks the digest, saves the good ones under a
  directory by the URL's last segment, prints one line per URL (`ok <name> <bytes>`, `mismatch <name>`,
  `failed <name>: <status or error>`) and exits 1 if any line is not `ok`. References in Zontan, Go and Python, cases
  served by the harness's `CheckServer` as in 021.

## 8. Where it lands

`lib/std/net.zt` (signatures, structs), `lib/runtime.zt` (readers without `utf8_body`, `checked_http_*_bytes`, the
exact-length receive), `compiler/codegen.zt` (name to runtime root), `compiler/ir.zt` (gate), `compiler/bytes.zt`
(builtin list), `compiler/wasm_codegen.zt`, `compiler/web_gate.zt`, `compiler/zontan.zt` (`OptionalRoot`),
`lib/runtime_roots`, `compiler/stdlib.zt` (generated). Documents: `lib/doc/std.net.md`, `lib/doc/bytes.md` (its
table of `Bytes` functions in other modules), topic `http-client` (a download), SPEC §9 row, `docs/net.md`,
`docs/capabilities.md`, `docs/shapes.md`, `docs/goals.md`.

The `deflate` branch edits the same builtin lists; whichever merges second resolves that by hand.

## 9. Open after approval

None that blocks the build. Answered by step 1: the runtime needs no `HttpResponseBytes` type; it returns the text structs, whose layout is the same once `Bytes` is erased to `Str` (golden `tests/net/http_bytes.zt` passes on macOS arm64). Which of the §5 steps the bar needs: both, and step 2 still leaves one case over.

Results (2026-11-29), Linux arm64 Docker, `ZONTAN_CPUS=1`, 64 MiB body from a Go server on loopback, best of 3,
scenario `download` in `bench/perf/resources.zt`:

| Case | Zontan | Go | Ratio wall / cpu / peak |
|---|---|---|---|
| sized x1 | 0.02 s, 65 MB | 0.05 s, 161 MB | 0.43x / 0.35x / 0.40x |
| sized x10 | 0.17 s, 65 MB | 0.17 s, 194 MB | 0.98x / 0.73x / 0.34x |
| chunked x1 | 0.04 s, 70 MB | 0.05 s, 161 MB | 0.75x / 0.50x / 0.44x |
| chunked x10 | 0.27 s, 97 MB | 0.17 s, 226 MB | 1.59x / 1.29x / 0.43x |

Step 1 alone (exact-length sized body) left chunked at 2.6x on macOS (0.26 s vs 0.13 s for x10); step 2 (chunks
decoded straight into one growing body, head buffer compacted) brought it to 1.23x on macOS and 1.59x in the
container. Chunked x10 was missed and got a row in the "Missed bars" table of [goals](../goals.md).

Measured 2026-11-30 (Linux arm64 Docker, `perf stat`, 10 GETs of the 64 MiB body, `ZONTAN_CPUS=1`):

| | sized x10 | chunked x10 before | chunked x10, growth x8 |
|---|---|---|---|
| wall | 0.17 s | 0.27 s | 0.17 s |
| user / sys | 0.00 / 0.17 s | 0.03 / 0.23 s | 0.00 / 0.16 s |
| page faults | 163,884 | 325,226 | |
| `mmap` / `munmap` | 13 / 15 | 73 / 74 | |
| `read` calls | 329 | 1,307 | |
| peak RSS | 66 MB | 99 MB | 74 MB |

The suspected cause was the cause. A chunked body has no length: the body started at the first chunk (1 MiB, Go
flushes every 1 MiB) and doubled to 64 MiB, seven blocks per GET, each freshly mapped and faulted in, so a GET touched
127 MiB instead of 64 MiB and copied 63 MiB. Fix: a body grows by `BODY_GROWTH` = 8 instead of 2 (`make_room`, client
and server alike), so the same body takes 1, 8 and 64 MiB: 73 MiB touched, 9 MiB copied. Growth x4 measured 0.19 s and
82 MB. Untouched capacity is only address space: a body just past a step keeps up to 8x its size mapped but not
resident. The server's lying-client bound is unchanged in resident bytes (a 1 MiB body grows to 8 MiB of address space
on its first extra byte, and only the bytes received are touched).

The read count is the other difference (chunk-size lines go through the 4 KiB head buffer); it moved no time once the
growth was fixed.

`resources.zt download` after the fix, best of 5, two runs the same day (host load about 4.5):

| Case | Zontan run 1 / run 2 | Go run 1 / run 2 | Ratio wall, run 1 / run 2 |
|---|---|---|---|
| sized x1 | 0.030 / 0.025 s | 0.055 / 0.067 s | 0.55x / 0.37x |
| sized x10 | 0.194 / 0.196 s | 0.181 / 0.291 s | 1.07x / 0.68x |
| chunked x1 | 0.027 / 0.026 s, 65 MB | 0.052 / 0.067 s | 0.52x / 0.39x |
| chunked x10 | 0.184 / 0.198 s, 73 MB | 0.174 / 0.266 s | 1.06x / 0.74x |

Chunked x10 now costs what sized x10 costs; both sit at Go's level, and Go's own time moved 0.17-0.29 s between runs
of the same binary.

The server side grows a request body only when its buffer is full, from 1 MiB, so a client that sends a false
`Content-Length` or chunk size and then trickles bytes holds about 2 MB (the oracle case `zontan server lying` checks
the error; before the fix 64 bytes took the server to 2.1 GB resident). Oracle `tests/http_oracle/run.sh`: 62 cases
against Go `net/http`, 0 mismatches; `--mutant` (an off-by-one in the head-buffer compaction) is caught by the
`packed` chunked mode on every run.

## Sources read and not opened

Read: this repository's `std.net` HTTP code and the HTTP/1.1 chunked and `Content-Length` framing rules. Go's `net/http` is used only as a development-time oracle (`tests/http_oracle/run.sh`), run as a black box; its source is not read. No record of anything else.
