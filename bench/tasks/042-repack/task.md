# Repack an archive without its junk

Write a command-line program `repack` that reads an archive, drops junk files, lists what is left and writes the rest into a new archive.

```
repack <input> <output>
```

## Input

`<input>` is a `.zip`, a `.tar` or a gzip-compressed `.tar` (`.tar.gz`). The format is found from the content, never from the file name. Entries are files, directories and symbolic links.

A leading `./` is not part of an entry name (`./a.txt` is `a.txt`); an entry whose name is empty after that is ignored. A name ending in `/` is a directory.

**Junk** is a file whose name ends in `.tmp`, a file whose last path component is `.DS_Store`, and every entry whose name starts with `__MACOSX/`.

**Kept** entries are the files that are not junk. Directories and symbolic links are dropped.

## Output

Stdout, one line per kept file, ordered by name in byte order, each line ending with `\n`:

```
<size> <sha256> <name>
```

`<size>` is the size of the content in bytes, `<sha256>` its SHA-256 as 64 lowercase hex digits, `<name>` the entry name (it may contain spaces and is the rest of the line). No kept file prints nothing.

`<output>` is written in the format its name says: `.zip`, `.tar`, or `.tar.gz` (also `.tgz`). It holds exactly the kept files, with the same names and content, in the order of the listing. File times and modes are not checked.

## Errors

Exit 1, nothing on stdout, a line on stderr starting with `error:`, and no output file written:

- the input cannot be read, or is an empty file;
- the input is not a zip, a tar or a gzip-compressed tar, or is damaged: a truncated or corrupt archive, a failed checksum or size check;
- an entry name is unsafe: it has a `..` component or starts with `/` (checked for every entry, junk included);
- the output name does not end in `.zip`, `.tar`, `.tar.gz` or `.tgz`.

Exit 2, nothing on stdout, a line on stderr starting with `error:`: not exactly two arguments.
