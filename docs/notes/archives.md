# std.archive: zip and tar archives

Status: design 2026-11-29, approved by the user 2026-11-29 (all of "Decisions at a glance" and §16); stages A1-A4
built 2026-11-29 and 2026-11-30, results in §18-§21. Gap row 22 of
[goals](../goals.md#general-purpose-coverage), scope from [shapes](../shapes.md) §5 "`archives`": closes S42 (list,
extract or create `.zip` and `.tar` archives, `.tar.gz` included). Clean room per [sources](../sources.md) §4. std
API is public API ([direction](../direction.md) §6.4). §16 lists what the user should look at first.

Why: S42 is a weight-3 shape and the last one std can close without a query engine. `std.compress`
([deflate](deflate.md)) gives the compression, but the containers are more than 20 lines each (zip: local headers,
central directory, zip64; tar: 512-byte records, octal fields, checksums, pax), and extraction is where path
traversal bugs live. A Go agent writes `zip.OpenReader(path)`, a Python agent `tarfile.open(path)`; a Zontan agent
has nothing. The meter today is 77 of 105 = 73.3% (30 of 44 shapes). With S42 it is 80 of 105 = 76.2%, past the 75%
target, and 20 of 21 weight-3 shapes (open: S43).

## Decisions at a glance

| Question | Decision |
|---|---|
| Module | one module `std.archive` for zip and tar: one entry type, one extraction path, `.tar.gz` by composition with `std.compress` |
| Layers | pure on `Bytes` (`zip`, `unzip`, `tar`, `untar`: whole value in, whole value out, no effect); paths (`list_archive`, `extract_archive`, `create_archive`, `uses fs`, bounded memory) |
| Types | `ArchiveEntry` (name, content, mode, time, kind) for the pure layer; `EntryInfo` (no content, a size) for listings |
| Kinds | files, directories, symbolic links; booleans as `FileInfo`, no enum |
| Results | every function returns `Result[_, Str]`, the writers too: entry names are data |
| Entry names | clean relative paths, UTF-8; `..`, absolute names, NUL and (zip) backslashes are refused by every reader and every writer, never rewritten |
| Format on reading | by content (gzip magic, tar checksum, zip end record), never by file name |
| Format on writing | by the name: `.zip`, `.tar`, `.tar.gz`, `.tgz`; any other ending is an error |
| zip | read: stored and deflate, zip64, data descriptors, Unix modes, links, three time sources; refused: encryption, multi-disk, overlapping entries, name mismatch (by `unzip` and extraction; `list_archive` reads the central directory only) |
| tar | read: v7, ustar, pax, GNU long names and base-256; hard links become files; devices and fifos left out; refused: sparse, multi-volume |
| Written output | depends only on the entries (and the level): no owner, whole-second times, no comment, entries in the given order |
| Extraction safety | two layers, with or without a run policy: the name rule, and every create under the beneath rules of [capabilities](../capabilities.md) §4.3 with the destination as the root |
| Modes and times | rwx bits applied (`mode & 511`, under the umask), setuid, setgid and sticky dropped; file times restored, to the second |
| Bombs | decompressed bytes limited to 1 GiB by default, `limit` argument raises or lowers it, as `gunzip` |
| Memory | plain tar in 64 KiB; zip one entry at a time; `.tar.gz` whole in v1 (conditional stage A5) |
| std.fs | four new public functions: `set_mode`, `set_modified`, `symlink`, `read_link` |
| wasm | build error, like std.compress and every program that uses `Bytes` |
| Agents' guesses | `std.zip`, `std.tar`, `std.zipfile`, `std.tarfile`, `std.archives`, `std.archive.zip`, `std.archive.tar`, `std.unzip`, `std.shutil` get E0204 naming std.archive |
| Bars | vs Go 1.26.5 `archive/zip`, `archive/tar`, `compress/gzip`: time <= 1.0x per row, peak RSS <= Go's on zip and plain tar, output size <= Go's at level 6 |
| Oracle | Go and the host's `unzip` and `tar` as black boxes, both directions, mutants, a hostile corpus with a sentinel tree |
| Stages | A1 pure layer; A2 std.fs and the path layer; A3 oracle and bars; A4 docs, eval 041, meter; A5 (conditional) resumable inflate |

## 1. API

```
import std.archive (ArchiveEntry, EntryInfo, file_entry, dir_entry, link_entry, zip, unzip, tar, untar)
import std.archive (list_archive, extract_archive, create_archive)

pub struct ArchiveEntry { name: Str, data: Bytes, mode: Int, modified_nanos: Int, is_dir: Bool, link_target: Str }
pub struct EntryInfo { name: Str, size: Int, mode: Int, modified_nanos: Int, is_file: Bool, is_dir: Bool, is_link: Bool, link_target: Str }

pub fn file_entry(name: Str, data: Bytes) -> ArchiveEntry
pub fn dir_entry(name: Str) -> ArchiveEntry
pub fn link_entry(name: Str, target: Str) -> ArchiveEntry

pub fn zip(entries: List[ArchiveEntry]) -> Result[Bytes, Str]
pub fn zip(entries: List[ArchiveEntry], level: Int) -> Result[Bytes, Str]
pub fn unzip(data: Bytes) -> Result[List[ArchiveEntry], Str]
pub fn unzip(data: Bytes, limit: Int) -> Result[List[ArchiveEntry], Str]
pub fn tar(entries: List[ArchiveEntry]) -> Result[Bytes, Str]
pub fn untar(data: Bytes) -> Result[List[ArchiveEntry], Str]

pub fn list_archive(path: Str) -> Result[List[EntryInfo], Str] uses fs
pub fn list_archive(path: Str, limit: Int) -> Result[List[EntryInfo], Str] uses fs
pub fn extract_archive(path: Str, dir: Str) -> Result[Unit, Str] uses fs
pub fn extract_archive(path: Str, dir: Str, limit: Int) -> Result[Unit, Str] uses fs
pub fn extract_archive(entries: List[ArchiveEntry], dir: Str) -> Result[Unit, Str] uses fs
pub fn create_archive(path: Str, dir: Str) -> Result[Unit, Str] uses fs
pub fn create_archive(path: Str, dir: Str, names: List[Str]) -> Result[Unit, Str] uses fs
```

Versions of one name differ by argument count, then by the first argument's type (SPEC §9, the rule std.compress
added). That rule cannot tell two versions apart by their second argument, which is why `create_archive` takes
`names` as a third argument and why `file_entry` has no `Str` twin.

### 1.1 Two layers

- **Pure layer** (`zip`, `unzip`, `tar`, `untar`): whole value in, whole value out, no effect, as std.csv and
  std.compress. It serves archives that come from the network, one file read out of an archive, and archives built
  from generated content (`.docx`, `.jar` and `.epub` files are zips).
- **Path layer** (`list_archive`, `extract_archive`, `create_archive`): the three verbs of S42 on files, in bounded
  memory (§7), with the format found for the program.
- **Names.** `zip`/`unzip` and `tar`/`untar` are the tools' names and pair with `gzip`/`gunzip`. All four are free
  names (not in the prelude). A `.tar.gz` in memory is composition: `untar(gunzip(data)?)?` and
  `gzip(tar(entries)?)`.

### 1.2 Entries

- `ArchiveEntry`, not `Entry`: `Entry[K, V]` is a prelude struct (E0203). The name is C#'s and Apache Commons'.
- Two structs, because a listing must not decode content. One struct with empty `data` and a `size` field would be
  written back out as an empty file by mistake.
- Booleans, not a kind enum, as `FileInfo` decided. In `ArchiveEntry` a non-empty `link_target` makes a link,
  `is_dir` a directory, otherwise a file. An entry with both `is_dir` true and a non-empty `link_target` is
  refused by the writers (refuse, never guess). `EntryInfo` mirrors `FileInfo` plus `name` and `link_target`; all three
  flags false is a device, fifo or socket (tar only, §4).
