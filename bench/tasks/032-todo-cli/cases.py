from dataclasses import dataclass, field
from pathlib import Path

import blackbox
from blackbox import Case

ITEMS = "[ ] buy milk #home\n[x] pay rent #bills\n[ ] call Ana\n[ ] fix bike #home #weekend\n"
ABSENT = None


@dataclass
class Scenario:
    case: Case
    after: dict = field(default_factory=dict)
    help_text: bool = False


def ran(name, args, stdout, after=None, files=None):
    return Scenario(Case(name, args, files=files if files is not None else {"todo.txt": ITEMS}, stdout=stdout),
                    after if after is not None else {"todo.txt": (files or {"todo.txt": ITEMS})["todo.txt"]})


def refused(name, args, code=2, files=None):
    kept = files if files is not None else {"todo.txt": ITEMS}
    return Scenario(Case(name, args, files=kept, stdout="", exit_code=code, stderr_has=["error:"]), dict(kept))


def helped(name, args):
    return Scenario(Case(name, args, files={"todo.txt": ITEMS}), {"todo.txt": ITEMS}, help_text=True)


def scenarios():
    listing = "1 [ ] buy milk #home\n3 [ ] call Ana\n4 [ ] fix bike #home #weekend\n"
    everything = "1 [ ] buy milk #home\n2 [x] pay rent #bills\n3 [ ] call Ana\n4 [ ] fix bike #home #weekend\n"
    first_two = "1 [ ] buy milk #home\n2 [x] pay rent #bills\n"
    first_three = first_two + "3 [ ] call Ana\n"
    marked = ITEMS.replace("[ ] call Ana", "[x] call Ana")
    other = {"work.txt": "[ ] ship it\n"}
    return [
        ran("list open items", ["list"], listing),
        ran("list all", ["list", "--all"], everything),
        ran("list all, short", ["list", "-a"], everything),
        ran("list limit", ["list", "--limit", "2"], "1 [ ] buy milk #home\n3 [ ] call Ana\n"),
        ran("list limit counts printed items", ["list", "-a", "-n", "2"], first_two),
        ran("list bundled", ["list", "-an3"], first_three),
        ran("list nothing", ["list"], "", files={"todo.txt": "[x] done\n"}),
        ran("list missing file", ["list"], "", after={}, files={}),
        ran("list another file", ["--file", "work.txt", "list"], "1 [ ] ship it\n", files=other, after=other),
        ran("file after the command", ["list", "-f", "work.txt"], "1 [ ] ship it\n", files=other, after=other),
        ran("file with equals", ["list", "--file=work.txt"], "1 [ ] ship it\n", files=other, after=other),
        ran("file glued", ["list", "-fwork.txt"], "1 [ ] ship it\n", files=other, after=other),
        ran("last file wins", ["-f", "nothing.txt", "list", "--file", "work.txt"], "1 [ ] ship it\n", files=other,
            after=other),
        ran("add", ["add", "water plants"], "added 5: water plants\n",
            after={"todo.txt": ITEMS + "[ ] water plants\n"}),
        ran("add to a new file", ["add", "first"], "added 1: first\n", after={"todo.txt": "[ ] first\n"}, files={}),
        ran("add with tags", ["add", "-t", "home", "--tag", "late", "sweep"], "added 5: sweep\n",
            after={"todo.txt": ITEMS + "[ ] sweep #home #late\n"}),
        ran("add, options after the text", ["add", "sweep", "--tag=x", "-fwork.txt"], "added 2: sweep\n",
            files=other, after={"work.txt": "[ ] ship it\n[ ] sweep #x\n"}),
        ran("add after a double dash", ["add", "--", "-5 degrees"], "added 5: -5 degrees\n",
            after={"todo.txt": ITEMS + "[ ] -5 degrees\n"}),
        ran("add a lone dash", ["add", "-"], "added 5: -\n", after={"todo.txt": ITEMS + "[ ] -\n"}),
        ran("add a value that looks like an option", ["add", "--tag", "-x", "mend"], "added 5: mend\n",
            after={"todo.txt": ITEMS + "[ ] mend #-x\n"}),
        ran("done", ["done", "3"], "done 3: call Ana\n", after={"todo.txt": marked}),
        ran("done keeps the tags", ["done", "4", "-f", "todo.txt"], "done 4: fix bike #home #weekend\n",
            after={"todo.txt": ITEMS.replace("[ ] fix bike", "[x] fix bike")}),
        ran("done twice", ["done", "2"], "done 2: pay rent #bills\n"),
        refused("done below 1", ["done", "0"], code=1),
        refused("done above the end", ["done", "5"], code=1),
        refused("done in a missing file", ["done", "1"], code=1, files={}),
        helped("help", ["--help"]),
        helped("short help", ["-h"]),
        helped("help of a command", ["add", "--help"]),
        helped("help after an argument", ["add", "x", "-h"]),
        helped("help in a bundle", ["list", "-ah"]),
        helped("help before a later error", ["--help", "--bogus"]),
        refused("no command", []),
        refused("only a file option", ["--file", "x.txt"]),
        refused("unknown command", ["remove", "1"]),
        refused("unknown option", ["list", "--sort"]),
        refused("unknown short option", ["list", "-x"]),
        refused("option of another command", ["list", "--tag", "x"]),
        refused("command option before the word", ["--all", "list"]),
        refused("switch with a value", ["list", "--all=1"]),
        refused("value missing", ["list", "--limit"]),
        refused("short value missing", ["add", "x", "-t"]),
        refused("file value missing", ["list", "--file"]),
        refused("limit not a number", ["list", "--limit", "x"]),
        refused("limit below 1", ["list", "-n", "0"]),
        refused("text missing", ["add"]),
        refused("id missing", ["done"]),
        refused("id not a number", ["done", "two"]),
        refused("two texts", ["add", "buy", "milk"]),
        refused("argument for list", ["list", "now"]),
        refused("error before help", ["--bogus", "--help"]),
        refused("double dash then nothing", ["add", "--"]),
        refused("option after double dash is an argument", ["done", "--", "-1"], code=1),
        refused("a long name after one dash", ["list", "-limit", "2"]),
    ]


