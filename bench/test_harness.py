import io
import json
import shutil
import subprocess
import sys

import pytest

import blackbox
import check_tool
import harness
import understand

ZERO_USAGE = {name: 0 for name in harness.USAGE_FIELDS}


def scripted_agent(replies):
    remaining = list(replies)

    def agent(system, messages):
        text = remaining.pop(0)
        return harness.Turn(text, text, dict(ZERO_USAGE, output_tokens=1), "end_turn")

    return agent


def fenced(code):
    return f"Here it is.\n\n```\n{code}```\n"


def reference(task, language):
    suffix = {"zontan": "zt", "go": "go"}.get(language.name, "py")
    return (task / f"reference.{suffix}").read_text()


def project_agent(task, language, version, workdir, replies):
    agent = scripted_agent(replies)
    agent.project = workdir / f"{language.name}-{version}"
    shutil.copytree(task / f"{version}-{language.suffix}", agent.project)
    return agent


def test_every_reference_passes_on_the_first_attempt(tmp_path):
    harness.build_lang()
    for task in harness.select_tasks([]):
        if harness.is_understand(task):
            continue
        if harness.is_program(task) and blackbox.missing_requirements(task):
            continue
        for language in harness.LANGUAGES.values():
            if language.name == "go" and not harness.is_program(task):
                continue
            if language.name != "zontan" and harness.is_zontan_only(task):
                continue
            if harness.is_project(task):
                agent = project_agent(task, language, "reference", tmp_path / task.name, ["Done."])
            else:
                agent = scripted_agent([fenced(reference(task, language))])
            record = harness.run_episode(agent, language, task, 3)
            assert record["stages"] == ["passed"], (task.name, language.name, record["attempts"])


@pytest.mark.parametrize("language_name", ["zontan", "python"])
def test_project_starters_fail_and_report_only_changed_files(tmp_path, language_name):
    harness.build_lang()
    task = harness.select_tasks(["018"])[0]
    language = harness.LANGUAGES[language_name]
    agent = project_agent(task, language, "starter", tmp_path, ["Done.", "Done again."])
    record = harness.run_episode(agent, language, task, 2)
    assert record["stages"] == ["tests", "tests"]
    assert record["attempts"][0]["files"] == {}


def test_project_check_reports_every_missing_arm_once(tmp_path):
    harness.build_lang()
    task = harness.select_tasks(["018"])[0]
    project = tmp_path / "project"
    shutil.copytree(task / "starter-zt", project)
    nodes = project / "nodes.zt"
    call = "    Call { name: Str, args: List[Expr], pos: Pos },\n"
    nodes.write_text(nodes.read_text().replace(call, call + "    Cond { c: Expr, a: Expr, b: Expr },\n"))
    clean, report = harness.check_project(harness.LANGUAGES["zontan"], project)
    assert not clean
    assert report.count("E0239") == 12 and "E0207" not in report


def test_project_prompt_lists_modules_and_tools(tmp_path):
    task = harness.select_tasks(["018"])[0]
    prompt = harness.first_prompt(harness.LANGUAGES["python"], task, True, True)
    assert "- `parsing.py` (" in prompt and "`solution.py`" in prompt and "```" not in prompt.split("## Modules")[1]
    assert harness.PROJECT_DRAFT_FIRST in prompt and "every file of the project" in prompt
    agent = harness.CliAgent("model", "low", ("zontan", task), (harness.LANGUAGES["zontan"], task))
    assert (agent.cwd / "mini.zt").is_file()
    flags = agent.tools_flags()
    assert flags[:2] == ["--tools", harness.PROJECT_TOOLS]
    assert flags[-1] == harness.PROJECT_TOOLS + ",mcp__checker__check"


def test_failures_are_fed_back_until_the_agent_fixes_them():
    harness.build_lang()
    task = harness.select_tasks(["002"])[0]
    zontan = harness.LANGUAGES["zontan"]
    good = reference(task, zontan)
    wrong_result = good.replace("TooManyDecimals)", "InvalidFormat)", 1)
    agent = scripted_agent(["no code here", fenced("module parse_money\n\npub fn f() -> Int { \"a\" }\n"),
                            fenced(wrong_result), fenced(good)])
    record = harness.run_episode(agent, zontan, task, 5)
    assert record["stages"] == ["no_code", "check", "tests", "passed"]
    assert "E02" in record["attempts"][1]["feedback"]
    assert "too many decimals" in record["attempts"][2]["feedback"]
    assert record["usage"]["output_tokens"] == 4


