# Signed manifest

Write a command-line program `manifest` that signs the contents of a directory and later checks the directory against
the signed list.

```
manifest build <dir>
manifest check <dir> <manifest_file>
```

The signing key is the value of the environment variable `MANIFEST_KEY`, used as the HMAC key as its UTF-8 bytes.

## build

Prints, for every regular file under `<dir>` (all levels), one line `<sha256>  <path>`: the SHA-256 of the file's
bytes as 64 lowercase hex digits, two spaces, and the path relative to `<dir>`, with `/` between names. Lines are
sorted by path, comparing bytes. Directories are not listed, and a directory with no files adds no line. Then it
prints one last line

```
signature: <base64>
```

where `<base64>` is the standard padded base64 (RFC 4648 section 4) of the HMAC-SHA-256 of all the lines before it,
each followed by its newline, under the key. Files can be large: do not hold more than one file's worth of memory,
and a 50 MB file must not take more than a few seconds.

Example, for a directory with `a.txt` containing `abc` and `sub/b.txt` containing `x`, and the key `k`:

```
ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad  a.txt
2d711642b726b04401627ca9fbac32f5c8530fb1903cc4db02258717921a4881  sub/b.txt
signature: <base64 of the HMAC-SHA-256 under "k" of the two lines above, newlines included>
```

An empty directory prints only the signature line, over the empty message.

## check

Reads `<manifest_file>`, which has the format `build` prints. The last line must start with `signature: `; the
signature is the base64 text after it. The signature is valid when it decodes (padding optional) to the HMAC-SHA-256
under the key of all the lines before the last one, newlines included; compare in constant time. When the last line is
not a signature line, or the signature is not valid, `check` prints `bad signature` on stderr, nothing on stdout, and
exits 2.

Otherwise it prints, for every line of the manifest in its order, `OK <path>` when the file under `<dir>` exists
and has the listed SHA-256, `CHANGED <path>` when it exists with another SHA-256, and `MISSING <path>` when it
does not exist. Then `NEW <path>` for every regular file under `<dir>` that is not listed, sorted by path as in
`build`. Last, `<n> ok, <m> problems`, where `m` counts the `CHANGED`, `MISSING` and `NEW` lines. Exit 0 when `m` is
0, otherwise 1.

## Errors

Exit 2, nothing on stdout:

- A wrong number of arguments or an unknown subcommand: a line starting with `usage:` on stderr.
- `MANIFEST_KEY` unset or empty: a line starting with `usage:` on stderr.
- `<dir>` that is not a directory, or a manifest file that cannot be read: a line starting with `error:` on stderr.
- `check` with an invalid signature: see above.

Checks of arguments and key come before anything is read.
