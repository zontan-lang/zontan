#!/usr/bin/env python3
"""Runs inside the zontan-resources container (privileged, cgroup v2); started by run.py."""
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path("/tmp/d1")
CGROUP = Path("/sys/fs/cgroup")
SERVER_PORT = 18091
CONNECTIONS = 1000


class Group:
    counter = 0

    def __init__(self):
        Group.counter += 1
        self.path = CGROUP / ("d1probe%d" % Group.counter)
        self.path.mkdir()
        (self.path / "memory.max").write_text("4G")

    def enter(self):
        Path(self.path / "cgroup.procs").write_text("0")

    def read_mb(self, name):
        return int((self.path / name).read_text()) / 1048576

    def cpu_us(self):
        for line in (self.path / "cpu.stat").read_text().splitlines():
            if line.startswith("usage_usec "):
                return int(line.split()[1])
        return 0

    def close(self):
        (self.path / "cgroup.kill").write_text("1")
        for _ in range(200):
            if "populated 0" in (self.path / "cgroup.events").read_text():
                break
            time.sleep(0.05)
        self.path.rmdir()


def setup_cgroups():
    harness = CGROUP / "harness"
    harness.mkdir(exist_ok=True)
    for pid in (CGROUP / "cgroup.procs").read_text().split():
        try:
            (harness / "cgroup.procs").write_text(pid)
        except OSError:
            pass
    (CGROUP / "cgroup.subtree_control").write_text("+cpu +memory +pids")


def build():
    setup_cgroups()
    OUT.mkdir(exist_ok=True)
    for name in ("spawn", "units", "server", "mark"):
        subprocess.run(["clang", "-O2", "-pthread", "-o", str(OUT / name), str(HERE / (name + ".c"))], check=True)


def spawn_rows():
    rows = []
    for heap in (0, 200):
        for mode in ("fork", "pthread", "pthread_64k", "pthread_heap", "clone", "clone_cached", "pool"):
            command = ["taskset", "-c", "0", str(OUT / "spawn"), mode, str(heap), "2000"]
            best = min(float(re.search(r"per_task_us=([\d.]+)", subprocess.run(
                command, capture_output=True, text=True, check=True).stdout).group(1)) for _ in range(3))
            rows.append({"heap_mb": heap, "mode": mode, "per_task_us": best})
    return rows


def units_rows():
    rows = []
    cases = [("fork", 0, 0, 0), ("fork", 8, 16, 0), ("thread", 0, 0, 0), ("thread", 8, 16, 0),
             ("thread", 8, 16, 262144)]
    for mode, pages, stack_kb, thread_stack in cases:
        group = Group()
        before_cpu = group.cpu_us()
        process = subprocess.Popen([str(OUT / "units"), mode, "1000", str(pages), str(stack_kb), str(thread_stack)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, preexec_fn=group.enter)
        line = process.stdout.readline()
        time.sleep(0.5)
        current = group.read_mb("memory.current")
        cpu = (group.cpu_us() - before_cpu) / 1000
        process.stdin.write("x")
        process.stdin.close()
        process.wait()
        group.close()
        rows.append({"mode": mode, "heap_pages": pages, "stack_kb": stack_kb, "thread_stack": thread_stack,
                     "memory_mb": round(current, 1), "cpu_ms": round(cpu, 1), "line": line.strip()})
    return rows


def wait_for_port(port):
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return True
        except OSError:
            time.sleep(0.1)
    return False


def read_head(connection):
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = connection.recv(65536)
        if not chunk:
            return
        data += chunk


def parse_wrk(text):
    def number(pattern):
        match = re.search(pattern, text)
        return match.group(1) if match else None

    def milliseconds(value):
        match = re.fullmatch(r"([\d.]+)(us|ms|s)", value or "")
        return float(match.group(1)) * {"us": 0.001, "ms": 1, "s": 1000}[match.group(2)] if match else None

    return {"rps": float(number(r"Requests/sec:\s+([\d.]+)") or 0), "requests": int(number(r"(\d+) requests in") or 0),
            "p50_ms": milliseconds(number(r"50%\s+([\d.]+(?:us|ms|s))")),
            "p99_ms": milliseconds(number(r"99%\s+([\d.]+(?:us|ms|s))"))}


def server_row(mode):
    group = Group()
    process = subprocess.Popen(["taskset", "-c", "0,1", str(OUT / "server"), mode], stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=group.enter)
    process.stdin.write(b"%d\n%d\n" % (SERVER_PORT, CONNECTIONS))
    process.stdin.flush()
    try:
        if not wait_for_port(SERVER_PORT):
            return {"mode": mode, "failure": "server did not start"}
        time.sleep(1)
        idle = group.read_mb("memory.current")
        held = []
        for i in range(CONNECTIONS):
            connection = socket.create_connection(("127.0.0.1", SERVER_PORT), timeout=10)
            connection.sendall(b"GET /idle/%d HTTP/1.1\r\nHost: x\r\n\r\n" % i)
            read_head(connection)
            held.append(connection)
        time.sleep(1)
        with_connections = group.read_mb("memory.current")
        for connection in held:
            connection.close()
        time.sleep(1)
        cpu_before = group.cpu_us()
        wrk = subprocess.run(["taskset", "-c", "2,3", "wrk", "-t", "2", "-c", str(CONNECTIONS), "-d", "10s", "--latency",
                              "http://127.0.0.1:%d/items/42" % SERVER_PORT], capture_output=True, text=True)
        cpu = group.cpu_us() - cpu_before
        stats = parse_wrk(wrk.stdout)
        stats.update({"mode": mode, "idle_mb": round(idle, 1), "connections_mb": round(with_connections, 1),
                      "cpu_us_per_request": round(cpu / stats["requests"], 2) if stats["requests"] else None})
        return stats
    finally:
        process.kill()
        group.close()


def main():
    build()
    wanted = sys.argv[1:] or ["spawn", "units", "mark", "server"]
    results = {}
    if "spawn" in wanted:
        results["spawn"] = spawn_rows()
    if "units" in wanted:
        results["units"] = units_rows()
    if "mark" in wanted:
        results["mark"] = [subprocess.run([str(OUT / "mark"), "1600000"], capture_output=True, text=True).stdout.strip()
                           for _ in range(3)]
    if "server" in wanted:
        results["server"] = [server_row(mode) for mode in ("prefork_proc", "prefork_thread", "thread_per_conn")]
    print(json.dumps(results, indent=1))


main()
