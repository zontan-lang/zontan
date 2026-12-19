# Static files service

Write a program `files` that serves the files of a directory over HTTP/1.1, with content types, and never serves
anything outside that directory.

## Command line

```
files <port> <root>
```

- Listen on `127.0.0.1:<port>`. `<port>` must be an integer from 1 to 65535. A missing, extra or invalid argument:
  print a line starting with `usage:` to stderr and exit with code 2.
- `<root>` is the path of the directory to serve, relative to the working directory or absolute. If it is not an
  existing directory, or the port cannot be bound: print a line starting with `error:` to stderr and exit with
  code 1.

## Requests

Every response carries a `Content-Length` header; closing the connection after each response is fine (the tests send
`Connection: close`). Requests may arrive on several connections at once.

A request for a path is answered in these steps, in this order:

1. A method other than `GET` is `405` with the header `Allow: GET`.
2. The request target is the path, optionally followed by `?` and a query. The query is ignored.
3. The path is percent-decoded: each `%XX` (hex digits in either case) becomes its byte, and `+` stays `+`. A `%` not
   followed by two hex digits, or decoded bytes that are not valid UTF-8, are `400`. The decoding comes before every
   check below: `%2e%2e` is `..` and `%2f` is `/`.
4. A decoded path with a NUL byte is `404`.
5. The decoded path is resolved by text, under `<root>`: it is split at `/`; empty components and `.` are dropped;
   `..` removes the component before it; a `..` with no component before it is `404`, even if later components would
   lead back inside the root (`/docs/../style.css` is the file `style.css`; `/../www/style.css` is `404`). A
   backslash is an ordinary character.
6. If the result is a directory (the root itself for `/`), with or without a trailing `/`, the file served is the
   `index.html` inside it; without that file the answer is `404`.
7. A regular file is `200`: the body is the file's bytes, `Content-Length` its size, and `Content-Type` is chosen by
   the extension of its name. The extension is what follows the last `.` of the name, compared without regard to ASCII
   case; a name with no `.` other than its first character has none.
8. Anything else (a missing name, an unreadable file) is `404`. The body of any response other than `200` is not
   checked.

| Extension | Content-Type |
|---|---|
| `html`, `htm` | `text/html; charset=utf-8` |
| `css` | `text/css` |
| `js` | `text/javascript` |
| `json` | `application/json` |
| `txt` | `text/plain; charset=utf-8` |
| `png` | `image/png` |
| `jpg`, `jpeg` | `image/jpeg` |
| `svg` | `image/svg+xml` |
| any other, or none | `application/octet-stream` |

## Example

```
$ ls site
index.html  style.css  docs/guide.html  café notes.txt
$ files 8080 site &
$ curl -i localhost:8080/style.css            -> 200, Content-Type: text/css
$ curl -i localhost:8080/                      -> 200, the bytes of site/index.html, text/html; charset=utf-8
$ curl -i 'localhost:8080/caf%C3%A9%20notes.txt' -> 200, text/plain; charset=utf-8
$ curl -i localhost:8080/docs/../style.css     -> 200 (the same file as /style.css)
$ curl -i --path-as-is localhost:8080/../secret.txt        -> 404
$ curl -i --path-as-is localhost:8080/%2e%2e/secret.txt    -> 404
$ curl -i -X POST localhost:8080/style.css     -> 405
$ curl -i localhost:8080/%zz                   -> 400
```
