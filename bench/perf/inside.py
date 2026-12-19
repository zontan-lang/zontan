"""Runs inside the zontan-resources container (privileged, cgroup v2) and measures Zontan, Rust (musl static and
glibc dynamic) and Go on resources: time, CPU time and memory per program, plus system scenarios.
Writes /w/results.json. Started by resources.zt, not by hand.

Usage: python3 /w/src/bench/inside.py [program ... | none] [--runs N] [--size program=N ...] [--scenarios a,b,c]
       [--langs zt,rs,gnu,go] [--skip-selfbuild] [--pads K]

--pads K (default 8 on x86-64, 1 elsewhere): each Zontan program is also built with ZONTAN_X64_PAD = 64*k/K dead
bytes before its code, k = 1..K-1, and its time and CPU are the mean over the K layouts (x86-64 single-binary
timings swing 15-30% with code placement mod 64 bytes; docs/notes/x64-layout.md).

On macOS (host mode, no cgroups: CPU and peak come from wait4) only the TLS network scenarios run, from the repo:
       python3 bench/perf/inside.py none --scenarios tls_handshake,https,tls_conns --langs zt,go
"""
import argparse
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

os.environ["ZONTAN_SAFE_IR"] = "strict"

HOST = sys.platform == "darwin"
X64_HOST = platform.machine() in ("x86_64", "AMD64")
MUSL_TARGET = "x86_64-unknown-linux-musl" if X64_HOST else "aarch64-unknown-linux-musl"
LAYOUT_PERIOD = 64
CGROUP = Path("/sys/fs/cgroup")
REPO = Path(__file__).resolve().parent.parent.parent
BENCH = REPO / "bench" / "perf" if HOST else Path("/w/src/bench")
HOST_WORK = Path.home() / ".cache" / "zontan-native" / "tls-bench"
OUT = HOST_WORK / "bin" if HOST else Path("/tmp/bin")
SCRATCH = HOST_WORK / "scratch" if HOST else Path("/tmp/scratch")
ZONTAN = REPO / "bin" / "zontan" if HOST else Path("/w/zontan")
RESULTS = HOST_WORK / "results.json" if HOST else Path("/w/results.json")
TLS_FIXTURE = REPO / "tests" / "tls" / "fixture" / "server.go" if HOST else Path("/w/src/fixture/server.go")
LANGS = ["zt", "rs", "gnu", "c", "cs", "go", "cn", "rn"]
EXTENSIONS = {"zt": ["zt"], "rs": ["rs"], "gnu": ["rs"], "rn": ["rs"], "go": ["go"],
              "c": ["c", "cpp"], "cs": ["c", "cpp"], "cn": ["c", "cpp"]}
SCENARIO_LANGS = ["zt", "rs", "c", "go"]
C_FLAGS = {"c": ["-O2"], "cs": ["-O2", "-static"], "cn": ["-O3", "-mcpu=apple-m4"]}
EXTRA_SIZES = {"hello": 0, "spawn": 2000}
SIZE_OVERRIDES = {"nbody": 10000000, "spectral_norm": 3000, "word_freq": 10000000, "pipeline": 10000000}
MICRO = {"hello", "spawn"}
STARTUP_LOOPS = 1000
RUN_TIMEOUT = 900
SCENARIOS = ["fanout", "server", "kv_server", "hub", "parallel", "wordcount", "copy", "burst", "burst_mid", "spawn_heap", "run_loop", "run_capture",
             "encode", "hash", "tls", "tls_handshake", "https", "tls_conns", "stat_rename",
             "time_format", "path", "url", "download"]
GROUP_MEMORY_MAX = "4G"
BACKEND_PORT = 18080
SERVER_PORT = 18081
PARALLEL_N = 4000000
ALL_CORES = "zt_all_cores"
PROGRAM_ENV = {"zt": dict(os.environ, ZONTAN_CPUS="1")}
PINNED_CPUS = {"http_server": "0-3"}
FILE_PROGRAMS = {"zt_file": "wordcount_file", "zt_read_file": "read_file", "zt_read_bytes": "read_bytes"}
WORDCOUNT_SIZES = [("200mb", 200 * 1000 * 1000, 3), ("2gb", 2 * 1000 * 1000 * 1000, 1)]
BURST_N, BURST_ROUNDS = 1000000, 5
BURST_MID_SHAPES = [("1.5k", 60000, 1536), ("16k", 6000, 16384), ("128k", 800, 131072)]
BURST_MID_KEEP_ONE_IN = 64
SPAWN_HEAP_CASES = [(0, 2000), (0, 0), (200, 2000), (200, 0)]
RUN_LOOP_CASES = [(0, 1000), (0, 0), (200, 1000), (200, 0)]
RUN_CAPTURE_SIZE = 100 * 1000 * 1000
ENCODE_SIZE = 256 * 1024 * 1024
ENCODE_OPERATIONS = ["hex", "from_hex", "base64", "from_base64"]
ENCODE_LANGS = {"zt", "go"}
HASH_ALGORITHMS = ["md5", "sha1", "sha256", "sha512"]
STAT_RENAME_CALLS = 1000000
STAT_RENAME_OPERATIONS = ["stat", "lstat", "rename"]
TIME_FORMAT_CALLS = 1000000
TIME_FORMAT_OPERATIONS = ["format", "parse", "utc"]
PATH_CALLS = 1000000
PATH_OPERATIONS = ["clean", "clean_messy", "join", "base", "dir", "ext", "relative", "under"]
URL_CALLS = 1000000
URL_OPERATIONS = ["parse", "parse_short", "resolve", "encode", "decode", "pairs", "value", "text"]
DOWNLOAD_PORT = 18082
DOWNLOAD_SIZE = 64 * 1024 * 1024
DOWNLOAD_CASES = [("sized", 10), ("chunked", 10), ("sized", 1), ("chunked", 1)]
TLS_PATTERNS = {
    "aes-128-gcm seal": r"^aes-128-gcm \d+ MB: seal ([\d.]+) ms",
    "aes-128-gcm open": r"^aes-128-gcm \d+ MB: seal [\d.]+ ms, open ([\d.]+) ms",
    "aes-128-gcm open in place": r"^aes-128-gcm \d+ MB in place: open ([\d.]+) ms",
    "chacha20-poly1305 seal": r"^chacha20-poly1305 \d+ MB: seal ([\d.]+) ms",
    "chacha20-poly1305 open": r"^chacha20-poly1305 \d+ MB: seal [\d.]+ ms, open ([\d.]+) ms",
    "x25519 us": r"^x25519: (\d+) us per call",
    "rsa-2048 pkcs1v15 verify us": r"^rsa-2048 pkcs1v15 verify: (\d+) us per call",
    "rsa-4096 pkcs1v15 verify us": r"^rsa-4096 pkcs1v15 verify: (\d+) us per call",
    "rsa-2048 pss verify us": r"^rsa-2048 pss verify: (\d+) us per call",
    "ecdsa p-256 verify us": r"^ecdsa p-256 verify: (\d+) us per call",
    "ecdsa p-384 verify us": r"^ecdsa p-384 verify: (\d+) us per call",
    "ecdsa p-521 verify us": r"^ecdsa p-521 verify: (\d+) us per call",
    "ecdsa p-256 first call us": r"^ecdsa p-256 verify: \d+ us per call, first call (\d+) us",
    "ecdsa p-384 first call us": r"^ecdsa p-384 verify: \d+ us per call, first call (\d+) us",
    "ecdsa p-521 first call us": r"^ecdsa p-521 verify: \d+ us per call, first call (\d+) us",
}


