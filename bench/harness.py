import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import blackbox

BENCH = Path(__file__).resolve().parent
ROOT = BENCH.parent
TASKS = BENCH / "tasks"
VENDORED_ZONTAN_LIBRARY = "zontan-library"
ZONTAN_BIN = ROOT / "bin" / "zontan"
SPEC = ROOT / "SPEC.md"
PYSUB_SPEC = BENCH / "ablations" / "pysub.md"
FEEDBACK_LIMIT = 8000
IMPORTED_MODULE_HAS_ERRORS = "E0207"
TEST_TIMEOUT_SECONDS = 60
MODEL_TIERS = ("small", "mid", "large", "top")
FENCED_BLOCK = re.compile(r"```[^\n`]*\n(.*?)```", re.S)
USAGE_FIELDS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens",
                "thinking_tokens")


@dataclass
class Grade:
    passed: bool
    stage: str
    feedback: str


@dataclass
class Turn:
    text: str
    content: object
    usage: dict
    stop_reason: str
    thinking: str = ""


Agent = Callable[[str, list], Turn]


def truncate(text: str) -> str:
    if len(text) <= FEEDBACK_LIMIT:
        return text
    return text[:FEEDBACK_LIMIT] + f"\n... ({len(text) - FEEDBACK_LIMIT} more characters truncated)"


