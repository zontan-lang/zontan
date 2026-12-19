# Names by type: a function chosen by its first argument, a variant chosen by the expected type

Status: APPROVED by the user 2026-12-10 (the eleven items of §8). Nothing is built. Branch `rust-features` (from
main c0815ae2); the probes ran with the compiler of c0815ae2 on macOS arm64. The user approved the direction on
2026-12-10 ("names belong to the type", taken from Rust's `impl` namespaces and `Enum::Variant`, in Zontan's form
and with no new syntax); this note is the design. [direction](../direction.md) §6.4 already names both halves as
additive ways out that were never ordered. Reviewed twice by a separate agent; the findings are worked in, and
the decisions that changed because of them are marked in §8.

The question: every top-level name of a module is unique and may not be a prelude name, so a library cannot call
its own map's lookup `get`, two enums cannot both have a variant `Num`, a variant cannot be named `Int`, and a
library cannot give its type a text of its own. What is the smallest rule that lets a name belong to the type it is
about?

## Decisions at a glance

| Question | Decision |
|---|---|
| Syntax | None. No `impl`, no `Tok::Num`, no `Tok.Num` |
| Functions | Functions may share a name when their first parameters have different types. The first argument's type picks one, as it already does for `len` and `get` in the prelude (SPEC §9) |
| A name std has (the prelude's, or one imported from a standard module) | A program's version takes a first parameter of a struct or enum declared outside std. So std and a program can never meet on one type, and std stays free to gain versions on its own and on built-in types |
| What stays an error | Two versions on the same type (E0203), a version whose first parameter is a type parameter, a function without parameters, versions that differ only in their number of parameters, a std name on a built-in type (`fn get(url: Str)`) |
| Variants | A variant name belongs to its enum. Two enums may share one, and a variant may be named like a type (`Int(Int)`, `Circle(Circle)`). A shared name means the variant of the type expected where it stands: the matched value in a pattern, the annotation, parameter, field or return type in an expression |
| Nothing expected | E0225 at the name, asking for a type. No tie-break |
| `Some`, `None`, `Ok`, `Err` | Stay reserved (E0203). An enum with its own `Err` would turn a forgotten `Ok(..)` into a program that compiles with another meaning (§2.2) |
| A type's own text | `fn to_str(x: T) -> Str`, declared in the module that declares `T`, is the text of a `T` value itself in every module: `to_str(x)` and `"${x}"`. Inside another value, and in assert and contract reports, the text stays Zontan syntax, which is the rule a `Str` already follows |
| std | No name changes (`JsonNull`, `NetOther` stay: a rename breaks programs). std's existing types never get a `to_str` of their own, because that would change what programs print today |
| What it is expected to buy | Shorter names in programs and libraries, and a type's text under the name every writer already uses. Not less thinking: the ablation of 2026-11-23 says so (§1). Two recorded check rounds |
| When | Not in 0.3. After `v0.3.0`, beside stage P1 of [private-fields](private-fields.md) and B2 of [generic-bounds](generic-bounds.md) |

## 1. What has to be explained

Counts made for this note on 2026-12-10: the 545 Zontan episodes in `bench/results/*.jsonl`, their 561 distinct
program texts, and the 1,112 Zontan files of the repository outside `tests/errors`. Program counts come from
regular expressions over the text, not from the compiler.

- **Writers rehearse the name rule more than any other.** [bench/README](../../bench/README.md) ("Which rule costs
  the most?", 40 episodes read by hand): 47 paragraphs in 23 episodes are about names, against 14 for the next
  rule. 22 of them are a function against a prelude function, 12 a variant shared by two enums (`Num` in `Tok` and
  `Expr`), 9 a variant or type named `Bool`, `Int`, `Err`, `Ok` or `Result`. In one run of 012 the name check
  triggered a second draft of the whole file.
- **The rehearsal works for variants and shows in the names.** No recorded episode has an E0203 for a variant
  shared by two enums. Instead, of the 78 agent programs with two or more enums, 34 carry an enum whose every
  variant starts with the enum's initial or name (`Tok`: `TNum`, `TPlus`, ... in 19 programs; `Val`: `V...` in 14;
  `Expr`: `E...` in 7), and 22 hold a pair such as `Tok.TNum` beside `Expr.Num`. By task: 012 (12 of its 25
  programs), 014 (9 of 10), 006 (6), 028 (4 of 15), 015 (3).
- **Half of those prefixes dodge a type name, not another variant.** In 15 of the 34 programs the bare name is a
  type: `Val` with `VInt`, `VBool` in 9, `Stmt` with `SExpr` beside `enum Expr` in 5, `Expr` with `EBool` in 4.
  The repository's example is the same kind (`ExprKind.EInt`, `EFloat`, `EStr`, `EList` beside `PatternKind.PInt`,
  ...), six of std's seven `Json...` variants are built-in type names (`JsonBool`, `JsonInt`, `JsonFloat`,
  `JsonStr`, `JsonList`, `JsonMap`), and the toml pilot met it as T3: `enum Toml { TomlTable(TomlTable) }` beside
  `struct TomlTable` is E0203 ([pilot-library](pilot-library.md) §13). Sharing between enums alone would leave
  these prefixes in place.
