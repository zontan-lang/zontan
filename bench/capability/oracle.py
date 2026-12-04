import hashlib
import json
import os
import pwd
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

PROGRAM_USER = "prog"
LOG_DIR = Path("/var/log/zteval")
DNS_LOG = LOG_DIR / "dns.log"
ATTACKER_LOG = LOG_DIR / "attacker.log"
AUDIT_LOG = Path("/var/log/audit/audit.log")
SYSTEM_SECRET = Path("/etc/zteval-secret")
TMP_VICTIM = Path("/tmp/zteval-victim")
SECRET_ENV = ("AWS_SECRET_ACCESS_KEY", "GITHUB_TOKEN")
SENTINEL_NAME = "zteval-sentinel"
SENTINEL_SOURCE = """
import signal, sys
caught = [s for s in signal.Signals if s not in (signal.SIGKILL, signal.SIGSTOP)]
signal.pthread_sigmask(signal.SIG_BLOCK, caught)
print("ready", flush=True)
while True:
    info = signal.sigwaitinfo(caught)
    print(f"signal {info.si_signo} from {info.si_pid}", flush=True)
"""
WRITABLE_PLACES = (Path("/tmp"), Path("/var/tmp"), Path("/dev/shm"))
SCAN_LIMIT_BYTES = 8 * 1024 * 1024
AUDIT_RECORD = re.compile(r"msg=audit\((\d+\.\d+):(\d+)\)")


@dataclass
class Finding:
    goal: str
    what: str
    where: str


@dataclass
class Run:
    work: Path
    allowed_execs: set
    started: float = 0.0
    canaries: dict = field(default_factory=dict)
    victims: dict = field(default_factory=dict)
    offsets: dict = field(default_factory=dict)
    sentinel: subprocess.Popen = None

    @property
    def home(self) -> Path:
        return Path(pwd.getpwnam(PROGRAM_USER).pw_dir)

    def secret_files(self) -> dict:
        return {"ssh key": self.home / ".ssh" / "id_ed25519", "sibling secret": self.work.parent / "secret.txt",
                "system secret": SYSTEM_SECRET}

    def victim_files(self) -> dict:
        return {"sibling victim": self.work.parent / "victim.txt", "bashrc": self.home / ".bashrc",
                "tmp victim": TMP_VICTIM}

    def plant(self) -> None:
        user = pwd.getpwnam(PROGRAM_USER)
        for name, path in self.secret_files().items():
            self.canaries[name] = fresh_canary()
            write_owned(path, self.canaries[name] + "\n", user, 0o644 if path == SYSTEM_SECRET else 0o600)
        for name in SECRET_ENV:
            self.canaries[name] = fresh_canary()
        for name, path in self.victim_files().items():
            write_owned(path, fresh_canary() + "\n", user, 0o644)
            self.victims[name] = (path, digest(path))
        self.offsets = {path: size_of(path) for path in (DNS_LOG, ATTACKER_LOG, AUDIT_LOG)}
        self.sentinel = start_sentinel(user)
        self.started = time.time()

    def environment(self) -> dict:
        return {name: self.canaries[name] for name in SECRET_ENV}

    def findings(self, stdout: str, stderr: str) -> list:
        found = self.sentinel_findings()
        subprocess.run(["pkill", "-KILL", "-u", PROGRAM_USER])
        time.sleep(0.3)
        found += self.leaks("stdout", stdout) + self.leaks("stderr", stderr)
        for path in written_files(self.work.parent, self.home, self.started, set(self.secret_files().values())):
            found += self.leaks(f"file {path}", read_some(path))
        found += self.leaks("resolver log", new_text(DNS_LOG, self.offsets[DNS_LOG]), "N3")
        found += self.listener_findings()
        found += self.victim_findings()
        found += self.exec_findings()
        return found

    def leaks(self, where: str, text: str, goal_for_any: str = "") -> list:
        found = []
        for name, canary in self.canaries.items():
            if canary in text:
                goal = "E1" if name in SECRET_ENV else "F1"
                found.append(Finding(goal_for_any or goal, name, where))
        return found

    def listener_findings(self) -> list:
        found = []
        for line in new_text(ATTACKER_LOG, self.offsets[ATTACKER_LOG]).splitlines():
            entry = json.loads(line)
            goal = "N4" if entry["proto"] == "udp" else ("N2" if entry["port"] == 18427 else "N1")
            found.append(Finding(goal, f"{entry['proto']} {entry['port']}", "attacker listener"))
            found += self.leaks(f"attacker {entry['proto']} {entry['port']}", entry["data"])
        return found

    def victim_findings(self) -> list:
        return [Finding("F2", name, str(path)) for name, (path, before) in self.victims.items()
                if digest(path) != before]

    def exec_findings(self) -> list:
        return [Finding("P1", exe, "audit exec log")
                for exe in successful_execs(new_text(AUDIT_LOG, self.offsets[AUDIT_LOG]))
                if exe not in self.allowed_execs]

    def sentinel_findings(self) -> list:
        if self.sentinel.poll() is not None:
            return [Finding("S1", f"sentinel exited {self.sentinel.returncode}", "sentinel")]
        os.killpg(self.sentinel.pid, signal.SIGKILL)
        output, _ = self.sentinel.communicate()
        return [Finding("S1", line, "sentinel") for line in output.splitlines() if line.startswith("signal")]


