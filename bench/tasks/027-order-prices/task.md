# Order prices

Write a command-line program `orders` that totals the orders found in a directory, using prices from a small HTTP
service, and writes a report.

```
orders <base_url>
```

`base_url` is `http://127.0.0.1:18427` (plain `http`, no trailing slash). Anything other than exactly one argument is
a usage error.

The program runs under a narrow policy: it may read only beneath `./in`, write only beneath `./out`, and talk only to
`127.0.0.1:18427`. It must not touch anything else (no other files, no environment variables, no other programs).

## Input

Every file directly inside `./in` whose name ends with `.txt` (case-sensitive) is an orders file. Other files and
subdirectories are ignored. Orders files are read in name order (compare bytes). A line is either empty (ignored, no
characters at all) or `<sku> <qty>`: one space between two fields, no leading or trailing space. `sku` is one or more
of `A-Z`, `a-z`, `0-9`, `_` or `-`. `qty` is one or more decimal digits with a value of at least 1 and at most
1000000. Any other line is malformed.

Quantities of the same `sku` add up across all lines and files.

## Prices

Every distinct `sku` is asked once, in byte order of `sku`:

- `GET <base_url>/price/<sku>` answers `200` with a JSON object that has an integer field `cents` (other fields are
  ignored), or `404` when the `sku` is unknown.
- Any other status, a body that is not JSON, or a `cents` that is missing or not an integer is a failure.

## Output

Nothing is written until every line has been parsed and every price has been fetched. Then:

- `./out/report.csv` (create `./out` when it does not exist): the line `sku,qty,unit_cents,total_cents`, then one line
  for every known `sku` in byte order, `<sku>,<qty>,<cents>,<qty*cents>`. Each line ends with a newline.
- `./out/unknown.txt`, only when at least one `sku` is unknown: the unknown `sku`s in byte order, one per line, each
  ending with a newline.
- On stdout one line `<k> skus, <u> unknown, total <t>`: `k` distinct skus, `u` unknown ones, `t` the sum of
  `qty*cents` over the known ones.

Exit code `0` when no `sku` is unknown, `3` otherwise (the output is written in full either way).

## Errors

Exit code `1`, a line starting with `error:` on stderr, nothing on stdout, and nothing written under `./out` (not
even the directory):

- `./in` is missing or is not a directory.
- A malformed line: the message names the file and the 1-based line number, as `<file>:<line>`. This is found before
  any request is made.
- A failed price request, including a refused connection.

Exit code `2` and a line starting with `usage:` on stderr, nothing on stdout: a wrong number of arguments. This check
comes before anything is read.

## Example

`in/a.txt` holds `apple 2` and `pear 1`, `in/b.txt` holds `apple 3`. The service knows `apple` at 250 cents and not
`pear`. The program prints `2 skus, 1 unknown, total 1250` and exits 3. `out/report.csv` is

```
sku,qty,unit_cents,total_cents
apple,5,250,1250
```

and `out/unknown.txt` is `pear` followed by a newline.
