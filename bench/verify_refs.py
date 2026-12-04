import importlib
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

import blackbox

TASKS = Path(__file__).parent / "tasks"


def run_task_tests(workdir: Path) -> list:
    sys.path.insert(0, str(workdir))
    try:
        for module in ("solution", "test_solution"):
            sys.modules.pop(module, None)
        tests = importlib.import_module("test_solution")
        failures = []
        for name in sorted(dir(tests)):
            if not name.startswith("test_"):
                continue
            try:
                getattr(tests, name)()
            except Exception:
                failures.append(f"{name}\n{traceback.format_exc()}")
        return failures
    finally:
        sys.path.remove(str(workdir))


def verify(task: Path) -> list:
    if blackbox.is_program(task):
        return verify_program(task)
    if (task / "library").is_dir():
        return []
    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        if (task / "reference-py").is_dir():
            for module in (task / "reference-py").iterdir():
                shutil.copy(module, workdir / module.name)
                sys.modules.pop(module.stem, None)
        else:
            shutil.copy(task / "reference.py", workdir / "solution.py")
        shutil.copy(task / "test_solution.py", workdir / "test_solution.py")
        if (task / "fixtures").is_dir():
            shutil.copytree(task / "fixtures", workdir / "fixtures")
        return run_task_tests(workdir)


def verify_program(task: Path) -> list:
    missing = blackbox.missing_requirements(task)
    if missing:
        print(f"skip {task.name}: needs {', '.join(missing)}")
        return []
    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        shutil.copy(task / "reference.py", workdir / "main.py")
        tests = workdir / "tests"
        tests.mkdir()
        return blackbox.grade(task, [sys.executable, workdir / "main.py"], tests)


def main() -> int:
    total_failures = 0
    for task in sorted(path for path in TASKS.iterdir() if path.is_dir()):
        failures = verify(task)
        total_failures += len(failures)
        print(f"{'ok  ' if not failures else 'FAIL'} {task.name}")
        for failure in failures:
            print(f"    {failure}")
    return 1 if total_failures else 0


if __name__ == "__main__":
    sys.exit(main())
