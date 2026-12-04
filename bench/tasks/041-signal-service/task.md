# Tally service

Write a program `tally` that counts hits per name over HTTP/1.1, reloads its list of allowed names on SIGHUP and
saves its counts when it is stopped with SIGTERM or SIGINT.

## Command line

```
tally <port> <config> <state>
```

- Listen on `127.0.0.1:<port>`. `<port>` must be an integer from 1 to 65535. A missing, extra or invalid argument:
  print a line starting with `usage:` to stderr and exit with code 2.
- `<config>` is the path of the config file, `<state>` the path of the state file (both described below).
- At start, read the config, then the state, then listen. Any of these errors: print a line starting with `error:` to
  stderr and exit with code 1:
  - the config file cannot be read, or is not valid;
  - the state file exists but cannot be read, or is not valid (a missing state file is fine: all counts start at 0);
  - the port cannot be bound.

A name is 1 to 32 characters, each one of `a-z`, `0-9`, `_` or `-`.

### Config file

One allowed name per line. Spaces, tabs and `\r` around a line are ignored, and so are lines that are empty after
that. Any other line that is not a valid name makes the whole file invalid. A file with no names is valid (nothing is
allowed).

### State file

One line per name: the name, one space, its count, `\n`. The count is a decimal integer of at least 1, without a
sign or leading zeros. Each name appears at most once. Any other non-empty line makes the file invalid. A name in the
state does not have to be in the config.

## Requests

| Request | Response |
|---|---|
| `POST /hit/<name>` | Adds 1 to the name's count: `200`, the new count as the body (for example `3`) |
| `GET /count/<name>` | `200`, the name's count as the body (`0` for a name never hit) |
| anything else | `404` |

On `/hit/<name>` and `/count/<name>`, a name that is not valid is `400`. `POST /hit/<name>` for a valid name that is
not in the current config is `403` and changes nothing. A request body, if any, is ignored. Every response carries a
`Content-Length` header; closing the connection after each response is fine (the tests send `Connection: close`).
Requests may arrive on several connections at once; every hit must be counted exactly once.

## Signals

From the moment the port accepts connections, the program handles these signals:

- **SIGHUP**: read the config file again. If it can be read and is valid, it replaces the allowed names at once, for
  the following requests (counts are kept, also for names no longer allowed). If not, keep the old allowed names,
  print one line to stderr and go on. The service keeps answering during and after a reload. Several SIGHUPs in a
  quick burst must not stop the program; a burst may be handled as fewer reloads.
- **SIGTERM** or **SIGINT**: stop serving, write the state file (replacing it) with every name whose count is at least
  1, sorted in ascending byte order of the name, then exit with code 0. With no such name the file is empty.

The program must not die from these signals at any point after it listens, and it must not take more than a couple
of seconds to exit after SIGTERM or SIGINT.

## Example

```
$ printf 'apple\nbanana\n' > names.txt
$ tally 8080 names.txt counts.txt &
$ curl -X POST localhost:8080/hit/apple     -> 1
$ curl -X POST localhost:8080/hit/apple     -> 2
$ curl -X POST localhost:8080/hit/cherry    -> 403
$ curl localhost:8080/count/cherry          -> 0
$ printf 'apple\ncherry\n' > names.txt; kill -HUP %1
$ curl -X POST localhost:8080/hit/cherry    -> 1
$ curl -X POST localhost:8080/hit/banana    -> 403
$ kill -TERM %1                             (exits 0)
$ cat counts.txt
apple 2
cherry 1
```
