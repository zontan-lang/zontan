# std.postgres: a PostgreSQL client

Since 2026-12-05 the client is the library [zontan-postgres](https://github.com/zontan-lang/zontan-postgres), not part of std ([std-boundary](notes/std-boundary.md) §4.3):
`postgres/postgres.zt`, with its documentation, oracle and bench beside it. `close` is `close_postgres` and callers
declare `net`, `task` (and `rand` where they connect). The rest of this note is the design as built into std; its
paths `lib/std/postgres.zt`, `tests/postgres_oracle/` and `bench/perf/postgres` are those of that time.

Status: design, approved by the user 2026-11-29; D1 and D2 built. Gap item `database` (row 9) of
[goals](goals.md#general-purpose-coverage); shape S24 of [shapes](shapes.md). D1 code: `lib/std/postgres.zt` and
`tests/postgres_oracle/` (0 mismatches on PostgreSQL 14 and 19, §14). This is also the
clean-room note of [sources](sources.md) §4.1 for the component: implementation sessions read it and the pages §17
cites, and never a driver's source.

Why: S24 (query a database server and act on the rows) is a weight-3 shape tagged `beyond`: a program cannot carry a
wire-protocol client with SCRAM in one task. A Go agent imports `pgx`, a Python agent `psycopg`, a Node agent `pg`.

## Decisions at a glance

Each point was decided for agents; the reason is in the section named.

| Question | Decision |
|---|---|
| Protocol | PostgreSQL frontend/backend protocol 3.0 first: rows, types and authentication are the part no program can carry. Redis is stage D5, small, sketched in §15 |
| Module | `std.postgres`, a std body in Zontan (`lib/std/postgres.zt`) over `std.net`'s `Conn`; no runtime change, no builtin |
| Name guesses | `std.sql`, `std.pg`, `std.db`, `std.database`, `std.postgresql`, `std.psql`, `std.pgx`, `std.psycopg` get E0204 naming std.postgres; `std.sqlite`, `std.sqlite3`, `std.mysql` get E0204 saying std has a PostgreSQL client only |
| Surface | five functions, two types: `connect_postgres(url)`, `query(db, sql, params)`, `run_script(db, sql)`, `transaction(db, work)`, `close(db)`; `Postgres`, `QueryResult` (§1) |
| Connect | one URL, `postgres://user:password@host:port/database?sslmode=...`, as `DATABASE_URL` holds it; no field form, no `PG*` environment variables (§2) |
| Statements | always the extended protocol with `$1` parameters: one statement per `query`, values never part of the SQL text, so `query` cannot run a stacked statement; scripts of several statements go through `run_script` (§3) |
| Parameters | `List[Json]`: the values a program already has from `parse_json` and from earlier rows; `JsonNull` is NULL; a `JsonList` is an array or a JSON document by the parameter's type (§3) |
| Rows | `QueryResult { columns: List[Str], rows: List[Map[Str, Json]], affected: Int }`; a row is read as `row["id"].as_int()`; `columns` keeps the select order (§4) |
| Value rule | a column's value is what PostgreSQL's own `to_json` gives for it, as `parse_json` reads it; NULL is `JsonNull` (§4) |
| Wire format | text for parameters and results in D1 (every type has one, and the manual documents them); binary results are a speed lever of D4 |
| Errors | one `Str`, `"<SQLSTATE>: <message>"`, as `parse_json`, std.csv and std.process give a `Str`: `?` passes it on, `e.starts_with("23505")` branches on it (§5) |
| Transactions | `transaction(db, work)`: commit on `Ok`, rollback on `Err`; a commit that the server turned into a rollback is an `Err` (§6) |
| Authentication | D1: trust, SCRAM-SHA-256 (server signature checked), MD5 (deprecated by PostgreSQL, kept for old servers); cleartext passwords only over TLS, so from D2; no channel binding, GSS or SSPI (§2) |
| TLS | plaintext in D1; from D2 PostgreSQL's SSLRequest on `start_tls` of std.net (gap row 12). The URL rule is final from D1: plaintext beyond this machine needs `sslmode=disable`; TLS always checks the certificate and the host name (§2) |
| Run policy | effect `net` only; the host is checked by `--allow-net` before any DNS query because the module connects through std.net; no new flag, gate or manifest line (§8) |
| Tasks | a `Postgres` belongs to the task that opened it, as a TLS `Conn` does; one connection per task; a pool is a later stage with a trigger (§7) |
| Bar | speed: four query shapes within 1.0x Go with `pgx` v5; tokens: eval task 036, Zontan output tokens per pass <= Go (§14) |
| Oracle | a real PostgreSQL server in Docker as a black box, its own `to_json` as the value oracle, `pgx` as a second reader, a scripted hostile server in Zontan, three mutants (§14) |
| Self-contained | std needs no download: the client is in the binary. The server image and `pgx` are test dependencies, fetched by pin at test time and never committed ([sources](sources.md) §8) |

## 1. API

```
import std.postgres (connect_postgres, query, run_script, transaction, close, Postgres, QueryResult)

pub struct Postgres { ... }
pub struct QueryResult { columns: List[Str], rows: List[Map[Str, Json]], affected: Int }

pub fn connect_postgres(url: Str) -> Result[Postgres, Str] uses net
pub fn query(db: Postgres, sql: Str, params: List[Json]) -> Result[QueryResult, Str] uses net
pub fn run_script(db: Postgres, sql: Str) -> Result[Unit, Str] uses net
pub fn transaction[T](db: Postgres, work: fn() -> Result[T, Str]) -> Result[T, Str] uses net
pub fn close(db: Postgres) -> Unit uses net
```

- `query` is the one way to run a statement, whatever it is: a `select` fills `rows`, an `insert ... returning` too,
  and `affected` is the row count of the server's command tag (`0` for a statement without one, such as
  `create table`). Why one function: Go's `Query`/`Exec` pair exists for its row cursor, and each half misused is a
  silent bug (rows discarded, a connection left busy).
- `Postgres` follows `Conn`'s rules ([bytes](bytes.md) §4): only `connect_postgres` makes one, it cannot be compared
  or printed, and copies share the session (its state lives in the runtime's object table, as a TLS session does),
  so `db` needs no `mut`.
- `close` is the third std overload of that name (`File`, `Conn`, `Postgres`), picked by the argument's type.
- Why `connect_postgres` and not `connect`: `connect(host, port)` of std.net also starts with a `Str`, and the first
  argument's type picks the version.
- Why not `std.sql` with drivers, as Go's `database/sql`: std has one database, and a generic layer would promise a
  portability it does not have.

## 2. Connecting

`postgres://user:password@host:port/database?name=value&...`; the scheme `postgresql://` is the same.

| Part | Rule |
|---|---|
| `user` | required (libpq's default is the OS user, which a `FROM scratch` binary does not have) |
| `password` | optional; `%XX` is decoded in the user, the password and the database, so `@`, `:` and `/` inside them are written `%40`, `%3A`, `%2F` |
| `host` | a name, an IPv4 address or a bracketed IPv6 address; an empty host is an error naming `localhost` (std has no Unix sockets, gap row 19) |
| `port` | default 5432 |
| `database` | default: the user name, as libpq |
| `sslmode` | below |
| `application_name` | sent in the startup message |
| `channel_binding` | `disable` and `prefer` are accepted and change nothing; `require` is an error, because ignoring it would drop a demand for security |
| any other parameter | an error naming it and the parameters std.postgres reads |

Connecting, authentication included, is bounded by 30 s, as an HTTP request is. Afterwards nothing has a client
timeout: a report may run for minutes, and the bound that belongs to the server is `set statement_timeout`.

The startup message carries `user`, `database`, `client_encoding=UTF8`, `DateStyle=ISO` and `application_name` when
given, and nothing else: PgBouncer rejects a startup parameter it does not track (`extra_float_digits`, `options`),
and it tracks these. The server's `TimeZone` is kept, since changing it would change what `now()::date` means.

### TLS: one rule, final from D1

| URL | D1 | From D2 |
|---|---|---|
| a loopback host (`localhost`, `*.localhost`, `127.0.0.1`, `[::1]`), no `sslmode` | plaintext | plaintext |
| any other host, no `sslmode` | `Err` naming `sslmode=disable` | TLS, verified |
| `sslmode=disable` | plaintext | plaintext |
| `sslmode=require`, `verify-ca`, `verify-full` | `Err`: TLS is not built yet | TLS, verified |
| `sslmode=prefer`, `allow` | `Err`: choose `disable` or `require` | the same |

- "Verified" is what every TLS connection of std.net is: the chain against the roots of [tls](tls.md) §1 and the
  host name, with no option to turn it off. libpq's `require` encrypts without checking who answers, and its default
  `prefer` falls back to plaintext when anyone on the path says so; std.postgres is never weaker than the URL reads
  and often stricter. A managed database with a private CA (Amazon RDS, Google Cloud SQL, Supabase) answers
  `BadCertificate` text that names the CA to pass to `set_ca_certs`.
- Why plaintext needs a word beyond this machine: a password exchange and every row on a network in the clear is a
  decision, and a loud error with the fix costs one edit. A Docker Compose host (`db`) is the common case and takes
  `?sslmode=disable`.
- A D1 program keeps its meaning after D2: only URLs that were errors start to work ([direction](direction.md) §6.4).
- D2 sends PostgreSQL's SSLRequest, reads exactly one byte (`S` or `N`) and runs the handshake on the open socket.
  Direct TLS negotiation (PostgreSQL 17) needs ALPN, which std.tls lacks, and is not used.

### Authentication

| Server asks for | D1 | From D2 |
|---|---|---|
| nothing (`trust`) | yes | yes |
| SCRAM-SHA-256 (RFC 5802, RFC 7677) | yes | yes, also when the server offers SCRAM-SHA-256-PLUS beside it |
| MD5 | yes | yes |
| a cleartext password | `Err` naming SCRAM | only on a TLS connection |
| GSS, SSPI, only SCRAM-SHA-256-PLUS, anything else | `Err` naming the method | the same |

- SCRAM uses `pbkdf2_sha256`, `hmac_sha256`, `sha256`, `base64` and `constant_time_equal` of std.crypto and 18 random
  bytes from the OS for the nonce. Measured on macOS arm64: `pbkdf2_sha256` at PostgreSQL's default 4,096 iterations
  takes 397 us against Go's 449 us, so key derivation is under half a millisecond per connect.
- The server's final signature is checked: a server that does not know the password is refused, so SCRAM also
  authenticates the server. An iteration count above 1,000,000 is refused (a hostile server could otherwise hold the
  client in PBKDF2).
- The gs2 header is `n,,` (no channel binding). Channel binding is out of scope until a task needs it.
- SASLprep is not applied: it needs the Unicode 3.2 tables, which are authority data
  ([sources](sources.md) §8.1). An ASCII password needs none. A password with other characters is sent as its UTF-8
  bytes, which is right whenever it is already in the form SASLprep would give (precomposed letters, no special
  spaces); when it is not, the server answers `28P01`, and the error text of a non-ASCII password adds this reason.
- Passwords are not erased from memory, as [crypto](crypto.md) §4 says of every secret.

## 3. Statements and parameters

- `query` sends one statement through the extended protocol with the unnamed prepared statement. PostgreSQL rejects
  more than one statement there, so a value that reaches the SQL text by mistake cannot add a statement. Every
  example in the docs passes values as `$1`, `$2`; none builds SQL from text.
- One round trip: Parse, Bind, Describe, Execute and Sync leave in one write. Parameter types are left to the server
  (type 0), and every value travels as text, which the server reads as the type it inferred.
- No named statement and no cache in D1, so there is nothing to invalidate after a schema change and nothing a
  transaction-mode pooler can lose. The cost is one server-side parse per `query`; §14 measures it.

| Parameter | Sent as |
|---|---|
| `JsonNull` | NULL |
| `JsonBool` | `true`, `false` |
| `JsonInt` | its digits |
| `JsonFloat` | `to_str`'s shortest form; `NaN`, `Infinity`, `-Infinity` |
| `JsonStr` | the text, for any type that has a text form: `"2026-11-29"` for a date, a UUID, an exact `numeric` |
| `JsonMap` | `json_text(value)`, for a `json` or `jsonb` parameter |
| `JsonList` | `json_text(value)` when the parameter's type is `json`, `jsonb`, `text`, `varchar`, `char` or unknown; an array literal (`{1,2,"a b",NULL}`, every text element quoted, `"` and `\` escaped, nested lists as nested braces) for every other type |

- A `JsonList` is the one value whose form depends on the parameter's type (`id = any($1)` against a `jsonb`
  column). When a call has one, the client first asks the server for the parameter types (Parse, Describe, Flush),
  then binds: one more round trip for those calls only. Why not a fixed rule as node-postgres has (arrays always,
  JSON arrays serialized by hand): the wrong guess is a server error an agent meets at run time.
- A wrong parameter count or a value the inferred type cannot read is the server's error (§5).
- `run_script(db, sql)` runs every statement of `sql` in order through the simple query protocol: schema files and
  migrations (`run_script(db, read_file("schema.sql")?)?`). No parameters, results discarded. The server runs the
  whole text as one transaction unless it holds its own `begin`/`commit`.

## 4. Results

`rows[i]` maps each column name to its value; `columns` lists the names in select order. Two columns with one name
(`select a.id, b.id`) are an `Err` that says to name one with `as`: a map would silently keep one of them.

The rule: a value is what PostgreSQL's `to_json` gives for it, read by `parse_json`. The manual defines `to_json`
(§17), so the mapping is not ours to argue about, and the server itself is the oracle for it (§14).

| Column type | Value |
|---|---|
| NULL of any type | `JsonNull` |
| `boolean` | `JsonBool` |
| `smallint`, `integer`, `bigint` | `JsonInt` |
| `real`, `double precision`, `numeric` | as `parse_json` reads the number `to_json` gives: `JsonInt` when its text is digits only and fits (a `double precision` `2` included), else `JsonFloat`; `NaN`, `Infinity` and `-Infinity` are `JsonStr`, as `to_json` gives them as strings |
| `json`, `jsonb` | the parsed document |
| `text`, `varchar`, `char`, `name`, `oid`, `uuid`, `date`, `time`, `interval`, `bytea`, ranges, enums and every other type | `JsonStr` of the server's text (`bytea` is `\x` and hex digits) |
| `timestamptz`, `timestamp` | `JsonStr` in the form `to_json` gives, `2026-11-29T10:00:00.5+07:00` and `2026-11-29T10:00:00.5`, so `parse_rfc3339` reads a `timestamptz` as it is; offsets with seconds as `+07:06:30`; `infinity` stays; a date before the year 1 keeps its `BC` suffix (`0044-03-15T12:00:00+00:00 BC`) |
| arrays of the built-in types above | `JsonList`, nested for more dimensions, NULL elements as `JsonNull`; explicit bounds (`[0:1]={1,2}`) are dropped, as `to_json` drops them |
| arrays of enums and of other types whose OID is not built in, arrays whose delimiter is not `,` (`box[]`), composites | `JsonStr` of the server's text, where `to_json` gives an array or an object: the stated differences, listed in the oracle |

- A `numeric` beyond 15 significant digits loses its last digits as a `JsonFloat`, as any JSON number does;
  `select amount::text` keeps them. `sum` of a `bigint` and `count(*)` come back as `JsonInt`.
- A `json` value `parse_json` rejects (nesting deeper than 500) is an `Err` naming the row and the column and
  pointing to `::text`.
- Type OIDs come from a live server's `pg_type` (the same on 14 and 19); none is copied from a driver. A domain's
  column reports its base type's OID, so a domain over `integer` reads as `JsonInt`.
- All rows are in memory, as an HTTP body is. A row stream is a later item (§11).
- Speed shape: one buffer per read, values built from byte ranges without slices, column names shared by every row.
  If the map per row is what misses the bar, rows share one key table (D4).

## 5. Errors

Every failure is a `Str` that starts with a five-character SQLSTATE and `": "`.

| Failure | Text |
|---|---|
| the server rejects a statement | `23505: duplicate key value violates unique constraint "users_email_key"; Key (email)=(a@b.c) already exists.` (message, then detail) |
| a mistake in the SQL | `42703: column "nmae" does not exist; hint: Perhaps you meant to reference the column "users.name".; at line 1, column 8 of the statement` |
| wrong password | `28P01: password authentication failed for user "app"` |
| cannot connect: refused, no such host, timeout, certificate, run policy, a bad URL, an unsupported authentication method | `08001: <endpoint or URL part>: <reason>`, the reason being std.net's text |
| the connection broke, or the server ended it | `08006: <peer>: <reason>`; the `Postgres` is closed and every later call gives `08003`. A FATAL error during a statement (`pg_terminate_backend`, a shutdown) is `08006: 127.0.0.1:5432: the server ended the connection: 57P01: terminating connection due to administrator command`; a FATAL error while connecting keeps the server's code (`28P01`, `3D000`) |
| the server broke the protocol, or sent a message larger than 1 GiB | `08P01: <peer>: <reason>` |
| used from another task (§7), or after `close` | `08003: ...` |
| `copy ... from stdin` or `to stdout` in a `query` | `0A000: COPY is not supported by std.postgres` (the client ends the copy and the session stays usable) |

- The `08` codes are the SQL standard's connection class, so one test (`e.starts_with("08")`) tells "retry later"
  from "fix the statement". The server's position, a character offset, is turned into a line and a column of the SQL
  text.
- Why a `Str` and not an enum: programs that query also parse and read files, their functions return
  `Result[_, Str]`, and an enum would cost a `map_err` at every call. A URL's password never appears in an error.
- Notices and notifications from the server are skipped.

## 6. Transactions

`transaction(db, work)` sends `begin`, calls `work()`, and sends `commit` when it returns `Ok` or `rollback` when it
returns `Err`, passing the result on. A `?` inside `work` therefore rolls back.

- When a statement failed inside and `work` still returned `Ok`, the server would answer `commit` with a rollback.
  That is `Err("25P02: transaction rolled back: an earlier statement failed: <its error>")`, never a silent `Ok`.
- A nested `transaction` on the same `db` is `Err("25001: ...")`; savepoints are out of scope.
- An abort inside `work` ends the program, and the server rolls back when the connection drops.
- Isolation is SQL: `query(db, "set transaction isolation level serializable", [])?` first in `work`; a retry on
  `40001` is a loop around `transaction`.
- `query(db, "begin", [])` still works, as any SQL does; the docs show only `transaction`.

## 7. Tasks and services

- A `Postgres` holds a session whose replies arrive in order, so it belongs to the task that opened it. Used from
  another task it gives `08003: ... a Postgres connection cannot be used from another task; connect in the task that
  uses it`, as a TLS `Conn` does. It cannot be a task's result or sit in a `Shared` (E0224).
- Parallel work: each task connects for itself (`spawn(fn() { load(url, part) })`).
- A `serve` handler connects once per client connection and keeps the session for that connection's requests. D1
  reports what a connect costs (bench shape `connect`).
- A pool is not in R1. It is expressible today (worker tasks that each own a connection and take requests from a
  `Shared`, the outbox pattern of `zontan doc chat-hub`), and it becomes a std stage when a served-API eval task or
  bench shows connects as its main cost.

## 8. Run policy

- The effect is `net`. The clock and the OS random bytes of the handshake sit under it, as for TLS.
- The module reaches the network only through std.net's `connect` (and `start_tls` in D2), so
  [capabilities](capabilities.md) §4.5 holds unchanged: `--allow-net=db.internal:5432` grants it, the host is
  checked as the URL wrote it before any DNS query, and a denial is
  `Err("08001: db.internal:5432: not in --allow-net=...")` plus the runtime's `zontan: denied` line.
- E0302 is unchanged (`main` uses `net`), the manifest has no new line, and `zontan effects` prints what it prints
  today. D1 adds rows to `tests/capabilities/matrix` that prove the check runs for a call made inside a std body.
- The URL usually comes from `getenv("DATABASE_URL")`: effect `env`, `--allow-env=DATABASE_URL`. std.postgres reads
  no variable itself.

## 9. Protocol profile and edge cases

For the implementation sessions; message layouts are in the manual's "Message Formats" page.

- Protocol 3.0 in the startup message (every server since 7.4; 3.2 of PostgreSQL 18 adds nothing R1 uses). Claimed
  servers: PostgreSQL 14 to 19 (shortest float output needs 12, SCRAM 10). Other servers that speak the protocol
  (CockroachDB, YugabyteDB, poolers) are not claimed.
- Any length, count or offset from the server is checked before use; a truncated or oversized message is `08P01`.
  Nothing a server sends may abort the program ([tls](tls.md) §9's rule), and the hostile-server tests cut every
  recorded flight at every byte.
- After an ErrorResponse the client reads to ReadyForQuery before returning, so the next call starts clean. In the
  two-step path (a `JsonList` parameter) an error after Flush needs a Sync first.
- NoticeResponse, ParameterStatus and NotificationResponse may arrive at any point and are skipped. A
  `client_encoding` that is not UTF8 after startup is `08P01`.
- CopyInResponse is answered with CopyFail; CopyOutResponse is read to its end and then reported (§5).
- EmptyQueryResponse (an empty `sql`) is a result without rows.
- Explicit array bounds in output (`[0:2]={...}`) are skipped, as `to_json` drops them. Arrays of a type without a
  built-in OID, or whose delimiter is not `,`, stay text (§4); text after an array's closing `}` is an error.
- SSLRequest (D2): exactly one byte is read before the handshake; anything already buffered behind it ends the
  connection (the buffer-stuffing attack of CVE-2021-23222).
- SCRAM: the server's nonce must start with the client's; `e=` in the final message is an error; the signature is
  compared with `constant_time_equal`.
- `BackendKeyData` is read and dropped: no cancel request in R1.

## 10. Differences from pgx and libpq

| Point | std.postgres | pgx, libpq |
|---|---|---|
| `sslmode` absent | plaintext to this machine only, else verified TLS | `prefer`: TLS without verification, plaintext when refused |
| `sslmode=require` | verified, host name included | encrypted, not verified |
| statements | unnamed, parsed per call | pgx prepares and caches named statements by default (breaks behind older transaction poolers) |
| values | text, by the `to_json` rule into `Json` | binary where known, scanned into typed variables |
| rows | all in memory | a cursor that must be closed |
| errors | `Str` with the SQLSTATE first | typed errors |
| environment | none read | `PGHOST`, `PGPASSWORD`, `PGSSLMODE`, service files, `.pgpass` |

## 11. Out of scope

Each waits for a shape or an eval task that needs it, and can be added without changing what a program written today
means: a connection pool, a row stream for results larger than memory, `COPY`, `LISTEN`/`NOTIFY`, cancelling a
running query, named prepared statements and pipelined batches, channel binding, client certificates, GSS and SSPI,
several hosts in one URL, Unix sockets, binary values as `Bytes` (select `encode(col, 'base64')`), typed row structs
(Zontan has no reflection; a program writes its own `fn order_of(row) -> Result[Order, Str]`), MySQL, and SQLite
files (gap row 10).

If eval 036 shows the `row["id"].as_int().ok_or(...)?` chain costing more tokens than Go's `Scan`, the fix belongs
in std.json (getters that return `Result` with the field's name in the error), where every JSON program gains too.

## 12. Example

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

An order without enough stock is rolled back as a whole and the loop goes on. This program is the example of
`lib/doc/std.postgres.md`, checked by the golden suite.

## 13. Build

- `lib/std/postgres.zt`: the URL reader, startup and authentication, the two statement flows, the result reader, the
  array reader and writer, error text, `run_script`, `transaction`, `close`; `test` blocks for every pure part
  (URL table, parameter text, array syntax, timestamps, SCRAM against RFC 7677 §3's example) and a scripted server
  on a listener in the same program for the flows, as `tests/net/http_client.zt` serves its replies.
- Imports: `std.net` (`connect`, `read_bytes`, `write_bytes`, `set_timeout`, `close`), `std.crypto`, `std.json`,
  `std.native` (object table, task identity, `sys_getrandom`, byte-range text). Checked in D1: a std body may import
  std.net's `close` and declare its own; a user program importing `close` from std.fs, std.net and std.postgres
  needed one compiler change (`declare.zt`: versions merge when every one is a builtin or comes from a std body,
  `Program.std_body_modules`). `--allow-net` holds for a `connect` called inside a std body (`zontan: denied
  127.0.0.1:5432: not in --allow-net=db:5432`).
- `compiler/check.zt`: `std.postgres` in `STD_MODULE_LIST`, the guesses of the decisions table with a hint naming the
  five functions, `tests/errors/e0204_std_sql.zt`, `tests/modules/expected/unknown_std_module.stdout`;
  `tools/embed.zt` and `compiler/stdlib.zt` as for std.csv. Programs that do not import the module pay nothing.
- Docs: `lib/doc/std.postgres.md` with its `topics` line (§12 as the example), a SPEC §9 row, `docs/net.md` and
  `lib/doc/std.net.md` for `start_tls` (D2), `tools/upstream_sources.txt` rows for the server image and `pgx`.
- Shapes and goals (D3): S24 to `std` with the proofs `eval 036, tests/postgres_oracle`, gap row 9 done, the meter's
  numbers; S25 and gap row 12 when `start_tls` lands (D2).

## 14. Bar and oracle

Baseline, measured 2026-11-29 before any Zontan code ([sources](sources.md) §7.1): `pgx` v5.13.0, Go 1.26.5,
PostgreSQL 19.0 (`postgres:19-alpine`), SCRAM in `pg_hba.conf`, median of 5 runs, `sh bench/perf/postgres/run.sh .`
(server and client share the loopback of one container; the client runs in `zt-perf`).

| Shape | Go ms | Per operation |
|---|---|---|
| `point` | 1,231.5 | 61.6 us per query |
| `scan` | 61.2 | 0.31 us per row |
| `insert` | 1,059.7 | 53.0 us per insert |
| `connect` | 416.2 | 2.08 ms per connect |

Go client CPU 1,473 ms for the four shapes, peak RSS 13.6 MB. Check values: `point 400277788`, `scan 200000
20000100000 2088895 1000005000000 66666 353465120100000 12487500000`, `insert 20000 1399930000`, `connect 200`.

Speed. Bench `bench/perf/postgres` (`pg.zt`, `pg.go`), Linux arm64 Docker, the server in the same container on
loopback, `ZONTAN_CPUS=1`, median of 5 runs. The Go side is what a Go agent writes: `pgx` v5 with its defaults,
`Query` and `Scan` into typed variables.

| Shape | Work | Bound by |
|---|---|---|
| `point` | 20,000 times `select id, name, balance from accounts where id = $1` | the round trip |
| `scan` | one `select` of 200,000 rows of six columns (`bigint`, `text`, `double precision`, `boolean`, `timestamptz`, `numeric`), every value read and summed | decoding |
| `insert` | 20,000 single-row inserts with three parameters in one transaction | encoding and the round trip |
| `connect` | 200 times connect with SCRAM, `select 1`, close | the handshake |

Bar: wall time of each shape <= 1.0x Go. Client CPU time and peak RSS are reported without a bar. Said up front:
`pgx` caches named statements and reads binary values, so `point` may miss by the server's parse and `scan` by the
server's text output and the map per row. Those are D4's levers, built only on a measured miss: reuse of the unnamed
statement when a call repeats the previous SQL text (with a re-parse on `26000` and `0A000`, tested behind PgBouncer
in transaction mode), binary results for the types whose binary form the manual states or a black-box test shows,
and rows that share one key table.

Tokens. Eval task `036-restock`: a program reads order lines from a file, and for each order, in one transaction,
takes the stock or rejects the whole order, then prints a report (low stock, a nullable column, a `timestamptz`, a
`numeric` total, an `= any($1)` filter) as CSV. `DATABASE_URL` comes from the environment; hidden tests check
stdout, the exit code and the tables afterwards, never an error's wording. References in Zontan, Go (`pgx`) and
Python (`psycopg`); the harness starts the pinned server image. Bar: Zontan output tokens per passed task <= Go's
on Large and on Mid effort low, 8 runs each, pass and first-attempt rates no lower than Go's. The
agent runs cost the user and wait for the user.

Oracle, `tests/postgres_oracle/` (development and verify; Docker, mounts under `$HOME`):

- Values: for generated values of every type of §4, `select v as x, to_json(v)::text as j`; `rows[0]["x"]` must
  equal `parse_json(j)`. Edges: integer limits, `-0.0`, subnormals, `NaN`, numerics of 1 to 40 digits, every
  escape in text, empty and nested arrays with NULLs, quotes and backslashes, timestamps with fractions, odd
  offsets, `infinity`. The stated differences of §4 are listed in the check, not skipped.
- Parameters: for generated `Json` values, `select $1::T` must give the value back, arrays and JSON documents
  included.
- A second reader: a Go program with `pgx` prints the same result sets as JSON lines, compared by `check.zt`.
- Authentication: the server configured for trust, SCRAM and MD5 in turn; a wrong password; a cleartext request
  (refused in D1); from D2 a generated CA, each `sslmode` row of §2, a wrong host name, a server without TLS.
- The hostile server of §9, in every verify since it needs no Docker.
- Mutants that must be caught: a NULL read as an empty text; the server's SCRAM signature not checked; the array
  writer not escaping `"`.
- Target: 0 mismatches over 100,000 values and 100,000 parameters. A missing Docker fails the suite with the command
  that starts it; it never skips.

D1 result, 2026-11-29, `ZONTAN=<compiler> sh tests/postgres_oracle/run.sh` on `postgres:14-alpine` (14.25) and
`postgres:19-alpine` (19.0), the same numbers on both: 148,639 value checks (75 generators, the timestamp ones in 8
time zones), 100,000 parameters in 1,000 queries of 100, 36 live and authentication checks, 3 stated differences
(`enum[]`, a composite, `box[]`), 0 mismatches. `sh tests/postgres_oracle/run.sh --mutants` (19.0, a fresh server
per mutant): a NULL read as an empty text is caught by the module tests and the oracle (6,731 mismatches); the
unchecked SCRAM signature by the module tests only, since a real server signs correctly; the unescaped `"` by the
module tests and the oracle (the server rejects the array literal, `22P02`).

D2 result, 2026-11-29, the same oracle with a generated P-256 CA and a `localhost` leaf (`ssl = on` by `ALTER SYSTEM`) on
PostgreSQL 14.25 and 19.0: 148,639 value checks, 100,000 parameters, 46 live and authentication checks (TLS rows of
§2, a wrong host name, a server without TLS, `S` followed by more bytes), 0 mismatches. The fourth mutant, a server
reply with bytes stuffed behind the `S` accepted, must be caught.

D3 result, 2026-11-29, `sh bench/perf/postgres/run.sh . 5` (Linux arm64 Docker, PostgreSQL 19.0, `ZONTAN_CPUS=1`, median of 5, checks agree with `pg.go`):

| Shape | Zontan ms | Go ms | Ratio |
|---|---|---|---|
| `point` | 1,194.5 | 1,263.5 | 0.95x |
| `scan` | 229.4 | 61.8 | 3.71x |
| `insert` | 1,002.2 | 1,063.4 | 0.94x |
| `connect` | 299.6 | 431.0 | 0.70x |

Client CPU 826 ms (Go 1,452 ms), peak RSS 124.5 MB (Go 13.4 MB). Three shapes meet the bar. `scan` misses by 3.71x:
200,000 rows as maps of six values with the server's text output against `pgx`'s binary results into typed
variables, the cause §14 named up front. The levers (binary results, rows sharing one key table) are D4 and are
not built; the peak RSS is the same cause (200,000 maps held at once). Decision waits for the user.

Scan row, 2026-11-30 (release 0.1 gate 5). The user's order was: rows that share one key table first, measure again,
accept the rest. A profile came first (`perf`, `query()` of the scan alone, one core): the map per row was 8% of
`query()`, the float parse 38.6% (`decimal_of` allocated an 801-word digit list for every float, 400,000 per query),
UTF-8 checks 8.9%, `timestamp_text` 8.6%, `element_oid` and `is_text_array` about 5% (a chain of compares and a list
literal per value). So the key table was not built and the parts the profile named were fixed instead, with no change
to the API or to any value's text:

- `parse_float` reads a plain decimal of at most 15 significant digits and 22 fraction digits without the digit list,
  the same arithmetic as the fast branch of `decimal_value` (`tests/native/float_short.zt`: 30 edge texts and 20,000
  generated ones read the same as with an `e0` suffix, which takes the old path).
- `number_value` reads `-?(0|[1-9][0-9]*)(\.[0-9]+)?` with `to_int` or `to_float` and leaves every other text to
  `parse_json` (module test against `parse_json`).
- The array element type is decided once per column at `RowDescription`; `timestamp_text` works on bytes.
- The runtime's UTF-8 check steps over one ASCII byte without a call (short values never reach the 8-byte step).

`sh bench/perf/postgres/run.sh <repo> 5`, same day, same machine:

| Shape | before (main 96dbfa4) | after | Go |
|---|---|---|---|
| `point` | 1,171.0 = 0.99x | 1,191.8 = 0.94x | 1,265.4 |
| `scan` | 253.3 = 4.00x | 124.4 = 1.94x | 64.0 |
| `insert` | 974.3 = 0.92x | 976.9 = 0.89x | 1,103.1 |
| `connect` | 343.3 = 0.72x | 408.7 = 0.79x | 517.9 |

Client CPU 817 -> 714 ms (Go 1,413 ms), peak RSS 124.5 MB both (Go 13.8 MB). After the fix `query()` takes about
86 ms of the probe's 113 ms (the value loop is the rest), and no part of it is the larger one: map building 18%,
allocation and free about 16%, UTF-8 checks 11%, `be32` reads 10% (the compiler reads `le64`, `be64` and `le16`
inline but calls the runtime twice for `be32`), number reads 16%, `timestamp_text` 7%. Accepted at 1.94x with that
cause: rows are `Map[Str, Json]` built from the server's text, against `pgx` scanning binary values into typed
variables with no allocation per row. Binary results and typed rows stay D4, after 0.1; the `be32` inline read is a
compiler gap.

## 15. Redis (stage D5, sketch)

S24 also names a key-value store. By hand it is about 40 lines of RESP, over the 20-line rule of
[shapes](shapes.md) §1, so the shape is fully `std` only with it. It is cheap because nothing is new: `connect` and
`connect_tls` (Redis TLS is implicit, no `start_tls`), `AUTH` as a command, and replies that are already JSON-shaped
(RESP3: null, integer, double, boolean, text, array, map). Intended surface, to be confirmed in a section added
here before its code: `std.redis` with `connect_redis(url) -> Result[Redis, Str]`,
`redis_command(db, parts: List[Str]) -> Result[Json, Str]` and `close(db)`. S24 is re-tagged at D3 on PostgreSQL
(its probe is eval 036); D5 adds its own oracle against the Redis image.

## 16. Stages

- D1 (large high, one or two sessions): the `pgx` baseline; `postgres.zt` with its tests and the hostile server; the
  value, parameter and authentication oracle; loader hint, embed, `lib/doc`, SPEC; the capabilities matrix rows;
  `tools/verify.sh` in Docker and `--mac`, `zt-x64-golden`. Merges with plaintext only, under the final URL rule.
- D2 (large high): gap row 12, `start_tls(conn: Conn, host: Str) -> Result[Conn, NetError]` in std.net with its
  short design in [tls](tls.md) and the S25 probe; SSLRequest and the `sslmode` rows; cleartext passwords over TLS;
  the TLS part of the oracle.
- D3 (mid medium): the bench and its numbers, eval task 036 with its references and hidden cases, the second
  reader, shapes and goals numbers, merge.
- D4 (large high), only for a shape D3 measures above 1.0x: the levers of §14, each with its tests.
- D5 (large high, small): `std.redis` (§15).

## 17. Sources

Read for this note (prose only), PostgreSQL 19 manual: "Frontend/Backend Protocol" (overview, message flow, message
formats, message data types, error and notice fields, SASL authentication), `to_json` in "JSON Functions", "Array
Input and Output Syntax", the date/time, numeric, boolean and binary type chapters, libpq's connection URI and
`sslmode` table (documentation, not code). RFC 5802 and RFC 7677 for SCRAM, from memory of their text; D1 reads
them. The PgBouncer configuration page (startup parameters it tracks, prepared statements in transaction pooling).
The API documentation of `pgx` v5, `database/sql`, node-postgres and psycopg for the comparison.

Not opened: the source of PostgreSQL, libpq, pgx, lib/pq, psycopg, rust-postgres, sqlx, node-postgres, hiredis or
redis-py. Implementation sessions keep to the same list.

Confirmed in D1 against PostgreSQL 14.25 and 19.0 (a probe, then the oracle): `to_json` gives `timestamptz` as
`2026-11-29T10:00:00.5+07:00` (offsets `+05:30` and `+07:06:30` in full, `BC` kept after the offset), `timestamp`
without the offset, `NaN` and the infinities of `double precision` and `numeric` as strings, `oid` as a string, and
drops array bounds; a domain's column reports its base type; a copy-in started by Parse, Bind, Execute and Sync
ends with one ReadyForQuery after the client's CopyFail and Sync; SCRAM accepts `n=,r=<nonce>` (the user name comes
from the startup message). Still unconfirmed: that the unnamed statement survives a Sync (D4 only). Confirmed in D1 from
`go doc` of pgx v5.13.0 (its API documentation): the default `default_query_exec_mode` is `cache_statement`
("automatically prepare and cache statements"), `statement_cache_capacity` 512.
