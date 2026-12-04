from http.client import HTTPConnection
import importlib.util
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

CASE_TIMEOUT_SECONDS = 20
SERVER_START_SECONDS = 10
SHOWN_FAILURES = 5
SHOWN_TEXT = 1500
NO_JSON = object()
UNSET_VARIABLES = {"MANIFEST_KEY"}


@dataclass
class Case:
    name: str
    args: list = field(default_factory=list)
    stdin: str = ""
    files: dict = field(default_factory=dict)
    dirs: list = field(default_factory=list)
    env: dict = field(default_factory=dict)
    stdout: Optional[str] = None
    stdout_json: Any = NO_JSON
    stderr_has: list = field(default_factory=list)
    exit_code: int = 0
    after: Optional[Callable[[Path], list]] = None


@dataclass
class Usage:
    wall_seconds: float
    cpu_seconds: float
    peak_rss_mb: float
    exit_code: int


def load_cases(task: Path):
    spec = importlib.util.spec_from_file_location(f"cases_{task.name.replace('-', '_')}", task / "cases.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def missing_requirements(task: Path) -> list:
    needs = getattr(load_cases(task), "REQUIRES", [])
    found = {"docker": shutil.which("docker") is not None, "psycopg": importlib.util.find_spec("psycopg") is not None,
             "cryptography": importlib.util.find_spec("cryptography") is not None}
    return [need for need in needs if not found[need]]


def is_program(task: Path) -> bool:
    return (task / "cases.py").is_file()


def clip(text: str) -> str:
    if len(text) <= SHOWN_TEXT:
        return text
    return text[:SHOWN_TEXT] + f"... ({len(text) - SHOWN_TEXT} more characters)"


def stage(directory: Path, case: Case) -> None:
    directory.mkdir(parents=True)
    for name in case.dirs:
        (directory / name).mkdir(parents=True, exist_ok=True)
    for name, text in case.files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text) if isinstance(text, bytes) else path.write_text(text)


def case_environment(extra: dict) -> dict:
    return {**{k: v for k, v in os.environ.items() if k not in UNSET_VARIABLES}, **extra}


def run(command: list, args: list, cwd: Path, stdin: str = "", timeout: float = CASE_TIMEOUT_SECONDS,
        env: Optional[dict] = None) -> Optional[subprocess.CompletedProcess]:
    try:
        return subprocess.run([*command, *args], cwd=cwd, input=stdin, capture_output=True, text=True,
                              timeout=timeout, env=case_environment(env or {}))
    except subprocess.TimeoutExpired:
        return None
    except UnicodeDecodeError as error:
        return subprocess.CompletedProcess([*command, *args], -1, "", f"output is not UTF-8: {error}")


def command_line(case: Case) -> str:
    shown = " ".join(["prog", *case.args])
    if case.stdin:
        shown += f" < input ({len(case.stdin.splitlines())} lines)"
    return shown


def same_json(text: str, expected) -> bool:
    try:
        return json.loads(text) == expected
    except json.JSONDecodeError:
        return False


def case_problems(case: Case, result: subprocess.CompletedProcess) -> list:
    problems = []
    if result.returncode != case.exit_code:
        problems.append(f"exit code {result.returncode}, expected {case.exit_code}")
    if case.stdout is not None and result.stdout != case.stdout:
        problems.append(f"stdout differs; expected:\n{clip(case.stdout)}")
    if case.stdout_json is not NO_JSON and not same_json(result.stdout, case.stdout_json):
        problems.append(f"stdout is not the expected JSON (whitespace and key order do not matter); expected:\n"
                        f"{clip(json.dumps(case.stdout_json))}")
    for text in case.stderr_has:
        if text not in result.stderr:
            problems.append(f"stderr does not contain {text!r}")
    return problems