def test_python_failures_show_the_failing_assertion():
    task = harness.select_tasks(["002"])[0]
    python = harness.LANGUAGES["python"]
    agent = scripted_agent([fenced("def parse_cents(text):\n    return 0\n")])
    record = harness.run_episode(agent, python, task, 1)
    assert record["stages"] == ["check"]
    assert "MoneyError" in record["attempts"][0]["feedback"]


def test_summary_counts_passes_per_language():
    records = [
        {"task": "t", "language": "zontan", "passed": True, "iterations": 2, "wall_seconds": 1.0,
         "usage": dict(ZERO_USAGE, input_tokens=10, output_tokens=5, thinking_tokens=3)},
        {"task": "t", "language": "zontan", "error": "boom"},
    ]
    rows = [harness.summary_row("t zontan", records)]
    assert rows[0].startswith("| t zontan | 1/1 (+1 err) | 2.00 | 10 | 5 | 3 |")


def test_summary_marks_thinking_unmeasured_in_older_records():
    usage = {name: 0 for name in harness.USAGE_FIELDS if name != "thinking_tokens"}
    records = [{"task": "t", "language": "zontan", "passed": True, "iterations": 1, "wall_seconds": 1.0, "usage": usage}]
    assert "| 0 | - |" in harness.summary_row("t zontan", records)


def test_lang_system_prompt_uses_the_given_spec(tmp_path):
    spec = tmp_path / "variant.md"
    spec.write_text("# Variant spec")
    assert harness.ZontanLanguage(spec).system_prompt().endswith("# Variant spec")
    assert harness.parse_args(["--spec", str(spec)]).spec == str(spec)


def test_pysub_system_prompt_uses_the_given_rules(tmp_path):
    rules = tmp_path / "pysub-variant.md"
    rules.write_text("# Variant rules")
    assert harness.PysubLanguage(rules).system_prompt().endswith("# Variant rules")
    assert harness.parse_args(["--pysub-spec", str(rules)]).pysub_spec == str(rules)


def test_python_system_prompt_appends_an_optional_reference(tmp_path):
    reference = tmp_path / "python-reference.md"
    reference.write_text("# Reference")
    assert "Reference" not in harness.PythonLanguage().system_prompt()
    assert harness.PythonLanguage(reference).system_prompt().endswith("# Reference")
    assert harness.parse_args(["--python-spec", str(reference)]).python_spec == str(reference)


def test_starter_code_is_shown_only_in_its_own_language(tmp_path):
    (tmp_path / "task.md").write_text("# Task")
    (tmp_path / "reference.zt").write_text("module sample\n")
    (tmp_path / "starter.zt").write_text("module sample\nfn old() -> Int { 1 }\n")
    lang_prompt = harness.first_prompt(harness.LANGUAGES["zontan"], tmp_path)
    python_prompt = harness.first_prompt(harness.LANGUAGES["python"], tmp_path)
    assert "## Existing code" in lang_prompt and "fn old() -> Int { 1 }" in lang_prompt
    assert "## Existing code" not in python_prompt
    pysub_prompt = harness.first_prompt(harness.LANGUAGES["pysub"], tmp_path)
    assert "in pysub, following the Python interface above" in pysub_prompt
    assert "Result = Ok[T] | Err[E]" in harness.LANGUAGES["pysub"].system_prompt()


