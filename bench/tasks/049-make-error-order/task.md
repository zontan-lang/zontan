# `make_error`: the message comes before the span

Every diagnostic of the compiler is built with `make_error` from the `diag` module:

```
pub fn make_error(code: Str, at: Span, message: Str) -> Diagnostic
```

Change the signature so that the message comes before the span:

```
pub fn make_error(code: Str, message: Str, at: Span) -> Diagnostic
```

Nothing else changes: the same diagnostics, with the same codes, messages and spans, come out of every pass. Update
every caller in `compiler/` so the compiler builds and checks clean. There is no compatibility shim: the old order must
not compile.
