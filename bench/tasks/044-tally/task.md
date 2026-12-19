# tally: small text and number commands

Write a command-line program `tally` with three commands. It reads no files and no standard input; everything comes
from the command line.

```
tally [options] <command> [options] [arguments]
```

## Commands

- `repeat [-n N] [--sep TEXT] <text>`: prints `<text>` `N` times, joined by the separator, then a newline. `-n` is the
  short form of `--times`; `N` defaults to 2 and must be at least 1. `--sep` defaults to one space.
- `join [-u] [--sep TEXT] [<part>...]`: prints the parts joined by the separator, then a newline; no part prints an
  empty line. `-u` is the short form of `--upper`: ASCII letters `a` to `z` become `A` to `Z`, nothing else changes.
  `--sep` defaults to `,`.
- `sum [-s N] [<number>...]`: prints the sum of the numbers multiplied by `N`, then a newline; no number prints `0`.
  `-s` is the short form of `--scale`; `N` defaults to 1. A number is an integer: an optional `+` or `-`, then digits.

`-v` (`--verbose`) is accepted by every command and also before the command word: the program first prints
`[<command>]` on its own line, then the result. Nothing is printed when the command fails.

## Arguments

The syntax is the GNU one:

- A long option is `--name value` or `--name=value`; the next argument is the value even when it starts with `-`. A
  short option with a value is `-n 5` or `-n5`. Short switches can be bundled: `-vu`, `-vn5`, `-vn 5` (the first
  option that takes a value takes the rest of the bundle, or the next argument).
- A value option given twice: the last one counts. `--sep=` is an empty separator.
- A lone `--` ends the options: every argument after it is positional, even when it starts with `-`. A single `-` and
  an empty argument are positional.
- Options may stand before or after the arguments of a command. `-v` and `-h` may also stand before the command word;
  the options of a command may only follow its word.
- The first positional argument is the command word.
- Arguments are read from left to right and the first error ends the parse. A missing argument is found when all
  arguments have been read.

## Help

`-h` or `--help` (also inside a bundle, as in `-vh`) stops the parse at that point, prints the help of the command
reached so far on stdout and exits 0, printing nothing else, whatever follows. The help of the program is:

```
usage: tally [options] <command>

commands:
  repeat         print a text several times
  join           join the parts into one line
  sum            add up integers

options:
  -v, --verbose  print the command word first
  -h, --help     show this help

run `tally <command> --help` for the options of a command
```

and the help of `repeat` is:

```
usage: tally repeat [options] <text>

arguments:
  <text>         the text to repeat

options:
  -v, --verbose  print the command word first
  -n, --times N  how many copies (default 2)
  --sep TEXT     put between the copies (default " ")
  -h, --help     show this help
```

The layout is the same for every command. The usage line names the program, the command word, `[options]` and the
arguments: `<name>` for one, `[<name>...]` for any number. Then come the sections `arguments:` (when there are any),
`commands:` (program help only) and `options:`, each after a blank line, with two spaces of indent. In every section
the descriptions start in one column, two spaces after the longest left-hand text of the whole help. The left-hand text
of an argument is `<name>`, or `<name>...` for any number; of a command its word; of an option `--name` followed by
` N` (an integer) or ` TEXT` (any other value), with `-x, ` before it when it has a short form. The options come in
this order: `-v`, the command's own in the order of the command list above, then `-h`. A default is added as
`(default 2)` or `(default ",")` (text in double quotes) after the description, when it is neither 0 nor the empty text.
The parts for `join` are described as `the parts to join`, the numbers for `sum` as `the integers to add`; the options
as `put between the parts`, `turn ASCII letters to upper case`, and `multiply the total by this`.

## Errors

Exit 2, nothing on stdout, and exactly two lines on stderr: `error: <reason>`, then the usage line of the command
reached (`usage: tally [options] <command>` before the command word). The reasons, with `x` standing for the text
as the user gave it:

| Mistake | Reason |
|---|---|
| no command word | `missing <command>: one of repeat, join, sum` |
| an unknown command word | ``unknown command `x`: one of repeat, join, sum`` |
| an unknown long option | ``unknown option `--x` `` |
| an unknown short option | ``unknown option `-x` `` |
| one dash before the name of a long option of the commands reached (`-times`) | ``unknown option `-times`; long options take two dashes: `--times` `` |
| a value option without its value | `` `--times` needs a value `` (`` `-n` needs a value `` when written short) |
| an integer option with another value | `` `--times` needs an integer, got `x` `` (`-n` for the short form) |
| a value given to a switch (`--upper=1`) | `` `--upper` takes no value `` |
| a missing argument (`repeat` alone) | `missing <text>` |
| more arguments than the command takes | ``unexpected argument `x` `` |
| `--times` below 1 | `` `--times` must be at least 1 `` |
| a `sum` number that is not an integer | `` `x` is not an integer `` |

When several of these apply, the one met first, reading from the left, counts; the last two are checked after all
arguments have been read.
