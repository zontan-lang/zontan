# Batch simulation

Write a command-line program `batch` that runs a file of independent random-walk jobs and prints one result line per
job. The jobs do not depend on each other, so the program should run them in parallel, at most `--workers` at a time.

```
batch <jobs_file> [--workers N]
```

`--workers N` may come before or after `<jobs_file>`. `N` defaults to 4.

## Input

`<jobs_file>` is text with one job per line. An empty line (no characters at all) is ignored. Every other line is
`<name> <seed> <steps>`: exactly three fields separated by single spaces, with no leading or trailing space.

- `name` is not empty and has no spaces.
- `seed` is a decimal integer written with digits only, in `0..=2147483647`.
- `steps` is a decimal integer written with digits only (no sign), at least 0.

A line that does not have this shape is malformed.

## The walk

A job is deterministic. All arithmetic fits in a signed 64-bit integer, `/` is integer division.

```
x = seed
pos = 0
max = 0
repeat steps times:
    x = (x * 1103515245 + 12345) % 2147483648
    if (x / 65536) % 2 == 0 then pos = pos + 1 else pos = pos - 1
    max = max(max, abs(pos))
```

The result of a job is its final `pos` and its `max`.

## Output

On stdout, one line `<name> <pos> <max>` per job, in the order of the jobs in the file (not in the order the jobs
finish). `pos` may be negative. A file with no jobs prints nothing.

Example: the file

```
alpha 1 3
beta 5 0

gamma 42 6
```

prints

```
alpha 1 2
beta 0 0
gamma -4 4
```

By hand, `alpha`: from `x = 1` the three steps give `x = 1103527590`, `377401575`, `662824084`; dividing by 65536
gives `16838`, `5758`, `10113`, which are even, even, odd, so `pos` goes `1, 2, 1` and `max` is 2. `beta` takes no
steps. Names of jobs may repeat; every job gets its own line.

## Exit codes and errors

- Exit 0: every job ran.
- Exit 1: `<jobs_file>` cannot be read, or a line is malformed. Nothing is printed on stdout, and a line starting
  with `error:` goes to stderr. For a malformed line the message is `error: line <n>: <reason>`, where `n` is the
  1-based number of the first malformed line in the file, counting empty lines.
- Exit 2: usage error, with a line starting with `usage:` on stderr and nothing on stdout. Usage errors are: no
  `<jobs_file>`, more than one `<jobs_file>`, `--workers` without a value, a value for `--workers` that is not a
  positive decimal integer (digits only, at least 1: `0`, `-1`, `abc`, `2.5` are errors), `--workers` given twice,
  and any other argument that starts with `-`. Usage errors are reported before the file is looked at.