- Constructors exist because the language has no field defaults and every struct literal names every field:
  `file_entry` gives mode 420 (rw-r--r--), `dir_entry` 493 (rwxr-xr-x), `link_entry` 511; `modified_nanos` is 0. A
  program that wants another mode or a time builds the struct literal or copies a constructed one.
- Modes are decimal: SPEC has no octal literal (§15, §16).
- Text content is `file_entry(name, to_bytes(text))`.

### 1.3 Pure layer

- `unzip` and `untar` return every file, directory and link of the archive in archive order, content decoded and
  checked (zip: size and CRC-32; tar: header checksums).
- `zip(entries, level)` takes the deflate level `0..=9`, default 6; a level outside that range aborts, as `gzip`
  (a mistake in the code). `tar` has no level.
- `unzip(data, limit)` bounds the decompressed bytes (§7). `untar` needs no limit: its output is no larger than its
  input.
- **Writers return `Result[Bytes, Str]`, not `Bytes`.** Entry names are data (file names, uploads), and std never
  aborts on input. A writer refuses: an unsafe name (§2), a duplicate name, data on a directory or link entry, a
  mode outside `0..=4095`. The rule behind it: an archive std writes is one std reads.
- **Round-trip law.** `unzip(zip(entries)?) == Ok(entries)` and `untar(tar(entries)?) == Ok(entries)` for clean
  names (§2) and whole-second times in the format's range (§5).
- **Wrong function, pointed message**, as std.compress: `unzip` on gzip data says to use `gunzip` (and `untar` after
  it for a `.tar.gz`); `untar` on gzip data says `untar(gunzip(data)?)`; `untar` on a zip says `unzip`.

### 1.4 Path layer

- **Reading finds the format by content**, in this order: gzip magic (the inside must then be a tar), a tar header
  whose checksum matches, a zip end record. Never by file name: a `.zip` that is a tar is read as a tar. The magic
  of bzip2, xz, zstd, 7z and rar gets an error that names the format and says what std reads.
- **`create_archive` picks the format by the name**: `.zip`, `.tar`, `.tar.gz`, `.tgz`. Any other ending is an
  error: a plain tar under a `.gz` name would be a silent bug. Level 6 is fixed at this layer.
- **`create_archive(path, dir)`** stores everything in `dir` with names relative to `dir`. The law:
  `create_archive(path, dir)` then `extract_archive(path, dir2)` gives `dir`'s tree back in `dir2` (files,
  directories, links, modes, file times to the second).
- **`create_archive(path, dir, names)`** stores only `names` (files or subtrees), relative to `dir`: it is
  `tar -C dir -cf path names...`. Programs cannot change directory, so this is the only way to say "relative to".
- Names are stored sorted, as `list_dir` sorts, so the output depends only on the tree. The archive file itself is
  left out when it lies inside `dir`. Links are stored as links, never followed. Devices, fifos and sockets are left
  out.
- **`extract_archive(path, dir)`** creates `dir` when missing and writes every entry beneath it (§6).
  `extract_archive(entries, dir)` does the same for entries the program already holds (filtered, renamed or built),
  with the same safety.
- **`list_archive`** reads headers only: no content is decoded for a zip or a plain tar (§7). For a zip it reads the
  central directory only, as Go, Python's `zipfile` and `unzip -l` do; a local header is read only for a link, whose
  content is the target the list shows. A zip whose local header names another file, or whose entries overlap, is
  listed; `unzip` and `extract_archive` refuse it (§9). Chosen by the user 2026-12-01 (gate 5, §25).

### 1.5 Errors

Path layer errors are one `Str` of the form `"<function>: <path>: <reason>"`, so `?` works in a `main` that returns
`Result[Unit, Str]` without `map_err`. A problem with one entry names the entry; a problem with the format gives a
byte offset. Pure layer errors start with the function's name, as std.compress's. The texts below are settled in
stage A1 (tests compare them) and go into the doc topic in A4. `<f>` is the function, `<name>` the entry name as
written (a NUL shown as `\0`), `N` a byte offset.

- Name rule and writers, `<f>: entry "<name>": <reason>`: `the name has a NUL byte`, `the name is absolute`,
  `the name has a backslash` (zip only), `the name has a .. component`; writers also `the name is empty`,
  `the name appears twice`, `an entry is a directory or a link, not both`, `a directory has no data`,
  `a link has no data; the target is link_target`, `the link target has a NUL byte`, `mode M is outside 0..=4095`.
- Aborts (mistakes in the code): `zip(entries, L) needs a level in 0..=9`, `unzip(data, L) needs limit >= 0`.
- `unzip`, whole archive: `this is gzip data: use gunzip(data), then untar for a .tar.gz`,
  `this is a tar archive: use untar`, `no end of central directory record: this is not a zip archive`,
  `multi-disk archives are not supported`, `output is larger than L bytes; pass a larger limit as unzip(data, limit)`,
  and with `at byte N`: `the zip64 end record is missing`, `the central directory size or offset does not fit the
  data`, `the central directory is too small for C entries`, `bad central directory record`, `a central directory
  record runs past the directory`, `the zip64 extra field is too short`, `an entry name is not UTF-8`.
- `unzip`, one entry, `unzip: entry "<name>": <reason>`: `bad zip64 size or offset`, `no local header at byte N`,
  `the data runs into the central directory`, `the local header names another file`, `its data overlaps entry
  "<other>"`, `encrypted entries are not supported`, `compression method M is not supported; std reads stored (0)
  and deflate (8)`, `the data is larger than the header says (S bytes)`, `the data is A bytes, the header says S`,
  `CRC-32 does not match`, `a directory entry has data`, `a symbolic link needs a UTF-8 target without NUL`, or
  std.compress's own `inflate: ...` text.
- `untar`: `this is gzip data: use untar(gunzip(data)?)`, `this is a zip archive: use unzip`, and with `at byte N`:
  `truncated header`, `truncated data`, `header checksum does not match`, `bad number`, `number too large`,
  `negative size`, `bad pax record`, `bad pax size`, `bad pax mtime`, `the <field> is not UTF-8` (name, link name,
  long name, long link name, pax key, pax path, pax linkpath), `sparse entries are not supported`, `multi-volume
  archives are not supported`; one entry: `hard link to "<target>", which is not an earlier file of the archive`,
  `a symbolic link needs a target without NUL`.

- Path layer, `<f>: <path>: <reason>`: the OS reason for a file that cannot be opened (`No such file or directory (os
  error 2)`), a policy refusal (`outside --allow-read=...` / `outside --allow-write=...`), and for the format by
  content `this is <fmt> data; std reads zip, tar and .tar.gz` (bzip2, xz, zstd, 7z, rar),
  `not a zip, tar or .tar.gz archive`, `the gzip data does not hold a tar archive`,
  `output is larger than L bytes; pass a larger limit as <form>`, `the name must end in .zip, .tar, .tar.gz or .tgz`.
  A problem with one entry on disk reads `<f>: <path>: entry "<name>": <reason>` with `the path leaves the
  destination`, `the link target leaves the destination`, `a file over an existing directory`,
  `a directory over an existing file`, `a link over an existing directory` or
  `the destination path now names another directory`. A bare other path in a `PermissionDenied` reads
  `<parent>: Permission denied (os error 13)`.

## 2. Entry names

One rule for every reader and every writer.

- A name is a **clean relative path**: not empty, no NUL, no `..` component, not starting with `/`.
- **Cleaning** before the rule: a leading `./` is dropped, repeated `/` collapsed, `.` components dropped, a
  trailing `/` dropped (in zip it marks a directory). A name that is empty after cleaning (`./`, the root entry of
  `tar cf x.tar .`) is skipped.