def serve(server, requests):
    out = io.StringIO()
    server.serve([json.dumps(request) + "\n" for request in requests], out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def call_check(request_id, code):
    return {"jsonrpc": "2.0", "id": request_id, "method": "tools/call",
            "params": {"name": "check", "arguments": {"code": code}}}


@pytest.mark.parametrize("language_name", ["zontan", "python"])
def test_check_tool_reports_drafts_and_logs_each_call(tmp_path, language_name):
    harness.build_lang()
    task = harness.select_tasks(["002"])[0]
    language = harness.LANGUAGES[language_name]
    broken = "module parse_money\n\npub fn f() -> Int { \"a\" }\n" if language_name == "zontan" else "def f(:\n"
    server = check_tool.CheckServer(language, task, tmp_path / "calls.jsonl")
    replies = serve(server, [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        call_check(3, broken),
        call_check(4, reference(task, language)),
    ])
    assert [reply["id"] for reply in replies] == [1, 2, 3, 4]
    assert replies[1]["result"]["tools"][0]["name"] == "check"
    assert replies[2]["result"]["content"][0]["text"] != "No problems found."
    assert replies[3]["result"]["content"][0]["text"] == "No problems found."
    agent = harness.CliAgent("model", "low")
    agent.check_log = tmp_path / "calls.jsonl"
    assert agent.check_results() == [False, True]
    assert agent.check_reports() == [replies[2]["result"]["content"][0]["text"]]


def test_check_tool_is_offered_only_when_enabled(tmp_path):
    (tmp_path / "task.md").write_text("# Task")
    (tmp_path / "reference.zt").write_text("module sample\n")
    zontan = harness.LANGUAGES["zontan"]
    offered = harness.first_prompt(zontan, tmp_path, check_tool=True)
    assert "`check` tool runs `zontan check --json`" in offered and "quickly" not in offered
    assert harness.DRAFT_FIRST_WITH_TOOL in harness.first_prompt(zontan, tmp_path, True, draft_first=True)
    assert harness.CHECK_FIRST in harness.first_prompt(zontan, tmp_path, True, True, check_first=True)
    plain = harness.first_prompt(zontan, tmp_path, draft_first=True)
    assert harness.CHECK_FIRST not in harness.first_prompt(zontan, tmp_path, False, True, check_first=True)
    assert "`check` tool" not in plain and harness.DRAFT_FIRST_WITHOUT_TOOL in plain
    flags = harness.CliAgent("model", "low", ("zontan", tmp_path)).tool_flags
    assert flags[-2:] == ["--allowedTools", "mcp__checker__check"]
    defaults = harness.parse_args([])
    assert defaults.check_tool and defaults.draft_first and not defaults.check_first
    assert not harness.parse_args(["--no-check-tool"]).check_tool
    with pytest.raises(SystemExit):
        harness.parse_args(["--model", "a-model-id"])


def test_tool_uses_keep_tool_names_and_file_names():
    events = [{"type": "system"},
              {"type": "assistant", "message": {"content": [
                  {"type": "thinking", "thinking": ""},
                  {"type": "tool_use", "name": "Read", "input": {"file_path": "/tmp/x/project/nodes.zt"}},
                  {"type": "tool_use", "name": "Grep", "input": {"pattern": "Unary {"}},
                  {"type": "tool_use", "name": "mcp__checker__check", "input": {}}]}},
              {"type": "result", "result": "Done."}]
    assert harness.tool_uses(events) == [{"tool": "Read", "target": "nodes.zt"},
                                         {"tool": "Grep", "target": "Unary {", "pattern": "Unary {"},
                                         {"tool": "mcp__checker__check", "target": ""}]
    assert harness.stream_events('{"a": 1}\nnot json\n') == [{"a": 1}]


def test_thinking_text_joins_summaries_and_skips_omitted_blocks():
    events = [{"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": "plan the lexer"},
                                                            {"type": "text", "text": "x"}]}},
              {"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": ""},
                                                            {"type": "thinking", "thinking": "check effects"}]}},
              {"type": "result", "result": "Done."}]
    assert harness.thinking_text(events) == "plan the lexer\ncheck effects"


PROGRAM_TASKS = [task for task in harness.select_tasks([]) if harness.is_program(task)]


