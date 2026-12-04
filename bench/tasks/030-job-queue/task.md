# Job queue

Write a program `jobs` that accepts jobs over HTTP/1.1, runs them on a fixed number of workers and reports their
results.

## Command line

```
jobs <port> <workers>
```

- Listen on `127.0.0.1:<port>` and serve until the process is killed. State lives in memory only and starts empty.
- `<port>` is an integer from 1 to 65535 and `<workers>` an integer from 1 to 64. A missing, extra or invalid
  argument: print a line starting with `usage:` to stderr and exit with code 2.
- If the port cannot be bound (for example it is already in use): print a line starting with `error:` to stderr and
  exit with code 1.

## Jobs

A job has a duration `n`, an integer from 1 to 2000. Running it takes `n` milliseconds of one worker's time (the worker
just waits that long) and its result is `n * n`.

At most `<workers>` jobs run at the same time. Queued jobs start in the order they were accepted, as soon as a worker is
free.

## Requests

| Request | Response |
|---|---|
| `GET /health` | `200`, body `ok` |
| `POST /jobs`, body is the decimal digits of `n` | `202`, JSON body `{"id": 1}`: ids are 1, 2, 3, ... in the order jobs are accepted |
| `GET /jobs/<id>` or `GET /jobs/<id>?wait=<ms>` | `200`, JSON body, see below; `404` for an id never issued or one that is not a positive integer |
| anything else | see the rules below |

A job's JSON body is `{"id": 1, "state": "queued", "result": null}`. `state` is `queued` until a worker starts the job,
`running` while it runs and `done` after; `result` is `n * n` when `done` and `null` otherwise.

With `wait=<ms>` (an integer from 0 to 10000) the answer is held until the job is `done` or `<ms>` milliseconds have
passed, and then reports the state at that moment. Without it, the answer is immediate. A held request must not delay
any other request, and at least 100 can be held at the same time.

Rules, applied in this order:

1. A path other than `/health`, `/jobs` or one starting with `/jobs/` is `404`.
2. On `/jobs`, any method other than `POST` is `405`. On `/jobs/<id>`, any method other than `GET` is `405`.
3. `POST /jobs` with a body that is not an integer from 1 to 2000 (empty, text, a sign, a decimal point, out of range)
   is `400`; no job is created and no id is used.
4. `GET /jobs/<id>` with a `wait` value that is not an integer from 0 to 10000 is `400`.

## Connections

Every response carries a `Content-Length` header. Closing the connection after each response is allowed (the tests
send `Connection: close` and open a new connection per request), but a client that keeps its connection open must never
be left hanging without an answer to its first request.

## Example

```
$ jobs 8080 2 &
$ curl -X POST --data 300 localhost:8080/jobs               -> 202 {"id":1}
$ curl localhost:8080/jobs/1                                 -> {"id":1,"state":"running","result":null}
$ curl 'localhost:8080/jobs/1?wait=2000'                     -> {"id":1,"state":"done","result":90000}
$ curl -X POST --data 0 localhost:8080/jobs                  -> 400
$ curl localhost:8080/jobs/7                                 -> 404
```
