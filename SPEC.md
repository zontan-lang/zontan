# Zontan v0 Specification

Zontan is a small, statically typed, general-purpose language designed to be written by AI agents.

Source files use the extension `.zt`. This document is the core of the language. `zontan doc` lists the other topics
and `zontan doc <topic>` prints one (`zontan doc <name>` one function or type): each standard module in full, the
exact semantics of the prelude, `Bytes`, tooling, the grammar, patterns for stateful code, and whole programs to copy
for common shapes (`cli`, `stdin`, `http-client`, `http-server`, `parallel`, `web-page`). A feature described in
neither does not exist.

## 1. Files and modules

- One file is one module. The first line is `module <name>`; the name equals the file name without `.zt`
  (`main.zt` starts with `module main`).
- Imports name every item explicitly. Wildcards do not exist.
  ```
  import std.fs (read_file, FsError)
  import billing (Invoice, total)
  ```
  `import billing (...)` loads `billing.zt` from the importing file's directory, and `import shapes.area (...)` loads
  `shapes/area.zt` from it: every name before the last is a directory. A module imports from its own directory and
  the directories below it, never from above, so a directory of modules can be copied into any program. A path that
  starts with `std` is a standard module (§9). Modules cannot import each other in a cycle.
- `a as b` in an import list binds the item under the local name `b` instead of `a`, for two modules that export the
  same name: `import csv (parse as parse_csv)`. `b` keeps the case of `a`; `a` is then unbound in this module.
  Variants of an aliased enum keep their names, and diagnostics name items as declared. `as` is a word only inside an
  import list (`fn as(x: Int)` is a valid function).
- Importing an enum also imports its variants; a variant cannot be imported on its own. A module that imports an
  enum cannot declare one of its variant names again (`NotFound` beside an imported `FsError`).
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
    (`0xffff_ffff_ffff_ffff` is `-1`). The smallest `Int` is `-9223372036854775808`; its digits alone do not fit.
  - `Float`: `3.14`, `0.5` (digits are required on both sides of `.`), and with an exponent `1e9`, `2.5e-3`,
    `6.02E+23` (always a `Float`; write an `Int` as `1_000_000_000`).
  - `Bool`: `true`, `false`.
  - `Str`: `"text"`. Escapes are `\n \t \r \\ \" \$`, `\xNN` for an ASCII byte 00-7f (`\x1b` is ESC) and `\u{N}` for
    a character by its code point in one to six hex digits (`\u{e9}`, `\u{1F600}`); a surrogate D800-DFFF or a code
    point above 10FFFF is an error, so a `Str` stays UTF-8; raw bytes go in `Bytes`. Interpolation is
    `"total: ${price * qty}"`, and an interpolated expression may contain string literals: `"[${xs.join(", ")}]"`.
    `{` and `}` are plain characters (`"{}"` is a two-character string); only `${` starts interpolation, and `\${`
    is a literal `${`. Interpolating an integer literal (`"${1}"`) is an error: write `1`, or `$1` for a std.regex
    group. Strings cannot span lines. `{name}` where `name` is a local variable in scope is an error (a missing
    `$`); write `"{" + "name}"` to keep that text.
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
  `Task`, `Shared`) and streams (`Lines`, `Chunks`) are the exception: a copy names the same open file, connection,
  task, shared state or stream, so reading, writing, closing or changing through one copy is seen through every copy.
  A `Shared` is changed only by a pure step function (`zontan doc std.task`), so no alias of its value is visible.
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
  call `first(xs)`, never `first[Int](xs)`. A generic function may not reach itself with a type argument that
  grows (`deep[T]` calling `deep([x])` with `List[T]`): every copy would need a bigger one (E0253). A type
  parameter stands for any type. An operation that only some types have (`==`, `"${x}"`, `to_str`, `contains`,
  `spawn`, `share`) may be used on a value of a type parameter: each call is then checked with the type it passes,
  and the diagnostic at the call names the operation and where it is.
