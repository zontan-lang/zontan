# Zontan v0 Specification

Zontan is a small, statically typed, general-purpose language designed to be written by AI agents.

Source files use the extension `.zt`. This document is the core of the language. `zontan doc` lists the other topics
and `zontan doc <topic>` prints one: each standard module in full, the exact semantics of the prelude, `Bytes`,
tooling, the grammar, patterns for stateful code, and whole programs to copy for common shapes (`cli`, `stdin`,
`http-client`, `http-server`, `parallel`). A feature described in neither does not exist.

## 1. Files and modules

- One file is one module. The first line is `module <name>`; the name equals the file name without `.zt`
  (`main.zt` starts with `module main`).
- Imports name every item explicitly. Wildcards and aliases do not exist.
  ```
  import std.fs (read_file, FsError)
  import billing (Invoice, total)
  ```
  `import billing (...)` loads `billing.zt` from the importing file's directory. Only the standard modules (§9) have
  dotted paths. Modules cannot import each other in a cycle.
- Importing an enum also imports its variants; a variant cannot be imported on its own.
- Only items marked `pub` can be imported. Top-level declarations may appear in any order.
- All top-level names of a module (functions, constants, structs, enums, variants and imported names) share one
  namespace and must be unique. They may not reuse a prelude name (§9) or a built-in type name.

## 2. Lexical structure

- Comments: `//` to end of line. No block comments.
- Names starting with a lowercase letter or `_` are values and functions and must be `snake_case`.
  Names starting with an uppercase letter are types, enum variants (`PascalCase`) and constants (`SCREAMING_SNAKE`).
  `_` alone is the wildcard pattern.
- Keywords: `module import pub fn let mut const struct enum if else match for in while break continue return assert requires ensures uses true false`.
  `test` starts a test only at item level; elsewhere it is an ordinary name (`let test = 1`, `case.test`).
- Literals:
  - `Int`: `42`, `1_000_000` (64-bit signed); hex `0xff` and binary `0b1010` give a 64-bit pattern
    (`0xffff_ffff_ffff_ffff` is `-1`).
  - `Float`: `3.14`, `0.5` (digits are required on both sides of `.`), and with an exponent `1e9`, `2.5e-3`,
    `6.02E+23` (always a `Float`; write an `Int` as `1_000_000_000`).
  - `Bool`: `true`, `false`.
  - `Str`: `"text"`. Escapes are `\n \t \r \\ \" \$`. Interpolation is `"total: ${price * qty}"`, and an interpolated
    expression may contain string literals: `"[${xs.join(", ")}]"`. `{` and `}` are plain characters (`"{}"` is a
    two-character string); only `${` starts interpolation, and `\${` is a literal `${`. Strings cannot span lines.
    `{name}` where `name` is a local variable in scope is an error (a missing `$`); write `"{" + "name}"` to keep
    that text.
  - `Bytes`: `b"\x89PNG\r\n"` (`zontan doc bytes`).
- Semicolons do not exist. A newline ends a statement when the line's last token is a name, a literal,
  `)`, `]`, `}`, `?`, `break`, `continue` or `return`. A newline is ignored when the next line starts with `.`
  (method chains) or with a binary operator other than `-`: `+ * / % == != < <= > >= && ||`. A line starting with
  `-` is a new statement (negation); to split before a subtraction, end the line with `-`. A long expression may also
  break after a binary operator or `,`.

## 3. Types

| Type | Meaning |
|---|---|
| `Int`, `Float`, `Bool`, `Str`, `Unit` | Primitives. `Unit` has a single value `()` |
| `List[T]` | Ordered sequence. Literal: `[1, 2, 3]`, `[]` |
| `Map[K, V]` | Key/value map. `K` must be `Int`, `Str` or `Bytes`. Iteration is ordered by key. Created with `empty_map()` |
| `Option[T]` | `Some(value)` or `None` |
| `Result[T, E]` | `Ok(value)` or `Err(error)` |
| `fn(A, B) -> R` | Function type |
| `Lines` | A stream of `Str` lines that a `for` loop reads (`read_lines`, §9) |
| `Bytes`, `Chunks` | Binary data and a stream of it (`zontan doc bytes`) |

