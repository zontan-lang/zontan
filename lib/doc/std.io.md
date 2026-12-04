# std.io

```
import std.io (print, eprint, read_line, read_lines, read_all, read_chunks, print_bytes)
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

`zontan doc stdin` is a whole program that reads standard input.
