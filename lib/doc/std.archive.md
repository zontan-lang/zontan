# std.archive

```
import std.archive (ArchiveEntry, EntryInfo, file_entry, dir_entry, link_entry, zip, unzip, tar, untar)
import std.archive (list_archive, extract_archive, create_archive)
```

Zip and tar archives (`.tar.gz` included) in two layers: `zip`, `unzip`, `tar` and `untar` work on `Bytes` in memory
and are pure; `list_archive`, `extract_archive` and `create_archive` work on files (`uses fs`). Every function returns
`Result[_, Str]`, writers too: entry names are data. On `--target wasm`, tar in memory
(`tar`, `untar`, `file_entry`) builds and runs; zip, gzip and the file functions do not build there yet (the error names
the builtin the wasm backend lacks).

| Item | Meaning |
|---|---|
| `struct ArchiveEntry { name: Str, data: Bytes, mode: Int, modified_nanos: Int, is_dir: Bool, link_target: Str }` | one file, directory or link; a non-empty `link_target` makes a link, `is_dir` a directory, otherwise a file |
| `struct EntryInfo { name: Str, size: Int, mode: Int, modified_nanos: Int, is_file: Bool, is_dir: Bool, is_link: Bool, link_target: Str }` | a listing row, no content; all three flags false is a device, fifo or socket (tar only) |
| `file_entry(name, data: Bytes)`, `dir_entry(name)`, `link_entry(name, target)` | entries with mode 420, 493 and 511 (decimal) and time 0; build the struct for another mode or time |
| `zip(entries) -> Result[Bytes, Str]`, `(entries, level: Int)` | a zip at deflate level 6, or `0..=9` (outside it aborts) |
| `unzip(data: Bytes) -> Result[List[ArchiveEntry], Str]`, `(data, limit: Int)` | every entry in archive order, size and CRC-32 checked; decompressed limit 1 GiB, `limit < 0` aborts |
| `tar(entries) -> Result[Bytes, Str]`, `untar(data) -> Result[List[ArchiveEntry], Str]` | a plain tar (ustar, pax for what does not fit); `untar` reads v7, ustar, pax and GNU long names |
| `list_archive(path) -> Result[List[EntryInfo], Str] uses fs`, `(path, limit)` | headers only; the format is found by content; a zip's central directory only (local headers are checked by `unzip` and `extract_archive`) |
| `extract_archive(path, dir) -> Result[Unit, Str] uses fs`, `(path, dir, limit)` | writes every entry beneath `dir`, created when missing |
| `extract_archive(entries: List[ArchiveEntry], dir) -> Result[Unit, Str] uses fs` | the same for entries the program holds (filtered, renamed, built) |
| `create_archive(path, dir) -> Result[Unit, Str] uses fs`, `(path, dir, names: List[Str])` | stores `dir`, or only `names` (files or subtrees) relative to `dir`; the format comes from the name |

- A call picks its version by the number of arguments, then by the type of the first: `zip(entries)` and
  `zip(entries, 9)`, `extract_archive(path, dir)` and `extract_archive(entries, dir)`.
- **Names are clean relative paths.** A leading `./`, repeated `/`, `.` components and a trailing `/` are dropped; an
  empty result is skipped. `..`, a leading `/`, NUL and (zip) a backslash are an `Err` from every reader and every
  writer, never rewritten, so a program that joins `entry.name` to a directory by hand is safe from traversal. Names
  are UTF-8.
- **Writers refuse** an unsafe or duplicate name, data on a directory or link, both `is_dir` and a link target, and a
  mode outside `0..=4095`. An archive std writes is one std reads: `unzip(zip(entries)?) == Ok(entries)` for clean names
  and whole-second times.
- **Same entries, same bytes.** Output depends only on the entries and the level: no owner, whole-second times, no
  comment, entries in the given order. A zip entry that deflate does not shrink is stored.
- **Reading finds the format by content**, never by file name: gzip magic (the inside must be a tar), a tar header
  checksum, a zip end record. bzip2, xz, zstd, 7z and rar get an `Err` that names the format. **Writing picks it by the
  name**: `.zip`, `.tar`, `.tar.gz`, `.tgz`; any other ending is an `Err`.
