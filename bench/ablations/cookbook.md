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
- Keywords: `module import pub fn let mut const struct enum if else match for in while break continue return assert requires ensures uses true false`.
  `test` starts a test only at item level; elsewhere it is an ordinary name (`let test = 1`, `case.test`).
- Literals:
  - `Int`: `42`, `1_000_000` (64-bit signed).
  - `Float`: `3.14`, `0.5` (digits are required on both sides of `.`).
  - `Bool`: `true`, `false`.
  - `Str`: `"text"`. Escapes are `\n \t \r \\ \" \$`. Interpolation is `"total: ${price * qty}"`, and an interpolated
    expression may contain string literals: `"[${xs.join(", ")}]"`. `{` and `}` are plain characters (`"{}"` is a
    two-character string); only `${` starts interpolation, and `\${` is a literal `${`. Strings cannot span lines.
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
  affects the original. Standard library functions never mutate their arguments: they return new values. A `mut`
  parameter (§4) is the one way a function changes its caller's variable.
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
- **Shadowing is allowed.** A `let`, parameter, loop variable or pattern binding may reuse the name of a variable in
  scope; the new binding hides the old one until the end of its block: `let line = line.trim()`. To change a
  `let mut` variable, assign it (`total += x`); `let total = total + x` inside a loop creates a new variable.
  A local may not reuse the name of a module-level function or constant, but may reuse a prelude function's name
  (`let max = ...`).
- Constants need a type and a value that can be computed at compile time.
- **`mut` parameters.** A parameter declared `name: mut T` can be changed by the function, and the caller's variable
  receives the final value when the call returns (also after `?` or `return`). The caller marks the argument with
  `mut`; it must be a `let mut` variable, a `mut` parameter, or a field of one:
  ```
  fn advance(p: mut Parser) -> Unit {
      p.pos += 1
  }

  fn parse_pair(p: mut Parser) -> Result[Pair, Str] {
      let first = parse_num(mut p)?
      p.advance()
      let second = parse_num(mut p)?
      Ok(Pair { first: first, second: second })
  }
  ```
  `p.advance()` means `advance(mut p)`, so the receiver must be such a variable too. A call cannot pass the same
  variable `mut` twice (`swap(mut a.x, mut a.y)` is rejected). A function with `mut` parameters cannot be used as a
  value, and lambda parameters cannot be `mut`. `ensures` sees the final values of `mut` parameters.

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
  or end with `..` to skip the rest) and list patterns `[]`, `[a, b]` (exactly two items), `[first, ..rest]`. Patterns nest:
  `Some(Token { kind: Word(w), .. }) => w`. A guard is written `n if n > 0 => ...`; guarded arms do not count towards
  exhaustiveness. Constants are not patterns: bind a name and compare in a guard. The `,` after an arm whose body is a
  block is optional. Match on a string directly: `match op { "+" => a + b, "-" => a - b, _ => unreachable("op") }`.
  An arm body may also be a statement such as `return`, `break`, `continue`, `assert` or an assignment:
  `None => return Err("empty"),`, `Ok(v) => total += v,`.
- Loops are statements: `for x in xs { }`, `for i in range(0, n) { }`, `while cond { }`, plus `break` and `continue`.
  `for` over a `Map` yields `Entry[K, V]` values with the fields `key` and `value`.
- Assignment: `x = e`, `x += e`, `x -= e`, `x *= e`, `x /= e`, and `p.field = e`. The root variable must be a
  `let mut` variable or a `mut` parameter. Other parameters, pattern bindings, loop variables, constants and functions
  cannot be assigned, and a lambda cannot change a variable of the enclosing function.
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

## 10. Tooling

| Command | Meaning |
|---|---|
| `zontan check <file> [--json]` | Parse and type-check |
| `zontan check <file> --copies [--json]` | Also list every update that copies (§12), each with the later use of the old value that forces the copy |
| `zontan test <file> [--json]` | Run `test` blocks |
| `zontan run <file>` | Run `main` |
| `zontan fmt <file>` | Rewrite the file in canonical format |

Exit codes: `0` ok, `1` diagnostics, test failures, an abort or `main` returning `Err`, `2` usage or internal error.

`zontan test` and `zontan run` first check the file and its imports; if there are diagnostics they print them (as
`zontan check` would) and run nothing. Run them from the directory that holds the modules, since file paths in the
program are relative to the working directory.

`zontan test <file>` runs every `test` block of that file in order. Each test starts fresh, and an abort fails only
that test. A test passes when its block finishes without aborting. While tests run, `print` writes to stderr.
Output lists only the failures, then a count:

