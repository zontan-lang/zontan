import os
import signal
import socket
import subprocess
import threading
import time
from pathlib import Path

import blackbox

CONFIG = "names.txt"
STATE = "counts.txt"
RELOAD_SECONDS = 5
EXIT_SECONDS = 5
PARALLEL_CLIENTS = 8
HITS_PER_CLIENT = 25
BURST = 20


def failed(label, got, want):
    return f"{label}: got {got!r}, expected {want!r}"


def expect(port, method, path, status, want_body=None):
    try:
        got_status, got_body = blackbox.http(port, method, path, "" if method == "POST" else None)
    except OSError as error:
        return f"{method} {path}: request failed: {error}"
    if got_status != status:
        return failed(f"{method} {path} status", got_status, status)
    if want_body is not None and got_body.strip() != want_body:
        return failed(f"{method} {path} body", got_body[:200], want_body)
    return None


def hit_status(port, name):
    try:
        return blackbox.http(port, "POST", f"/hit/{name}", "")
    except OSError as error:
        return None, str(error)


def poll_until_allowed(port, name, want_body):
    deadline = time.monotonic() + RELOAD_SECONDS
    status, body = None, ""
    while time.monotonic() < deadline:
        status, body = hit_status(port, name)
        if status != 403:
            break
        time.sleep(0.05)
    if status != 200 or body.strip() != want_body:
        return f"after SIGHUP with `{name}` added to the config, POST /hit/{name} gave {status} {body[:80]!r} " \
               f"within {RELOAD_SECONDS} s; expected 200 {want_body!r}"
    return None


def alive(server, after):
    if server.process.poll() is not None:
        return f"the program exited with code {server.process.returncode} after {after}"
    return None


def send(server, signo):
    try:
        os.kill(server.process.pid, signo)
    except ProcessLookupError:
        pass


def stops_cleanly(server, signo, directory, want_state):
    send(server, signo)
    try:
        code = server.process.wait(timeout=EXIT_SECONDS)
    except subprocess.TimeoutExpired:
        return [f"the program did not exit within {EXIT_SECONDS} s of {signal.Signals(signo).name}"]
    problems = []
    if code != 0:
        problems.append(f"after {signal.Signals(signo).name}: exit code {code}, expected 0")
    state = directory / STATE
    got = state.read_text() if state.exists() else None
    if got != want_state:
        problems.append(failed(f"state file after {signal.Signals(signo).name}", got, want_state))
    return problems


def hit_many(port, name, errors):
    for _ in range(HITS_PER_CLIENT):
        status, body = hit_status(port, name)
        if status != 200:
            errors.append(f"parallel POST /hit/{name}: {status} {body[:80]!r}")
            return


def parallel_hits(port, name, before):
    errors = []
    clients = [threading.Thread(target=hit_many, args=(port, name, errors)) for _ in range(PARALLEL_CLIENTS)]
    for client in clients:
        client.start()
    for client in clients:
        client.join()
    total = before + PARALLEL_CLIENTS * HITS_PER_CLIENT
    return errors[:3] + [expect(port, "GET", f"/count/{name}", 200, str(total))]


def basics(port):
    steps = [
        ("POST", "/hit/apple", 200, "1"),
        ("POST", "/hit/apple", 200, "2"),
        ("POST", "/hit/apple", 200, "3"),
        ("POST", "/hit/banana", 200, "1"),
        ("POST", "/hit/cherry", 403, None),
        ("GET", "/count/cherry", 200, "0"),
        ("GET", "/count/apple", 200, "3"),
        ("GET", "/count/never-seen_1", 200, "0"),
        ("POST", "/hit/Apple", 400, None),
        ("POST", "/hit/" + "a" * 33, 400, None),
        ("GET", "/count/has.dot", 400, None),
        ("GET", "/count/", 400, None),
        ("POST", "/hit/", 400, None),
        ("GET", "/count/" + "z" * 32, 200, "0"),
        ("GET", "/nope", 404, None),
        ("GET", "/", 404, None),
        ("GET", "/count", 404, None),
        ("GET", "/hit/apple", 404, None),
        ("POST", "/count/apple", 404, None),
        ("GET", "/count/apple", 200, "3"),
    ]
    return [expect(port, method, path, status, body) for method, path, status, body in steps]


