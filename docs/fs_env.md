# std.fs and std.env breadth

Agent programs walk directories, create output folders, clean up temporary files, read binary inputs and look up
configuration in environment variables. This adds the missing pieces without new modules or new error types.

## API

```
std.env:
pub fn getenv(name: Str) -> Option[Str] uses env

std.fs:
pub fn read_bytes(path: Str) -> Result[List[Int], FsError] uses fs
pub fn exists(path: Str) -> Bool uses fs
pub fn is_dir(path: Str) -> Bool uses fs
pub fn list_dir(path: Str) -> Result[List[Str], FsError] uses fs
pub fn make_dir(path: Str) -> Result[Unit, FsError] uses fs
pub fn remove_file(path: Str) -> Result[Unit, FsError] uses fs
pub fn remove_dir(path: Str) -> Result[Unit, FsError] uses fs
```

- `getenv` returns `None` for an unset variable and `Some("")` for one set to the empty string.
- `exists` follows symbolic links; a dangling link does not exist. `is_dir` is true only for directories (or links to
  them). Both answer `false` for the empty path and for paths with a NUL byte instead of failing.
- `list_dir` gives entry names (not paths), without `.` and `..`, sorted by bytes, so output is deterministic across
  file systems. A name that is not valid UTF-8 makes it fail with `Other`, like `read_file`.
- `make_dir` creates missing parents and succeeds when the directory already exists (`mkdir -p`). Agents almost always
  want this; a single-level variant adds a choice without a use.
- `remove_file` removes a file or symbolic link; `remove_dir` removes an empty directory. There is no recursive removal:
  deleting a tree is one `list_dir` walk away, and a one-call `rm -rf` is the wrong default for code agents write.
  `remove` itself is taken by the prelude's `Map.remove`.
- `read_bytes` is `read_file` without the UTF-8 check, as `List[Int]` of 0..=255.
- `FsError` keeps its three cases. "Directory not empty", "File exists" and "Not a directory" arrive as `Other` with
  the path and the OS reason, which is what an agent reads anyway.

## Implementation

Bodies live in `lib/runtime.zt`; codegen only loads arguments and issues the call, like std.net. Paths are passed to
the new intrinsics NUL-terminated by the runtime (`path + "\0"`), so codegen needs no path buffer.

| intrinsic | Linux arm64 | x86-64 | macOS (libSystem) | wasm (Node host) |
|---|---|---|---|---|
| `sys_access(path, mode)` | faccessat 48 | 269 | `access` | `accessSync` |
| `sys_mkdir(path, mode)` | mkdirat 34 | 258 | `mkdir` | `mkdirSync` |
| `sys_unlink(path)` | unlinkat 35, flags 0 | 263 | `unlink` | `unlinkSync` |
| `sys_rmdir(path)` | unlinkat 35, `AT_REMOVEDIR` | 263 | `rmdir` | `rmdirSync` |
| `sys_getdents(fd, buffer)` | getdents64 61 | 217 | `__getdirentries64` | `readdirSync` of the path opened as `fd` |

- `is_dir(p)` is `access(p + "/.")`: the kernel resolves `p/.` only when `p` is a directory, so no stat layout is
  needed on any target.
- Directory records: length at byte 16 on both systems, name at byte 19 (Linux `dirent64`, also what the wasm host
  writes) or 21 (macOS `struct dirent`). macOS needs a `basep` out-pointer; the last 8 bytes of the buffer serve.
- macOS errno 66 (ENOTEMPTY) joins the shim's renaming table as 39.
- Systems disagree on two errors, so the runtime settles them: `list_dir` on a file is `Not a directory` (macOS
  says EINVAL) and `remove_file` on a directory is `Is a directory` (macOS says EPERM). The wasm host maps Node's
  `ENOTEMPTY`, `ENAMETOOLONG` and `ELOOP` codes to Linux numbers, so every target prints the same message.
- Environment: the process stack holds `argc, argv..., NULL, envp..., NULL` on Linux and macOS, so environment entry
  `i` is `arg_text(arg_count() + 1 + i)`. `arg_text` now returns `""` for a NULL slot, which ends the scan; the wasm
  host lays out its texts the same way (`args, NULL, env, NULL`). An environment entry that is the empty string would
  end the scan early; no real environment has one.