- `create_archive` stores names sorted, links as links (never followed), leaves devices, fifos and sockets out and
  skips the archive file itself when it lies inside `dir`. `create_archive` then `extract_archive` gives the tree back:
  files, directories, links, modes and file times to the second.
- **Extraction is beneath `dir`.** Every create runs on descriptors under `dir`: `..` cannot climb above it and a link
  is followed only while its target stays inside. A link entry needs a relative target that stays beneath `dir`. A file
  entry replaces a non-directory at its name (an existing link is not followed); a file over a directory or a directory
  over a file is an `Err`. Extraction stops at the first refused entry and what came before stays. Modes keep the rwx
  bits under the umask; setuid, setgid and sticky are dropped.
- **Bombs.** `limit` counts decompressed bytes (zip entries, the gunzip of a `.tar.gz`); the default is 1 GiB and an
  output over it is an `Err` that names the argument to raise.
- **Memory.** `list_archive` holds a zip's central directory or one tar header. `extract_archive` of a plain tar holds
  64 KiB; of a zip, the directory plus one entry (stored entries 64 KiB at a time). A deflated zip entry and a
  `.tar.gz` are held whole.
- Path layer errors read `"<function>: <path>: <reason>"`, and `"... entry \"<name>\": <reason>"` for one entry, so `?`
  works in a `main` that returns `Result[Unit, Str]`. Reading a wrong kind says what to call: `unzip` on gzip data says
  `gunzip`, `untar` on a zip says `unzip`. Under a run policy the same rules hold and the policy's verdict is added.
- A `.tar.gz` in memory is composition: `untar(gunzip(data)?)?` and `gzip(tar(entries)?)`.
- `extract_archive` of an entry with a path of thousands of levels makes its missing directories one level at a time
  (about 0.7 s for 1,000 levels and 5 s for 2,000 on macOS, where the kernel's `mkdirat` sets the floor). A write
  scope adds one check for the first made directory and one for the final path.

Not in std.archive: encrypted or multi-disk zips, sparse or multi-volume tars, bzip2, xz and zstd members, code pages
other than UTF-8, owners and groups, a zip comment, appending to an archive, an archive larger than memory with deflated
entries.

## Example

```
module repack

import std.env (args)
import std.io (print)
import std.fs (read_bytes, write_bytes)
import std.crypto (sha256, hex)
import std.compress (gzip, gunzip)
import std.archive (ArchiveEntry, file_entry, zip, unzip, tar, untar)

fn is_junk(entry: ArchiveEntry) -> Bool {
    entry.name.ends_with(".tmp") || entry.name.starts_with("__MACOSX/") || entry.name == ".DS_Store"
}

fn kept_files(entries: List[ArchiveEntry]) -> List[ArchiveEntry] {
    entries.filter(fn(e) { !e.is_dir && e.link_target == "" && !is_junk(e) }).sort_by(fn(a, b) { a.name < b.name })
}

fn summary(entries: List[ArchiveEntry]) -> Str {
    kept_files(entries).map(fn(e) { "${e.data.len()} ${hex(sha256(e.data))} ${e.name}" }).join("\n")
}

fn main() -> Result[Unit, Str] uses env, io, fs {
    let paths = args()
    let input = paths.get(0).ok_or("usage: repack <in.zip> <out.tar.gz> | repack <dir> <out.zip>")?
    let output = paths.get(1).ok_or("usage: repack <in.zip> <out.tar.gz> | repack <dir> <out.zip>")?
    let bytes = read_bytes(input).map_err(fn(e) { "${input}: cannot read" })?
    let entries = unzip(bytes)?
    print(summary(entries))
    let packed = gzip(tar(kept_files(entries))?)
    write_bytes(output, packed).map_err(fn(e) { "${output}: cannot write" })?
    Ok(())
}

test "junk is dropped, the rest round-trips through zip and tar.gz" {
    let entries = [file_entry("b.txt", b"two"), file_entry(".DS_Store", b"x"), file_entry("a.txt", b"one")]
    let kept = kept_files(unzip(zip(entries)?)?)
    assert kept.map(fn(e) { e.name }) == ["a.txt", "b.txt"]
    assert untar(gunzip(gzip(tar(kept)?))?)? == kept
}

test "a name that leaves the destination is an error, not a rewrite" {
    assert zip([file_entry("../evil", b"x")]).is_err()
    assert tar([file_entry("/abs", b"x")]).is_err()
}
```