- **Refuse, never rewrite.** Stripping a leading `/` or a `..` is a guess at where a file should go, and tools guess
  differently.
- **zip: a backslash in a name is refused**: it is a separator for some tools and a character for others. **tar: a
  backslash is an ordinary character** (systemd unit names in root file systems carry them).
- **Names are valid UTF-8**, as `list_dir` requires. zip's Info-ZIP Unicode Path extra field is honoured. No CP437
  or other code page: std ships no tables ([sources](../sources.md) §8.1, no outside data).
- **Readers refuse unsafe names too, not only extraction.** A program that joins `e.name` to a directory by hand is
  then safe from traversal.
- **Duplicates.** Readers keep duplicate names in order; extraction lets the later one replace the earlier (tar's
  append semantics). Writers refuse them.

## 3. zip

Format facts in this section and the next are from general knowledge, not from a fresh reading (§10).

**Read**

- Methods 0 (stored) and 8 (deflate). Any other method is an error that names it.
- zip64 records. Data descriptors are fine: reading is driven by the central directory.
- Mode: the Unix mode of the external attributes when the maker is Unix, else 420 for a file and 493 for a
  directory.
- Symbolic links by the Info-ZIP convention: the Unix file type says link (octal 120000) and the content is the
  target.
- Time, first that is present: the extended timestamp extra field (0x5455) of the central directory, the NTFS extra
  field of the local header, then of the central directory (`list_archive` reads only the central one), the DOS fields
  read as UTC (std has no zone data; Go reads them the same way).
- Bytes before the first entry (a self-extracting stub) are allowed: the base is where the central directory
  actually starts minus the offset it states.
- DOS fields out of range are normalized as Go's `time.Date` does: DOS date 0 reads as 1979-11-30, in std and in Go
  (observed in A1).

**Refused**

