# std.postgres

```
import std.postgres (connect_postgres, query, run_script, transaction, close, Postgres, QueryResult)
```

A PostgreSQL client (servers 14 to 19) over std.net: one URL, statements with `$1` parameters, rows as maps of
`Json`, errors as `Str` with the SQLSTATE first. Written in Zontan, effect `net`; not on wasm.

| Item | Meaning |
|---|---|
| `connect_postgres(url: Str) -> Result[Postgres, Str]` | connect and log in; `url` is `postgres://user:password@host:port/database?name=value` |
| `query(db: Postgres, sql: Str, params: List[Json]) -> Result[QueryResult, Str]` | one statement, any kind: `select`, `insert ... returning`, `update`, `create table`; `$1`, `$2` are `params[0]`, `params[1]` |
| `run_script(db: Postgres, sql: Str) -> Result[Unit, Str]` | every statement of `sql` in order, no parameters, results dropped: schema files, migrations |
| `transaction[T](db: Postgres, work: fn() -> Result[T, Str]) -> Result[T, Str]` | `begin`, then `commit` when `work` returns `Ok`, `rollback` when it returns `Err` (a `?` inside rolls back) |
| `close(db: Postgres) -> Unit` | end the session; later calls give `08003` |
| `QueryResult { columns: List[Str], rows: List[Map[Str, Json]], affected: Int }` | `columns` in select order; `rows[i]["name"]`; `affected` is the row count the server reports (`0` for `create table`) |

- `Postgres` is opaque: only `connect_postgres` makes one, it cannot be compared or printed, and copies share the
  session, so `db` needs no `mut`. It belongs to the task that opened it; each task connects for itself.
- `query` runs exactly one statement, and values never join the SQL text: build SQL from `$1` parameters, never
  from `"${value}"`.
- Two columns with one name (`select a.id, b.id`) are an `Err`: name one with `as`.
- All rows are in memory.

## Connecting

| URL part | Rule |
|---|---|
| `user` | required |
| `password` | optional; `%XX` is decoded in the user, the password and the database (`@` is `%40`) |
| `host` | a name, an IPv4 address or `[::1]`; required (no Unix sockets) |
| `port` | default 5432 |
| `database` | default: the user name |
| `sslmode` | a loopback host (`localhost`, `127.0.0.1`, `[::1]`) needs none; any other host needs `?sslmode=disable` for plaintext (`db` of Docker Compose too); `require`, `verify-ca`, `verify-full` use TLS (certificate chain and host name always checked); `prefer`, `allow` are an `Err` |
| `application_name` | sent to the server |
| `channel_binding` | `disable`, `prefer` change nothing; `require` is an `Err` |
| any other parameter | an `Err` naming it |

- `postgresql://` is the same scheme. The URL usually comes from `getenv("DATABASE_URL")`; no `PG*` variable is
  read. A URL's password never appears in an error.