@pytest.mark.parametrize("language_name", ["zontan", "go", "python"])
def test_a_broken_program_fails_with_a_readable_report(language_name):
    harness.build_lang()
    task = PROGRAM_TASKS[0]
    language = harness.LANGUAGES[language_name]
    working = {"zontan": "module main\n\nfn main() -> Result[Unit, Str] { Ok(()) }\n",
               "go": "package main\n\nfunc main() {}\n",
               "python": "print('x')\n"}[language_name]
    agent = scripted_agent([fenced(working)])
    record = harness.run_episode(agent, language, task, 1)
    assert record["stages"] == ["tests"]
    assert "case(s) failed" in record["attempts"][0]["feedback"] and "prog" in record["attempts"][0]["feedback"]


def test_go_check_tool_reports_a_vet_error(tmp_path):
    task = PROGRAM_TASKS[0]
    go = harness.LANGUAGES["go"]
    clean, report = harness.check_draft(go, task, "package main\n\nfunc main() { undefined() }\n")
    assert not clean and "undefined" in report
    clean, _ = harness.check_draft(go, task, "package main\n\nfunc main() {}\n")
    assert clean


def test_program_prompt_names_the_build_and_run_commands():
    task = PROGRAM_TASKS[0]
    zontan = harness.first_prompt(harness.LANGUAGES["zontan"], task, True, True)
    assert "`main.zt`" in zontan and "`zontan build main.zt -o prog`" in zontan and "`prog <args>`" in zontan
    assert "`go build -o prog main.go`" in harness.first_prompt(harness.LANGUAGES["go"], task)
    assert "`python3 main.py <args>`" in harness.first_prompt(harness.LANGUAGES["python"], task)


def test_a_vendored_zontan_library_is_staged_without_making_the_task_zontan_only(tmp_path):
    task = harness.select_tasks(["036"])[0]
    harness.stage_workdir(task, tmp_path)
    assert (tmp_path / "postgres" / "postgres.zt").is_file()
    assert not harness.is_zontan_only(task)


def test_go_rejects_library_tasks():
    library = harness.select_tasks(["002"])[0]
    with pytest.raises(RuntimeError):
        harness.LANGUAGES["go"].grade(library, {})


def test_spec_in_file_replaces_the_spec_in_the_prompt():
    language = harness.ZontanLanguage(harness.SPEC, spec_in_file=True)
    assert "SPEC.md" in language.system_prompt() and "# Zontan" not in language.system_prompt()
    agent = harness.CliAgent("model", "low", None, None, harness.SPEC)
    assert (agent.cwd / "SPEC.md").is_file()
    assert agent.tools_flags() == ["--tools", harness.SPEC_TOOLS, "--allowedTools", harness.SPEC_TOOLS]
    task = harness.select_tasks(["002"])[0]
    checked = harness.CliAgent("model", "low", ("zontan", task), None, harness.SPEC)
    assert checked.tools_flags()[-1] == harness.SPEC_TOOLS + ",mcp__checker__check"


def test_summary_adds_first_attempt_and_token_split():
    usage = dict(ZERO_USAGE, input_tokens=10, cache_creation_input_tokens=5, cache_read_input_tokens=7,
                 output_tokens=20, thinking_tokens=4)
    records = [{"task": "t", "language": "go", "passed": True, "iterations": 2, "wall_seconds": 1.0,
                "stages": ["tests", "passed"], "usage": usage},
               {"task": "t", "language": "go", "passed": True, "iterations": 1, "wall_seconds": 1.0,
                "stages": ["passed"], "usage": usage},
               {"task": "t", "language": "go", "passed": False, "iterations": 1, "wall_seconds": 1.0,
                "stages": ["check"], "usage": usage}]
    row = harness.summary_row("t go", records)
    assert row.endswith("| 1/3 | 15 | 7 | 30 | - |")