- Encrypted entries and multi-disk archives.
- A local header whose name differs from the central directory's: two tools would see two different archives.
- Entries whose byte ranges overlap each other or the directory (the overlapping-file bomb of Fifield's paper).
- A size or CRC-32 that does not match after decoding.

**Write**

- The UTF-8 flag always. Method 8, or method 0 when deflate is not smaller. No data descriptors (sizes are known
  before the header is written).
- DOS time fields in UTC plus the 0x5455 extra field; the Unix mode; directories with a trailing `/`; links by the
  convention above.
- zip64 records only when a value needs them. Entries in the given order. No archive comment.
- The output depends only on the entries and the level.

## 4. tar

**Read**

- v7, ustar and pax headers. pax keys `path`, `linkpath`, `size` and `mtime` are used, other keys ignored, global
  headers skipped. GNU long name and long link entries (`L`, `K`) and base-256 numbers.
- The header checksum is checked; the signed sum of old writers is accepted too.
- **Hard links become files** with the content of the entry they name. A target not seen earlier in the archive is
  an error.
- **Devices and fifos** are left out by `untar` and `extract_archive` and shown by `list_archive` (all flags false).
  An error instead would make root-file-system tarballs unreadable with no way out, and a non-root `tar` cannot
  create them either.
- Volume labels are skipped.

**Refused**: sparse entries (GNU type `S`, `GNU.sparse.*` pax keys) and multi-volume archives.

**End of archive**: two zero blocks. Bytes after them are ignored, so concatenated archives stop at the first end
marker. An archive that ends at a header boundary without the zero blocks is accepted, and so is a last entry whose
data is complete but whose padding to 512 bytes is missing. Truncation inside a header or inside data is an error.

**Write**

- ustar, with a pax header only for the fields that do not fit (path, linkpath, size).
- Owner 0/0 with empty names, times in whole seconds, two end blocks, no padding to 10 KiB.

Other compressions (`.tar.bz2`, `.tar.xz`, `.tar.zst`) are out: std has gzip only.

## 5. Times and modes

- Both writers keep modification times to the second and **truncate**. Readers put into `modified_nanos` what the
  archive says, pax fractions included. A value outside a format's range is clamped, never an abort.
- Extraction applies the rwx bits only (`mode & 511`), given when the file is created so the process umask applies,
  as `tar x` does. Setuid, setgid and sticky are dropped. A directory always gets owner rwx, so its content can be
  written.
- File times are restored. Directory and link times are not (v1, §15).

## 6. Path safety on extraction

Two layers, with or without a run policy:

1. **The name rule** of §2.
2. **Every create runs under the beneath rules** of [capabilities](../capabilities.md) §4.3 with `dir` as the root:
   `..` cannot climb above it, a link is followed only while its target stays beneath it, an absolute target is an
   escape, and the check and the use are the same descriptors.

Why both: a lexical check of link targets is not enough. `sub/b -> ..` stays inside `dir` lexically; a later
`a -> sub/b/..` looks like `sub` lexically and is the parent of `dir` physically. The walk resolves `..` after a
link physically, so the second link is caught where it is used.

- **Link entries** are created when the target is relative and stays beneath `dir`, resolved from the link's own
  directory. Otherwise the extraction fails with an error naming the entry.
- **A file entry replaces** whatever non-directory is at its name: the old name is removed first, never written
  through (an existing link there is not followed). A file over an existing directory, or a directory over an
  existing file, is an error.
- `dir` is created when missing. Extraction stops at the first refused entry; what was written before it stays.
- **Under a run policy both hold**: the policy's verdict on `dir/name` and the beneath rule. `list_archive` needs
  read on `path`; `extract_archive` read on `path` and write for everything it creates; `create_archive` write on
  `path` and read on the tree. The effect is `fs` only; E0302 is unchanged.
- **Case-insensitive file systems**: two names that differ only in case land on one file inside `dir`. Nothing
  leaves `dir`.

The runtime already has the walk (`walk`, `beneath_open`, `Root`, `Place`, `checked_create`, `checked_make_dir` in
`lib/runtime.zt`), keyed on `Policy` and `Scope`. Stage A2 gives extraction a root of its own that is not a policy
grant; it stays internal (§8).

## 7. Limits and memory

- `limit` counts **decompressed bytes**: the deflate output of zip entries, the gunzip of a `.tar.gz`. The default
  is 1 GiB (std.compress's `MAX_OUTPUT`), the rule `gunzip` has. Over the limit is an `Err` that says to pass a
  larger limit; `limit < 0` aborts. A plain tar and stored zip entries are bounded by the file itself.
- The default applies to extraction onto disk too: a larger archive needs `extract_archive(path, dir, limit)`.
- **Deep names**: stage A3 measured 2000 levels at 40.7 s (macOS), cubic because `entry_place` re-walked every prefix.
  Fixed on branch `deepname`: `entry_place` walks to the first missing own name, then makes the rest as a chain from
  the parent descriptor. Numbers in §22. The walk holds at most 32 descriptors of the names it entered (§24), so re-extracting into an existing deep tree
  and an extraction under a write scope no longer run out of descriptors on Linux.

| Operation | Held in memory |
|---|---|
| list zip | the central directory |
| list plain tar | one header at a time (ranged reads skip the data) |
| extract zip | the directory plus one entry, packed and unpacked; stored entries 64 KiB at a time |
| extract or create plain tar | 64 KiB |
| create zip | one file's compressed bytes at a time |
| create `.tar.gz` | the tar and the compressed output (v1) |
| list or extract `.tar.gz` | the whole tar (v1; at most the limit) |

Entries larger than memory are fine in a plain tar and as stored zip entries. A deflated zip entry and a `.tar.gz`
are held whole in v1, because std.compress's decoder is whole-buffer and its incremental encoder accumulates its
output until the end. The fix is a resumable inflate inside std.compress ([deflate](deflate.md) §9); it is the
conditional stage A5.

## 8. std.fs additions

[fs_env](../fs_env.md) left setting the mode and times out with the archive stage as the trigger.

```
pub fn set_mode(path: Str, mode: Int) -> Result[Unit, FsError] uses fs
pub fn set_modified(path: Str, nanos: Int) -> Result[Unit, FsError] uses fs
pub fn symlink(target: Str, path: Str) -> Result[Unit, FsError] uses fs
pub fn read_link(path: Str) -> Result[Str, FsError] uses fs
```

- **Public, not internal.** std.archive is then written on public std.fs, and a tree copy (the S04 note of
  [shapes](../shapes.md)) can keep modes, times and links.
- The setters are named after the `FileInfo` fields they set. `symlink(target, path)` is the argument order of
  POSIX, Go, Python and Node.
- **Run policy.** `set_mode`, `set_modified` and `symlink` need the write right on `path`. A link's target is text
  and is not checked when the link is made; using the link later is walked as today. `read_link` needs the read
  right and acts on the name itself, as `lstat`.
- **Sandbox.** The directory write rule of [sandbox](../sandbox.md) already carries Landlock's `MAKE_SYM` and
  Seatbelt's `file-write*`; stage A2 pins both with a test.
- **System calls**, numbers to confirm against the kernel tables in A2: Linux arm64 / x86-64 `fchmodat` 53 / 268,
  `utimensat` 88 / 280, `symlinkat` 36 / 266, `readlinkat` 78 / 267; macOS the libSystem functions of the same
  names. The runtime already has `sys_fchmod` and `sys_lseek`.
- **Internal only**: a ranged read of a file (`sys_lseek` + `sys_read`) and the extraction root.

## 9. Differences from Go's `archive/zip` and `archive/tar`

Go's side was observed by running Go 1.26.5 on macOS on 2026-11-29 (black box, scratch programs, nothing committed),
except the `GODEBUG` settings, which are from Go's documentation, and the sparse row, which is from Go's documentation
(§10.2). The † row was observed in stage A1.

| Case | std.archive | Go | Why |
|---|---|---|---|
| names `../x`, `/abs` | refused by every reader and writer | accepted by default; refused only under `GODEBUG=zipinsecurepath=0` / `tarinsecurepath=0` | traversal is the bug class of this module; a default must be safe |
| a backslash in a zip name | refused | accepted | a separator for some tools, a character for others |
| zip local header name differs from the central directory's | refused by `unzip` and `extract_archive`; `list_archive` reads the central directory only and lists it (as Go, Python and `unzip -l`) | accepted, the content opens | two tools would extract two different files; a list names what an extraction would write |
| a name that is not UTF-8 | refused | raw bytes, `NonUTF8 = true` | `list_dir`'s rule; no code page tables in std |
| tar hard link | a file with the content of the entry it names | an entry of type `1`, size 0 | the program gets content, with nothing to resolve by hand |
| tar devices and fifos | left out by `untar` and extraction, shown by `list_archive` | entries | cannot be created without root; an error would block the whole archive |
| tar global pax header | skipped | an entry of type `g` | it is not a file |
| tar sparse entries | refused | expanded (documentation) | rare; a wrong hole map corrupts silently |
| zip entry that deflate does not shrink | stored | deflated (A1: a 4-byte entry from `Create` is `defN`) | smaller output |
| names `./a` and `.` | cleaned to `a`; `.` is skipped | returned as written | §2: one clean form for every reader |
| zip data descriptors | never written | written (`CreateHeader` sets flag bit 3) | sizes are known; strict front-to-back readers need them in the header |
| zip UTF-8 flag | always | only for non-ASCII names | names are always UTF-8: one rule |
| tar sub-second time on writing | truncated | rounded to the nearest second | one rule for both formats; a file never becomes newer than it is |
| owners and groups | not kept; written 0/0 | `Uid`, `Gid`, `Uname`, `Gname` | output depends only on the entries; §15 |
| decompressed size | limit, 1 GiB by default | none | bombs; `gunzip`'s rule |
| zip `0x5455` time | signed 32-bit | unsigned | one reading of the field; differs only after 2038 |
| a lone tar zero block | ends the archive | needs two | the reader stops where the data stops; a tar without end blocks is accepted either way |
| tar name ending in `/` | a directory, whatever the type | by type flag | §2: the name is the rule |
| unused tar header fields (owner numbers, pax and GNU metadata numbers, padding) | not checked | checked | nothing reads them; §15 |
| zip data descriptors on reading | not read | read and checked | sizes and CRC come from the central directory, which is checked against the data |
| zip central directory location | by its stated size | retried with base 0; a negative base accepted | one rule; a wrong stub base is an error |
| zip directory entries | CRC and size checked | skipped | a directory entry that lies is a corrupt archive |
| zip maker other than Unix | mode 420 (file) or 493 (directory), no link | attributes read | the attribute layouts of other makers are not a stable contract |
| trailing bytes after a deflate stream | an error | ignored | std.compress inflate is strict |
| tar writer, negative mtime | clamped to 0; pax only for path, linkpath and size | pax time record | write range 0..8589934591 (the 11-digit octal field) |

Same as Go, also observed: duplicate names are returned in order; DOS times are read as UTC and kept to whole
seconds; a tar without end blocks is accepted and truncation inside a header is an error; a tar of one 3-byte file
is 2,048 bytes (header, data block, two end blocks); the writer uses ustar and adds pax for a 300-byte name. Go's
default mode for a zip entry without one is rw-rw-rw-; ours is 420.

## 10. Sources

Clean room, [sources](../sources.md) §4.

**The design session did not re-read the specifications.** Format facts in this note are from general knowledge.
Stage A1 reads the specifications first; where they differ from this note, the specification wins and the note is
corrected. Go's behaviour in §9 was observed, as that section says.

To read in stage A1: PKWARE's APPNOTE.TXT (the .ZIP File Format Specification); ISO/IEC 21320-1; Info-ZIP's
extra-field document (`extrafld.txt`); IEEE Std 1003.1-2017 `pax` ("ustar Interchange Format", "pax Extended
Header"); the GNU tar manual's format chapters, as documentation; the package documentation of Go's `archive/zip`
and `archive/tar`; Python's `tarfile` "Extraction filters" and PEP 706; Fifield, "A better zip bomb" (WOOT 2019);
the Zip Slip disclosure (Snyk 2018); CVE-2007-4559 (Python `tarfile` traversal).

### 10.1 What the specifications say (stage A1, zip)

Read 2026-11-29: APPNOTE 6.3.10, Info-ZIP `extrafld.txt`, the Library of Congress summary of ISO/IEC 21320-1 (the
standard itself was not free), Go's `archive/zip` documentation, Fifield (WOOT 2019 paper). Corrections and
precisions to §3 and §5:

- **Unix mode and links are a convention, not APPNOTE.** APPNOTE 4.4.15 says only that external attributes are
  "host-system dependent"; the low byte is the MS-DOS attribute byte (0x10 directory). Mode in the high 16 bits and
  a link as file type 120000 with the target as content are the Info-ZIP convention, which §3 keeps.
- **Version needed** (4.4.3): 10 stored, 20 deflate and directories, 45 zip64. Our writer writes 20 or 45.
- **zip64** (4.5.3): fields of extra 0x0001 appear only for header values set to 0xFFFFFFFF (0xFFFF for the disk),
  in the order uncompressed, compressed, offset, disk. In the local header the extra holds both sizes. The zip64
  end record's size field counts the record minus its first 12 bytes (44 with no extensible data).
- **Flags** (4.4.4): bit 0 encrypted, bit 6 strong encryption, bit 13 encrypted central directory; all three are
  refused. Bit 3: local CRC and sizes are zero, a data descriptor follows (signature optional, readers must accept
  both); reading from the central directory needs neither.
- **Names** (4.4.17.1): no drive letter, no leading slash, forward slashes only. This backs refusing `\` in zip.
- **0x5455** (`extrafld.txt`): signed 32-bit Unix seconds; the central copy holds the flags byte and mtime only.
  The zip time range of the round-trip law is therefore 1901-12-13T20:45:52Z to 2038-01-19T03:14:07Z; outside it
  the writer clamps.
- **NTFS 0x000a** is described for the local header (`extrafld.txt`); Go reads it from the central directory. The
  reader takes the local one, then the central one; `list_archive` reads only the central one (§1.4, 2026-12-01).
  Units 100 ns since 1601-01-01 UTC, attribute tag 1, size 24 (mtime first).
- **Unicode Path 0x7075**: version 1, then the CRC-32 of the header's name, then the UTF-8 name. A CRC that does not
  match the header name means the field is ignored.
- **DOS time**: APPNOTE gives only "MS-DOS format, 2-second precision, years from 1980"; the bit layout and the
  1980-2107 range are the MS-DOS convention.
- **ISO/IEC 21320-1**: stored or deflate, no encryption, UTF-8 names, no spanning. Our writer's output fits it.
- **Go's documentation** says nothing on reading data before the archive (only `Writer.SetOffset`); the
  self-extracting stub row of §3 is pinned by a black-box run, not by Go's text.
- **Fifield**: the paper's check is "look for overlapping files" inside the parser; the local/central name mismatch
  is a compatibility row (Python and libarchive reject it, Go accepts it). Both stay refused.

### 10.2 What the specifications say (stage A1, tar)

Read 2026-11-29: POSIX.1-2017 `pax` ("ustar Interchange Format", "pax Extended Header"), the GNU tar manual (format
chapters, partly through a mirror; the current "Extensions" page could not be fetched), libarchive's `tar(5)` man
page (documentation text), Go's `archive/tar` documentation, Python's extraction filters and PEP 706, NVD
CVE-2007-4559. Corrections and precisions to §4:

- **Numeric fields** end in one or more spaces or NULs (POSIX); early writers pad with leading spaces (`tar(5)`).
  The reader skips leading spaces and stops at a space or NUL. Our writer: `w-1` octal digits and a NUL; the
  checksum as 6 digits, NUL, space (the specifications give no exact checksum terminator).
- **Checksum**: unsigned byte sum with the field counted as 8 spaces; "robust readers compute it both ways"
  (`tar(5)`), so the signed sum is accepted too.
- **name, linkname, prefix** may fill the field with no NUL. A prefix whose first byte is NUL is ignored. The old GNU
  header (magic `ustar  \0`) has no prefix: bytes 345.. hold atime, ctime and the sparse map.
- **Typeflags**: `\0` and `7` read as `0`. An unknown type is read as a regular file (POSIX: extracted as a regular
  file). GNU `N` (obsolete long names) is skipped, as `tar(5)` says readers do; GNU `D` (dumpdir) is a directory.
- **Hard links**: size 0 in ustar, but pax allows data after a type `1` header; the reader skips `size` bytes for
  every type.
- **pax**: the record length counts the whole record; the last duplicate key wins; an empty value deletes the field
  (the ustar value then holds). mtime has an optional fraction; a leading `-` is not portable (POSIX rationale) but
  is read. A global `g` header applies to later entries in POSIX; std.archive skips it (§9), so a global `path` or
  `mtime` has no effect.
- **End of archive**: GNU tar ignores a missing end marker silently; POSIX does not say what readers do. The reader
  stops at the first zero block.
- **GNU `L`/`K`**: the data is the name; the reader takes it up to the first NUL. Base-256: high bit of the first
  byte set, the rest two's complement (`tar(5)`, not in the GNU manual pages that were read).
- **Sparse**: old GNU `S` and pax keys `GNU.sparse.*` (versions 0.0, 0.1, 1.0) are refused. Go expands sparse files
  on reading, so the † row of §9 is settled: Go reads them, std.archive refuses them.
- **Python's `data` filter** refuses absolute names, names and links that leave the destination, and device files,
  and clears setuid, setgid and sticky: the same verdicts as §5 and §6.

Not opened, ever: the source of Go's archive packages, Info-ZIP, libarchive, GNU tar, Python's `zipfile` and
`tarfile`, miniz, the Rust zip and tar crates, busybox. Implementation sessions read this note, the documents above
and Zontan's own code.

## 11. Bars

No baseline is measured yet: stage A3 measures Go before any tuning, as std.csv did.

- **Against** Go 1.26.5 `archive/zip`, `archive/tar` and `compress/gzip`, Linux arm64 container, `ZONTAN_CPUS=1`,
  median of 5. The Go program does the same work: `os.Root` for extraction, modes, `Chtimes`.
- **Corpus** built at test time, nothing third-party committed: `tree` (the files of the local GOROOT/src: many
  small files) and `large` (the five files of the deflate corpus).
- **Rows**: list, extract and create, each for zip, tar and tar.gz; `unzip` + `zip` and `untar` + `tar` in memory.

| Bar | Gate |
|---|---|
| Time | <= 1.0x Go on every row |
| Peak RSS | <= Go's on the zip and plain tar rows; `.tar.gz` recorded, not gated (known cause: the whole tar in memory, §7) |
| Size | zip and tar.gz output <= Go's at level 6 |
| Code | std.archive adds at most 40 KiB of code to a stripped arm64 binary beyond std.compress (budget, new module) |
| Build | `zontan build std.archive --test` <= 0.3 s on macOS (budget) |
| Tokens | eval task 041 (§13): Zontan output tokens per pass <= Go's on Large and on Mid effort low, 8 runs each, pass and first-attempt rates no lower than Go's |

The agent runs of the token bar cost the user and wait for the user, as 034's do.

## 12. Oracle and tests

`tests/archive_oracle/`: development only, the local Go and the host's `unzip` and `tar` as black boxes.

| Check | What |
|---|---|
| Go writes, Zontan reads | generated archives. zip: stored, deflated, data descriptors, zip64 by entry count, UTF-8 names, directories, modes, links, times. tar: USTAR, PAX, GNU, long names and links, hard links, pax records, negative times. Same entries and content digests as Go's own reading |
| Zontan writes, others read | generated entry lists; Go, `unzip -t` / `unzip -l` and `tar -tvf` read them back |
| Mutants of valid archives | bit flips, truncations, edited sizes, offsets and name lengths, 100,000 per format. Never an abort. When Zontan accepts, Go accepts with the same content. When only Go accepts, the reason is a row of §9. Target: 0 unexplained |
| Hostile corpus | made by our generator: `../x`, `a/../../x`, `/abs`, `a\..\x`, NUL, empty and `.` names; a link then a write through it; a hard link to outside; an absolute link target; overlapping zip entries; lying sizes; pax `path` and GNU long names with `..`; setuid modes; device entries; duplicates; names differing in case; a name longer than the OS allows; 10,000 levels. Each gives its documented verdict, and a sentinel tree around the destination is unchanged |
| Capability matrix | `tests/capabilities/matrix` gains rows for the three path functions and the four std.fs functions |
| Mutation adequacy | single-operation mutants of the name rule, octal and base-256 parsing, the checksum, zip offset and zip64 arithmetic and the pax parser all fail the suite |
| Compiler oracles | `--no-opt` and the x86-64 golden run the module tests |
| Module tests | hand-built archives for each row of §2-§5, the round-trip laws of §1.3 and §1.4, every error text of §1.5 |

## 13. Eval task and probe

- **Eval `042-repack`.** `repack <input> <output>` reads a `.zip`, `.tar` or `.tar.gz` (by content), drops junk
  (`.DS_Store`, `__MACOSX/`, `*.tmp`), prints `size sha256 name` per kept file in name order, and writes the output
  in the format its name says. A hostile input (a traversal name) or a malformed archive prints one line on stderr,
  exits 1 and writes no output file. Hidden tests check stdout, the exit code and the output archive read back by
  the harness. References in Zontan, Go and Python.
- **Probe `bench/shapes/s42-archives`**: create from a tree, list, extract into a new directory, compare the trees.
  S42 becomes `std` with the proofs `eval 041, bench/shapes/s42-archives`.
- **Meter** after A4: 80 of 105 = 76.2% (std + process 83 of 105 = 79.0%; writable 93 of 105 = 88.6%); weight-3
  shapes 20 of 21. The meter's own run decides the numbers.

## 14. Stages

| Stage | Scope | Routing |
|---|---|---|
| A1 | the specifications of §10 read first. Pure layer in Zontan: the two structs, constructors, `zip`/`unzip`/`tar`/`untar`, the name rule, limits, messages, module tests; loader list, E0204 hints and `COMPRESS_HINT`; `--no-opt` and x86-64 golden. No runtime change | large high |
| A2 | std.fs `set_mode`, `set_modified`, `symlink`, `read_link` (three targets, policy rows, sandbox test); internal ranged read and extraction root; `list_archive`, `extract_archive`, `create_archive`; capability matrix | large high |
| A3 | oracle, hostile corpus, mutants, bench and bars, results into this note | mid medium |
| A4 | `lib/doc/std.archive.md` and the std.fs rows, SPEC §9 row, eval 041 with three references, probe, shapes S42, goals row 22 and the meter, merge | mid medium |
| A5 (conditional) | resumable inflate inside std.compress: `.tar.gz` and big deflated zip entries in constant memory. Trigger: a program or eval task hits the limit, or the user wants the `.tar.gz` memory row gated | large high |

Each stage is verified in Docker, `--mac` and the x86-64 golden before merge.

A1's compiler edit: `compress_guesses()` in `compiler/check.zt` lists `std.zip` today and `COMPRESS_HINT` says "zip
archives are not in std". `std.zip` moves to the archive hint and that sentence is rewritten in the stage that makes
it false; `lib/doc/std.compress.md` points to std.archive in A4.

## 15. Out of scope

Each can be added later without changing what a program written today means ([direction](../direction.md) §6.4):

- Encryption; methods other than stored and deflate; bzip2, xz, zstd; split archives; sparse files.
- Owners and groups; extended attributes and ACLs; code pages other than UTF-8.
- Reading one entry from an archive file without the others, and listing a `Bytes` archive without decoding:
  `unzip(read_bytes(path)?)` and `find` do both in memory.
- Directory times; hard links created as links; appending to an archive.
- A public root handle in std.fs; a public ranged read.
- An octal literal `0o755`: a SPEC §2 addition and a pre-freeze syntax point, not decided here.

## 16. For the user

Flags, not questions: the points most likely to be wanted otherwise.

1. A `.tar.gz` is held whole in memory in v1 (default limit 1 GiB). Stage A5 fixes it and is conditional.
2. Four new public std.fs functions (§8).
3. `zip` and `tar` return `Result`, unlike `gzip` (§1.3).
4. The 1 GiB default applies to extraction onto disk too; a larger archive needs
   `extract_archive(path, dir, limit)`.
5. No octal literal: modes are written 420 and 493.

## 17. Example

Syntax checked with `bin/zontan check` against local stubs on 2026-11-29. The file is `arc.zt` (a module file is
named after its module, E0206).

```
module arc

import std.env (args)
import std.io (print)
import std.archive (list_archive, extract_archive, create_archive)

fn main() -> Result[Unit, Str] uses env, io, fs {
    match args() {
        ["list", path] => {
            for entry in list_archive(path)? {
                print("${entry.size}\t${entry.name}")
            }
        }
        ["extract", path, dir] => extract_archive(path, dir)?,
        ["create", path, dir] => create_archive(path, dir)?,
        _ => return Err("usage: arc list <archive> | extract <archive> <dir> | create <archive> <dir>"),
    }
    Ok(())
}
```

The pure layer: an archive built from generated content, one file read out of a `.tar.gz`, and the round-trip law.

```
fn bundle(report: Str, rows: Bytes) -> Result[Bytes, Str] {
    zip([file_entry("report.txt", to_bytes(report)), file_entry("data/rows.csv", rows)])
}

fn manifest(path: Str) -> Result[Str, Str] uses fs {
    let packed = read_bytes(path).map_err(fn(e) { "${e}" })?
    let entries = untar(gunzip(packed)?)?
    let found = entries.find(fn(e) { e.name == "package/package.json" }).ok_or("${path}: no package.json")?
    to_text(found.data).ok_or("${path}: package.json is not UTF-8")
}

test "what zip writes, unzip reads" {
    let entries = [file_entry("a.txt", b"hello"), dir_entry("empty"), link_entry("latest", "a.txt")]
    assert unzip(zip(entries)?) == Ok(entries)
    assert untar(tar(entries)?) == Ok(entries)
}
```

## 18. Results: stage A1

Built 2026-11-29 on branch `archives` (Mac, arm64).

- **Module tests**: 36 `test` blocks in `lib/std/archive.zt`, green optimized and with `--no-opt`. Hand-built
  archives cover v7, old GNU, base-256, both checksums, pax records (last key wins, fractions, negatives, empty
  values), GNU `L`/`K`/`N`, hard links with data, devices, fifos, sparse, multi-volume, the end rules; zip64 both
  ways (a forced-zip64 writer path, also behind a stub), the stub base, data descriptors, lying sizes, CRC-32,
  overlaps, the name mismatch, encryption, methods, multi-disk, Unicode Path, the three time sources, DOS
  normalization, hosts other than Unix, and every error text of §1.5 that a test can reach.
- **Mutation adequacy**: `tests/archive_mutants.sh`, 35 single-operation mutants of the name rule, octal and
  base-256 parsing and writing, the checksum, tar padding, hard links, the pax parser, zip offsets, zip64 reading,
  writing and the locator, overlap, the local name check, the limit, CRC-32, DOS and NTFS times: 35 caught. Two
  survived the first run (an `8` read as an octal digit; the checksum field's last byte) and got tests.
- **Build**: `zontan build std.archive --test` 0.24 s on macOS (budget 0.3 s): met.
- **Code**: a program using `zip`, `unzip`, `tar`, `untar` has 162 KiB more `__text` than one using only
  std.compress (macOS arm64, stripped; 165,496 bytes). Budget 40 KiB: **missed**. Not from `deflate` with a variable
  level (+1.3 KiB, measured); the cause is not analysed. Stage A3 measures it on Linux and finds the cause.
- **Black box on the Mac** (Go 1.26.5 scratch program, host `unzip` 6.00, bsdtar; nothing committed):
  - Ours read by others: `unzip -t` and Go read our zip (deflated, stored, directory, link, mode 0600, UTF-8
    names, a 2023 time) and a 70,000-entry zip64 zip with no difference from our own reading; bsdtar lists and
    extracts our tar (pax long name, long link target); Go reads it the same as we do.
  - Others read by ours: Go's zip (deflate, stored, link, UTF-8 name, 70,005 entries with zip64 records), host
    `zip -ry` (links, modes, the UT field) and a streamed `zip -` with a data descriptor; Go's PAX and GNU tars,
    bsdtar's ustar, pax, gnutar and v7. Differences are rows of §9 only: Go's default mode 0666, hard links, fifos,
    `./` names. Times matched to the nanosecond, DOS date 0 included.

- **Verify** on afec752: Docker `verify: ok` (golden 827/827, wasm 376, fuzz 1-5 0 mismatched), `--mac`
  `verify: ok` (golden 836/827, wasm 376), x86-64 golden 1232/0. The wasm golden skips std.archive, as std.compress.

## 19. Results: stage A2

Built 2026-11-30 on branch `archives` (Mac, arm64); head after the verify fix is the commit that names
`std.archive` in two expected module lists.

- **Mutation adequacy**: `tests/archive_mutants.sh` 43 of 43 caught: the 35 of A1 and 8 of the path layer
  (link-depth, link-absolute, beneath-escaped, beneath-granted, replace-unlink, replace-over-dir, dir-over-file,
  archive-itself), made in a copy of `lib/runtime.zt` and `lib/std`, each run against both `archive_paths` cases.
- **Capability cases**: `archive_paths` (scoped) and `archive_paths_open`: same output on macOS, Linux arm64 and
  x86-64 (built `--target linux-x86-64`, run in amd64 alpine), and with `--no-opt`. Matrix rows `list_archive`,
  `extract_archive`, `create_archive` blessed on macOS and Linux arm64. macOS differs in the `tail` mode like the
  older `make_dir` rows (Seatbelt refuses the parent of a missing grant).
- **Corrections**: the destination that moved under the extraction (a link replaced a directory of the textual
  path) has its own reason; `.tar.gz` create holds the tar and the compressed output; the eval task is `042-repack`
  because main took 039 and 040.
- **Verify**: module tests 36/0 optimized and `--no-opt`; Docker `verify: ok` (first run failed on two expected
  files from main that listed the std modules without `std.archive`: fixed); `--mac` `verify: ok` (golden 858/0,
  wasm 398/0); x86-64 golden 1247/0.

## 20. Results: stage A3

Built 2026-11-30 on branch `archives` (Mac arm64 for the oracle and code size; Linux arm64 Docker for the bench).

- **Oracle** (`tests/archive_oracle/run.sh`): Go writes and mutates, std.archive reads, `oracle.go compare`. 100,000
  archives per format: 0 unexplained differences. 300 archives written by std.archive and read back by Go,
  `unzip -t` and `tar -tvf`: 0 failures. The explained differences are the last ten rows of §9.
- **Hostile corpus** (`hostile.go`, `check.zt hostile`): 41 cases (42 after §22 adds `tar-deep-2000`), 0 failures, the sentinel tree unchanged.
- **Deep names (finding, not fixed)**: see §7. The corpus uses 400 levels (`HOSTILE_DEPTH` raises it). Stage A4
  decides between walking once in `entry_place` and a depth cap; a cap is a design change.
- **Code size**: macOS arm64, stripped, program using the function minus a std.compress-only base: `unzip` +100,244 B,
  `untar` +82,516, `zip` +49,140, `tar` +49,892, all four +190,220 (404 functions; largest `tar_item` 11.9 KB,
  `central_record` 8.6 KB). The added `__text` is std.archive's own code, not reachability. `--no-opt` +134 KB, so the
  optimizer adds about 37 KB (27%). Linux arm64 ELF file size, all four minus base: +159.8 KB. The 40 KiB budget was a
  guess below the real size: **missed**, no cheap fix.
- **Bench** (`bench/perf/archive/run.sh`, 5 runs, median, GOMAXPROCS=1, ZONTAN_CPUS=1, alpine arm64 in Docker; corpora
  `tree` = Go's `src`, 150 MB, 11,410 files, and `large` = the deflate corpus). Ratios are std.archive / Go.

| Row | tree time | tree RSS | large time | large RSS |
|---|---|---|---|---|
| create-zip | 0.76 | 0.40 | 0.81 | 0.52 |
| create-tar | 0.46 | 0.42 | 0.99 | 0.66 |
| create-tgz | 0.29 | 0.38 | 0.17 | 0.41 |
| list-zip | **4.43** | 0.77 | **2.74** | 0.33 |
| list-tar | 0.50 | 0.55 | **1.04** | 0.29 |
| list-tgz | 0.58 | 0.60 | 0.56 | 0.55 |
| extract-zip | 0.47 | **1.13** | 0.41 | **4.47** |
| extract-tar | 0.49 | 0.01 | 0.53 | 0.01 |
| extract-tgz | 0.47 | 0.57 | 0.54 | 0.55 |
| memory-zip | **1.10** | 0.77 | **1.05** | 0.62 |
| memory-tar | **1.33** | 0.50 | **2.06** | 0.51 |

  - Output sizes: zip 36,451,095 vs 36,961,607 B (tree), 20,476,334 vs 20,741,645 (large); tgz 30,965,059 vs
    31,012,371, 20,485,339 vs 20,507,364: **met** (not larger than Go on any row).
  - **Time bar (<= 1.0x every row) MISSED** on: list-zip (both corpora), memory-zip, memory-tar (both), large list-tar
    (1.04). All extract and create rows except large create-tar (0.99, within noise) are faster.
  - **RSS bar (<= Go on zip and plain tar rows) MISSED** on extract-zip: 1.13x on `tree`, 4.47x on `large`
    (35 MB vs 7.9 MB), because a deflated entry is held whole (§7). The fix is the resumable inflate of stage A5.
  - The extract rows' result-byte column is 0 for std.archive (the bench program does not report it); sizes are
    checked by the oracle, not by this column.
  - Build bar 0.24 s (A1): met. Tokens bar waits for eval 041 (A4).

## 21. Results: stage A4

Built 2026-11-30 on branch `archives`.

- **Deep names: not fixed in A4**, fixed afterwards, see §22.
- **Doc topic** `lib/doc/std.archive.md` (example checked with `zontan test`), a `topics` line, the std.fs rows of
  `set_mode`, `set_modified`, `symlink` and `read_link` in `lib/doc/std.fs.md`, the SPEC §9 row, and the pointer in
  `lib/doc/std.compress.md`. `compiler/stdlib.zt` regenerated by `tools/embed.zt`.
- **Eval task 042-repack** (`bench/tasks/042-repack`): `repack <input> <output>` reads a zip, tar or `.tar.gz` by
  content, drops junk, prints `size sha256 name` and writes the output in the format its name says. 50 cases
  (all nine input/output format pairs, format by content, `./` names, byte order, junk edge rules, an empty archive,
  1,500-entry and 3 MB inputs, truncated and corrupt archives, `..` and absolute names in zip and tar, bad output
  names, usage errors). Each success case reads the output archive back with Python's `zipfile` and `tarfile`; each
  failure case checks that no output file exists (`Case.after` in `bench/blackbox.py`). References in Zontan, Go and
  Python all pass 50 of 50. Two cases came from the references: an empty input file is an error (std reads an empty
  tar as an archive with no entries, as Go does, so the task says it is an error), and a tar cut inside the data of an
  entry is the truncation case (a cut in the padding of a small last entry is accepted by std and by Go). The agent
  runs of the tokens bar (§11) wait for the user.
- **Probe** `bench/shapes/s42-archives`: create a zip and a `.tar.gz` from a tree, list, extract into a new
  directory, compare file by file. The meter reads S42 as `std`: 76.2% weighted (31 of 44 shapes), std + process
  79.0%, writable 88.6%, weight-3 shapes 20 of 21 (open: S43), as §13 predicted.
- **Missed bars** (all in the goals table): time on list-zip, memory-zip, memory-tar and large list-tar, peak RSS on
  extract-zip, code size, deep names. The list-zip 4x was not looked at in A4.

## 22. Results: deep names

`entry_place` drives the walk itself and, at the first ENOENT on one of the entry's own names, closes the walk and
makes the remaining names per level (policy check, `mkdirat`, `openat` with O_NOFOLLOW). A link target that is
missing stays an error and nothing is made there.

| Case (`extract_archive`, one entry `d/`*N + `f`) | Before | After |
|---|---|---|
| macOS, no policy, 1000 levels | 3.8 s | 0.67 s |
| macOS, no policy, 2000 levels | 40.7 s | 4.6-4.8 s (raw `mkdirat` descent from a parent fd: 5.4 s, the kernel floor) |
| Linux arm64, `ulimit -n 1024`, 1000 levels | 430 ms | 18 ms |
| Linux arm64, 2000 levels | EMFILE | 56 ms |
| macOS, `--allow-write` scope, 1000 levels | 6.6 s | 3.6 s |
| macOS, `--allow-write` scope, 2000 levels | 31.8 s | 4.6 s after §23 (was 31.8 s: policy walk per made directory, O(n^2)) |
| Linux, `--allow-write` scope, 2000 levels | EMFILE | EMFILE, ok after §24 (80 ms) |

Checks: hostile corpus 42/0 (macOS, new `tar-deep-2000` bounded at 20 s), `archive_paths` golden with two new lines
(dangling link, chain through a link), `tests/archive_mutants.sh` 44/44, capability matrix identical on macOS and
Linux arm64. The scoped-write cost was fixed in §23.

## 23. Results: scope check per chain

User decision 2026-11-30: under a write scope `made_chain` checks only the first missing prefix and the final path
(`granted_place` on the full name), not every made directory. A directory below a granted one is granted, `openat`
uses O_NOFOLLOW, and the final check still runs on the whole name. The only race left is a rename of the first made
directory between two `mkdirat` calls, which can leave empty directories made under the swapped parent but cannot
place a file outside the scope (the final check sees it).

| Case (macOS, `--allow-write=<dir>`, one entry `d/`*N + `f`) | §22 | Now |
|---|---|---|
| 1000 levels | 3.6 s | 0.8 s |
| 2000 levels | 31.8 s | 4.6 s (the no-policy figure) |

A scope root whose path plus the name exceeds `PATH_MAX` (4096) still fails with `File name too long`, as before.
Capability matrix identical on macOS; `archive_mutants.sh` 44/44.

## 24. Results: walk descriptors bounded

Cause of the Linux EMFILE left in §22: the runtime walk (`Walk.dirs` in `lib/runtime.zt`) held one descriptor per
level entered beneath a root, so that `..` goes back to the exact parent. Two walks reached 2000 levels:
`entry_place` re-extracting into an existing tree, and `granted_place` checking the whole `dir/name` under a write
scope (every scoped extract). Any scoped fs call on a deep path had the same limit.

Fix: the walk keeps at most `OPEN_DIRS_HELD` (32) descriptors of the names it entered; entering a 33rd closes the
oldest. Roots, the current directory and `/` are never closed. A climb onto a closed level re-opens it from the
nearest open ancestor through the recorded names (`openat` with O_NOFOLLOW and O_DIRECTORY), again keeping 32. A
re-opened directory is reached the way it was first entered, a recorded name beneath a held descriptor with no link
followed, so it stays beneath the root; a concurrent rename can make it another directory beneath, never one outside.

| Case (one entry `d/`*2000 + `f`, extracted twice) | Before | After |
|---|---|---|
| Linux arm64, `ulimit -n 1024`, no policy | first ok, second EMFILE | ok, 40 ms |
| Linux arm64, `ulimit -n 1024`, `--allow-write` | first EMFILE | ok, 80 ms |
| macOS, no policy (median of 5, interleaved) | 4.61 s | 4.51 s |
| macOS, `--allow-write` (median of 5, interleaved) | 4.82 s | 4.69 s |

Tests: `archive_paths` gained four lines (a `make_dir` that climbs 40 distinct names, links that climb 40 and 300
levels, a 300-level name extracted twice); `tests/archive_mutants.sh` runs the path cases under `ulimit -n 256`, which
the old runtime fails, and four walk mutants (close skipped, re-open skipped, wrong name, re-open window) are caught:
48/48. `tests/archive_oracle/run.sh` runs the hostile corpus a second time under `--allow-read` and `--allow-write`
of its directory: 42/0 on macOS and on Linux arm64 (`ulimit -n 1024`), where the old runtime fails `tar-deep-2000`.

Limit kept: under a scope the whole `dir/name` is one path, so it must stay below `PATH_LIMIT` (4096 bytes) as §23
says; the scoped hostile run uses a short directory name for that reason. Outside every root (the walk before it
reaches one) entered directories are still held one per level; no archive call walks there.


## 25. Results: gate 5 rows

Linux arm64 Docker, `GOMAXPROCS=1`, `ZONTAN_CPUS=1`, median of 5 runs per process, median of 3 rounds; ratio
`std.archive` / Go. Head a155d3a (central-only `list_archive` 03ef5dd, `le32` inlined in codegen 6020acf, tar writers).

| Row | §20 | Now | Go µs / Zontan µs |
|---|---|---|---|
| list-zip tree | 4.43 | 0.81 | 3436 / 2794 |
| list-zip large | 2.74 | 0.96 (101 runs x 3 rounds, noise ±15 µs) | 170 / 163 |
| memory-zip tree | 1.10 | 1.07 | 2,067,601 / 2,218,486 |
| memory-zip large | 1.05 | 1.05 | 796,545 / 834,516 |
| memory-tar tree | 1.33 | 1.47 | 130,286 / 191,053 |
| memory-tar large | 2.06 | 1.63 | 37,560 / 61,239 |
| list-tar large | 1.04 | about 1.0 (Zontan 260-340 µs, Go 263-305 µs) | 305 / 338 |
| list-tar tree | 0.50 | 0.48 | |
| create-tar large | 0.99 | 0.98 | 64,576 / 63,654 |
| create-tar tree | 0.46 | 0.42 | |
| create-zip, create-tgz, list-tgz, extract-zip, extract-tar, extract-tgz (large / tree) | | all met (0.18 to 0.80) | |
| extract-zip RSS | 1.13 / 4.47 | 1.17 / 4.61 | accepted row |

Causes, measured with perf and strace:

- memory-zip: about 80% of samples are in `std.compress` deflate level 6 (`longest_match` 42%, `parse_lazy` 12%,
  `insert_run` 7.5%, `decode_huffman` 7.5%, `rt.new_list` 3.7%). The archive layer is not the cost; it is the
  per-entry deflate cost on 11k small entries (deflate note §10.4). Accepted with that cause.
- memory-tar: `rt.copy_bytes` 12%; most of the rest is kernel page-fault work (about 70%). Each large `Bytes` buffer
  is a fresh mapping (12 mmap and 14 munmap per run) returned on free, so every page is faulted and zeroed again; Go
  reuses its heap (RSS 333 MB against 152 MB large, 849 MB against 419 MB tree). The fix lies in the runtime
  allocator (keep freed large blocks or prefault), outside this row. Accepted with that cause.
- list-tar large: one 64 KiB window read per header of a 5-entry archive where Go reads 512 bytes; the gap is inside
  run-to-run noise. Accepted as within noise.

Found and fixed on the way: `create-tar large` was 1.20x on main since A3 (1.28x with the `tar()` change alone). The
tar writers now append `tar_head`, `entry.data` and `block_padding` to the output instead of building a member first
(one copy of the data, not two); `create_archive` entries under `WINDOW` (64 KiB) keep the built `tar_member`.

Notes on 03ef5dd:

- `plain_directory_in_short_tail` accepts a plain end record only with `found.end >= LOCATOR_SIZE`. No test or mutant
  covers it; it needs a zip64 archive or a comment of about 1 KiB crafted at the edge.
- `extract_archive(path, "")` now fails from `archive_root("")` instead of listing.
- Part (d) of the experiment patch was not needed.

Tests: `bin/zontan test std.archive` 37/37, `archive_mutants.sh` 52/52 on macOS (`ulimit -n 256`), large created tars
extract byte-identical with host tar.
