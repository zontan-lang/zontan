import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import blackbox
from blackbox import Case

MANY = "".join(f"item {number} has a nut\n" for number in range(1, 31))
MANY_OUTPUT = [f"{number}:{len(f'item {number} has a ') + 1}: {f'item {number} has a nut'[-23:]}" for number in range(1, 31)]
PICKED = 3
SEEDS = range(1, 7)


def ran(name, text, word, stdout, *options):
    return Case(name, ["notes.txt", word, *options], files={"notes.txt": text}, stdout=stdout)


def failed(name, args, code=2, text="a nut\n"):
    return Case(name, args, files={"notes.txt": text}, stdout="", exit_code=code, stderr_has=["error:"])


def cases():
    return [
        ran("one match", "a nut here\n", "nut", "1:3: a nut here\n"),
        ran("lines and columns", "nut\nno\n  nut and nut\n", "nut",
            "1:1: nut\n3:3:   nut and nut\n3:11:   nut and nut\n"),
        ran("matches do not overlap", "aaaaa\n", "aa", "1:1: aaaaa\n1:3: aaaaa\n"),
        ran("inside a longer word", "donuts\n", "nut", "1:3: donuts\n"),
        ran("case matters", "Nut NUT nut\n", "nut", "1:9: Nut NUT nut\n"),
        ran("context is cut at 20 on each side", "abcdefghijklmnopqrstuvwxy|0123456789012345678901234\n", "|",
            "1:26: fghijklmnopqrstuvwxy|01234567890123456789\n"),
        ran("context stays on its line", "before\nnut\nafter\n", "nut", "2:1: nut\n"),
        ran("columns count code points", "é€😀 nut\n", "nut", "1:5: <U+00E9><U+20AC><U+1F600> nut\n"),
        ran("20 code points, not bytes", "é" * 25 + "x" + "€" * 25 + "\n", "x",
            "1:26: " + "<U+00E9>" * 20 + "x" + "<U+20AC>" * 20 + "\n"),
        ran("word outside ASCII", "un café noir, café\n", "café",
            "1:4: un caf<U+00E9> noir, caf<U+00E9>\n1:15: un caf<U+00E9> noir, caf<U+00E9>\n"),
        ran("first non-ASCII code point", "\u007f\u0080 nut\n", "nut", "1:4: \u007f<U+0080> nut\n"),
        ran("crlf", "a nut\r\nnut b\r\n", "nut", "1:3: a nut\n2:1: nut b\n"),
        ran("no final line end", "x\nnut", "nut", "2:1: nut\n"),
        ran("word with a space", "a nut tree\n", "nut tree", "1:3: a nut tree\n"),
        ran("no match", "nothing here\n", "nut", ""),
        ran("empty file", "", "nut", ""),
        ran("count above the matches", "nut nut\n", "nut", "1:1: nut nut\n1:5: nut nut\n", "--count", "5"),
        ran("count equal to the matches", "nut nut\n", "nut", "1:1: nut nut\n1:5: nut nut\n", "--count", "2"),
        ran("count zero", "nut nut\n", "nut", "", "--count", "0"),
        ran("seed alone", "a nut\n", "nut", "1:3: a nut\n", "--seed", "7"),
        failed("file missing", ["nothing.txt", "nut"], code=1),
        failed("no arguments", []),
        failed("word missing", ["notes.txt"]),
        failed("empty word", ["notes.txt", ""]),
        failed("extra argument", ["notes.txt", "nut", "tree"]),
        failed("unknown option", ["notes.txt", "nut", "--all"]),
        failed("count without a value", ["notes.txt", "nut", "--count"]),
        failed("count not digits", ["notes.txt", "nut", "--count", "two"]),
        failed("negative count", ["notes.txt", "nut", "--count", "-1"]),
        failed("seed not digits", ["notes.txt", "nut", "--seed", "x"]),
    ]


def picked_lines(command, directory: Path, options: list):
    case = Case(f"pick with {' '.join(options)}", ["notes.txt", "nut", *options], files={"notes.txt": MANY})
    blackbox.stage(directory, case)
    result = blackbox.run(command, case.args, directory)
    shown = blackbox.command_line(case)
    if result is None or result.returncode != 0:
        return None, f"case {case.name!r}: `{shown}` did not exit 0 in time"
    lines = result.stdout.splitlines()
    in_file_order = [line for line in MANY_OUTPUT if line in lines]
    if len(lines) != PICKED or lines != in_file_order or not result.stdout.endswith("\n"):
        return None, (f"case {case.name!r}: `{shown}` on 30 matching lines must print {PICKED} different lines of the "
                      f"full output, in file order; actual stdout:\n{blackbox.clip(result.stdout)}")
    return tuple(lines), None


def pick_failures(command, workdir: Path) -> list:
    picks = {}
    failures = []
    runs = [(f"seed {seed}", ["--count", str(PICKED), "--seed", str(seed)]) for seed in SEEDS]
    runs.append(("seed 1 again", ["--seed", "1", "--count", str(PICKED)]))
    runs.extend((f"unseeded {number}", ["--count", str(PICKED)]) for number in range(1, 4))
    for name, options in runs:
        picks[name], failure = picked_lines(command, workdir / name.replace(" ", "-"), options)
        if failure:
            failures.append(failure)
    if failures:
        return failures
    if picks["seed 1"] != picks["seed 1 again"]:
        failures.append("the same --seed must give the same pick")
    if len({picks[f"seed {seed}"] for seed in SEEDS}) == 1:
        failures.append(f"seeds {SEEDS.start} to {SEEDS.stop - 1} all gave the same pick")
    if len({picks[f"unseeded {number}"] for number in range(1, 4)}) == 1:
        failures.append("three runs without --seed all gave the same pick")
    return failures


def check(command, workdir):
    failures = []
    for index, case in enumerate(cases()):
        failure = blackbox.run_case(command, case, Path(workdir) / f"case-{index}")
        if failure:
            failures.append(failure)
    return failures + pick_failures(command, Path(workdir))
