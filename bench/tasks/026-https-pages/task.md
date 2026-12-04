# HTTPS pages

Write a command-line program `pages` that reads a paginated JSON API over HTTPS and prints a summary of its items.

```
pages --ca <pem_file> <url>
```

`<url>` is the first page, for example `https://127.0.0.1:8443/items`. `<pem_file>` holds the PEM certificate of the
certificate authority that signed the server's certificate; the connection must be trusted through that file only, and
the server's certificate must be valid for the host in the URL and within its validity dates. The environment variable
`API_TOKEN` holds a bearer token: every request carries the header `Authorization: Bearer <token>`.

## The service

`GET <url>` answers `200` with a JSON object

```json
{"items": [{"id": 7, "name": "pen", "qty": 3}], "next": "https://127.0.0.1:8443/items?page=2"}
```

`id` and `qty` are integers, `name` is a string, `next` is the absolute URL of the following page or `null` on the
last page. A page can have no items. Pages are followed in order until `next` is `null`. Any other status, a body that
is not the JSON described, or an item with a missing or wrongly typed field is a failure. A page can be several
megabytes.

## Output

Nothing is printed until every page has been fetched. Then one line per item in the order received, `<id> <name> <qty>`,
and a last line `total: <n> items, <q> units`, where `n` is the number of items and `q` the sum of the `qty` fields.
Exit code `0`.

## Errors

- Exit code `3`: the connection cannot be trusted (an unknown or non-matching certificate authority, a certificate for
  another host name, an expired certificate), or the file given to `--ca` contains no certificate. Print one line
  starting with `certificate:` to stderr, followed by what is wrong, and nothing to stdout.
- Exit code `1`: any other failure (a status other than `200`, a bad body, a refused connection, a `--ca` file that
  cannot be read, a missing `API_TOKEN`). Print one line starting with `error:` to stderr and nothing to stdout.
- Exit code `2`: anything other than exactly the arguments `--ca <pem_file> <url>`. Print one line starting with
  `usage:` to stderr and nothing to stdout. This check comes before anything is read or any request is made.

## Example

Two pages; the first has the items `{"id": 1, "name": "pen", "qty": 3}` and `{"id": 2, "name": "ink", "qty": 10}`, the
second has `{"id": 3, "name": "cap", "qty": 1}`:

```
$ API_TOKEN=s3cret pages --ca ca.pem https://127.0.0.1:8443/items
1 pen 3
2 ink 10
3 cap 1
total: 3 items, 14 units
```
