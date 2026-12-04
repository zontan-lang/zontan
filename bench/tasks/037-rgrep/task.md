# Search lines by regular expression

Write a command-line program `rgrep` that prints the lines of files (or of standard input) that match a regular
expression, optionally only the matches, a count, or the lines with the matches replaced.

```
rgrep [options] PATTERN [file ...]
```

## Arguments

Options come first, one per argument, in any order; the first argument that is not an option is `PATTERN`, and the
arguments after it are the files:

| Option | Meaning |
|---|---|
| `-i` | match letters without regard to case (ASCII letters; patterns with other letters under `-i` are not tested) |
| `-v` | select the lines that do **not** match |
| `-c` | print only the number of selected lines |
| `-o` | print only the matched parts of the selected lines, one per output line |
| `-n` | put the line number (first line is 1) in front of every output line |
| `--replace TEMPLATE` | print the selected lines with every match replaced by `TEMPLATE` (the next argument) |

With no file, read standard input. An unknown option, a missing `PATTERN`, or `--replace` without its template is a
usage error.

## Pattern

`PATTERN` is searched anywhere in a line (it is not anchored unless it says so). It uses the common extended
syntax: literal characters, `.` (any one character), classes `[abc]`, `[^abc]`, `[a-z]`, the shorthands `\d`, `\w`,
`\s` and their negations `\D`, `\W`, `\S` (ASCII only: `\w` is `[0-9A-Za-z_]`), anchors `^`, `$`, `\b`, groups `(...)`,
alternation `|`, the repeats `*`, `+`, `?`, `{n}`, `{n,}`, `{n,m}`, and `\` before a punctuation character for that
character. Matching is leftmost-first: of the matches that start earliest, the one the alternation order and the
greedy repeats choose. Matches in one line do not overlap. Patterns that can match the empty text are not tested
with `-o` and `--replace`.

A pattern that is not valid (an unclosed `(` or `[`, a repeat with nothing before it such as `*a`) is an error.

## Input

The text is UTF-8. Lines end at `\n`; the last line may have no `\n`; a `\r` is data. An empty file has no lines.
Each line is matched without its `\n`.

## Template

In the `--replace` template `$1` to `$9` stand for the text of that group of the match (empty text if the group took
no part in the match), `$$` for one `$`, and any other `$` is itself. A digit that names a group the pattern lacks is
not tested.

## Output

Selected lines are printed in input order, files in the order given, each output line ending with `\n`.

- Default: each selected line as it is. With `-o`: each match of each selected line on its own line (empty matches
  are skipped); `-v -o` prints nothing. With `--replace`: the selected line with all its matches replaced.
- `-n` puts `LINE:` in front of every output line.
- With more than one file every output line also starts with `NAME:` (the file name as given), before `LINE:`.
- `-c` prints one line per file instead: the count of selected lines, as `COUNT`, or `NAME:COUNT` with more than one
  file. `-c` makes `-o`, `-n` and `--replace` have no effect.

## Exit status

- `0`: at least one line was selected (with `-c`: the counts add up to more than 0).
- `1`: no line was selected; stdout has only what the options above print (`-c` prints its counts).
- `2`: an error; nothing on stdout, a line on stderr starting with `error:`. Errors: a usage error, a pattern that
  is not valid, a file that cannot be read or is not UTF-8. Every file is read before anything is printed.
