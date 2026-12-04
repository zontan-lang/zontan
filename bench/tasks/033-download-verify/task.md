# Download and verify

Write a command-line program `getfiles` that downloads files over HTTP, checks each one against its SHA-256 digest
and saves the good ones.

## Usage

```
getfiles <list> <dir>
```

`<list>` is a text file, `<dir>` an existing directory. Anything other than exactly two arguments is a usage error.

## The list

One download per line: a URL and a digest, separated by one space:

```
http://127.0.0.1:8080/files/logo.png 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08
```

- URLs are plain `http://host:port/path` (no `https`, no query). The file name is the last segment of the path
  (`logo.png` above); names are made of letters, digits, `.`, `-` and `_`.
- The digest is the SHA-256 of the file as 64 hexadecimal digits, lowercase or uppercase.
- Lines are well formed. Ignore empty lines.

## Behavior

1. Download the URLs one at a time, in list order. The bodies are binary (any byte values, any length, `0`
   included); the server may send a `Content-Length`, a chunked body, or a body that ends when it closes the
   connection.
2. For each URL print one line to stdout:
   - `ok <name> <bytes>` when the status is `200` and the SHA-256 of the body equals the digest; the body is then
     saved, byte for byte, as `<dir>/<name>` (replacing any file of that name);
   - `mismatch <name>` when the status is `200` but the digest differs;
   - `failed <name>: status <code>` when the status is not `200`;
   - `failed <name>: <message>` when the request fails (connection refused, the connection drops); the message is any
     text on the same line.
   Nothing is written under `<dir>` for a `mismatch` or a `failed` line. One bad URL does not stop the others.
3. Exit codes:
   - `0`: every line was `ok` (an empty list included).
   - `1`: at least one line was not `ok` (all lines are still printed). Also `1` when `<list>` cannot be read: print one
     line starting with `error:` to stderr and nothing to stdout.
   - `2`: usage error. Print one line starting with `usage:` to stderr.

## Example

```
$ cat list.txt
http://127.0.0.1:8080/files/a.bin 2c26b46b68ffc68ff99b453c1d30413413422d706483bfa0f98a5e886266e7ae
http://127.0.0.1:8080/files/b.bin 0000000000000000000000000000000000000000000000000000000000000000
http://127.0.0.1:8080/files/c.bin e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
$ getfiles list.txt out
ok a.bin 3
mismatch b.bin
failed c.bin: status 404
$ echo $?
1
$ ls out
a.bin
```
