import io
import json
import shutil

import pytest

import blackbox
import check_tool
import harness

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
                                         {"tool": "Grep", "target": "Unary {"},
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