def test_doc_tool_serves_topics_and_logs_each_call(tmp_path):
    harness.build_lang()
    task = harness.select_tasks(["002"])[0]
    server = check_tool.CheckServer(harness.LANGUAGES["zontan"], task, tmp_path / "calls.jsonl",
                                    doc_log=tmp_path / "docs.jsonl")
    replies = serve(server, [
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "doc", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "doc", "arguments": {"topic": "net"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "doc", "arguments": {"topic": "x"}}},
    ])
    assert [tool["name"] for tool in replies[0]["result"]["tools"]] == ["check", "doc"]
    assert "Start with spec." in replies[1]["result"]["content"][0]["text"]
    assert replies[2]["result"]["content"][0]["text"].startswith("# std.net")
    assert replies[3]["result"]["isError"] and "unknown topic" in replies[3]["result"]["content"][0]["text"]
    agent = harness.CliAgent("model", "low", ("zontan", task), doc_tool=True)
    agent.doc_log = tmp_path / "docs.jsonl"
    assert agent.doc_calls() == ["", "net", "x"]
    assert agent.tool_flags[-1] == "mcp__checker__check,mcp__checker__doc"
    assert "--doc-log" in json.loads((agent.workdir / "mcp.json").read_text())["mcpServers"]["checker"]["args"]
    plain = check_tool.CheckServer(harness.LANGUAGES["zontan"], task, tmp_path / "calls.jsonl")
    assert [t["name"] for t in serve(plain, [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}])[0]["result"]["tools"]] == ["check"]


def test_docs_modes_shape_the_zontan_prompt():
    core = harness.ZontanLanguage(harness.SPEC, docs="core", doc_tool=True).system_prompt()
    assert "`doc` tool" in core and core.endswith(harness.SPEC.read_text())
    assert "`doc` tool" not in harness.ZontanLanguage(harness.SPEC).system_prompt()
    everything = harness.ZontanLanguage(harness.SPEC, docs="all").system_prompt()
    assert "# Zontan v0 Specification" in everything and "# std.net" in everything and "`doc` tool" not in everything
    tool = harness.ZontanLanguage(harness.SPEC, docs="tool", doc_tool=True).system_prompt()
    assert "`doc` tool" in tool and "# Zontan" not in tool
    assert harness.parse_args([]).docs == "core"
    with pytest.raises(SystemExit):
        harness.parse_args(["--docs", "tool", "--no-check-tool", "--agent", "api"])
    records = [{"task": "t", "language": "zontan", "passed": True, "iterations": 1, "wall_seconds": 1.0,
                "stages": ["passed"], "usage": ZERO_USAGE, "doc_calls": ["", "spec", "net"]}]
    assert harness.summary_row("t zontan", records).endswith("| 3.0 |")


def test_thinking_counts_drafting_before_the_first_checker_result():
    import thinking
    text = ("Still writing the parser...\n\nChecking the helper names so they don't clash with the prelude."
            "\n\nThe checker came back clean.\n\nWriting the reply now.")
    record = {"language": "zontan", "task": "t", "passed": True, "usage": {"thinking_tokens": 40},
              "attempts": [{"thinking": text}]}
    assert thinking.episode(record) == {"thinking": 40, "paragraphs": 4, "drafting": 2, "drafting_before_check": 1,
                                        "name_checks": 1, "passed": True}


def test_agent_command_and_model_ids_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("ZT_AGENT", "agent-cli --flag")
    monkeypatch.setenv("ZT_MODEL_LARGE", "model-l")
    assert harness.agent_command() == ["agent-cli", "--flag"]
    assert harness.model_id("large") == "model-l"
    monkeypatch.delenv("ZT_AGENT")
    with pytest.raises(SystemExit):
        harness.agent_command()


def git(*arguments):
    return subprocess.run(["git", "-C", str(harness.ROOT), *arguments], capture_output=True, text=True,
                          check=True).stdout.strip()


def understand_task(directory, files=None):
    task = directory / "tasks" / "900-understand"
    task.mkdir(parents=True)
    harness.write_files(task, {"task.md": "# Symptom\n", "base": f"{git('rev-parse', 'HEAD')} "
                               f"{git('rev-parse', 'HEAD^{tree}')}\n", **(files or {})})
    return task


def workspace(directory, task):
    language = harness.language_for(harness.LANGUAGES["zontan"], task)
    project = directory / "project"
    language.write_starter(project)
    return language, project


def edit_file(path, old, new):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def test_understand_starter_is_the_base_without_history_tests_or_bench(tmp_path):
    task = understand_task(tmp_path)
    language, project = workspace(tmp_path, task)
    assert sorted(path.name for path in project.iterdir()) == ["SPEC.md", "compiler", "lib"]
    assert harness.changed_files(language, language.base.tree, project) == {}
    (project / "compiler" / "added.zt").write_text("module added\n")
    assert list(harness.changed_files(language, language.base.tree, project)) == ["compiler/added.zt"]