def parse_cpu_stat(text):
    values = dict(line.split() for line in text.splitlines() if line.strip())
    return {key: int(values[key]) / 1e6 for key in ("usage_usec", "user_usec", "system_usec")}


def aggregate(samples):
    ok = [s for s in samples if s["ok"]]
    if not ok:
        return {"ok": False, "failure": samples[-1].get("failure", "failed") if samples else "no samples"}
    return {"ok": True, "wall": min(s["wall"] for s in ok), "cpu": min(s["cpu"] for s in ok),
            "maxrss": max(s["maxrss"] for s in ok), "peak": max(s["peak"] for s in ok), "runs": len(ok)}


def setup_cgroups():
    harness = CGROUP / "harness"
    harness.mkdir(exist_ok=True)
    for pid in (CGROUP / "cgroup.procs").read_text().split():
        try:
            (harness / "cgroup.procs").write_text(pid)
        except OSError:
            pass
    (CGROUP / "cgroup.subtree_control").write_text("+cpu +memory +pids")


class Group:
    counter = 0

    def __init__(self, memory_max=GROUP_MEMORY_MAX):
        Group.counter += 1
        self.path = CGROUP / ("run%d" % Group.counter)
        self.path.mkdir()
        (self.path / "memory.max").write_text(memory_max)
        self.procs_fd = os.open(str(self.path / "cgroup.procs"), os.O_WRONLY)

    def enter(self):
        os.write(self.procs_fd, b"0")

    def cpu(self):
        return parse_cpu_stat((self.path / "cpu.stat").read_text())["usage_usec"]

    def peak(self):
        return int((self.path / "memory.peak").read_text()) / 1048576

    def current(self):
        return int((self.path / "memory.current").read_text()) / 1048576

    def oom_killed(self):
        for line in (self.path / "memory.events").read_text().splitlines():
            if line.startswith("oom_kill ") and int(line.split()[1]) > 0:
                return True
        return False

    def kill(self):
        (self.path / "cgroup.kill").write_text("1")

    def close(self):
        os.close(self.procs_fd)
        self.kill()
        for _ in range(200):
            if "populated 0" in (self.path / "cgroup.events").read_text():
                break
            time.sleep(0.05)
        try:
            self.path.rmdir()
        except OSError:
            pass


class HostGroup:
    def __init__(self, memory_max=None):
        pass

    def enter(self):
        pass

    def cpu(self):
        return None

    def peak(self):
        return None

    def oom_killed(self):
        return False

    def kill(self):
        pass

    def close(self):
        pass


if HOST:
    Group = HostGroup


def process_rss_mb(pid):
    if HOST:
        shown = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout
        return int(shown.split()[0]) / 1024
    return read_pid_status(pid, "VmRSS")


def read_pid_status(pid, field):
    for line in Path("/proc/%d/status" % pid).read_text().splitlines():
        if line.startswith(field + ":"):
            return int(line.split()[1]) / 1024
    return float("nan")


def measure(argv, stdin_path=None, stdin_data=b"", cwd=None, timeout=RUN_TIMEOUT, env=None):
    SCRATCH.mkdir(exist_ok=True)
    stdout_path, stderr_path = SCRATCH / "stdout", SCRATCH / "stderr"
    if stdin_path is None:
        stdin_path = SCRATCH / "stdin"
        stdin_path.write_bytes(stdin_data)
    group = Group()
    timer = threading.Timer(timeout, group.kill)
    timer.start()
    try:
        with open(stdin_path, "rb") as fin, open(stdout_path, "wb") as fout, open(stderr_path, "wb") as ferr:
            started = time.perf_counter()
            try:
                process = subprocess.Popen([str(a) for a in argv], stdin=fin, stdout=fout, stderr=ferr, cwd=cwd,
                                           env=env, preexec_fn=group.enter)
            except OSError as error:
                return {"ok": False, "failure": "cannot start: %s" % error}
            _, status, usage = os.wait4(process.pid, 0)
            wall = time.perf_counter() - started
            process.returncode = 0
        exit_code = os.waitstatus_to_exitcode(status)
        maxrss = usage.ru_maxrss / (1048576 if HOST else 1024)
        cpu = usage.ru_utime + usage.ru_stime if HOST else group.cpu()
        result = {"wall": wall, "cpu": cpu, "maxrss": maxrss, "peak": maxrss if HOST else group.peak(),
                  "exit": exit_code, "ok": exit_code == 0,
                  "stdout": stdout_path.read_text(errors="replace"), "stderr": stderr_path.read_text(errors="replace")}
        if exit_code != 0:
            result["failure"] = "fails (memory.max)" if group.oom_killed() else "exit %d" % exit_code
        return result
    finally:
        timer.cancel()
        group.close()


