# Excerpts of a word in a text file

Write a command-line program `excerpt` that shows where a word occurs in a text file, with the text around it.

```
excerpt <file> <word> [--count K] [--seed N]
```

## Occurrences

`<file>` is UTF-8 text. A line ends at `\n` or `\r\n`; the last line may have no line end. `<word>` is matched exactly
(case matters) as a substring of one line, not only as a whole word. Within a line the matches are found from left to
right and do not overlap (`aa` occurs twice in `aaaa`).

## Output

One output line per occurrence, in file order (by line, then by column), each ending with `\n`:

```
<line>:<column>: <context>
```

- `<line>` is the line number, `<column>` the position of the first character of the match in its line. Both start at 1.
  The column counts characters (Unicode code points), not bytes.
- `<context>` is up to 20 characters before the match, the match, and up to 20 characters after it, all from the same
  line, counted in code points. Leading and trailing spaces are kept.
- In `<context>`, every character outside ASCII (code point 128 or higher) is written as `<U+XXXX>`: its code point in
  uppercase hexadecimal, at least 4 digits (`é` is `<U+00E9>`, `😀` is `<U+1F600>`). Other characters are written as
  they are.

No occurrence prints nothing and exits 0.

## Options

The options follow the two arguments, in either order, each at most once.

- `--count K` (digits): if there are more than K occurrences, print only K of them, picked at random, each set of K
  being possible, still in file order. With K or fewer occurrences, print all of them. `--count 0` prints nothing.
- `--seed N` (digits): makes the pick repeatable: the same file, word, K and N give the same output. Different seeds
  give different picks. Without `--seed` the pick differs from run to run.

## Errors

Exit 1, nothing on stdout, a line on stderr starting with `error:`: the file cannot be read.

Exit 2, nothing on stdout, a line on stderr starting with `error:`: fewer than two arguments, an empty `<word>`, an
unknown or extra argument, or an option whose value is missing or is not digits.
