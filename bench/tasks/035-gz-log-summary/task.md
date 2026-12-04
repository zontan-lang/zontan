# Level summary of a gzipped log

Write a command-line program `logsum` that reads a gzip-compressed log file and prints how many lines each level has.

```
logsum <file.gz>
```

## Input

`<file.gz>` is a gzip file (RFC 1952). It may hold several members one after another (as `cat a.gz b.gz` makes); the
decompressed texts are joined in order. The joined text must be UTF-8.

Each non-blank line of the text is a log line: fields separated by a single space, the level being the second field
(`2026-11-29T10:00:00Z INFO server started`). A line with no second field, or an empty one, has the level `-`. A blank
line (nothing between two `\n`) is skipped; the last line may have no `\n`.

## Output

Stdout, each line ending with `\n`:

```
lines <number of log lines>
bytes <size of the decompressed text in bytes>
<level> <count>
```

one `<level> <count>` line per distinct level, the highest count first, ties by level in byte order. A file whose text
has no log lines prints `lines 0` and `bytes N` only.

## Errors

Exit 1, nothing on stdout, a line on stderr starting with `error:`:

- the file cannot be read;
- the data is not valid gzip: no gzip header, a damaged or truncated stream, a failed checksum or size check, or any
  bytes after the last member that do not start another member;
- the decompressed text is not valid UTF-8.

Exit 2, nothing on stdout, a line on stderr starting with `error:`: not exactly one argument.