def test_understand_task_refuses_a_base_whose_tree_changed(tmp_path):
    task = understand_task(tmp_path)
    (task / "base").write_text(f"{git('rev-parse', 'HEAD')} {'0' * 40}")
    with pytest.raises(RuntimeError, match="records"):
        harness.language_for(harness.LANGUAGES["zontan"], task)


def test_understand_check_reports_every_broken_caller_across_modules(tmp_path):
    task = understand_task(tmp_path)
    language, project = workspace(tmp_path, task)
    assert language.check_workspace(project) == (True, "No problems found.")
    edit_file(project / "compiler" / "diag.zt", "pub fn make_error(code: Str,", "pub fn make_error(extra: Int, code: Str,")
    clean, report = language.check_workspace(project)
    summary = understand.diagnostic_summary(report)
    broken = [json.loads(line)["file"] for line in report.splitlines()]
    calls = sum(path.read_text().count("make_error(") for path in (project / "compiler").glob("*.zt")
                if path.name != "stdlib.zt") - 1
    assert not clean and "E0207" not in report
    assert len(broken) >= 5 and sum(summary["codes"].values()) >= calls


def test_understand_check_adds_what_the_seed_refuses_in_changed_modules(tmp_path, monkeypatch):
    task = understand_task(tmp_path)
    language, project = workspace(tmp_path, task)
    seed = tmp_path / "seed"
    seed.write_text('#!/bin/sh\necho \'{"file":"\'$2\'","ok":false,"diagnostics":[{"code":"E0100","fix":{}}]}\'\n'
                    'exit 1\n')
    seed.chmod(0o755)
    monkeypatch.setattr(understand.Base, "seed", property(lambda base: seed))
    assert language.check_workspace(project)[0]
    (project / "compiler" / "diag.zt").write_text((project / "compiler" / "diag.zt").read_text() + "\n")
    clean, report = language.check_workspace(project)
    assert not clean and report.startswith('seed: {"file": "diag.zt"')
    assert understand.diagnostic_summary(report) == {"codes": {"E0100": 1}, "with_fix": 1}


def test_case_runner_compares_the_three_outputs_and_times_out(tmp_path):
    harness.build_lang()
    language = harness.language_for(harness.LANGUAGES["zontan"], understand_task(tmp_path))
    program = ('module {name}\n\nimport std.io (print)\n\nfn main() -> Result[Unit, Str] uses io {{\n'
               '    {body}\n}}\n')
    cases = tmp_path / "native"
    (cases / "expected").mkdir(parents=True)
    harness.write_files(cases, {
        "good.zt": program.format(name="good", body='print("hi")\n    Err("no")'),
        "expected/good.stdout": "hi\n", "expected/good.stderr": "error: no\n", "expected/good.exit": "1\n",
        "wrong.zt": program.format(name="wrong", body='print("hi")\n    Ok(())'),
        "hangs.zt": program.format(name="hangs", body="while true {}\n    Ok(())"),
    })
    result = harness.run_in(tmp_path, [harness.ZONTAN_BIN, "run", harness.BENCH / "run_cases.zt",
                                       language.base.compiler, tmp_path / "cache", 5, cases / "good.zt",
                                       cases / "wrong.zt", cases / "hangs.zt"], 120)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "good.zt" not in result.stdout and "wrong.zt: stdout differs" in result.stdout
    assert "hangs.zt: timeout" in result.stdout and "1 passed, 2 failed" in result.stdout


