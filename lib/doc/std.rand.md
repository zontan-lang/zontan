# std.rand

```
import std.rand (random_int, random_float, seed_random)
```

| Item | Meaning |
|---|---|
| `random_int(low: Int, high: Int) -> Int uses rand` | Uniform in `low..high` (end-exclusive); aborts unless `low < high` |
| `random_float() -> Float uses rand` | Uniform in `[0, 1)` |
| `seed_random(seed: Int) -> Unit uses rand` | Fixes the sequence from here on |

Random numbers come from one generator per program, seeded from the OS on first use. After `seed_random(n)` the
sequence is fixed: the same seed gives the same numbers on every target. It is not suitable for secrets: use
`random_bytes` from std.crypto. Pick an item with `xs[random_int(0, xs.len())]`.