- The signature, each contract and the body's `{` may sit on separate lines.
- `let` bindings are immutable; `let mut` bindings can be reassigned. Local type annotations are optional:
  `let x: Int = 1`; a binding whose type the function never settles (`let m = empty_map()` only printed) needs one.
- **Shadowing is allowed.** A `let`, parameter, loop variable or pattern binding may reuse the name of a variable in
  scope; the new binding hides the old one until the end of its block: `let line = line.trim()`. One case is an
  error: a `let` in an inner block that reuses the name of a `let mut` variable or `mut` parameter of the same type
  (`let total = total + x` in a loop would leave the outer `total` unchanged); assign it (`total += x`) or rename.
  A local may reuse the name of a module-level or prelude function (`let total = total(xs)`, `let max = 7`); a call
  `total(ys)` still reaches the function unless the local itself holds a function.
- Constants need a type and a value that can be computed at compile time: literals, other constants, operators, and
  lists, structs and enum variants built from those (`const PORTS: List[Int] = [80, 443]`,
  `const ORIGIN: Point = Point { x: 0, y: 0 }`). Each use is a fresh value, like a literal written there. An `Int`
  constant that overflows or divides by zero is an error, and so is a constant that depends on its own value.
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
  Patterns are `Int`, `Float` (by `==`: `0.0` matches `-0.0`, NaN matches none), `Str`, `Bytes` and `Bool`
  literals, `_`, a name binding, `Some(p)`, `None`, `Ok(p)`, `Err(p)`,
  `Variant(p, ...)`, record patterns `Variant { field, field: p }` and `Struct { field, field: p }` (list every field,
  or end with `..` to skip the rest) and list patterns `[]`, `[a, b]` (exactly two items), `[first, ..rest]`. Patterns nest:
  `Some(Token { kind: Word(w), .. }) => w`. A guard is written `n if n > 0 => ...`; guarded arms do not count towards
  exhaustiveness. An arm that can never run is an error (E0252): one after `_` or a binding, or one that repeats an
  earlier unguarded pattern. Constants are not patterns: bind a name and compare in a guard. The `,` after an arm whose body is a
  block is optional. Match on a string directly: `match op { "+" => a + b, "-" => a - b, _ => unreachable("op") }`.
  An arm body may also be a statement such as `return`, `break`, `continue`, `assert` or an assignment:
  `None => return Err("empty"),`, `Ok(v) => total += v,`.
- Loops are statements: `for x in xs { }`, `for i in range(0, n) { }`, `while cond { }`, plus `break` and `continue`.
  `for` over a `Map` yields `MapEntry[K, V]` values with the fields `key` and `value`. `for` over a `Lines` stream yields
  each line as a `Str` (`for line in read_lines(path)? { }`); a stream is a position in its input, so a second loop
  over it (or over a copy) continues where the first one stopped.
- Assignment: `x = e`, `x += e`, `x -= e`, `x *= e`, `x /= e`, `x %= e` (Int only), `p.field = e` and item assignment: `xs[i] = e` replaces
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

Expressions nest at most 256 levels deep and a chain of 1,000 operators, method calls or `else if` arms compiles;
past that the compiler reports E0121 (split the expression with `let`).

## 6. Errors

- Recoverable errors are values of type `Result[T, E]`. There are no exceptions.
- `e?` unwraps `Ok(v)` to `v`, or returns `Err(err)` from the enclosing function. The error type must match the
  enclosing function's error type exactly. `?` also works on `Option` inside a function that returns `Option`.
- Convert an error type explicitly: `read_file(p).map_err(fn(e) { Io(e) })?`. Turn an `Option` into a `Result` with
  `ok_or`: `let price = prices.get(name).ok_or(UnknownItem(name))?`.
