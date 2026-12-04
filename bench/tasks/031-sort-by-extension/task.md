# Sort a folder by extension

Write a command-line program `sortdir` that tidies one folder by moving its files into one subfolder per extension.

```
sortdir <dir>
```

It looks at the entries directly in `<dir>` (not in its subfolders), in byte order of their names, and for each:

- A directory or a symbolic link (to anything, even a missing target) is left where it is and prints nothing.
- A regular file of 0 bytes is deleted and prints `REMOVED <name>`.
- Any other regular file is moved into `<dir>/<group>/` and prints `MOVED <name> -> <group>/<new name>`.

The group is the file's extension in lowercase: the text after the last `.` of the name, when that `.` is neither the
first nor the last character of the name. Every other name (`README`, `.bashrc`, `notes.`) has the group `other`.
Lowercase only changes `A`-`Z`. The group folder is created when it does not exist yet; you may assume no regular
file in `<dir>` has the name of a group folder it needs.

The new name is the file's own name when `<dir>/<group>/` has no entry of that name. Otherwise it is the first free
name of `<stem>-2<suffix>`, `<stem>-3<suffix>`, ...: for a name with an extension `<stem>` is the name before the last
`.` and `<suffix>` is the `.` and the extension as written (`photo.JPG` becomes `photo-2.JPG`); for a name in `other`
`<stem>` is the whole name and `<suffix>` is empty (`.bashrc-2`). Entries already in a group folder count, including
ones moved there earlier in the same run.

A move must keep the file itself: its content, permission bits and modification time stay as they were. Moving is
within the same file system.

Last, it prints `<n> moved, <m> removed` and exits 0.

Example, for a folder with `a.TXT` (3 bytes), `b.txt` (0 bytes), `README` (5 bytes), `img` (a directory) and
`txt/a.TXT` already present, it prints

```
MOVED README -> other/README
MOVED a.TXT -> txt/a-2.TXT
REMOVED b.txt
2 moved, 1 removed
```

## Errors

Exit 2, nothing on stdout:

- A wrong number of arguments: a line starting with `usage:` on stderr.
- `<dir>` that does not exist or is not a directory: a line starting with `error:` on stderr.
