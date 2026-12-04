# std.flags

```
import std.flags (Flag, Flags, str_flag, int_flag, bool_flag, list_flag, arg, arg_list, subcommand, short, parse_flags, parse_flags_from, usage_error)
```

A program lists its options, positional arguments and subcommands as values; one call parses `args()`, prints the
help, reports usage errors and returns the values by name. Written in Zontan, it works on every target.

| Item | Meaning |
|---|---|
| `str_flag(name: Str, default: Str, help: Str) -> Flag` | `--name TEXT`; `f.strs[name]`, `default` unless given |
| `int_flag(name: Str, default: Int, help: Str) -> Flag` | `--name N`, read with `to_int`; `f.ints[name]` |
| `bool_flag(name: Str, help: Str) -> Flag` | the switch `--name`; `f.bools[name]`, `false` unless given |
| `list_flag(name: Str, help: Str) -> Flag` | `--name TEXT`, repeatable; `f.lists[name]` in the order given, `[]` unless given |
| `arg(name: Str, help: Str) -> Flag` | a required positional argument `<name>`, filled in spec order; `f.strs[name]` |
| `arg_list(name: Str, help: Str) -> Flag` | zero or more positional arguments after the `arg`s; `f.lists[name]` |
| `subcommand(name: Str, help: Str, spec: List[Flag]) -> Flag` | a command word with its own spec, nested to any depth |
| `short(flag: Flag, letter: Str) -> Flag` | gives an option a one-letter form: `int_flag("top", 3, "...").short("n")` is `-n` and `--top` |
| `parse_flags(program: Str, spec: List[Flag]) -> Flags uses io, env` | parses `args()`; `--help` prints the help and exits 0, a usage error prints two lines on stderr and exits 2 |
| `parse_flags_from(program: Str, spec: List[Flag], argv: List[Str]) -> Result[Flags, Str]` | the same parse without effects, for tests: `Err(reason)` for a usage error, `Ok` with the text in `help` for `--help` |
| `usage_error[T](flags: Flags, reason: Str) -> T uses io, env` | the program's own usage error after the parse: the same two lines, exit 2; fits any type, like `exit` |
| `Flags { command, strs, ints, bools, lists, usage, help }` | `command` is the path of command words (`"remote add"`, `""` without subcommands), `usage` the usage line, `help` `""` unless `--help` was given |

- The maps hold every option and argument of the command path, defaults included, so `f.ints["top"]` is always there.
  A typo (`f.ints["tpo"]`) or another command's option aborts at that line with `key "tpo" is not in the map`.
- A name of one letter is the short form itself: `bool_flag("v", "...")` is `-v`, with no `--v`.
- The options of the levels above stay valid after a command word: `todo -v add x` and `todo add x -v` are the same.
- A number among the positional arguments is the program's `to_int`, and its failure the program's `usage_error`.
- A mistake in the spec aborts at the first parse, whatever the arguments: a name that is not letters, digits and `-`
  (not first), a name or short letter used twice on one command path, the name `help`, `short` on a one-letter name,
  on an argument or with anything but one letter or digit, an `arg` after an `arg_list`, and an argument beside
  subcommands at one level.

## Syntax

GNU conventions, as `getopt_long` without abbreviations. Parsing goes left to right and stops at the first error or
at the help option, so `tool --tpo --help` is an error and `tool --help --tpo` is help.

| Input | Meaning |
|---|---|
| `--name=value`, `--name value` | an option with a value; the next argument is the value even when it starts with `-` |
| `--name` | a switch; `--name=x` is a usage error |
| `-n 5`, `-n5` | a short option with a value |
| `-vq`, `-vn5`, `-vn 5` | a cluster: switches until an option with a value, which takes the rest of the cluster or the next argument |
| `--` | ends the options; every argument after it is positional |
| `-`, `""` | positional |
| `-h`, `--help` | help; when the spec defines `h`, only `--help` |
| a scalar given twice | the last value wins |

The reasons are part of the API, so tests may compare them:

| Case | Reason |
|---|---|
| unknown long option | ``unknown option `--tpo` `` |
| unknown short option | ``unknown option `-x` `` |
| a long name after one dash | ``unknown option `-top`; long options take two dashes: `--top` `` |
| no value | `` `--ext` needs a value `` (the option as written: `` `-n` needs a value ``) |
| not an integer | `` `--top` needs an integer, got `x` `` |
| a value given to a switch | `` `--verbose` takes no value `` |
| a positional missing | `missing <dir>` |
| a positional too many | ``unexpected argument `b` `` |
| no command word | `missing <command>: one of add, list, done` |
| an unknown command word | ``unknown command `x`: one of add, list, done`` |

## Output

A usage error, on stderr, exit 2; nothing on stdout:

```
error: unknown option `--tpo`
usage: wordcount [options] <dir> [<file>...]
```

`--help`, on stdout, exit 0: the usage line, then the arguments, commands and options in spec order, `-h, --help`
last. A default is shown when it is not `""` or `0`.

```
usage: wordcount [options] <dir> [<file>...]

arguments:
  <dir>          folder to scan
  <file>...      more files to count

options:
  --ext TEXT     suffix of the files to count (default ".txt")
  -n, --top N    how many words to print (default 3)
  -v, --verbose  print each file
  --skip TEXT    a name to leave out (repeatable)
  -h, --help     show this help
```

With subcommands the usage line ends in `<command>`, a `commands:` section lists each word, and the last line is
``run `todo <command> --help` for the options of a command``. A command's own help lists the options of the levels
above with its own.

Not in std.flags: choices (`--format json|text`; compare the `Str` and call `usage_error`), required options (an
`arg` is the required input), `Float` and duration values, `--no-name`, abbreviated long options, values from
environment variables and `--version`.

## Example

```
module todo

import std.io (print)
import std.flags (Flag, Flags, parse_flags, parse_flags_from, usage_error, arg, str_flag, int_flag, bool_flag, list_flag, subcommand, short)

fn spec() -> List[Flag] {
    [
        str_flag("file", "todo.txt", "the list to use"),
        bool_flag("verbose", "say what changed").short("v"),
        subcommand("add", "add an item", [arg("text", "what to do"), list_flag("tag", "a tag for the item").short("t")]),
        subcommand("done", "mark an item done", [int_flag("id", 0, "the item number")]),
    ]
}

fn describe(f: Flags) -> Str {
    match f.command {
        "add" => "add `${f.strs["text"]}` to ${f.strs["file"]} tagged ${f.lists["tag"].join(",")}",
        _ => "done ${f.ints["id"]} in ${f.strs["file"]}",
    }
}

fn main() -> Result[Unit, Str] uses io, env {
    let f = parse_flags("todo", spec())
    if f.command == "done" && f.ints["id"] < 1 {
        usage_error(f, "`--id` must be at least 1")
    }
    print(describe(f))
    Ok(())
}

test "options before and after the command word" {
    let f = parse_flags_from("todo", spec(), ["-v", "add", "milk", "-t", "shop", "--file=home.txt"])?
    assert f.command == "add" && f.bools["verbose"]
    assert describe(f) == "add `milk` to home.txt tagged shop"
    assert parse_flags_from("todo", spec(), ["add"]) == Err("missing <text>")
    assert parse_flags_from("todo", spec(), ["done", "--id", "x"]) == Err("`--id` needs an integer, got `x`")
}
```
