# Zontan v0 Specification

Zontan is a small, statically typed, general-purpose language designed to be written by AI agents.
Design rules: every function can be understood from its signature alone; there is one way to write each
construct; the compiler's feedback is precise and machine-readable.

Source files use the extension `.zt`. This document is complete: if a feature is not described here, it does not exist.

## 1. Files and modules

- One file is one module. The first line is `module <name>`; the name equals the file name without `.zt`.
- Imports name every item explicitly. Wildcards and aliases do not exist.
  ```
  import std.fs (read_file, FsError)
  import billing (Invoice, total)
  ```
  `import billing (...)` loads `billing.zt` from the importing file's directory. Only the standard modules
  `std.io` and `std.fs` have dotted paths. Modules cannot import each other in a cycle.
- Importing an enum also imports its variants; a variant cannot be imported on its own.
- Only items marked `pub` can be imported. Top-level declarations may appear in any order.
- All top-level names of a module (functions, constants, structs, enums, variants and imported names) share one
  namespace and must be unique. They may not reuse a prelude name (§9) or a built-in type name.
- If an imported module has errors, the import reports one diagnostic that counts them and quotes the first.

## 2. Lexical structure

- Comments: `//` to end of line. No block comments.
- Names starting with a lowercase letter or `_` are values and functions and must be `snake_case`.
  Names starting with an uppercase letter are types, enum variants (`PascalCase`) and constants (`SCREAMING_SNAKE`).
  `_` alone is the wildcard pattern.
- Keywords: `module import pub fn let mut const struct enum if else match for in while break continue return test assert requires ensures uses true false`.
- Literals:
  - `Int`: `42`, `1_000_000` (64-bit signed).
  - `Float`: `3.14`, `0.5` (digits are required on both sides of `.`).
  - `Bool`: `true`, `false`.
  - `Str`: `"text"`. Escapes are `\n \t \r \\ \" \{ \}`. Interpolation is `"total: {price * qty}"`, and an interpolated
    expression may not contain a string literal. Strings cannot span lines.
- Semicolons do not exist. A newline ends a statement when the line's last token is a name, a literal,
  `)`, `]`, `}`, `?`, `break`, `continue` or `return`. A newline is ignored when the next line starts with `.`, so
  method chains can be split across lines. To split a long expression, break the line after a binary operator or `,`.

## 3. Types

| Type | Meaning |
|---|---|
| `Int`, `Float`, `Bool`, `Str`, `Unit` | Primitives. `Unit` has a single value `()` |
| `List[T]` | Ordered sequence. Literal: `[1, 2, 3]`, `[]` |
| `Map[K, V]` | Key/value map. `K` must be `Int` or `Str`. Iteration is ordered by key. Created with `empty_map()` |
| `Option[T]` | `Some(value)` or `None` |
| `Result[T, E]` | `Ok(value)` or `Err(error)` |
| `fn(A, B) -> R` | Function type |

- There is no `null` and no implicit conversion: use `to_float(i)`, `to_int(s)` and `to_str(x)`.
- **All values have value semantics.** Assigning or passing a value never creates an alias; changing a copy never
  affects the original. Standard library functions never mutate their arguments: they return new values.
- `==` and `!=` compare structurally and work on every type except functions. `<`, `<=`, `>` and `>=` work on
  `Int`, `Float` and `Str` only.

User-defined types:

```
struct Item {
    name: Str,
    price: Int,
    qty: Int,
}

enum Shape {
    Circle(Float),
    Rect { w: Float, h: Float },
}

struct Pair[A, B] {
    first: A,
    second: B,
}
```

Variant names must be unique within a module and are used unqualified: `Circle(1.0)`, `Rect { w: 2.0, h: 3.0 }`.

Types may be recursive, directly or through `List`, `Map` or `Option`: write a syntax tree as
`enum Expr { Num(Int), Neg(Expr), Add { left: Expr, right: Expr }, Call(List[Expr]) }`, not as indices into a list.
There are no tuples: to return several values, declare a struct.

## 4. Declarations

```
pub fn total(items: List[Item]) -> Int
    requires items.len() > 0
    ensures result >= 0
{
    items.map(fn(i) { i.price * i.qty }).sum()
}

fn first[T](xs: List[T]) -> Option[T] {
    xs.get(0)
}

const MAX_RETRIES: Int = 3
```

- Parameter types and the return type are always required, including `-> Unit`.
- The signature, each contract and the body's `{` may sit on separate lines.
- `let` bindings are immutable; `let mut` bindings can be reassigned. Local type annotations are optional:
  `let x: Int = 1`.
- **Shadowing is an error.** A name cannot be re-bound while it is still in scope: a new variable, parameter or
  pattern binding may not reuse the name of a variable in scope (including the enclosing function of a lambda) or of a
  module-level function or constant. A local may reuse the name of a prelude function (`let max = ...`).
- Constants need a type and a value that can be computed at compile time.

## 5. Expressions and statements

- A block `{ ... }` is an expression; its value is the value of its last expression, or `()` if there is none.
  A block that ends in `return`, `break` or `continue` has no value and fits any type.
