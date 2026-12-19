# Libraries

A library is a directory of `.zt` modules. A program uses it by holding a copy of the directory next to (or below)
the file that imports it. Nothing downloads, versions or locates a library: the copy is the dependency.

```text
main.zt                  import toml.parse (parse_toml, TomlError)
toml/parse.zt            module parse        import values (TomlValue)
toml/values.zt           module values
```

## Imports

- `import toml.parse (parse_toml)` in `main.zt` loads `toml/parse.zt`. Every name before the last is a directory,
  relative to the directory of the importing file.
- The module header is the file name only: `toml/parse.zt` starts with `module parse`. Moving or renaming the
  directory edits no file inside it.
- Inside the library, modules import their siblings by bare name (`import values (TomlValue)`) and their
  subdirectories by path. A module never imports from a directory above its own (there is no `..`), so a module in
  `toml/` cannot reach `main.zt` or its other modules. That is why a copied directory works anywhere.
- A path that starts with `std` is always the standard library. A directory named `std` cannot hold modules.
- A module is its file: it loads once however many modules import it. Two copies of one library at different paths
  are two modules with distinct types: a value built by one is not accepted by the other (E0220 names both files).
- Directory names are snake_case, like module names. Diagnostics (E0204) name the file looked for, say when the
  module lives in the directory above, and `zontan check --fix` rewrites `import shapes.units` to `import units`
  inside `shapes/`.

## Writing a library

- One directory per library, snake_case (`toml`, not `zontan-toml`). Keep its modules in that one directory; a
  library that needs another library carries it as a subdirectory.
- Name items after their subject (`parse_toml`, `TomlError`), as std does (`parse_csv`, `FsError`). Imported names
  share the importer's namespace; two libraries that both export `parse` meet in one file only through an alias
  (`import toml (parse as parse_toml)`), so a subject name spares every caller the rename.
- Exchange values in std and prelude types (`Str`, `Bytes`, `Json`, `Map`, `HttpRequest`, `DateTime`). Types of a
  library are distinct from every other library's.
- Reject an argument that is the caller's mistake with `requires` on the `pub fn` (`requires is_separator(separator)`),
  not with `unreachable`: the abort prints the condition, the argument values and the caller's line. Input that can
  be wrong at run time is a `Result`.
- Declare `uses` on every `pub fn`. The effects of a library show in every caller up to `main`, where the run policy
  applies; `zontan effects main.zt` reports the total.
- Scan text by byte offset: `byte_index_of(s, part, from)` from `std.text` finds the next delimiter,
  `byte_index_of_any(s, set, from)` the next of several, `byte_at` reads one byte and `byte_slice` cuts the piece. A
  match of a non-empty `part` starts a character, so the slice between two matches is valid text. Build output on one `Str` (a struct field or a `mut Str` parameter) with
  `out = out + piece`: it appends in place (spec §11), so a list of pieces joined at the end is not needed.
- Keep the tests in the library's files. `zontan test toml/parse.zt` runs them with the same imports as the program.
- `zontan test --guard-heap` (every object ends at a guard page; it checks the compiler and runtime under the
  library's code) is meant for Linux. On macOS a test that makes over 30,000 allocations stops with `guard heap full`,
  and that is not a failure of the library.
