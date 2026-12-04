# Program: HTTP client

`stations <base_url>` asks a weather service for its stations, then for each station's reading, and prints the
stations from warmest to coldest with the average.

- `http_get` returns `Ok` for every status: the program decides what 200, 404, 503 and the rest mean.
- A `503` is retried a fixed number of times (`std.time` has no sleep, so retries follow at once).
- JSON bodies are decoded with `std.json` (`field`, `as_list`, `as_str`, `as_float`) inside a function returning
  `Result`, so every malformed reply becomes one error message.
- Exit codes: a wrong command line prints `usage:` and exits with 2; a network failure, a bad reply or an unexpected
  status makes `main` return `Err` (exit 1); stations that are gone (`404`) are skipped and counted.

```
module main

import std.io (print, eprint)
import std.env (args, exit)
import std.net (http_get, HttpResponse, NetError)
import std.json (Json, parse_json, field, as_list, as_str, as_float)

const MAX_ATTEMPTS: Int = 3

struct Reading {
    id: Str,
    celsius: Float,
}

fn get_once(url: Str) -> Result[HttpResponse, Str] uses net {
    http_get(url).map_err(fn(e) { "GET ${url}: ${to_str(e)}" })
}

fn get_with_retry(url: Str) -> Result[HttpResponse, Str] uses net {
    for attempt in range(1, MAX_ATTEMPTS) {
        let response = get_once(url)?
        if response.status != 503 {
            return Ok(response)
        }
    }
    get_once(url)
}

fn json_body(url: Str, response: HttpResponse) -> Result[Json, Str] {
    if response.status != 200 {
        return Err("GET ${url}: status ${response.status}")
    }
    parse_json(response.body).map_err(fn(e) { "GET ${url}: ${e}" })
}

fn station_ids(doc: Json) -> Result[List[Str], Str] {
    let items = doc.field("stations").and_then(as_list).ok_or("`stations` must be an array")?
    let mut ids: List[Str] = []
    for item in items {
        ids = ids.push(item.as_str().ok_or("station ids must be strings")?)
    }
    Ok(ids)
}

fn reading(id: Str, doc: Json) -> Result[Reading, Str] {
    let celsius = doc.field("celsius").and_then(as_float).ok_or("station ${id}: `celsius` must be a number")?
    Ok(Reading { id: id, celsius: celsius })
}

fn report(readings: List[Reading]) -> List[Str] {
    let sorted = readings.sort_by(fn(a, b) { a.celsius > b.celsius || (a.celsius == b.celsius && a.id < b.id) })
    let lines = sorted.map(fn(r) { "${r.id} ${r.celsius}" })
    if readings.len() == 0 {
        return lines
    }
    let average = readings.map(fn(r) { r.celsius }).sum() / to_float(readings.len())
    lines.push("average ${round(average * 10.0) / 10.0}")
}

fn usage() -> Str uses io, env {
    eprint("usage: stations <base_url>")
    exit(2)
}

fn main() -> Result[Unit, Str] uses io, env, net {
    let base = match args() {
        [url] if url.starts_with("http://") => url,
        _ => usage(),
    }
    let manifest_url = "${base}/stations"
    let ids = station_ids(json_body(manifest_url, get_with_retry(manifest_url)?)?)?
    let mut readings: List[Reading] = []
    let mut missing = 0
    for id in ids {
        let url = "${base}/stations/${id}"
        let response = get_with_retry(url)?
        if response.status == 404 {
            missing += 1
            continue
        }
        readings = readings.push(reading(id, json_body(url, response)?)?)
    }
    for line in report(readings) {
        print(line)
    }
    if missing > 0 {
        eprint("${missing} station(s) not found")
    }
    Ok(())
}

test "decodes replies" {
    match parse_json("{\"stations\": [\"oslo\", \"rome\"]}") {
        Ok(doc) => assert station_ids(doc) == Ok(["oslo", "rome"]),
        Err(_) => assert false,
    }
    match parse_json("{\"celsius\": 21}") {
        Ok(doc) => assert reading("rome", doc) == Ok(Reading { id: "rome", celsius: 21.0 }),
        Err(_) => assert false,
    }
    match parse_json("{\"celsius\": \"warm\"}") {
        Ok(doc) => assert reading("rome", doc) == Err("station rome: `celsius` must be a number"),
        Err(_) => assert false,
    }
    let failed = HttpResponse { status: 500, headers: empty_map(), body: "" }
    assert json_body("http://x/stations", failed) == Err("GET http://x/stations: status 500")
}

test "sorts warmest first" {
    let rows = [Reading { id: "oslo", celsius: 4.5 }, Reading { id: "rome", celsius: 21.0 }]
    assert report(rows) == ["rome 21.0", "oslo 4.5", "average 12.8"]
    assert report([]) == []
}
```

## Example: https with a private CA, one connection

`inventory --ca <pem> <https_base_url> <id>...` trusts the CA in `<pem>`, opens one TLS connection and asks for
each item over it, with the bearer token from `API_TOKEN`.

- `set_ca_certs` before the first handshake replaces the default roots; `connect_tls` takes the host and port of the
  base URL, and the same host is checked against the certificate.
- `write_request` and `read_response` keep the connection open between items (no `Connection: close`), so there is
  one handshake for the whole run; `http_get` would make one per call.
- `BadCertificate` gets its own wording: retrying does not help, the CA, the host name or the clock is wrong.

