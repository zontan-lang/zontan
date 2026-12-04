# Orders report

Write a command-line program `orders` that summarizes a directory of order files.

```
orders <dir> [--top N]
```

`--top N` may come before or after `<dir>`. `N` defaults to 3.

## Input

Every file in `<dir>` whose name ends with `.json` and that is a regular file is one order, read in order of file
name (byte order of the name). Everything else is ignored: files with other names (`notes.txt`, `a.JSON`),
subdirectories (even one named `x.json`), and anything below a subdirectory. Only the top level of `<dir>` is read.

An order file holds one JSON value of this shape:

```json
{"id": "o-1", "customer": "alice", "items": [{"sku": "pen", "qty": 2, "price": 150}, {"sku": "ink", "qty": 1, "price": 900}], "note": "ignored"}
```

An order is valid when all of this holds, otherwise the file is invalid:

- the file is valid UTF-8 and valid JSON, and the top-level value is an object;
- `id` and `customer` are non-empty strings;
- `items` is a non-empty list and each item is an object whose `sku` is a non-empty string, whose `qty` is an
  integer of at least 1 and whose `price` is an integer of at least 0 (the price is in cents);
- an integer is a JSON number written without a decimal point or exponent: `2.5`, `2.0`, `1e2`, `"5"` and `true`
  are not integers;
- the `id` was not already used by a valid order in an earlier file (files are taken in the order above). An invalid
  file never claims its `id`, so a later valid file with the same `id` is valid.

Fields not mentioned above are ignored, at the top level and inside items. An invalid file contributes nothing to
the totals.

## Output

On stdout, one JSON object (whitespace and key order do not matter):

```json
{
  "orders": 2,
  "revenue": 1500,
  "customers": {"alice": {"orders": 2, "revenue": 1500}},
  "top_skus": [{"sku": "pen", "qty": 4}, {"sku": "ink", "qty": 1}],
  "invalid": ["o-3.json"]
}
```

- `orders` is the number of valid orders; `revenue` is the sum of `qty * price` over all items of valid orders.
- `customers` maps each customer name that has a valid order to its number of valid orders and its revenue. Names
  are compared exactly (case-sensitive).
- `top_skus` lists the `N` skus with the largest total `qty` over all valid orders (items with the same sku add up
  across items and orders), largest first; skus with equal totals are ordered by sku in ascending byte order. If
  there are fewer than `N` skus, all of them are listed.
- `invalid` lists the names of the invalid files in order of file name.
- An empty directory (or one with no `.json` files) gives `{"orders": 0, "revenue": 0, "customers": {}, "top_skus": [], "invalid": []}`.

## Exit codes and errors

- Exit 0: every `.json` file was valid.
- Exit 1: at least one file was invalid (the full output is still printed on stdout), or `<dir>` does not exist or
  is not a directory (nothing on stdout). A line starting with `error:` goes to stderr.
- Exit 2: usage error, with a line starting with `usage:` on stderr and nothing on stdout. Usage errors are: no
  `<dir>`, more than one `<dir>`, `--top` without a value, a value for `--top` that is not a positive decimal
  integer (only digits, at least 1: `0`, `-1`, `abc`, `2.5` are errors), `--top` given twice, and any other argument
  that starts with `-`. Usage errors are reported before the directory is looked at.