- wasm supports all of it through Node's `fs` and `process.env`, the same way `read_file` already works there, so a
  wasm-hosted compiler and its tools keep working.

## stat, lstat, rename (2026-11-28)

Shapes S05 (walk a tree and delete what is old) and S06 (write a file, then move it into place) need a file's size,
time and kind and an atomic move. Decided for agents; the reason follows each point.

```
pub struct FileInfo { size: Int, modified_nanos: Int, mode: Int, is_file: Bool, is_dir: Bool, is_link: Bool }
pub fn stat(path: Str) -> Result[FileInfo, FsError] uses fs
pub fn lstat(path: Str) -> Result[FileInfo, FsError] uses fs
pub fn rename(from: Str, to: Str) -> Result[Unit, FsError] uses fs
```

- Names: `stat`, `lstat` and `rename` are the names of POSIX, Go, Python and Node, so a model writes them unprompted.
- `modified_nanos` is nanoseconds since the epoch, the unit of `now_nanos()`, so an age is one subtraction. A time
  beyond the `Int` range is clamped, never an abort.
- Booleans, not a kind enum: models write `info.is_dir`. `is_file`, `is_dir` and `is_link` are all false for a
  device, socket or pipe.
- `mode` is the permission bits (low 12 bits). It is in now because adding a field later breaks every struct literal
  of `FileInfo` in tests.
- `stat` follows symbolic links; `lstat` describes the name itself and is the only call where `is_link` is true. A
  tree walker that deletes must not descend through a link, and before `lstat` nothing in std could see one.
- A name ending in `/` must name a directory: every read (`read_file`, `read_lines`, `list_dir`, `exists`, `stat`,
  `lstat`, `read_link`, `list_archive`, ...) follows the links of `link/`, and a result that is not a directory is
  `Other("<path>: Not a directory")` (`false` for `exists`). The runtime checks it itself before the kernel is asked:
  macOS 15 ignores a trailing `/` after a link (`read_link("loop/")` answered the link, `read_file("link-to-file/")`
  read the file), and later macOS answers `stat("link/")` for a link with an absolute target to a file sometimes with
  the file and sometimes with `ENOTDIR`.
- `rename` is POSIX `rename`: it replaces an existing file atomically, and a directory may replace an empty
  directory. A trailing `/` on either name requires the source (not followed) to be a directory, else
  `Other("<from> -> <to>: Not a directory")`: Linux refuses so, while macOS would follow a `link/` and move the
  directory it points to. Errors: `NotFound(from)` when the source is missing, `NotFound(to)` when the target's
  directory is missing (the runtime tells them apart with an `lstat` of the source after `ENOENT`),
  `PermissionDenied("<from> -> <to>")`, otherwise `Other("<from> -> <to>: <reason>")`. `EEXIST` is reported as
  `Directory not empty`, so Linux and macOS print the same text.
- Not in: setting the mode or times (trigger: the archive stage S15, or a shape that needs them),
  `rename_noreplace`, a copy fallback across file systems (the error is `Invalid cross-device link`, as in Go).
- Targets: `stat` and `lstat` reuse `sys_stat_at` (Linux `statx`: size at 40, mtime at 112; macOS `fstatat`: size at
  96, mtime at 48; nanoseconds as 4 bytes at +8). `sys_renameat(from_dirfd, from, to_dirfd, to)` is new: Linux arm64
  `renameat` 38, x86-64 264, macOS `_renameat`. Its two names are spilled into two scratch boxes, since a short
  name is stored inline in the pointer. wasm: building a program that calls them is an error, like the file
  writers.
- `os_reason` gained the texts of errors 16, 18 and 22, so a macOS line that said `Unknown error 22` now says
  `Invalid argument`.
