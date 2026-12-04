# std.time calendar

Status: implemented on branch `time-format` (2026-11-28), gap row 2 of [goals](goals.md). Shapes S13 and S26 move to std
([shapes](shapes.md)); S31 (time zones) stays a gap.

Why: std.time had only `now_nanos`, `monotonic_nanos` and `sleep_millis`. A program that logs, parses or buckets
timestamps carried its own civil-calendar arithmetic and RFC 3339 text code.

## Decisions at a glance

| Question | Decision |
|---|---|
| Shape | `lib/std/calendar.zt`, an internal std body with real code, pure, every target (no `Bytes`); its public names are imported from `std.time` |
| Time values | `Int` nanoseconds since 1970-01-01 UTC; no `Time` or `Duration` type |
| API | `utc`, `to_nanos`, `weekday`, `format_rfc3339`, `parse_rfc3339`, `DateTime`, `Weekday` |
| Zones | none: output is UTC, an offset exists only inside parsed text; no local time, no zone database (S31 stays a gap) |
| Range | that of Int nanoseconds, 1677-09-21T00:12:43.145224192Z to 2262-04-11T23:47:16.854775807Z |
| Agents' guesses | `import std.datetime`, `std.date`, `std.chrono`, `std.clock`, `std.timestamp`, `std.rfc3339` and `std.calendar` get E0204 naming std.time |

## 1. API

```
import std.time (utc, to_nanos, weekday, format_rfc3339, parse_rfc3339, DateTime, Weekday)

pub fn utc(nanos: Int) -> DateTime
pub fn to_nanos(time: DateTime) -> Int
pub fn weekday(time: DateTime) -> Weekday
pub fn format_rfc3339(nanos: Int) -> Str
pub fn parse_rfc3339(text: Str) -> Result[Int, Str]
```

`DateTime` is `{ year, month, day, hour, minute, second, nanosecond }`, all `Int`. `to_nanos` carries out-of-range
fields over (month 13 is January of the next year, day 0 the last day of the previous month, hour -1 the previous day),
so truncating to an hour or a day, or adding days, is a rebuild of the fields. It aborts when the result is outside Int
nanoseconds. `utc` and `to_nanos` round trip over the whole Int range (a `test` block walks it in 2.3 million steps).

## 2. Text rules

`format_rfc3339` writes `2023-11-14T22:13:20.1234Z`: always UTC with `Z`, the fraction without trailing zeros and
absent when 0. This is Go's `RFC3339Nano`, so output compares equal to Go's.

`parse_rfc3339` accepts `T`, `t` or a space between date and time, `Z` or `z`, one or more fraction digits (digits past
the ninth are dropped) and a numeric offset, which it converts to UTC. Errors read
`invalid RFC 3339 time "<text>": <reason>`, for example `day 30 is not in 1..29 for 2024-02`.

Differences from Go, found by the oracle and kept on purpose:

| Input | Zontan | Go |
|---|---|---|
| offset `+24:00`, `+07:60` | rejected: RFC 3339 allows hour 00-23, minute 00-59 | accepted |
| second `60` | read as the next second (a leap second) | rejected |

Both are printed by the oracle as known differences, not counted as mismatches.

## 3. Loader

std.time stays an intrinsic module: `now_nanos` and the others are dispatched by name in `codegen`, `wasm_codegen`,
`wasm_rt`, `web_gate`, `zontan.zt` and the runtime/tls imports, and a program that imports only `now_nanos` must not
load a body. `calendar.zt` is therefore a separate internal body, `std.calendar`. `compiler/check.zt`
(`imports_calendar`, `with_calendar`) merges its exports into std.time's when an import names a non-intrinsic item;
`compiler/program.zt` lists it among internal std bodies and maps it to `std.time` for "unknown name: import it" hints.
`lib/std` is embedded by `tools/embed.zt` into `compiler/stdlib.zt`; `ZONTAN_STD_DIR=$PWD/lib/std` tries an edit
without re-embedding.

## 4. Speed

New builtin `put_str_word(dst: Str, at: Int, word: Int) -> Unit` in `std.native`: stores 8 bytes little-endian at
`data + at`, unchecked (audit row in [native-audit](notes/native-audit.md)). Format writes whole words left to right
(an inline Str write of 8 bytes clobbers what lies to its right, so right-to-left does not work). Parse reads the digits
with `str_word` (big-endian, zero bytes past the end, on all backends) and decodes them SWAR-style.

Bench `bench/perf/time_format`, Linux arm64 Docker, `ZONTAN_CPUS=1`:

| Call | Zontan | Go | Ratio |
|---|---|---|---|
| format | 30 ns | 37 ns | 0.81x |
| parse | 22 ns | 29 ns | 0.76x |
| utc | 12 ns | 27 ns | 0.44x |

The bar (<= 1.0x Go) is met.

## 5. Oracle

`tests/time_oracle/run.sh` (Go, development only) compares 640,536 generated lines with Go's `time` package: 0
mismatches. A leap-year mutant of calendar.zt was caught. The first run found one bug: `seconds * 1e9` overflowed at
the first Int second (`nanos_from`).

## Sources read and not opened

Read: RFC 3339 for the text form and the civil-calendar arithmetic of the proleptic Gregorian calendar. Go's `time` package is used as a black-box oracle (`tests/time_oracle`) and for the name `RFC3339Nano`; no record that its source was read, and none is ported.