- There is no `null` and no implicit conversion: use `to_float(i)`, `to_int(s)` and `to_str(x)`.
- **All values have value semantics.** Assigning or passing a value never creates an alias; changing a copy never
  affects the original. Standard library functions never mutate their arguments: they return new values. A `mut`
  parameter (§4) is the one way a function changes its caller's variable. Handles (`File`, `Conn`, `Listener`,
  `Task`) and streams (`Lines`, `Chunks`) are the exception: a copy names the same open file, connection, task or
  stream, so reading, writing or closing through one copy is seen through every copy.
- `==` and `!=` compare structurally and work on every type except functions and streams. `<`, `<=`, `>` and `>=`
  work on `Int`, `Float`, `Str` and `Bytes` only.
- **A stream stays in the function that opened it.** `Lines` and `Chunks` (alone or inside another type) cannot appear in a
  declared parameter or result type, a struct field or an enum payload, cannot be passed to a user function or a
  function value, and cannot be captured by a lambda (so `spawn` cannot take one). Inside the function it is an
  ordinary value: bind it with `let`, put it in an `Option`, loop over it. Pass the path and call `read_lines` where
  the lines are needed, or pass each line.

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

- Parameter types and the return type are always required, including `-> Unit`. Type arguments are always inferred:
  call `first(xs)`, never `first[Int](xs)`.
- The signature, each contract and the body's `{` may sit on separate lines.
- `let` bindings are immutable; `let mut` bindings can be reassigned. Local type annotations are optional:
  `let x: Int = 1`.
- **Shadowing is allowed.** A `let`, parameter, loop variable or pattern binding may reuse the name of a variable in
  scope; the new binding hides the old one until the end of its block: `let line = line.trim()`. To change a
  `let mut` variable, assign it (`total += x`); `let total = total + x` inside a loop creates a new variable.
  A local may reuse the name of a module-level or prelude function (`let total = total(xs)`, `let max = 7`); a call
  `total(ys)` still reaches the function unless the local itself holds a function.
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
  A block that ends in `return`, `break` or `continue` has no value and fits any type. So does a block that ends
  in a `while true { ... }` loop with no `break` of its own (a `break` inside a nested loop does not count), so a
  function may end in such a loop that leaves only through `return`.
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
  Patterns are `Int`, `Str`, `Bytes` and `Bool` literals, `_`, a name binding, `Some(p)`, `None`, `Ok(p)`, `Err(p)`,
  `Variant(p, ...)`, record patterns `Variant { field, field: p }` and `Struct { field, field: p }` (list every field,
  or end with `..` to skip the rest) and list patterns `[]`, `[a, b]` (exactly two items), `[first, ..rest]`. Patterns nest:
  `Some(Token { kind: Word(w), .. }) => w`. A guard is written `n if n > 0 => ...`; guarded arms do not count towards
  exhaustiveness. Constants are not patterns: bind a name and compare in a guard. The `,` after an arm whose body is a
  block is optional. Match on a string directly: `match op { "+" => a + b, "-" => a - b, _ => unreachable("op") }`.
  An arm body may also be a statement such as `return`, `break`, `continue`, `assert` or an assignment:
  `None => return Err("empty"),`, `Ok(v) => total += v,`.
- Loops are statements: `for x in xs { }`, `for i in range(0, n) { }`, `while cond { }`, plus `break` and `continue`.
  `for` over a `Map` yields `Entry[K, V]` values with the fields `key` and `value`. `for` over a `Lines` stream yields
  each line as a `Str` (`for line in read_lines(path)? { }`); a stream is a position in its input, so a second loop
  over it (or over a copy) continues where the first one stopped.
- Assignment: `x = e`, `x += e`, `x -= e`, `x *= e`, `x /= e`, `p.field = e` and item assignment: `xs[i] = e` replaces
  an item of a `List` (aborts when `i` is out of bounds), `m[k] = e` adds or replaces a `Map` entry and `b[i] = x`
  replaces a byte of a `Bytes` (aborts unless `0 <= x <= 255`); targets nest
  (`st.vars[i].value += 1`). The root variable must be a `let mut` variable or a `mut` parameter. Other parameters,
  pattern bindings, loop variables, constants and functions cannot be assigned, and a lambda cannot change a variable
  of the enclosing function.