```
module inventory

import std.io (print, eprint)
import std.env (args, exit, getenv)
import std.fs (read_file)
import std.net (connect_tls, set_ca_certs, write_request, read_response, close, Conn, NetError)
import std.json (parse_json, field, as_str, as_int)

struct Endpoint {
    host: Str,
    port: Int,
}

fn endpoint(base: Str) -> Result[Endpoint, Str] {
    if !base.starts_with("https://") {
        return Err("the base URL must start with https://: ${base}")
    }
    let rest = base.slice(8, base.len())
    let authority = match rest.index_of("/") {
        Some(end) => rest.slice(0, end),
        None => rest,
    }
    match authority.index_of(":") {
        Some(colon) => {
            let port = to_int(authority.slice(colon + 1, authority.len())).ok_or("bad port in ${base}")?
            Ok(Endpoint { host: authority.slice(0, colon), port: port })
        }
        None => Ok(Endpoint { host: authority, port: 443 }),
    }
}

fn net_text(e: NetError) -> Str {
    match e {
        BadCertificate(text) => "certificate problem: ${text}",
        other => to_str(other),
    }
}

fn item_line(body: Str) -> Result[Str, Str] {
    let doc = parse_json(body)?
    let name = doc.field("name").and_then(as_str).ok_or("`name` must be a string")?
    let count = doc.field("count").and_then(as_int).ok_or("`count` must be an integer")?
    Ok("${name} ${count}")
}

fn get_item(conn: Conn, base: Str, id: Str, token: Str) -> Result[Str, Str] uses net {
    let url = "${base}/v1/items/${id}"
    write_request(conn, "GET", url, ["Authorization: Bearer ${token}"], "").map_err(net_text)?
    let response = read_response(conn, "GET").map_err(net_text)?
    if response.status != 200 {
        return Err("GET ${url}: status ${response.status}")
    }
    item_line(response.body).map_err(fn(e) { "GET ${url}: ${e}" })
}

fn usage() -> Unit uses io, env {
    eprint("usage: inventory --ca <pem> <https_base_url> <id>...")
    exit(2)
}

fn main() -> Result[Unit, Str] uses io, env, fs, net {
    let given = args()
    if given.len() < 4 || given.get(0) != Some("--ca") {
        usage()
    }
    let ca_path = given[1]
    let base = given[2]
    let token = getenv("API_TOKEN").ok_or("set API_TOKEN to the bearer token")?
    let target = endpoint(base)?
    let pem = read_file(ca_path).map_err(fn(e) { "${ca_path}: ${to_str(e)}" })?
    set_ca_certs(pem).map_err(net_text)?
    let conn = connect_tls(target.host, target.port).map_err(net_text)?
    for id in given.drop(3) {
        print(get_item(conn, base, id, token)?)
    }
    close(conn)
    Ok(())
}

test "splits the base URL" {
    assert endpoint("https://inventory.internal") == Ok(Endpoint { host: "inventory.internal", port: 443 })
    assert endpoint("https://localhost:8443/api") == Ok(Endpoint { host: "localhost", port: 8443 })
    assert endpoint("http://x") == Err("the base URL must start with https://: http://x")
}

test "decodes items and names certificate problems" {
    assert item_line("{\"name\": \"pen\", \"count\": 3}") == Ok("pen 3")
    assert item_line("{\"name\": 3}") == Err("`name` must be a string")
    assert net_text(BadCertificate("x:443: expired")) == "certificate problem: x:443: expired"
}
```

## Example: download a binary file and check it

`fetch_file <url> <sha256> <path>` downloads one file (an image, an archive), checks its SHA-256 and saves it.

- `http_get_bytes` is `http_get` with a `Bytes` body: any byte values, so a PNG or a `.tar.gz` is not refused as
  text. Every other `std.net` HTTP function has a `_bytes` twin too (`zontan doc std.net`).
- The digest is compared before anything is written, so a bad download leaves no file.

```
module fetch_file

import std.io (print, eprint)
import std.env (args, exit)
import std.fs (write_bytes)
import std.net (http_get_bytes, HttpResponseBytes)
import std.crypto (sha256, hex)

fn checked(url: Str, response: HttpResponseBytes, wanted: Str) -> Result[Bytes, Str] {
    if response.status != 200 {
        return Err("GET ${url}: status ${response.status}")
    }
    let found = sha256(response.body).hex()
    if found != wanted.lower() {
        return Err("GET ${url}: sha256 ${found}, expected ${wanted.lower()}")
    }
    Ok(response.body)
}

fn main() -> Result[Unit, Str] uses io, env, fs, net {
    let given = args()
    if given.len() != 3 {
        eprint("usage: fetch_file <url> <sha256> <path>")
        exit(2)
    }
    let url = given[0]
    let path = given[2]
    let response = http_get_bytes(url).map_err(fn(e) { "GET ${url}: ${to_str(e)}" })?
    let body = checked(url, response, given[1])?
    write_bytes(path, body).map_err(fn(e) { "${path}: ${to_str(e)}" })?
    print("${path}: ${body.len()} bytes")
    Ok(())
}

test "checks status and digest" {
    let good = HttpResponseBytes { status: 200, headers: empty_map(), body: b"abc" }
    let digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert checked("u", good, digest.upper()) == Ok(b"abc")
    assert checked("u", good, "00") == Err("GET u: sha256 ${digest}, expected 00")
    let gone = HttpResponseBytes { status: 404, headers: empty_map(), body: b"" }
    assert checked("u", gone, digest) == Err("GET u: status 404")
}
```