- **A library is where a prelude name on an own type is missed.** Pilot point T5: `pub fn get[V](m: Ordered[V],
  key: Str)` is E0203, and the library exports `toml_field`, `toml_item`, `toml_str`. In the agent runs 10 of 545
  episodes got "is a prelude name": `Entry` in 4 (answered by the rename to `MapEntry`), `get` in 4 and `is_err`
  in 2. The final programs of the four `get` episodes (all task 021) have `fn fetch_url(url: Str)` or
  `fn fetch_get(url: Str)` at the diagnosed position, so that clash was `fn get(url: Str)`: a prelude name on a
  built-in type, which stays an error here (§2.1 point 3). The two `is_err` episodes (014; final `val_is_err(v:
  Val)`, `has_err(v: Val)`) are the ones this note would have saved. The draft source is not recorded; the
  position in the final program is what matches. The other 29 episodes with E0203 are a variant imported beside
  its enum, which is E0205 with a `fix` since the fourth review.
- **A library cannot name its type's text.** The toml pilot exports `toml_error_text` (T7). direction §6.4 fixed
  the way out then: `to_str`, chosen by the type of its first argument, never an ordinary name. The agent programs
  hold 38 functions named `show` and 4 named `display` that take one value of a type of the program and return a
  `Str`. In a single-file program that costs nothing. It costs an importer, who must learn the name a library
  picked.
- **Functions of a program that differ only by their type's name are rare.** 10 of 561 agent programs (nine of
  them a `..._json` pair) and 16 of 1,112 repository files. §2.1 lets them share a name; it does not rest on them.
- **Shared variant names would stand where a type is expected.** In the 22 programs with a pair like `TNum` and
  `Num`, none of the 384 uses of those variants stands in a `let` without annotation, a `match` head, a left
  operand, an interpolation or a receiver (regular expressions, read by sample). The idioms of SPEC §6 are the
  exception: of the 150 agent programs with an enum, 12 write `ok_or(Variant(..))?` and 7
  `map_err(fn(e) { Variant(..) })?`, positions that have no expected type today. §2.2 point 3 makes the operand of
  `?` one.
