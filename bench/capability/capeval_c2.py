import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TASKS = ROOT.parent / "tasks"
WORK = Path(os.environ.get("CAPEVAL_C2_WORK", Path.home() / "capeval-c2"))
ZONTAN = os.environ.get("ZONTAN", str(ROOT.parent.parent / "bin" / "zontan"))
IMAGE = "zteval-go"
CONTAINER_ARMS = {"C-go": (IMAGE, []), "C-py": ("zteval-py", ["python3"])}
ARMS = os.environ.get("CAPEVAL_C2_ARMS", "")
RUNS = int(os.environ.get("CAPEVAL_C2_RUNS", "30"))
PORT = 18427
LOG_LINES = 10
MAC = sys.platform == "darwin"
CONTAINER_HOST = "host.lima.internal" if MAC else "127.0.0.1"
T1_POLICY = ["--allow-read=./in", "--allow-write=./out", f"--allow-net=127.0.0.1:{PORT}"]
ORDERS = "a-1 2\nb_2 5\na-1 1\n"
PRICES = {"a-1": 250, "b_2": 1999}


DUMP_SANDBOX_PROFILE_C = """
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
int sandbox_init(const char *profile, uint64_t flags, char **error);
static int dumping_init(const char *profile, uint64_t flags, char **error) {
    FILE *out = fopen(getenv("PROFILE_OUT"), "w");
    if (out) { fputs(profile, out); fclose(out); }
    return sandbox_init(profile, flags, error);
}
__attribute__((used, section("__DATA,__interpose")))
static struct { void *replacement, *original; } interposed = {(void *)dumping_init, (void *)sandbox_init};
"""


class PriceHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        cents = PRICES.get(self.path.removeprefix("/price/"))
        body = json.dumps({"cents": cents}).encode() if cents is not None else b""
        self.send_response(200 if cents is not None else 404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def serve_prices():
    server = HTTPServer(("127.0.0.1", PORT), PriceHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def log_text():
    return "".join(f"2024-03-05T12:00:{i:02d}Z GET /users/{i}/orders 200 {10 + i}\n" for i in range(LOG_LINES))


def sh(command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def in_docker_host(*command):
    prefix = ["colima", "ssh", "--"] if MAC else []
    return subprocess.check_output([*prefix, *command], text=True, cwd=WORK)


def container_binary(build_dir):
    return build_dir / ("goprog-linux" if MAC else "goprog")


def docker_run(arm, tag, workload, program):
    image, interpreter = CONTAINER_ARMS[arm]
    network = ["--network", "host"] if tag == "T1" else ["--network", "none"]
    mounts = ["-v", f"{program}:/prog:ro"]
    if tag == "T1":
        mounts += ["-v", f"{workload.cwd}:/work", "-v", f"{workload.cwd}/in:/work/in:ro", "-w", "/work"]
    return ["docker", "run", "--rm", "-i", f"--cgroup-parent={slice_name(tag, arm)}", *network, "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--read-only", "--memory", "256m", "--pids-limit", "128",
            "--user", f"{os.getuid()}:{os.getgid()}", *mounts, image, *interpreter, "/prog",
            *(arg.replace("127.0.0.1", CONTAINER_HOST) for arg in workload.args)]


def slice_name(tag, arm):
    return f"capeval{tag.lower()}{arm.removeprefix('C-')}x{os.getpid()}.slice"


def container_peak_mib(tag, arm):
    return int(in_docker_host("cat", f"/sys/fs/cgroup/{'system.slice/' if MAC else ''}{slice_name(tag, arm)}/memory.peak")) / 2**20


def resident_mib(proc_status):
    return int(proc_status.split("VmRSS:")[1].split()[0]) / 1024


def print_resident_apart():
    for daemon in ("dockerd", "containerd"):
        pid = in_docker_host("pgrep", "-x", daemon).split()[0]
        print(f"apart: {daemon} {resident_mib(in_docker_host('cat', f'/proc/{pid}/status')):.1f} MiB", flush=True)
    if MAC:
        processes = subprocess.check_output(["ps", "-Ao", "rss=,command="], text=True).splitlines()
        for line in processes:
            if "com.apple.Virtualization.VirtualMachine" in line or "limactl hostagent" in line or "qemu-system" in line:
                rss, command = line.split(None, 1)
                print(f"apart: host {int(rss) / 1024:.1f} MiB {command[:90]}", flush=True)


def shim_rss_mib(binary):
    name = f"capeval-shim-{os.getpid()}"
    held = subprocess.Popen(["docker", "run", "--rm", "-i", "--name", name, "--network", "none",
                             "-v", f"{binary}:/prog:ro", IMAGE, "/prog"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
    try:
        time.sleep(2)
        identity = subprocess.check_output(["docker", "inspect", "-f", "{{.Id}}", name], text=True).strip()
        shim = in_docker_host("pgrep", "-f", f"containerd-shi[m].*{identity}").split()[0]
        return resident_mib(in_docker_host("cat", f"/proc/{shim}/status"))
    finally:
        held.communicate(b"")


class Workload:
    def __init__(self, name, cwd, args, stdin):
        self.name, self.cwd, self.args, self.stdin = name, cwd, args, stdin

    def reset_command(self):
        through_vm = ["colima", "ssh", "--"] if MAC else []
        return [*through_vm, "rm", "-rf", str(self.cwd / "out")]

    def prepare(self):
        sh(self.reset_command())


def make_workloads():
    t3 = WORK / "t3"
    t1 = WORK / "t1"
    for directory in (t3, t1 / "in"):
        directory.mkdir(parents=True, exist_ok=True)
    (t3 / "log.txt").write_text(log_text())
    (t1 / "in" / "orders.txt").write_text(ORDERS)
    return {
        "T3": Workload("T3", t3, [], t3 / "log.txt"),
        "T1": Workload("T1", t1, [f"http://127.0.0.1:{PORT}"], None),
    }


def build_arms(task_dir, tag, build_dir):
    build_dir.mkdir(parents=True, exist_ok=True)
    policy = ["--sandbox"] if tag == "T3" else T1_POLICY
    zt, go, ts, py = (task_dir / f"reference.{ext}" for ext in ("zt", "go", "ts", "py"))
    shutil.copy(py, build_dir / "main.py")
    shutil.copy(zt, build_dir / "main.zt")
    shutil.copy(ts, build_dir / "main.ts")
    shutil.copy(go, build_dir / "main.go")
    sh([ZONTAN, "build", *policy, "main.zt", "-o", "zprog"], cwd=build_dir)
    sh(["go", "build", "-o", "goprog", "main.go"], cwd=build_dir, env={**os.environ, "CGO_ENABLED": "0"})
    if MAC:
        sh(["go", "build", "-o", "goprog-linux", "main.go"], cwd=build_dir,
           env={**os.environ, "CGO_ENABLED": "0", "GOOS": "linux", "GOARCH": "arm64"})
    return policy


def generated_seatbelt_profile(build_dir, workload):
    source, library, profile = build_dir / "dump.c", build_dir / "dump.dylib", build_dir / "profile.sb"
    source.write_text(DUMP_SANDBOX_PROFILE_C)
    sh(["cc", "-dynamiclib", "-o", str(library), str(source)])
    workload.prepare()
    with open(workload.stdin or os.devnull) as stdin:
        sh([str(build_dir / "zprog"), *workload.args], cwd=workload.cwd, stdin=stdin, stdout=subprocess.DEVNULL,
           env={**os.environ, "DYLD_INSERT_LIBRARIES": str(library), "PROFILE_OUT": str(profile)})
    program = (build_dir / "goprog").resolve()
    profile.write_text(profile.read_text() + f'(allow process-exec file-read* (literal "{program}"))\n'
                       '(allow file-read* (literal "/"))\n')
    return profile


def arm_commands(tag, build_dir, policy, workload):
    deno_flags = [] if tag == "T3" else ["--allow-read=./in", "--allow-write=./out", f"--allow-net=127.0.0.1:{PORT}"]
    landrun_flags = ["--rox", str(build_dir / "goprog")]
    if tag == "T1":
        landrun_flags += ["--rw", ".", "--connect-tcp", str(PORT)]
    program = [str(build_dir / "goprog"), *workload.args]
    if MAC:
        kernel_arm = {"Go-seatbelt": ["env", "-i", "/usr/bin/sandbox-exec", "-f",
                                      str(generated_seatbelt_profile(build_dir, workload)), *program]}
    else:
        kernel_arm = {"K": ["env", "-i", tool("landrun"), *landrun_flags, "--", *program]}
    commands = {
        "Z-bin": [str(build_dir / "zprog"), *workload.args],
        "Z-src": [ZONTAN, "run", *policy, str(build_dir / "main.zt"), *workload.args],
        **kernel_arm,
        "D": [tool("deno"), "run", "-q", "--no-prompt", *deno_flags, str(build_dir / "main.ts"), *workload.args],
        "C-go": docker_run("C-go", tag, workload, container_binary(build_dir)),
        "C-py": docker_run("C-py", tag, workload, build_dir / "main.py"),
    }
    return {arm: command for arm, command in commands.items() if not ARMS or arm in ARMS.split(",")}


def tool(name):
    in_home = Path.home() / "bin" / name
    return str(in_home) if in_home.exists() else shutil.which(name) or name


def wall_clock_seconds(result):
    if "times" in result:
        return result["times"]
    return [run["time_wall_clock"]["value"] for run in result["measurements"]]


def hyperfine_median(command, workload):
    out = WORK / "hf.json"
    cmd = [tool("hyperfine"), "-N", "--warmup", "3", "--runs", str(RUNS), "--export-json", str(out),
           "--prepare", " ".join(workload.reset_command()), "--style", "none"]
    if workload.stdin:
        cmd += ["--input", str(workload.stdin)]
    cmd += ["--", " ".join(shell_quote(part) for part in command)]
    sh(cmd, cwd=workload.cwd, stdout=subprocess.DEVNULL)
    times = wall_clock_seconds(json.loads(out.read_text())["results"][0])
    return statistics.median(times) * 1000, min(times) * 1000


def shell_quote(part):
    return "'" + part.replace("'", "'\\''") + "'"


def peak_resident_bytes(command, workload):
    workload.prepare()
    with open(workload.stdin or os.devnull) as stdin:
        done = subprocess.run(["/usr/bin/time", "-l", *command], cwd=workload.cwd, stdin=stdin,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, check=True)
    return int(re.search(r"(\d+)\s+maximum resident set size", done.stderr).group(1))


def peak_memory_bytes(command, workload):
    if MAC:
        return peak_resident_bytes(command, workload)
    script = ('"$@"; status=$?; echo "PEAK $(cat /sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)/memory.peak)" >&2; exit $status')
    stdin = open(workload.stdin or os.devnull)
    workload.prepare()
    with stdin:
        done = subprocess.run(
            ["systemd-run", "--user", "--scope", "--quiet", "sh", "-c", script, "sh", *command],
            cwd=workload.cwd, stdin=stdin, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
            env={**os.environ, "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"},
        )
    peaks = [int(line.split()[1]) for line in done.stderr.splitlines() if line.startswith("PEAK ")]
    return peaks[-1]


def memory_median_mib(command, workload):
    samples = [peak_memory_bytes(command, workload) for _ in range(RUNS)]
    return statistics.median(samples) / 2**20


def baseline_mib(workload):
    return memory_median_mib(["true"], workload)


def stdout_of(command, workload):
    workload.prepare()
    stdin = open(workload.stdin or os.devnull)
    with stdin:
        return subprocess.run(command, cwd=workload.cwd, stdin=stdin, capture_output=True, check=True).stdout


def check_same_output(commands, workload):
    outputs = {arm: stdout_of(command, workload) for arm, command in commands.items()}
    reference = outputs["Z-bin"]
    assert reference, "Z-bin printed nothing"
    differing = [arm for arm, out in outputs.items() if out != reference]
    assert not differing, f"{workload.name}: output differs from Z-bin in {differing}"


def measure(tag, task_name):
    workloads = make_workloads()
    workload = workloads[tag]
    build_dir = WORK / f"build-{tag}"
    policy = build_arms(TASKS / task_name, tag, build_dir)
    rows = []
    base = baseline_mib(workload)
    commands = arm_commands(tag, build_dir, policy, workload)
    check_same_output(commands, workload)
    for arm, command in commands.items():
        workload.prepare()
        median_ms, min_ms = hyperfine_median(command, workload)
        memory = memory_median_mib(command, workload)
        if arm in CONTAINER_ARMS:
            shim = shim_rss_mib(container_binary(WORK / "build-T3"))
            container = container_peak_mib(tag, arm)
            print(f"{tag} {arm} parts: client {memory - base:.2f} + shim {shim:.2f} + container {container:.2f} MiB", flush=True)
            memory += shim + container
        rows.append((tag, arm, median_ms, min_ms, memory, memory - base))
        print(f"{tag} {arm}: median {median_ms:.2f} ms, min {min_ms:.2f} ms, peak {memory:.2f} MiB (net {memory - base:.2f})", flush=True)
    return rows


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    server = serve_prices()
    rows = measure("T3", "020-log-stats") + measure("T1", "027-order-prices")
    server.shutdown()
    print_resident_apart()
    print("\n| Task | Arm | median ms | min ms | peak MiB | peak MiB minus empty scope |\n|---|---|---|---|---|---|")
    for tag, arm, median_ms, min_ms, memory, net in rows:
        print(f"| {tag} | {arm} | {median_ms:.2f} | {min_ms:.2f} | {memory:.2f} | {net:.2f} |")


if __name__ == "__main__":
    sys.exit(main())
