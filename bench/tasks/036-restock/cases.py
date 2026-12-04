import fcntl
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import blackbox
from blackbox import Case

REQUIRES = ["docker", "psycopg"]
IMAGE = "postgres:19-alpine"
PORT = 54036
USER = "restock"
POLICY = ["--allow-read=.", f"--allow-net=127.0.0.1:{PORT}", "--allow-env=DATABASE_URL"]
LOCK_PATH = Path(tempfile.gettempdir()) / "zontan-bench-036.lock"
SERVER_START_SECONDS = 60
URL = f"postgres://{USER}:{USER}@127.0.0.1:{PORT}/{USER}"
WRONG_PASSWORD_URL = f"postgres://{USER}:wrong@127.0.0.1:{PORT}/{USER}"
SCHEMA = """
create table products (sku text primary key, name text not null, price numeric(10, 2) not null, stock int not null,
                       reorder_level int not null, warehouse text not null, last_sale timestamptz);
create table orders (id bigint primary key, total numeric(12, 2) not null, placed_at timestamptz not null);
"""
PRODUCTS_AFTER = ("select sku || '|' || stock || '|' || coalesce(to_char(last_sale at time zone 'UTC', "
                  "'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"'), '-') from products order by sku collate \"C\"")
ORDERS_AFTER = ("select id || '|' || total || '|' || to_char(placed_at at time zone 'UTC', "
                "'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"') from orders order by id")
HEADER = "sku,name,stock,reorder_level,last_sale\n"
CATALOG = [
    ("A1", "Anvil", "12.50", 5, 3, "north", "2026-01-01T00:00:00Z"),
    ("B2", "Bolt, steel", "0.25", 100, 50, "north", None),
    ("C3", 'Clamp "big"', "7.99", 2, 4, "south", None),
    ("D4", "Drill", "99.00", 1, 1, "south", "2025-12-31T23:59:59Z"),
    ("a1", "lower anvil", "1.00", 0, 2, "east", None),
]
CATALOG_STATE = {"A1": (5, "2026-01-01T00:00:00Z"), "B2": (100, "-"), "C3": (2, "-"), "D4": (1, "2025-12-31T23:59:59Z"),
                 "a1": (0, "-")}


def products_text(state):
    return "".join(f"{sku}|{stock}|{last}\n" for sku, (stock, last) in sorted(state.items()))


def orders_text(rows):
    return "".join(f"{id}|{total}|{placed}\n" for id, total, placed in rows)


def sql_value(value):
    return "null" if value is None else "'" + str(value).replace("'", "''") + "'"


def seed_sql(extra_orders):
    products = "".join(
        f"insert into products values ({sql_value(sku)}, {sql_value(name)}, {price}, {stock}, {level}, "
        f"{sql_value(warehouse)}, {sql_value(last)});" for sku, name, price, stock, level, warehouse, last in CATALOG)
    orders = "".join(f"insert into orders values ({id}, 1.00, '2026-01-01T00:00:00Z');" for id in extra_orders)
    return products + orders


class Server:
    def __init__(self):
        self.name = f"zt-restock-{int(time.time() * 1000)}"

    def psql(self, sql, tuples_only=True):
        flags = ["-At"] if tuples_only else []
        result = subprocess.run(["docker", "exec", "-i", self.name, "psql", "-U", USER, "-d", USER, "-q",
                                 "-v", "ON_ERROR_STOP=1", *flags], input=sql, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"psql failed: {result.stderr}")
        return result.stdout

    def start(self):
        subprocess.run(["docker", "run", "-d", "--rm", "--name", self.name, "-p", f"127.0.0.1:{PORT}:5432",
                        "-e", f"POSTGRES_USER={USER}", "-e", f"POSTGRES_PASSWORD={USER}", "-e", f"POSTGRES_DB={USER}",
                        IMAGE], check=True, capture_output=True)
        deadline = time.monotonic() + SERVER_START_SECONDS
        while time.monotonic() < deadline:
            ready = subprocess.run(["docker", "exec", self.name, "pg_isready", "-q", "-h", "127.0.0.1", "-U", USER])
            if ready.returncode == 0:
                self.psql(SCHEMA)
                return
            time.sleep(0.5)
        raise RuntimeError(f"the PostgreSQL server {IMAGE} did not become ready within {SERVER_START_SECONDS} s")

    def stop(self):
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)

    def reset(self, extra_orders):
        self.psql("truncate products, orders;" + seed_sql(extra_orders))


@contextmanager
def serving():
    with LOCK_PATH.open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        server = Server()
        try:
            server.start()
            yield server
        finally:
            server.stop()


def scenario(name, lines, warehouses, stdout, state, orders=(), existing_orders=(), exit_code=0, url=URL, args=None):
    return {"name": name, "file": "".join(line + "\n" for line in lines), "args": args, "warehouses": warehouses,
            "stdout": stdout, "products": products_text(state), "orders": orders_text(orders),
            "existing": existing_orders, "exit_code": exit_code, "url": url}


def with_stock(**changes):
    state = dict(CATALOG_STATE)
    state.update({sku: change for sku, change in changes.items()})
    return state


def low_stock(*rows):
    return HEADER + "".join(rows)


def scenarios():
    placed = "2026-02-01T10:00:00Z"
    shipped_a = with_stock(A1=(3, placed))
    return [
        scenario("one order ships", [f"1,A1,2,{placed}"], ["north"],
                 "order 1 shipped 25.00\n\n" + low_stock(), shipped_a, [(1, "25.00", placed)]),
        scenario("low stock in the listed warehouses, byte order", [f"1,A1,3,{placed}"], ["north", "south", "east"],
                 "order 1 shipped 37.50\n\n" + low_stock(f"A1,Anvil,2,3,{placed}\n", 'C3,"Clamp ""big""",2,4,\n',
                                                         "a1,lower anvil,0,2,\n"),
                 with_stock(A1=(2, placed)), [(1, "37.50", placed)]),
        scenario("a warehouse that is not listed is skipped", [], ["north"],
                 "\n" + low_stock(), CATALOG_STATE),
        scenario("an order is rejected as a whole", [f"1,A1,2,{placed}", f"1,B2,101,{placed}", f"2,D4,1,{placed}"],
                 ["south"], "order 1 rejected\norder 2 shipped 99.00\n\n" + low_stock('C3,"Clamp ""big""",2,4,\n', f"D4,Drill,0,1,{placed}\n"),
                 with_stock(D4=(0, placed)), [(2, "99.00", placed)]),
        scenario("an unknown sku rejects the order", [f"1,A1,1,{placed}", f"1,ZZ,1,{placed}"], ["north"],
                 "order 1 rejected\n\n" + low_stock(), CATALOG_STATE),
        scenario("lines of one order need not be next to each other",
                 [f"1,A1,1,{placed}", f"2,B2,10,{placed}", f"1,B2,10,2026-02-01T11:00:00Z"], ["north"],
                 "order 1 shipped 15.00\norder 2 shipped 2.50\n\n" + low_stock(),
                 with_stock(A1=(4, placed), B2=(80, "2026-02-01T11:00:00Z")),
                 [(1, "15.00", placed), (2, "2.50", placed)]),
        scenario("the same sku twice in one order", [f"1,A1,3,{placed}", f"1,A1,3,{placed}"], ["north"],
                 "order 1 rejected\n\n" + low_stock(), CATALOG_STATE),
        scenario("an order id that exists is rejected", [f"7,A1,1,{placed}"], ["north"],
                 "order 7 rejected\n\n" + low_stock(), CATALOG_STATE, [(7, "1.00", "2026-01-01T00:00:00Z")], [7]),
        scenario("last sale keeps the latest time, offsets are read",
                 [f"1,A1,1,2025-06-01T00:00:00+02:00", f"2,B2,1,2026-03-01T12:30:00+07:00"], ["north"],
                 "order 1 shipped 12.50\norder 2 shipped 0.25\n\n" + low_stock(),
                 with_stock(A1=(4, "2026-01-01T00:00:00Z"), B2=(99, "2026-03-01T05:30:00Z")),
                 [(1, "12.50", "2025-05-31T22:00:00Z"), (2, "0.25", "2026-03-01T05:30:00Z")]),
        scenario("exact money", [f"1,B2,3,{placed}", f"1,C3,1,{placed}"], ["north"],
                 "order 1 shipped 8.74\n\n" + low_stock(), with_stock(B2=(97, placed), C3=(1, placed)),
                 [(1, "8.74", placed)]),
        scenario("blank lines are skipped", ["", f"1,D4,1,{placed}", ""], ["north"],
                 "order 1 shipped 99.00\n\n" + low_stock(), with_stock(D4=(0, placed)), [(1, "99.00", placed)]),
        scenario("a line that is not valid changes nothing", [f"1,A1,1,{placed}", "2,A1,x,2026-02-01T10:00:00Z"],
                 ["north"], "", CATALOG_STATE, exit_code=1),
        scenario("a quantity of zero is not valid", [f"1,A1,0,{placed}"], ["north"], "", CATALOG_STATE, exit_code=1),
        scenario("a time that is not RFC 3339 is not valid", ["1,A1,1,yesterday"], ["north"], "", CATALOG_STATE,
                 exit_code=1),
        scenario("too few fields", ["1,A1,1"], ["north"], "", CATALOG_STATE, exit_code=1),
        scenario("a server that refuses the password", [f"1,A1,1,{placed}"], ["north"], "", CATALOG_STATE,
                 exit_code=1, url=WRONG_PASSWORD_URL),
        scenario("no warehouse", [f"1,A1,1,{placed}"], [], "", CATALOG_STATE, exit_code=2),
        scenario("a missing file", [], ["north"], "", CATALOG_STATE, exit_code=1, args=["absent.txt", "north"]),
    ]


def failures_of(server, command, workdir, index, spec):
    server.reset(spec["existing"])
    directory = workdir / f"case-{index}"
    case = Case(spec["name"], spec["args"] if spec["args"] is not None else ["orders.txt", *spec["warehouses"]],
                files={"orders.txt": spec["file"]}, env={"DATABASE_URL": spec["url"]}, stdout=spec["stdout"],
                exit_code=spec["exit_code"], stderr_has=["error:"] if spec["exit_code"] else [])
    failure = blackbox.run_case(command, case, directory)
    found = [failure] if failure else []
    for what, query, expected in (("products", PRODUCTS_AFTER, spec["products"]), ("orders", ORDERS_AFTER, spec["orders"])):
        actual = server.psql(query)
        if actual != expected:
            found.append(f"case {spec['name']!r}: table {what} afterwards differs; expected:\n{expected}actual:\n{actual}")
    return found


def check(command, workdir):
    failures = []
    with serving() as server:
        for index, spec in enumerate(scenarios()):
            failures += failures_of(server, command, workdir, index, spec)
    return failures