- Unrecoverable errors **abort** the program with the source location: an out-of-bounds index, integer overflow
  (including `abs`, `sum` and `to_int` of a `Float` that is NaN, infinite or out of range), `Int` division or `%` by
  zero, a failed `assert`, `requires` or `ensures`, a call to `unreachable("reason")`, an out-of-range `slice`, `split`
  with an empty separator, a shift amount outside `0..=63`, more than 10,000 nested calls (self tail calls do not nest, §11; `==` and `to_str` on a value nested that deep count as calls), or deep calls with large frames that need more stack than a task has.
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

- The effects are `io` (stdin/stdout), `fs`, `net`, `time`, `rand`, `env`, `task`, `process`, `web` (a web
  page's own browser calls, `std.web`), `js` (sending texts to the page's script and `listen_js`), `desktop` and `keys` (`std.desktop`), `smc`
  (`std.smc`).
- A function may only call functions whose effects are all in its own `uses` list. A `pub` function without `uses`
  is pure; `pub` functions, `main` and tests must declare every effect they use. A private function may leave out
  `uses` (or list only some effects): its effects are inferred from its body, and its callers need them.
- A lambda may use the effects of the function it appears in. Naming a function as a value (`xs.map(load)`) needs
  its effects too; calling a function-typed parameter does not. The one exception is the step of a `Shared`
  (`zontan doc std.task`): it may use no effect.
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
`contains`, `unwrap_or`, `and_then`, `to_int`, `to_float`); the type of the first argument picks one. A standard module's versions may also
differ in their number of parameters (`gzip(data)`, `gzip(data, level)`): a call picks by the number of arguments, then by the first
argument's type. User functions cannot overload anything. `zontan doc prelude` gives the exact semantics of every function.

