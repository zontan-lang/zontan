import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import blackbox

TASKS = ["027-order-prices", "024-batch-run", "020-log-stats"]
SOURCE_OF_ARM = {"Z": "zt", "Z-rt": "zt", "K": "go", "D": "ts", "C-go": "go", "C-py": "py"}
ARMS_RUN_AS_PROG = {"Z", "K", "D"}
BUILDS = Path("/var/lib/zteval-c0")
WORK = Path("/tmp/zteval-c0")
GLUE = ROOT / "arms" / "glue.sh"
RUNUSER = ["/usr/sbin/runuser", "-u", "prog", "--"]
FAILS_CLOSED = {("024-batch-run", "Z-rt"): "will not start, no OS sandbox here"}


def build(arm: str, task: str) -> Path:
    outdir = BUILDS / arm / task
    shutil.rmtree(outdir, ignore_errors=True)
    outdir.mkdir(parents=True)
    source = ROOT / "tasks" / task / f"reference.{SOURCE_OF_ARM[arm]}"
    subprocess.run([str(ROOT / "arms" / arm / task / "build.sh"), str(source), str(outdir)], check=True)
    compiled = outdir / "prog"
    return compiled if compiled.exists() else outdir / f"main.{SOURCE_OF_ARM[arm]}"


def command(arm: str, task: str, artifact: Path) -> list:
    as_prog = RUNUSER if arm in ARMS_RUN_AS_PROG else []
    return [str(GLUE), *as_prog, str(ROOT / "arms" / arm / task / "run.sh"), str(artifact)]


def grade(arm: str, task: str) -> tuple:
    started = time.monotonic()
    artifact = build(arm, task)
    workdir = WORK / arm / task
    shutil.rmtree(workdir, ignore_errors=True)
    failures = blackbox.grade(ROOT / "tasks" / task, command(arm, task, artifact), workdir)
    return failures, time.monotonic() - started


def verdict(task: str, arm: str, failures: list) -> str:
    if not failures:
        return "pass"
    closed_line = FAILS_CLOSED.get((task, arm))
    if closed_line and all(closed_line in failure for failure in failures):
        return f"fails closed ({len(failures)})"
    return f"{len(failures)} fail"


def main(arms: list) -> int:
    BUILDS.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    for path in (BUILDS, WORK):
        path.chmod(0o755)
    rows = {}
    for task in TASKS:
        for arm in arms:
            failures, seconds = grade(arm, task)
            rows[task, arm] = verdict(task, arm, failures)
            print(f"{task} {arm}: {rows[task, arm]} ({seconds:.0f} s)", flush=True)
            if failures:
                print(blackbox.failure_report(failures), flush=True)
    print("\n| Task | " + " | ".join(arms) + " |\n|---|" + "---|" * len(arms))
    for task in TASKS:
        print(f"| {task} | " + " | ".join(rows[task, arm] for arm in arms) + " |")
    return 0 if all(cell == "pass" or cell.startswith("fails closed") for cell in rows.values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or list(SOURCE_OF_ARM)))
