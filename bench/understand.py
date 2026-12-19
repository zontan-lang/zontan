import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

import harness

BASE_CACHE = Path(os.environ.get("ZT_BENCH_CACHE", Path.home() / ".cache" / "zontan-bench"))
STARTER_PATHS = ("compiler", "lib", "SPEC.md")
GRADED_PATHS = ("bin", "compiler", "lib", "tests", "tools", "SPEC.md")
SEEDS = {("Darwin", "arm64"): "bootstrap/zontan-macos-arm64",
         ("Linux", "aarch64"): "bootstrap/zontan-linux-arm64",
         ("Linux", "x86_64"): "bootstrap/zontan-linux-x86-64"}
GENERATED_MODULE = "stdlib.zt"
FIXTURE_CHECKER = "error_fixtures.zt"
ENTRY = "compiler/zontan.zt"
BUILD_TIMEOUT_SECONDS = 600
CASE_TIMEOUT_SECONDS = 60
SUITE_TIMEOUT_SECONDS = 900
MAX_ANSWERS = 2
ANSWER_LINE = re.compile(r"^answer:\s*([\w.]*\w)$")
ANSWER_DECORATION = re.compile(r"[*`]|\.$")
RUNNABLE_CASE_DIRECTORIES = ("ir", "native", "net", "parallel", "web")


def seed_path() -> str:
    return SEEDS[(platform.system(), platform.machine())]


def archive(commit: str, paths: tuple, destination: Path) -> None:
    tar = subprocess.run(["git", "-C", str(harness.ROOT), "archive", commit, "--", *paths], capture_output=True,
                         check=True).stdout
    destination.mkdir(parents=True, exist_ok=True)
    subprocess.run(["tar", "-x", "-C", str(destination)], input=tar, check=True)


def base_commit(task: Path) -> str:
    commit, tree = (task / "base").read_text().split()
    found = subprocess.run(["git", "-C", str(harness.ROOT), "rev-parse", f"{commit}^{{tree}}"], capture_output=True,
                           text=True, check=True).stdout.strip()
    if found != tree:
        raise RuntimeError(f"{task.name}: base {commit} has tree {found}, the task records {tree}")
    return commit


def build_compiler(tree: Path, cache: Path) -> harness.Grade:
    environment = dict(os.environ, ZONTAN_CACHE=str(cache))
    environment.pop("ZONTAN_ENGINE", None)
    result = harness.run_in(tree, [tree / "bin" / "zontan"], BUILD_TIMEOUT_SECONDS, environment)
    if result is None:
        return harness.Grade(False, "build", f"The compiler did not build within {BUILD_TIMEOUT_SECONDS} seconds.")
    if built_compiler(cache) is None:
        return harness.Grade(False, "build", f"The compiler did not build:\n{result.stdout}{result.stderr}")
    return harness.Grade(True, "passed", "")


def built_compiler(cache: Path):
    return next(iter(cache.glob("*/zontan")), None)


class Base:
    def __init__(self, commit: str):
        self.commit = commit
        self.directory = BASE_CACHE / commit
        self.tree = self.directory / "tree"

    @property
    def compiler(self) -> Path:
        return built_compiler(self.directory / "cache")

    @property
    def seed(self) -> Path:
        return self.tree / seed_path()

    def prepare(self) -> "Base":
        if self.directory.is_dir():
            return self
        BASE_CACHE.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="work-", dir=BASE_CACHE))
        archive(self.commit, (*GRADED_PATHS, seed_path()), work / "tree")
        built = build_compiler(work / "tree", work / "cache")
        if not built.passed:
            shutil.rmtree(work)
            raise RuntimeError(built.feedback)
        try:
            work.rename(self.directory)
        except OSError:
            shutil.rmtree(work)
        return self