def test_understand_grading_builds_the_changes_and_runs_hidden_cases(tmp_path):
    harness.build_lang()
    hello = 'module hello\n\nimport std.io (print)\n\nfn main() -> Result[Unit, Str] uses io {\n    print("hi")\n    Ok(())\n}\n'
    task = understand_task(tmp_path)
    (task / "cases" / "ir" / "expected").mkdir(parents=True)
    harness.write_files(task / "cases" / "ir", {"hello.zt": hello, "expected/hello.stdout": "hi\n"})
    (task / "regression").write_text("tests/native/depth_equal.zt\n")
    language, project = workspace(tmp_path, task)
    grade = language.grade_reply(task, project, "Done.")
    assert grade.passed, grade.feedback
    (task / "cases" / "ir" / "expected" / "hello.stdout").write_text("bye\n")
    grade = language.grade_reply(task, project, "Done.")
    assert grade.stage == "tests" and "hello.zt: stdout differs" in grade.feedback
    edit_file(project / "compiler" / "diag.zt", "pub fn make_error(", "pub fn make_error_renamed(")
    grade = language.grade_reply(task, project, "Done.")
    assert grade.stage == "build" and "make_error" in grade.feedback


def test_graded_changes_leave_out_generated_and_grading_files():
    files = {"compiler/diag.zt": "a", "compiler/stdlib.zt": "b", "compiler/error_fixtures.zt": "c",
             "lib/std/io.zt": "d", "SPEC.md": "e"}
    assert understand.graded_changes(files) == {"compiler/diag.zt": "a"}


def test_answer_tasks_allow_two_answers(tmp_path):
    task = understand_task(tmp_path, {"answers": "diag.make_error\n"})
    language, project = workspace(tmp_path, task)
    for replies, stages in ((["It is here.\nanswer: diag.with_fix", "answer: `diag.make_error`"],
                             ["answer", "passed"]),
                            (["answer: a.b", "answer: c.d", "answer: diag.make_error"], ["answer", "answer"])):
        agent = scripted_agent(replies)
        agent.project = project
        record = harness.run_episode(agent, language, task, 5)
        assert record["stages"] == stages
        assert record["attempts"][0]["feedback"] == "wrong function"


def test_understand_prompt_names_directories_entry_and_the_generated_module(tmp_path):
    task = understand_task(tmp_path)
    language = harness.language_for(harness.LANGUAGES["zontan"], task)
    prompt = harness.first_prompt(language, task, check_tool=True, draft_first=True)
    for expected in ("`compiler/` (", "`lib/` (", "`compiler/zontan.zt`", "do not read or edit", "`seed:`"):
        assert expected in prompt
    assert "diag.zt" not in prompt and "<file.zt>" not in prompt
    assert language.base.tree.joinpath("SPEC.md").read_text() in language.system_prompt()


def test_understand_doc_tool_takes_files_only_in_the_tool_on_arm(tmp_path):
    task = understand_task(tmp_path)
    language, project = workspace(tmp_path, task)
    assert language.doc_command(["modules"], project) == [language.base.compiler, "doc", "modules"]
    with pytest.raises(ValueError, match="not a file"):
        language.doc_command(["compiler/diag.zt"], project)
    tool_on = harness.language_for(harness.LANGUAGES["zontan"], task, doc_files=True)
    assert tool_on.doc_command(["compiler/diag.zt", "make_error"], project) == [
        harness.ZONTAN_BIN, "doc", "compiler/diag.zt", "make_error"]
    for refused in (["../secret.zt"], ["compiler/diag.zt", "--json"], ["--short", "/elsewhere/check.zt"]):
        with pytest.raises(ValueError):
            tool_on.doc_command(refused, project)


def test_tool_calls_record_inputs_and_result_sizes(tmp_path):
    read = {"type": "tool_use", "id": "1", "name": "Read",
            "input": {"file_path": f"{tmp_path}/compiler/diag.zt", "offset": 10, "limit": 2}}
    events = [{"type": "assistant", "message": {"id": "m", "content": [read], "usage": {"output_tokens": 1}}},
              {"type": "assistant", "message": {"id": "m", "content": [], "usage": {"output_tokens": 7}}},
              {"type": "user", "message": {"content": [
                  {"type": "tool_result", "tool_use_id": "1", "content": [{"type": "text", "text": "a\nbc"}]}]}}]
    calls = harness.tool_uses(events, tmp_path)
    assert calls == [{"tool": "Read", "target": "compiler/diag.zt", "offset": 10, "limit": 2, "result_bytes": 4,
                      "result_lines": 2}]
    assert harness.reading_totals(calls) == {"files_read": 1, "lines_read": 2}
    assert [turn["output_tokens"] for turn in harness.turn_usage(events)] == [7]


