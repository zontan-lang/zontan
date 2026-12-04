# Program: large input from standard input

`sensors < readings` reads lines `<sensor> <value>` (one space, `value` an integer) from standard input and prints,
per sensor in name order, `name count min p50 p95 max`.

- `for line in read_lines()` streams standard input in constant memory, whatever its size.
- Each line is parsed with a list pattern on `split`, a guard and `?` on `Option`; blank lines are skipped and
  malformed lines are counted and reported on stderr instead of stopping the run.
- `Map[Str, List[Int]]` grows in place with `m = m.insert(k, m.get(k).unwrap_or([]).push(x))` (linear, §11).
- Percentiles use the nearest-rank method on a sorted list, in integer arithmetic.
- No input at all is an error: `main` returns `Err`, which prints `error: ...` and exits with code 1.

```
module main

import std.io (print, eprint, read_lines)
import std.env (args, exit)

struct Reading {
    sensor: Str,
    value: Int,
}

struct Stats {
    count: Int,
    min: Int,
    p50: Int,
    p95: Int,
    max: Int,
}

fn parse_reading(line: Str) -> Option[Reading] {
    match line.split(" ") {
        [sensor, value] if sensor != "" => Some(Reading { sensor: sensor, value: to_int(value)? }),
        _ => None,
    }
}

fn nearest_rank(sorted: List[Int], percent: Int) -> Int
    requires sorted.len() > 0
{
    let rank = (percent * sorted.len() + 99) / 100
    sorted[max(rank, 1) - 1]
}

fn stats(values: List[Int]) -> Stats
    requires values.len() > 0
{
    let sorted = values.sort()
    Stats {
        count: sorted.len(),
        min: sorted[0],
        p50: nearest_rank(sorted, 50),
        p95: nearest_rank(sorted, 95),
        max: sorted[sorted.len() - 1],
    }
}

fn main() -> Result[Unit, Str] uses io, env {
    if args().len() != 0 {
        eprint("usage: sensors < readings")
        let _: Unit = exit(2)
    }
    let mut by_sensor: Map[Str, List[Int]] = empty_map()
    let mut malformed = 0
    for line in read_lines() {
        if line == "" {
            continue
        }
        match parse_reading(line) {
            Some(r) => by_sensor = by_sensor.insert(r.sensor, by_sensor.get(r.sensor).unwrap_or([]).push(r.value)),
            None => malformed += 1,
        }
    }
    if by_sensor.len() == 0 {
        return Err("no readings on standard input")
    }
    for entry in by_sensor {
        let s = stats(entry.value)
        print("${entry.key} ${s.count} ${s.min} ${s.p50} ${s.p95} ${s.max}")
    }
    if malformed > 0 {
        eprint("skipped ${malformed} malformed line(s)")
    }
    Ok(())
}

test "parses readings" {
    assert parse_reading("t1 -4") == Some(Reading { sensor: "t1", value: -4 })
    assert parse_reading("t1  4") == None
    assert parse_reading(" 4") == None
    assert parse_reading("t1 4.5") == None
    assert parse_reading("t1") == None
}

test "nearest-rank percentiles" {
    assert stats([5, 1, 3]) == Stats { count: 3, min: 1, p50: 3, p95: 5, max: 5 }
    assert nearest_rank(range(1, 101), 95) == 95
    assert nearest_rank([7], 50) == 7
}