- `return e` exits a function early.
- Calls: `f(a, b)`. **Method-call syntax is sugar:** `a.f(b)` means exactly `f(a, b)`, with `f` resolved in module
  scope (never a local variable). `a.field` (without parentheses) reads a field. In `f(a)`, a local variable named
  `f` holding a function is called first.
- Indexing: `xs[i]` on a `List` aborts when `i` is out of bounds and `m[k]` on a `Map` aborts when the key is missing;
  use `get` to get an `Option`.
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

Comparisons do not chain: `a < b < c` is an error. There are no bitwise operators (use `band`, `bor`, ... from the
prelude) and no operator overloading. `&&` and `||` short-circuit, so `while i < cs.len() && cs[i].is_digit() { i += 1 }`
never indexes out of bounds. Both operands of a binary operator have the same type. `+` works on `Int`, `Float`, `Str`
and `List`; `-`, `*`, `/` and unary `-` on `Int` and `Float`; `%` on `Int` only. An interpolated expression can have
any type except a function or a stream.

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
  with an empty separator, a shift amount outside `0..=63`, or more than 10,000 nested calls (self tail calls do not nest, §11).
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

- The effects are `io` (stdin/stdout), `fs`, `net`, `time`, `rand`, `env`, `task` and `process`.
- A function may only call functions whose effects are all in its own `uses` list. A `pub` function without `uses`
  is pure; `pub` functions, `main` and tests must declare every effect they use. A private function may leave out
  `uses` (or list only some effects): its effects are inferred from its body, and its callers need them.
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
  When `assert a == b` fails, both sides are reported. Inside a test, `?` does not return: on `Err(e)` or `None`
  it fails the test like a failed `assert`, reporting the line and `e`.

## 9. Standard library v0

The **prelude** is always in scope and is pure. Several prelude functions share a name (`len`, `get`, `map`,
`contains`, `unwrap_or`, `and_then`, `to_int`, `to_float`); the type of the first argument picks one. User functions
cannot overload anything. `zontan doc prelude` gives the exact semantics of every function.

| Group | Functions |
|---|---|
| Option | `unwrap_or(o, default)`, `ok_or(o, err) -> Result`, `is_some(o)`, `is_none(o)` |
| Result | `map_err(r, f)`, `unwrap_or(r, default)`, `is_ok(r)`, `is_err(r)` |
| Option and Result | `map(x, f)`, `and_then(x, f)` |
| List | `len`, `get(xs, i) -> Option[T]`, `push(xs, x)`, `concat(a, b)`, `map`, `filter`, `fold(xs, init, f)`, `sum`, `any`, `all`, `find -> Option[T]`, `contains`, `take(xs, n)`, `drop(xs, n)`, `slice(xs, start, end)`, `last(xs) -> Option[T]`, `reverse`, `sort` (Int/Float/Str/Bytes lists), `sort_by(xs, less: fn(T, T) -> Bool)` (stable), `enumerate(xs) -> List[Indexed[T]]` (fields `index`, `item`), `range(start, end) -> List[Int]` (end-exclusive) |
| Map | `empty_map()`, `get(m, k) -> Option[V]`, `insert(m, k, v)`, `remove(m, k)`, `has_key`, `keys`, `values`, `entries(m) -> List[Entry[K, V]]`, `len` |
| Str | `len` (in characters), `chars(s) -> List[Str]`, `split(s, sep)`, `join(xs, sep)`, `trim`, `lower`, `upper`, `contains`, `starts_with`, `ends_with`, `replace(s, from, to)`, `slice(s, start, end)` (character indices, end-exclusive), `index_of(s, part) -> Option[Int]` (character index), `pad_left(s, width, fill)`, `pad_right` (fill is one character), `is_alpha(c)`, `is_digit(c)`, `is_space(c)` (ASCII, single character), `byte_len`, `byte_at`, `byte_slice` |
| Conversion | `to_str(x)`, `to_int(s: Str) -> Option[Int]`, `to_int(f: Float) -> Int` (truncates), `to_float(i: Int) -> Float`, `to_float(s: Str) -> Option[Float]`, `float_bits(x: Float) -> Int`, `to_fixed(x: Float, digits: Int) -> Str` (digits after the point, `0..=20`) |
| Math | `abs` (Int, Float), `min`, `max` (Int, Float, Str, Bytes), `sqrt`, `floor`, `ceil`, `round` (Float to Float), `pow(base: Float, exp: Float)`, `exp`, `log` (natural), `sin`, `cos`, `atan2(y, x)`, `sum` (List of Int or Float), constant `PI` |
| Bits | `band`, `bor`, `bxor`, `bnot`, `shl(x, n)`, `shr`, `ushr`, `wrapping_add`, `wrapping_sub`, `wrapping_mul`, `count_ones`, `leading_zeros`, `trailing_zeros`; `be16`..`le64` on `Bytes` |
| Abort | `unreachable(reason: Str)`, which fits any type |