def find_source(folder, name, lang):
    for extension in EXTENSIONS[lang]:
        path = folder / ("%s.%s" % (name, extension))
        if path.exists():
            return path
    return None


def source_of(name, lang):
    return find_source(BENCH / ("micro" if name in MICRO else name), name, lang)


def build_command(lang, source, target):
    if lang == "zt":
        return [ZONTAN, "build", source, "-o", target]
    if lang == "rs":
        return ["rustc", "-C", "opt-level=3", "--target", MUSL_TARGET, "-o", target, source]
    if lang == "gnu":
        return ["rustc", "-C", "opt-level=3", "-o", target, source]
    if lang == "rn":
        return ["rustc", "-C", "opt-level=3", "-C", "target-cpu=apple-m4", "-o", target, source]
    if lang in C_FLAGS:
        if str(source).endswith(".cpp"):
            return ["clang++", "-std=c++20"] + C_FLAGS[lang] + ["-o", target, source, "-pthread"]
        return ["clang"] + C_FLAGS[lang] + ["-o", target, source, "-lm", "-pthread"]
    return ["go", "build", "-o", target, source]


def build(name, lang, target=None, env=None):
    target = target or OUT / lang / name
    target.parent.mkdir(parents=True, exist_ok=True)
    source = source_of(name, lang)
    if source is None:
        return {"ok": False, "failure": "no source"}
    result = measure(build_command(lang, source, target), env=env)
    if not result["ok"]:
        return {"ok": False, "failure": "build failed: %s" % result["stderr"][-400:]}
    stripped = Path(str(target) + ".stripped")
    subprocess.run(["strip", "-o", str(stripped), str(target)], capture_output=True)
    return {"ok": True, "wall": result["wall"], "peak": result["peak"], "size": target.stat().st_size / 1024,
            "stripped": stripped.stat().st_size / 1024 if stripped.exists() else float("nan")}


def reference_output(outputs):
    for lang in ("rs", "gnu", "go", "zt"):
        if lang in outputs:
            return outputs[lang]
    return None


def program_samples(argv, size, runs, env=None):
    measure(argv, stdin_data=b"1\n", env=env)
    return [measure(argv, stdin_data=b"%d\n" % size, env=env) for _ in range(runs)]


def pinned_argv(name, binary):
    if name not in PINNED_CPUS:
        return [binary]
    return ["taskset", "-c", PINNED_CPUS[name], binary]


def layout_binaries(name, lang, pads):
    binaries = [OUT / lang / name]
    if lang != "zt":
        return binaries, None
    for k in range(1, pads):
        pad = k * LAYOUT_PERIOD // pads
        target = OUT / lang / ("%s.pad%d" % (name, pad))
        built = build(name, lang, target, dict(os.environ, ZONTAN_X64_PAD=str(pad)))
        if not built["ok"]:
            return None, "pad %d: %s" % (pad, built["failure"])
        binaries.append(target)
    return binaries, None


def last_stdout(samples):
    passed = [sample for sample in samples if sample["ok"]]
    return passed[-1]["stdout"] if passed else None


def layout_mean(name, binaries, size, runs, env):
    import run
    per_layout, stdouts = [], []
    for binary in binaries:
        samples = program_samples(pinned_argv(name, binary), size, runs, env)
        per_layout.append(aggregate(samples))
        stdouts.append(last_stdout(samples))
    if len(per_layout) == 1:
        return per_layout[0], stdouts[0]
    failed = [summary for summary in per_layout if not summary["ok"]]
    if failed:
        return failed[0], None
    if not all(run.same_output(stdouts[0], stdout) for stdout in stdouts[1:]):
        return {"ok": False, "failure": "output differs between code layouts"}, None
    mean = lambda key: sum(summary[key] for summary in per_layout) / len(per_layout)
    return {"ok": True, "wall": mean("wall"), "cpu": mean("cpu"),
            "maxrss": max(summary["maxrss"] for summary in per_layout),
            "peak": max(summary["peak"] for summary in per_layout),
            "runs": sum(summary["runs"] for summary in per_layout),
            "layout_walls": [summary["wall"] for summary in per_layout]}, stdouts[0]


def measure_program(name, size, runs, langs, pads):
    sys.path.insert(0, str(BENCH))
    import run
    entry, outputs = {}, {}

    def record(column, measured):
        summary, stdout = measured
        entry.setdefault(column, {}).update(summary)
        if stdout is not None:
            outputs[column] = stdout

    for lang in langs:
        built = build(name, lang)
        entry[lang] = {"build": built}
        if not built["ok"]:
            continue
        binaries, failure = layout_binaries(name, lang, pads)
        if failure:
            entry[lang].update(ok=False, failure=failure)
            continue
        record(lang, layout_mean(name, binaries, size, runs, PROGRAM_ENV.get(lang)))
        if lang in PROGRAM_ENV:
            record(ALL_CORES, layout_mean(name, binaries, size, runs, None))
    reference = reference_output(outputs)
    for lang, output in outputs.items():
        entry[lang]["same_output"] = run.same_output(reference, output)
    return entry


def measure_startup(langs):
    entry = {}
    for lang in langs:
        if not build("hello", lang)["ok"]:
            continue
        loop = "i=0; while [ $i -lt %d ]; do %s; i=$((i+1)); done > /dev/null" % (STARTUP_LOOPS, OUT / lang / "hello")
        result = measure(["sh", "-c", loop])
        entry[lang] = {"wall_ms": result["wall"] * 1000 / STARTUP_LOOPS, "cpu_ms": result["cpu"] * 1000 / STARTUP_LOOPS}
    return entry


def measure_selfbuild():
    result = measure(["/w/zontan", "build", "/w/src/compiler/zontan.zt", "-o", "/tmp/zontan2"])
    if not result["ok"]:
        return {"ok": False, "failure": result["stderr"][-400:]}
    return {"ok": True, "wall": result["wall"], "peak": result["peak"], "size": Path("/tmp/zontan2").stat().st_size / 1024}


