# std.time

```
import std.time (now_nanos, monotonic_nanos, sleep_millis)
import std.time (utc, to_nanos, weekday, format_rfc3339, parse_rfc3339, DateTime, Weekday)
```

| Item | Meaning |
|---|---|
| `now_nanos() -> Int uses time` | Nanoseconds since 1970-01-01 00:00 UTC |
| `monotonic_nanos() -> Int uses time` | Nanoseconds from an unspecified start; never decreases |
| `sleep_millis(ms: Int) -> Unit uses time` | Pauses the program for at least `ms` milliseconds; `ms <= 0` returns at once |
| `utc(nanos: Int) -> DateTime` | The UTC calendar fields of a timestamp; negative timestamps are before 1970 |
| `to_nanos(time: DateTime) -> Int` | The timestamp of the fields; fields out of range carry over (month 13 is January of the next year, day 0 the last day of the previous month, hour -1 the previous day); aborts outside Int nanoseconds |
| `weekday(time: DateTime) -> Weekday` | `Monday` .. `Sunday`; `utc(nanos).weekday()` works too |
| `format_rfc3339(nanos: Int) -> Str` | `2023-11-14T22:13:20.1234Z`: always UTC with `Z`, fraction without trailing zeros, no fraction when it is 0 (Go's `RFC3339Nano`) |
| `parse_rfc3339(text: Str) -> Result[Int, Str]` | The timestamp of an RFC 3339 text; an offset such as `+07:00` is turned into UTC |
| `DateTime` | `{ year, month, day, hour, minute, second, nanosecond: Int }`, month 1-12, day 1-31 |
| `Weekday` | `enum Weekday { Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday }`; `to_str` gives the name |

Durations are `Int` nanoseconds: `(end - start) / 1_000_000` milliseconds. Measure them with `monotonic_nanos`;
stamp log lines with `format_rfc3339(now_nanos())`. Pause with `sleep_millis(1000)` for one second (there is no
`sleep` in seconds).

The range is that of Int nanoseconds, 1677-09-21T00:12:43.145224192Z to 2262-04-11T23:47:16.854775807Z.
`parse_rfc3339` accepts `T`, `t` or a space between date and time, `Z` or `z`, 1 or more fraction digits (digits past
the ninth are dropped) and second `60` (a leap second, read as the next second; Go rejects it). Errors read
`invalid RFC 3339 time "<text>": <reason>`, for example `day 30 is not in 1..29 for 2024-02`.

Truncate to the hour or day by rebuilding the fields:

```
module hour_buckets

import std.time (utc, to_nanos, DateTime)

fn hour_start(nanos: Int) -> Int {
    let time = utc(nanos)
    to_nanos(DateTime { year: time.year, month: time.month, day: time.day, hour: time.hour, minute: 0, second: 0, nanosecond: 0 })
}

fn next_day(nanos: Int) -> Int {
    let time = utc(nanos)
    to_nanos(DateTime { year: time.year, month: time.month, day: time.day + 1, hour: 0, minute: 0, second: 0, nanosecond: 0 })
}

test "an hour starts on the hour and a day ends at midnight" {
    assert hour_start(1_700_000_000_123_400_000) == 1_699_999_200_000_000_000
    assert next_day(1_700_000_000_000_000_000) == 1_700_006_400_000_000_000
}
```

Poll an endpoint, time each request and log with timestamps:

```
module poll

import std.io (print)
import std.net (http_get, NetError)
import std.time (now_nanos, monotonic_nanos, sleep_millis, format_rfc3339)

fn check(url: Str) -> Str uses net, time {
    let start = monotonic_nanos()
    let outcome = match http_get(url) {
        Ok(response) if response.status == 200 => "ok",
        Ok(response) => "ALERT status ${response.status}",
        Err(problem) => "ALERT ${problem}",
    }
    "${format_rfc3339(now_nanos())} ${url} ${(monotonic_nanos() - start) / 1_000_000} ms ${outcome}"
}

fn main() -> Result[Unit, Str] uses io, net, time {
    for _ in range(0, 3) {
        for url in ["http://127.0.0.1:8080/health", "https://example.com/"] {
            print(check(url))
        }
        sleep_millis(60_000)
    }
    Ok(())
}
```

There is no local time zone support: times are UTC, and an offset is only read from parsed text.