| Group | Functions |
|---|---|
| Option | `unwrap_or(o, default)`, `ok_or(o, err) -> Result`, `is_some(o)`, `is_none(o)` |
| Result | `map_err(r, f)`, `unwrap_or(r, default)`, `is_ok(r)`, `is_err(r)` |
| Option and Result | `map(x, f)`, `and_then(x, f)` |
| List | `len`, `get(xs, i) -> Option[T]`, `push(xs, x)`, `concat(a, b)`, `map`, `filter`, `fold(xs, init, f)`, `sum`, `any`, `all`, `find -> Option[T]`, `contains`, `take(xs, n)`, `drop(xs, n)`, `slice(xs, start, end)`, `last(xs) -> Option[T]`, `reverse`, `sort` (Int/Float/Str/Bytes lists), `sort_by(xs, less: fn(T, T) -> Bool)` (stable), `enumerate(xs) -> List[Indexed[T]]` (fields `index`, `item`), `range(start, end) -> List[Int]` (end-exclusive) |
| Map | `empty_map()`, `get(m, k) -> Option[V]`, `insert(m, k, v)`, `remove(m, k)`, `has_key`, `keys`, `values`, `entries(m) -> List[MapEntry[K, V]]`, `len` |
| Str | `len` (in characters), `chars(s) -> List[Str]`, `split(s, sep)`, `join(xs, sep)`, `trim`, `lower`, `upper`, `contains`, `starts_with`, `ends_with`, `replace(s, from, to)`, `slice(s, start, end)` (character indices, end-exclusive), `index_of(s, part) -> Option[Int]` (character index), `pad_left(s, width, fill)`, `pad_right` (fill is one character), `is_alpha(c)`, `is_digit(c)`, `is_space(c)` (ASCII, single character), `byte_len`, `byte_at`, `byte_slice` |
| Conversion | `to_str(x)`, `to_int(s: Str) -> Option[Int]`, `to_int(f: Float) -> Int` (truncates), `to_float(i: Int) -> Float`, `to_float(s: Str) -> Option[Float]`, `float_bits(x: Float) -> Int`, `to_fixed(x: Float, digits: Int) -> Str` (digits after the point, `0..=20`) |
| Math | `abs` (Int, Float), `min`, `max` (Int, Float, Str, Bytes; `Float` by total order, as `sort`), `sqrt`, `floor`, `ceil`, `round` (Float to Float), `pow(base: Float, exp: Float)`, `exp`, `log` (natural), `sin`, `cos`, `atan2(y, x)`, `sum` (List of Int or Float), constant `PI` |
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
| `std.io` | `print(s: Str)`, `eprint(s: Str)` (stderr), `read_line() -> Option[Str]`, `read_lines() -> Lines`, `read_all() -> Str`, `read_chunks()`, `print_bytes(b)`; keys: `raw_mode(on) -> Result[Unit, Str]` (restored on every way out), `read_key() -> Key`, `read_key_within(millis) -> Option[Key]`, `terminal_size() -> Option[TerminalSize]` | `io` |
| `std.fs` | `read_file(path) -> Result[Str, FsError]`, `read_lines(path)`, `write_file(path, text)`, `create(path) -> Result[File, FsError]`, `write`, `close`, `append_file`, `list_dir(path)`, `make_dir`, `remove_file`, `remove_dir`, `rename(from, to)`, `stat(path) -> Result[FileInfo, FsError]`, `lstat`, `set_mode(path, mode)`, `set_modified(path, nanos)`, `symlink(target, path)`, `read_link(path) -> Result[Str, FsError]`, `read_bytes`, `write_bytes`, `read_chunks`; pages: `open(path) -> Result[File, FsError]`, `read_at(file, offset, count) -> Result[Bytes, FsError]`, `write_at(file, offset, data)`, `size(file)`, `truncate(file, size)`, `sync(file)`, `sync_dir(path)`, `try_lock(file) -> Result[Bool, FsError]`, `try_lock_shared`, `unlock` (locks also take `offset, length`) (each returns `Result[_, FsError]`), `exists(path)`, `is_dir(path) -> Bool`, `enum FsError { NotFound, PermissionDenied, Other }` | `fs` |
| `std.env` | `args() -> List[Str]` (without the program name), `exit(code: Int)` (fits any type, like `unreachable`), `getenv(name) -> Option[Str]`, `wait_signal(signals) -> Signal`, `wait_signal_within(signals, millis) -> Option[Signal]`, `enum Signal { Interrupt, Terminate, Hangup, User1, User2 }` | `env` |
| `std.time` | `now_nanos() -> Int`, `monotonic_nanos() -> Int`, `sleep_millis(ms: Int)`; UTC civil time and RFC 3339 (no effect): `utc(nanos) -> DateTime`, `to_nanos(time) -> Int`, `weekday(time) -> Weekday`, `format_rfc3339(nanos) -> Str`, `parse_rfc3339(text) -> Result[Int, Str]` | `time` (clock and sleep only) |
| `std.rand` | `random_int(low, high) -> Int`, `random_float() -> Float`, `seed_random(seed)` | `rand` |
| `std.net` | TCP `listen(host, port)`, `accept`, `connect(host, port)`, `read`, `write`, `set_timeout(conn, millis)`, `close`; TLS 1.2 and 1.3 `connect_tls(host, port)`, `start_tls(conn, host)`, `set_ca_certs(pem)`; HTTP `http_get(url) -> Result[HttpResponse, NetError]` (`http://` or `https://`), `http_post`, `http_request`, `read_request`, `write_response`, `serve`; `http_follow(url)` (a GET that follows redirects) `-> Result[Followed[HttpResponse], NetError]`; `HttpResponse`, `HttpRequest`, `enum NetError`; binary bodies: `http_get_bytes` and a `_bytes` twin of every HTTP function with a body (`HttpResponseBytes`, `HttpRequestBytes`); UDP `udp_bind`, `udp_connect`, `send`, `send_to`, `receive_from -> Datagram`, `UdpSocket`; unix sockets `connect_unix(path)`, `listen_unix(path)` | `net` |
| `std.task` | `spawn(work: fn() -> T) -> Task[T]`, `wait(task) -> Result[T, Str]`, `stop(task)`; shared state: `share(value) -> Shared[S]`, `inspect(shared, read)`, `change(shared, step) -> R` with `Change { state, reply }`, `wait_until(shared, step) -> R`, `wait_within(shared, millis, step) -> Option[R]`, `made_here(shared) -> Bool` (true in the task that called `share`) | `task` |
| `std.process` | `run(program, args) -> Result[Output, Str]` (`Err` only when it did not start), `command(program, args)` + fields `dir`, `env`, `stdin`, `timeout_millis`, `show_output`, then `run(cmd)`; `Output { status, stdout, stderr, timed_out }`; a running child: `start(cmd)`, `start_with_input(cmd) -> Result[Child, Str]`, `next_event(child) -> ChildEvent` (`Stdout(line)`, `Stderr(line)`, `Exited(status)`), `next_event_within`, `write`, `close_input`, `wait(child) -> Output`, `stop`, `send_signal` | `process` |
| `std.crypto` | `sha256(x) -> Bytes` (x is Bytes, Str or Chunks; also md5, sha1, sha384, sha512), `hmac_sha256(key, message)` (also hmac_sha1/384/512), `pbkdf2_sha256(password, salt, iterations, length)`, `hex(b)`, `from_hex(s) -> Result[Bytes, Str]`, `base64`, `base64_url`, `from_base64`, `constant_time_equal(a, b)`, `random_bytes(n)`, `aes_gcm_seal(key, plaintext, aad) -> Bytes` (nonce + ciphertext + tag), `aes_gcm_open(key, sealed, aad) -> Option[Bytes]`, `aes_gcm_seal_with_nonce(key, nonce, plaintext, aad)` (also `chacha20_poly1305_*`) | none (`random_bytes`, `aes_gcm_seal`, `chacha20_poly1305_seal`: `rand`) |
| `std.json` | `parse_json(text) -> Result[Json, Str]`, `json_text(value) -> Str`, `json_pretty` (keys sorted; `json_text_ordered(value, keys)` and `json_pretty_ordered` put `keys` first), `field(value, key) -> Option[Json]`, `item(value, index)`, `as_int`, `as_str`, `as_list`, `as_map`, `as_bool`, `as_float` (each returns `Option`), `is_null`, `enum Json { JsonNull, JsonBool, JsonInt, JsonFloat, JsonStr, JsonList, JsonMap }` | none |
| `std.unicode` | `code_point(c) -> Int`, `code_point_at(s, byte_index) -> Int`, `from_code_point(code) -> Option[Str]`; no character classes or case mapping beyond ASCII | none |
| `std.text` | `byte_index_of(s, part, from) -> Option[Int]` (byte offset of the first `part` at or after byte `from`; `(s, part, from, to)` ends the search at `to`; a range outside `s` aborts; `s` and `part` are both `Str` or both `Bytes`), `byte_index_of_any(s, set, from)` (the first byte that is one of the ASCII characters of `set`; also `(s, set, from, to)`) | none |
| `std.path` | `clean_path(path) -> Str`, `join_path(base, part) -> Str` (`part` never replaces `base`), `base_name`, `dir_name`, `extension` (with the dot; `""` for `.bashrc`), `relative_path(from, to) -> Option[Str]`, `is_absolute(path) -> Bool`, `join_under(root, untrusted) -> Option[Str]` (`None` for a name that leaves the root or holds NUL); by text, every path returned clean and never empty | none |
| `std.url` | `parse_url(text) -> Result[Url, Str]` (`Url { scheme, user_info, host, port, path, query, fragment }`, parts as written; scheme and host lower case, port defaulted, spaces and non-ASCII encoded), `resolve_url(base, reference) -> Result[Str, Str]` (RFC 3986 §5.2), `encode_component(text) -> Str`, `decode_component(text) -> Result[Str, Str]`, `query_pairs(query) -> Result[List[MapEntry[Str, Str]], Str]`, `query_text(pairs) -> Str`, `query_value(query, name) -> Option[Str]`; no IDNA | none |
| `std.flags` | `parse_flags(program, spec) -> Flags` over `args()` (`--help` exits 0, a usage error exits 2), `parse_flags_from(program, spec, argv) -> Result[Flags, Str]`; spec items `str_flag(name, default, help)`, `int_flag`, `bool_flag`, `list_flag`, `arg`, `arg_list`, `subcommand(name, help, spec)`, `.short(letter)`; read `f.strs[name]`, `f.ints`, `f.bools`, `f.lists`, `f.command`; `usage_error(f, reason)` | `io`, `env` (`parse_flags`, `usage_error`) |
| `std.regex` | `regex(pattern) -> Regex` (a bad pattern aborts), `compile_regex(pattern) -> Result[Regex, Str]`; `re.is_match(text)`, `find_first -> Option[Match]`, `find_all -> List[Match]`, `replace_first(text, template)`, `replace_all`, `replace_all_with(text, fn(Match) -> Str)`, `split_text`, `escape_regex(text)`; RE2 syntax, linear time; templates `$1`, `$<name>`, `$$`; `Match { text, byte_start, byte_end, groups, named }`; `Regex` is opaque (no text form, no `==`); patterns double backslashes: `"\\d+"` | none |
| `std.csv` | `parse_csv(text) -> Result[List[List[Str]], Str]` (RFC 4180, strict quotes, a leading BOM and blank lines skipped, ragged rows kept), `csv_text(rows) -> Str` (quotes only where needed, no line end after the last record), `parse_csv_with(text, separator)`, `csv_text_with(rows, separator)`, `column_index(header, name) -> Option[Int]` | none |
| `std.compress` | `gzip(x) -> Bytes` (x is Bytes, Str or Chunks; a second argument `level` 0..=9, default 6; also `zlib_compress`, `deflate` for raw RFC 1951), `gunzip(x) -> Result[Bytes, Str]` (x is Bytes or Chunks; a second argument `limit` in output bytes, default 1 GiB; also `zlib_decompress`, `inflate`), `crc32(x) -> Int`, `adler32(x) -> Int`; output depends only on input and level; on wasm only `crc32` and `adler32` | none |
| `std.archive` | `zip(entries) -> Result[Bytes, Str]` (a second argument `level` 0..=9, default 6), `unzip(data) -> Result[List[ArchiveEntry], Str]` (a second argument `limit` in decompressed bytes, default 1 GiB), `tar(entries)`, `untar(data)`, `file_entry(name, data)`, `dir_entry(name)`, `link_entry(name, target)`, `struct ArchiveEntry { name, data, mode, modified_nanos, is_dir, link_target }`; on files: `list_archive(path) -> Result[List[EntryInfo], Str]`, `extract_archive(path or entries, dir)`, `create_archive(path, dir)` (a third argument `names`); format found by content on reading, by the name (`.zip`, `.tar`, `.tar.gz`, `.tgz`) on writing; names `..`, absolute, NUL are an `Err`, extraction stays beneath `dir`; on wasm only `tar`, `untar` and `file_entry` | `fs` for the path layer |
| `std.web` | Pages in the Elm architecture: `app(step(model), update, view)`, `el(tag, attrs, children)`, `text`, `lazy(view, arg)`, `attr`, `flag`, `key`, `on_click`, `on_input`, `on_submit`, `on`, `map_msg`, `to_html`, `listen`; commands `fetch`, `fetch_with`, `after`, `focus`, `send_js`; `listen_js`; `load_item`, `save_item`, `path`, `go`, `set_title`; `start(app)` (`run` plays an event script from stdin); `Html`, `Attr`, `Cmd`, `App`, `Page` are opaque; test driver `open(app)`, `click(page, selector)`, `input`, `submit`, `fire`, `respond`, `advance`, `message_js`, `sent_js`, `html(page)`, `text_of`, `page.model` | `web`; `fetch` `net`, `after` `time`, `send_js` and `listen_js` `js` |
| `std.smc` | `read_smc_key(key) -> Result[Bytes, SmcError]` (`key` four printable ASCII bytes, the result exactly the key's size), `write_smc_key(key, data) -> Result[Unit, SmcError]` (`data` of the key's size, root), `enum SmcError { SmcUnavailable, NoSuchKey, BadKey, WrongSize(Int), TooLarge(Int), NotGranted, NeedsRoot, SmcRefused(Int), SystemRefused(Int) }`; `SmcUnavailable` on every target but `macos-arm64` | `smc` |

