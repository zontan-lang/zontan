import os
from dataclasses import dataclass, field
from pathlib import Path

import blackbox
from blackbox import Case

OLD_MTIME = 1_000_000_000
EXECUTABLE = 0o755
LARGE_FILE_COUNT = 5000
LARGE_GROUPS = ["txt", "log", "jpg", "png", "csv", "json", "md", "gz"]


@dataclass
class Scenario:
    case: Case
    links: dict = field(default_factory=dict)
    modes: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)


def in_tree(files):
    return {f"tree/{name}": text for name, text in files.items()}


def output(lines, moved, removed):
    return "".join(line + "\n" for line in lines) + f"{moved} moved, {removed} removed\n"


def sorting(name, files, lines, moved, removed, after, dirs=(), links=None, modes=None):
    case = Case(name, ["tree"], files=in_tree(files), dirs=["tree", *[f"tree/{d}" for d in dirs]],
                stdout=output(lines, moved, removed))
    return Scenario(case, links=links or {}, modes=modes or {}, after=after)


def refused(name, args, stderr_has, files=None, dirs=()):
    return Scenario(Case(name, args, files=files or {}, dirs=list(dirs), stdout="", exit_code=2,
                         stderr_has=[stderr_has]))


def scenarios():
    example = {"a.TXT": "abc", "b.txt": "", "README": "hello", "txt/a.TXT": "old"}
    return [
        sorting("worked example", example,
                ["MOVED README -> other/README", "MOVED a.TXT -> txt/a-2.TXT", "REMOVED b.txt"], 2, 1,
                {"other/README": "hello", "txt/a-2.TXT": "abc", "txt/a.TXT": "old", "img/": None},
                dirs=["img"]),
        sorting("empty folder", {}, [], 0, 0, {}),
        sorting("one group per extension",
                {"notes.txt": "n", "photo.jpg": "p", "data.csv": "d", "song.mp3": "s"},
                ["MOVED data.csv -> csv/data.csv", "MOVED notes.txt -> txt/notes.txt",
                 "MOVED photo.jpg -> jpg/photo.jpg", "MOVED song.mp3 -> mp3/song.mp3"], 4, 0,
                {"csv/data.csv": "d", "txt/notes.txt": "n", "jpg/photo.jpg": "p", "mp3/song.mp3": "s"}),
        sorting("extension in lowercase, name as written",
                {"Photo.JPG": "1", "photo2.jpg": "2", "Scan.Jpg": "3"},
                ["MOVED Photo.JPG -> jpg/Photo.JPG", "MOVED Scan.Jpg -> jpg/Scan.Jpg",
                 "MOVED photo2.jpg -> jpg/photo2.jpg"], 3, 0,
                {"jpg/Photo.JPG": "1", "jpg/Scan.Jpg": "3", "jpg/photo2.jpg": "2"}),
        sorting("last dot decides",
                {"archive.tar.gz": "a", "v1.2.notes": "v"},
                ["MOVED archive.tar.gz -> gz/archive.tar.gz", "MOVED v1.2.notes -> notes/v1.2.notes"], 2, 0,
                {"gz/archive.tar.gz": "a", "notes/v1.2.notes": "v"}),
        sorting("names without an extension go to other",
                {"README": "r", ".bashrc": "b", "notes.": "n", "Makefile": "m"},
                ["MOVED .bashrc -> other/.bashrc", "MOVED Makefile -> other/Makefile",
                 "MOVED README -> other/README", "MOVED notes. -> other/notes."], 4, 0,
                {"other/.bashrc": "b", "other/Makefile": "m", "other/README": "r", "other/notes.": "n"}),
        sorting("dot file with an extension",
                {".config.json": "c"},
                ["MOVED .config.json -> json/.config.json"], 1, 0, {"json/.config.json": "c"}),
        sorting("numbering skips taken names",
                {"a.txt": "new", "txt/a.txt": "1", "txt/a-2.txt": "2", "txt/a-4.txt": "4"},
                ["MOVED a.txt -> txt/a-3.txt"], 1, 0,
                {"txt/a.txt": "1", "txt/a-2.txt": "2", "txt/a-3.txt": "new", "txt/a-4.txt": "4"}),
        sorting("a directory entry takes a name too",
                {"a.txt": "x", "txt/a.txt/inner": "i"},
                ["MOVED a.txt -> txt/a-2.txt"], 1, 0,
                {"txt/a.txt/inner": "i", "txt/a-2.txt": "x"}),
        sorting("names moved earlier in the run count",
                {"a-2.txt": "2", "a.txt": "new", "txt/a.txt": "1"},
                ["MOVED a-2.txt -> txt/a-2.txt", "MOVED a.txt -> txt/a-3.txt"], 2, 0,
                {"txt/a.txt": "1", "txt/a-2.txt": "2", "txt/a-3.txt": "new"}),
        sorting("other numbering keeps the whole name",
                {".bashrc": "new", "other/.bashrc": "old"},
                ["MOVED .bashrc -> other/.bashrc-2"], 1, 0,
                {"other/.bashrc": "old", "other/.bashrc-2": "new"}),
        sorting("empty files are removed, not grouped",
                {"empty.txt": "", "empty": "", "full.txt": "f"},
                ["REMOVED empty", "REMOVED empty.txt", "MOVED full.txt -> txt/full.txt"], 1, 2,
                {"txt/full.txt": "f"}),
        sorting("directories stay",
                {"photos.d/x.jpg": "x", "a.md": "a"},
                ["MOVED a.md -> md/a.md"], 1, 0, {"photos.d/x.jpg": "x", "md/a.md": "a", "empty.dir/": None},
                dirs=["empty.dir"]),
        sorting("links stay, even to files and missing targets",
                {"real.txt": "r", "sub/inner.txt": "i"},
                ["MOVED real.txt -> txt/real.txt"], 1, 0,
                {"txt/real.txt": "r", "sub/inner.txt": "i", "file.link.txt": "-> real.txt",
                 "dir.link": "-> sub", "dangling.txt": "-> nowhere.txt"},
                links={"file.link.txt": "real.txt", "dir.link": "sub", "dangling.txt": "nowhere.txt"}),
        sorting("permission bits and modification time are kept",
                {"run.sh": "#!/bin/sh\necho hi\n", "data.bin": "0123456789"},
                ["MOVED data.bin -> bin/data.bin", "MOVED run.sh -> sh/run.sh"], 2, 0,
                {"sh/run.sh": "#!/bin/sh\necho hi\n", "bin/data.bin": "0123456789"},
                modes={"run.sh": EXECUTABLE}),
        sorting("names with spaces and non-ascii letters",
                {"my notes.txt": "m", "café.TXT": "c", "Ünïcode.Md": "u"},
                ["MOVED café.TXT -> txt/café.TXT", "MOVED my notes.txt -> txt/my notes.txt",
                 "MOVED Ünïcode.Md -> md/Ünïcode.Md"], 3, 0,
                {"txt/café.TXT": "c", "txt/my notes.txt": "m", "md/Ünïcode.Md": "u"}),
        sorting("byte order of names",
                {"b.txt": "1", "C.txt": "2", "_.txt": "3", "a-b.txt": "4", "a.txt": "5"},
                ["MOVED C.txt -> txt/C.txt", "MOVED _.txt -> txt/_.txt", "MOVED a-b.txt -> txt/a-b.txt",
                 "MOVED a.txt -> txt/a.txt", "MOVED b.txt -> txt/b.txt"], 5, 0,
                {"txt/C.txt": "2", "txt/_.txt": "3", "txt/a-b.txt": "4", "txt/a.txt": "5", "txt/b.txt": "1"}),
        sorting("a second run moves nothing",
                {"txt/a.txt": "a", "other/README": "r"}, [], 0, 0, {"txt/a.txt": "a", "other/README": "r"}),
        refused("no arguments", [], "usage:"),
        refused("two arguments", ["tree", "extra"], "usage:", dirs=["tree"]),
        refused("missing folder", ["nope"], "error:"),
        refused("a file instead of a folder", ["plain.txt"], "error:", files={"plain.txt": "x"}),
    ]