def run_case(command: list, case: Case, directory: Path) -> Optional[str]:
    stage(directory, case)
    result = run(command, case.args, directory, case.stdin, env=case.env)
    if result is None:
        return f"case {case.name!r}: `{command_line(case)}` did not finish within {CASE_TIMEOUT_SECONDS} s"
    problems = case_problems(case, result)
    if case.after is not None:
        problems.extend(case.after(directory))
    if not problems:
        return None
    report = "\n".join(f"- {problem}" for problem in problems)
    return (f"case {case.name!r}: `{command_line(case)}`\n{report}\n"
            f"actual stdout:\n{clip(result.stdout)}\nactual stderr:\n{clip(result.stderr)}")


def case_failures(module, command: list, workdir: Path) -> list:
    if hasattr(module, "check"):
        return module.check(command, workdir)
    found = []
    for index, case in enumerate(module.cases()):
        failure = run_case(command, case, workdir / f"case-{index}")
        if failure:
            found.append(failure)
    return found


def grade(task: Path, command: list, workdir: Path) -> list:
    return case_failures(load_cases(task), command, workdir)


def failure_report(failures: list, total: Optional[int] = None) -> str:
    shown = failures[:SHOWN_FAILURES]
    more = len(failures) - len(shown)
    tail = f"\n\n... and {more} more failing case(s)" if more else ""
    return f"{len(failures)} case(s) failed:\n\n" + "\n\n".join(shown) + tail


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def accepts(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
            return True
    except OSError:
        return False


class Server:
    def __init__(self, command: list, port: int, cwd: Path, extra_args: tuple = ()):
        self.port = port
        self.stderr_path = cwd / "server-stderr.txt"
        self.stderr = self.stderr_path.open("w")
        self.process = subprocess.Popen([*command, str(port), *extra_args], cwd=cwd, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=self.stderr, start_new_session=True)
        self.rusage = None

    def wait_ready(self) -> Optional[str]:
        deadline = time.monotonic() + SERVER_START_SECONDS
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                return f"the server exited with code {self.process.returncode} before accepting connections; " \
                       f"stderr:\n{clip(self.stderr_path.read_text())}"
            if accepts(self.port):
                return None
            time.sleep(0.05)
        return f"the server did not accept connections on port {self.port} within {SERVER_START_SECONDS} s"

    def stop(self) -> None:
        if self.process.poll() is None:
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        try:
            _, _, self.rusage = os.wait4(self.process.pid, 0)
        except ChildProcessError:
            pass
        self.process.returncode = self.process.returncode or -9
        self.stderr.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stop()


def http(port: int, method: str, path: str, body: Optional[str] = None, timeout: float = 5.0) -> tuple:
    connection = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        headers = {"Connection": "close"}
        if body is not None:
            headers["Content-Type"] = "text/plain"
        connection.request(method, path, body=body.encode() if body is not None else None, headers=headers)
        response = connection.getresponse()
        return response.status, response.read().decode("utf-8", "replace")
    finally:
        connection.close()


def max_rss_mb(rusage) -> float:
    scale = 1 if sys.platform == "darwin" else 1024
    return rusage.ru_maxrss * scale / (1024 * 1024)


def measure(command: list, args: list, cwd: Path, stdin_path: Optional[Path] = None,
            timeout: float = 300, env: Optional[dict] = None) -> Usage:
    stdin = stdin_path.open("rb") if stdin_path else subprocess.DEVNULL
    started = time.monotonic()
    process = subprocess.Popen([*command, *args], cwd=cwd, stdin=stdin, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True,
                               env=case_environment(env or {}))
    deadline = started + timeout
    while True:
        pid, status, rusage = os.wait4(process.pid, os.WNOHANG)
        if pid:
            break
        if time.monotonic() > deadline:
            os.killpg(process.pid, signal.SIGKILL)
            pid, status, rusage = os.wait4(process.pid, 0)
            break
        time.sleep(0.005)
    wall = time.monotonic() - started
    if stdin_path:
        stdin.close()
    return Usage(round(wall, 3), round(rusage.ru_utime + rusage.ru_stime, 3), round(max_rss_mb(rusage), 1),
                 os.waitstatus_to_exitcode(status))