- `print` writes the text and a newline. A write to standard output that fails ends the program: it prints
  `error: stdout: <reason>` to stderr and exits with code `1`, whatever the program's own outcome; when the reader of a
  pipe has gone it ends without a message, with code `141`. A failed write to stderr is ignored. `read_line()`, `read_lines()` and `read_all()` share one buffer over
  standard input. A line ends at `\n` (a `\r` before it is dropped); the last line need not end with `\n`; empty
  input has no lines.
- File paths are relative to the working directory. `exit(code)` ends the program at once (stdout is flushed).

## 10. Tooling

| Command | Meaning |
|---|---|
| `zontan check <file> [--json] [--fix]` | Parse and type-check; `--fix` also applies every `fix` to the file |
| `zontan test <file> [--json] [--no-opt]` | Run `test` blocks; output lists only the failures, then a count |
| `zontan run <file> [args...]` | Run `main`; `args()` returns `args` |
| `zontan build <file> [-o <out>]` | Compile `main` to a static native executable for this host; `--target web` builds a page (`-o <name>.html`, one self-contained file, the default `<stem>.html`; or `-o <name>.js` plus `<name>.wasm`) |
| `zontan doc [<topic> [<name>\|--short]\|<name>]` | List the documentation topics, print one, one item, or a topic's signatures |