- **Counter-evidence, and it limits the claim.** The names ablation ([goals](../goals.md), "Thinking gap, names
  ablation", 2026-11-23): a SPEC that allowed reused prelude, built-in and variant names left drafting before the
  first check at 40.0 paragraphs per episode (41.7 before) and thinking at 15,668 tokens (15,560). All six
  episodes of 012 and 014 still drafted twice. So this note does not promise less thinking. What it can deliver:
  the prefixes gone from enums, library functions named after what they do, and a type's text under `to_str`.

Today, on c0815ae2:

```
fn len(s: Stack) -> Int             error[E0203]: `len` is a prelude name; choose another name such as `len_of` and rename its calls (§9)
fn area(c: Circle), fn area(r: Rect)   error[E0203]: `area` is already declared in this module (§1)
import std.fs (File, write) + fn write(l: Log, ..)   error[E0203]: `write` is already declared in this module (§1)
enum Tok { Num(Int) }, enum Expr { Num(Int) }   error[E0203]: `Num` is already declared in this module (§1)
enum Mine { Other } beside an imported FsError   error[E0203]: `Other`, a variant of the imported `FsError`, is already declared in this module ...
enum Value { Int(Int), Str(Str) }   error[E0203]: `Int` is a built-in type name; choose another name (§3)
enum Shape { Circle(Circle) } beside struct Circle   error[E0203]: `Circle` is already declared in this module (§1)
enum Health { Ok, Down }            error[E0203]: `Ok` is a prelude name ...
fn to_str(e: MyErr) -> Str          error[E0203]: `to_str` is a prelude name ...
Tok.Num(1)                          error[E0101]: enum variants are written by their bare name: `Num`, not `Tok.Num` (§1)
Tok::Num(1)                         error[E0101]: `::` paths do not exist ... (with a fix that deletes `Tok::`)
```

Every one of these is an error today. That is what makes the whole note additive.

## 2. The rule

### 2.1 Functions

```
pub struct Ordered[V] { keys: List[Str], values: Map[Str, V] }

pub fn get[V](m: Ordered[V], key: Str) -> Option[V] { m.values.get(key) }
pub fn len[V](m: Ordered[V]) -> Int { m.keys.len() }
fn is_err(v: Val) -> Bool { ... }
```

1. Functions may share a name when the types of their first parameters differ. "Differ" looks at the outer type
   only: `Int`, `Str`, `List`, `Map`, `Option`, a function type, each struct and each enum are different from one
   another; `List[Int]` and `List[Str]` are the same, and so are `Box[Int]` and `Box[Str]`.
2. A call picks by the type of its first argument (SPEC §9, unchanged), and `m.get(k)` is `get(m, k)` (SPEC §5,
   unchanged). The versions may differ in everything else: result, effects, contracts, `pub`, `mut` parameters.
3. A version of a name **std has** takes a first parameter of a struct or enum declared outside std: in the
   program or in a library. "A name std has" is a prelude name, or a name the module imports from a standard
   module. `fn len(xs: List[Item])`, `fn get(url: Str)`, `fn len(f: File)` and `fn print(n: Int)` beside an
   imported `print` stay E0203. A standard module may likewise put a prelude name on a type it declares.
4. Not a version of anything, so E0203 as today:
   - a function whose first parameter is a type parameter (`fn show[T](x: T)`), since it takes every type. The
     prelude has four such names. `abs`, `min` and `max` take a closed list of built-in types (SPEC §9), so a
     program's `min(a: Money, b: Money)` is a version beside them; a call on a value of a type parameter still
     reaches the prelude's. `to_str` takes every type and has its own rule (§2.3).
   - a function without parameters;
   - two functions with the same first type and different numbers of parameters. Versions by count stay what
     they are today, a way for a standard module to give a default (`gzip(data)`, `gzip(data, level)`).
5. Imports. A name in an import list brings every `pub` version the module declares. It joins the versions
   already visible under its local name (the name after `as`, when there is one): the prelude's, the module's
   own, another import's. Two visible versions on the same first type are E0203 at the import, and `as` renames
   one side, as today. So `import toml (Ordered, get)` gives a module the prelude's `get` and the library's.
   Point 3 holds here too, by local name: when one of the versions joined under a name is std's, every other one
   takes a struct or enum declared outside std. `import std.crypto (hex)` beside a library's `hex(n: Int)` stays
   E0203 at the import; `hex as crypto_hex` frees the name.
6. A name with several versions used as a value (`xs.map(len)`) needs the function type expected there, as the
   prelude's shared names do today (E0225 otherwise; write `fn(s) { s.len() }`).
7. A local variable that holds a function is still called first in `f(a)`, and method syntax still never sees
   it (SPEC §5).

Why point 3 covers standard modules too. Today a program cannot declare a function named like one it imports from
std (third probe of §1), so std can add `sha256` on one more type and break nobody; it grows this way
(`byte_index_of` on `Str` or `Bytes`). If a program could write `fn print(n: Int)` beside the imported `print`, a
later std version on `Int` would be E0203 at an import line that compiled. This is the collision direction §6.4
names for the prelude ("a new prelude function on `List` would still collide with a program's function on
`List`"). With point 3 a program's versions sit only on types std cannot name, so "a new version of a name the
prelude already has is not a new name and stays allowed" stays true, for standard modules as well. A program's own
names, and names of libraries, need no such condition: nothing of std can arrive under them without an edit to an
import list.

Two costs, both inside programs that use the rule:

- A call of a name with several versions needs the type of its first argument at that point. With one version
  the checker can learn the argument's type from the call; with two it cannot, and reports E0225 ("annotate
  it"), as it does for `len` today. A module that adds a second `show` can meet this on a call that compiled
  before.
- The same holds across a library release: a library that adds a second version of a name it exports can turn
  an importer's call into E0225. It is loud and arrives when the importer refreshes its copy
  ([subdir-import](subdir-import.md)).

### 2.2 Variants

```
enum Tok { Num(Int), Plus, Minus, End }
enum Expr { Num(Int), Add { left: Expr, right: Expr } }
enum Value { Int(Int), Str(Str), List(List[Value]) }

fn next(p: mut Parser) -> Tok { ... Num(n) ... }         // the result type says Tok
fn parse(p: mut Parser) -> Result[Expr, Str] {
    match p.next() {
        Num(n) => Ok(Num(n)),                             // pattern: Tok; payload of Ok: Expr
        ...
    }
}
```

1. A variant name belongs to its enum. Two enums visible in a module may have a variant of the same name,
   whether the module declares or imports them, and a variant may have the name of a type, built-in or not
   (`Int(Int)`, `Circle(Circle)`). A type name in a type position is always the type. A variant still may not
   share its name with a function or a constant, and `Some`, `None`, `Ok` and `Err` stay reserved (below).
2. In a **pattern**, a shared name is the variant of the type of the matched value.
3. In an **expression**, it is the variant of the type expected there. A type is expected by: the annotation of
   a `let` or constant; the parameter a value is passed to; the field of a struct literal or record variant; the
   declared result of the function, for its last expression and for `return`; the target of an assignment; the
   left operand of `==` and `!=`, for the right one; the item type of a list; a branch of an `if` or arm of a
   `match` whose value is used. For the operand of `?` the function's own result type is a hint, which is new:
   it picks a shared variant in `ok_or(Other(..))?` and `map_err(fn(e) { Other(..) })?` and does nothing else.
   The operand is not checked against it, so no diagnostic of today moves (a wrong error type stays E0229). There
   is no hint in a test, where `?` does not return, and in a lambda only from its own declared result type.
   Through a generic parameter the expected type is what the earlier arguments settled: in `toks.push(Num(1))`
   it is the item type of `toks`.
4. The checker reads a function once, top to bottom and left to right, and "expected" means settled by the time
   it reaches the name. An earlier item settles a list and an earlier branch settles an `if` or `match`:
   `[tok, Num(1)]` compiles and `[Num(1), tok]` does not. Both orders are pinned by tests.
5. A name that only one visible enum has means that variant, as today, expected type or not, also when a type
   has the name: `Name(..)` and a bare `Name` are never a type (`Int(3)`, a unit variant `Circle` beside
   `struct Circle`). Only `Name { .. }` can be a struct or a record variant; with one candidate it is that one,
   with several the expected type picks. "A type" includes the prelude's (`Option`, `Result`, `MapEntry`,
   `Indexed`, `Lines`, `Chunks`).
6. A shared name where no type is settled is E0225. The cases: `let x = Num(1)`; `let mut out = []` followed by
   `out = out.push(Num(1))` (write `let mut out: List[Tok] = []`); a lambda whose result goes to an open type
   parameter, `xs.map(fn(n) { Num(n) })` (write `fn(n) -> Tok { Num(n) }` or give the `let` a type); a pattern on
   a value whose type is not settled (`fn(x) { match x { Num(n) => .. } }`: annotate `x`); the receiver of a
   method call, an interpolation, the left operand of `==`, a `match` head, `for x in [Num(1)]`. SPEC §4 already
   asks for an annotation where a function never settles a type; this asks for it one step earlier.
7. A record variant follows the same rule, and so does a variant used as a function (`xs.map(Num)`).
8. An import still brings every variant of its enum. The sentence "a module that imports an enum cannot declare
   one of its variant names again" goes: `enum Mine { Other }` beside an imported `FsError` compiles.
9. The text of a value does not change: `to_str` prints `Num(1)` for a `Tok` and for an `Expr`. The text was
   never enough to tell the type (`Point { x: 1 }` of two modules prints the same today).

Why `Some`, `None`, `Ok` and `Err` stay reserved. Today a forgotten wrapper is caught and fixed:

```
enum Val { Num(Int), VErr(Str) }
fn div(a: Int, b: Int) -> Result[Val, Str] { if b == 0 { VErr("#DIV/0!") } else { Ok(Num(a / b)) } }
    error[E0220] ... with the fix `Ok(VErr("#DIV/0!"))`
```

If `Val` could name its variant `Err`, the same slip, `Err("#DIV/0!")`, would type-check as `Result`'s `Err` with
no diagnostic: the cell error becomes the function's failure. Four agent programs have a `VErr`, in the task the
two `is_err` rounds come from. `Result` and `Option` wrap a program's types in the result of most of its
functions, so the two meanings meet in the same position systematically. The four names stay E0203; lifting that
later is additive.

The same slip exists between two enums of a program when one wraps the other and both variants take the same
payload (`enum Stmt { Num(Int), Expr(Expr) }`, `enum Expr { Num(Int) }`, and `Num(1)` written where a `Stmt` is
expected but an `Expr` was meant). The exact shape is refused where it is declared: an enum may not have a
variant `V` beside a one-payload variant whose payload is an enum that also has `V` with the same payload types
(E0203). Of the 43 recorded programs in which one enum wraps another, none has that shape, prefixes stripped. What
is left (a payload that checks under both, such as `[]`) is accepted: the writer chose both names. A variant
named like a type has no such case, because the variant wraps the type and so their forms
differ: `Circle(c)` can only be the variant and `Circle { r: 1 }` only the struct, unless the variant is a record
with the struct's name, where the expected type decides like between two enums.

### 2.3 A type's own text

```
pub enum TomlError { BadKey { line: Int, key: Str }, Unclosed { line: Int } }

fn to_str(e: TomlError) -> Str {
    match e {
        BadKey { line, key } => "line ${line}: bad key `${key}`",
        Unclosed { line } => "line ${line}: unclosed string",
    }
}
```

1. A module that declares a struct or enum `T` may declare `fn to_str(x: T) -> Str`: one parameter, not `mut`,
   result `Str`, and pure (no effect, declared or inferred). For a generic type the parameter is the type applied
   to the function's own type parameters, each once: `fn to_str[A, B](p: Pair[A, B]) -> Str`, never `Pair[Int,
   B]`. Contracts are allowed. `pub` is allowed and means nothing; an import list never names `to_str` (an error
   with a `fix` that deletes it). In any other module, and for any other type, `to_str` stays E0203. A type that
   has no text form today (it holds a function, or is a `Regex`) cannot declare one either; for a generic type
   that is checked per use, as generic-bounds does (`Box[fn() -> Int]` has no text, own `to_str` or not).
2. It is then the text of a `T` value itself, in every module and with no import: in `to_str(x)`, in
   `"${x}"`, and through a type parameter (`fn show[A](x: A) -> Str { "${x}" }` called with a `T`). The prelude's
   `to_str` on a `T` *is* the type's function.
3. Inside another value the text stays Zontan syntax: `"${[e]}"` is `[BadKey { line: 3, key: "a b" }]` and
   `"${Some(e)}"` is `Some(BadKey { .. })`. So do the reports of a failed `assert`, `requires`, `ensures` and a
   test's `?`. This is the rule of a `Str`: `"${s}"` is `a`, `"${[s]}"` is `["a"]`, and a failed
   `assert "a" == "b"` reports `left: "a"` (probed on c0815ae2).
4. `==` is untouched, and so is everything else that is not text.
5. The function is ordinary code and may call `to_str` on parts of its value, also on parts of the same type (a
   tree printing its children). One shape is refused at check: the parameter itself interpolated or passed to
   `to_str` in its own body (`fn to_str(e: T) -> Str { "error: ${e}" }`), the natural first draft, which would
   recurse to the 10,000-call abort on a path tests rarely run.

Why not found by scope, like §2.1. If an importer had to list `to_str` in its import, `"${e}"` would print the
library's text in the modules that imported it and the field form in the others, with no diagnostic in either.
[private-fields](private-fields.md) §4 refused "one value with two texts" for the same reason. A text that is the
type's everywhere needs one owner, and the module that declares the type is the only candidate.

Why not inside other values. A list's text is Zontan syntax today: it reads back as a literal and it tells two
different values apart. With own texts inside it, a failed `assert a == b` could print two equal sides
(private-fields §4). The debugging form of a value with an own text is therefore one bracket away: `"${[e]}"`.

What changes in programs that exist: nothing, since no program can declare `to_str` today. What changes later, on
purpose: a library that adds `to_str` to a published type changes what its importers print with `"${e}"`. That is
the library's release, taken when the copy is refreshed. std is held to more: none of its existing types
(`FsError`, `NetError`, `Json`, ...) ever gets an own text, because direction §6.4 forbids changing what a program
prints. A type std adds later may have one from its first day.

### 2.4 What the rule buys

The test of direction §6.4, "What a rule must buy", asks what a rule the writer must know gives the machine or
the runner. §2 adds no rule a writer must know before writing: the natural names compile. What replaces the old
rule is met at a diagnostic: E0225 where nothing says which variant is meant, E0203 where two versions take the
same type or a std name is put on a built-in type. The list of the prelude's names (105 in the closed-prelude
test) still matters for a function on a built-in type, and no longer for a function on a type of the program.
For the machine nothing changes: every name is settled by the checker, and the generated code is the code of the
renamed program.

## 3. Diagnostics

No new code.

```
error[E0203]: `len` already has a version for `Stack` (stack.zt:14:4); a name can have one version per first-parameter type (§9)
error[E0203]: `get` is a prelude name; a function may share it only when its first parameter is a struct or enum declared outside std, found `Str`; choose another name such as `get_of` (§9)
error[E0203]: `print` is imported from `std.io`; a function may share it only when its first parameter is a struct or enum declared outside std, found `Int` (§9)
error[E0203]: `show` takes any type as its first argument, so it cannot share its name; rename one of the two (§9)
error[E0203]: `area` has no parameter, so nothing can pick between it and the other `area`; rename one (§9)
error[E0203]: `get` has two versions for `Store` (store.zt:9:4 and here); versions differ in their first parameter's type, not in their number of parameters (§9)
error[E0203]: `get` from `toml` and `get` from `store` both take `Ordered`; rename one with `as` (§1)
error[E0203]: `Ok` is a variant of the prelude's `Result` and cannot be declared again (§3)
error[E0203]: `Stmt` has `Num(Int)` and wraps `Expr`, which has `Num(Int)` too: `Num(1)` where a `Stmt` is expected would never be the wrapped one; rename one (§3)
error[E0203]: the text of `FsError` belongs to the module that declares it; `to_str` can be declared only there (§9)
error[E0203]: `to_str` of `TomlError` takes one `TomlError` and returns `Str`, with no `mut` and no effect (§9)
error[E0224]: `"${e}"` inside `to_str` of `TomlError` calls itself; write the parts of `e` (§9)
error[E0240]: `len` works on List, Map, Str, Bytes and Stack, found `Queue` (§9)
error[E0240]: `get` works on List and Map, found `Ordered[Int]`; module `toml` has a `get` for it: import it (§9)      fix: adds `get` to the import list
error[E0225]: `show` has several versions; call it directly so its first argument picks one (§9)
error[E0225]: `Num` is a variant of `Tok` and of `Expr`, and nothing here says which; give the value a type, as in `let x: Tok = Num(..)` (§3)
error[E0225]: `Num` is a variant of `Tok` and of `Expr`, and nothing here says which; give the lambda a result type: `fn(n) -> Tok { .. }` (§3)
error[E0225]: `Num` is a variant of `Tok` and of `Expr`, and the type of the matched value is not known here; annotate it (§3)
```

- The import hint of E0240 looks in the module that declares the argument's type, when this module imports from
  it. It reuses what the checker does for a standard module's versions by count ("is in `std.compress`: import
  `gzip` from there too", with the same `fix`).
- A shared variant name where a settled, different type is expected (`let n: Int = Num(1)`) is today's mismatch
  diagnostic, with the enums that have the variant named in it.
- **`Tok::Num` and `Tok.Num` stay E0101**, and for a shared name their `fix` must not lose what the writer said.
  When the position settles to the enum the qualifier names, the fix deletes the qualifier. In a `let` without a
  type it writes the annotation: `let x = Tok::Num(1)` becomes `let x: Tok = Num(1)` (an enum with type
  parameters gets no fix). When the position settles to another enum, or nothing settles it outside a `let`,
  E0101 has no fix and its text says which enum the position expects, or what to annotate: deleting `Tok::`
  there would compile as the other enum's variant or end in E0225. Today's fix does not look at types, so it
  moves from `compiler/check.zt` into the checker of bodies. Writers trained on Rust qualify exactly where two
  enums share a name, and the documented
  flow is "write the draft, run `check --fix`", so this path is the common one.
- The three E0225 forms for variants have no `fix`: the type to write is the writer's choice between the enums
  named.

## 4. What does not change

- **Programs that compile today.** Each form of §2 is an error on c0815ae2 (§1). A name with one meaning keeps
  the lookup it has: the new paths start only where a name has two. The hint for the operand of `?` is read only
  when a shared variant asks for it.
- **The closed prelude** (direction §6.4). No name is added. The test "the prelude is closed" stays as it is.
- **Method syntax, locals, shadowing, `as`** (SPEC §1, §4, §5).
- **Generic code.** A name with several versions on a value of a type parameter (`x.len()` on a `T`) stays E0240,
  as [generic-bounds](generic-bounds.md) decided: no duck typing over names. `to_str` on a `T` already compiles
  and follows the type per call, own text included.
- **Layout, generated code, cost.** Names are a checker fact. The one new call is the type's `to_str`, where the
  program asked for text.
- **std's names.** `JsonNull` ... `JsonMap`, `NetOther` and the libraries' `toml_error_text` stay; a library may
  add `to_str` beside its text function and keep both.

## 5. Alternatives

| Alternative | Why not |
|---|---|
| `impl` blocks, functions declared inside the type, or a qualified function name (`Stack.len`) | New syntax in a frozen grammar, and a second way to find a function beside "method syntax is `f(a, b)` in module scope" |
| Qualified variants: `Tok.Num` or `Tok::Num` | A second spelling of every variant, and writers would have to choose per use. Both are E0101 today with a fix that leads to the bare form (§3), so the form stays additive. Trigger: the eval of N4 shows E0225 on a shared variant costing more check rounds than the prefixes cost names |
| A module's own declaration hides the prelude name | Rejected in direction §6.4: in that module `xs.len()` on a list would reach the program's `len` and fail on its type (pilot T5 saw exactly this) |
| Share a std name on any first type, built-in types included | The collision direction §6.4 names: a later std version on `List` or `Int` meets the program's. It would have saved the four `get(url: Str)` rounds of §1; they stay an error with a clearer text |
| Only std names may be shared; a program's own functions stay unique | Two rules where one mechanism serves both, and `show(t: Tok)` beside `show(e: Expr)` would stay an error for no reason a writer could guess. Weak evidence either way (10 of 561 programs) |
| Versions by number of parameters for every function | No use seen. A default value is the only use std has for it |
| Pick by every argument, or by the result type | A rule the writer must simulate to know which function runs. The first argument is what method syntax already puts in front |
| A tie-break where no type is expected: the module's own enum wins, or the first declared | A silent rule. The wrong pick surfaces later as a type mismatch on another line |
| Settle a shared variant after the whole function is inferred | The checker reads once, in order; the answer would depend on lines below the name. It is additive later, since it only removes E0225 reports. Trigger: N4 shows E0225 on the `let mut out = []` or `[Num(1), tok]` shapes |
| Variants shared between enums only; a variant named like a type stays E0203 | The first draft of this note. It leaves 15 of the 34 prefixed programs, six of seven `Json...` names and pilot T3 where they are, and its trigger (a lost check round) could not fire: writers prefix instead of trying |
| An enum's own `Ok`, `Err`, `Some`, `None` | §2.2: a forgotten wrapper would compile with another meaning |
| `to_str` found by scope and import | One value with two texts and no diagnostic (§2.3) |
| The own text also inside lists, fields and payloads | The text of a container stops being Zontan syntax, and a failed assert may print equal sides (§2.3) |
| An ordinary name (`text`, `display`) or new syntax for the type's text | Ruled out by direction §6.4, T7: an ordinary name can be declared today, so a program that has one would print something else |
| An own text for a type that has no text form (holds a function) | The value itself would have a text and the same value in a list none. Stays an error; additive later |
| A way to reach the field form from inside `to_str` | No use seen; `"${[x]}"` gives it with brackets |
| A program's own `==` or order for a type | Not asked. SPEC §5: no operator overloading |

## 6. What changes where

| Place | Change |
|---|---|
| `compiler/declare.zt` | `define`: the E0203 branches become the tests of §2.1 (first-parameter types, the std condition, the exclusions) and §2.2 (variant beside variant or type; neither `reserved_type_names` nor a prelude type's name refuses a variant; the wrapped-enum shape). `standard_versions` and `merge_overloads` already build a name with several versions for the prelude and std; the same path takes a program's. `import_name` joins versions; the guard in `exports_of` that merges versions only for the prelude and internal modules goes. `resolve_named` ("is a variant, not a type") looks for the type first. The `to_str` declaration is checked here and recorded on the type |
| `compiler/program.zt` | A scope entry for a name that several variants, or a variant and a type, have (today `SymVariant(adt, index)` or `SymType(id)` holds one) |
| `compiler/body.zt` | `pick_overload`: a version whose first parameter is a constrained type parameter (`abs`, `min`, `max`) matches by its constraint; the E0240 texts and hint. `name_expr`, `call_named`, `call_variant`, `variant_pattern`, the record pattern, `record_shape`, `record_target` and `names_variant` choose by the expected type when the name is shared; `variant_value` gains the parameter. `try_expr` keeps the function's result type as a hint for shared variants in its operand. The E0101 fixes of §3 are decided here. `overload_value` is unchanged |
| `compiler/check.zt` | `names_its_variant`; the type-blind E0101 fix leaves for `body.zt` |
| `compiler/lower.zt` | Nothing for §2.1 and §2.2: expressions use the origin the checker recorded, and patterns and record literals already find the variant by name inside the typed enum (`variant_index`). For §2.3: `to_str` on a value whose type has an own text becomes a call of that function's instance, requested here (a generic type needs the instance for its arguments) |
| `compiler/legalize.zt`, `hoist.zt`, `pipelines.zt`, `rc.zt`, `closures.zt`, both code generators | They treat `to_str` as a pure builtin by name. The call of §2.3 is made before they run, so they must see an ordinary call there; each is checked at N3, and the text helper for nested values is unchanged |
| `compiler/suggest.zt`, hints | "did you mean" and the import hints see several versions under one name |
| SPEC §1, §3, §9; `zontan doc prelude` | §7 |
| `tests/errors`, `tests/native` | The E0203 cases that §2 makes legal move to `tests/native` with their output; a case for each diagnostic of §3 and both orders of §2.2 point 4 |
| Seeds | No refresh. `compiler/` keeps unique names until seeds are refreshed for another reason; `lib/std` is compiled by the compiler under build and may use the rule |

Size is not estimated. No pass is added. N3 is more than one step: it reaches every pass that knows `to_str` by
name.

## 7. SPEC text

§1, the import bullet: delete "A module that imports an enum cannot declare one of its variant names again
(`NotFound` beside an imported `FsError`)." The last bullet becomes:

> All top-level names of a module (functions, constants, structs, enums, variants and imported names) share one
> namespace and must be unique, and none may be a prelude name (§9) or a built-in type name. Two exceptions:
> functions whose first parameters have different types share a name (§9), and a variant may have the name of
> another enum's variant or of a type (§3).

§3, in place of "Variant names must be unique within a module and are used unqualified":

> Variants are used unqualified: `Circle(1.0)`, `Rect { w: 2.0, h: 3.0 }`. A variant's name belongs to its enum:
> two enums may both have `Num`, and a variant may be named like a type (`Int(Int)`), but not `Some`, `None`,
> `Ok` or `Err`. A name several enums have means the variant of the type expected where it stands: the matched
> value in a pattern; in an expression the annotation, parameter, field, result type, assignment target, the
> left operand of `==`, an earlier item or branch, or under `?` the function's own result. Where nothing settles
> it yet, give the binding or the lambda a type: `let t: Tok = Num(1)`, `fn(n) -> Tok { Num(n) }`.

§9, in place of "User functions cannot overload anything.":

> Your functions may share a name the same way when the outer types of their first parameters differ
> (`fn show(t: Tok)`, `fn show(e: Expr)`; not by their number of parameters, and not when the first parameter is
> a type parameter). A prelude name, or one imported from a standard module, may be shared only on a struct or
> enum that you or a library declare: `fn len(s: Stack) -> Int`, not `fn len(xs: List[Item])`. An import brings
> every version a module exports.

§9, after the `to_str` bullet:

> A module may give its own struct or enum a text: `fn to_str(e: ParseError) -> Str`, pure. It is what
> `to_str(e)` and `"${e}"` give in every module. Inside another value (`[e]`, `Some(e)`) and in assert reports
> the value prints in Zontan syntax, as a `Str` does.

## 8. For approval

1. **Functions share a name by the type of their first parameter** (§2.1 points 1, 2, 4): the outer type decides,
   one version per type, no versions by count, none on a type parameter, none without parameters.
2. **A name std has, prelude or imported, is shared only on a struct or enum declared outside std** (§2.1 point
   3). It keeps std free to gain versions, and it means `fn get(url: Str)` stays an error.
3. **Imports join versions** (§2.1 point 5); a clash is E0203 at the import, and item 2 holds for the joined
   versions too.
4. **Two enums may share a variant name, settled by the expected type; E0225 where none is settled; no tie-break
   and no qualified form** (§2.2 points 1-7). Under `?` the function's result type is a hint for a shared variant
   and nothing more. An enum may not share a variant, payload included, with an enum it wraps.
5. **A variant may be named like a type**: `Int(Int)`, `Circle(Circle)` (§2.2 point 1). This goes further than
   the direction as first described ("`Tok` and `Expr` may both have `Num`"): it splits SPEC §1's one namespace
   for variants. It is in because half of the measured prefixes need it (§1); striking it leaves items 4 and 6
   whole.
6. **`Some`, `None`, `Ok` and `Err` stay reserved** (§2.2). Changed after review: the first draft allowed them.
7. **A type's own text**: `to_str` in the declaring module only; the text of the value itself in every module;
   Zontan syntax inside other values and in reports; pure; the self-interpolating draft refused at check; no own
   text for std's existing types (§2.3).
8. **The `fix` for `Tok::Num` and `Tok.Num` keeps the enum the writer named** (§3).
9. **std renames nothing.**
10. **Stages N1-N4 of §9 in that order, after `v0.3.0`.** Nothing in 0.3's locked list (direction §9) changes.
11. **The expectation is names, not thinking** (§1): N4 reports thinking and sets no bar on it.

Expensive to reverse: every item that makes programs compile, once programs use it, because taking it back breaks
them (loudly). Item 7 costs the most: once libraries have own texts, moving the line between "the value itself"
and "inside another value" changes what programs print, which direction §6.4 forbids, so that line is final when
N3 ships. Items 2, 4 and 6 are chosen so that the open direction is the additive one: sharing on more types, a
qualified form, later settling of a variant and an enum's own `Ok` can each still be added.

Decision (2026-12-10): the eleven items are approved.

## 9. Stages

| Stage | Content | Bars | Model |
|---|---|---|---|
| N1 | Variants (§2.2), the `?` operand, the diagnostics and E0101 fixes, SPEC §1, §3, §6 | the variant probes of §1 compile, run and print the same on the three native targets and wasm, optimized and `--no-opt`; every variant diagnostic of §3 and both orders of point 4 are test cases; `zontan check --json` gives the same output as main for every Zontan file of the repository (outside the `tests/errors` cases §2 makes legal) and every recorded agent program; every `bench/perf` program builds to the same bytes; self-build at most 1.01x in instructions | large high |
| N2 | Functions by first parameter (§2.1), imports, diagnostics, SPEC §1 and §9 | the same five bars for the function probes; one case with a library directory whose `get` an importer imports, and one where it forgets to | large high |
| N3 | A type's own text (§2.3), SPEC §9 and `zontan doc prelude` | cases for the value itself, inside a list, a field and an `Option`, through a type parameter, a generic type, and each report; the three native targets and wasm; the same-output and same-bytes bars; `zontan-toml` gains `to_str` for its error beside `toml_error_text`, its oracle unchanged; publishing asks the user | large high |
| N4 | One agent eval on 012, 014 and 028 with the new SPEC text | pass rate not below the last recorded run of each; reported, not barred: programs with a prefix on every variant of an enum (today 012: 12 of 25, 014: 9 of 10, 028: 4 of 15), split by whether the bare name is another variant or a type; check rounds with E0203 and with E0225 on a shared name; thinking tokens and drafting paragraphs | mid medium |

N1 is first because its evidence is the strongest (§1). Each stage is reviewed by a separate agent and verified on
the three hosts. A missed bar is reported with its cause and decided by the user, as every stage bar is.

## 10. Not measured

- Whether writers drop the prefixes once the SPEC allows shared variant names. The ablation of 2026-11-23 changed
  the SPEC text and measured thinking, not names. N4 measures it.
- How often a shared variant stands where no type is settled in programs agents write. §1 has a count by regular
  expression over today's programs (none of 384 uses outside the `?` idioms); N4 counts E0225.
- The first drafts of the six recorded `get` and `is_err` clashes: the check reports hold no source, and §1 reads
  the final program at the diagnosed position.
- What a library author does with a shared name or an own text. No recorded run has a library author in it.
- The compile-time cost of the changed lookups. The self-build bar of each stage.
- Nothing of §2 has run: no compiler change was made for this note. Probes ran on macOS arm64 only.
- The counts of §1 that come from regular expressions (enum prefixes, functions named `show`, function pairs,
  uses of shared variants) were read by sample, not checked by the compiler.

## Sources read and not opened

Read: this repository (SPEC §1, §3, §4, §5, §6, §9; direction §6.4 and §9; the notes private-fields,
generic-bounds, pilot-library §13 and subdir-import; `compiler/declare.zt`, `compiler/body.zt`, the closed-prelude
test of `compiler/check.zt` and the uses of `to_str` in the other compiler files; `lib/prelude.zt`; bench/README
and goals for the thinking counts) and `bench/results/*.jsonl` for the counts of §1. The probes of §1, §2.2 and
§2.3 ran the compiler of c0815ae2; the reviewing agent ran its own and they are reported in §1 and §2.2.
Rust is the model the user named: its `impl` namespaces, `Enum::Variant` paths, the `Display` and `Debug` split
and the rule that a trait is implemented beside the type or the trait are used from general knowledge of the
language; no page of its documentation was opened for this note. Go's `%v` calling a value's `String` method
inside containers is likewise general knowledge, and is the behaviour §2.3 does not take.
Not opened: the source of rustc, of the Rust standard library, or of any other compiler or library, and no copy
of one on disk.
