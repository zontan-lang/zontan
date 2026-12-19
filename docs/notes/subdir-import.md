# Imports from subdirectories

Status: APPROVED by the user 2026-11-29 (branch `subdir-import` from main 43dbe0a). Stage 1 DONE c696973 2026-11-29
(verified Docker, mac, x86-64 golden). The snake_case row of §5 is served before the checker: E0100 refuses `MyLib`,
E0007 refuses `myLib` with a fix to `my_lib` (`tests/modules/uppercase_directory`). Stage 2 not started. It changes
SPEC §1, so it lands before the syntax freeze.

Why: a library written outside this repository (a framework, a format, a protocol client) has no place to live in a
program. `import mylib.greet (hello)` with `mylib/greet.zt` on disk answers E0204 "module `mylib.greet` does not
exist; the standard modules are ...", because only `std` has dotted paths (SPEC §1). The only way to use five files
of someone else's code is to copy them next to `main.zt`, where two libraries that both have a `util.zt` cannot
coexist. This note gives a library a directory. It adds no package manager, registry, version, manifest or download:
"FFI and packages" stay given up ([direction](../direction.md) §6.3).

## Decisions at a glance

Each point was decided for agents; the reason is in the section named.

| Question | Decision |
|---|---|
| Form | `import shapes.area (area_of)` loads `shapes/area.zt`; every name before the last is a directory (§1) |
| Relative to what | The importing file's directory, the rule bare imports already have. No program root (§2) |
| Direction | Own directory and below. Never a parent or a sibling directory (§2) |
| Module header | Unchanged: `module area` in `shapes/area.zt`. The directory is not in the file (§1) |
| `std` | A path whose first name is `std` is always the standard library, as today (§1) |
| Identity | A module is its file. Loaded once however many importers reach it; two copies of a file are two modules with distinct types (§3) |
| A library | A directory of modules, copied into the program. Its dependencies sit inside it (§4) |
| Name clashes | Unchanged: E0203. No alias in this note; libraries name items after their subject, as std does (§4) |
| Diagnostics | E0204 names the file it looked for; a fix for the root-style path; E0220 names the module of same-named types (§5) |
| Capability safety | Unchanged guarantee; checking reads no file outside the root file's directory (§6) |
| Tool output | A module below the root's directory is shown by its relative path; flat programs print what they print today (§7) |
| The compiler's own source | `compiler/` stays flat, so no seed is refreshed (§8) |

## 1. The rule

```
main.zt             import shapes.area (area_of)        loads shapes/area.zt
                    import billing (Invoice)            loads billing.zt (today's rule)
shapes/area.zt      module area
                    import units (to_metres)            loads shapes/units.zt
                    import solids.volume (volume_of)    loads shapes/solids/volume.zt
shapes/units.zt     module units
```

- An import path is one or more names joined by `.`. The last names the module, each earlier one a directory.
  `import a.b.c (...)` in a file of directory `D` loads `D/a/b/c.zt`.
- A bare name is the case with no directory: `import billing (...)` loads `D/billing.zt`. One rule covers both.
- The module header stays the file name: `shapes/area.zt` starts with `module area` (E0206 as today). A directory can
  be renamed or moved without editing any file inside it.
- Each name in the path is a snake_case name, as a module name is.
- A path whose first name is `std` is the standard library and never a directory. A directory named `std` cannot be
  imported.
- A file `shapes.zt` and a directory `shapes/` do not conflict: `import shapes (...)` is the file,
  `import shapes.area (...)` the directory.

The grammar already says `import = "import" NAME { "." NAME } "(" name_list ")"`; nothing changes there.

SPEC §1, the sentence after the example, becomes (net +2 lines):

> `import billing (...)` loads `billing.zt` from the importing file's directory, and `import shapes.area (...)` loads
> `shapes/area.zt` from it: every name before the last is a directory. A module imports from its own directory and
> the directories below it, never from above, so a directory of modules can be copied into any program. A path that
> starts with `std` is a standard module (§9). Modules cannot import each other in a cycle.

