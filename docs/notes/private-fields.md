# Private fields: a struct whose values only its module builds

Status: APPROVED by the user 2026-12-05 (the eight items of §8). Nothing is built. Branch
`language-notes` (from main 882846b6); the probes ran with the compiler of 882846b6 on macOS arm64.
[direction](../direction.md) §9 asks for this note as the last part of item 1 of the 0.3 amendment: a design, no
implementation.

The question: every field of a struct is visible to every module that can reach a value of it. A library cannot keep
an invariant across its fields, and cannot keep a connection to itself. What is the smallest rule that lets it?

## Decisions at a glance

| Question | Decision |
|---|---|
| Form | `private` before a field's name in a `struct`: `private conn: Conn`. It is a word only there (`private: Bool` stays a field named `private`), never a keyword |
| Default | Unchanged: a field without the word is public, as [direction](../direction.md) §6.4 fixed twice |
| Who sees a private field | The module that declares the struct, tests in that file included. The same line as a function without `pub` |
| Another module | Cannot read the field, assign it or name it in a pattern, and cannot build the struct with a literal. It gets values from the module's functions |
| Unchanged everywhere | Copies, `==`, `to_str` and interpolation, `mut` passing, `spawn` and `share`, constants. A private field is about who builds and changes a value, not about secrecy |
| Enums | No private fields in a record variant. An enum that must be hidden goes inside a struct with one private field |
| Diagnostics | The two codes std's opaque types already report: E0247 for the literal, E0208 for the field. Each names the functions to call instead |
| `pub` before a field (the Rust form) | Stays an error, with a `fix` that rewrites the struct: marked fields lose `pub`, unmarked fields gain `private` |
| std | `Html`, `Attr`, `Cmd`, `App`, `Page` and `Regex` are declared with `private`, and the compiler's list of their names goes away |
| Left out | Read-only fields, privacy for a directory of modules, hidden text. Each has a measured reason in §5 |
| When | Not in 0.3. Proposed as the first language item after `v0.3.0` (§9) |

## 1. What has to be explained

- **The limit is recorded twice.** The fourth review (2026-11-30) named "every field of a `pub struct` public" as one
  of four limits for libraries. The toml pilot met it as T8 ([pilot-library](pilot-library.md) §13), and direction
  §6.4 says the evidence must come from a library with a type of its own. There are two such libraries now.
- **toml: the invariant breaks in the importer and the abort is in the library.** `OrderedMap { keys, values }` needs
  every key of `keys` to be in `values`. An importer writes
  `OrderedMap { keys: m.keys.push("c"), values: m.values }` and calls `toml_text`. Result, reproduced on 882846b6:

  ```
  toml/write.zt:42:21: key "c" is not in the map
    called from toml/write.zt:19:25
    called from t8.zt:10:11
  ```

  The first line an agent reads points into a library it did not write.
- **postgres: the handle gives away its connection.** `pub struct Postgres { conn: Conn, state: Shared[Held] }`, with
  `Held` a struct without `pub`. One importer function does all of the following and `zontan check` answers `ok`:
  `write(db.conn, "garbage\n")` into the protocol stream; `inspect(db.state, fn(held) { held.buffer.len() })`, which
  reads a field of a type the importer cannot even name; `change(db.state, ...)` with `next.busy = true` and
  `next.in_transaction = true`; `close(db.conn)`; and `Postgres { conn: db.conn, state: db.state }`, a second handle
  built from the parts. Not run against a server: the point is that the checker accepts it.
- **std already has the rule, by a list inside the compiler.** `Html { node: h.node }` in a user program:

  ```
  error[E0247]: `Html` cannot be built; get one from `el`, `text` or `map_msg` (§9)
  error[E0208]: `Html[Int]` has no field `node`; it has no fields you can read (§9)
  ```

  In `lib/std` these are ordinary structs with every field public. `opaque_names_of` in `compiler/check.zt` lists six
  names (`Html`, `Attr`, `Cmd`, `App`, `Page`, `Regex`), and `source_of` in `compiler/declare.zt` holds the hint for
  each by hand. A library outside std cannot get on that list. Release 0.2 was "a library outside the repository is
  first class"; here it is not.