```
test "total multiplies price by qty" failed:
  billing.zt:12:5: index 3 is out of bounds for a list of length 3
    called from billing_test.zt:4:12
1 passed, 1 failed
```

`zontan test <file> --json` prints one object:

```json
{"file":"billing_test.zt","ok":false,"passed":1,"failed":1,"tests":[
  {"name":"empty list","ok":true},
  {"name":"total multiplies price by qty","ok":false,"failure":{
    "message":"assertion failed: `total(items) == 6`\nleft: 5\nright: 6",
    "file":"billing_test.zt","start":{"line":9,"col":12},"end":{"line":9,"col":29},
    "trace":[]}}]}
```

`file` is the file name of the module where the failing expression is, `trace` lists the call sites from innermost
to outermost, and a failed `assert a == b` (or any comparison) adds `left:` and `right:` lines in Zontan syntax.

`zontan run <file>` calls `main`. If `main` returns `Err(message)`, it prints `error: message` to stderr; an abort
prints its location, message and call sites to stderr.

The `--json` output is one object per invocation:

```json
{"file":"a.zt","ok":false,"diagnostics":[
  {"code":"E0007","message":"value and function names must be snake_case: `getUser` should be `get_user`",
   "start":{"line":3,"col":4},"end":{"line":3,"col":11},
   "fix":{"start":{"line":3,"col":4},"end":{"line":3,"col":11},"replacement":"get_user"}}]}
```

Lines and columns are 1-based, columns count characters, and `end` is exclusive. When `fix` is present, applying the
replacement resolves the diagnostic. Every type and name diagnostic cites the section of this document that states
the rule, e.g. `(§5)`. Codes: `E00xx` lexer, `E01xx` parser, `E02xx` names and types, `E03xx` effects.

Canonical format: 4-space indentation, one statement per line, a trailing comma in multi-line lists, at most 100
columns per line.

## 11. Grammar

```
file        = "module" NAME NL { import NL } { item NL }
import      = "import" NAME { "." NAME } "(" name_list ")"
item        = [ "pub" ] ( fn_decl | struct_decl | enum_decl | const_decl ) | test_decl
fn_decl     = "fn" NAME [ type_params ] "(" [ params ] ")" "->" type [ uses ] { contract } block
type_params = "[" TYPE_NAME { "," TYPE_NAME } "]"
params      = param { "," param } [ "," ]
param       = NAME ":" [ "mut" ] type
uses        = "uses" NAME { "," NAME }
contract    = ( "requires" | "ensures" ) expr
struct_decl = "struct" TYPE_NAME [ type_params ] "{" fields "}"
fields      = NAME ":" type { "," NAME ":" type } [ "," ]
enum_decl   = "enum" TYPE_NAME [ type_params ] "{" variant { "," variant } [ "," ] "}"
variant     = TYPE_NAME [ "(" type { "," type } ")" | "{" fields "}" ]
const_decl  = "const" TYPE_NAME ":" type "=" expr
test_decl   = "test" STRING [ uses ] block
type        = TYPE_NAME [ "[" type { "," type } "]" ] | "fn" "(" [ type { "," type } ] ")" "->" type
block       = "{" { stmt NL } [ expr ] "}"
stmt        = "let" [ "mut" ] NAME [ ":" type ] "=" expr
            | place ( "=" | "+=" | "-=" | "*=" | "/=" ) expr
            | "for" NAME "in" expr block
            | "while" expr block
            | "break" | "continue" | "return" [ expr ]
            | "assert" expr
            | expr
place       = NAME { "." NAME }
call        = expr "(" [ arg { "," arg } [ "," ] ] ")"
arg         = "mut" place | expr
```

## 12. Cost model

Write `xs = xs.push(x)`, `m = m.insert(k, v)` and `state = step(state, event)`: none of them copies, so building a
collection in a loop is linear. A copy happens only when the old value is still used afterwards, and it never changes
what the program computes. Passing `mut p` copies nothing either.

A function that calls itself in tail position (the value of its body, of a `return`, or of a branch in tail position)
runs in constant stack space. A call under `?`, an operator or a constructor is not in tail position.

To visit the characters of a string, loop over `s.chars()`: calling `s.slice(i, i + 1)` in a loop is quadratic.

## 13. Example

A complete module that uses the common idioms:

```
module playlist

pub struct Track {
    title: Str,
    artist: Str,
    seconds: Int,
}

pub enum PlaylistError {
    MissingField(Int),
    BadDuration { line: Int, text: Str },
}

pub struct ArtistTime {
    artist: Str,
    seconds: Int,
}

fn parse_duration(text: Str) -> Option[Int] {
    match text.split(":") {
        [m, s] => {
            let minutes = to_int(m)?
            let secs = to_int(s)?
            if secs >= 60 { None } else { Some(minutes * 60 + secs) }
        }
        _ => None,
    }
}

fn parse_line(line: Str, number: Int) -> Result[Track, PlaylistError] {
    let fields = line.split(" - ").map(fn(f) { f.trim() })
    match fields {
        [title, artist, time] => {
            let seconds = parse_duration(time).ok_or(BadDuration { line: number, text: time })?
            Ok(Track { title: title, artist: artist, seconds: seconds })
        }
        _ => Err(MissingField(number)),
    }
}

pub fn parse_playlist(text: Str) -> Result[List[Track], PlaylistError] {
    let mut tracks: List[Track] = []
    for entry in text.split("\n").enumerate() {
        let line = entry.item.trim()
        if line == "" || line.starts_with("#") {
            continue
        }
        tracks = tracks.push(parse_line(line, entry.index + 1)?)
    }
    Ok(tracks)
}

pub fn time_per_artist(tracks: List[Track]) -> List[ArtistTime] {
    let mut totals: Map[Str, Int] = empty_map()
    for t in tracks {
        totals = totals.insert(t.artist, totals.get(t.artist).unwrap_or(0) + t.seconds)
    }
    let rows = totals.entries().map(fn(e) { ArtistTime { artist: e.key, seconds: e.value } })
    rows.sort_by(fn(a, b) { a.seconds > b.seconds || (a.seconds == b.seconds && a.artist < b.artist) })
}

pub fn describe(e: PlaylistError) -> Str {
    match e {
        MissingField(n) => "line ${n}: expected `title - artist - m:ss`",
        BadDuration { line, text } => "line ${line}: bad duration \"${text}\"",
    }
}

pub fn format_duration(seconds: Int) -> Str {
    let s = seconds % 60
    let pad = if s < 10 { "0" } else { "" }
    "${seconds / 60}:${pad}${s}"
}

pub enum Tree {
    Leaf,
    Node { left: Tree, key: Str, right: Tree },
}

pub fn insert_key(tree: Tree, key: Str) -> Tree {
    match tree {
        Leaf => Node { left: Leaf, key: key, right: Leaf },
        Node { left, key: k, right } if key < k => Node { left: insert_key(left, key), key: k, right: right },
        Node { left, key: k, right } if key > k => Node { left: left, key: k, right: insert_key(right, key) },
        same => same,
    }
}

pub fn in_order(tree: Tree) -> List[Str] {
    match tree {
        Leaf => [],
        Node { left, key, right } => in_order(left) + [key] + in_order(right),
    }
}

test "parses and totals a playlist" {
    let text = "# road trip\nIntro - Ana - 1:05\n\nSong - Bo - 3:30\nOutro - Ana - 0:55\n"
    match parse_playlist(text) {
        Ok(tracks) => {
            assert tracks.len() == 3
            assert time_per_artist(tracks) == [ArtistTime { artist: "Bo", seconds: 210 }, ArtistTime { artist: "Ana", seconds: 120 }]
        }
        Err(_) => assert false,
    }
    assert parse_playlist("A - B - 1:75") == Err(BadDuration { line: 1, text: "1:75" })
    assert parse_playlist("A - B") == Err(MissingField(1))
    assert describe(MissingField(2)) == "line 2: expected `title - artist - m:ss`"
    assert format_duration(65) == "1:05"
    assert in_order(["m", "c", "x", "c"].fold(Leaf, insert_key)) == ["c", "m", "x"]
}
```

## 14. Patterns for stateful programs

Value semantics changes how state is threaded, not what the program does. These are the standard shapes; reuse them
instead of designing your own. The module below checks and passes its test.

- **Cursor** (`Cursor`, `expect_char`, `read_number`): a scanner or parser is a struct with a position, passed `mut`
  to every step. Each step returns `Result` and uses `?`; the caller keeps the cursor in a `let mut` variable.
- **Machine** (`Bank`, `apply`, `apply_all`): all mutable state of a simulation or interpreter lives in one struct
  passed `mut` down the call chain. Pure helpers (`balance_of`) take it by value.
- **Early exit signal** (`Flow`): a step that can stop the whole run returns `Result[Flow, E]`; the loop matches on
  it. Use the same shape for `return`/`break` inside an interpreted program (`enum Flow { Next, Return(Value) }`).