- Authentication: trust, SCRAM-SHA-256 (the server's signature is checked), MD5. A cleartext password is sent only over TLS (otherwise an `Err` naming SCRAM). A server asking for GSS, SSPI or only SCRAM-SHA-256-PLUS is refused with an `08001` naming the method.
- Connecting is bounded by 30 s; statements have no client timeout (`run_script(db, "set statement_timeout = 5000")`
  is the server's bound).
- The session uses `client_encoding` UTF8 and `DateStyle` ISO; the server's `TimeZone` is kept.
- `--allow-net=db:5432` grants the connection; the host is checked as the URL writes it.

## Parameters

| `Json` | Sent as |
|---|---|
| `JsonNull` | NULL |
| `JsonBool`, `JsonInt`, `JsonFloat` | its text; the server reads it as the type it infers for `$n` |
| `JsonStr` | the text, for any type with a text form: `"2026-11-29"` for a date, a UUID, an exact `numeric` |
| `JsonMap` | JSON text, for a `json` or `jsonb` parameter |
| `JsonList` | JSON text when the parameter's type is `json`, `jsonb`, `text`, `varchar`, `char` or unknown; an array otherwise (`id = any($1)`, nested lists as more dimensions) |

A wrong parameter count, or a value the inferred type cannot read, is the server's error. Cast where the server
cannot infer a type: `select $1::int8 + 1`.

## Values

A column's value is what the server's own `to_json` gives for it, read by `parse_json`.

| Column type | Value |
|---|---|
| NULL of any type | `JsonNull` |
| `boolean` | `JsonBool` |
| `smallint`, `integer`, `bigint` | `JsonInt` |
| `real`, `double precision`, `numeric` | `JsonInt` when the text is digits only and fits, else `JsonFloat`; `NaN`, `Infinity`, `-Infinity` are `JsonStr` |
| `json`, `jsonb` | the parsed document |
| `timestamptz`, `timestamp` | `JsonStr` as `2026-11-29T10:00:00.5+07:00` and `2026-11-29T10:00:00.5`; `parse_rfc3339` of std.time reads a `timestamptz`; `infinity` and `BC` dates stay as the server writes them |
| `text`, `varchar`, `char`, `name`, `oid`, `uuid`, `date`, `time`, `interval`, `bytea` (`\x` and hex), ranges, enums, every other type | `JsonStr` of the server's text |
| arrays of the types above | `JsonList`, nested for more dimensions, NULL elements as `JsonNull` |
| arrays of enums and other user types, `box[]`, composites | `JsonStr` of the server's text |

- A `numeric` beyond 15 significant digits loses its last digits as a `JsonFloat`; `select amount::text` keeps
  them. `count(*)` and `sum` of a `bigint` are `JsonInt`.
- A domain column reads as its base type.
- A `json` value nested deeper than 500 is an `Err` naming the row and the column: select it with `::text`.

## Errors

Every failure is a `Str` that starts with a five-character SQLSTATE and `": "`.

| Failure | Text |
|---|---|
| the server rejects a statement | `23505: duplicate key value violates unique constraint "users_email_key"; Key (email)=(a@b.c) already exists.` |
| a mistake in the SQL | `42703: column "nmae" does not exist; hint: Perhaps you meant to reference the column "users.name".; at line 1, column 8 of the statement` |
| wrong password | `28P01: password authentication failed for user "app"` |
| cannot connect: refused, no such host, a bad URL, an unsupported method | `08001: <host:port or URL part>: <reason>` |
| the connection broke, or the server ended it | `08006: <host:port>: <reason>`, such as `08006: 127.0.0.1:5432: the server ended the connection: 57P01: terminating connection due to administrator command`; every later call gives `08003` |
| the server broke the protocol | `08P01: <host:port>: <reason>` |
| used from another task, or after `close` | `08003: ...` |
| `copy ... from stdin` or `to stdout` | `0A000: COPY is not supported by std.postgres`; the session stays usable |

- `e.starts_with("08")` tells "connect again later" from "fix the statement"; `e.starts_with("23505")` is a
  duplicate key.
- Notices from the server are skipped.

## Transactions

- When a statement failed inside and `work` still returned `Ok`, the server turns the commit into a rollback:
  `Err("25P02: transaction rolled back: an earlier statement failed: <its error>")`.
- A nested `transaction` on the same `db` is `Err("25001: ...")`; there are no savepoints.
- Isolation is SQL, first in `work`: `query(db, "set transaction isolation level serializable", [])?`; a retry on
  `40001` is a loop around `transaction`.

Not in std.postgres: a connection pool, a row stream, `COPY`, `LISTEN`/`NOTIFY`,
cancelling a query, named prepared statements, channel binding, client certificates, several hosts, Unix sockets,
MySQL and SQLite.

## Example

```
module main

import std.io (print)
import std.env (getenv)
import std.json (Json, as_int, as_str)
import std.postgres (connect_postgres, query, transaction, close, Postgres)

fn move_stock(db: Postgres, order_id: Int) -> Result[Int, Str] uses net {
    let lines = query(db, "select sku, qty from order_lines where order_id = $1", [JsonInt(order_id)])?.rows
    for line in lines {
        let moved = query(db, "update stock set qty = qty - $2 where sku = $1 and qty >= $2", [line["sku"], line["qty"]])?
        if moved.affected == 0 {
            let sku = line["sku"].as_str().unwrap_or("?")
            return Err("not enough stock for ${sku}")
        }
    }
    let shipped = query(db, "update orders set shipped_at = now() where id = $1", [JsonInt(order_id)])?
    Ok(lines.len())
}

fn main() -> Result[Unit, Str] uses io, env, net {
    let db = connect_postgres(getenv("DATABASE_URL").ok_or("DATABASE_URL is not set")?)?
    let regions = JsonList([JsonStr("eu"), JsonStr("us")])
    let open = query(db, "select id from orders where shipped_at is null and region = any($1) order by id", [regions])?
    for row in open.rows {
        let id = row["id"].as_int().ok_or("orders.id is null")?
        match transaction(db, fn() { move_stock(db, id) }) {
            Ok(count) => print("order ${id}: shipped ${count} lines"),
            Err(reason) => print("order ${id}: ${reason}"),
        }
    }
    close(db)
    Ok(())
}
```