class UnderstandLanguage(harness.ZontanLanguage):
    def __init__(self, task: Path, doc_files: bool = False):
        self.base = Base(base_commit(task)).prepare()
        super().__init__(self.base.tree / "SPEC.md", doc_tool=True)
        self.doc_files = doc_files
        answers = task / "answers"
        self.answers = answers.read_text().split() if answers.is_file() else []

    def write_starter(self, directory: Path) -> None:
        archive(self.base.commit, STARTER_PATHS, directory)

    def check_file_command(self, name: str) -> list:
        return [self.base.compiler, "check", name, "--json"]

    def doc_command(self, words: list, workdir: Path) -> list:
        if not any(".zt" in word for word in words):
            return [self.base.compiler, "doc", *words]
        if not self.doc_files:
            raise ValueError("`doc` takes a topic or a std name here, not a file")
        if not words[0].endswith(".zt"):
            raise ValueError("the file comes first: `<file.zt> [--short]` or `<file.zt> <name>`")
        for word in words[1:]:
            if word.startswith("-") and word != "--short":
                raise ValueError(f"unknown option {word}")
        if not (workdir / words[0]).resolve().is_relative_to(workdir.resolve()):
            raise ValueError(f"{words[0]} is outside the working directory")
        return [harness.ZONTAN_BIN, "doc", *words]

    def check_workspace(self, directory: Path) -> tuple:
        sources = directory / "compiler"
        clean, report = harness.check_project(self, sources, skipped=(GENERATED_MODULE,))
        if not clean:
            return clean, report
        refusals = [self.seed_report(sources, name) for name in self.changed_modules(directory)]
        refusals = [refusal for refusal in refusals if refusal]
        if not refusals:
            return True, report
        return False, "\n".join(refusals)

    def changed_modules(self, directory: Path) -> list:
        changed = harness.changed_files(self, self.base.tree, directory)
        return [Path(name).name for name in changed
                if name.startswith("compiler/") and Path(name).name != GENERATED_MODULE]

    def seed_report(self, sources: Path, name: str) -> str:
        clean, report = harness.check_verdict(harness.run_in(sources, [self.base.seed, "check", name, "--json"]))
        report = "" if clean else self.own_diagnostics(report).rstrip()
        return f"seed: {report}" if report else ""

    def prompt(self, task: Path, check_tool: bool, draft_first: bool) -> str:
        check = ("The `check` tool runs `zontan check --json` on every module under `compiler/` and returns its "
                 "report (it runs no tests); use it as often as you like. When that is clean, it also checks the "
                 "modules you changed with the older compiler that has to build them, and marks those reports "
                 "`seed:`. ") if check_tool else ""
        draft = harness.PROJECT_DRAFT_FIRST if check_tool and draft_first and not self.answers else ""
        doc = ("The `doc` tool also takes `<file.zt> [--short]` for the items of a module, and "
               "`<file.zt> <name>` for one item and the places that use it. ") if self.doc_files else ""
        if self.answers:
            ending = ("Do not change any file. Find the function that causes this. The last line of your reply must "
                      "be `answer: <module>.<function>`.")
        else:
            ending = ("The change belongs under `compiler/`; `lib/` is there to read. Hidden tests build the "
                      "compiler from your files and cover the behaviour, so do not write tests of your own. When "
                      "the change is complete, reply with one sentence saying so.")
        return (
            f"{(task / 'task.md').read_text()}{self.directory_listing()}\n"
            "The project is the Zontan compiler in the current directory, written in Zontan; its entry is "
            f"`{ENTRY}`. `compiler/{GENERATED_MODULE}` is generated from `lib/std/`: do not read or edit it. "
            f"{check}{draft}{doc}{ending}"
        )

    def directory_listing(self) -> str:
        rows = []
        for name in ("compiler", "lib"):
            files = [path for path in (self.base.tree / name).rglob("*")
                     if path.is_file() and path.name != GENERATED_MODULE]
            lines = sum(len(path.read_bytes().splitlines()) for path in files)
            rows.append(f"- `{name}/` ({len(files)} files, {lines} lines)")
        return "\n\n## Directories\n\n" + "\n".join(rows) + "\n"

    def grade_reply(self, task: Path, directory: Path, reply: str) -> harness.Grade:
        if self.answers:
            return self.grade_answer(reply)
        return self.grade_changes(task, harness.changed_files(self, self.base.tree, directory))

    def grade_answer(self, reply: str) -> harness.Grade:
        if answer_in(reply) in self.answers:
            return harness.Grade(True, "passed", "")
        return harness.Grade(False, "answer", "wrong function")

    def grade_changes(self, task: Path, files: dict) -> harness.Grade:
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / "tree"
            cache = Path(tmp) / "cache"
            archive(self.base.commit, (*GRADED_PATHS, seed_path()), tree)
            harness.write_files(tree, graded_changes(files))
            built = build_compiler(tree, cache)
            if not built.passed:
                return built
            return self.grade_cases(task, tree, cache)

    def grade_cases(self, task: Path, tree: Path, cache: Path) -> harness.Grade:
        compiler = built_compiler(cache)
        environment = dict(os.environ, ZONTAN_CACHE=str(cache), ZONTAN_ENGINE=str(compiler))
        hidden = overlay_hidden_cases(task, tree)
        regression = task / "regression"
        listed = [tree / line for line in regression.read_text().split()] if regression.is_file() else []
        refuse_cases_the_runner_cannot_grade(tree, hidden + listed)
        failures = []
        if hidden or listed:
            runner = [harness.ZONTAN_BIN, "run", harness.BENCH / "run_cases.zt", compiler, cache,
                      CASE_TIMEOUT_SECONDS, *hidden, *listed]
            failures.append(failure_of(harness.run_in(tree, runner, SUITE_TIMEOUT_SECONDS)))
        fixtures = sorted((tree / "tests" / "errors").glob("*.zt"))
        if fixtures:
            command = [compiler, "run", FIXTURE_CHECKER, *fixtures]
            failures.append(failure_of(harness.run_in(tree / "compiler", command, SUITE_TIMEOUT_SECONDS,
                                                      environment)))
        failures += self.test_module_failures(task, tree, compiler, environment)
        failures = [failure for failure in failures if failure]
        if failures:
            return harness.Grade(False, "tests", "\n".join(failures))
        return harness.Grade(True, "passed", "")

    def test_module_failures(self, task: Path, tree: Path, compiler: Path, environment: dict) -> list:
        failures = []
        for module in sorted((task / "test_modules").glob("*.zt")):
            shutil.copy(module, tree / "compiler" / module.name)
            result = harness.run_in(tree / "compiler", [compiler, "test", module.name, "--json"],
                                    SUITE_TIMEOUT_SECONDS, environment)
            grade = harness.timed_out() if result is None else self.grade_test_report(result)
            if not grade.passed:
                failures.append(grade.feedback)
        return failures