def wait_for_port(port, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return True
        except OSError:
            time.sleep(0.1)
    return False


def start_process(argv, group, stdin_data=b"", keep_stdin=True):
    process = subprocess.Popen([str(a) for a in argv], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, preexec_fn=group.enter)
    process.stdin.write(stdin_data)
    process.stdin.flush()
    if not keep_stdin:
        process.stdin.close()
    return process


def build_scenario(name, lang, source=None):
    target = OUT / lang / name
    target.parent.mkdir(parents=True, exist_ok=True)
    source = source or find_source(BENCH / name, name, lang)
    result = measure(build_command(lang, source, target))
    return result["ok"], result.get("stderr", "")[-300:]


def scenario_langs(langs, name=None):
    return [lang for lang in langs if lang in SCENARIO_LANGS
            and (name is None or find_source(BENCH / name, name, lang) is not None)]


def run_fanout(runs, langs):
    ok, failure = build_scenario("backend", "go", BENCH / "fanout" / "backend.go")
    backend_group = Group()
    backend = start_process([OUT / "go" / "backend", BACKEND_PORT, 50], backend_group)
    results = {}
    try:
        if not wait_for_port(BACKEND_PORT):
            return {"failure": "backend did not start"}
        for lang in scenario_langs(langs, "fanout"):
            ok, failure = build_scenario("fanout", lang)
            if not ok:
                results[lang] = {"ok": False, "failure": failure}
                continue
            samples = [measure([OUT / lang / "fanout"], stdin_data=b"1000\n%d\n" % BACKEND_PORT) for _ in range(runs)]
            results[lang] = dict(aggregate(samples), output=samples[-1].get("stdout", "").strip())
    finally:
        backend.kill()
        backend_group.close()
    return results


def read_response(connection):
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = connection.recv(65536)
        if not chunk:
            return None
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    match = re.search(rb"(?i)content-length:\s*(\d+)", head)
    wanted = int(match.group(1)) if match else 0
    while len(body) < wanted:
        chunk = connection.recv(65536)
        if not chunk:
            return None
        body += chunk
    return head


def open_idle_connections(count):
    connections = []
    for i in range(count):
        connection = socket.create_connection(("127.0.0.1", SERVER_PORT), timeout=10)
        connection.sendall(b"GET /idle/%d HTTP/1.1\r\nHost: x\r\n\r\n" % i)
        read_response(connection)
        connections.append(connection)
    return connections


def parse_wrk(text):
    def number(pattern):
        match = re.search(pattern, text)
        return match.group(1) if match else None

    def milliseconds(value):
        if value is None:
            return None
        match = re.fullmatch(r"([\d.]+)(us|ms|s)", value)
        return float(match.group(1)) * {"us": 0.001, "ms": 1, "s": 1000}[match.group(2)]

    errors = re.search(r"Socket errors: connect (\d+), read (\d+), write (\d+), timeout (\d+)", text)
    return {"requests": int(number(r"(\d+) requests in") or 0),
            "rps": float(number(r"Requests/sec:\s+([\d.]+)") or 0),
            "p50_ms": milliseconds(number(r"50%\s+([\d.]+(?:us|ms|s))")),
            "p99_ms": milliseconds(number(r"99%\s+([\d.]+(?:us|ms|s))")),
            "socket_errors": sum(int(v) for v in errors.groups()) if errors else 0}


def measure_server(lang, name="server", script=None, connections=1000, duration=10):
    group = Group()
    process = start_process(["taskset", "-c", "0,1", OUT / lang / name], group, b"%d\n%d\n" % (SERVER_PORT, connections))
    try:
        if not wait_for_port(SERVER_PORT):
            return {"ok": False, "failure": "server did not start"}
        time.sleep(1)
        idle = group.current()
        held = open_idle_connections(connections)
        time.sleep(1)
        with_connections = group.current()
        for connection in held:
            connection.close()
        time.sleep(1)
        cpu_before = group.cpu()
        wrk_script = ["-s", str(script)] if script else []
        wrk = subprocess.run(["taskset", "-c", "2,3", "wrk", "-t", "2", "-c", str(connections), "-d", "%ds" % duration,
                              "--latency"] + wrk_script + ["http://127.0.0.1:%d/items/42" % SERVER_PORT],
                             capture_output=True, text=True)
        cpu_used = group.cpu() - cpu_before
        stats = parse_wrk(wrk.stdout)
        stats.update({"ok": True, "idle_mb": idle, "connections_mb": with_connections, "peak": group.peak(),
                      "cpu_us_per_request": cpu_used * 1e6 / stats["requests"] if stats["requests"] else float("nan")})
        return stats
    finally:
        process.kill()
        group.close()


def run_server(runs, langs):
    results = {}
    for lang in scenario_langs(langs, "server"):
        ok, failure = build_scenario("server", lang)
        results[lang] = measure_server(lang) if ok else {"ok": False, "failure": failure}
    return results


def run_kv_server(runs, langs):
    results = {}
    script = BENCH / "kv_server" / "mixed.lua"
    for lang in scenario_langs(langs, "kv_server"):
        ok, failure = build_scenario("kv_server", lang)
        results[lang] = measure_server(lang, "kv_server", script) if ok else {"ok": False, "failure": failure}
    if "zt" in langs:
        ok, failure = build_scenario("server", "zt")
        results["zt_plain"] = measure_server("zt", "server", script) if ok else {"ok": False, "failure": failure}
    return results


HUB_CLIENTS = 1000
HUB_SECONDS = 10


def parse_hub_load(text):
    match = re.search(r"sent=(\d+) expected=(\d+) delivered=(\d+) p50_ms=([\d.-]+) p99_ms=([\d.-]+)", text)
    if not match:
        return None
    sent, expected, delivered, p50, p99 = match.groups()
    return {"sent": int(sent), "expected": int(expected), "delivered": int(delivered),
            "p50_ms": float(p50), "p99_ms": float(p99)}


def measure_hub(lang):
    group = Group()
    process = start_process(["taskset", "-c", "0,1", OUT / lang / "hub"], group,
                            b"%d\n%d\n" % (SERVER_PORT, HUB_CLIENTS * 2))
    try:
        if not wait_for_port(SERVER_PORT):
            return {"ok": False, "failure": "server did not start"}
        cpu_before = group.cpu()
        load = subprocess.run(["taskset", "-c", "2,3", OUT / "go" / "hub_load", str(SERVER_PORT), str(HUB_CLIENTS),
                               str(HUB_SECONDS)], capture_output=True, text=True)
        cpu_used = group.cpu() - cpu_before
        stats = parse_hub_load(load.stdout)
        if stats is None:
            return {"ok": False, "failure": "load generator: " + (load.stdout + load.stderr)[-300:]}
        stats.update({"ok": True, "peak": group.peak(),
                      "cpu_us_per_delivery": cpu_used * 1e6 / stats["delivered"] if stats["delivered"] else float("nan")})
        return stats
    finally:
        process.kill()
        group.close()


def run_hub(runs, langs):
    ok, failure = build_scenario("hub_load", "go", BENCH / "hub" / "load.go")
    if not ok:
        return {"go": {"ok": False, "failure": failure}}
    results = {}
    for lang in scenario_langs(langs, "hub"):
        ok, failure = build_scenario("hub", lang)
        results[lang] = measure_hub(lang) if ok else {"ok": False, "failure": failure}
    return results


def run_parallel(runs, langs):
    results = {}
    for lang in scenario_langs(langs, "parallel"):
        ok, failure = build_scenario("parallel", lang)
        if not ok:
            results[lang] = {"ok": False, "failure": failure}
            continue
        entry = {}
        for mode in ("sum", "list"):
            for workers in (1, 4):
                samples = [measure([OUT / lang / "parallel"], stdin_data=b"%d\n%d\n%s\n" % (PARALLEL_N, workers, mode.encode()))
                           for _ in range(runs)]
                entry["%s_%d" % (mode, workers)] = dict(aggregate(samples), output=samples[-1].get("stdout", "").strip())
        if lang == "zt":
            for mode in ("natural", "natural_sum"):
                for cpus in (1, 4):
                    samples = [measure(["env", "ZONTAN_CPUS=%d" % cpus, OUT / lang / "parallel"],
                                       stdin_data=b"%d\n1\n%s\n" % (PARALLEL_N, mode.encode())) for _ in range(runs)]
                    entry["%s_%d" % (mode, cpus)] = dict(aggregate(samples), output=samples[-1].get("stdout", "").strip())
        results[lang] = entry
    return results


def generate_text(path, size):
    if path.exists() and path.stat().st_size >= size:
        return
    with open(path, "wb") as out:
        subprocess.run([OUT / "go" / "generate", str(size)], stdout=out, check=True)


def run_wordcount(runs, langs):
    ok, failure = build_scenario("generate", "go", BENCH / "wordcount" / "generate.go")
    if not ok:
        return {"failure": failure}
    results = {lang: {} for lang in scenario_langs(langs, "wordcount")}
    for lang in results:
        ok, failure = build_scenario("wordcount", lang)
        if not ok:
            results[lang] = {"ok": False, "failure": failure}
    if "zt" in results:
        for lang, program in FILE_PROGRAMS.items():
            ok, failure = build_scenario(program, "zt", BENCH / "wordcount" / ("%s.zt" % program))
            results[lang] = {} if ok else {"ok": False, "failure": failure}
    for label, size, label_runs in WORDCOUNT_SIZES:
        path = SCRATCH / ("text_%s.txt" % label)
        SCRATCH.mkdir(exist_ok=True)
        generate_text(path, size)
        for lang, entry in results.items():
            if entry.get("ok") is False:
                continue
            reads_file = lang in FILE_PROGRAMS
            command = [OUT / "zt" / FILE_PROGRAMS[lang], path] if reads_file else [OUT / lang / "wordcount"]
            stdin_path = Path("/dev/null") if reads_file else path
            samples = [measure(command, stdin_path=stdin_path) for _ in range(min(runs, label_runs))]
            entry[label] = dict(aggregate(samples), output=samples[-1].get("stdout", "").strip())
        path.unlink()
    return results


def run_copy(runs, langs):
    ok, failure = build_scenario("generate", "go", BENCH / "wordcount" / "generate.go")
    if not ok:
        return {"failure": failure}
    results = {}
    for lang in scenario_langs(langs, "copy"):
        ok, failure = build_scenario("copy", lang)
        results[lang] = {} if ok else {"ok": False, "failure": failure}
    for label, size, label_runs in WORDCOUNT_SIZES:
        source = SCRATCH / ("text_%s.txt" % label)
        target = SCRATCH / "copy.txt"
        SCRATCH.mkdir(exist_ok=True)
        generate_text(source, size)
        for lang, entry in results.items():
            if entry.get("ok") is False:
                continue
            samples = [measure([OUT / lang / "copy", source, target]) for _ in range(min(runs, label_runs))]
            same = target.exists() and target.stat().st_size == source.stat().st_size
            entry[label] = dict(aggregate(samples), output=samples[-1].get("stdout", "").strip(), same_size=same)
            if target.exists():
                target.unlink()
        source.unlink()
    return results


def measure_burst(lang, numbers):
    group = Group()
    command = [OUT / lang / "burst"]
    process = subprocess.Popen([str(c) for c in command], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, preexec_fn=group.enter)
    try:
        process.stdin.write(b"".join(b"%d\n" % number for number in numbers))
        process.stdin.flush()
        if process.stderr.readline().strip() != b"ready":
            return {"ok": False, "failure": "no ready line"}
        peak = read_pid_status(process.pid, "VmHWM")
        after = read_pid_status(process.pid, "VmRSS")
        time.sleep(1)
        later = read_pid_status(process.pid, "VmRSS")
        process.stdin.write(b"\n")
        process.stdin.flush()
        output = process.stdout.read().decode().strip()
        process.wait()
        return {"ok": process.returncode == 0, "peak": peak, "rss_after": after, "rss_after_1s": later, "output": output}
    finally:
        process.kill()
        group.close()


def run_burst(runs, langs):
    results = {}
    for lang in scenario_langs(langs, "burst"):
        ok, failure = build_scenario("burst", lang)
        results[lang] = measure_burst(lang, (BURST_N, BURST_ROUNDS, 0, 0)) if ok else {"ok": False, "failure": failure}
    return results


def run_burst_mid(runs, langs):
    results = {}
    for lang in scenario_langs(langs, "burst"):
        ok, failure = build_scenario("burst", lang)
        for label, count, piece in BURST_MID_SHAPES:
            for keep_one_in in (0, BURST_MID_KEEP_ONE_IN):
                shape = label if keep_one_in == 0 else "%s_keep%d" % (label, keep_one_in)
                numbers = (count, BURST_ROUNDS, piece, keep_one_in)
                results.setdefault(shape, {})[lang] = measure_burst(lang, numbers) if ok else {"ok": False, "failure": failure}
    return results


def run_spawn_heap(runs, langs):
    results = {}
    for lang in scenario_langs(langs, "spawn_heap"):
        ok, failure = build_scenario("spawn_heap", lang)
        if not ok:
            results[lang] = {"ok": False, "failure": failure}
            continue
        entry = {}
        for megabytes, count in SPAWN_HEAP_CASES:
            samples = [measure([OUT / lang / "spawn_heap"], stdin_data=b"%d\n%d\n" % (megabytes, count)) for _ in range(runs)]
            entry["%d_%d" % (megabytes, count)] = dict(aggregate(samples), output=samples[-1].get("stdout", "").strip())
        results[lang] = entry
    return results


def run_run_loop(runs, langs):
    results = {}
    for lang in scenario_langs(langs, "run_loop"):
        ok, failure = build_scenario("run_loop", lang)
        if not ok:
            results[lang] = {"ok": False, "failure": failure}
            continue
        entry = {}
        for megabytes, count in RUN_LOOP_CASES:
            samples = [measure([OUT / lang / "run_loop"], stdin_data=b"%d\n%d\n" % (megabytes, count)) for _ in range(runs)]
            entry["%d_%d" % (megabytes, count)] = dict(aggregate(samples), output=samples[-1].get("stdout", "").strip())
        results[lang] = entry
    return results


def run_run_capture(runs, langs):
    ok, failure = build_scenario("generate", "go", BENCH / "wordcount" / "generate.go")
    if not ok:
        return {"failure": failure}
    SCRATCH.mkdir(exist_ok=True)
    source = SCRATCH / "capture.txt"
    generate_text(source, RUN_CAPTURE_SIZE)
    results = {}
    for lang in scenario_langs(langs, "run_capture"):
        ok, failure = build_scenario("run_capture", lang)
        if not ok:
            results[lang] = {"ok": False, "failure": failure}
            continue
        samples = [measure([OUT / lang / "run_capture", source]) for _ in range(runs)]
        results[lang] = dict(aggregate(samples), output=samples[-1].get("stdout", "").strip())
    source.unlink()
    return results


def operation_millis(stdout):
    found = {}
    for line in stdout.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] in ENCODE_OPERATIONS and parts[2] == "ms":
            found[parts[0]] = int(parts[1])
    return found


