# `import std.http` is "fixed" to a page module

A program written by someone used to other languages imports an HTTP client from a module that does not exist:

```
module fetcher

import std.io (print)
import std.http (fetch)

fn main() -> Result[Unit, Str] uses io, net {
    print(fetch("http://example.com"))
    Ok(())
}
```

`zontan check fetcher.zt --json` reports E0204 (module `std.http` does not exist), and the diagnostic carries a fix that
replaces `std.http` with `std.web`. `std.web` exports a `fetch` too, but it is a command of the web-app framework (it
returns its response through a callback message), not an HTTP client for a program like this, so applying the fix (`zontan check --fix`) gives a program that means
something else. The message's hint already points at the right place. The fix should not be offered in this case; the
E0204 itself stays.
