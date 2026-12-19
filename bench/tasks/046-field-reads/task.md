# `zontan run` never finishes on a small program

This program is saved as `point_double.zt`. `zontan run point_double.zt` keeps one core at 100% and
prints nothing, until it is killed. The program is valid (`zontan check` reports no problems) and should print the
lines in its last block.

```
module point_double

import std.io (print)

struct Fe {
    lo: Int,
    hi: Int,
}

struct Point {
    x: Fe,
    y: Fe,
    z: Fe,
}

struct Scratch {
    t0: Fe,
    t1: Fe,
}

struct Trail {
    seen: List[Int],
    last: List[Int],
}

fn mul(out: mut Fe, a: Fe, b: Fe) -> Unit {
    out.lo = (a.lo * b.lo + a.hi) % 1009
    out.hi = (a.hi * b.hi + a.lo) % 1013
}

fn dbl(p: mut Point, s: mut Scratch) -> Unit {
    mul(mut s.t0, p.z, p.y)
    mul(mut s.t1, p.x, s.t0)
    mul(mut p.z, s.t1, p.x)
    mul(mut p.x, p.y, s.t0)
    mul(mut p.y, s.t1, s.t1)
}

fn append(out: mut List[Int], a: List[Int], b: List[Int]) -> Unit {
    out = out + a + b
}

fn record(t: mut Trail, more: mut Trail) -> Unit {
    append(mut t.seen, more.last, t.last)
    append(mut more.last, t.seen, more.seen)
    append(mut t.last, more.last, more.seen)
}

fn main() -> Result[Unit, Str] uses io {
    let mut p = Point { x: Fe { lo: 1, hi: 2 }, y: Fe { lo: 3, hi: 4 }, z: Fe { lo: 5, hi: 6 } }
    let mut s = Scratch { t0: Fe { lo: 0, hi: 0 }, t1: Fe { lo: 0, hi: 0 } }
    for round in range(0, 4) {
        dbl(mut p, mut s)
        print("${round}: ${p.x.lo} ${p.x.hi} ${p.y.lo} ${p.y.hi} ${p.z.lo} ${p.z.hi} ${s.t0.lo} ${s.t1.hi}")
    }
    let mut t = Trail { seen: [1], last: [2] }
    let mut more = Trail { seen: [3], last: [4] }
    record(mut t, mut more)
    print("${t.seen} ${t.last} ${more.seen} ${more.last}")
    Ok(())
}
```

The compiler is what hangs, not the program it builds. Make it build and run this program, and every other program as
before.