def failure_of(result) -> str:
    if result is None:
        return "The hidden cases did not finish in time."
    if result.returncode == 0:
        return ""
    return f"{result.stdout}{result.stderr}"


def refuse_cases_the_runner_cannot_grade(tree: Path, cases: list) -> None:
    for case in cases:
        if case.parent.parent != tree / "tests" or case.parent.name not in RUNNABLE_CASE_DIRECTORIES:
            raise RuntimeError(f"{case.relative_to(tree)}: only cases in tests/{{{','.join(RUNNABLE_CASE_DIRECTORIES)}}} "
                               "run as `zontan run`")


def graded_changes(files: dict) -> dict:
    return {name: text for name, text in files.items()
            if name.startswith("compiler/") and Path(name).name not in (GENERATED_MODULE, FIXTURE_CHECKER)}


def overlay_hidden_cases(task: Path, tree: Path) -> list:
    cases = task / "cases"
    programs = []
    for source in sorted(cases.rglob("*.zt")):
        target = tree / "tests" / source.relative_to(cases)
        for stale in target.parent.glob(f"expected/{target.stem}.*"):
            stale.unlink()
        if source.parent.name != "errors":
            programs.append(target)
    if cases.is_dir():
        shutil.copytree(cases, tree / "tests", dirs_exist_ok=True)
    return programs


def answer_in(reply: str) -> str:
    lines = reply.strip().splitlines()
    found = ANSWER_LINE.match(ANSWER_DECORATION.sub("", lines[-1].strip())) if lines else None
    return found.group(1) if found else ""


def diagnostic_summary(report: str) -> dict:
    codes = Counter()
    with_fix = 0
    for line in report.splitlines():
        try:
            diagnostics = json.loads(line.removeprefix("seed: "))["diagnostics"]
        except (json.JSONDecodeError, KeyError, TypeError):
            continue
        codes.update(diagnostic["code"] for diagnostic in diagnostics)
        with_fix += sum(1 for diagnostic in diagnostics if "fix" in diagnostic)
    return {"codes": dict(codes), "with_fix": with_fix}
