# std.fs

```
import std.fs (read_file, read_lines, write_file, create, write, close, append_file, list_dir, exists, File, FsError)
```

| Item | Meaning |
|---|---|
| `enum FsError { NotFound(Str), PermissionDenied(Str), Other(Str) }` | Every failure of this module |
| `read_file(path: Str) -> Result[Str, FsError] uses fs` | The whole file as text |
| `read_lines(path: Str) -> Result[Lines, FsError] uses fs` | The file as a stream of lines |
| `write_file(path: Str, text: Str) -> Result[Unit, FsError] uses fs` | Creates or replaces the file |
| `read_bytes(path: Str) -> Result[Bytes, FsError] uses fs` | The whole file as `Bytes` (`zontan doc bytes`) |
| `write_bytes(path: Str, data: Bytes) -> Result[Unit, FsError] uses fs` | Creates or replaces the file |
| `read_chunks(path: Str) -> Result[Chunks, FsError] uses fs` | The file as a stream of `Bytes` |
| `create(path: Str) -> Result[File, FsError] uses fs` | Creates or truncates the file and opens it for writing (and reading) |
| `open(path: Str) -> Result[File, FsError] uses fs` | Opens an existing file for reading and writing, or reading only (below) |
| `read_at(file: File, offset: Int, count: Int) -> Result[Bytes, FsError] uses fs` | Up to `count` bytes from `offset`; fewer only at the end of the file |
| `write_at(file: File, offset: Int, data: Bytes) -> Result[Unit, FsError] uses fs` | All of `data` at `offset`; past the end it extends the file |
| `size(file: File) -> Result[Int, FsError] uses fs` | The file's size in bytes now |
| `truncate(file: File, size: Int) -> Result[Unit, FsError] uses fs` | Cuts the file to `size` bytes, or extends it with zero bytes |
| `sync(file: File) -> Result[Unit, FsError] uses fs` | Waits until the file's data is on the disk |
| `sync_dir(path: Str) -> Result[Unit, FsError] uses fs` | The same for a directory: its created, removed and renamed names |
| `try_lock(file: File) -> Result[Bool, FsError] uses fs` | Takes an exclusive lock on the whole file; `false` when someone holds a conflicting one |
| `try_lock(file: File, offset: Int, length: Int) -> Result[Bool, FsError] uses fs` | The same for `length` bytes from `offset` (`0` is to the end and past it) |
| `try_lock_shared(file: File)`, `try_lock_shared(file, offset, length)` | A shared lock: many may hold one, none while someone holds an exclusive one |
| `unlock(file: File)`, `unlock(file, offset, length)` -> `Result[Unit, FsError]` | Drops this `File`'s locks on the file or on the range |
| `write(file: File, text: Str) -> Result[Unit, FsError] uses fs` | Appends `text` through the file's buffer |
| `write_bytes(file: File, data: Bytes) -> Result[Unit, FsError] uses fs` | Appends `data` through the file's buffer |
| `close(file: File) -> Result[Unit, FsError] uses fs` | Flushes, closes and reports the outcome |
| `append_file(path: Str, text: Str) -> Result[Unit, FsError] uses fs` | Opens (creating if missing), appends, closes |
| `exists(path: Str) -> Bool uses fs` | Whether anything exists at `path` |
| `is_dir(path: Str) -> Bool uses fs` | Whether `path` is a directory |
| `list_dir(path: Str) -> Result[List[Str], FsError] uses fs` | Entry names, sorted |
| `make_dir(path: Str) -> Result[Unit, FsError] uses fs` | Creates the directory and missing parents |
| `remove_file(path: Str) -> Result[Unit, FsError] uses fs` | Removes one file |
| `remove_dir(path: Str) -> Result[Unit, FsError] uses fs` | Removes one empty directory |
| `struct FileInfo { size: Int, modified_nanos: Int, mode: Int, is_file: Bool, is_dir: Bool, is_link: Bool }` | What `stat` and `lstat` report |
| `stat(path: Str) -> Result[FileInfo, FsError] uses fs` | Size, modification time, permission bits and kind; follows links |
| `lstat(path: Str) -> Result[FileInfo, FsError] uses fs` | The same for the name itself; `is_link` is true only here |
| `set_mode(path: Str, mode: Int) -> Result[Unit, FsError] uses fs` | Sets the permission bits (`420` is `rw-r--r--`); follows links |
| `set_modified(path: Str, nanos: Int) -> Result[Unit, FsError] uses fs` | Sets the modification time in nanoseconds since the epoch; follows links |
| `symlink(target: Str, path: Str) -> Result[Unit, FsError] uses fs` | Creates a symbolic link at `path` holding `target`; the target is text and is not checked |
| `read_link(path: Str) -> Result[Str, FsError] uses fs` | The target text of a symbolic link; the name itself, as `lstat` |
| `rename(from: Str, to: Str) -> Result[Unit, FsError] uses fs` | Moves `from` to `to`, replacing a file there atomically |