def main_scenario(command, directory):
    directory.mkdir(parents=True)
    (directory / CONFIG).write_text("apple\n\n  banana\t\r\n   \n")
    port = blackbox.free_port()
    with blackbox.Server(command, port, directory, (CONFIG, STATE)) as server:
        not_ready = server.wait_ready()
        if not_ready:
            return [not_ready]
        send(server, signal.SIGHUP)
        time.sleep(0.3)
        problems = [alive(server, "a SIGHUP sent as soon as the port accepted connections")]
        if problems[0]:
            return problems
        problems += basics(port)
        (directory / CONFIG).write_text("apple\ncherry\n")
        send(server, signal.SIGHUP)
        problems.append(poll_until_allowed(port, "cherry", "1"))
        problems.append(expect(port, "POST", "/hit/banana", 403))
        problems.append(expect(port, "GET", "/count/banana", 200, "1"))
        (directory / CONFIG).write_text("apple\nNOT OK\n")
        send(server, signal.SIGHUP)
        time.sleep(0.5)
        problems.append(alive(server, "a SIGHUP with an invalid config"))
        problems.append(expect(port, "POST", "/hit/cherry", 200, "2"))
        (directory / CONFIG).unlink()
        send(server, signal.SIGHUP)
        time.sleep(0.5)
        problems.append(alive(server, "a SIGHUP with the config file missing"))
        problems.append(expect(port, "POST", "/hit/cherry", 200, "3"))
        problems.append(expect(port, "POST", "/hit/apple", 200, "4"))
        problems += parallel_hits(port, "apple", 4)
        (directory / CONFIG).write_text("apple\ncherry\n")
        for _ in range(BURST):
            send(server, signal.SIGHUP)
        time.sleep(0.5)
        problems.append(alive(server, f"{BURST} SIGHUPs in a burst"))
        problems.append(expect(port, "POST", "/hit/cherry", 200, "4"))
        problems = [problem for problem in problems if problem]
        if server.process.poll() is not None:
            return problems
        apple = 4 + PARALLEL_CLIENTS * HITS_PER_CLIENT
        return problems + stops_cleanly(server, signal.SIGTERM, directory, f"apple {apple}\nbanana 1\ncherry 4\n")


def restart_scenario(command, directory):
    directory.mkdir(parents=True)
    (directory / CONFIG).write_text("apple\ncherry\n")
    (directory / STATE).write_text("cherry 2\nbanana 1\napple 7\n")
    port = blackbox.free_port()
    with blackbox.Server(command, port, directory, (CONFIG, STATE)) as server:
        not_ready = server.wait_ready()
        if not_ready:
            return ["restart from a state file: " + not_ready]
        problems = [
            expect(port, "GET", "/count/apple", 200, "7"),
            expect(port, "GET", "/count/banana", 200, "1"),
            expect(port, "POST", "/hit/cherry", 200, "3"),
            expect(port, "POST", "/hit/banana", 403),
        ]
        problems = ["restart from a state file: " + problem for problem in problems if problem]
        return problems + stops_cleanly(server, signal.SIGINT, directory, "apple 7\nbanana 1\ncherry 3\n")


def early_stop_scenario(command, directory):
    directory.mkdir(parents=True)
    (directory / CONFIG).write_text("")
    port = blackbox.free_port()
    with blackbox.Server(command, port, directory, (CONFIG, STATE)) as server:
        not_ready = server.wait_ready()
        if not_ready:
            return ["an empty config: " + not_ready]
        problems = [expect(port, "POST", "/hit/apple", 403)]
        problems = ["an empty config: " + problem for problem in problems if problem]
        return problems + stops_cleanly(server, signal.SIGTERM, directory, "")


def startup_case(command, directory, args, files, code, marker):
    directory.mkdir(parents=True)
    for name, text in files.items():
        (directory / name).write_text(text)
    result = blackbox.run(command, args, directory, timeout=5)
    shown = f"tally {' '.join(args)}" + (f" with {files}" if files else "")
    if result is None:
        return f"{shown}: did not exit"
    if result.returncode != code or marker not in result.stderr:
        return f"{shown}: exit {result.returncode}, stderr {result.stderr[:100]!r}; expected exit {code} with `{marker}`"
    return None


def startup_failures(command, workdir):
    port = str(blackbox.free_port())
    usages = [[], ["abc", CONFIG, STATE], ["0", CONFIG, STATE], ["70000", CONFIG, STATE], [port, CONFIG],
              [port, CONFIG, STATE, "extra"]]
    good = {CONFIG: "apple\n"}
    errors = [
        {},
        {CONFIG: "apple\nBad Name\n"},
        {CONFIG: "apple\n" + "a" * 33 + "\n"},
        {**good, STATE: "apple x\n"},
        {**good, STATE: "apple 0\n"},
        {**good, STATE: "apple 01\n"},
        {**good, STATE: "apple -3\n"},
        {**good, STATE: "apple 3\napple 4\n"},
        {**good, STATE: "Apple 3\n"},
        {**good, STATE: "apple  3\n"},
        {**good, STATE: "apple\n"},
    ]
    problems = [startup_case(command, workdir / f"usage-{i}", args, good, 2, "usage:") for i, args in enumerate(usages)]
    problems += [startup_case(command, workdir / f"error-{i}", [port, CONFIG, STATE], files, 1, "error:")
                 for i, files in enumerate(errors)]
    busy = int(port)
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", busy))
        holder.listen()
        problems.append(startup_case(command, workdir / "port-in-use", [str(busy), CONFIG, STATE], good, 1, "error:"))
    return [problem for problem in problems if problem]


def check(command, workdir):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    problems = startup_failures(command, workdir)
    problems += main_scenario(command, workdir / "main")
    problems += restart_scenario(command, workdir / "restart")
    problems += early_stop_scenario(command, workdir / "empty")
    return problems
