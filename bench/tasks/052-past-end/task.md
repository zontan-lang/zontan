# Segmentation fault when a text is split by a longer separator

This program is saved as `find_past_end.zt`. On an Apple-silicon Mac, `zontan run find_past_end.zt` prints nothing and
the process dies with a segmentation fault (exit status 139). A colleague on Linux arm64 sees the same crash, and says it
depends on what memory happens to follow the text.

```
module find_past_end

import std.io (print)

fn heap_text(n: Int) -> Str {
    let mut text = ""
    for i in range(0, n) {
        text = text + "x"
    }
    text
}

fn main() -> Result[Unit, Str] uses io {
    let wide = "ô"
    for n in [0, 1, 7, 8, 9, 31] {
        let text = heap_text(n)
        let longer = wide + heap_text(n + 1)
        let parts = text.split(longer)
        let first = text.split("ôô")[0]
        print("${n} ${parts.len()} ${parts[0].len()} ${first.len()} ${text.contains(longer)} ${text.replace(longer, "-").len()}")
    }
    print(to_str("".split("ab").len()))
    print("a".split("abc")[0])
    print(to_str("".contains("ab")))
    Ok(())
}
```

The crash comes from the code the compiler emits for native programs on arm64, and only for a text shorter than the
separator it is searched for. Find the function in the compiler that is wrong.