- `Int` `/` truncates toward zero; `%` has the sign of the dividend. `Float` division by zero gives an infinity or NaN.
- `get` with a negative or too large index returns `None`. `take` and `drop` clamp `n` to `0..=len`. `range(a, b)`
  with `b <= a` is empty. `slice(s, start, end)` aborts unless `0 <= start <= end <= len(s)`; so does `slice` on a list.
- `to_int(s)` accepts an optional sign followed by digits only (no spaces), and returns `None` outside the `Int` range.
- `to_str` and interpolation print a `Str` as is and every other value in Zontan syntax: `1.0`, `[1, 2]`,
  `Some("a")`, `Item { name: "pen", qty: 2 }`, `NotFound("a.txt")`, `{"a": 1}` for a map.

Standard modules are imported by name (§1). Each module's full reference is `zontan doc <module>`.

| Module | Main items | Effect |
|---|---|---|
| `std.io` | `print(s: Str)`, `eprint(s: Str)` (stderr), `read_line() -> Option[Str]`, `read_lines() -> Lines`, `read_all() -> Str`, `read_chunks()`, `print_bytes(b)` | `io` |
| `std.fs` | `read_file(path) -> Result[Str, FsError]`, `read_lines(path)`, `write_file(path, text)`, `create(path) -> Result[File, FsError]`, `write`, `close`, `append_file`, `list_dir(path)`, `make_dir`, `remove_file`, `remove_dir`, `read_bytes`, `write_bytes`, `read_chunks` (each returns `Result[_, FsError]`), `exists(path)`, `is_dir(path) -> Bool`, `enum FsError { NotFound, PermissionDenied, Other }` | `fs` |
| `std.env` | `args() -> List[Str]` (without the program name), `exit(code: Int)` (fits any type, like `unreachable`), `getenv(name) -> Option[Str]` | `env` |
| `std.time` | `now_nanos() -> Int`, `monotonic_nanos() -> Int`, `sleep_millis(ms: Int)` | `time` |
| `std.rand` | `random_int(low, high) -> Int`, `random_float() -> Float`, `seed_random(seed)` | `rand` |
| `std.net` | TCP `listen(host, port)`, `accept`, `connect(host, port)`, `read`, `write`, `set_timeout(conn, millis)`, `close`; HTTP `http_get(url) -> Result[HttpResponse, NetError]`, `http_post`, `http_request`, `read_request(conn)`, `write_response(conn, status, headers, body)`, `serve`; `HttpResponse`, `HttpRequest`, `enum NetError` | `net` |
| `std.task` | `spawn(work: fn() -> T) -> Task[T]`, `wait(task) -> Result[T, Str]`, `stop(task)` | `task` |
| `std.process` | `run(program, args) -> Result[Output, Str]` (`Err` only when it did not start), `command(program, args)` + fields `dir`, `env`, `stdin`, `timeout_millis`, `show_output`, then `run(cmd)`; `Output { status, stdout, stderr, timed_out }` | `process` |
| `std.crypto` | `sha256(x) -> Bytes` (x is Bytes, Str or Chunks; also md5, sha1, sha384, sha512), `hmac_sha256(key, message)` (also hmac_sha1/384/512), `pbkdf2_sha256(password, salt, iterations, length)`, `hex(b)`, `from_hex(s) -> Result[Bytes, Str]`, `base64`, `base64_url`, `from_base64`, `constant_time_equal(a, b)`, `random_bytes(n)` | none (`random_bytes`: `rand`) |
| `std.json` | `parse_json(text) -> Result[Json, Str]`, `json_text(value) -> Str`, `json_pretty`, `field(value, key) -> Option[Json]`, `item(value, index)`, `as_int`, `as_str`, `as_list`, `as_map`, `as_bool`, `as_float` (each returns `Option`), `is_null`, `enum Json { JsonNull, JsonBool, JsonInt, JsonFloat, JsonStr, JsonList, JsonMap }` | none |