- File paths are relative to the working directory. Errors report `NotFound(path)`, `PermissionDenied(path)` or
  `Other("<path>: <reason>")`; `read_file` of bytes that are not UTF-8 is an `Other`. `to_str(e)` shows the variant,
  e.g. `NotFound("a.txt")`; match on it for a message of your own. Importing `FsError` brings in the three variant
  names, so an enum of your own in that module needs other names (`Missing`, `Failed`).
- `read_bytes` and `write_bytes` move the file's bytes unchanged.
- `list_dir` gives entry names (not paths) without `.` and `..`, sorted by bytes; join them to the directory with
  `"${dir}/${name}"`. `make_dir` creates missing parents and succeeds when the directory exists (`mkdir -p`).
  `remove_dir` removes only an empty directory; there is no recursive removal. `exists` and `is_dir` follow symbolic
  links and answer `false` for `""`.
- `modified_nanos` counts nanoseconds since the epoch, like `now_nanos()`: `now_nanos() - info.modified_nanos` is
  the age. `mode` holds the permission bits (`rw-r--r--` is `420`). A device, socket or pipe has all three kinds false.
  To walk a tree without following links, `lstat` each entry and descend only when `is_dir`.
- `rename` replaces an existing file, or an empty directory with a directory; a non-empty directory is
  `Other("<from> -> <to>: Directory not empty")`. A missing source is `NotFound(from)`, a missing target directory
  `NotFound(to)`. A trailing `/` on either name requires the source to be a directory. Moving across file systems is
  `Invalid cross-device link`: copy and remove instead. Writing a temporary file in the same directory and renaming it
  over the target replaces the target atomically.
- `read_lines(path)` opens the file and reads its first block before it returns, so a missing file, a directory or a
  refused permission is an `FsError` from that call. A read that fails later aborts the loop with
  `<path>: <reason>`. The file is closed when the stream is no longer used (after the last loop over it, or when the
  function returns, `break`s out or leaves through `?`); there is no `close`. Lines follow the rules of `std.io`
  (`\r\n` accepted, no trailing empty line, invalid UTF-8 decoded lossily). Streams have no text form and no
  equality. `read_chunks(path)` follows the same rules.
- `for line in read_lines(path)?` holds one 64 KiB buffer plus the current line, whatever the size of the file;
  `read_file` holds the whole file once.
- **Writing piece by piece.** `File` names an open file; it is an ordinary value (a struct field, a list item, an
  argument of a function that `uses fs`), and copies name the same file and share its 64 KiB buffer. A `write` that
  fills the buffer flushes it and reports a failed flush; `close` flushes, closes and reports the rest. After `close`,
  `write` and `close` give `Other("<path>: file is closed")`. `close` returns a `Result`, so write `close(f)?`.