`run`, `test` and `build` take a run policy before the file (`--sandbox`, `--allow-read=<paths>`, ...; `zontan doc
tooling`): a call outside it fails with its usual error, whose text names the flag to add.

`zontan run` and the built program call `main`: if it returns `Err(message)`, they print `error: message` to stderr
and exit with code `1`; an abort prints its location, message and call sites to stderr and exits with `1`; `exit(code)`
exits with `code`. `zontan test` and `zontan run` first check the file and its imports and run nothing if there are
diagnostics. Exit codes of the commands: `0` ok, `1` diagnostics, test failures or an abort, `2` usage error.

Write the whole draft, run `zontan check <file> --fix`, then fix by hand only what is left. Every diagnostic cites the
section of this document that states the rule, e.g. `(§5)`; `--json` prints one object with `code`, `message`,
`start`, `end` and, when a mechanical fix exists, `fix` (`zontan doc tooling`). Format (a convention, never a diagnostic): 4-space indentation,
one statement per line, a trailing comma in multi-line lists, at most 100 columns per line.

## 11. Cost model

Write `xs = xs.push(x)`, `m = m.insert(k, v)`, `xs[i] = e`, `s = s + t` and `state = step(state, event)`: none of
them copies, so building or updating a collection in a loop is linear. A copy happens only when the old value is still used
afterwards. Passing `mut p` copies nothing either. A map value read
and written back under the same key is updated in place too, also through a struct: `m[k] = m[k].push(x)`,
`m = m.insert(k, m.get(k).unwrap_or([]).push(x))`.

A function that calls itself in tail position (the value of its body, of a `return`, or of a branch in tail position)
runs in constant stack space. A call under `?`, an operator or a constructor is not in tail position, and a function
with an `ensures` contract has no tail calls.

A step of a `Shared` (`change`, `inspect`, `wait_until`) costs the size of what it captures and returns, not the size of
the state; `state = step(state)` inside it changes the state in place as everywhere else.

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
