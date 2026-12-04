# KV server

Write a program `kv` that keeps string values under string keys in memory and serves them over HTTP/1.1.

## Command line

```
kv <port>
```

- Listen on `127.0.0.1:<port>` and serve until the process is killed. State lives in memory only and starts empty.
- `<port>` must be an integer from 1 to 65535. A missing, extra or invalid argument: print a line starting with
  `usage:` to stderr and exit with code 2.
- If the port cannot be bound (for example it is already in use): print a line starting with `error:` to stderr and
  exit with code 1.

## Requests

A key is 1 to 64 characters, each one of `a-z`, `0-9`, `_` or `-`. The key is the rest of the path after `/kv/`.

| Request | Response |
|---|---|
| `GET /health` | `200`, body `ok` |
| `PUT /kv/<key>`, body is the value | `201` if the key is new, `200` if it replaced a value; body `created` / `replaced` (not checked) |
| `GET /kv/<key>` | `200` with the value as the body, or `404` |
| `DELETE /kv/<key>` | `204` with no body, or `404` |
| `GET /kv` or `GET /kv?prefix=<p>` | `200`, a JSON body, see below |
| anything else | see the rules below |

Rules, applied in this order:

1. A path other than `/health`, `/kv` or one starting with `/kv/` is `404`.
2. On `/kv`, any method other than `GET` is `405`. On `/kv/<key>`, any method other than `GET`, `PUT` or `DELETE` is `405`.
3. On `/kv/<key>`, a key that is not valid (empty, longer than 64 characters, other characters, or containing `/`)
   is `400`, whatever the method.
4. `PUT` with an empty body is `400` and stores nothing.

The value is the request body exactly as sent (UTF-8 text, any length up to a few KB, may contain newlines or
non-ASCII characters) and `GET` returns it unchanged.

### Listing

`GET /kv` answers with a JSON object:

```json
{"count": 3, "keys": ["alpha", "beta", "gamma"]}
```

`keys` lists the stored keys that start with the `prefix` query parameter (all keys when it is absent or empty), sorted
in ascending byte order. `count` is the length of `keys`. Whitespace and key order in the JSON do not matter.

## Connections

Every response carries a `Content-Length` header. Closing the connection after each response is allowed (and
expected for clients that send `Connection: close`, which the tests do, opening a new connection per request), but a
client that keeps its connection open must never be left hanging without an answer to its first request. Requests
are small; there is no need to handle several connections concurrently, but one slow or idle connection must not stop
the server from answering later ones for more than a few seconds.

## Example

```
$ kv 8080 &
$ curl -i -X PUT --data 'hello' localhost:8080/kv/greeting      -> 201
$ curl -i -X PUT --data 'hello again' localhost:8080/kv/greeting -> 200
$ curl localhost:8080/kv/greeting                                -> hello again
$ curl -X PUT --data 'x' localhost:8080/kv/Bad_Key               -> 400
$ curl 'localhost:8080/kv?prefix=gre'                            -> {"count":1,"keys":["greeting"]}
$ curl -i -X DELETE localhost:8080/kv/greeting                   -> 204
$ curl -i localhost:8080/kv/greeting                             -> 404
```
