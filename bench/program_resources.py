import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

import blackbox
import harness

REPEATS = 1
NICE = ["nice", "-n", "10"]
SOLUTION_SUFFIX = {"zontan": "zt", "go": "go", "python": "py"}


def final_solutions(paths: list) -> list:
    found = {}
    for path in paths:
        for line in Path(path).read_text().splitlines():
            record = json.loads(line)
            if "error" in record or not record["passed"]:
                continue
            found.setdefault((record["task"], record["language"]),
                             (record["task"], record["language"], record["run"], record["attempts"][-1]["code"]))
    return list(found.values())


def reference_solutions() -> list:
    found = []
    for task in harness.select_tasks([]):
        if not harness.is_program(task):
            continue
        for language, suffix in SOLUTION_SUFFIX.items():
            found.append((task.name, language, "reference", (task / f"reference.{suffix}").read_text()))
    return found


def build(language_name: str, code: str, workdir: Path) -> list:
    language = harness.LANGUAGES[language_name]
    name = {"zontan": "main.zt", "go": "main.go", "python": "main.py"}[language_name]
    (workdir / name).write_text(code)
    failure, command = language.program_command(workdir)
    if failure:
        raise RuntimeError(failure.feedback)
    return command


def served(module) -> bool:
    return hasattr(module, "drive_large")


def fetches(module) -> bool:
    return hasattr(module, "FixtureServer")


def measure_once(module, command: list, workdir: Path, large) -> blackbox.Usage:
    if served(module):
        return measure_server(module, command, workdir)
    if fetches(module):
        return measure_fetch(module, command, workdir, large)
    if hasattr(module, "restage_large"):
        module.restage_large(workdir)
    args, stdin_path = large
    return blackbox.measure(NICE + command, args, workdir, stdin_path, env=getattr(module, "LARGE_ENV", None))


def measure_server(module, command: list, workdir: Path) -> blackbox.Usage:
    port = blackbox.free_port()
    server = blackbox.Server(NICE + command, port, workdir)
    started = time.monotonic()
    problem = server.wait_ready()
    if problem:
        server.stop()
        raise RuntimeError(problem)
    module.drive_large(port)
    wall = time.monotonic() - started
    server.stop()
    rusage = server.rusage
    return blackbox.Usage(round(wall, 3), round(rusage.ru_utime + rusage.ru_stime, 3),
                          round(blackbox.max_rss_mb(rusage), 1), 0)


def measure_fetch(module, command: list, workdir: Path, large) -> blackbox.Usage:
    server_factory, args_for = large
    with server_factory() as server:
        return blackbox.measure(NICE + command, args_for(server), workdir, env=getattr(module, "LARGE_ENV", None))


def measure_solution(task: Path, language_name: str, code: str, large_cache: dict) -> list:
    module = blackbox.load_cases(task)
    if not hasattr(module, "large"):
        raise RuntimeError("the task has no large input")
    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        command = build(language_name, code, workdir)
        if task.name not in large_cache:
            large_dir = Path(tempfile.mkdtemp(prefix=f"large-{task.name}-"))
            large_cache[task.name] = (large_dir, module.large(large_dir))
        large_dir, large = large_cache[task.name]
        return [measure_once(module, command, large_dir, large) for _ in range(REPEATS)]


def median(usages: list, field: str) -> float:
    return statistics.median(getattr(usage, field) for usage in usages)


def table(rows: dict) -> str:
    lines = ["| task | language | source | solutions | wall s | cpu s | peak RSS MB | exit |", "|---|---|---|---|---|---|---|---|"]
    for (task, language, source), usages in sorted(rows.items()):
        lines.append(f"| {task} | {language} | {source} | {len(usages) // REPEATS} | "
                     f"{median(usages, 'wall_seconds'):.2f} | {median(usages, 'cpu_seconds'):.2f} | "
                     f"{median(usages, 'peak_rss_mb'):.0f} | {sorted({u.exit_code for u in usages})} |")
    return "\n".join(lines)


def main(argv: list) -> int:
    solutions = final_solutions(argv) + reference_solutions()
    large_cache = {}
    rows = defaultdict(list)
    harness.build_lang()
    for task_name, language, run, code in solutions:
        task = harness.TASKS / task_name
        source = "reference" if run == "reference" else "agent"
        try:
            rows[(task_name, language, source)] += measure_solution(task, language, code, large_cache)
        except RuntimeError as error:
            print(f"skipped {task_name} {language} {run}: {str(error)[:200]}", file=sys.stderr)
    print(f"macOS host ({sys.platform}), medians of {REPEATS} runs per solution, one run at a time under nice\n")
    print(table(rows))
    for directory, _ in large_cache.values():
        shutil.rmtree(directory, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
