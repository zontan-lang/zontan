# A function may end in `while true`

A function whose last statement is `while true { ... }` that leaves only through `return` is rejected today:

```
fn first_big(xs: List[Int]) -> Int {
    let mut i = 0
    while true {
        if xs[i] > 10 {
            return xs[i]
        }
        i += 1
    }
}
```

`zontan check` reports E0220 (`expected Int, but this block has no value`) at the closing brace, although control can
never reach it. Make the checker and the code generation accept it:

- A block that ends in a `while true { ... }` loop (the condition may also be written in parentheses, `while (true)`) with no `break` of its own has no value and fits any type, as a
  block that ends in `return`, `break` or `continue` does. A `break` inside a nested loop does not count as the outer
  loop's own `break`.
- If the loop does have a `break` of its own, the block keeps its old rule: the error stays, with the same message and
  no fix.
- Programs that use this must build and run correctly: the code after such a loop
  is never reached, and the loop exit is reached only through `break`.
