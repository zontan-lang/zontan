# Paths and URLs: `std.path`, `std.url`, and redirects that are followed safely

Status: APPROVED by the user 2026-12-11 (the items of §10). Stages P, U1 and U2 are built (2026-12-17); the text below is
the design as approved, with each deviation marked where it applies. Reviewed once by a separate agent, which re-ran
the counts and the Go cases and probed the compiler; its findings are worked in, the decisions that changed because
of them are marked in §10, and its own measurements are marked "review". Branch `path-url` (from main 3948b3a3);
the probes ran with the compiler of 3948b3a3 and Go 1.26.5 on macOS arm64. The user approved the direction on
2026-12-11: `path` and `url` (gap rows 25 and 21 of [goals](../goals.md#general-purpose-coverage)) as one item with
one note and three stages, P (`std.path`), U1 (URL reading, resolution, percent-coding) and U2 (redirects); paths
not POSIX-only where avoiding it is free; no IDNA; nothing that needs outside data. This note is the design.

The question: a program that serves a directory, or follows the links of a page, needs four things std does not
have: a path join that cannot leave a directory, the reverse of the percent-encoding its requests arrive in, the
resolution of a relative link, and a client that follows a redirect without handing the program's credentials to
whoever the redirect names. What is the smallest std surface that gives all four and closes shape S28?

## Decisions at a glance

| Question | Decision |
|---|---|
| Where | Two new standard modules, `std.path` and `std.url`, both pure (no effect) and on every target, wasm and web included; two new functions in `std.net`. An exception to [direction](../direction.md) §8's rule for new modules, asked for in §10 item 1 |
| `std.path` | `join_path`, `clean_path`, `base_name`, `dir_name`, `extension`, `relative_path`, `is_absolute`, `join_under`. Text in, text out, no file-system access |
| The one rule of `std.path` | Every function reads its path arguments as `clean_path` would, and every path it returns is clean and never empty |
| Traversal safety | `join_under(root, untrusted) -> Option[Str]`: `None` when the name, read by itself, climbs above where it starts, or holds a NUL byte. It refuses, it does not clamp. Lexical only: links inside the root are the run policy's job (`--allow-read=<root>`) |
| Other platforms | The contract is worded in separators and roots. Today's targets have one separator, `/`. No backslash or drive-letter handling is built |
| `std.url` | `parse_url -> Result[Url, Str]`, `resolve_url(base, reference) -> Result[Str, Str]`, `encode_component`, `decode_component`, `query_pairs`, `query_text`, `query_value` |
| `Url` | Seven fields as written, with three changes: scheme and host in lower case, the port filled in for `http`, `https`, `ws` and `wss`, and spaces and non-ASCII bytes percent-encoded the way `http_get` already sends them |
| Hosts | ASCII only. A host with non-ASCII bytes or a percent-escape is an error that says to write the `xn--` form: no IDNA |
| Two URL readers | `http_get`'s own splitter in the runtime stays. A test pins the rule that matters: no text exists on which both succeed and disagree on host, port or request target (§4) |
| Redirects | `http_get`, `http_post`, `http_request` and their twins keep returning the 3xx response, as every program written so far expects. New: `http_follow` and `http_follow_bytes` (GET only), which return the final response and its URL. This differs from the direction as first described (§5, §10 item 10) |
| Redirect safety | Every hop is a request through the same run-policy gate; `https` to `http` is refused; the program's headers go only to the host and port they were given for, and never again once a hop has left it; at most 10 redirects (§5) |
| How it is built | Plain Zontan: `lib/std/path.zt`, `lib/std/url.zt`, and the follower as ordinary std code over the public one-hop functions, so it has no way around the gate. No builtin, no runtime routine, no seed refresh |
| Bars | P and U1: each row of §7 at most 1.0x the Go expression that gives the same answer. U2: programs that do not call `http_follow` build to the same bytes |
| Oracles | Go's `path`, `path/filepath` and `net/url` as black boxes on corpora the tests generate, RFC 3986 §5.4's examples, and the agreement test of §4 |
| What it closes | S28 after U1 (std 75.7% to 77.6%), with probe `bench/shapes/s28-static-files` and the file of eval task 045. S23 keeps `html` as its one missing item |
| Left out | IDNA, a MIME table, `stem`, a `Url` writer, redirects for other methods, cookies, Windows paths, WHATWG's repairs. Each with its trigger in §8 |
| When | Now, P then U1 then U2. The stages add modules and names; nothing in 0.3's locked list changes |

## 1. What has to be explained

Counts made for this note on 2026-12-11 over the 543 Zontan episodes of `bench/results/*.jsonl` (541 distinct final
programs), by regular expressions over the program text; the script is named under "Sources".

- **Paths are glued by hand.** 97 of the 541 programs build a path with `+ "/" +` or the same inside a text
  (tasks 019, 025, 031). None of those tasks takes a path from outside the program's trust, so none of them is
  wrong today; S28 is the first shape where the joined name comes from a request.
- **The query helper is written again each time.** 44 programs (36 of task 022, 8 of task 030; review) carry their own
  `fn query_value(query: Str, key: Str) -> Option[Str]`. The two that were read split on `&` and compare a prefix;
  neither decodes `%20` or `+`. The task's tests do not ask for it. The name and the signature are taken from
  them (§3).
- **No program follows a redirect.** 82 programs call the HTTP client; none reads `location` or tests a 3xx
  status. So no recorded program depends on a redirect being returned, and none has needed one followed.
- **The shape.** S28, weight 2, tagged `gap`, missing `path; url`, "own ~35" lines ([shapes](../shapes.md)). The
  35 lines are a percent-decoder, a clean-and-join that refuses `..`, and an extension. What makes them std's
  business is not their length: the order of the steps is a known bug class (a name checked for `..` before it is
  decoded, an absolute name that replaces the root). A NUL byte in a name is already refused by `std.fs`.

**Why std and not a library.** [Direction](../direction.md) §8 (2026-12-01): std takes a new module only when code
outside the repository cannot write it (a system call, a kernel, security code that is unsafe by hand); everything
else starts as a library. Both modules can be written outside. Three reasons to ask for the exception:

1. `std.url`: the follower of §5 is std code and needs the reader and the resolver. Std cannot import a library,
   so that code is in the repository either way; a library beside it would be the second copy that the reinvention
   direction (direction §9, 2026-12-11, "one base") exists to prevent.
2. `std.path`: `join_under` is the kind of code the rule's own parenthesis names: short, and wrong in a way no
   test of the happy path shows. The other seven functions are there because it is defined by them.
3. The user's direction of 2026-12-11 named `std.path`. As libraries, S28 would be tagged `lib` and the std
   headline would not move.

The exception also goes against the newest rule, the same direction's "one boundary" (core keeps what needs
compiler privilege, the other wheels become libraries): neither module needs compiler privilege. Reason 1 holds
for `std.url` alone and reason 2 for `std.path` alone, so §10 asks for the two separately (review).

The alternative is in §8.

## 2. `std.path`

```
import std.path (join_path, clean_path, base_name, dir_name, extension, relative_path, is_absolute, join_under)

pub fn clean_path(path: Str) -> Str
pub fn join_path(base: Str, part: Str) -> Str
pub fn base_name(path: Str) -> Str
pub fn dir_name(path: Str) -> Str
pub fn extension(path: Str) -> Str
pub fn relative_path(from: Str, to: Str) -> Option[Str]
pub fn is_absolute(path: Str) -> Bool
pub fn join_under(root: Str, untrusted: Str) -> Option[Str]
```

None has an effect, none touches the file system, none aborts. A path is a `Str`, as in `std.fs`.

1. **`clean_path`** is the lexical shortest form: runs of separators become one, `.` components go, a component
   and the `..` after it go, `..` directly under the root goes, a trailing separator goes unless the path is the
   root, and what is left empty is `.`. Leading `..` components of a relative path stay. It reads no link, so
   `a/../b` is `b` even where `a` is a link to elsewhere; a program that needs the kernel's answer asks `std.fs`.
2. **The rule.** Every other function first reads its path arguments as `clean_path` would, and every path
   returned is clean and never empty. So `base_name("a/b/")` is `b`, `dir_name("a/b/")` is `a`, and
   `join_path(dir_name(p), base_name(p)) == clean_path(p)` for every `p`.
3. **`join_path(base, part)`** is `clean_path` of the two with a separator between; an empty `base` adds nothing
   (`join_path("", "b")` is `b`). `part` never replaces `base`: `join_path("a", "/b")` is `a/b`. A `..` in `part`
   can climb out of `base`; that is what `join_under` is for.
4. **`base_name`** is the last component (`/` for the root, `.` and `..` for themselves); **`dir_name`** is the
   rest (`.` when there is none, `/` under the root).
5. **`extension`** is the last `.` of the base name and what follows it, with the dot, so the base name is always
   its stem followed by its extension. It is `""` when the name has no dot, when its only dot is its first byte
   (`.bashrc`), and for `.` and `..`. `a.tar.gz` gives `.gz`; `a.` gives `.`.
6. **`relative_path(from, to)`** is the path that leads from the directory `from` to `to`, by text alone:
   `relative_path("a/b", "a/c")` is `Some("../c")`, equal paths give `Some(".")`. `None` when one is absolute and
   the other is not, or when `from` starts with `..` components that `to` does not share (their names are not
   known).
7. **`is_absolute`** says whether the path starts at a root.
8. **`join_under(root, untrusted)`** is decided by the name alone, never by comparing the result with `root`.
   Leading separators of `untrusted` are dropped first, so a request path `/css/a.css` is a name under the root.
   It is `None` when the name holds a NUL byte, or when `clean_path` of the name is `..` or starts with the
   component `..`; otherwise it is `Some(join_path(root, name))`. So `a/../b` is allowed (it stays inside), an
   empty name gives the root, and `..`, `a/../../b` and `../www/x` under the root `/srv/www` are `None`: a name
   may not leave the root and come back, which would tell the root's own name. A name such as `..foo` is an
   ordinary name. Changed after review: the draft compared the result with the root, which a root of `..` defeats.

**Where it differs from what a writer may know**, each on purpose:

| Case | Here | Elsewhere (observed in Go 1.26.5; the others from general knowledge) |
|---|---|---|
| `join_path("a", "/b")` | `a/b` | Go the same; Python's and Rust's join return `/b`, the root of many traversal bugs |
| `join_path("", "")` | `.` | Go `""`; here no function returns an empty path |
| `base_name("a/b/..")`, `dir_name("a/b/")` | `a`, `a` | Go reads the text: `..` and `a/b`; POSIX `dirname` agrees with this note on the second |
| `extension(".bashrc")` | `""` | Go `.bashrc`; Python and Node `""` |
| `extension("a/b.txt/")` | `.txt` | Go `""` |
| `join_under` on an escape | `None` | Go's file server clamps the name at the root and serves another file |
| `extension("..")` | `""` | Go `.` |
| `join_under(root, "")`, `join_under(root, "/a")` | the root, `root/a` | Go's `IsLocal` is false for `""` and for `/a`, and true for a name with a NUL byte |

**What `join_under` does not do.** It reads text. A link inside the root that points outside it is followed by the
kernel. The guard for that exists and is physical: under `--allow-read=<root>` the run policy resolves every name
beneath the root, and `..` and links cannot leave it ([capabilities](../capabilities.md) §4.3). The reference says
both in one paragraph: `join_under` makes the program answer "not found" for a hostile name on every run; the grant
contains what the program got wrong. It also says the order: decode, then `join_under`, never the other way.

**Other platforms.** The functions are specified by separators and roots, not by `/`. Linux, macOS and wasm have one
separator, `/`, and one root; a backslash is an ordinary byte there, as it is for the kernel. A Windows target would
add its separator and its roots for programs built for it, and `join_under` would refuse what escapes there. A
program that uses the module instead of `"/"` literals and `starts_with("/")` carries over unchanged, which is what
"not POSIX-only where free" buys today. Nothing for Windows is built or tested: there is no target to run it on
(direction §6.1).

## 3. `std.url`

```
import std.url (parse_url, resolve_url, encode_component, decode_component, query_pairs, query_text, query_value, Url)

pub struct Url { scheme: Str, user_info: Str, host: Str, port: Int, path: Str, query: Str, fragment: Str }

pub fn parse_url(text: Str) -> Result[Url, Str]
pub fn resolve_url(base: Str, reference: Str) -> Result[Str, Str]
pub fn encode_component(text: Str) -> Str
pub fn decode_component(text: Str) -> Result[Str, Str]
pub fn query_pairs(query: Str) -> Result[List[MapEntry[Str, Str]], Str]
pub fn query_text(pairs: List[MapEntry[Str, Str]]) -> Str
pub fn query_value(query: Str, name: Str) -> Option[Str]
```

No effect, every target. Errors are `Str` messages that start with the offending text, as `parse_rfc3339` and
`compile_regex` return them.

1. **`parse_url`** reads an absolute URL: a scheme, then the generic parts of RFC 3986. A text without a scheme is
   an error whose message names `resolve_url`. `mailto:a@b` parses (scheme `mailto`, path `a@b`, no host).
2. **`Url` holds the parts as written**, still percent-encoded, without their delimiters (`query` has no `?`,
   `fragment` no `#`), absent parts as `""`. Three things are changed, and only these:
   - `scheme` and `host` are in lower case, so `url.host == "example.com"` is the right test. This is the
     comparison allow-lists are written with.
   - `port` is the number written, else 80 for `http` and `ws`, 443 for `https` and `wss`, else 0. A written port
     is digits only and at most 65535, and an empty one (`http://h:/`) means the default: the rule of the
     runtime's `url_port`. Anything else is an error. So
     `connect(url.host, url.port)` works, and two URLs name the same server when scheme, host and port are equal.
   - a space or a non-ASCII byte in the path, query or fragment is percent-encoded, exactly as `http_get` sends it
     today ([net](../net.md) "URL"). A control character is an error, as there. A `%` that is not followed by two
     hex digits stays as written; `decode_component` is where it fails.
3. **Host.** A name of ASCII letters, digits, `-`, `.` and `_`, an IPv4 address, or an IPv6 address in brackets,
   which stay (`"${url.host}:${url.port}"` is always a valid authority, and it is the form `--allow-net` grants
   use). Non-ASCII bytes or a `%` in the host are an error that says to write the `xn--` form. The address inside
   brackets must hold a `:` and is checked for its characters only; `connect` validates the rest. (The `:` was added
   after the merge review: without it `[127.0.0.1]` parsed, which is not an IPv6 address, and the client connected to it.) `user_info` is split off at the last `@`
   of the authority and kept raw, so a host never contains one: `http://good.example@evil.example/` has host
   `evil.example`. A backslash in the authority is an error.
4. **`resolve_url(base, reference)`** is RFC 3986 §5.2 in its strict form, text to text: the usual call is
   `resolve_url(page_url, href)?` and the result goes to `http_get`. `base` must be absolute; it is read only when the
   reference is relative. It works on text
   because a record cannot tell `http://h/p?` from `http://h/p`, and resolution needs the difference. Surrounding
   blanks of an `href` are the program's to `trim`. Four points the RFC or a writer's habit leaves open (review):
   - The result is checked and written as `parse_url` reads: scheme and host in lower case, spaces and non-ASCII
     bytes encoded, and whatever `parse_url` refuses (a control character, a host that is not ASCII, a bad port)
     is an error here too. So a result always parses.
   - Dot segments are removed where §5.2.2 removes them (`..` above the root is dropped). A reference with an
     empty path keeps the base's path untouched, as the RFC says: `resolve_url("http://a/b/../c", "?y")` is
     `http://a/b/../c?y`. Go removes the dots there.
   - A relative reference whose first segment holds a `:` that is not after a valid scheme (`1:b`, `:b`) is an
     error, as the RFC's grammar says.
   - A result need not have a host: `http:g` against any base is `http:g`. `http_follow` refuses it (§5 rule 2).
5. **Percent-coding has one writer and one reader.** `encode_component` encodes every byte except letters, digits,
   `-`, `.`, `_` and `~`, as upper-case `%XX`: safe in a path segment, a query name or value, and a fragment.
   `decode_component` turns each `%XX` into its byte and fails on a `%` without two hex digits and on a result
   that is not UTF-8 (a `Str` cannot hold it). It leaves `+` alone.
6. **Queries.** `query_pairs` splits on `&`, each piece at its first `=`, reads `+` as a space and decodes both
   sides; order and repeated names are kept, empty pieces are skipped, a piece without `=` has the value `""`. The
   pair type is the prelude's `MapEntry[Str, Str]` (fields `key` and `value`), so no new type. `query_text` is the
   reverse and writes a space as `%20`, which every form reader accepts, so the module has one encoding.
   `query_value(query, name)` is the first value of `name`, decoded; pieces that do not decode are skipped. It is
   the function 44 recorded programs wrote, now decoding.
7. **Both sides of HTTP use the same functions.** `HttpRequest.path` and `.query` arrive raw and stay raw
   ([net](../net.md) "HTTP/1.1 server"): a server calls `decode_component(request.path)` and
   `query_value(request.query, "id")`; a client calls them on a `Url`.

## 4. Two readers of a URL, one meaning

`http_get` splits its URL in the runtime (`http_target` and its helpers, `lib/runtime.zt`): `http` and `https`
only, a host is required, user info is refused. That code stays. It answers a narrower question (where to connect,
what to put on the request line), its `BadRequest` texts are pinned by `tests/net/expected/http_client.stdout`, and it is on the
path of the HTTP client's speed bars.

What must hold between the two is not that they accept the same texts. It is this: **there is no text on which both
succeed and disagree** on scheme, host (compared without case), port, or the request target (`path`, and `?query`
when the text has a `?`; an empty path is sent as `/`). Where only one accepts, nothing wrong can follow: a program
that validates with `parse_url` never fetches what it refused, and what `http_get` refuses is not fetched. A
disagreement is the dangerous case: the program checks one host and the client connects to another, and in §5 the
follower would decide by one host which headers to send while the connection goes to the other.

Stage U1 pins it with a test: every URL of the corpus, and every mutation of it that moves or doubles one of
`@ : / ? # [ ] \ %` or inserts a blank, goes through `parse_url` and through `write_request` on a local connection
(the request line shows the target the runtime understood) and through `http_get` under a policy that grants
nothing (the denial text prints the host and the port, default included, so `http` and `https` differ, and nothing
is connected). One disagreement fails the stage. Changed after review: the draft read the `Host` header, which
shows neither the scheme nor a default port. The
known differences of acceptance are listed in the reference: schemes other than `http` and `https`, user info, and
hosts the runtime accepts as text and only refuses at `connect`.

## 5. Redirects (stage U2)

**The functions that exist do not change.** `http_get`, `http_post`, `http_request` and their `_bytes` twins return
a 3xx response as it is. They are in a `stable` module of two public releases, the reference says "Redirects are not
followed", and [capabilities](../capabilities.md) §4.5 tells runners the same. Making them follow would give every
program that reads a 3xx status a new meaning with no diagnostic, which is what direction §6.4's evolution rule
forbids ("a SPEC or std change") and what [http-bytes](http-bytes.md) §3 already applied to std ("the text functions keep
their behavior"). So following is two new names in `std.net`:

```
pub struct Followed[R] { url: Str, response: R }

pub fn http_follow(url: Str) -> Result[Followed[HttpResponse], NetError] uses net
pub fn http_follow(url: Str, headers: List[Str]) -> Result[Followed[HttpResponse], NetError] uses net
pub fn http_follow_bytes(url: Str) -> Result[Followed[HttpResponseBytes], NetError] uses net
pub fn http_follow_bytes(url: Str, headers: List[Str]) -> Result[Followed[HttpResponseBytes], NetError] uses net
```

A GET that follows redirects. `response` is the last response, `url` the URL it came from, without a fragment: a
page's links are resolved against it (`resolve_url(page.url, href)`). RFC 9110 has a redirect inherit the first
URL's fragment; `url` drops it on purpose, since no fragment is ever sent. `parse_url` runs on the given URL
first: an error is `BadRequest` and nothing is sent. The rules:

1. **What is followed.** Status 301, 302, 303, 307 or 308 with a `location` header. Any other response, a 3xx
   without `location` included, is the result.
2. **The next URL** is `resolve_url(current, location)`. A `location` that does not resolve, or resolves to a
   scheme other than `http` and `https`, or has no host, or carries user info, is `BadResponse` naming the hop.
   Repeated `location` lines arrive joined with `", "` ([net](../net.md)) and are resolved as the one reference
   they then are.
3. **Each hop is a new request through the public one-hop function**, so through the same run-policy check as a
   call the program wrote: the host as written in the resolved URL, before any DNS query. A hop to a host that is
   not granted ends the call with the denial of [capabilities](../capabilities.md) §6, the same value and the same
   `zontan: denied` line as a direct request, and nothing is sent to that host or to a resolver.
4. **No downgrade.** A hop from `https` to `http` is `BadResponse("<url>: redirect from https to http refused:
   <target>")`. The program asked for a channel that is authenticated and private; the hop would silently drop
   both. `http` to `https` is followed.
5. **The program's headers stay where they were sent.** They go to the first request. A later hop carries them
   only while every hop so far, this one included, went to the host and port of the first URL (as `parse_url`
   gives them), where that host's own step from `http` on port 80 to `https` on port 443 counts as staying. Once
   a hop has gone anywhere else, no later hop of the call carries them, also not one back to the first host:
   otherwise the party in between would choose the path that receives them. To such hops no header of the
   program is sent, whatever its name: credentials travel as `Authorization`, as `Cookie`, and as many names std
   cannot list (`X-Api-Key`, `PRIVATE-TOKEN`), and a `Host` or `Connection` the program gave is dropped with the
   rest. Std adds its own `Host` and `Connection` as on every request. Changed after review: the draft let the
   headers return with a hop back to the first host.
   Rules 4 and 5 are one pure function of the first URL, the scheme of the current one, whether the headers are
   still held, and the next URL (as built: without the current scheme, `http` to `https` to `http` would pass rule 4
   unseen); it is tested directly, so its cases need neither ports 80 and 443 nor a server.
6. **At most 10 redirects.** The eleventh is `BadResponse("<first url>: more than 10 redirects, the last to
   <url>")`. A loop ends the same way.
7. **Each hop is a whole `http_request`**: its own connection, its certificate checked against that hop's host,
   the 30 s read and write bounds of today. Bodies of the intermediate responses are read and dropped, with their
   `set-cookie`; std keeps no cookies. Both functions run on the bytes twin, and `http_follow` checks UTF-8 on the
   last body only, so an intermediate body that is not text does not end the call.
8. **Only GET.** There is no body to send again and no method to rewrite. A program that must follow a POST reads
   the 3xx it gets today and calls `resolve_url` (§8).

**Built without privilege.** The follower is ordinary Zontan in std: a loop over `http_request_bytes`,
`resolve_url` and `parse_url`. It is published under `std.net` the way `lib/std/calendar.zt` is published under
`std.time` (`importable_std_bodies` in `compiler/program.zt`). Its file imports `std.net` and `std.url` and nothing
else, in particular not `std.native`, whose system calls a std body could otherwise reach; a test pins its import
lines (review: the draft claimed the property without the import rule). With that, "every hop is checked" is not a
property a reviewer has to trace through the runtime: the file has no other way to send. Probed for this note: a
std module written in Zontan that calls `http_get` on `x.invalid` under `--allow-net=127.0.0.1` gets
`NetOther("x.invalid:80: not in --allow-net=127.0.0.1")` and the `zontan: denied` line, and "no such host" without
a policy; so the policy lowering reaches std bodies. Probed by the review with a scratch std directory: a body
published under `std.time` can import that module's own declarations and `std.net`, declare `Followed[R]`, and
its `http_get` is denied under a policy. Publishing under `std.net` itself needs the compiler change and is not
probed. If it cannot be done, U2 says so before it builds anything else; the fallback is a follower in the runtime
that calls the checked one-hop routine, with the tests below as the proof instead of the structure.

**What std does not judge.** Whether a host is one the program should talk to. Without a policy a redirect may name
`localhost` or a private address, as a URL given by anyone may; a program that fetches addresses chosen by others
runs under `--allow-net` grants. And a granted host that relays to elsewhere is trusted to, as capabilities §4.5
already says of every granted name.

**Text that changes.** Capabilities §4.5's last bullet becomes: "`http_get`, `http_post`, `http_request` and their
twins do not follow redirects. `http_follow` and `http_follow_bytes` do, and make each hop a new checked request:
a hop to a host that is not granted is denied like a direct call." §6's table gains that row. [net](../net.md)
gains the section and drops "Redirects, percent-decoding helpers" from "Later steps".

## 6. What does not change

- No function of `std.net`, `std.fs` or the prelude changes its behaviour or its messages. No program that
  compiles today changes its meaning; a program that imports neither module and does not call `http_follow` builds
  to the same bytes.
- `HttpRequest.path` and `.query` stay raw. `NetError` gains no variant (an exhaustive `match` in an old program
  still compiles).
- `compiler/` keeps its own path helpers (`import_file`, `shown_path`) until the step of the reinvention direction
  that moves the compiler onto std; the wasm seed rule is untouched. `std.archive` keeps its own name check: it
  refuses every `..` component, which is stricter than `join_under` and pinned by its oracle.
- The run policy, its grants and the file-system walk are not touched.

## 7. Bars, oracles, probe, eval

Go 1.26.5 on macOS arm64, best of three `testing.Benchmark` runs, measured for this note; each row is the Go
expression that gives the same answer as the Zontan call, since the calls do not always split the work the same
way. The stages measure again in the Linux arm64 container, the house host, and on x86-64.

| Stage | Zontan call | Go expression | Go, ns |
|---|---|---|---|
| P | `clean_path`, a clean 32-byte path / a path with `//`, `.`, `..` and a trailing `/` | `path.Clean` | 30 / 65 |
| P | `join_path(base, part)` | `path.Join` | 45 |
| P | `base_name` / `dir_name` / `extension` | `path.Base`, `path.Dir`, `path.Ext` of `path.Clean` | 35 / 54 / 37 |
| P | `relative_path` | `filepath.Rel` | 94 |
| P | `join_under` | `filepath.IsLocal` and `path.Join` | 73 + 45 |
| U1 | `parse_url`, an 88-byte URL with port, query and fragment / `http://example.com/` | `url.Parse` | 158 / 87 |
| U1 | `resolve_url(base, "../../items/7?x=1")` | two `url.Parse`, `ResolveReference`, `String` | 480 |
| U1 | `encode_component`, 66 bytes of mixed text | `url.PathEscape` (the nearest: it leaves `$&+=:@`) | 156 |
| U1 | `decode_component` of that | `url.PathUnescape` | 223 |
| U1 | `query_pairs`, four pairs / `query_value` on them | `url.ParseQuery` / and `Get` | 223 / 223 |
| U1 | `query_text`, four pairs | `url.Values.Encode` (it also sorts) | 284 |

Bar: every row at most 1.0x Go, in time. Allocations and peak memory are reported beside each row; code size and
build time are reported too. This is narrower than [sources](../sources.md) §7.1 (time and memory against the best
of C/C++, Rust and Go): the bar the shapes document set for `url` is Go's `net/url`, and the functions are not on
any measured program's hot path. A miss is classified as sources §7.2 says and goes to the user. The stage commits
the Zontan and Go bench programs under `bench/perf` and measures both on the same host; the numbers above are an
aim, and the review got other values from inputs of its own (PathEscape 259 ns, ParseQuery 369, Parse 165). The
inputs behind the table: the URL
`https://api.example.com:8443/v1/users/42/orders?status=open&page=3&q=caf%C3%A9+au+lait#top`; the paths
`/srv/www/static/css/site.min.css` and `/srv//www/./static/../static/css/site.min.css/`; the join of `/srv/www`
and `static/css/site.min.css`; the relative path from `/srv/www/static` to `/srv/www/media/img/a.png`; the name
`static/css/../css/site.css`; the text `The quick brown fox jumps over the lazy dog, café & crème = 100% / ok?`;
the query `status=open&page=3&q=caf%C3%A9+au+lait&x=1`. A toy split of the 88-byte URL into five slices and a
number, written for this note, takes 76 to 81 ns in Zontan against Go's 158 ns for a whole parse with validation;
that shows the parse row is within reach, not that it is met.

**Oracles.**

- P: every string of at most 9 bytes over `a`, `.`, `/` (29,524 strings) through the one-argument functions, and
  every pair of strings of at most 5 bytes (132,496 pairs) through `join_path`, `relative_path` and `join_under`,
  against Go's `path` and `path/filepath` on the same input. The comparer applies the rows of §2's difference
  table as rules of this note and checks them; it never skips an input. `join_under` is also checked against its
  own property in a Zontan test: the result is `None`, or `relative_path(root, result)` is `Some` of a path whose
  first component is not `..` (a name such as `..a` is in the corpus and is allowed). NUL and backslash cases are written by hand.
- U1: the 23 normal and 19 abnormal examples of RFC 3986 §5.4, written into the test; Go's `net/url` on a seeded
  corpus the test generates (200,000 URLs and 200,000 base and reference pairs from a small grammar whose parts
  include every delimiter in odd places, and every reference of at most 6 bytes over `a : / ? # @ [ ] % .` against
  three bases). Go differs from this note in known classes, each a rule in the comparer: Go keeps the host's case,
  decodes its `Path` (the comparer reads `EscapedPath`), accepts a non-ASCII host, refuses a bad escape in a path
  at parse time, and refuses `;` in `ParseQuery`. Found by the review in the same Go, and rules of the comparer
  too: Go accepts a port above 65535, an empty host (`http://:80/`) and a host of sub-delimiters, validates the
  IPv6 literal and accepts a zone, drops an empty fragment, refuses a bad escape in a fragment, accepts a control
  byte in a fragment, decodes `%ff` in `PathUnescape`, puts `mailto:a@b` in `Opaque`, and removes dot segments
  for a reference with an empty path. A class the stage finds beyond these goes into its report with one example,
  for the user to decide; it is not added silently. Round trips in Zontan tests: `decode_component(encode_component(s))
  == s` and `query_pairs(query_text(p)) == p` on seeded UTF-8 text, and Go's `ParseQuery` reads `query_text`'s
  output back. The agreement test of §4.
- U2: a listener in the test program answers hand-written redirects, one case per rule of §5 (each of the five
  statuses, a relative `location`, a chain of 10 and of 11, a loop, another host, another port, a hop away and
  back, a missing and a malformed `location`), and records which headers each hop received. The downgrade and the
  `http` to `https` step are cases of the pure function of rule 5; one end-to-end downgrade runs against the
  `https` listener of the `tests/tls` fixture, since std has no TLS server. `tests/capabilities` gains: a granted host that redirects to a denied one (the denial text, and no
  connection attempt), and to `x.invalid` (the policy text, not "no such host"). Three seeded mutants must each
  fail a test: the hop count not checked, the headers kept on another host, the downgrade followed.
- `tests/path_oracle` and `tests/url_oracle` follow `tests/time_oracle` (`oracle.go`, `check.zt`, `run.sh`); Go is
  a dev-only dependency, as there.

**Probe and meter.** `bench/shapes/s28-static-files`: one program serves a fixture directory from its own listener
and requests it (as `s44-download` does): a file by extension with its content type, a name with a space and a
non-ASCII letter percent-encoded, `/` answered by `index.html`, a missing file, and `/../secret`, `/%2e%2e/secret`,
`/a/%2e%2e/%2e%2e/secret` and `/%00` answered 404 with the secret unread. Its content types are a table of its own,
under the 20-line rule of shapes §1 point 3. U1 writes it, re-tags S28 to `std` with `Missing` `-`, and copies the
meter's numbers into goals: std 81 to 83 of 107 (75.7% to 77.6%), std and process 79.4% to 81.3%. Row 25 is done
after P; row 21 is done after U2, and S23 keeps `html`.

**Eval.** Shapes rule 8: U1 adds the file of task `045-static-files` (the task text, its cases, references in
Zontan, Go and Python) for S28. Running it costs API money and is asked separately. Both modules are `preview` in
the README table until it has run and a passing program imports them (rule of 2026-12-03); U2's functions join
`std.net`, which is `stable`, and are marked `preview` in its reference until an eval program calls them.

## 8. Alternatives and what is left out

- **Libraries (`zontan-path`, `zontan-url`) instead of std.** Follows direction §8 to the letter. Rejected for the
  three reasons of §1; if the exception is refused, P and U1 become two repositories, S28 is tagged `lib`, and U2
  is dropped or carries a private copy of the resolver.
- **`http_get` follows redirects.** What the direction first described. Rejected in §5: old programs would change
  meaning silently. It would also make every runner's reading of capabilities §4.5 out of date without a new flag
  or name to notice.
- **A helper only (`resolve_url` on the `location` header, the loop in the program).** Smallest, and the gate
  needs no argument. Rejected as the only form: rules 4 and 5 of §5 would then be written by each program, and the
  common case (a token for one API, a download that redirects to a storage host) is the one where forwarding the
  header is both the natural code and the leak. It stays available for what `http_follow` does not do.
- **One URL reader: `http_target` rebuilt on `parse_url`.** One definition instead of a test between two.
  Rejected for now: no program gains anything, the `BadRequest` texts and the client's speed rows are at risk, and
  the runtime would call into a std body on every request. Trigger: a disagreement the test of §4 finds that
  cannot be fixed on one side.
- **`join_under` clamps instead of refusing.** Never fails, as Go's file server. Rejected: a hostile name gets
  another file instead of an error, and the program cannot log the attempt.
- **`Url.path` decoded.** Shorter for the common case. Rejected: `%2F` and `/` become one, and the server side
  would then have two conventions (`HttpRequest.path` is raw).
- **`port: Option[Int]`.** Exact about what was written. Rejected: every caller unwraps it to the scheme's
  default, and the follower's same-server test needs the default anyway.

Left out, each with its trigger:

| Left out | Trigger |
|---|---|
| IDNA (Unicode host names) | none: it needs tables std does not carry ([sources](../sources.md) §8.1) |
| A table of content types by extension | none: sources §8.1 names media types as authority data, so std carries no such table without a new decision recorded there; a program carries its own |
| `stem`, `with_extension`, a list of components | a recorded program slices a base name by `extension`'s length |
| A writer from `Url` back to text | a recorded program rebuilds a URL from the fields by hand |
| Redirects for POST and other methods; a hop limit as a parameter | a recorded program loops over `resolve_url` for it |
| Cookies | a design of its own |
| Windows separators, drive letters, UNC roots | the Windows target (direction §6.1) |
| WHATWG's repairs (a backslash read as `/`, tabs and newlines removed, special-scheme rules) | none planned: std reads RFC 3986 and refuses the rest |
| Decoding to `Bytes` (escapes that are not UTF-8) | a served directory or an API that needs such names |

## 9. What changes where

| Place | Change |
|---|---|
| `lib/std/path.zt`, `lib/std/url.zt` (new) | The modules in plain Zontan with their tests; about 150 and 400 lines of code (estimates) |
| `lib/std/` follower (U2, new, internal name) | About 80 lines over `http_request`, `http_request_bytes`, `resolve_url`, `parse_url`; `compiler/program.zt` publishes it under `std.net`; `compiler/check.zt`'s `imports_calendar` and `with_calendar` are written for `std.time` alone and need the same for `std.net` (review) |
| `tools/embed.zt`, then `compiler/stdlib.zt` | Three `std_entry` lines and the doc topics; `stdlib.zt` is generated |
| `compiler/check.zt` | `STD_MODULE_LIST` gains `std.path` and `std.url`; the expected outputs that print the list (`tests/modules`, `tests/capabilities/expected/std_native_subdir.stdout`, the E0204 cases of `tests/errors`) |
| `compiler/suggest.zt` | Renames for the names models bring: `basename`, `dirname`, `normpath`, `relpath`, `splitext`, `urljoin`, `urlparse`, `quote`, `unquote`, `parse_qs`, `parse_query`, `url_decode`, `url_encode`, `urlencode`, `urldecode`, `encode_uri_component`, `decode_uri_component`, `query_escape`, `path_escape`, `path_join`, `safe_join`, `secure_join`; `http_get`'s reference points to `http_follow` |
| `lib/doc/std.path.md`, `lib/doc/std.url.md` (new), `lib/doc/std.net.md`, `http-client.md`, `http-server.md`, `topics` | The reference: §2's rule and difference table, the decode-then-join order with the grant, §3, §5's rules |
| SPEC §9 | Two rows in the table of standard modules; `http_follow` in the `std.net` row. The stage reports the SPEC's growth in bytes: its size is already a missed bar ([goals](../goals.md#missed-bars)) |
| README stability table | `std.path` and `std.url` under `preview` |
| `docs/net.md`, `docs/capabilities.md` §4.5 and §7 | §5 "Text that changes" |
| `docs/shapes.md`, `docs/goals.md` | S28's row and note, the `url` paragraph of shapes §5, gap rows 21 and 25, the "Path utilities" line, the targets table |
| `tests/path_oracle`, `tests/url_oracle`, `tests/net`, `tests/capabilities`, `tests/native` | §7; one case per function on the three native targets and wasm |
| `bench/shapes/s28-static-files`, `bench/tasks/045-static-files`, `bench/perf` rows for §7's table | §7 |
| Seeds | No refresh |

## 10. For approval

1. **Two new standard modules**, each `preview`, pure, on every target, each an exception to direction §8's rule
   for new modules and to the "one boundary" of direction §9; the reasons are in §1, the alternative in §8.
   Split after review, since the reasons differ:
   - **1a. `std.path`**, because `join_under` is safety code and is defined by the other functions.
   - **1b. `std.url`**, because the follower of item 12 is std code and needs it.
2. **`std.path`'s eight functions and its one rule** (§2 points 1 and 2). `is_absolute` goes beyond the list of the
   direction; it is there so that programs do not test for `/` themselves.
3. **The deliberate differences from Go, Python and Rust** in §2's table: `part` never replaces `base`, no empty
   path is returned, base and directory are read from the clean path, `extension` keeps the dot and is empty for
   a dot file.
4. **`join_under` refuses and returns an `Option`**; decided by the name alone (changed after review), NUL
   refused, leading separators of the name dropped; links are left to `--allow-read`, and the reference says so.
5. **Paths per target, `/` only today**: the contract speaks of separators and roots; no backslash or drive
   handling is built.
6. **`Url` and `parse_url`** (§3 points 1 to 3): seven fields as written with three changes (lower case, the port
   filled in, spaces and non-ASCII bytes encoded as `http_get` does); a scheme is required; a host is ASCII, and
   anything else is an error that names the `xn--` form.
7. **`resolve_url` works on text**, RFC 3986 §5.2 strict, with the four points of §3 point 4 (added after
   review): the result is checked and written as `parse_url` reads, an empty-path reference keeps the base's
   dots, a `:` in a first segment without a scheme is an error, a result may lack a host.
8. **Percent-coding and queries** (§3 points 5 to 7): one strict encoder, a decoder that fails on a bad escape or
   on bytes that are not UTF-8, `+` read as a space only in queries, a space written as `%20`, pairs as
   `List[MapEntry[Str, Str]]` in order, `query_value` total.
9. **Both URL readers stay, and a test forbids a disagreement** where both succeed (§4).
10. **`http_get` and the other existing functions keep returning 3xx responses; following is new names**,
    `http_follow` and `http_follow_bytes`, each with and without headers, returning `Followed[R]`. This differs
    from the direction as first described ("`http_get` follows redirects"), for the reason in §5.
11. **The eight redirect rules of §5**: the five statuses, the resolved `location`, every hop through the policy
    gate with the same denial as a direct call, no `https` to `http`, the program's headers only to the host and
    port they were given for (and that host's step from `http` to `https`) and never again once a hop has left it
    (changed after review), at most 10 redirects, a whole request per hop, GET only.
12. **The follower is plain std code over the public one-hop functions**, published under `std.net`, importing
    only `std.net` and `std.url`, with a test on its import lines; the fallback
    if the compiler cannot publish it that way is a runtime follower over the checked routine, reported before it
    is built.
13. **Bars**: every row of §7's table at most 1.0x Go in time, memory reported (narrower than sources §7.1, named
    in §7); programs that use none of the new names build to the same
    bytes. Oracles as in §7, with three seeded mutants for U2.
14. **S28 is re-tagged `std` at the end of U1** with the probe of §7; U1 writes the file of eval task 045. Running
    the eval is asked separately, and the modules stay `preview` until it has run.
15. **Left out, each with a trigger** (§8's table).
16. **Stages P, U1, U2 now, in that order** (§11), each merged to main when its bars are met or its misses decided.

Expensive to reverse: the names, and items 3, 6 and 8, from the day the modules are `stable`, because programs
then rely on what the functions return; item 11's header rule, because a program may come to rely on a header
arriving; and item 10 in one direction only (new names can be joined by a following `http_get` later, a following
`http_get` cannot be taken back). Cheap to change later: items 12 and 13, and anything in item 15, since a function
added changes no program.

Decision (2026-12-11): all items (1a, 1b, 2 to 16) are approved.

## 11. Stages

| Stage | Content | Bars | Model |
|---|---|---|---|
| P | `lib/std/path.zt`, its reference, SPEC row, README `preview`, the module list and its expected outputs, `tests/path_oracle`, goals row 25 | the P oracle of §7 with no mismatch on the three native targets and wasm, optimized and `--no-opt`; the P rows of §7's table; every `bench/perf` program builds to the same bytes | large high |
| U1 | `lib/std/url.zt`, its reference, `tests/url_oracle`, the agreement test of §4, the `suggest.zt` renames, the S28 probe and re-tag, the file of eval task 045, shapes and goals | the U1 oracle with no mismatch outside the comparer's named classes; no disagreement in the agreement test; the U1 rows of §7's table; the meter passes with S28 `std`; same-bytes as in P | large high |
| U2 | `http_follow`, `http_follow_bytes`, `Followed`, net and capabilities texts, the `tests/net` and `tests/capabilities` cases, goals row 21 | every case of §7's U2 list; the three mutants caught; `tests/net/http_client.zt` and the capability matrix unchanged and passing; the HTTP client rows of `bench/perf` unchanged; same-bytes for programs that do not call the new names | large high |

Each stage is verified on the three hosts. One review by a separate agent covers the branch before it merges. A
missed bar is reported with its cause and decided by the user.

## 12. Not measured when the note was approved (2026-12-11)

- No line of either module exists. The line counts of §9 are estimates, and the only Zontan timing is the toy
  split of §7.
- The Go numbers are macOS arm64, best of three short runs on a machine that was not quiet; they are baselines to
  aim at, not the stage's measurement.
- Publishing a body under `std.net` itself (§5). The review probed the same arrangement under `std.time` in a
  scratch std directory; the compiler change for `std.net` is not made.
- The SPEC's growth in bytes.
- Whether writers find the functions. The counts of §1 show hand-written joins and query helpers; they do not show
  that a writer who has `join_under` uses it in place of `join_path` for a request's name. The reference and the
  probe say it; task 045 would measure it.
- Whether the header rule of §5 is too strict for real services (a host that redirects between two of its own
  names and expects the token on both). No service was contacted.
- The program counts come from regular expressions, read by sample (two `query_value` bodies), not checked by the
  compiler.
- That no recorded program depends on an unfollowed redirect was read from program text; the tasks' servers send
  none, so the tests could not show it either way.

## Sources read and not opened

Read: this repository ([shapes](../shapes.md) rules, rows S23 and S28 and §5; [goals](../goals.md) general-purpose
coverage; [direction](../direction.md) §6.1, §6.4, §8 and §9; [net](../net.md); [capabilities](../capabilities.md)
§4.3, §4.5 and §7; [sources](../sources.md) §4; [checked-int](checked-int.md) and [http-bytes](http-bytes.md) for
the form of a note; `lib/runtime.zt`'s URL splitting, one-shot client and checked entry points; `lib/std/fs.zt`,
`net.zt`, `unicode.zt`, `calendar.zt` and the name check of `archive.zt`; `compiler/program.zt`'s list of std
bodies, the prelude list in `compiler/check.zt`, `tools/embed.zt`) and `bench/results/*.jsonl`. The counts of §1
were made by Python one-off scripts run from the shell and not kept. The probe of §5 (a scratch std directory with
one extra module, through `ZONTAN_STD_DIR`) and the toy split of §7 were built with the compiler of 3948b3a3 on
macOS arm64 and are not kept.

Go 1.26.5 was used as a black box only: two programs written for this note called `path`, `path/filepath` and
`net/url` on the cases shown in §2 and on RFC 3986 §5.4's references, and timed the rows of §7 with
`testing.Benchmark`. They are kept outside the repository.

RFC 3986 (the generic syntax, §5.2's resolution, §5.4's examples) and RFC 9110 (the redirect statuses, `Location`
as a reference to resolve) are named from general knowledge; no page of either was opened in this session. The
stage sessions read RFC 3986 §3, §5.2 to §5.4 and Appendix B, and RFC 9110 §10.2.2 and §15.4, before they write
code, and record it in their commits. What Python's and Rust's path joins do with an absolute second argument,
what POSIX `dirname` and Node's `extname` answer, that Go's file server clamps a request name, and that other HTTP
clients drop credentials when a redirect changes host, are general knowledge as well; none was run or looked up,
and no number is taken from them. The WHATWG URL standard was not opened; §8 names what it does differently from
general knowledge.

Not opened: the source of Go's standard library, of any other language's path or URL library, of curl or of any
HTTP client, and no copy of one on disk.
