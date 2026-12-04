# std.flags command-line parsing

Status: built (F1 2026-11-28, F2 2026-11-29); agent eval runs of task 032 pending. Gap item `flags` of
[goals](goals.md#general-purpose-coverage); shape S37 moves to std ([shapes](shapes.md)).

Why: a program gets `args()` as a `List[Str]` and parses it by hand. `zontan doc cli` spends 35 lines on two options
and still has no `--name=value`, short options, `--`, `--help` or subcommands. A Go agent writes three lines of `flag`.

## Decisions at a glance

| Question | Decision |
|---|---|
| Shape | `lib/std/flags.zt`, a std body in Zontan on every target; no builtin, no runtime change |
| Model | the program lists its options, positional arguments and subcommands as values; one call parses `args()`, prints help, reports usage errors and returns typed values by name |
| Syntax | GNU conventions (`getopt_long` without abbreviations): `--name=value`, `--name value`, `-n 5`, `-n5`, clusters `-vq`, options anywhere, `--` ends options, `-` is an argument |
| Values | `Str`, `Int`, `Bool` and repeatable `List[Str]`; a scalar given twice keeps the last value |
| Result | `Flags { command, strs, ints, bools, lists, usage, help }`, read as `f.ints["top"]`; a name not in the spec aborts at that line |
| Errors | usage error: two lines on stderr (`error: ...`, `usage: ...`), exit 2; `--help`: help on stdout, exit 0; a mistake in the spec aborts |
| Agents' guesses | `std.flag`, `std.cli`, `std.args`, `std.argv`, `std.argparse`, `std.getopt`, `std.options` and `std.clap` get E0204 naming std.flags |
| Bar | tokens, no speed bar: eval task 032, Zontan output tokens per pass <= Go on Large and on Mid low |
| Oracle | glibc `getopt_long` as a black box over generated argument lists, in Docker |

## 1. API

```
import std.flags (Flag, Flags, str_flag, int_flag, bool_flag, list_flag, arg, arg_list, subcommand, short, parse_flags, parse_flags_from, usage_error)

pub fn str_flag(name: Str, default: Str, help: Str) -> Flag
pub fn int_flag(name: Str, default: Int, help: Str) -> Flag
pub fn bool_flag(name: Str, help: Str) -> Flag
pub fn list_flag(name: Str, help: Str) -> Flag
pub fn arg(name: Str, help: Str) -> Flag
pub fn arg_list(name: Str, help: Str) -> Flag
pub fn subcommand(name: Str, help: Str, spec: List[Flag]) -> Flag
pub fn short(flag: Flag, letter: Str) -> Flag

pub fn parse_flags(program: Str, spec: List[Flag]) -> Flags uses io, env
pub fn parse_flags_from(program: Str, spec: List[Flag], argv: List[Str]) -> Result[Flags, Str]
pub fn usage_error[T](flags: Flags, reason: Str) -> T uses io, env

pub struct Flags {
    command: Str,
    strs: Map[Str, Str],
    ints: Map[Str, Int],
    bools: Map[Str, Bool],
    lists: Map[Str, List[Str]],
    usage: Str,
    help: Str,
}
```

- `str_flag` and `int_flag` take a value and have a default. `bool_flag` is a switch, `false` unless given.
  `list_flag` may repeat; each value is appended, `[]` unless given.
- `arg` is a required positional argument, filled in spec order; `arg_list` takes zero or more after the `arg`s. Both
  are `Str` (`f.strs["dir"]`, `f.lists["files"]`): a number among them is the program's `to_int`, and its failure is
  the program's `usage_error`.
- `subcommand` is a command word with its own spec, nested to any depth. `f.command` is the path of words joined by a
  space (`"remote add"`), `""` for a spec without subcommands. The options of the levels above stay valid after the
  word: `todo -v add x` and `todo add x -v` are the same.
- `short(f, "n")` gives an option a one-letter form, written `int_flag("top", 3, "...").short("n")`. A one-letter
  name is that form itself: `bool_flag("v", "...")` is `-v`.
- `parse_flags` reads `args()`. On `--help` it prints the help of the command reached and exits 0; on a usage error it
  prints two lines on stderr and exits 2. What it returns is always a valid parse.
- `parse_flags_from` is the same parse without effects, for tests: `Err(reason)` for a usage error, and `Ok` with the
  help text in `help` for `--help` (the other fields are then partial). `help` is `""` otherwise.
- `usage_error(f, reason)` is the program's own usage error after the parse (`` `--top` must be at least 1 ``): the same
  two lines, exit 2. Like `exit` it fits any type, so it can be the body of an `if` or a `match` arm.
- The maps hold every option and argument of the command path, defaults included. A typo or the name of another
  command's option aborts with `key "tpo" is not in the map` at the line that reads it.

## 2. Syntax

The rules come from the GNU C library manual's description of `getopt_long` and from POSIX's utility syntax
guidelines, under the clean-room rules of [sources](sources.md); no implementation is read.

| Input | Meaning |
|---|---|
| `--name=value`, `--name value` | an option with a value; the next argument is the value even when it starts with `-` |
| `--name` | a switch; `--name=x` is a usage error |
| `-n 5`, `-n5` | a short option with a value |
| `-vq`, `-vn5`, `-vn 5` | a cluster: switches until an option with a value, which takes the rest of the cluster or the next argument |
| `--` | ends the options; every argument after it is positional |
| `-`, `""` | positional |
| `-h`, `--help` | help; when the spec defines `h`, only `--help` |
| options and positionals | in any order |
| a scalar given twice | the last value wins, as in Go's `flag` and `getopt_long` |

Parsing goes left to right and stops at the first error or at the help option, so `tool --tpo --help` is an error and
`tool --help --tpo` is help. The reasons are part of the API (tests compare them):

| Case | Reason |
|---|---|
| unknown long option | ``unknown option `--tpo` `` |
| unknown short option | ``unknown option `-x` `` |
| a long name after one dash (Go style) | ``unknown option `-top`; long options take two dashes: `--top` `` |
| no value | `` `--ext` needs a value `` |
| not an integer (`to_int`: a sign and digits) | `` `--top` needs an integer, got `x` `` |
| a value given to a switch | `` `--verbose` takes no value `` |
| a positional missing | `missing <dir>` |
| a positional too many | ``unexpected argument `b` `` |
| no command word | `missing <command>: one of add, list, done` |
| an unknown command word | ``unknown command `x`: one of add, list, done`` |

## 3. Output

A usage error, on stderr, exit 2:

```
error: unknown option `--tpo`
usage: wordcount [options] <dir> [<file>...]
```

Help, on stdout, exit 0: the usage line, then the arguments, commands and options in spec order, `-h, --help` last.
A default is shown when it is not `""` or `0`, as Go's `flag` does.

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

With subcommands the usage line is `usage: todo [options] <command>`, a `commands:` section lists each word with its
help, and the last line is ``run `todo <command> --help` for the options of a command``. A command's own help starts
`usage: todo add [options] <text>` and lists the options of the levels above with its own.

## 4. Mistakes in the spec

A spec is code, so a mistake in it aborts at the first parse, whatever the arguments, and a test that calls
`parse_flags_from` finds it: an empty or malformed name (letters, digits and `-`, not first), a name or short letter
used twice on one command path, the name `help`, `short` on a one-letter name or with more than one letter, an `arg`
after an `arg_list`, two `arg_list`s, and `arg` beside `subcommand` at one level.

## 5. Differences from Go's `flag`

| Input | std.flags | Go |
|---|---|---|
| `tool dir --top 5` | `--top` is read | parsing stops at `dir`; `--top` and `5` are arguments |
| `-top 5` | usage error naming `--top` | read |
| `-vq` | two switches | unknown flag `-vq` |
| `-v=false` | usage error | `false` |
| subcommands | part of the spec, one call | a `FlagSet` per command, chosen by the program |
| `-h` | help on stdout, exit 0 | usage on stderr, exit 0 |

## 6. Out of scope

Each is a few lines of the program on top of the result, or rare in agent tasks: choices (`--format json|text`),
required options (an `arg` is the required input), `Float` and duration values, `--no-name`, `--name=false`,
abbreviated long options, values from environment variables, `--version`, a description paragraph in the help, and
wrapping the help to the terminal. A later item may add any of them without changing what a program written today
means ([direction](direction.md) §6.4).

## 7. Example

```
module main

import std.io (print)
import std.flags (Flag, parse_flags, parse_flags_from, usage_error, arg, str_flag, int_flag, short)

fn spec() -> List[Flag] {
    [
        arg("dir", "folder to scan"),
        str_flag("ext", ".txt", "suffix of the files to count"),
        int_flag("top", 3, "how many words to print").short("n"),
    ]
}

fn main() -> Result[Unit, Str] uses io, env {
    let f = parse_flags("wordcount", spec())
    if f.ints["top"] < 1 {
        usage_error(f, "`--top` must be at least 1")
    }
    print("${f.strs["dir"]} ${f.strs["ext"]} ${f.ints["top"]}")
    Ok(())
}

test "options in any order" {
    let f = parse_flags_from("wordcount", spec(), ["-n", "5", "notes", "--ext=.md"])?
    assert f.strs["dir"] == "notes" && f.strs["ext"] == ".md" && f.ints["top"] == 5
    assert parse_flags_from("wordcount", spec(), ["notes", "--top", "x"]) == Err("`--top` needs an integer, got `x`")
    assert parse_flags_from("wordcount", spec(), []) == Err("missing <dir>")
}
```

## 8. Build

- `lib/std/flags.zt`: the parse, the help and usage text, and `test` blocks. It imports `std.env (args, exit)` and
  `std.io (print, eprint)`; a run policy changes nothing, since `args()` and `exit()` are always allowed
  ([capabilities](capabilities.md)).
- `compiler/check.zt`: `std.flags` in `STD_MODULE_LIST`, the guesses above with a hint naming `parse_flags`;
  `tests/errors/e0204_std_argparse.zt`. `tools/embed.zt` and `compiler/stdlib.zt` as for std.unicode.
- `tests/golden.sh`: a program may have `expected/<name>.args`, one argument per line, so goldens cover the exit 0
  and exit 2 paths of `parse_flags` and `usage_error`, a subcommand and a cluster.
- Docs: `lib/doc/std.flags.md` and `topics`, `lib/doc/cli.md` rewritten on std.flags, a SPEC §9 row, shapes S37 to
  `std` with the proofs `eval 032, doc cli`, the goals meter (+3 weight, one more weight-3 shape).

## 9. Bar and oracle

There is no speed bar: a parse costs microseconds against a process start of milliseconds. The bar is tokens. Eval
task `032-todo-cli`: a todo list kept in a file, with the subcommands `add`, `list` and `done`, a global `--file PATH`,
an option with a value, a switch, a short form and a repeatable option, options before and after arguments, `--`,
usage errors with exit 2 and nothing on stdout, and `--help` with exit 0. The hidden tests check output and exit
codes, never the wording of the help. References in Zontan, Go and Python. Bar: Zontan output tokens per passed task
<= Go's on Large and on Mid effort low, 8 runs each, pass and first-attempt rates no lower than Go's
(the goal 1 rule of [goals](goals.md)).

Oracle, `tests/flags_oracle/` (development only, as Go in `tests/time_oracle`): a C program over glibc's
`getopt_long` with a fixed spec (options with values, switches, short forms, a repeatable option, two `arg`s and an
`arg_list`) prints a canonical line per argument list (the final values and positionals, `usage error` or `help`); a
Zontan driver prints the same line from `parse_flags_from`; a generator writes argument lists from a small alphabet
(names, `=`, values starting with `-`, `--`, `-`, clusters, unknown names). Docker only, for glibc. Error texts are not
compared, only error against result. Known differences, printed and not counted: abbreviated long options, which
`getopt_long` accepts. Target: 0 mismatches over 100,000 lists, and a mutant of the cluster rule is caught.

## 10. Stages

- F1, one session (large high): `flags.zt` with its tests, the loader hint, embed, `.args` goldens, docs and SPEC;
  `zt-x64-golden`, `tools/verify.sh` in Docker and `--mac`.
- F2, one session (mid medium): the oracle, eval task 032 with its references and the eval runs, shapes and goals
  numbers, merge.

## Sources read and not opened

Read: the GNU C library manual's description of `getopt_long` and POSIX's utility syntax. glibc `getopt_long` is run as a black-box oracle; its source is not opened.
