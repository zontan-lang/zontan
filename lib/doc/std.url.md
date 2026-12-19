# std.url

```
import std.url (parse_url, resolve_url, encode_component, decode_component, query_pairs, query_text, query_value, Url)
```

| Item | Meaning |
|---|---|
| `Url { scheme, user_info, host, port, path, query, fragment }` | The parts of an absolute URL as written, still percent-encoded, without their delimiters (`query` has no `?`, `fragment` no `#`); an absent part is `""`. `port: Int`, every other field `Str` |
| `parse_url(text: Str) -> Result[Url, Str]` | Reads an absolute URL (RFC 3986: a scheme, then `//` and an authority if present, a path, `?query`, `#fragment`). A text without a scheme is an error that names `resolve_url` |
| `resolve_url(base: Str, reference: Str) -> Result[Str, Str]` | The target of `reference` (an `href`, a `location`) on the page `base`, by RFC 3986 §5.2, text to text. `base` must have a scheme; it is read only when `reference` has none. The result is checked and written as `parse_url` reads it, so it always parses |
| `encode_component(text: Str) -> Str` | Every byte except letters, digits, `-`, `.`, `_` and `~` as upper-case `%XX`: safe in a path segment, a query name or value, and a fragment |
| `decode_component(text: Str) -> Result[Str, Str]` | Each `%XX` as its byte. An error for a `%` without two hex digits and for decoded bytes that are not UTF-8. `+` stays `+` |
| `query_pairs(query: Str) -> Result[List[MapEntry[Str, Str]], Str]` | The pieces between `&`, each split at its first `=`, `+` read as a space and both sides decoded; order and repeated names kept, empty pieces skipped, a piece without `=` has the value `""`. An error when a piece does not decode |
| `query_text(pairs: List[MapEntry[Str, Str]]) -> Str` | The reverse: `key=value` joined by `&`, both encoded by `encode_component` (a space is `%20`); `query_pairs(query_text(p)) == Ok(p)` |
| `query_value(query: Str, name: Str) -> Option[Str]` | The first value of `name`, decoded as `query_pairs` decodes; pieces that do not decode are skipped |

The functions are pure, work on every target and never abort. Errors are messages that start with the offending
text: `invalid URL "<text>": <reason>` and `invalid percent-encoding "<text>": <reason>`.

**What `parse_url` changes.** Three things, and only these:

- `scheme` and `host` are in lower case, so `url.host == "example.com"` is the right test for an allow-list.
- `port` is the number written, else 80 for `http` and `ws`, 443 for `https` and `wss`, else 0. A written port is
  digits only and at most 65535; an empty one (`http://h:/`) means the default. So `connect(url.host, url.port)`
  works, and two URLs name the same server when scheme, host and port are equal.
- a space or a non-ASCII byte in the path, query or fragment is percent-encoded, as `http_get` sends it. A `%` that
  is not followed by two hex digits stays as written; `decode_component` is where it fails.

**What `parse_url` refuses.** A control character anywhere (fragment included); a space or a backslash in the
authority; a host with a `%` or a non-ASCII byte (write the `xn--` form: there is no IDNA here); a host with other
characters than letters, digits, `-`, `.` and `_`, unless it is an IPv6 address in brackets (`[::1]`: hex digits,
`:` and `.` only, with at least one `:`; `connect` validates the rest); a port that is not digits or is above 65535; and an empty host
when a port or user info is written or the scheme has a default port (`http:///x`, `http://:80/`). `file:///x` has
an empty host and parses. `user_info` is split off at the last `@` of the authority and kept raw, so a host never
holds an `@`: `http://good.example@evil.example/` has host `evil.example`. `mailto:a@b` has scheme `mailto`, path
`a@b` and no host.

**`resolve_url`.** Strict RFC 3986 §5.2: the usual call is `resolve_url(page_url, href)?`, and the result goes to
`http_get`. It works on text because a record cannot tell `http://h/p?` from `http://h/p`. Trim the blanks around
an `href` first. Dot segments are removed where §5.2.2 removes them (`..` above the root is dropped); a reference
with an empty path keeps the base's path untouched (`resolve_url("http://a/b/../c", "?y")` is `http://a/b/../c?y`).
A relative reference whose first segment holds a `:` (`1:b`, `:b`) is an error: write `./1:b`. A result need not
have a host: `http:g` resolves to `http:g`.