- **Values cannot be silently discarded.** An expression statement, a loop body and an `if` without `else` must
  have type `Unit`: write `xs = xs.push(x)`, not `xs.push(x)`.
- `if cond { a } else { b }` is an expression. `else` is required when the value is used. `else if` chains, and
  `else` may start on the line after the `}`.
- `match` must be exhaustive:
  ```
  match shape {
      Circle(r) => PI * r * r,
      Rect { w, h } => w * h,
  }
  ```
  Patterns are `Int`, `Str` and `Bool` literals, `_`, a name binding, `Some(p)`, `None`, `Ok(p)`, `Err(p)`,
  `Variant(p, ...)`, record patterns `Variant { field, field: p }` and `Struct { field, field: p }` (list every field,
  or end with `..` to skip the rest) and list patterns `[]`, `[first, ..rest]`. Patterns nest:
  `Some(Token { kind: Word(w), .. }) => w`. A guard is written `n if n > 0 => ...`; guarded arms do not count towards
  exhaustiveness. Constants are not patterns: bind a name and compare in a guard. The `,` after an arm whose body is a
  block is optional. Match on a string directly: `match op { "+" => a + b, "-" => a - b, _ => unreachable("op") }`.
  An arm body may also be a statement such as `return`, `break`, `continue`, `assert` or an assignment:
  `None => return Err("empty"),`, `Ok(v) => total += v,`.
- Loops are statements: `for x in xs { }`, `for i in range(0, n) { }`, `while cond { }`, plus `break` and `continue`.
  `for` over a `Map` yields `Entry[K, V]` values with the fields `key` and `value`.
- Assignment: `x = e`, `x += e`, `x -= e`, `x *= e`, `x /= e`, and `p.field = e`. The root variable must be `mut`.
  Parameters, pattern bindings, loop variables, constants and functions cannot be assigned, and a lambda cannot
  assign a variable of the enclosing function.
- `return e` exits a function early.
- Calls: `f(a, b)`. **Method-call syntax is sugar:** `a.f(b)` means exactly `f(a, b)`, with `f` resolved in module
  scope (never a local variable). `a.field` (without parentheses) reads a field. In `f(a)`, a local variable named
  `f` holding a function is called first.
- Indexing: `xs[i]` on a `List` aborts when `i` is out of bounds; use `xs.get(i)` to get an `Option`.
- Lambdas: `fn(x) { x * 2 }`. Parameter types are inferred from context, or written `fn(x: Int) -> Int { x * 2 }`.
  Inside a lambda, `return` and `?` leave the lambda, not the enclosing function.
- Struct literals: `Item { name: "pen", price: 2, qty: 3 }`. Every field must be given, and there is no field shorthand.
  A struct literal cannot appear directly in the head of an `if`, `while`, `for` or `match`, or in a contract;
  wrap it in parentheses.

Operator precedence, from highest to lowest:

| Level | Operators |
|---|---|
| 1 | call `f()`, field `.x`, method `.f()`, index `[i]`, propagate `?` |
| 2 | unary `-`, `!` |
| 3 | `*` `/` `%` |
| 4 | `+` `-` (`+` also concatenates `Str`, and `List` with `List`) |
| 5 | `<` `<=` `>` `>=` |
| 6 | `==` `!=` |
| 7 | `&&` |
| 8 | `\|\|` |

Comparisons do not chain: `a < b < c` is an error. There are no bitwise operators and no operator overloading.
`&&` and `||` short-circuit, so `while i < cs.len() && cs[i].is_digit() { i += 1 }` never indexes out of bounds.
Both operands of a binary operator have the same type. `+` works on `Int`, `Float`, `Str` and `List`; `-`, `*`, `/`
and unary `-` on `Int` and `Float`; `%` on `Int` only. An interpolated expression can have any type except a function.

## 6. Errors

- Recoverable errors are values of type `Result[T, E]`. There are no exceptions.
- `e?` unwraps `Ok(v)` to `v`, or returns `Err(err)` from the enclosing function. The error type must match the
  enclosing function's error type exactly. `?` also works on `Option` inside a function that returns `Option`.
  Tests cannot use `?`.
- Convert an error type explicitly: `read_file(p).map_err(fn(e) { Io(e) })?`. Turn an `Option` into a `Result` with
  `ok_or`: `let price = prices.get(name).ok_or(UnknownItem(name))?`.
- Unrecoverable errors **abort** the program with the source location: an out-of-bounds index, integer overflow
  (including `abs`, `sum` and `to_int` of a `Float` that is NaN, infinite or out of range), `Int` division or `%` by
  zero, a failed `assert`, `requires` or `ensures`, a call to `unreachable("reason")`, an out-of-range `slice`, `split`
  with an empty separator, or more than 10,000 nested calls (self tail calls do not nest, §12).
- An abort reports the expression that failed and the call sites that led to it, innermost first. A failed
  `requires` or `ensures` points at the contract and lists the parameter values (and `result`).

## 7. Effects

A function that touches the outside world declares it with `uses`:

