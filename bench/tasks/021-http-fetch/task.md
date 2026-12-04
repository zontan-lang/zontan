# HTTP fetch

Write a command-line program `fetch` that downloads a list of items from a small HTTP service and prints a stock report.

## Usage

```
fetch <base_url>
```

`base_url` looks like `http://127.0.0.1:8080` (plain `http` only, no trailing slash). Anything other than exactly one
argument is a usage error.

## The service

- `GET <base_url>/manifest` answers `200` with a JSON object `{"items": ["a1", "b2", ...]}`; the ids are strings.
- `GET <base_url>/items/<id>` answers:
  - `200` with `{"id": "a1", "price": 250, "stock": 4}` (`price` and `stock` are integers),
  - `404` when the id is unknown,
  - `503` when the item is temporarily unavailable.
- Any other status, or a body that is not the JSON described above, is a failure.

## Behavior

1. Fetch the manifest, then every item in manifest order, one at a time.
2. On `503`, ask again, for at most 3 attempts in total for that item (so up to 2 retries). Retry immediately, no
   waiting needed. A `503` on the third attempt is a failure. Never retry a `404`, other statuses or a connection error.
3. Print to stdout, in manifest order, one line per found item:

   ```
   <id> <stock> <price*stock>
   ```

   then, only if at least one item was `404`, a line `missing: <ids>` listing those ids in manifest order separated by
   `,` (no spaces), then a final line `total: <sum of price*stock over the found items>`.
4. Exit codes:
   - `0`: every item was found.
   - `3`: at least one item was missing (the output above is still printed in full).
   - `1`: the manifest or any item failed (connection refused, status such as `500`, `503` three times, bad JSON,
     missing or non-integer fields). Print one line starting with `error:` to stderr and nothing to stdout.
   - `2`: usage error. Print one line starting with `usage:` to stderr.

## Example

Manifest `{"items": ["apple", "pear", "fig"]}`; `apple` has price 250 and stock 4, `pear` is unknown, `fig` has price
10 and stock 0:

```
$ fetch http://127.0.0.1:8080
apple 4 1000
fig 0 0
missing: pear
total: 1000
$ echo $?
3
```