def stage_extras(directory: Path, scenario: Scenario) -> None:
    tree = directory / "tree"
    for name, mode in scenario.modes.items():
        (tree / name).chmod(mode)
    for name in scenario.case.files:
        if name.startswith("tree/") and "/" not in name[len("tree/"):]:
            os.utime(directory / name, (OLD_MTIME, OLD_MTIME))
    for name, target in scenario.links.items():
        os.symlink(target, tree / name)


def tree_state(tree: Path) -> dict:
    found = {}
    for path in sorted(tree.rglob("*")):
        name = path.relative_to(tree).as_posix()
        if path.is_symlink():
            found[name] = "-> " + os.readlink(path)
        elif path.is_dir():
            if not any(path.iterdir()):
                found[name + "/"] = None
        else:
            found[name] = path.read_text()
    return found


def kept_file_problems(tree: Path, scenario: Scenario) -> list:
    problems = []
    for line in scenario.case.stdout.splitlines():
        if not line.startswith("MOVED "):
            continue
        name, target = line[len("MOVED "):].split(" -> ")
        moved = tree / target
        if not moved.is_file():
            continue
        info = moved.stat()
        if int(info.st_mtime) != OLD_MTIME:
            problems.append(f"{target}: modification time changed (the file was copied, not moved)")
        wanted_mode = scenario.modes.get(name)
        if wanted_mode is not None and info.st_mode & 0o777 != wanted_mode:
            problems.append(f"{target}: permission bits {oct(info.st_mode & 0o777)}, expected {oct(wanted_mode)}")
    return problems


def run_scenario(command, scenario: Scenario, directory: Path):
    case = scenario.case
    blackbox.stage(directory, case)
    if (directory / "tree").is_dir():
        stage_extras(directory, scenario)
    result = blackbox.run(command, case.args, directory, case.stdin, env=case.env)
    if result is None:
        return f"case {case.name!r}: `{blackbox.command_line(case)}` did not finish within {blackbox.CASE_TIMEOUT_SECONDS} s"
    problems = blackbox.case_problems(case, result)
    if case.exit_code == 0 and not problems:
        state = tree_state(directory / "tree")
        if state != scenario.after:
            problems.append(f"folder afterwards differs; expected:\n{scenario.after}\nactual:\n{state}")
        problems += kept_file_problems(directory / "tree", scenario)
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


def restage_large(workdir):
    tree = Path(workdir) / "tree"
    for path in sorted(tree.rglob("*"), reverse=True) if tree.exists() else []:
        if path.is_dir() and not path.is_symlink():
            path.rmdir()
        else:
            path.unlink()
    tree.mkdir(parents=True, exist_ok=True)
    for index in range(LARGE_FILE_COUNT):
        group = LARGE_GROUPS[index % len(LARGE_GROUPS)]
        (tree / f"file-{index:05d}.{group}").write_text("" if index % 50 == 0 else f"line {index}\n")


def large(workdir):
    restage_large(workdir)
    return ["tree"], None