```
import std.fs (read_file, FsError)

fn load(path: Str) -> Result[Str, FsError] uses fs {
    read_file(path)
}
```

- The effects are `io` (stdin/stdout), `fs`, `net`, `time`, `rand` and `env`.
- A function may only call functions whose effects are all in its own `uses` list. A function without `uses` is pure.
- A lambda may use the effects of the function it appears in. Naming a function as a value (`xs.map(load)`) needs
  its effects too; calling a function-typed parameter does not.
- The entry point is `fn main() -> Result[Unit, Str] uses ...`.

## 8. Contracts and tests

- `requires expr` (checked on entry) and `ensures expr` (checked on exit; `result` is the return value) go between
  the signature and the body. They are always checked.
- Tests live in the same file or in separate files:
  ```
  test "total multiplies price by qty" {
      assert total([Item { name: "pen", price: 2, qty: 3 }]) == 6
  }
  ```
  Tests are pure unless they declare effects: `test "reads config" uses fs { ... }`.
  When `assert a == b` fails, both sides are reported.

## 9. Standard library v0

The **prelude** is always in scope and is pure. Several prelude functions share a name (`len`, `get`, `map`,
`contains`, `unwrap_or`, `and_then`, `to_int`, `to_float`); the type of the first argument picks one.

| Group | Functions |
|---|---|
| Option | `unwrap_or(o, default)`, `ok_or(o, err) -> Result`, `is_some(o)`, `is_none(o)` |
| Result | `map_err(r, f)`, `unwrap_or(r, default)`, `is_ok(r)`, `is_err(r)` |
| Option and Result | `map(x, f)`, `and_then(x, f)` |
| List | `len`, `get(xs, i) -> Option[T]`, `push(xs, x)`, `concat(a, b)`, `map`, `filter`, `fold(xs, init, f)`, `sum`, `any`, `all`, `find -> Option[T]`, `contains`, `take(xs, n)`, `drop(xs, n)`, `reverse`, `sort` (Int/Float/Str lists), `sort_by(xs, less: fn(T, T) -> Bool)` (stable), `enumerate(xs) -> List[Indexed[T]]` (fields `index`, `item`), `range(start, end) -> List[Int]` (end-exclusive) |
| Map | `empty_map()`, `get(m, k) -> Option[V]`, `insert(m, k, v)`, `remove(m, k)`, `has_key`, `keys`, `values`, `entries(m) -> List[Entry[K, V]]`, `len` |
| Str | `len` (in characters), `chars(s) -> List[Str]`, `split(s, sep)`, `join(xs, sep)`, `trim`, `lower`, `upper`, `contains`, `starts_with`, `ends_with`, `replace(s, from, to)`, `slice(s, start, end)` (character indices, end-exclusive), `is_alpha(c)`, `is_digit(c)`, `is_space(c)` (ASCII, single character) |
| Conversion | `to_str(x)`, `to_int(s: Str) -> Option[Int]`, `to_int(f: Float) -> Int` (truncates), `to_float(i: Int) -> Float`, `to_float(s: Str) -> Option[Float]` |
| Math | `abs` (Int, Float), `min`, `max` (Int, Float, Str), `sqrt`, `floor`, `ceil`, `round` (Float to Float), `pow(base: Float, exp: Float)`, `sum` (List of Int or Float), constant `PI` |
| Abort | `unreachable(reason: Str)`, which fits any type |

Semantics:

- `Int` `/` truncates toward zero; `%` has the sign of the dividend. `Float` follows IEEE 754: dividing by zero gives
  an infinity or NaN and does not abort. `round` rounds half away from zero. `sort` orders `Float` by IEEE total order.
- `get` with a negative or too large index returns `None`. `take` and `drop` clamp `n` to `0..=len`.
  `range(a, b)` with `b <= a` is empty.
- `slice(s, start, end)` aborts unless `0 <= start <= end <= len(s)`. `split` with an empty separator aborts.
- `is_alpha`, `is_digit` and `is_space` are `false` unless the string is exactly one ASCII character of that class.
- `to_int(s)` accepts an optional sign followed by digits only, and returns `None` outside the `Int` range.
  `to_float(s)` accepts an optional sign, digits, an optional fraction and an optional exponent.
- `to_str` and interpolation print a `Str` as is and every other value in Zontan syntax: `1.0`, `[1, 2]`,
  `Some("a")`, `Item { name: "pen", qty: 2 }`, `{"a": 1}` for a map.
- `print` writes the text and a newline. `read_line` returns the next line without its newline, or `None` at end of
  input.
- File paths are relative to the working directory. `read_file` and `write_file` report `NotFound(path)`,
  `PermissionDenied(path)` or `Other("<path>: <reason>")`.

Effectful modules:

| Module | Items |
|---|---|
| `std.io` | `print(s: Str) uses io`, `read_line() -> Option[Str] uses io` |
| `std.fs` | `read_file(path) -> Result[Str, FsError] uses fs`, `write_file(path, text) -> Result[Unit, FsError] uses fs`, `enum FsError { NotFound(Str), PermissionDenied(Str), Other(Str) }` |