def run_encode(runs, langs):
    SCRATCH.mkdir(exist_ok=True)
    source = SCRATCH / "random.bin"
    with open(source, "wb") as out:
        for _ in range(ENCODE_SIZE // (1 << 20)):
            out.write(os.urandom(1 << 20))
    results = {}
    for lang in [lang for lang in scenario_langs(langs) if lang in ENCODE_LANGS]:
        ok, failure = build_scenario("encode", lang)
        if not ok:
            results[lang] = {"ok": False, "failure": failure}
            continue
        samples = [measure([OUT / lang / "encode", source]) for _ in range(runs)]
        timings = [operation_millis(s.get("stdout", "")) for s in samples if s["ok"]]
        best = {op: min(t[op] for t in timings) / 1000 for op in ENCODE_OPERATIONS if timings and all(op in t for t in timings)}
        output = samples[-1].get("stdout", "").strip().splitlines()
        results[lang] = dict(aggregate(samples), operations=best, output=output[-1] if output else "")
    source.unlink()
    return results


def stdout_number(stdout, pattern):
    found = re.search(pattern, stdout, re.M)
    return int(found.group(1)) if found else None


def run_hash(runs, langs):
    SCRATCH.mkdir(exist_ok=True)
    source = SCRATCH / "random.bin"
    with open(source, "wb") as out:
        for _ in range(ENCODE_SIZE // (1 << 20)):
            out.write(os.urandom(1 << 20))
    results = {}
    for lang in [lang for lang in scenario_langs(langs) if lang in ENCODE_LANGS]:
        ok_hash, failure = build_scenario("hash", lang)
        ok_hmac, failure_hmac = build_scenario("hmac", lang)
        if not (ok_hash and ok_hmac):
            results[lang] = {"ok": False, "failure": failure or failure_hmac}
            continue
        operations = {}
        peaks = []

        def best(name, samples, pattern, scale):
            values = [stdout_number(s.get("stdout", ""), pattern) for s in samples if s["ok"]]
            if values and all(v is not None for v in values):
                operations[name] = min(values) / scale

        for algorithm in HASH_ALGORITHMS:
            samples = [measure([OUT / lang / "hash", algorithm, source]) for _ in range(runs)]
            best(algorithm, samples, r"^%s (\d+) ms$" % algorithm, 1000)
            if algorithm == "sha256":
                best("sha256 of 64 bytes ns", samples, r"of 64 bytes (\d+) ns", 1)
            peaks += [s["peak"] for s in samples if s["ok"]]
        samples = [measure([OUT / lang / "hash", "sha256", source, "--stream"]) for _ in range(runs)]
        best("sha256 streamed", samples, r"with reading (\d+) ms", 1000)
        stream_peaks = [s["peak"] for s in samples if s["ok"]]
        samples = [measure([OUT / lang / "hmac", source]) for _ in range(runs)]
        best("hmac_sha256", samples, r"bytes (\d+) ms", 1000)
        best("hmac_sha256 of 64 bytes ns", samples, r"of 64 bytes (\d+) ns", 1)
        results[lang] = {"ok": True, "operations": operations, "peak": max(peaks) if peaks else None,
                         "stream_peak": max(stream_peaks) if stream_peaks else None}
    source.unlink()
    return results


def run_stat_rename(runs, langs):
    results = {}
    for lang in [lang for lang in scenario_langs(langs, "stat_rename") if lang in ENCODE_LANGS]:
        ok, failure = build_scenario("stat_rename", lang)
        if not ok:
            results[lang] = {"ok": False, "failure": failure}
            continue
        directory = SCRATCH / "stat_rename"
        shutil.rmtree(directory, ignore_errors=True)
        directory.mkdir(parents=True)
        samples = [measure([OUT / lang / "stat_rename", directory, STAT_RENAME_CALLS], env=PROGRAM_ENV.get(lang))
                   for _ in range(runs)]
        results[lang] = per_call_result(samples, STAT_RENAME_OPERATIONS)
        shutil.rmtree(directory, ignore_errors=True)
    return results


def per_call_result(samples, operations):
    found = {op: [stdout_number(s.get("stdout", ""), r"^%s (\d+) ns per call" % op) for s in samples if s["ok"]]
             for op in operations}
    if not all(values and None not in values for values in found.values()):
        return {"ok": False, "failure": samples[-1].get("stderr", "no numbers")[-300:]}
    return {"ok": True, "operations": {op: min(values) for op, values in found.items()},
            "cpu": min(s["cpu"] for s in samples if s["ok"]), "output": samples[-1].get("stdout", "").strip()}


def run_time_format(runs, langs):
    results = {}
    for lang in [lang for lang in scenario_langs(langs, "time_format") if lang in ENCODE_LANGS]:
        ok, failure = build_scenario("time_format", lang)
        if not ok:
            results[lang] = {"ok": False, "failure": failure}
            continue
        samples = [measure([OUT / lang / "time_format", TIME_FORMAT_CALLS], env=PROGRAM_ENV.get(lang)) for _ in range(runs)]
        results[lang] = per_call_result(samples, TIME_FORMAT_OPERATIONS)
    return results


def run_path(runs, langs):
    results = {}
    for lang in [lang for lang in scenario_langs(langs, "path") if lang in ENCODE_LANGS]:
        ok, failure = build_scenario("path", lang)
        if not ok:
            results[lang] = {"ok": False, "failure": failure}
            continue
        samples = [measure([OUT / lang / "path", PATH_CALLS], env=PROGRAM_ENV.get(lang)) for _ in range(runs)]
        results[lang] = per_call_result(samples, PATH_OPERATIONS)
    return results


def run_url(runs, langs):
    results = {}
    for lang in [lang for lang in scenario_langs(langs, "url") if lang in ENCODE_LANGS]:
        ok, failure = build_scenario("url", lang)
        if not ok:
            results[lang] = {"ok": False, "failure": failure}
            continue
        samples = [measure([OUT / lang / "url", URL_CALLS], env=PROGRAM_ENV.get(lang)) for _ in range(runs)]
        results[lang] = per_call_result(samples, URL_OPERATIONS)
    return results


def run_download(runs, langs):
    results = {}
    ready = built_scenario_langs("download", sorted(set(langs) | {"go"}), results)
    if "go" not in ready:
        return dict(results, server={"ok": False, "failure": "the Go server did not build"})
    group = Group()
    server = start_process([OUT / "go" / "download", "serve", DOWNLOAD_PORT, DOWNLOAD_SIZE], group)
    try:
        if not wait_for_port(DOWNLOAD_PORT):
            return {"server": {"ok": False, "failure": "the Go server did not listen"}}
        for lang in [lang for lang in ready if lang in langs]:
            entry = {}
            for mode, count in DOWNLOAD_CASES:
                url = "http://127.0.0.1:%d/%s" % (DOWNLOAD_PORT, mode)
                samples = [measure([OUT / lang / "download", "get", url, count], env=PROGRAM_ENV.get(lang))
                           for _ in range(runs)]
                entry["%s x%d" % (mode, count)] = dict(aggregate(samples), output=samples[-1].get("stdout", "").strip())
            results[lang] = entry
        return results
    finally:
        server.kill()
        server.wait()
        group.close()


def tls_numbers(stdout):
    found = {}
    for name, pattern in TLS_PATTERNS.items():
        match = re.search(pattern, stdout, re.M)
        if match:
            found[name] = float(match.group(1))
    return found


def tls_commands(langs):
    commands = {}
    if "zt" in langs:
        argvs = []
        for module in ("std.tls_cipher", "std.tls_x25519", "std.tls_rsa", "std.tls_ec"):
            target = OUT / "zt" / module
            target.parent.mkdir(parents=True, exist_ok=True)
            built = measure(["/w/zontan", "build", module, "--test", "-o", target])
            if not built["ok"]:
                argvs = built.get("stderr", "")[-300:]
                break
            argvs.append([target, module])
        commands["zt"] = argvs
    if "go" in langs:
        built = measure(["sh", BENCH / "tls" / "build.sh", OUT / "go"])
        for lang, binary in (("go", "tls"), ("go purego", "tls_purego")):
            commands[lang] = [[OUT / "go" / binary]] if built["ok"] else built.get("stderr", "")[-300:]
    return commands


def run_tls(runs, langs):
    os.environ["ZONTAN_TLS_BENCH"] = "256"
    results = {}
    for lang, argvs in tls_commands(scenario_langs(langs)).items():
        if isinstance(argvs, str):
            results[lang] = {"ok": False, "failure": "build failed: %s" % argvs}
            continue
        samples = [[measure(argv) for argv in argvs] for _ in range(runs)]
        passed = [sample for sample in samples if all(m["ok"] for m in sample)]
        found = [{name: value for m in sample for name, value in tls_numbers(m["stdout"] + m["stderr"]).items()}
                 for sample in passed]
        if not found:
            failing = next(m for m in samples[-1] if not m["ok"])
            results[lang] = {"ok": False, "failure": failing.get("failure", "no output")}
            continue
        best = {name: min(f[name] for f in found) for name in found[0]}
        results[lang] = {"ok": True, "operations": best, "peak": max(m["peak"] for sample in passed for m in sample)}
    return results


class TlsFixture:
    def __enter__(self):
        ok, failure = build_scenario("tls_fixture", "go", TLS_FIXTURE)
        if not ok:
            raise RuntimeError("fixture build failed: %s" % failure)
        SCRATCH.mkdir(parents=True, exist_ok=True)
        ca = SCRATCH / "fixture-ca.pem"
        self.group = Group()
        self.process = subprocess.Popen([str(OUT / "go" / "tls_fixture"), str(ca)], stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, preexec_fn=self.group.enter)
        self.port = int(self.process.stdout.readline().split()[0])
        os.environ["SSL_CERT_FILE"] = str(ca)
        return self

    def url(self, site):
        return "https://%s.localhost:%d" % (site, self.port)

    def __exit__(self, *failure):
        self.process.kill()
        self.process.wait()
        self.group.close()


def built_scenario_langs(name, langs, results):
    ready = []
    for lang in scenario_langs(langs, name):
        ok, failure = build_scenario(name, lang)
        if ok:
            ready.append(lang)
        else:
            results[lang] = {"ok": False, "failure": failure}
    return ready


TLS_HANDSHAKES = 2000
TLS_HANDSHAKE_SITES = ["ecdsa-chain", "rsa-chain", "tls12", "tls12-rsa", "p256"]
HTTPS_GETS = 1000
HTTPS_SMALL_BODY = 1024
HTTPS_TRANSFERS = [("good", "download", 1 << 30), ("good", "download", 1 << 27), ("good", "upload", 1 << 30),
                   ("tls12", "download", 1 << 30), ("tls12", "upload", 1 << 30)]
TLS_CONNS = [0, 100]


def run_tls_handshake(runs, langs):
    results = {}
    with TlsFixture() as fixture:
        for lang in built_scenario_langs("tls_handshake", langs, results):
            entry = {}
            for site in TLS_HANDSHAKE_SITES:
                samples = [measure([OUT / lang / "tls_handshake", "%s.localhost" % site, fixture.port, TLS_HANDSHAKES])
                           for _ in range(runs)]
                entry[site] = dict(aggregate(samples), output=samples[-1].get("stdout", "").strip(), count=TLS_HANDSHAKES)
            results[lang] = entry
    return results


def run_https(runs, langs):
    results = {}
    with TlsFixture() as fixture:
        for lang in built_scenario_langs("https", langs, results):
            binary = OUT / lang / "https"
            samples = [measure([binary, "get", "%s/bytes/%d" % (fixture.url("good"), HTTPS_SMALL_BODY), HTTPS_GETS])
                       for _ in range(runs)]
            entry = {"get": dict(aggregate(samples), output=samples[-1].get("stdout", "").strip(), count=HTTPS_GETS)}
            for site, mode, size in HTTPS_TRANSFERS:
                samples = [measure([binary, mode, fixture.url(site), size]) for _ in range(runs)]
                case = "%s_%d" % (mode, size) if site == "good" else "%s %s_%d" % (site, mode, size)
                entry[case] = dict(aggregate(samples), output=samples[-1].get("stdout", "").strip())
            results[lang] = entry
    return results


def held_connections_rss(lang, fixture, count):
    group = Group()
    process = subprocess.Popen([str(OUT / lang / "tls_conns"), "good.localhost", str(fixture.port), str(count)],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               preexec_fn=group.enter)
    try:
        if process.stderr.readline().strip() != b"ready":
            return None
        rss = process_rss_mb(process.pid)
        process.communicate(b"\n", timeout=60)
        return rss if process.returncode == 0 else None
    finally:
        process.kill()
        group.close()


def run_tls_conns(runs, langs):
    results = {}
    with TlsFixture() as fixture:
        for lang in built_scenario_langs("tls_conns", langs, results):
            entry = {"ok": True}
            for count in TLS_CONNS:
                found = [held_connections_rss(lang, fixture, count) for _ in range(runs)]
                if None in found:
                    entry = {"ok": False, "failure": "no ready line or a failed run with %d connections" % count}
                    break
                entry["rss_%d" % count] = min(found)
            results[lang] = entry
    return results


SCENARIO_RUNNERS = {"fanout": run_fanout, "server": run_server, "kv_server": run_kv_server, "hub": run_hub, "parallel": run_parallel,
                    "wordcount": run_wordcount, "copy": run_copy, "burst": run_burst, "burst_mid": run_burst_mid, "spawn_heap": run_spawn_heap,
                    "run_loop": run_run_loop, "run_capture": run_run_capture, "encode": run_encode, "hash": run_hash,
                    "tls": run_tls, "tls_handshake": run_tls_handshake, "https": run_https, "tls_conns": run_tls_conns,
                    "stat_rename": run_stat_rename, "time_format": run_time_format, "path": run_path, "url": run_url, "download": run_download}


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("programs", nargs="*")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--size", action="append", default=[], help="program=N")
    parser.add_argument("--scenarios", default=",".join(SCENARIOS))
    parser.add_argument("--langs", default=",".join(LANGS))
    parser.add_argument("--skip-selfbuild", action="store_true")
    parser.add_argument("--pads", type=int, default=8 if X64_HOST else 1, choices=range(1, LAYOUT_PERIOD + 1),
                        metavar="K")
    return parser.parse_args()


def main():
    args = parse_args()
    sys.path.insert(0, str(BENCH))
    import run
    sizes = dict(run.SIZES, **SIZE_OVERRIDES, **EXTRA_SIZES)
    for item in args.size:
        name, value = item.split("=")
        sizes[name] = int(value)
    programs = list(sizes) if not args.programs else [] if args.programs == ["none"] else args.programs
    langs = args.langs.split(",")
    if not HOST:
        setup_cgroups()
    shutil.rmtree(OUT, ignore_errors=True)
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    results = {"programs": {}, "startup": {}, "scenarios": {}, "sizes": {name: sizes[name] for name in programs}}
    path = RESULTS
    save = lambda: path.write_text(json.dumps(results, indent=1))
    if not args.skip_selfbuild and programs:
        results["selfbuild"] = measure_selfbuild()
        save()
    for name in programs:
        print("program", name, flush=True)
        results["programs"][name] = measure_program(name, sizes[name], args.runs, langs, args.pads)
        save()
    if programs:
        results["startup"] = measure_startup(langs)
        save()
    for scenario in [s for s in args.scenarios.split(",") if s]:
        print("scenario", scenario, flush=True)
        results["scenarios"][scenario] = SCENARIO_RUNNERS[scenario](args.runs, langs)
        save()


if __name__ == "__main__":
    main()