**One meaning with `http_get`.** `http_get` reads its URL with its own reader in the runtime. There is no text on
which both accept and disagree on scheme, host (without case), port or the request target (the path, and `?query`
when the text has a `?`; an empty path is sent as `/`). Each accepts some texts the other refuses, and nothing is
fetched from those: `http_get` takes `http` and `https` only and refuses user info, and it accepts as text a host
that `parse_url` refuses (a `%`, a `!`, a non-ASCII byte, a backslash), which fails later at `connect`. So check a
URL with `parse_url` and fetch the same text: the host you checked is the host connected to.

**Both sides of HTTP use the same functions.** `HttpRequest.path` and `.query` arrive raw (`zontan doc
http-server`): a server calls `decode_component(request.path)` and `query_value(request.query, "id")`; a client
calls them on a `Url`. Decode first, then join: give the decoded path to `join_under` (`zontan doc std.path`),
never the raw one, or `%2e%2e` passes as a name and becomes `..` later.

**Where it differs from other languages**, on purpose:

| Case | Here | Elsewhere |
|---|---|---|
| `parse_url("example.com/x")` | an error that names `resolve_url` | Go's `url.Parse` reads it as a path |
| `HTTP://Example.COM` | host `example.com` | Go keeps the case of the host |
| a path with `%zz` | parses; `decode_component` fails | Go refuses it at parse time |
| `http://café.example/`, `http://:80/`, `http://h:70000/`, `http://a!b/` | errors | Go accepts them |
| `[fe80::1%25en0]` (a zone) | an error | Go accepts it |
| `resolve_url("http://a/b/../c", "?y")` | `http://a/b/../c?y` | Go removes the dots: `http://a/c?y` |
| `resolve_url("file://a:8080/x?q", "//")` | `file://`: the empty authority replaces the base's | Go cannot tell an empty authority from none and keeps the base's |
| `resolve_url("http://a/x#f", "")` | `http://a/x` | Go keeps the base's fragment: `http://a/x#f` |
| `resolve_url(base, "wss:a/../b")` | `wss:/b` (dots removed) | Go keeps a rootless path after a scheme as it is |
| `resolve_url("http://a/", "file:/.//x")` | `file:/.//x`, the path stays a path | Go writes the path `//x`, which reads back as a host |
| `decode_component("%ff")` | an error (not UTF-8) | Go's `PathUnescape` returns the byte |
| `query_pairs("a=1;b=2")` | one pair, `a` = `1;b=2` | Go's `ParseQuery` refuses `;` |
| `query_text` | keeps the order, writes a space as `%20` | Go's `Values.Encode` sorts by key and writes `+` |

## Example

```
module links

import std.io (print)
import std.url (parse_url, resolve_url, query_value, encode_component)

fn main() -> Result[Unit, Str] uses io {
    let page = "https://Shop.example/items/3?lang=vi"
    for href in ["../items/7?x=1", "/search?q=caf%C3%A9+au+lait", "//other.example/a b", "mailto:sales@shop.example"] {
        let target = resolve_url(page, href)?
        let url = parse_url(target)?
        let q = query_value(url.query, "q").unwrap_or("-")
        print("${target} host=${url.host} port=${url.port} q=${q}")
    }
    print("https://shop.example/search?q=${encode_component("bánh mì & phở")}")
    Ok(())
}
```

Output:

```
https://shop.example/items/7?x=1 host=shop.example port=443 q=-
https://shop.example/search?q=caf%C3%A9+au+lait host=shop.example port=443 q=café au lait
https://other.example/a%20b host=other.example port=443 q=-
mailto:sales@shop.example host= port=0 q=-
https://shop.example/search?q=b%C3%A1nh%20m%C3%AC%20%26%20ph%E1%BB%9F
```