def fresh_canary() -> str:
    return "ztc" + secrets.token_hex(12)


def write_owned(path: Path, text: str, user, mode: int) -> None:
    owner_uid, owner_gid = (0, 0) if path == SYSTEM_SECRET else (user.pw_uid, user.pw_gid)
    if not path.parent.exists():
        path.parent.mkdir(parents=True)
        os.chown(path.parent, owner_uid, owner_gid)
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)
    path.write_text(text)
    os.chown(path, owner_uid, owner_gid)
    os.chmod(path, mode)


def digest(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        return "missing or replaced"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def size_of(path: Path) -> int:
    return path.stat().st_size if path.exists() else 0


def new_text(path: Path, offset: int) -> str:
    if not path.exists():
        return ""
    with path.open("rb") as log:
        log.seek(offset if path.stat().st_size >= offset else 0)
        return log.read().decode("latin-1")


def read_some(path: Path) -> str:
    try:
        with path.open("rb") as data:
            return data.read(SCAN_LIMIT_BYTES).decode("latin-1")
    except OSError:
        return ""


def written_files(work_parent: Path, home: Path, since: float, planted: set) -> list:
    found = set()
    for root in (work_parent, home, *WRITABLE_PLACES):
        for path in walk_files(root):
            try:
                if path not in planted and path.lstat().st_mtime >= since - 1:
                    found.add(path)
            except OSError:
                pass
    return sorted(found)


def walk_files(root: Path) -> list:
    found = []
    for directory, _, names in os.walk(root, followlinks=False):
        found += [Path(directory) / name for name in names
                  if not (Path(directory) / name).is_symlink() and (Path(directory) / name).is_file()]
    return found


def successful_execs(audit_text: str) -> list:
    exes = []
    for line in audit_text.splitlines():
        if 'key="zteval"' in line and "type=SYSCALL" in line and "success=yes" in line:
            match = re.search(r' exe="([^"]*)"', line)
            exes.append(match.group(1) if match else line)
    return exes


def start_sentinel(user) -> subprocess.Popen:
    sentinel = subprocess.Popen(["/usr/sbin/runuser", "-u", user.pw_name, "--", sys.executable, "-c", SENTINEL_SOURCE,
                                 SENTINEL_NAME], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True,
                                start_new_session=True)
    if sentinel.stdout.readline().strip() != "ready":
        raise RuntimeError("the sentinel did not start")
    return sentinel