- `print` writes the text and a newline. `read_line()`, `read_lines()` and `read_all()` share one buffer over
  standard input. A line ends at `\n` (a `\r` before it is dropped); the last line need not end with `\n`; empty
  input has no lines.
- File paths are relative to the working directory. `exit(code)` ends the program at once (stdout is flushed).

## 10. Tooling

| Command | Meaning |
|---|---|
| `zontan check <file> [--json] [--fix]` | Parse and type-check; `--fix` also applies every `fix` to the file |
| `zontan test <file> [--json]` | Run `test` blocks; output lists only the failures, then a count |
| `zontan run <file> [args...]` | Run `main`; `args()` returns `args` |
| `zontan build <file> [-o <out>]` | Compile `main` to a static native executable for this host |
| `zontan doc [<topic>]` | List the documentation topics, or print one |

`run`, `test` and `build` take a run policy before the file (`--sandbox`, `--allow-read=<paths>`, ...; `zontan doc
tooling`): a call outside it fails with its usual error, whose text names the flag to add.

`zontan run` and the built program call `main`: if it returns `Err(message)`, they print `error: message` to stderr
and exit with code `1`; an abort prints its location, message and call sites to stderr and exits with `1`; `exit(code)`
exits with `code`. `zontan test` and `zontan run` first check the file and its imports and run nothing if there are
diagnostics. Exit codes of the commands: `0` ok, `1` diagnostics, test failures or an abort, `2` usage error.

Write the whole draft, run `zontan check <file> --fix`, then fix by hand only what is left. Every diagnostic cites the
section of this document that states the rule, e.g. `(§5)`; `--json` prints one object with `code`, `message`,
`start`, `end` and, when a mechanical fix exists, `fix` (`zontan doc tooling`). Canonical format: 4-space indentation,
one statement per line, a trailing comma in multi-line lists, at most 100 columns per line.

## 11. Cost model

Write `xs = xs.push(x)`, `m = m.insert(k, v)`, `xs[i] = e` and `state = step(state, event)`: none of them copies, so
building or updating a collection in a loop is linear. A copy happens only when the old value is still used
afterwards, and it never changes what the program computes. Passing `mut p` copies nothing either. A map value read
and written back under the same key is updated in place too, also through a struct: `m[k] = m[k].push(x)`,
`m = m.insert(k, m.get(k).unwrap_or([]).push(x))`.

A function that calls itself in tail position (the value of its body, of a `return`, or of a branch in tail position)
runs in constant stack space. A call under `?`, an operator or a constructor is not in tail position, and a function
with an `ensures` contract has no tail calls.

To visit the characters of a string, loop over `s.chars()`: calling `s.slice(i, i + 1)` in a loop is quadratic.
`for line in read_lines(path)?` and `for line in read_lines()` hold one 64 KiB buffer plus the current line, whatever
the size of the input; `read_file` and `read_all` hold the whole input. Prefer the stream for large inputs.

## 12. Example

A complete program, saved as `main.zt`, that uses the common idioms; `zontan doc cli` and the other program topics
show more shapes.

