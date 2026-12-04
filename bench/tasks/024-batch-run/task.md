# Batch runner

Write a command-line program `runjobs` that runs a file of external commands one after another and prints one verdict
line per command and a summary.

```
runjobs <jobs_file> [--timeout-ms N]
```

`--timeout-ms N` may come before or after `<jobs_file>`. `N` defaults to 1000.

## Input

`<jobs_file>` is text with one job per line. An empty line (no characters at all) is ignored. Every other line is
`<name> <program> [<arg> ...]`: at least two fields separated by single spaces, with no leading or trailing space.
`name` and `program` are not empty. Arguments contain no spaces. A line with fewer than two fields, an empty field or
a leading or trailing space is malformed.

## Running a job

Jobs run one at a time, in file order, and every job runs even when an earlier one failed. The program is started
directly, not through a shell, with the arguments exactly as written. A program name without `/` is looked up in the
`PATH`; one with a `/` is a path relative to the current directory. The job's standard input is empty and its
working directory is the one `runjobs` runs in. A job is stopped when it has not finished within the timeout.

## Output

On stdout, one verdict line per job in file order, then a summary line:

| What happened | Line |
|---|---|
| exit status 0 | `<name> ok <n>`, where `n` is the number of bytes the job wrote to its stdout |
| non-zero exit status `s` | `<name> failed <s>` (a job killed by signal `k` counts as `s = 128 + k`) |
| the timeout ended it | `<name> timeout` |
| the program could not be started (not found, not executable, ...) | `<name> not started` |

Summary: `summary: <a> ok, <b> failed, <c> timeout, <d> not started`, the counts of each kind of line.

Example: the file

```
list echo hello
bad false
slow sleep 5
ghost no-such-program
```

run with `--timeout-ms 300` prints

```
list ok 6
bad failed 1
slow timeout
ghost not started
summary: 1 ok, 1 failed, 1 timeout, 1 not started
```

## Exit codes and errors

- Exit 0: every job was ok. An empty jobs file prints only `summary: 0 ok, 0 failed, 0 timeout, 0 not started`.
- Exit 1: at least one job was not ok. The output is the same as above.
- Exit 2: usage error, a jobs file that cannot be read, or a malformed line. Nothing is printed on stdout. A usage
  error has a line starting with `usage:` on stderr; an unreadable file has a line starting with `error:`; a malformed
  line has `error: line <n>: <reason>` where `n` is the 1-based number of the first malformed line, counting empty
  lines. Usage errors are: no `<jobs_file>`, more than one, `--timeout-ms` without a value, a value that is not a
  positive decimal integer (digits only, at least 1), `--timeout-ms` given twice, and any other argument that starts
  with `-`. Usage errors are reported before the file is looked at, and the whole file is checked before any job runs.
