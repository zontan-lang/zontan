# `with_fix` takes a `Fix`

A diagnostic gets its suggested fix from `with_fix` in the `diag` module:

```
pub fn with_fix(diagnostic: Diagnostic, at: Span, replacement: Str) -> Diagnostic
```

Callers pass the span and the replacement text separately, and `with_fix` builds the `Fix` inside. Change it to take the
`Fix` value itself:

```
pub fn with_fix(diagnostic: Diagnostic, fix: Fix) -> Diagnostic
```

Nothing else changes: the same diagnostics, with the same fixes, come out of every pass. Update every caller in
`compiler/` (a caller now builds the `Fix` and may need to import it) so the compiler builds and checks clean. There is
no compatibility shim: the old three-argument form must not compile.