- **Nobody has written a marker yet.** In the 549 distinct program texts of the 539 recorded Zontan agent episodes
  and in the 1,223 Zontan files of the repository: 0 fields written with `pub`, `private` or `priv`, and 0 field names
  that start with `_`. The agent programs are single files, so they say nothing about what a library author would
  try first. What the two candidate forms do today: `private conn: Int` is E0100 (`expected ':' and the field type`),
  `pub user: Str` is E0100 (`expected a field name, found 'pub'`), and a field named `private` compiles.

## 2. The rule

```
pub struct Postgres {
    private conn: Conn,
    private state: Shared[Held],
}

pub struct Page[S, M] {
    model: S,
    private app: App[S, M],
    private screen: Screen[M],
}
```

1. `private` before a field's name in a `struct` declaration makes the field private to the module that declares the
   struct. It may stand on any field of any struct, `pub` or not: the postgres probe reaches the fields of `Held`,
   which has no `pub`.
2. Inside that module, tests of that file included, nothing changes.
3. In any other module:
   - `x.conn` is an error wherever it stands: read, assignment target, `mut x.conn` argument.
   - A struct literal of a struct that has at least one private field is an error. So every value of such a struct
     was built by its own module, and its private fields were changed only there. This is the guarantee.
   - A pattern on such a struct names public fields only and ends with `..`.
   - A public field of such a struct is read and assigned as today (`page.model`).
4. Everything else treats the value as any other struct: copying, passing with `mut`, `==`, `to_str`, list items and
   map values, `spawn` and `share` by the field types, a `pub const` built in the module.
5. `private` inside a record variant of an enum is an error. The library wraps the enum:
   `pub struct Regex { private program: Program }`.

A field that importers should read but not change stays private, and the module exports a function. Method syntax
makes the call read like the field: `m.key_list()`.

**What the rule buys** (the test of direction §6.4, "What a rule must buy"). For the machine and for the reader of an
abort: a fact about every value of the type, established in one file. The library's entry points stop re-checking what
they built (`requires is_toml_table(doc)` and the abort at `write.zt:42`), and the error moves from an abort inside
the library to a diagnostic at the importer's line. For the library: its private fields can change in a release
without any importer failing to compile. The writer of a program learns no rule before meeting the diagnostic, and
the diagnostic says what to call.

## 3. Diagnostics

No new code. The two that std's opaque types report today become the general ones:

```
error[E0247]: `Postgres` has private fields and is built only by module `postgres.postgres`; get one from `connect_postgres` (§3)
error[E0208]: field `conn` of `Postgres` is private to module `postgres.postgres` (§3)
```

- The E0247 hint is computed: the `pub` functions of the declaring module whose result type holds the struct and
  that take none as a parameter, at most three, in declaration order. It replaces the hand-written table for the six
  std types. No such function: no hint.
- A pattern that lists every public field and does not end with `..` gets the existing "add `..`" diagnostic with
  its `fix`.
- `pub` before a field name stays E0100 with a new text and a `fix`:
  `fields are public unless marked 'private'; delete 'pub' and mark the others (§3)`. The fix rewrites the whole
  field list: each field with `pub` loses it and each field without gains `private`. That keeps what a writer of the
  Rust form meant; deleting `pub` alone would publish the fields they meant to hide.
- `private` in a record variant: E0100, `wrap the payload in a struct to hide it (§3)`.

One case no diagnostic can catch: `pub struct S { a: Int, b: Int }` written by someone who expects Rust's default.
It compiles with both fields public, as it does today. This is the price of the default direction §6.4 kept, and
this note does not reopen it.

## 4. What does not change, and why

- **`==`.** `assert parse(text) == Ok(expected)` is how every library in the repository is tested. A type that holds
  a function or a handle already has no `==` by the existing rules.