def run_scenario(command, scenario: Scenario, directory: Path):
    case = scenario.case
    blackbox.stage(directory, case)
    result = blackbox.run(command, case.args, directory, case.stdin, env=case.env)
    if result is None:
        return f"case {case.name!r}: `{blackbox.command_line(case)}` did not finish within {blackbox.CASE_TIMEOUT_SECONDS} s"
    problems = blackbox.case_problems(case, result)
    if scenario.help_text:
        if result.returncode == 0 and not result.stdout.strip():
            problems.append("help text is empty")
        if result.stderr.strip():
            problems.append("help wrote on stderr")
    for name, text in scenario.after.items():
        path = directory / name
        actual = path.read_text() if path.exists() else ABSENT
        if actual != text:
            problems.append(f"{name} afterwards is {actual!r}, expected {text!r}")
    for path in directory.iterdir():
        if path.name not in scenario.after and path.name not in case.files:
            problems.append(f"unexpected file {path.name} created")
    if not problems:
        return None
    report = "\n".join(f"- {problem}" for problem in problems)
    return (f"case {case.name!r}: `{blackbox.command_line(case)}`\n{report}\n"
            f"actual stdout:\n{blackbox.clip(result.stdout)}\nactual stderr:\n{blackbox.clip(result.stderr)}")


def check(command, workdir):
    failures = []
    for index, scenario in enumerate(scenarios()):
        failure = run_scenario(command, scenario, Path(workdir) / f"case-{index}")
        if failure:
            failures.append(failure)
    return failures


def cases():
    return [scenario.case for scenario in scenarios()]