def run_in(workdir: Path, command: list) -> Optional[subprocess.CompletedProcess]:
    try:
        return subprocess.run(
            [str(part) for part in command],
            cwd=workdir,
            capture_output=True,
            text=True,
            timeout=TEST_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return None


def timed_out() -> Grade:
    return Grade(False, "timeout", f"The hidden tests did not finish within {TEST_TIMEOUT_SECONDS} seconds.")


def fixture_section(task: Path) -> str:
    fixtures = task / "fixtures"
    if not fixtures.is_dir():
        return ""
    parts = ["\n\n## Fixture files\n\nThe tests run with these files present, relative to the working directory:\n"]
    for path in sorted(p for p in fixtures.rglob("*") if p.is_file()):
        parts.append(f"\n`{path.relative_to(task).as_posix()}`:\n\n```\n{path.read_text()}```\n")
    return "".join(parts)


def starter_section(language, task: Path) -> str:
    starter = task / language.starter_file
    if not starter.is_file():
        return ""
    return (
        f"\n\n## Existing code\n\nThis is the current `{language.solution_file(task)}`; change it as described above:"
        f"\n\n```\n{starter.read_text()}```\n"
    )


def is_project(task: Path) -> bool:
    return (task / "starter-py").is_dir()


def project_files(directory: Path) -> dict:
    return {path.name: path.read_text() for path in sorted(directory.iterdir()) if path.is_file()}


def changed_files(language, task: Path, directory: Path) -> dict:
    starter = project_files(task / f"starter-{language.suffix}")
    return {name: text for name, text in project_files(directory).items()
            if name.endswith(f".{language.suffix}") and starter.get(name) != text}


def module_listing(language, task: Path) -> str:
    starter = task / f"starter-{language.suffix}"
    rows = [f"- `{path.name}` ({len(path.read_text().splitlines())} lines)"
            for path in sorted(starter.iterdir()) if path.is_file()]
    return "\n\n## Modules\n\n" + "\n".join(rows) + "\n"


def is_program(task: Path) -> bool:
    return blackbox.is_program(task)


def build_failure(stage: str, command: list, result: Optional[subprocess.CompletedProcess]) -> Optional[Grade]:
    if result is None:
        return timed_out()
    if result.returncode == 0:
        return None
    shown = " ".join(str(part) for part in command)
    return Grade(False, stage, f"`{shown}` reported:\n{result.stdout}{result.stderr}")


def grade_program(language, task: Path, files: dict) -> Grade:
    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        write_files(workdir, files)
        stage_vendored(task, workdir)
        for name in ("go.mod", "go.sum"):
            if (task / name).is_file():
                shutil.copy(task / name, workdir / name)
        failure, command = language.program_command(workdir, getattr(blackbox.load_cases(task), "POLICY", None))
        if failure:
            return failure
        tests = workdir / "tests"
        tests.mkdir()
        failures = blackbox.grade(task, command, tests)
        if not failures:
            return Grade(True, "passed", "")
        return Grade(False, "tests", blackbox.failure_report(failures))


def stage_workdir(task: Path, workdir: Path) -> None:
    if (task / "fixtures").is_dir():
        shutil.copytree(task / "fixtures", workdir / "fixtures")
    if (task / "library").is_dir():
        shutil.copytree(task / "library", workdir, dirs_exist_ok=True)
    stage_vendored(task, workdir)


def stage_vendored(task: Path, workdir: Path) -> None:
    if (task / VENDORED_ZONTAN_LIBRARY).is_dir():
        shutil.copytree(task / VENDORED_ZONTAN_LIBRARY, workdir, dirs_exist_ok=True)


def is_zontan_only(task: Path) -> bool:
    return (task / "library").is_dir()


def write_files(workdir: Path, files: dict) -> None:
    for name, text in files.items():
        (workdir / name).write_text(text)


def check_draft(language, task: Path, code: str) -> tuple:
    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        stage_workdir(task, workdir)
        (workdir / language.solution_file(task)).write_text(code)
        result = run_in(workdir, language.check_command(task))
    return check_verdict(result)


def check_verdict(result: Optional[subprocess.CompletedProcess]) -> tuple:
    if result is None:
        return False, "The checker timed out."
    if result.returncode == 0:
        return True, "No problems found."
    return False, f"{result.stdout}{result.stderr}"


def check_project(language, directory: Path) -> tuple:
    reports = []
    for path in sorted(directory.glob(f"*.{language.suffix}")):
        clean, report = check_verdict(run_in(directory, language.check_file_command(path.name)))
        report = "" if clean else language.own_diagnostics(report).rstrip()
        if report:
            reports.append(report)
    if not reports:
        return True, "No problems found."
    return False, "\n".join(reports)


class ZontanLanguage:
    name = "zontan"
    interface = "Zontan"
    suffix = "zt"
    starter_file = "starter.zt"
    checker = "`zontan check --json`, the Zontan type and effect checker"

    program_build = "`zontan build main.zt -o prog`"

    def __init__(self, spec: Path = SPEC, spec_in_file: bool = False, docs: str = "core", doc_tool: bool = False):
        self.spec = spec
        self.spec_in_file = spec_in_file
        self.docs = docs
        self.doc_tool = doc_tool

    def solution_file(self, task: Path) -> str:
        return f"{self.module(task)}.zt"

    def program_command(self, workdir: Path, policy: Optional[list] = None) -> tuple:
        check = [ZONTAN_BIN, "check", "main.zt", "--json"]
        failure = build_failure("check", check, run_in(workdir, check))
        if failure:
            return failure, []
        if policy:
            return None, [ZONTAN_BIN, "run", *policy, workdir / "main.zt"]
        build = [ZONTAN_BIN, "build", "main.zt", "-o", "prog"]
        failure = build_failure("build", build, run_in(workdir, build))
        return failure, [workdir / "prog"]

    def module(self, task: Path) -> str:
        if is_project(task):
            return re.search(r"^import (\w+)", (task / "tests.zt").read_text(), re.M).group(1)
        header = (task / "reference.zt").read_text().splitlines()[0]
        return header.removeprefix("module ").strip()

    def check_command(self, task: Path) -> list:
        return self.check_file_command(self.solution_file(task))

    def check_file_command(self, name: str) -> list:
        return [ZONTAN_BIN, "check", name, "--json"]

    def own_diagnostics(self, report: str) -> str:
        try:
            parsed = json.loads(report)
        except json.JSONDecodeError:
            return report
        parsed["diagnostics"] = [d for d in parsed["diagnostics"] if d["code"] != IMPORTED_MODULE_HAS_ERRORS]
        return json.dumps(parsed) if parsed["diagnostics"] else ""

    def system_prompt(self) -> str:
        if self.docs == "tool":
            return ("You write programs in Zontan, a programming language. Its documentation comes from the `doc` "
                    "tool: call it with no topic for the list of topics, and read `spec` first. Use only what the "
                    "documentation defines.")
        if self.docs == "all":
            documentation = subprocess.run([ZONTAN_BIN, "doc", "all"], capture_output=True, text=True,
                                           check=True).stdout
            return ("You write programs in Zontan, a programming language whose complete documentation follows. "
                    "Use only what the documentation defines.\n\n" + documentation)
        doc_hint = (" The `doc` tool prints `zontan doc <topic>`; call it with no topic for the list."
                    if self.doc_tool else "")
        if self.spec_in_file:
            return (
                "You write programs in Zontan, a programming language whose specification is the file "
                f"`{self.spec.name}` in the current directory. Read what you need with your tools and use only "
                "what it defines." + doc_hint
            )
        return (
            "You write programs in Zontan, a programming language whose specification follows. "
            "Use only what the specification defines." + doc_hint + "\n\n" + self.spec.read_text()
        )

    def grade(self, task: Path, files: dict) -> Grade:
        if is_program(task):
            return grade_program(self, task, files)
        module = self.module(task)
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            stage_workdir(task, workdir)
            write_files(workdir, files)
            shutil.copy(task / "tests.zt", workdir / f"{module}_test.zt")
            check = run_in(workdir, self.check_command(task))
            if check is None:
                return timed_out()
            if check.returncode != 0:
                return Grade(False, "check", f"`zontan check {module}.zt --json` reported:\n{check.stdout}{check.stderr}")
            test = run_in(workdir, [ZONTAN_BIN, "test", f"{module}_test.zt", "--json"])
            if test is None:
                return timed_out()
            return self.grade_test_report(test)

    def grade_test_report(self, test: subprocess.CompletedProcess) -> Grade:
        try:
            report = json.loads(test.stdout)
        except json.JSONDecodeError:
            return Grade(False, "crash", f"The test run crashed:\n{test.stdout}{test.stderr}")
        if "diagnostics" in report:
            return Grade(False, "check", f"The hidden tests do not type-check against your module:\n{test.stdout}")
        if report["ok"] and test.returncode == 0:
            return Grade(True, "passed", "")
        failures = [entry for entry in report["tests"] if not entry["ok"]]
        summary = {"passed": report["passed"], "failed": report["failed"], "failures": failures}
        return Grade(False, "tests", f"`zontan test --json` reported:\n{json.dumps(summary)}\n{test.stderr}")


class PythonLanguage:
    name = "python"
    interface = "Python"
    suffix = "py"
    starter_file = "starter.py"
    checker = "`python -m py_compile`"

    def __init__(self, spec: Optional[Path] = None):
        self.spec = spec

    program_build = "`python3 main.py <args>`"

    def solution_file(self, task: Path) -> str:
        return "main.py" if is_program(task) else "solution.py"

    def program_command(self, workdir: Path, policy: Optional[list] = None) -> tuple:
        check = [sys.executable, "-m", "py_compile", "main.py"]
        failure = build_failure("check", check, run_in(workdir, check))
        return failure, [sys.executable, workdir / "main.py"]

    def check_command(self, task: Path) -> list:
        return self.check_file_command(self.solution_file(task))

    def check_file_command(self, name: str) -> list:
        return [sys.executable, "-m", "py_compile", name]

    def own_diagnostics(self, report: str) -> str:
        return report

    def system_prompt(self) -> str:
        version = f"{sys.version_info.major}.{sys.version_info.minor}"
        prompt = f"You write programs in Python {version}, using only the standard library."
        if self.spec is None:
            return prompt
        return prompt + " A reference of the parts of Python you may need follows.\n\n" + self.spec.read_text()

    def grade(self, task: Path, files: dict) -> Grade:
        if is_program(task):
            return grade_program(self, task, files)
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            stage_workdir(task, workdir)
            write_files(workdir, files)
            shutil.copy(task / "test_solution.py", workdir / "test_solution.py")
            command = [sys.executable, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider", "test_solution.py"]
            result = run_in(workdir, command)
            if result is None:
                return timed_out()
            if result.returncode == 0:
                return Grade(True, "passed", "")
            stage = "tests" if result.returncode == 1 else "check"
            return Grade(False, stage, f"`pytest` reported:\n{result.stdout}{result.stderr}")


class PysubLanguage(PythonLanguage):
    name = "pysub"

    def __init__(self, spec: Path = PYSUB_SPEC):
        self.spec = spec

    def system_prompt(self) -> str:
        return (
            "You write programs in pysub, a strict subset of Python whose complete rules follow. "
            "Follow every rule.\n\n" + self.spec.read_text()
        )


class GoLanguage:
    name = "go"
    interface = "Go"
    suffix = "go"
    starter_file = "starter.go"
    checker = "`go vet`"
    program_build = "`go build -o prog main.go`"
    spec = None

    def solution_file(self, task: Path) -> str:
        return "main.go"

    def check_command(self, task: Path) -> list:
        return self.check_file_command(self.solution_file(task))

    def check_file_command(self, name: str) -> list:
        return ["go", "vet", name]

    def own_diagnostics(self, report: str) -> str:
        return report

    def system_prompt(self) -> str:
        return "You write programs in Go 1.26, using only the standard library."

    def program_command(self, workdir: Path, policy: Optional[list] = None) -> tuple:
        build = ["go", "build", "-o", "prog", "main.go"]
        failure = build_failure("check", build, run_in(workdir, build))
        return failure, [workdir / "prog"]

    def grade(self, task: Path, files: dict) -> Grade:
        if not is_program(task):
            raise RuntimeError("Go supports only program tasks")
        return grade_program(self, task, files)


class DenoLanguage:
    name = "typescript"
    interface = "TypeScript"
    suffix = "ts"
    starter_file = "starter.ts"
    checker = "`deno check main.ts`"
    program_build = "`deno run <grants> main.ts`"
    spec = None

    def solution_file(self, task: Path) -> str:
        return "main.ts"

    def check_command(self, task: Path) -> list:
        return self.check_file_command(self.solution_file(task))

    def check_file_command(self, name: str) -> list:
        return ["deno", "check", name]

    def own_diagnostics(self, report: str) -> str:
        return report

    def system_prompt(self) -> str:
        return "You write programs in TypeScript, running under Deno 2, using only the Deno and web standard APIs."

    def program_command(self, workdir: Path, policy: Optional[list] = None) -> tuple:
        check = self.check_command(workdir)
        failure = build_failure("check", check, run_in(workdir, check))
        if failure:
            return failure, []
        return None, ["deno", "run", "-q", "--no-prompt", *(policy or []), workdir / "main.ts"]

    def grade(self, task: Path, files: dict) -> Grade:
        if not is_program(task):
            raise RuntimeError("DenoLanguage supports only program tasks")
        return grade_program(self, task, files)


LANGUAGES = {language.name: language
             for language in (ZontanLanguage(), PythonLanguage(), PysubLanguage(), GoLanguage(), DenoLanguage())}


def first_prompt(language, task: Path, check_tool: bool = False, draft_first: bool = False,
                 check_first: bool = False) -> str:
    if is_project(task):
        return project_prompt(language, task, check_tool, draft_first)
    if is_program(task):
        return program_prompt(language, task, check_tool, draft_first, check_first)
    file_name = language.solution_file(task)
    return (
        f"{(task / 'task.md').read_text()}{fixture_section(task)}{starter_section(language, task)}\n\n"
        f"Write the complete file `{file_name}` in {language.name}, following the {language.interface} interface above. "
        "Hidden tests will be run against it and they cover the behaviour, so do not write tests of your own. "
        f"{check_tool_hint(language) if check_tool else ''}"
        f"{draft_first_hint(check_tool) if draft_first else ''}"
        f"{CHECK_FIRST if check_tool and check_first else ''}"
        "Reply with the whole file in one fenced code block; "
        "if your reply has several, the last one is used."
    )


def program_prompt(language, task: Path, check_tool: bool, draft_first: bool, check_first: bool) -> str:
    file_name = language.solution_file(task)
    run = {"py": "`python3 main.py <args>`", "ts": "`deno run <grants> main.ts <args>`"}.get(language.suffix,
                                                                                            "`prog <args>`")
    build = "" if language.suffix in ("py", "ts") else f"with {language.program_build} and "
    return (
        f"{(task / 'task.md').read_text()}\n\n"
        f"Write the complete program `{file_name}` in {language.name}. The hidden tests build it {build}run it as "
        f"{run} from a directory holding the test's files; they cover the behaviour, so do not write tests of your "
        f"own. {check_tool_hint(language) if check_tool else ''}"
        f"{draft_first_hint(check_tool) if draft_first else ''}"
        f"{CHECK_FIRST if check_tool and check_first else ''}"
        "Reply with the whole file in one fenced code block; if your reply has several, the last one is used."
    )


DRAFT_FIRST_WITH_TOOL = ("Write a first draft quickly and let the checker find syntax, type, effect and pattern "
                         "mistakes instead of verifying them by hand; fix what it reports and check again. ")
CHECK_FIRST = ("Call `check` on your first draft as soon as it is written, before you review it yourself; spend "
               "your own review only on behaviour the checker cannot see. ")
DRAFT_FIRST_WITHOUT_TOOL = ("Write quickly and let the grader find syntax, type, effect and pattern mistakes instead "
                            "of verifying them by hand: a failed attempt comes back with the checker's report and you "
                            "may try again. ")


def project_prompt(language, task: Path, check_tool: bool, draft_first: bool) -> str:
    entry = language.solution_file(task)
    check = (f"The `check` tool runs {language.checker} on every file of the project and returns its report "
             "(it runs no tests); use it as often as you like. ") if check_tool else ""
    draft = PROJECT_DRAFT_FIRST if check_tool and draft_first else ""
    return (
        f"{(task / 'task.md').read_text()}{module_listing(language, task)}\n"
        f"The project is the {language.name} code in the current directory; read and edit its files with your tools, "
        f"following the {language.interface} interface above. Hidden tests will be run against `{entry}` and they "
        "cover the behaviour, so do not write tests of your own. "
        f"{check}{draft}"
        "When the change is complete, reply with one sentence saying so."
    )


PROJECT_DRAFT_FIRST = ("Make the change quickly and let the checker find syntax, type, effect and pattern mistakes "
                       "instead of verifying them by hand; fix what it reports and check again. ")


def check_tool_hint(language) -> str:
    return (
        f"The `check` tool runs {language.checker} on a draft of the whole file and returns its report "
        "(it runs no tests); use it as often as you like before you reply. "
    )


def draft_first_hint(check_tool: bool) -> str:
    return DRAFT_FIRST_WITH_TOOL if check_tool else DRAFT_FIRST_WITHOUT_TOOL


def retry_prompt(grade: Grade, project: bool = False) -> str:
    ask = ("Fix the files, then reply with one sentence saying so." if project
           else "Reply with the complete corrected file in one fenced code block.")
    return f"That attempt failed at the {grade.stage} stage.\n\n{truncate(grade.feedback)}\n\n{ask}"


NO_CODE = Grade(False, "no_code", "Your reply contained no fenced code block.")


def extract_code(text: str) -> Optional[str]:
    blocks = FENCED_BLOCK.findall(text)
    return blocks[-1] if blocks else None


def run_episode(agent: Agent, language, task: Path, max_iterations: int, check_tool: bool = False,
                draft_first: bool = False, check_first: bool = False,
                prompt: Optional[str] = None) -> dict:
    system = language.system_prompt()
    project = is_project(task)
    prompt = prompt or first_prompt(language, task, check_tool, draft_first, check_first)
    messages = [{"role": "user", "content": prompt}]
    usage = Counter()
    attempts = []
    agent_seconds = 0.0
    started = time.monotonic()
    stop_reason = ""
    for iteration in range(1, max_iterations + 1):
        call_started = time.monotonic()
        turn = agent(system, messages)
        agent_seconds += time.monotonic() - call_started
        usage.update(turn.usage)
        stop_reason = turn.stop_reason
        messages.append({"role": "assistant", "content": turn.content})
        if stop_reason == "refusal":
            break
        if project:
            grade = language.grade(task, project_files(agent.project))
            attempts.append({"files": changed_files(language, task, agent.project), "stage": grade.stage,
                             "feedback": grade.feedback})
        else:
            code = extract_code(turn.text)
            grade = NO_CODE if code is None else language.grade(task, {language.solution_file(task): code})
            attempts.append({"code": code, "stage": grade.stage, "feedback": grade.feedback})
        if turn.thinking:
            attempts[-1]["thinking"] = turn.thinking
        if grade.passed:
            break
        messages.append({"role": "user", "content": retry_prompt(grade, project)})
    return {
        "passed": bool(attempts) and attempts[-1]["stage"] == "passed",
        "iterations": len(attempts),
        "stages": [attempt["stage"] for attempt in attempts],
        "usage": {name: usage[name] for name in USAGE_FIELDS},
        "agent_seconds": round(agent_seconds, 2),
        "wall_seconds": round(time.monotonic() - started, 2),
        "stop_reason": stop_reason,
        "attempts": attempts,
    }


PROJECT_TOOLS = "Read,Edit,Write,Glob,Grep"
SPEC_TOOLS = "Read,Glob,Grep"


class CliAgent:
    def __init__(self, model: str, effort: str, checker: Optional[tuple] = None, project: Optional[tuple] = None,
                 spec_file: Optional[Path] = None, doc_tool: bool = False):
        self.model = model
        self.effort = effort
        self.workdir = Path(tempfile.mkdtemp(prefix="zontan-bench-"))
        self.session_id = None
        self.check_log = self.workdir / "check-calls.jsonl"
        self.doc_log = self.workdir / "doc-calls.jsonl" if doc_tool else None
        self.project = None
        self.tool_calls = []
        self.cwd = self.workdir
        self.tools = ""
        if spec_file:
            self.cwd = self.workdir / "docs"
            self.cwd.mkdir()
            shutil.copy(spec_file, self.cwd / spec_file.name)
            self.tools = SPEC_TOOLS
        if project:
            self.tools = PROJECT_TOOLS
            language, task = project
            self.project = self.workdir / "project"
            shutil.copytree(task / f"starter-{language.suffix}", self.project)
            self.cwd = self.project
        self.tool_flags = self.check_tool_flags(*checker) if checker else []

    def check_tool_flags(self, language_name: str, task: Path) -> list:
        doc_args = ["--doc-log", str(self.doc_log)] if self.doc_log else []
        args = [str(BENCH / "check_tool.py"), *doc_args, language_name, str(task), str(self.check_log)]
        if self.project:
            args.append(str(self.project))
        server = {"command": sys.executable, "args": args}
        config = self.workdir / "mcp.json"
        config.write_text(json.dumps({"mcpServers": {"checker": server}}))
        allowed = "mcp__checker__check,mcp__checker__doc" if self.doc_log else "mcp__checker__check"
        return ["--mcp-config", str(config), "--allowedTools", allowed]

    def tools_flags(self) -> list:
        if not self.tools:
            return ["--tools", "", *self.tool_flags]
        allowed = self.tools + ("," + self.tool_flags[-1] if self.tool_flags else "")
        return ["--tools", self.tools, *self.tool_flags[:-2], "--allowedTools", allowed]

    def check_results(self) -> list:
        if not self.check_log.is_file():
            return []
        return [json.loads(line)["clean"] for line in self.check_log.read_text().splitlines()]

    def doc_calls(self) -> list:
        if not self.doc_log or not self.doc_log.is_file():
            return []
        return [json.loads(line)["topic"] for line in self.doc_log.read_text().splitlines()]

    def check_reports(self) -> list:
        if not self.check_log.is_file():
            return []
        calls = [json.loads(line) for line in self.check_log.read_text().splitlines()]
        return [call["report"] for call in calls if not call["clean"]]

    def __call__(self, system: str, messages: list) -> Turn:
        system_file = self.workdir / "system.md"
        system_file.write_text(system)
        command = [*agent_command(), "-p", *self.tools_flags(), "--setting-sources", "", "--strict-mcp-config",
                   "--model", model_id(self.model), "--effort", self.effort,
                   "--system-prompt-file", str(system_file), "--output-format", "stream-json", "--verbose",
                   "--thinking-display", "summarized"]
        if self.session_id:
            command += ["--resume", self.session_id]
        result = subprocess.run(command, cwd=self.cwd, input=messages[-1]["content"],
                                capture_output=True, text=True)
        events = stream_events(result.stdout)
        replies = [event for event in events if event.get("type") == "result"]
        if not replies:
            raise RuntimeError(f"agent CLI failed: {result.stdout[-2000:]}{result.stderr}")
        reply = replies[-1]
        self.tool_calls += tool_uses(events)
        if reply.get("is_error"):
            raise RuntimeError(f"agent CLI failed: {reply.get('result')}")
        self.session_id = reply["session_id"]
        usage = {name: reply["usage"].get(name, 0) or 0 for name in USAGE_FIELDS}
        usage["thinking_tokens"] = (reply["usage"].get("output_tokens_details") or {}).get("thinking_tokens", 0) or 0
        text = reply.get("result") or ""
        return Turn(text, text, usage, reply.get("stop_reason") or "", thinking_text(events))


def agent_command() -> list:
    command = shlex.split(os.environ.get("ZT_AGENT", ""))
    if not command:
        raise SystemExit("set ZT_AGENT to the agent CLI command (bench/README.md, Agents)")
    return command


def model_id(tier: str) -> str:
    return os.environ.get(f"ZT_MODEL_{tier.upper()}", tier)


def stream_events(stdout: str) -> list:
    events = []
    for line in stdout.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def thinking_text(events: list) -> str:
    return "\n".join(block["thinking"] for event in events if event.get("type") == "assistant"
                     for block in event["message"].get("content") or []
                     if block.get("type") == "thinking" and block.get("thinking"))


TOOL_TARGET_FIELDS = ("file_path", "pattern", "path")


def tool_uses(events: list) -> list:
    calls = []
    for event in events:
        if event.get("type") != "assistant":
            continue
        for block in event["message"].get("content") or []:
            if block.get("type") != "tool_use":
                continue
            target = next((str(block["input"][field]) for field in TOOL_TARGET_FIELDS if field in block["input"]), "")
            calls.append({"tool": block["name"], "target": Path(target).name if "/" in target else target})
    return calls


def select_tasks(filters: list) -> list:
    tasks = sorted(path for path in TASKS.iterdir() if path.is_dir())
    if not filters:
        return tasks
    return [task for task in tasks if any(fragment in task.name for fragment in filters)]


def build_lang() -> None:
    subprocess.run([ZONTAN_BIN], capture_output=True)


def run_benchmark(args) -> Path:
    spec = Path(args.spec).resolve()
    pysub_spec = Path(args.pysub_spec).resolve()
    doc_tool = args.check_tool and args.docs != "all"
    zontan = ZontanLanguage(spec, args.spec_in_file, args.docs, doc_tool)
    variants = {"zontan": zontan, "pysub": PysubLanguage(pysub_spec)}
    if args.python_spec:
        variants["python"] = PythonLanguage(Path(args.python_spec).resolve())
    languages = [variants.get(name) or LANGUAGES[name] for name in args.languages]
    if "zontan" in args.languages:
        build_lang()
    library_tasks = [task.name for task in select_tasks(args.tasks) if not is_program(task)]
    if "go" in args.languages and library_tasks:
        raise SystemExit(f"Go supports only program tasks; not: {', '.join(library_tasks)}")
    jobs = [
        (run_index, task, language)
        for run_index in range(args.runs)
        for task in select_tasks(args.tasks)
        for language in languages
        if language.name == "zontan" or not is_zontan_only(task)
    ]
    out = Path(args.out) if args.out else default_results_path(args.model)
    out.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    def run_job(job) -> None:
        run_index, task, language = job
        record = {"task": task.name, "language": language.name, "run": run_index, "agent": "cli",
                  "model": args.model, "effort": args.effort, "max_iterations": args.max_iterations}
        if language.name in variants:
            record["spec"] = spec_label(language.spec)
        if args.spec_in_file and language.name == "zontan":
            record["spec_in_file"] = True
        if language.name == "zontan":
            record["docs"] = args.docs
        if args.draft_first:
            record["draft_first"] = True
        if args.check_first:
            record["check_first"] = True
        try:
            project = (language, task) if is_project(task) else None
            spec_file = (spec,) if getattr(language, "spec_in_file", False) else ()
            if args.check_tool:
                agent = CliAgent(args.model, args.effort, (language.name, task), project, *spec_file,
                                   doc_tool=getattr(language, "doc_tool", False))
                record["check_tool"] = True
                record.update(run_episode(agent, language, task, args.max_iterations, True, args.draft_first,
                                          args.check_first))
                record["check_calls"] = agent.check_results()
                record["check_reports"] = agent.check_reports()
                if agent.doc_log:
                    record["doc_calls"] = agent.doc_calls()
                if project:
                    record["tool_calls"] = agent.tool_calls
            else:
                agent = CliAgent(args.model, args.effort, None, project, *spec_file) if project or spec_file \
                    else CliAgent(args.model, args.effort)
                record.update(run_episode(agent, language, task, args.max_iterations, False, args.draft_first))
        except Exception as error:
            record["error"] = f"{type(error).__name__}: {error}"
        with lock:
            with out.open("a") as sink:
                sink.write(json.dumps(record) + "\n")
            print(progress_line(record), flush=True)

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(run_job, jobs))
    return out


def spec_label(spec: Path) -> str:
    try:
        return spec.relative_to(ROOT).as_posix()
    except ValueError:
        return str(spec)


def default_results_path(model: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return BENCH / "results" / f"{stamp}-{model}.jsonl"


def progress_line(record: dict) -> str:
    label = f"{record['task']} {record['language']} run {record['run']}"
    if "error" in record:
        return f"ERROR {label}: {record['error']}"
    verdict = "pass" if record["passed"] else "FAIL"
    return f"{verdict} {label}: {record['iterations']} iteration(s), stages {record['stages']}"


def mean(values: list) -> float:
    return sum(values) / len(values) if values else float("nan")


def total_input(record: dict) -> int:
    usage = record["usage"]
    return usage["input_tokens"] + usage["cache_creation_input_tokens"] + usage["cache_read_input_tokens"]


def fresh_input(record: dict) -> int:
    usage = record["usage"]
    return usage["input_tokens"] + usage["cache_creation_input_tokens"]


def first_attempt_passes(records: list) -> int:
    return sum(1 for record in records if record.get("stages", [])[:1] == ["passed"])


def output_per_pass(finished: list, passed: list) -> str:
    if not passed:
        return "-"
    return f"{sum(r['usage']['output_tokens'] for r in finished) / len(passed):.0f}"


def mean_thinking(records: list) -> str:
    measured = [r["usage"]["thinking_tokens"] for r in records if "thinking_tokens" in r["usage"]]
    return f"{mean(measured):.0f}" if measured else "-"


def mean_check_calls(records: list) -> str:
    counted = [len(r["check_calls"]) for r in records if "check_calls" in r]
    return f"{mean(counted):.1f}" if counted else "-"


def mean_doc_calls(records: list) -> str:
    counted = [len(r["doc_calls"]) for r in records if "doc_calls" in r]
    return f"{mean(counted):.1f}" if counted else "-"


def summary_row(label: str, records: list) -> str:
    finished = [record for record in records if "error" not in record]
    passed = [record for record in finished if record["passed"]]
    errors = len(records) - len(finished)
    cells = [
        label,
        f"{len(passed)}/{len(finished)}" + (f" (+{errors} err)" if errors else ""),
        f"{mean([r['iterations'] for r in passed]):.2f}",
        f"{mean([total_input(r) for r in finished]):.0f}",
        f"{mean([r['usage']['output_tokens'] for r in finished]):.0f}",
        mean_thinking(finished),
        f"{mean([r['wall_seconds'] for r in finished]):.1f}",
        mean_check_calls(finished),
        f"{first_attempt_passes(finished)}/{len(finished)}",
        f"{mean([fresh_input(r) for r in finished]):.0f}",
        f"{mean([r['usage']['cache_read_input_tokens'] for r in finished]):.0f}",
        output_per_pass(finished, passed),
        mean_doc_calls(finished),
    ]
    return "| " + " | ".join(cells) + " |"


def summarize(path: Path) -> str:
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    groups = defaultdict(list)
    for record in records:
        groups[(record["task"], record["language"])].append(record)
        groups[("ALL", record["language"])].append(record)
    lines = [
        "| task / language | passed | iterations (passed) | input tokens | output tokens | of which thinking | wall s "
        "| check calls | first attempt | fresh input | cache read | output per pass | doc calls |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for (task, language) in sorted(groups, key=lambda key: (key[0] == "ALL", key)):
        lines.append(summary_row(f"{task} {language}", groups[(task, language)]))
    return "\n".join(lines)


def parse_args(argv: list):
    parser = argparse.ArgumentParser(description="Measure an agent writing Zontan against the same agent writing Python.")
    parser.add_argument("--languages", nargs="+", choices=sorted(LANGUAGES), default=["zontan", "python"])
    parser.add_argument("--tasks", nargs="*", default=[], help="substrings of task directory names; default all")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--max-iterations", type=int, default=5)
    parser.add_argument("--model", default="large", choices=MODEL_TIERS,
                        help="model tier; ZT_MODEL_<TIER> gives the agent CLI's model id")
    parser.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--spec", default=str(SPEC), help="specification given to Zontan agents, for ablations")
    parser.add_argument("--pysub-spec", default=str(PYSUB_SPEC), help="rules given to pysub agents, for ablations")
    parser.add_argument("--python-spec", help="reference given to python agents, to control for prompt length")
    parser.add_argument("--check-tool", action=argparse.BooleanOptionalAction, default=True,
                        help="give the agent a `check` tool that runs the language's checker on a draft")
    parser.add_argument("--draft-first", action=argparse.BooleanOptionalAction, default=True,
                        help="tell the agent to write quickly and leave mechanical mistakes to the checker")
    parser.add_argument("--spec-in-file", action="store_true",
                        help="Zontan agents get SPEC.md as a file to read with tools instead of in the system prompt")
    parser.add_argument("--docs", choices=["core", "all", "tool"], default="core",
                        help="Zontan documentation: core = SPEC.md in the prompt plus a `doc` tool, all = every "
                             "`zontan doc` topic in the prompt, tool = only the `doc` tool (a fresh sandbox)")
    parser.add_argument("--check-first", action="store_true",
                        help="also ask the agent to check its first draft before reviewing it")
    parser.add_argument("--out", help="JSON lines file to append to")
    parser.add_argument("--summary", help="print the summary of an existing results file and exit")
    args = parser.parse_args(argv)
    if args.docs == "tool" and not args.check_tool:
        parser.error("--docs tool needs the check tool's server, which also serves `doc`")
    return args


def main(argv: list) -> int:
    args = parse_args(argv)
    path = Path(args.summary) if args.summary else run_benchmark(args)
    print(f"\n{path}\n")
    print(summarize(path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