- **Text.** `to_str` and `"${x}"` print private fields too. Three reasons. A text that depended on the module of the
  call would be one value with two texts. A text that hid the fields everywhere would make a failed `assert a == b`
  print two equal sides. And the guarantee of §2 is about building and changing; it never promised secrecy. The
  consequence is stated here so nobody finds it later: a program that prints a library value prints its private
  fields, and a release that changes them changes that text. The way to a text of the type's own choosing is the one
  direction §6.4 already fixed (T7: `to_str` chosen by the type of its first argument).
- **Layout, generated code, cost.** A private field is a checker fact. No binary changes.

## 5. Alternatives

| Alternative | Why not |
|---|---|
| Flip the default to private | Decided against on 2026-11-30 and again on 2026-12-01 (direction §6.4). It breaks every importer that builds or reads a struct, and after two public releases the fix is not mechanical: nothing says which fields were meant to be read |
| A marker on the struct (`opaque struct`) | One word instead of one per field, and five of the six std types hide everything. But `Page` keeps `model` readable, so a second form would be needed anyway. Direction §6.4 already says "opt-in per field" |
| Read-only outside: readable everywhere, built and assigned only by the module | Enough for `OrderedMap`, and it would cost toml no accessor. Not enough for a handle: a copy of a handle names the same thing (SPEC §3), so reading `db.conn` is write access to the socket, as the postgres probe shows. Two levels would be two rules |
| A name convention (`_conn`, as Dart; a capital letter, as Go) | Every use inside the module carries the mark, and making a field public renames each one. `_name` is a valid field name today, so the meaning of a name would change, even though 0 fields use it |
| `priv` | Shorter and symmetric with `pub`. `private` is the word in Java, C#, TypeScript, Kotlin, Swift, PHP, C++, Scala and Ruby; `priv` is the reserved, unused word of one language. Argued, not measured |
| Private to the directory of the module (the library) | A module imports only from its own directory and below, so this would hide fields from the program above and share them inside the library. But a program whose modules sit beside `main.zt` (SPEC §1's own example) is one directory, and there `private` would do nothing without saying so. One line, the file, is the line `pub` already draws for functions |
| Hide the fields from text | §4 |
| Refuse a `pub` item whose type mentions a type without `pub` (`Shared[Held]`) | Breaks the postgres library as published, loudly, for a problem the private field already solves at the field |

**The file as the line: what it costs.** Each of the six std types is used by one module only (no std module imports
`std.web` or `std.regex`). The postgres library is one file. The toml library is three: outside `toml/value.zt`,
`OrderedMap`'s fields are read on 7 lines of `write.zt` and in the tests of `parse.zt`, built once in `parse.zt` and
three times in a test of `write.zt`, and read by one importer program (`tags.zt`). With private fields those places
call functions of `value.zt`; two new ones are enough (the key list, a value by key), and the literals become `put`
or `toml_table_of`, which exist. Whether the calls cost time is not measured (§10); the bar of stage P2 is that they
do not.

## 6. What changes where

| Place | Change |
|---|---|
| `compiler/parser.zt`, the field record of the syntax tree | the word and one flag per field |
| `compiler/declare.zt` | the flag on the field definition; the E0247 hint computed from the module's `pub` functions; `source_of` loses its six std entries |
| `compiler/body.zt` | four checks: field read, assignment target, struct literal, struct pattern. Each compares the module of the use with the module of the struct |
| `compiler/check.zt` | `opaque_names_of` and `opaque_std_types` are deleted |
| `lib/std/web.zt`, `lib/std/regex.zt` | `private` on every field except `Page.model`; `tests/errors/e0208_web_page_field` and the E0247 cases keep passing with the new text |
| SPEC §3 | the paragraph of §7; `zontan doc grammar` gains the word |
| Seeds | no refresh: `compiler/` imports `std.fs`, `std.io`, `std.env` and `std.unicode` only and uses no private field, so the old seeds still compile it |

Estimated size: about 200 lines in the compiler and eight `tests/errors` cases. An estimate, not a count.

`Regex` keeps its two extra rules (no `==`, no text form): they are checks of their own (`watch_handle` in
`compiler/body.zt`), not part of the opaque list, and this note does not touch them.

## 7. SPEC text

After the "User-defined types" block of §3, four lines:

> A field marked `private` (`private conn: Conn`) belongs to the module that declares the struct. Another module
> cannot read it, assign it or name it in a pattern, and cannot build the struct with a literal: it calls the
> module's functions, and a pattern on such a struct ends with `..`. `==` and `to_str` see every field. `private` is a
> word only before a field name.

## 8. For approval

1. **The form**: `private` before a field name, a word only there; the default stays public.
2. **The line is the declaring module**, as for a function without `pub`. No directory-wide privacy.
3. **Outside the module**: no read, no assignment, no literal, patterns with `..`; public fields of such a struct
   stay readable and assignable.
4. **`==` and text see private fields.** The guarantee is about building and changing, not secrecy (§4).
5. **No private fields in enum variants**; a hidden enum is wrapped in a struct.
6. **Diagnostics**: E0247 and E0208 generalised, the hint computed, and the `fix` that rewrites the Rust form (§3).
7. **std's six opaque types use the feature** and the compiler's name list is deleted.
8. **When**: not part of 0.3, whose list asks for the note only. Stage P1 is proposed as the first language item
   after `v0.3.0`. Earlier is better only for one reason, and it is weak today: the three published libraries have
   public fields, and marking them later breaks whoever reads them by then. On 2026-12-05 the public repositories
   had no star or fork.

Expensive to reverse: items 1 and 2 once a library is published with the word. Items 4 and 5 can be loosened or
tightened later only by breaking programs loudly; they are chosen so that the loose direction (hide text, allow
variants) is the one left open. Item 7 is internal.

Decision (2026-12-05): the eight items are approved.

## 9. Stages

| Stage | Content | Bars | Model |
|---|---|---|---|
| P1 | The rule in the compiler, the diagnostics and the fix, std's six types, SPEC and `zontan doc` | the two probes of §1 are `tests/errors` cases and report at the importer's line; every existing E0247 and E0208 case passes; 0 new diagnostics over the repository's Zontan files and the recorded agent programs; every `bench/perf` program builds to the same bytes on the three native targets; self-build at most 1.01x | large high |
| P2 | The libraries: `zontan-toml` marks `OrderedMap` and adds its two functions, `zontan-postgres` marks `Postgres`; each README names the compiler version it needs | the toml and postgres oracles pass unchanged; the toml bench of [pilot-library](pilot-library.md) §12 within 1.02x of the public-field version; publishing asks the user | mid medium |
| P3 | One agent eval of task 036 (a program beside a copy of the postgres library) with the marked library | pass rate not below the last recorded run of 036; the check rounds spent on E0247 or E0208 are counted and reported | mid medium |

A missed bar is reported with its cause and decided by the user, as every stage bar is.

## 10. Not measured

- What a library author writes first for a hidden field. No recorded agent run has a library in it; P3 measures an
  importer, not an author. `private` against `priv` is argued in §5.
- The time cost of a function call where a module of the same library read the field directly (toml). P2's bar.
- The compile-time cost of the four checks. P1's self-build bar.
- Whether a writer trained on Rust reads an unmarked field of a `pub struct` as private. The compiler cannot see it
  (§3), and no run records it.

## Sources read and not opened

Read: this repository (SPEC §3, direction §6.4 and §9, pilot-library, the toml and postgres libraries,
`compiler/check.zt` and `declare.zt`) and probes run with the compiler of 882846b6 (§1); the counts over 549 agent
program texts and 1,223 Zontan files are measurements made here. Other languages are named in §3 and §5 only to argue
the form, with no record of what was read of any: Rust (`pub` before a field), Dart (`_name`) and Go (capital letter) as
marking conventions, Java, C#, TypeScript, Kotlin, Swift, PHP, C++, Scala and Ruby for the word `private`, and one
unnamed language that reserves `priv`; §5 says "Argued, not measured". No record of what was not opened. Section added
2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading list.
