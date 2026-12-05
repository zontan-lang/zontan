# std.io

```
import std.io (print, eprint, read_line, read_lines, read_all, read_chunks, print_bytes)
import std.io (raw_mode, read_key, read_key_within, terminal_size, Key, TerminalSize)
```

| Item | Meaning |
|---|---|
| `print(s: Str) -> Unit uses io` | Writes `s` and a newline to stdout |
| `eprint(s: Str) -> Unit uses io` | Writes `s` and a newline to stderr |
| `read_line() -> Option[Str] uses io` | The next line of stdin without its newline, `None` at end of input |
| `read_lines() -> Lines uses io` | The rest of stdin as a stream of lines |
| `read_all() -> Str uses io` | The rest of stdin |
| `read_chunks() -> Chunks uses io` | The rest of stdin as a stream of `Bytes` (`zontan doc bytes`) |
| `print_bytes(data: Bytes) -> Unit uses io` | Writes the bytes to stdout as they are, without a newline |
| `raw_mode(on: Bool) -> Result[Unit, Str] uses io` | `true`: keys arrive one at a time, no echo, Ctrl-C is a key; `false`: the terminal as it was. `Err` when stdin is not a terminal |
| `read_key() -> Key uses io` | Waits for the next key of stdin, decoded |
| `read_key_within(millis: Int) -> Option[Key] uses io` | As `read_key`, `None` when no key came in `millis` |
| `terminal_size() -> Option[TerminalSize] uses io` | Columns and rows of the terminal on stdout, `None` when stdout is not a terminal |
| `enum Key` | `Char(Str)`, `Enter`, `Tab`, `Backspace`, `Escape`, `Delete`, `Insert`, `Up`, `Down`, `Left`, `Right`, `Home`, `End`, `PageUp`, `PageDown`, `Function(Int)`, `Ctrl(Str)`, `Alt(Str)`, `Resized`, `EndOfInput`, `Unknown(Bytes)` |
| `struct TerminalSize { columns: Int, rows: Int }` | The window size in character cells |

- `read_line`, `read_lines()`, `read_all()` and `read_chunks()` share one buffer over standard input, so they can be
  mixed: read a count with `read_line()`, then loop over the rest with `for line in read_lines() { }`. A read error
  on standard input ends the input. Standard input is never closed.
- **Lines.** A line ends at `\n`; a `\r` right before it is dropped, and so is a `\r` that ends the input. The last
  line need not end with `\n`; empty input has no lines, `"a\n"` has one and `"a\n\n"` has `a` and `""` (unlike
  `read_all().split("\n")`, which yields a trailing `""`). A line may be any length.
- Text read from stdin is decoded lossily: each maximal invalid UTF-8 sequence becomes U+FFFD, as in Rust's
  `from_utf8_lossy`. That covers each line of a stream, `read_line()` and `read_all()`.
- `for line in read_lines()` holds one 64 KiB buffer plus the current line, whatever the size of the input;
  `read_all()` holds the whole input. Prefer the stream for large inputs.
- Output to stdout is buffered. It is flushed when the program ends, at `exit`, before `spawn` and before each
  `eprint`; a program killed by a signal loses what is still buffered, so a long-running server reports progress
  with `eprint`. stderr is not buffered.
- **A failed write to stdout ends the program**, in whichever task it happens: `error: stdout: <reason>` on stderr
  (`Bad file descriptor (os error 9)` when stdout is closed, `No space left on device (os error 28)` on a full disk)
  and exit code `1`, even after `exit(0)`, `exit(3)` or `Ok(())`. When the reader of a pipe has gone (`prog | head`)
  the program ends quietly with code `141`, the status a shell shows for `SIGPIPE`, whether or not that signal is
  ignored. The write that fails may be a later `print`, an `eprint` or the end of the program, since stdout is
  buffered. A failed write to stderr is ignored. A non-blocking stdout or a signal does not lose output: the write
  waits and goes on.
- An abort while stdout is failing prints its report and exits `1`, without the stdout line; a wasm module run by
  `zontan run` prints the stdout line instead of the report, with the same code.
- Building a program that uses `read_lines()`, `read_all()` or `read_chunks()` for wasm is an error.

## Keys and raw mode

- `raw_mode(true)` saves the terminal settings and turns off echo, line editing and the signal keys, so each key
  reaches `read_key` at once and Ctrl-C is `Ctrl("c")`, not an interrupt. Output is unchanged: `print` still starts
  the next line at the left margin. The program never holds the old settings: they come back at `raw_mode(false)`
  and on every way out, whether `main` returns, `exit`, an abort, or a death by `Interrupt`, `Terminate` or `Hangup`
  from outside. Only `SIGKILL` or a crash leaves the terminal raw; `stty sane` (typed blind) brings it back.
- `raw_mode(true)` is `Err("standard input is not a terminal")` when stdin is a pipe or a file. Calling it again
  while on keeps the first saved settings.
- **`read_key` works without raw mode**: on a pipe or file it decodes the bytes as they come, which is how a test
  feeds keys (`printf 'jjq' | prog`); on a terminal in normal mode keys arrive after Enter. It ends with
  `EndOfInput` once stdin is at its end, and again on each later call.
- `Char` holds one whole character (`"é"`, `"字"`). `Ctrl` holds the lower-case letter (`Ctrl("c")`), or `"@"`,
  `"\\"`, `"]"`, `"^"`, `"_"` for the other control bytes; byte 8 and 127 are `Backspace`, 9 is `Tab`, 10 and 13 are
  `Enter`. `Alt(c)` is ESC followed by a character. `Function(n)` is F1 to F12. The sequences are those of xterm and
  the VT family; one the table does not know is `Unknown(bytes)`, kept whole. A lone ESC is `Escape` after 50 ms
  with nothing following it.
- **`Resized`** comes from `read_key` when the window changes while it waits (or changed since the last call): ask
  `terminal_size()` and draw again. It is a key, not a signal, so `wait_signal` has no variant for it.
- `read_key` flushes stdout first, so what the program drew is on the screen before it waits. Waiting uses no CPU.
- `read_key` shares the stdin buffer with `read_line` and the others: the two can be mixed.
- `read_key_within(millis)` with `millis < 0` aborts. One task reads keys; raw mode belongs to the whole program.
- Building a program that uses these four for wasm or the web is an error. Under `--sandbox` on macOS the run policy
  lets the program set a terminal's settings and nothing else of the terminal.
- Drawing (cursor moves, colours, the alternate screen) is text the program prints: escape sequences, not std.

```
match raw_mode(true) {
    Ok(_) => {},
    Err(reason) => eprint("keys without raw mode: ${reason}"),
}
let mut going = true
while going {
    match read_key() {
        Char("q") => going = false,
        Ctrl("c") => going = false,
        EndOfInput => going = false,
        Char(c) => print("typed ${c}"),
        Up => print("up"),
        Resized => print("${terminal_size().map(fn(s) { s.columns }).unwrap_or(80)} columns"),
        _ => {},
    }
}
raw_mode(false)
```

The same program reads `printf 'ab\033[Aq' | prog` from a pipe: `raw_mode` is `Err` there and only reported.

`zontan doc stdin` is a whole program that reads standard input.
