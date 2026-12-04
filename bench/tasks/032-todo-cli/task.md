# A todo list in a file

Write a command-line program `todo` that keeps a todo list in a text file.

```
todo [--file PATH] <command> [options] [arguments]
```

The list is the file `PATH`, `todo.txt` in the current folder unless `--file` (short `-f`) says otherwise. A missing
file is an empty list. The file has one item per line: `[ ] <text>` for an open item and `[x] <text>` for a done one.
Items are numbered from 1 in file order. A command that changes the list rewrites the whole file, every line ending in
a newline; a command that fails or only reads leaves the file untouched (and does not create it).

## Commands

- `add [--tag TAG] <text>`: appends the open item `[ ] <text>`, followed by ` #<tag>` for each `--tag` (short `-t`,
  may be given several times, in the order given). Prints `added <n>: <text>`, `<n>` being the new item's number and
  `<text>` the text as given, without the tags.
- `list [--all] [--limit N]`: prints the open items, or every item with `--all` (short `-a`), each as `<n> <line>`,
  for example `2 [ ] buy milk #home`, in file order. `--limit N` (short `-n`) stops after the first `N` printed items;
  `N` is an integer of at least 1. Nothing is printed when no item qualifies.
- `done <id>`: marks item `<id>` done (already done is fine) and prints `done <id>: <rest of the line after the
  marker>`, tags included, for example `done 2: buy milk #home`. `<id>` is an integer.

## Options

- `--file` and `--limit` take a value, as `--file PATH`, `--file=PATH`, `-f PATH` or `-fPATH`; given twice, the last
  one counts. `--all` and `--tag` are accepted only by their own command, `--file` by every command.
- A short switch can be bundled with others (`-an2` is `-a -n 2`).
- Options may stand before or after the arguments, and `--file` also before the command word. A lone `--` ends the
  options: everything after it is an argument, even when it starts with `-` (`todo add -- -5 degrees`). A single `-`
  is an argument.
- `-h` and `--help`, anywhere before an error, print a short usage text on stdout, change nothing and exit 0. The
  wording is yours; it must not be empty.

## Errors

Exit 2, nothing on stdout, a first line on stderr starting with `error:`:

- no command, an unknown command, an unknown option (including an option of another command), an option that needs a
  value and has none, a value given to a switch (`--all=1`), a `<text>` or `<id>` missing, more than one argument,
  `<id>` or `--limit` that is not an integer, `--limit` below 1.

Exit 1, nothing on stdout, a line on stderr starting with `error:`: `done` with an `<id>` below 1 or above the number
of items.
