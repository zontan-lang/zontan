# logstats

Write a command-line program `logstats` that reads an access log from standard input and prints per-path latency
statistics.

```
logstats [--since TIMESTAMP] < log
```

## Input

One request per line, five fields separated by single spaces:

```
<timestamp> <method> <path> <status> <millis>
```

- `timestamp`, `method` and `path` are non-empty text without spaces. Timestamps are compared as plain strings
  (byte order), for example `2024-03-05T12:00:00Z`.
- `status` is a decimal integer from 100 to 599. `millis` is a non-negative decimal integer. Both are digits only
  (no sign, no spaces).
- Empty lines (zero characters) are ignored and counted nowhere.
- A line is malformed when it does not have exactly five fields, or its `status` or `millis` is not valid as above.
  Malformed lines are always counted as malformed, whatever `--since` says, and never abort the program.

## Path normalization

The key of a request is its normalized path:

1. Drop everything from the first `?` onward.
2. Split on `/`; every segment that is non-empty and made only of the digits `0-9` becomes `:id`; join with `/`.

`/users/42/orders/7?sort=asc` becomes `/users/:id/orders/:id`. `/v2/items` stays as is (`v2` is not all digits).
The method is ignored: `GET /a` and `POST /a` fall in the same group.

## `--since`

With `--since T`, a well-formed line is counted only if its timestamp is `>= T`. Well-formed lines older than `T`
are dropped silently (not counted anywhere). Without the option every well-formed line is counted.

## Output

For each normalized path with at least one counted line, one line, sorted by `count` descending, then by path
ascending (byte order):

```
<path> count=<n> errors=<e> p50=<ms> p95=<ms> max=<ms>
```

- `count`: number of counted lines for the path.
- `errors`: how many of them have `status >= 500`.
- `p50`, `p95`: nearest-rank percentiles of the sorted `millis` values: the value at 1-based position
  `ceil(p / 100 * n)` where `n` is `count` (integer arithmetic: `(p * n + 99) / 100`).
- `max`: the largest `millis`.

After the path lines, always one final line:

```
total=<counted lines> malformed=<malformed lines>
```

All numbers are plain decimal integers. Every line, including the last, ends with a newline. Nothing else is
printed to stdout.

### Example

Input:

```
2024-03-05T10:00:00Z GET /users/1?x=1 200 12
2024-03-05T10:00:01Z GET /users/2 200 30
2024-03-05T10:00:02Z POST /users/3 500 7

2024-03-05T10:00:03Z GET /health 200 1
broken line
2024-03-05T10:00:04Z GET /users/4 200 20
2024-03-05T10:00:05Z GET /users/5 503 20 extra
```

`logstats` prints:

```
/users/:id count=4 errors=1 p50=12 p95=30 max=30
/health count=1 errors=0 p50=1 p95=1 max=1
total=5 malformed=2
```

With `--since 2024-03-05T10:00:02Z` it prints:

```
/users/:id count=2 errors=1 p50=7 p95=20 max=20
/health count=1 errors=0 p50=1 p95=1 max=1
total=3 malformed=2
```

Empty input prints `total=0 malformed=0`.

## Conventions

- Exit code `0`: success.
- Exit code `1`: runtime or data error; print a line starting with `error:` on stderr. (Malformed log lines are not
  such an error.)
- Exit code `2`: usage error; print a line starting with `usage:` on stderr and nothing on stdout. Usage errors:
  an unknown option, `--since` without a value, `--since` given twice, any positional argument.
- Input can be large (millions of lines); read it as a stream and keep memory proportional to the data you need.
