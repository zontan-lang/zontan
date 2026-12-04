import socket
import subprocess
import threading
import time
from pathlib import Path

import blackbox

PATIENCE_SECONDS = 10
MANY_CLIENTS = 60
LINES_PER_CLIENT = 10
FLOOD_LINES = 3000
LONG_LINE = "x" * 100


def failed(label, got, want):
    return f"{label}: got {got!r}, expected {want!r}"


class Client:
    def __init__(self, port):
        self.socket = socket.create_connection(("127.0.0.1", port), timeout=PATIENCE_SECONDS)
        self.pending = b""

    def send(self, text):
        self.socket.sendall(text.encode())

    def read_line(self, timeout=PATIENCE_SECONDS):
        deadline = time.monotonic() + timeout
        while b"\n" not in self.pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            self.socket.settimeout(remaining)
            try:
                data = self.socket.recv(65536)
            except (socket.timeout, OSError):
                return None
            if not data:
                return None
            self.pending += data
        line, self.pending = self.pending.split(b"\n", 1)
        return line.decode()

    def read_lines(self, count, timeout=PATIENCE_SECONDS):
        lines = []
        deadline = time.monotonic() + timeout
        while len(lines) < count:
            line = self.read_line(max(0.0, deadline - time.monotonic()))
            if line is None:
                break
            lines.append(line)
        return lines

    def close(self):
        self.socket.close()


def connected(port, count):
    clients = [Client(port) for _ in range(count)]
    time.sleep(0.3)
    return clients


def expect_lines(label, client, want):
    got = client.read_lines(len(want))
    if got != want:
        return failed(label, got[:5], want[:5])
    return None


def delivery_and_no_echo(port):
    a, b, c = connected(port, 3)
    try:
        a.send("hello\n")
        problems = [expect_lines("B hears A", b, ["hello"]), expect_lines("C hears A", c, ["hello"])]
        b.send("reply\n")
        problems.append(expect_lines("A hears only B's line, so A got no echo", a, ["reply"]))
        return problems
    finally:
        for client in (a, b, c):
            client.close()


def partial_and_batched_lines(port):
    a, b = connected(port, 2)
    try:
        a.send("par")
        time.sleep(0.1)
        a.send("tial\nsecond\nthi")
        time.sleep(0.1)
        a.send("rd\n")
        return [expect_lines("pieces", b, ["partial", "second", "third"])]
    finally:
        a.close()
        b.close()


def order_per_sender(port):
    a, b = connected(port, 2)
    try:
        want = [f"line-{i}" for i in range(300)]
        a.send("".join(line + "\n" for line in want))
        return [expect_lines("300 lines in order", b, want)]
    finally:
        a.close()
        b.close()


def late_joiner_and_leaver(port):
    a, b = connected(port, 2)
    try:
        a.send("before\n")
        expect_lines("B hears before", b, ["before"])
        late = Client(port)
        time.sleep(0.3)
        a.send("after\n")
        problems = [expect_lines("late joiner hears only after", late, ["after"]),
                    expect_lines("B hears after", b, ["after"])]
        late.close()
        time.sleep(0.3)
        a.send("still here\n")
        problems.append(expect_lines("room works after a client left", b, ["still here"]))
        quitter = Client(port)
        quitter.close()
        time.sleep(0.3)
        a.send("again\n")
        problems.append(expect_lines("room works after a silent client left", b, ["again"]))
        return problems
    finally:
        a.close()
        b.close()


def silent_client_does_not_block(port):
    a, b, silent = connected(port, 3)
    try:
        received = []
        reader = threading.Thread(target=lambda: received.extend(b.read_lines(FLOOD_LINES, 20)))
        reader.start()
        for start in range(0, FLOOD_LINES, 100):
            a.send("".join(f"{i}-{LONG_LINE}\n" for i in range(start, start + 100)))
            time.sleep(0.005)
        reader.join(25)
        if len(received) != FLOOD_LINES:
            return [failed("a client that does not read stalled the others: B got lines", len(received), FLOOD_LINES)]
        if received[-1] != f"{FLOOD_LINES - 1}-{LONG_LINE}":
            return [failed("last flooded line", received[-1][:20], f"{FLOOD_LINES - 1}-xxx")]
        return []
    finally:
        for client in (a, b, silent):
            client.close()


def many_clients(port):
    clients = connected(port, MANY_CLIENTS)
    try:
        expected = (MANY_CLIENTS - 1) * LINES_PER_CLIENT
        counts = [0] * MANY_CLIENTS
        own = [0] * MANY_CLIENTS

        def listen_to(index):
            lines = clients[index].read_lines(expected, 20)
            counts[index] = len(lines)
            own[index] = sum(1 for line in lines if line.startswith(f"c{index}-"))

        listeners = [threading.Thread(target=listen_to, args=(i,)) for i in range(MANY_CLIENTS)]
        for thread in listeners:
            thread.start()
        for index, client in enumerate(clients):
            client.send("".join(f"c{index}-{k}\n" for k in range(LINES_PER_CLIENT)))
        for thread in listeners:
            thread.join(25)
        problems = []
        short = [i for i, count in enumerate(counts) if count != expected]
        if short:
            problems.append(failed(f"{len(short)} of {MANY_CLIENTS} clients did not get every line; first client "
                                   f"{short[0]} got", counts[short[0]], expected))
        if any(own):
            problems.append("a client received a line it sent itself")
        return problems
    finally:
        for client in clients:
            client.close()


def startup_failures(command, workdir):
    problems = []
    for label, args in (("no arguments", []), ("a word", ["abc"]), ("port 0", ["0"]), ("port 65536", ["65536"]),
                        ("two arguments", ["8080", "x"])):
        result = blackbox.run(command, args, workdir, timeout=5)
        if result is None:
            problems.append(f"chat with {label}: did not exit")
        elif result.returncode != 2 or "usage:" not in result.stderr:
            problems.append(f"chat with {label}: exit {result.returncode}, stderr {result.stderr[:100]!r}; "
                            f"expected exit 2 with `usage:`")
    return problems


def port_in_use_failure(command, workdir):
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        result = blackbox.run(command, [str(holder.getsockname()[1])], workdir, timeout=5)
    if result is None:
        return ["chat on a port in use: did not exit"]
    if result.returncode != 1 or "error:" not in result.stderr:
        return [f"chat on a port in use: exit {result.returncode}, stderr {result.stderr[:100]!r}; "
                f"expected exit 1 with `error:`"]
    return []


def check(command, workdir):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    problems = startup_failures(command, workdir) + port_in_use_failure(command, workdir)
    port = blackbox.free_port()
    with blackbox.Server(command, port, workdir) as server:
        not_ready = server.wait_ready()
        if not_ready:
            return problems + [not_ready]
        results = []
        for scenario in (delivery_and_no_echo, partial_and_batched_lines, order_per_sender, late_joiner_and_leaver,
                         silent_client_does_not_block, many_clients):
            try:
                results += scenario(port)
            except OSError as error:
                results.append(f"{scenario.__name__}: connection failed: {error}")
        if server.process.poll() is not None:
            results.append(f"the server exited with code {server.process.returncode} while serving clients")
    return problems + [result for result in results if result]