- Bar (within 1.0x Go's `os.Stat`, `os.Lstat`, `os.Rename`): met. `bench/perf/stat_rename`, 1,000,000 calls on one
  file, `bin/zontan run bench/perf/resources.zt none --scenarios stat_rename --langs zt,go --runs 5` (Linux arm64 Docker,
  `ZONTAN_CPUS=1`, two runs 2026-11-28): stat 439-442 ns against 453-460 (0.96-0.97x), lstat 0.95-0.98x, rename
  3.4 us against 4.0 (0.83-0.84x), process CPU 0.84-0.85x. macOS (`bin/zontan run` against `go run`, one run): stat
  747 ns against 710 (1.05x), rename 0.95x; the bar is the Linux row, as for the other benches.

Run policy (`docs/capabilities.md` §4.1, §4.3):

- `stat` and `lstat` need the read right, like `exists`; a denial is `Err(PermissionDenied(...))` plus the stderr
  line. Like the other status calls they may stop on a prefix of a grant's not-yet-existing tail.
- `rename` needs the write right on both names. When `--allow-read` names paths, the source must also be readable,
  else a file the program may not read could be moved to a place it may read (Deno has the same rule). The finer
  rule "only when the target is readable" was rejected: it needs a negative verdict about a path, which a concurrent
  task can falsify by renaming a link between the check and the rename. The read check instead yields a location
  (directory and name) and is compared with the location the rename uses. With no read grant, or a bare
  `--allow-read`, there is no read check.
- Under any file scope, the start directory and the directories above it cannot be renamed
  (`Device or resource busy`): the walk counts `..` climbs from the start directory, and moving that chain would let
  `..` leave a root. The check fails closed when the climb cannot finish.
- Check and use are the same descriptors: each name is walked once to a place (an open final directory and a final
  name), and `fstatat` / `renameat` run on that place. A place whose name is `.` (a root itself, the start
  directory, a final `..`) is `Invalid argument`. Trailing slashes are stripped as `remove_dir` does, after the
  directory rule above. Before a root, a place walk does not follow a final link: the link lives outside every root,
  so it is denied (following it once renamed the granted file a link pointed at, not the link).
- A bare `--allow-write` with a scoped read opens the parent of each name once and compares the read check with it.
- Linux kernel layer: Landlock write rules already carry `REFER`, so a rename between two granted directories passes.

## set_mode, set_modified, symlink, read_link (2026-11-29)

The archive stage ([archives](notes/archives.md) §8) is the trigger the section above names.

```
pub fn set_mode(path: Str, mode: Int) -> Result[Unit, FsError] uses fs
pub fn set_modified(path: Str, nanos: Int) -> Result[Unit, FsError] uses fs
pub fn symlink(target: Str, path: Str) -> Result[Unit, FsError] uses fs
pub fn read_link(path: Str) -> Result[Str, FsError] uses fs
```

- `set_mode` and `set_modified` follow a final link, as `chmod` and `touch` do. `mode` outside 0..=4095 is
  `Err(Other("<path>: mode M is outside 0..=4095"))`, never an abort. `set_modified` leaves the access time alone
  (`UTIME_OMIT`: Linux 1073741822, macOS -2) and takes nanoseconds since 1970, negative ones included.
- `symlink` and `read_link` act on the name itself. A link's target is text: it is not checked when the link is made.
  `read_link` of a name that is not a link is `Err(Other("<path>: not a symbolic link"))`; a target that is not UTF-8
  is `Err(Other("<path>: link target is not valid UTF-8"))`.
- System calls (numbers checked against the kernel headers in the Docker images): Linux arm64 / x86-64 `fchmodat`
  53 / 268, `utimensat` 88 / 280, `symlinkat` 36 / 266, `readlinkat` 78 / 267; macOS `fchmodat`, `utimensat`,
  `symlinkat`, `readlinkat`. Linux's `fchmodat` has no flags argument; under a file scope the walk has already
  resolved the final link, and macOS gets `AT_SYMLINK_NOFOLLOW` there.
- Run policy: the three setters need the write right on `path`, `read_link` the read right. Under a file scope
  `set_mode` and `set_modified` walk with their own operation, which follows the final link like `stat` but, unlike
  `stat`, may not stop on a directory above a root: changing the times of a grant's parent is refused.
- wasm refuses all four with its own message (`tests/wasm_build/link_mode_refused.zt`).
- Tests: `tests/capabilities/fs_link_mode.zt` (scoped and open policy; macOS, Linux arm64, x86-64 by hand because the
  x86-64 golden script skips cases whose command has arguments) and four capability matrix operations.