- A `File` dropped without `close` (its last copy gone, or the program ending through `main`, `exit` or an abort) is
  flushed and closed then. If that flush fails the program aborts with `unclosed File: <path>: <reason>`: data is never
  lost silently; call `close` to get the error as a value. `spawn` and `serve` flush every open file before starting a task; a
  task writing to a captured `File` writes to the same file and flushes when it ends.
- `File` has no fields, no text form and no `==`; `create` and `open` are the only ways to get one. `append_file` is the one-call
  form for logs: no handle, an error per call, nothing kept between calls.
- **Pages at an offset.** `open` never creates: a missing file is `NotFound`, a directory `Other`; make the file with
  `create` first. It opens for reading only when the file or the run policy does not allow writing (`--allow-read`
  without `--allow-write` on the path): `write_at`, `truncate` and `try_lock` on such a `File` give `PermissionDenied`.
  `read_at` and `write_at` move nothing: the sequential `write` keeps its own position, which after `open` is the end
  of the file, so `write` appends and never overwrites. Every function here first flushes what `write` buffered.
  `read_at` returns empty `Bytes` at or past the end. Several tasks may `read_at` and `write_at` one `File` at once.
- A negative `offset`, `count`, `size` or `length` is a wrong call, not a state of the world: the program aborts with
  `<file>:<line>:<col>: read_at(file, -5, 4) needs offset >= 0`. A closed `File` gives
  `Other("<path>: file is closed")`.
- **Durability.** `write_at` puts the data in the operating system's cache; a crash or power loss can still drop it.
  `sync(file)` returns once it is on the disk (macOS: `F_FULLFSYNC`, past the drive's own cache). A newly created or
  renamed name survives a crash only after `sync_dir` of its directory: write a journal, `sync` it, then the pages.
- **Locks are tries.** `try_lock` and `try_lock_shared` never wait: `Ok(false)` means someone else holds a conflicting
  lock; to wait, `sleep_millis` and try again. A lock belongs to the `File`, not to the program: two tasks that each `open`
  the file exclude each other, and other programs (`sqlite3`, C's `fcntl` locks) see the same locks. Locking again a
  range the same `File` holds changes its kind. `close`, or the end of the task or program that holds the `File`,
  drops its locks. A lock does not stop anyone from reading or writing; only other `try_lock` calls honour it.
- Building a program that uses `read_lines`, `Bytes`, `Chunks`, `stat`, `lstat`, `rename`, the file writers or any
  function of the pages section for wasm is an error.

Transforming a big file line by line in constant memory:

```
module convert

import std.env (args)
import std.fs (read_lines, create, write, close, FsError)

fn shown(error: FsError) -> Str {
    "${error}"
}

fn main() -> Result[Unit, Str] uses env, fs {
    let paths = args()
    if paths.len() != 2 {
        return Err("usage: convert <source> <target>")
    }
    let out = create(paths[1]).map_err(shown)?
    for line in read_lines(paths[0]).map_err(shown)? {
        write(out, line.upper() + "\n").map_err(shown)?
    }
    close(out).map_err(shown)
}
```

A counter kept in the first 8 bytes of a file, safe against other programs doing the same:

```
module counter

import std.fs (open, create, exists, read_at, write_at, sync, try_lock, unlock, close, FsError)
import std.time (sleep_millis)

fn shown(error: FsError) -> Str {
    "${error}"
}

fn main() -> Result[Unit, Str] uses fs, time {
    if !exists("count.bin") {
        close(create("count.bin").map_err(shown)?).map_err(shown)?
    }
    let file = open("count.bin").map_err(shown)?
    while !try_lock(file).map_err(shown)? {
        sleep_millis(10)
    }
    let bytes = read_at(file, 0, 8).map_err(shown)?
    let count = if bytes.len() == 8 { le64(bytes, 0) } else { 0 }
    write_at(file, 0, le64(count + 1)).map_err(shown)?
    sync(file).map_err(shown)?
    unlock(file).map_err(shown)?
    close(file).map_err(shown)
}
```

`zontan doc cli` is a whole program that walks a directory and reads its files.
