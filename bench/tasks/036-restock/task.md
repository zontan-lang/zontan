# Restock report from an orders file and a PostgreSQL database

Write a command-line program `restock` that books the orders of a file against a PostgreSQL database and prints which
products are low on stock.

```
restock <orders-file> <warehouse>...
```

The database URL is in the environment variable `DATABASE_URL` (`postgres://user:password@127.0.0.1:port/dbname`).
The tables already exist:

```sql
create table products (sku text primary key, name text not null, price numeric(10, 2) not null, stock int not null,
                       reorder_level int not null, warehouse text not null, last_sale timestamptz);
create table orders (id bigint primary key, total numeric(12, 2) not null, placed_at timestamptz not null);
```

Go programs may use `github.com/jackc/pgx/v5` and Python programs `psycopg` (version 3); both are installed.
Zontan programs use the PostgreSQL library in the directory `postgres/`, which is already next to your `main.zt`:
`import postgres.postgres (connect_postgres, query, transaction, close_postgres, Postgres, QueryResult)`.

```
pub fn connect_postgres(url: Str) -> Result[Postgres, Str] uses net, rand, task
pub fn query(db: Postgres, sql: Str, params: List[Json]) -> Result[QueryResult, Str] uses net, task
pub fn run_script(db: Postgres, sql: Str) -> Result[Unit, Str] uses net, task
pub fn transaction[T](db: Postgres, work: fn() -> Result[T, Str]) -> Result[T, Str] uses net, task
pub fn close_postgres(db: Postgres) -> Unit uses net, task
pub struct QueryResult { columns: List[Str], rows: List[Map[Str, Json]], affected: Int }
```

`$1`, `$2` in `sql` are `params[0]`, `params[1]`; a row value is the `Json` the server's `to_json` gives (`numeric` is
a `JsonInt` or `JsonFloat`, `timestamptz` a `JsonStr`, SQL null `JsonNull`). `transaction` commits when `work` returns
`Ok` and rolls back when it returns `Err`. Errors are `Str` with the SQLSTATE first.

## Input

`<orders-file>` is text with one line per order line: `order_id,sku,qty,sold_at`.

- `order_id` and `qty` are one or more digits `0-9`; `qty` is at least 1. `sku` is any text without `,`.
- `sold_at` is an RFC 3339 timestamp with an offset (`2026-02-01T10:00:00Z`, `2026-03-01T12:30:00+07:00`).
- A blank line (nothing between two `\n`) is skipped. A file with no other line is valid and holds no orders.

Check the whole file before touching the database: if any line is not valid, change nothing, print nothing on stdout
and exit 1.

## Booking

Group the lines by `order_id`, in the order of each id's first line; the lines of one order keep their file order and
need not be next to each other. Book the orders one after another, each in its own transaction:

1. For each line, reduce `products.stock` of that `sku` by `qty` and set `last_sale` to the later of its current value
   (it may be null) and `sold_at`, but only if the stock is at least `qty`.
2. If any line changed no row (the `sku` does not exist, or its stock is too small at that moment, which includes a
   `sku` that appears twice in the order and runs short), or an order with that id already exists in `orders`, the
   order is rejected: roll back the whole transaction, so none of its lines counts.
3. Otherwise insert the order into `orders`: `total` is the sum over its lines of `price` times `qty`, and `placed_at`
   is the `sold_at` of its first line. Money is exact.

## Output

Stdout, each line ending with `\n`. First one line per order, in booking order: `order <id> shipped <total>` with the
total written with exactly two decimals (`37.50`), or `order <id> rejected`. Then an empty line. Then a CSV report of
the products whose `stock` is below their `reorder_level` after booking and whose `warehouse` is one of the listed
warehouses (exact text):

```
sku,name,stock,reorder_level,last_sale
```

sorted by `sku` in byte order. `last_sale` is the time in UTC as `2026-02-01T10:00:00Z`, empty when null. A field is
quoted when it contains `,`, `"`, `\r` or `\n`, with `"` doubled inside, and otherwise written as it is. The header
is always printed, even when no product is low.

## Errors

Exit 1, nothing else on stdout (nothing at all when the failure comes before the first order is booked), a line on
stderr starting with `error:`: the file cannot be read, a line is not valid, `DATABASE_URL` is not set, the server
cannot be reached or refuses the login, or the database fails in a way other than a rejected order.

Exit 2, nothing on stdout, a line on stderr starting with `error:`: fewer than two arguments.
