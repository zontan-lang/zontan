# Stack overflow in `==` is reported at 1:1

A program compares two very deeply nested values with `==`:

```
module depth_equal

import std.io (print)

enum Chain {
    End,
    Link(Chain),
}

fn chain(links: Int) -> Chain {
    let mut made = End
    for _ in range(0, links) {
        made = Link(made)
    }
    made
}

fn main() -> Result[Unit, Str] uses io {
    print("${chain(5000) == chain(5000)}")
    print("${chain(20000) == chain(20000)}")
    Ok(())
}
```

Built and run, it prints `true` and then aborts with `stack overflow: more than 10000 nested calls` and a trace of
`called from` lines. The abort is right, but the last line of the trace says `depth_equal.zt:1:1`, which is not where
the comparison is. It should say `depth_equal.zt:20:14`, the `==` of the second `print` in `main` (the trace of a deep
`to_str` already ends at the user's call).

Make the trace end at the user's `==` (and `!=`). The frames inside the generated comparison code and the first line of
the abort keep saying `1:1`.