def fake_cli(directory, monkeypatch, result):
    script = directory / "agent.py"
    arguments = directory / "arguments.txt"
    script.write_text(f"import sys\nopen({str(arguments)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                      f"print({json.dumps(result)!r})\n")
    monkeypatch.setenv("ZT_AGENT", f"{sys.executable} {script}")
    return arguments


def test_understand_run_caps_turns_and_stops_at_the_approved_cost(tmp_path, monkeypatch):
    task = understand_task(tmp_path)
    arguments = fake_cli(tmp_path, monkeypatch, {
        "type": "result", "subtype": "error_max_turns", "is_error": True, "session_id": "s", "usage": {},
        "num_turns": 150, "total_cost_usd": 2.0})
    monkeypatch.setattr(harness, "TASKS", task.parent)
    out = tmp_path / "results.jsonl"
    flags = ["--languages", "zontan", "--runs", "3", "--jobs", "1", "--out", str(out)]
    with pytest.raises(SystemExit, match="--max-cost"):
        harness.main(flags)
    harness.main([*flags, "--max-cost", "3"])
    records = [json.loads(line) for line in out.read_text().splitlines()]
    assert len(records) == 2 and "--max-turns 150" in arguments.read_text()
    assert records[0]["stages"] == ["capped"] and records[0]["capped"] and not records[0]["passed"]
    assert records[0]["cost_usd"] == 2.0 and records[0]["files_read"] == 0
    harness.main([*flags, "--max-cost", "3"])
    assert len(out.read_text().splitlines()) == 2


def test_cost_of_a_resumed_session_is_not_counted_twice(tmp_path, monkeypatch):
    reply = {"type": "result", "session_id": "s", "usage": {}, "result": ""}
    agent = harness.CliAgent("mid", "low")
    for session_total in (2.0, 3.0):
        fake_cli(tmp_path, monkeypatch, {**reply, "total_cost_usd": session_total})
        agent("system", [{"role": "user", "content": "go"}])
    assert agent.cost_usd == 3.0 and agent.invocation_costs == [2.0, 1.0]


def test_project_files_skip_what_the_python_check_writes(tmp_path):
    (tmp_path / "main.py").write_text("x = 1\n")
    assert harness.check_project(harness.LANGUAGES["python"], tmp_path)[0]
    assert list(harness.project_files(tmp_path)) == ["main.py"]


@pytest.mark.parametrize("reply", ["answer: diag.make_error.", "**answer: diag.make_error**",
                                   "Found.\nanswer: `diag.make_error`."])
def test_answers_ignore_markdown_and_a_final_period(reply):
    assert understand.answer_in(reply) == "diag.make_error"


def test_cases_that_golden_runs_another_way_are_refused(tmp_path):
    understand.refuse_cases_the_runner_cannot_grade(tmp_path, [tmp_path / "tests" / "ir" / "a.zt"])
    for case in ("tests/modules/a/app.zt", "tests/test/a.zt", "tests/desktop/a.zt"):
        with pytest.raises(RuntimeError, match="only cases"):
            understand.refuse_cases_the_runner_cannot_grade(tmp_path, [tmp_path / case])


def test_a_read_outside_the_working_copy_keeps_its_full_path(tmp_path):
    assert harness.shown_path("/elsewhere/compiler/diag.zt", tmp_path) == "/elsewhere/compiler/diag.zt"


def test_every_understand_task_has_a_base_its_tag_and_a_way_to_grade():
    tasks = [task for task in harness.select_tasks([]) if harness.is_understand(task)]
    assert len(tasks) == 8
    for task in tasks:
        commit = understand.base_commit(task)
        assert git("rev-parse", f"understand/{task.name}-base") == commit
        assert (task / "task.md").is_file()
        assert (task / "reference").is_file() != (task / "reference.patch").is_file()
        assert (task / "answers").is_file() or (task / "cases").is_dir() or (task / "test_modules").is_dir()