- **Partial results on failure** (`run_bank`): a `mut` argument keeps its final value even when the call returns
  `Err` through `?`, so the boundary function can report both the state so far and the error.
- **Keyed state** (`Map` with `insert`/`get`): prefer `Map[Str, V]` over a list of records searched by name.
  `m = m.insert(k, v)` adds or replaces.
- **Nested scopes** (`Scopes`): a stack of maps; push a frame on entry and `take(len - 1)` on exit; look up from the
  innermost frame; to replace one frame rebuild the list as `take(i).push(updated) + drop(i + 1)`.
- **Update one record in a list** (`set_qty`): `map` with an `if` that rebuilds the matching record.
- **Accumulate** (`qty_by_initial`, `validate_all`): `let mut` collection, reassigned in a `for` loop; validate every
  input in one pass and return the first `Err`.
- **Tree walk** (`eval`, `fold_constants`): recursion over an enum; `?` on each child; rebuild unchanged nodes with a
  catch-all binding.

```
module cookbook

pub struct Cursor {
    chars: List[Str],
    pos: Int,
}

fn at_end(c: Cursor) -> Bool {
    c.pos >= c.chars.len()
}

fn peek_char(c: Cursor) -> Str {
    c.chars.get(c.pos).unwrap_or("")
}

fn expect_char(c: mut Cursor, want: Str) -> Result[Unit, Str] {
    if peek_char(c) != want {
        return Err("expected `${want}` at ${c.pos}")
    }
    c.pos += 1
    Ok(())
}

fn read_number(c: mut Cursor) -> Result[Int, Str] {
    let start = c.pos
    while !at_end(c) && peek_char(c).is_digit() {
        c.pos += 1
    }
    if c.pos == start {
        return Err("expected a number at ${start}")
    }
    Ok(to_int(c.chars.take(c.pos).drop(start).join("")).unwrap_or(0))
}

pub fn parse_pair(text: Str) -> Result[List[Int], Str] {
    let mut c = Cursor { chars: text.chars(), pos: 0 }
    expect_char(mut c, "(")?
    let a = read_number(mut c)?
    expect_char(mut c, ",")?
    let b = read_number(mut c)?
    expect_char(mut c, ")")?
    Ok([a, b])
}

pub enum Command {
    Deposit { account: Str, amount: Int },
    Withdraw { account: Str, amount: Int },
    Open(Str),
    Halt,
}

pub enum BankError {
    UnknownAccount(Str),
    Insufficient { account: Str, needed: Int },
    TooManySteps,
}

pub struct Bank {
    balances: Map[Str, Int],
    log: List[Str],
    steps: Int,
}

enum Flow {
    Continue,
    Stop,
}

fn balance_of(bank: Bank, account: Str) -> Result[Int, BankError] {
    bank.balances.get(account).ok_or(UnknownAccount(account))
}

fn apply(bank: mut Bank, cmd: Command) -> Result[Flow, BankError] {
    bank.steps += 1
    if bank.steps > 100 {
        return Err(TooManySteps)
    }
    match cmd {
        Open(account) => bank.balances = bank.balances.insert(account, 0),
        Deposit { account, amount } => {
            let old = balance_of(bank, account)?
            bank.balances = bank.balances.insert(account, old + amount)
        }
        Withdraw { account, amount } => {
            let old = balance_of(bank, account)?
            if old < amount {
                return Err(Insufficient { account: account, needed: amount - old })
            }
            bank.balances = bank.balances.insert(account, old - amount)
        }
        Halt => return Ok(Stop),
    }
    bank.log = bank.log.push("ok ${bank.steps}")
    Ok(Continue)
}

fn apply_all(bank: mut Bank, cmds: List[Command]) -> Result[Unit, BankError] {
    for cmd in cmds {
        match apply(mut bank, cmd)? {
            Stop => return Ok(()),
            Continue => {}
        }
    }
    Ok(())
}

pub struct Report {
    log: List[Str],
    error: Option[BankError],
}

pub fn run_bank(cmds: List[Command]) -> Report {
    let mut bank = Bank { balances: empty_map(), log: [], steps: 0 }
    match apply_all(mut bank, cmds) {
        Ok(_) => Report { log: bank.log, error: None },
        Err(e) => Report { log: bank.log, error: Some(e) },
    }
}

pub struct Scopes {
    frames: List[Map[Str, Int]],
}

fn lookup(s: Scopes, name: Str) -> Option[Int] {
    for frame in s.frames.reverse() {
        match frame.get(name) {
            Some(v) => return Some(v),
            None => {}
        }
    }
    None
}

fn declare(s: mut Scopes, name: Str, value: Int) -> Unit {
    let n = s.frames.len()
    let top = s.frames[n - 1].insert(name, value)
    s.frames = s.frames.take(n - 1).push(top)
}

fn assign(s: mut Scopes, name: Str, value: Int) -> Result[Unit, Str] {
    let mut i = s.frames.len() - 1
    while i >= 0 {
        if s.frames[i].has_key(name) {
            let updated = s.frames[i].insert(name, value)
            s.frames = s.frames.take(i).push(updated) + s.frames.drop(i + 1)
            return Ok(())
        }
        i -= 1
    }
    Err("unknown variable `${name}`")
}

fn with_new_frame(s: mut Scopes, names: List[Str]) -> Int {
    s.frames = s.frames.push(empty_map())
    for name in names {
        declare(mut s, name, name.len())
    }
    let total = names.map(fn(n) { lookup(s, n).unwrap_or(0) }).sum()
    s.frames = s.frames.take(s.frames.len() - 1)
    total
}

pub struct Item {
    name: Str,
    qty: Int,
}

fn set_qty(items: List[Item], name: Str, qty: Int) -> List[Item] {
    items.map(fn(i) { if i.name == name { Item { name: i.name, qty: qty } } else { i } })
}

fn qty_by_initial(items: List[Item]) -> Map[Str, Int] {
    let mut totals: Map[Str, Int] = empty_map()
    for i in items {
        let key = i.name.slice(0, 1)
        totals = totals.insert(key, totals.get(key).unwrap_or(0) + i.qty)
    }
    totals
}

fn validate_all(items: List[Item]) -> Result[List[Item], Str] {
    let mut seen: Map[Str, Bool] = empty_map()
    for i in items {
        if seen.has_key(i.name) {
            return Err("duplicate item `${i.name}`")
        }
        if i.qty < 0 {
            return Err("negative quantity for `${i.name}`")
        }
        seen = seen.insert(i.name, true)
    }
    Ok(items)
}

pub enum Expr {
    Num(Int),
    Add(Expr, Expr),
    Div(Expr, Expr),
}

fn eval(e: Expr) -> Result[Int, Str] {
    match e {
        Num(n) => Ok(n),
        Add(a, b) => Ok(eval(a)? + eval(b)?),
        Div(a, b) => {
            let d = eval(b)?
            if d == 0 { Err("division by zero") } else { Ok(eval(a)? / d) }
        }
    }
}

fn fold_constants(e: Expr) -> Expr {
    match e {
        Add(a, b) => {
            let l = fold_constants(a)
            let r = fold_constants(b)
            match l {
                Num(x) => match r {
                    Num(y) => Num(x + y),
                    _ => Add(l, r),
                },
                _ => Add(l, r),
            }
        }
        Div(a, b) => Div(fold_constants(a), fold_constants(b)),
        same => same,
    }
}

test "cookbook" {
    assert parse_pair("(12,3)") == Ok([12, 3])
    assert parse_pair("(12;3)") == Err("expected `,` at 3")
    let report = run_bank([Open("a"), Deposit { account: "a", amount: 5 }, Withdraw { account: "a", amount: 9 }])
    assert report.log == ["ok 1", "ok 2"]
    assert report.error == Some(Insufficient { account: "a", needed: 4 })
    assert run_bank([Open("a"), Halt, Open("b")]).log == ["ok 1"]
    let mut s = Scopes { frames: [empty_map()] }
    declare(mut s, "x", 1)
    assert with_new_frame(mut s, ["ab", "x"]) == 3
    assert lookup(s, "x") == Some(1)
    assert lookup(s, "ab") == None
    match assign(mut s, "x", 7) {
        Ok(_) => assert lookup(s, "x") == Some(7),
        Err(_) => assert false,
    }
    assert assign(mut s, "y", 1) == Err("unknown variable `y`")
    let items = [Item { name: "apple", qty: 2 }, Item { name: "avocado", qty: 3 }, Item { name: "bean", qty: 1 }]
    assert set_qty(items, "bean", 9)[2].qty == 9
    assert qty_by_initial(items).get("a") == Some(5)
    assert validate_all(items + [Item { name: "bean", qty: 1 }]) == Err("duplicate item `bean`")
    assert eval(Add(Num(1), Div(Num(6), Num(2)))) == Ok(4)
    assert eval(Div(Num(1), Num(0))) == Err("division by zero")
    assert fold_constants(Div(Add(Num(1), Num(2)), Num(3))) == Div(Num(3), Num(3))
}
```