```
module main

import std.io (print, eprint)
import std.env (args, exit)
import std.fs (read_file)

struct Track {
    title: Str,
    artist: Str,
    seconds: Int,
}

enum PlaylistError {
    MissingField(Int),
    BadDuration { line: Int, text: Str },
}

struct ArtistTime {
    artist: Str,
    seconds: Int,
}

struct Options {
    path: Str,
    top: Int,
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

fn parse_playlist(text: Str) -> Result[List[Track], PlaylistError] {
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

fn time_per_artist(tracks: List[Track]) -> List[ArtistTime] {
    let mut totals: Map[Str, Int] = empty_map()
    for t in tracks {
        totals[t.artist] = totals.get(t.artist).unwrap_or(0) + t.seconds
    }
    let rows = totals.entries().map(fn(e) { ArtistTime { artist: e.key, seconds: e.value } })
    rows.sort_by(fn(a, b) { a.seconds > b.seconds || (a.seconds == b.seconds && a.artist < b.artist) })
}

fn describe(e: PlaylistError) -> Str {
    match e {
        MissingField(n) => "line ${n}: expected `title - artist - m:ss`",
        BadDuration { line, text } => "line ${line}: bad duration \"${text}\"",
    }
}

fn format_duration(seconds: Int) -> Str {
    let s = seconds % 60
    let pad = if s < 10 { "0" } else { "" }
    "${seconds / 60}:${pad}${s}"
}

fn parse_options(argv: List[Str]) -> Result[Options, Str] {
    let mut path: Option[Str] = None
    let mut top = 3
    let mut i = 0
    while i < argv.len() {
        let arg = argv[i]
        if arg == "--top" && i + 1 < argv.len() {
            top = to_int(argv[i + 1]).ok_or("--top needs a number")?
            i += 2
        } else if arg.starts_with("-") || path.is_some() {
            return Err("unexpected argument `${arg}`")
        } else {
            path = Some(arg)
            i += 1
        }
    }
    Ok(Options { path: path.ok_or("missing <file>")?, top: top })
}

fn usage(reason: Str) -> Options uses io, env {
    eprint("usage: playlist <file> [--top N]: ${reason}")
    exit(2)
}

fn report(options: Options) -> Result[List[Str], Str] uses fs {
    let text = read_file(options.path).map_err(fn(e) { "cannot read: ${e}" })?
    let tracks = parse_playlist(text).map_err(describe)?
    let rows = time_per_artist(tracks).take(options.top)
    Ok(rows.map(fn(r) { "${r.artist} ${format_duration(r.seconds)}" }))
}

fn main() -> Result[Unit, Str] uses io, env, fs {
    let options = match parse_options(args()) {
        Ok(o) => o,
        Err(reason) => usage(reason),
    }
    for line in report(options)? {
        print(line)
    }
    Ok(())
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
    assert describe(MissingField(2)) == "line 2: expected `title - artist - m:ss`"
    assert format_duration(65) == "1:05"
    assert parse_options(["--top", "2", "list.txt"]) == Ok(Options { path: "list.txt", top: 2 })
    assert parse_options(["a", "b"]) == Err("unexpected argument `b`")
}
```

## 13. Patterns for stateful programs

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
  `m[k] = v` adds or replaces.
- **Nested scopes** (`Scopes`): a stack of maps; push a frame on entry and `take(len - 1)` on exit; look up from the
  innermost frame; change a frame in place with `s.frames[i][name] = value`.
- **Update one record in a list** (`set_qty`): find its index and assign the field: `items[i].qty = qty`.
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
        Open(account) => bank.balances[account] = 0,
        Deposit { account, amount } => {
            let old = balance_of(bank, account)?
            bank.balances[account] = old + amount
        }
        Withdraw { account, amount } => {
            let old = balance_of(bank, account)?
            if old < amount {
                return Err(Insufficient { account: account, needed: amount - old })
            }
            bank.balances[account] = old - amount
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
    s.frames[s.frames.len() - 1][name] = value
}

fn assign(s: mut Scopes, name: Str, value: Int) -> Result[Unit, Str] {
    let mut i = s.frames.len() - 1
    while i >= 0 {
        if s.frames[i].has_key(name) {
            s.frames[i][name] = value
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

fn set_qty(items: mut List[Item], name: Str, qty: Int) -> Unit {
    for entry in items.enumerate() {
        if entry.item.name == name {
            items[entry.index].qty = qty
        }
    }
}

fn qty_by_initial(items: List[Item]) -> Map[Str, Int] {
    let mut totals: Map[Str, Int] = empty_map()
    for i in items {
        let key = i.name.slice(0, 1)
        totals[key] = totals.get(key).unwrap_or(0) + i.qty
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
        seen[i.name] = true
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
    let mut stock = items
    set_qty(mut stock, "bean", 9)
    assert stock[2].qty == 9 && items[2].qty == 1
    assert qty_by_initial(items).get("a") == Some(5)
    assert validate_all(items + [Item { name: "bean", qty: 1 }]) == Err("duplicate item `bean`")
    assert eval(Add(Num(1), Div(Num(6), Num(2)))) == Ok(4)
    assert eval(Div(Num(1), Num(0))) == Err("division by zero")
    assert fold_constants(Div(Add(Num(1), Num(2)), Num(3))) == Div(Num(3), Num(3))
}
```
