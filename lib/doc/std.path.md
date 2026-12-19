# std.path

```
import std.path (join_path, clean_path, base_name, dir_name, extension, relative_path, is_absolute, join_under)
```

| Item | Meaning |
|---|---|
| `clean_path(path: Str) -> Str` | The shortest path with the same meaning by text: one separator in a row, no `.` components, a component and the `..` after it removed, `..` directly under the root removed, no trailing separator except the root; empty is `.`. Leading `..` of a relative path stay (`clean_path("a/../../b")` is `"../b"`) |
| `join_path(base: Str, part: Str) -> Str` | `clean_path` of `base`, a separator and `part`; an empty `base` adds nothing. `part` never replaces `base`: `join_path("a", "/b")` is `"a/b"`. A `..` in `part` can climb out of `base`: for a name from outside the program, use `join_under` |
| `base_name(path: Str) -> Str` | The last component of the clean path: `base_name("a/b/")` is `"b"`; `"/"` for the root, `"."` and `".."` for themselves |
| `dir_name(path: Str) -> Str` | The clean path without its last component: `dir_name("a/b/")` is `"a"`; `"."` when there is none, `"/"` under the root |
| `extension(path: Str) -> Str` | The last `.` of the base name and what follows it, dot included: `"a.tar.gz"` gives `".gz"`, `"a."` gives `"."`; `""` without a dot, for a name whose only dot is its first byte (`".bashrc"`), and for `.` and `..` |
| `relative_path(from: Str, to: Str) -> Option[Str]` | The path that leads from the directory `from` to `to`, by text: `relative_path("a/b", "a/c")` is `Some("../c")`, equal paths give `Some(".")`; `None` when one is absolute and the other is not, or when `from` has `..` components that `to` does not share |
| `is_absolute(path: Str) -> Bool` | Whether the path starts at a root |
| `join_under(root: Str, untrusted: Str) -> Option[Str]` | `Some(join_path(root, name))` for a name that stays under `root`, `None` for one that leaves it or holds a NUL byte. Leading separators of the name are dropped first, so a request path `/css/a.css` is a name under the root; an empty name gives the root |

A path is a `Str`, as in [std.fs](std.fs.md). The functions are pure, work on every target and never abort; none
reads the file system.

**One rule.** Every function reads its path arguments as `clean_path` would, and every path it returns is clean and
never empty. So `base_name("a/b/..")` is `"a"`, and `join_path(dir_name(p), base_name(p)) == clean_path(p)` for every
`p`. `clean_path` reads no link: `a/../b` is `b` even where `a` is a link to another directory; ask `std.fs` for the
kernel's answer.

**`join_under` and a name from outside.** It decides by the name alone: after the leading separators go, the name is
refused when its clean form is `..` or starts with the component `..`. So `a/../b` is allowed (it stays inside), and
`..`, `a/../../b` and `../www/x` are refused under any root, even when they would come back to it. `..foo` is an
ordinary name. Decode first, then join: a request path is percent-decoded before `join_under` reads it, never after,
or `%2e%2e` passes as a name and becomes `..` later. `join_under` reads text, so a link inside the root that points
outside is still followed by the kernel; run the program with `--allow-read=<root>` (`zontan doc tooling`) and the
run policy keeps every open beneath the root, links and `..` included. `join_under` makes the program answer "not
found" for a hostile name; the grant contains what the program got wrong.

**Where it differs from other languages**, on purpose:

| Case | Here | Elsewhere |
|---|---|---|
| `join_path("a", "/b")` | `"a/b"` | Python's and Rust's joins return `"/b"`, the root of many traversal bugs; Go agrees with this module |
| `join_path("", "")` | `"."` | Go `""`; no function here returns an empty path |
| `base_name("a/b/..")`, `dir_name("a/b/")` | `"a"`, `"a"` | Go reads the text: `".."` and `"a/b"` |
| `extension(".bashrc")`, `extension("..")` | `""`, `""` | Go `".bashrc"`, `"."` |
| `extension("a/b.txt/")` | `".txt"` | Go `""` |
| `join_under` on an escape | `None` | a file server that clamps the name at the root serves another file |
| `join_under(root, "")`, `join_under(root, "/a")` | the root, `root/a` | Go's `filepath.IsLocal` is false for both, and true for a name with a NUL byte |

**Other platforms.** The functions are defined by separators and roots. Linux, macOS and wasm have one separator,
`/`, and one root; a backslash is an ordinary byte there, as it is for the kernel. A program that uses this module
instead of `"/"` literals and `starts_with("/")` needs no change for a target with other separators.

## Example

```
module static_name

import std.io (print)
import std.path (join_under, extension, base_name)

fn content_type(path: Str) -> Str {
    match extension(path) {
        ".html" => "text/html",
        ".css" => "text/css",
        ".png" => "image/png",
        _ => "application/octet-stream",
    }
}

fn main() -> Result[Unit, Str] uses io {
    for request in ["/css/site.css", "/", "/../secret", "/a/../../secret", "/img/logo.png"] {
        match join_under("/srv/www", request) {
            Some(file) => print("${request} -> ${file} ${base_name(file)} ${content_type(file)}"),
            None => print("${request} -> 404"),
        }
    }
    Ok(())
}
```

Output:

```
/css/site.css -> /srv/www/css/site.css site.css text/css
/ -> /srv/www www application/octet-stream
/../secret -> 404
/a/../../secret -> 404
/img/logo.png -> /srv/www/img/logo.png logo.png image/png
```
