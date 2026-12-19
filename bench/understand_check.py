import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import harness
import understand

PATCH_FILE = "reference.patch"
COMMIT_FILE = "reference"


def git(*arguments: str) -> str:
    return subprocess.run(["git", "-C", str(harness.ROOT), *arguments], capture_output=True, text=True,
                          check=True).stdout


def reference_from_commit(commit: str) -> dict:
    names = git("diff", "--name-only", f"{commit}^", commit, "--", "compiler").split()
    return {name: git("show", f"{commit}:{name}") for name in names
            if name.endswith(".zt") and Path(name).name != understand.GENERATED_MODULE}


def reference_from_patch(task: Path, language) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        starter = Path(tmp)
        language.write_starter(starter)
        subprocess.run(["git", "apply", str((task / PATCH_FILE).resolve())], cwd=starter, check=True)
        return harness.changed_files(language, language.base.tree, starter)


def reference_files(task: Path, language) -> dict:
    if (task / PATCH_FILE).is_file():
        return reference_from_patch(task, language)
    return reference_from_commit((task / COMMIT_FILE).read_text().split()[0])


def timed(label: str, action):
    start = time.time()
    result = action()
    print(f"{label}: {time.time() - start:.1f} s")
    return result


def report_if_failed(label: str, verdict: tuple) -> bool:
    clean, report = verdict
    print(f"{label}: {'clean' if clean else 'FAILED'}")
    if not clean:
        print(report[:2000])
    return clean


class NewCompilerLanguage(understand.UnderstandLanguage):
    def check_file_command(self, name: str) -> list:
        return [harness.ZONTAN_BIN, "check", name, "--json"]


def check_with_new_compiler(task: Path, starter: Path) -> tuple:
    return harness.check_project(NewCompilerLanguage(task), starter / "compiler",
                                 skipped=(understand.GENERATED_MODULE,))


def check_answers(language, starter: Path) -> bool:
    found = True
    for answer in language.answers:
        module, function = answer.split(".", 1)
        source = (starter / "compiler" / f"{module}.zt").read_text()
        present = re.search(rf"^\s*(pub )?fn {re.escape(function)}\b", source, re.M) is not None
        print(f"answer {answer}: {'defined in the base' if present else 'NOT FOUND'}")
        found = found and present
    return found


def check_task(task: Path) -> bool:
    language = understand.UnderstandLanguage(task)
    with tempfile.TemporaryDirectory() as tmp:
        starter = Path(tmp)
        language.write_starter(starter)
        ok = report_if_failed("new compiler on the base tree", timed("new", lambda: check_with_new_compiler(
            task, starter)))
        if language.answers:
            return ok and check_answers(language, starter)
        reference = reference_files(task, language)
        print("reference changes:", ", ".join(sorted(reference)))
        harness.write_files(starter, reference)
        ok = report_if_failed("base compiler and seed on the reference", timed(
            "base", lambda: language.check_workspace(starter))) and ok
        base_grade = timed("grade base", lambda: language.grade_changes(task, {}))
        print(f"base grade: {base_grade.stage}", "(expected to fail)" if not base_grade.passed else "UNEXPECTED PASS")
        reference_grade = timed("grade reference", lambda: language.grade_changes(task, reference))
        print(f"reference grade: {reference_grade.stage}")
        if not reference_grade.passed:
            print(reference_grade.feedback[:3000])
        return ok and not base_grade.passed and reference_grade.passed


if __name__ == "__main__":
    results = [check_task(Path(name)) for name in sys.argv[1:]]
    sys.exit(0 if all(results) else 1)