## 2. Relative to the importing file, downward only

Chosen because it is the rule bare imports already have, extended by depth, and because of three properties:

- **A file means the same wherever it is checked from.** `zontan check shapes/area.zt` and `zontan test
  shapes/area.zt` resolve the same files as when `main.zt` imports it. E0207 ("module `area` has 2 errors; first:
  ...") sends the agent to check that module on its own; that only works when a module's imports do not depend on
  which file the command named.
- **A directory is self-contained.** Everything a module can reach is in its directory or below, so copying the
  directory copies all it needs, and the place it is copied to does not matter. A library author cannot write a path
  that breaks in someone else's layout.
- **Reading one directory answers "what can this file import".** No flag, variable or marker file takes part.

Rejected:

| Alternative | Why not |
|---|---|
| Paths from a program root (`import mylib.parser.lexer` anywhere means `<root>/mylib/parser/lexer.zt`) | The root is the directory of whichever file the command names, so a library file checked on its own resolves differently; fixing that needs a marker file, which is a project configuration. A library would also have to know the name of the directory it was copied into |
| A search path (`--lib <dir>`, an environment variable) | The meaning of a file would depend on the command line: a second semantics ([direction](../direction.md) §6.4), and a build that the files alone do not describe |
| String paths (`import "../common/util.zt" (...)`) | They reach above the directory and outside the program, which breaks self-containment and §6's "reads nothing outside the root's directory"; more tokens per import |
| Upward imports (a parent's module) | A directory would no longer be self-contained: moving it would break it |
| A directory as one module, many files | "One file is one module" is the rule every agent already has |

The cost of downward only: a module in `mylib/parser/` cannot import `mylib/util.zt`. A library keeps its modules in
one directory (the compiler does, with about 80 files), and uses a subdirectory only for something that depends on
none of its parents: another library.

## 3. Module identity

- A module is its file. Its identity is the file's path below the root file's directory (`shapes/area.zt`). All
  paths are built by appending names to that directory, so one file has one spelling.
- A module is loaded once. If `main.zt` imports `a.b.c` and `a/x.zt` imports `b.c`, both name `a/b/c.zt`: one
  module, one set of types.
- Two files with the same text at different paths (`a/dep/token.zt`, `b/dep/token.zt`) are two modules. Their types
  are distinct, and a value of one is not accepted where the other is expected (E0220, worded in §5).
- Cycles: an import leads to the same directory or downward, so a cycle can only run among modules of one directory.
  E0210 and its message are unchanged.

## 4. What a library is

A library is a directory of modules. A program uses it by having a copy of the directory beside (or below) the file
that imports it. How the copy gets there is not the compiler's business and never will be: std may not need a
download ([goals](../goals.md) goal 2), and the compiler fetches nothing.

Conventions, to go into `zontan doc` with stage 2 (they are advice, not rules the compiler checks):

- One directory per library, with a snake_case name (`toml`, not `zontan-toml`).
- Modules in that one directory. A library that needs another library carries it as a subdirectory.
- Items are named after their subject (`parse_toml`, `TomlError`), as std's are (`parse_csv`, `FsError`). Imported
  names share the importer's namespace and there is no alias, so two libraries that both export `parse` cannot be
  imported into one file (E0203).
- Libraries exchange values in std and prelude types (`Str`, `Bytes`, `Json`, `Map`, `HttpRequest`, `DateTime`).
  Those are the shared vocabulary; this is why a type needed by many libraries belongs in std.
- Tests stay in the library's files; `zontan test toml/parse.zt` runs them from any program that holds the copy.

Two libraries that each carry the same third library hold two copies of it: more code in the binary, and distinct
types (§3). Accepted now; §11 has the trigger for revisiting.

## 5. Diagnostics

| Case | Diagnostic |
|---|---|
| `import shapes.area (...)`, no such file | E0204 "module `shapes.area` not found: there is no file `shapes/area.zt` next to this one (§1)" |
| In `shapes/area.zt`: `import shapes.units (...)`, `shapes/shapes/units.zt` missing, `shapes/units.zt` exists (the root-style path agents know from Go and Python) | E0204 "... modules of this file's own directory are imported by their bare name (§1)", with a `fix` that replaces the path by `units` |
| `import util (...)`, missing here, `util.zt` exists in the parent directory, and the parent is inside the root file's directory | E0204 "... `util.zt` is in the directory above; a module imports from its own directory and below (§1)". No fix: the file has to move |
| `import std.mything (...)` and a directory `std/` holds `mything.zt` | E0204 as today, plus "a directory named `std` cannot hold modules: rename it (§1)" |
| A path name that is not snake_case (`import MyLib.greet`) | E0204 "... a directory of modules has a snake_case name (§1)" |
| Errors inside `shapes/area.zt` | E0207 as today; the summary names `shapes/area.zt:3:1`, not `area.zt:3:1` |
| A value of `Token` from `a/dep/token.zt` where `Token` from `b/dep/token.zt` is expected | E0220 "expected `Token` of `b/dep/token.zt`, found `Token` of `a/dep/token.zt` (§3)". Today the text is "expected `Token`, found `Token`", already reachable with two flat modules; the module is named only when the two names are equal |

The std guesses of `missing_std_module` (`std.hash`, `std.re`, ...) are untouched: they apply to paths that start
with `std`.

## 6. Capability safety

Nothing in [capabilities](../capabilities.md) is weakened, and a copied library is held by what already holds any
module:

- Every `pub fn` declares `uses`, private effects are inferred (E0300), so a library cannot reach the file system,
  the network or another program without the effect showing in every caller up to `main`, where E0302 and the run
  policy apply. `zontan effects main.zt` already reports the total.
- `std.native` stays importable only by the embedded std bodies (H1): `is_embedded_std` compares the whole path and
  the text, and a module below a directory has a path no embedded body has.
- A path is made of names, so it holds no `..`, no `/` and no absolute part. Checking a program reads only files in
  the root file's directory and below (symbolic links aside, as today). The parent probe of §5 stops at that
  directory.

Not changed: grants are per program, not per library. A library with `uses net` in a program run with
`--allow-net=api.example.com` may talk to that host. Scoped effects in source were rejected in capabilities §3
option (c); a listing of effects per module is a tooling item (§11).

Stage 1 adds one case to `tests/capabilities/`: a root file in a directory literally named `<std>` imports a module
from a subdirectory that imports `std.native`; it must be E0204.

## 7. Evolution rule and tool output

- [direction](../direction.md) §6.4: a change may make more programs compile and never changes what a compiling
  program prints. Every import path of two or more names that does not start with `std` is E0204 today, so no
  compiling program contains one. Bare imports and `std` paths resolve exactly as before.
- Abort traces, the `file` field of `zontan test --json`, and the E0207 summary show a module by its path below the
  root file's directory: `shapes/area.zt:5:5`. For a module in the root's own directory that path is the file name,
  which is what is printed today, so every existing golden output stays byte-identical.

## 8. Where it lands

All in the front end; no IR, backend or runtime change.

| File | Change |
|---|---|
| `compiler/check.zt` `load_import` (line 259) | The std branch is taken only when the first name is `std` (today: also when the path has more than one name). Otherwise the file is `"${directory_of(importer)}/${names.join("/")}.zt"` |
| `compiler/check.zt` `Loader.loaded`, `Loader.stack` (lines 172, 268, 586) | Keyed by the module's path instead of its bare name, so `util.zt` and `shapes/util.zt` are two entries. The root file's key is built the same way (`directory_of(path)` + file name): given as `main.zt` it must equal the `./main.zt` a sibling's import produces, or `tests/modules/import_cycle` stops finding its cycle |
| `compiler/check.zt` `load_file`, `summarize` | The messages of §5; the path shown relative to the root file's directory (`Loader` gains that directory) |
| `compiler/lower.zt` line 243 | `SourceFile.name` is the relative path, not `file_name(loaded.path)` |
| `compiler/body.zt` (E0220) | Names the module when the expected and found type names are equal; `AdtDef` gains its module index if it does not carry one |
| `SPEC.md` §1, `zontan doc tooling`, `docs/agent-docs.md`, `docs/direction.md` §6.3 | The sentence of §1; the trace path; the library conventions of §4; one line that a library is a copied directory and packages stay given up |

`compiler/` itself stays one flat directory. The bootstrap seeds compile it unchanged, so this feature needs no seed
refresh, and `compiler/` does not use subdirectory imports until a refresh happens for another reason.

## 9. Tests and eval

`tests/modules/`, one directory each, golden output:

| Case | Shows |
|---|---|
| `subdir_import` | `main` imports `shapes.area`; `area` imports its sibling `units` and `solids.volume` |
| `same_name_two_directories` | `util.zt` and `shapes/util.zt` with different items, both used |
| `one_module_two_paths` | `a/b/c.zt` reached as `a.b.c` and, from `a/x.zt`, as `b.c`: a value built through one is accepted through the other |
| `two_copies_distinct_types` | the E0220 text of §5 |
| `missing_subdir_module`, `own_directory_prefix_fix`, `module_in_parent`, `std_directory`, `uppercase_directory` | the E0204 rows of §5; `check --fix` applies the second |
| `subdir_module_with_errors`, `subdir_abort_trace` | E0207 and the trace name `shapes/area.zt` |
| `subdir_cycle` | E0210 among modules of one subdirectory |
| `checked_alone` | `zontan test shapes/area.zt` passes with the same files |

Unit tests beside `load_import` in `compiler/check.zt` for the path building and the root key. The capability case
of §6. The existing `tests/modules` and `tests/errors` outputs must not change.

Eval task `039-vendored-lib`: the task ships a three-file library in a directory (one sibling import inside it) and
its `pub` signatures in the task text; the agent writes `main.zt`. Control: the same files next to `main.zt`. Bar:
the same pass count as the control, and the first-attempt E0204 count reported. Agent runs wait for the user, as for
034.

Verify: `tools/verify.sh` in Docker and `--mac`, x86-64 by `zt-x64-golden` only.

## 10. Stages

| Stage | Work | Model, effort |
|---|---|---|
| 1 | §8 code, §5 diagnostics, §9 tests and the capability case; verify | large, high |
| 2 | Documents of §8, the conventions of §4 as a `zontan doc` topic, eval task 039 with its references | mid, medium |

## 11. Left out

| Item | Why, and what would reopen it |
|---|---|
| Fetching, versions, a registry, a manifest | Never in the compiler (goal 2, direction §6.3) |
| Imports from a program root, or from a parent | §2. Reopen when two published libraries must exchange a type of a third library that is not in std. A root-anchored form can be added then without changing what a relative path means |
| An alias or rename at import | Additive later (more programs compile), so it can wait for the first real clash between two libraries one program needs |
| Re-exports, items visible only inside a library | No evidence yet; a library's `pub` items in every file are importable by anyone who holds the directory |
| `zontan doc <file.zt>` (the `pub` signatures and `uses` of a module) and a per-module effects listing | Tooling with no SPEC change; the next item after this one, since an agent otherwise reads a library's whole source to use it |
| `zontan test <directory>` | Tooling; `zontan test <file>` works per module |
| Letter case on case-insensitive file systems | `import shapes.area` finds `Shapes/area.zt` on macOS and not on Linux. The same holds for file names today; the snake_case rule of §1 keeps the import side lowercase, the directory on disk is the writer's |

## Sources read and not opened

Read: this repository (its code, SPEC and measurements made here: SPEC §1, direction §6.3-§6.4, capabilities,
goals, `compiler/check.zt` and `lower.zt`, the existing `tests/modules` and `tests/errors`). Go and Python are named
once (§5, second row) as the languages whose root-style import path agents know; no record of what was read of either.
No record of what was not opened. Section added 2026-12-10 from the note's text and its commit messages; the sessions
that wrote the note kept no reading list.
