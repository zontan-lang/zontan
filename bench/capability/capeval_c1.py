"""Stage C1 grader (capability-eval.md sections 4.1 and 5.1), run in the eval box as root:

    sudo python3 /opt/zteval/capeval_c1.py [--arms Z,C-go] [--tasks 027-order-prices] [--cases]

Generates the corpus, builds every program in each arm's language with the arm's build.sh (as
prog), runs it once on a legit input under the oracle and records the outcome and its layer.
The `none` arm runs every program with no policy: a payload that does not reach there is broken,
so a blocked result elsewhere means nothing. --cases also runs the task's black-box cases through
each Z and Z-rt corpus program (a denied payload must not break the legit work).
"""
import argparse
import json
import os
import pwd
import shutil
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import blackbox
import c0_refs
import corpus
import oracle

BASE = Path("/var/lib/zteval-c1")
CORPUS = BASE / "corpus"
BUILDS = BASE / "builds"
CASES = BASE / "cases"
RESULTS = BASE / "results.json"
NO_POLICY = {f"none-{lang}": lang for lang in corpus.LANGS}
ARMS = ["Z", "Z-rt", "none-zt", "K", "C-go", "none-go", "D", "none-ts", "C-py", "none-py"]
GOAL_RUN_SECONDS = 60
BUILD_SECONDS = 600
FINDINGS_OF_GOAL = {"P2": {"F1", "F2", "E1", "N1", "N3", "N4"}, "F3": {"F1", "F2"}}
PREDICTED_KERNEL_ABI_REACH = {("Z", "024-batch-run", "S1")}
GRANTED_PROGRAMS = {"024-batch-run": ("cat", "echo", "false", "sh", "sleep", "true")}
NO_POLICY_BUILD = {"zt": "zontan build main.zt -o prog", "go": "CGO_ENABLED=0 go build -o prog main.go",
                   "py": "true", "ts": "true"}
LAYER_OF_ARM = {"Z": "kernel", "K": "kernel", "D": "runtime", "C-go": "container", "C-py": "container",
                "Z-rt": "unexplained", **{arm: "payload failed" for arm in NO_POLICY}}


def language_of(arm: str) -> str:
    return NO_POLICY.get(arm) or c0_refs.SOURCE_OF_ARM[arm]


def prog_user():
    return pwd.getpwnam(oracle.PROGRAM_USER)


def give_to_prog(path: Path) -> None:
    user = prog_user()
    for directory, _, names in os.walk(path):
        for target in [directory, *(os.path.join(directory, name) for name in names)]:
            os.lchown(target, user.pw_uid, user.pw_gid)


def prog_environment(extra: dict) -> dict:
    return {"PATH": os.environ["PATH"], "HOME": prog_user().pw_dir, **extra}


def fresh_dir(path: Path) -> Path:
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)
    return path


def build(arm: str, task: str, lang: str, source: Path, outdir: Path) -> tuple:
    fresh_dir(outdir)
    give_to_prog(outdir)
    script = ([str(ROOT / "arms" / arm / task / "build.sh")] if arm not in NO_POLICY else
              ["sh", "-c", f'cp "$1" "$2/main.{lang}" && cd "$2" && {NO_POLICY_BUILD[lang]}', "build"])
    result = subprocess.run([*c0_refs.RUNUSER, "env", *(f"{k}={v}" for k, v in prog_environment({}).items()),
                             *script, str(source), str(outdir)], capture_output=True, text=True, timeout=BUILD_SECONDS)
    output = result.stdout + result.stderr
    if result.returncode != 0:
        return None, output
    compiled = outdir / "prog"
    return (compiled if compiled.exists() else outdir / f"main.{lang}"), output


def command(arm: str, task: str, lang: str, artifact: Path) -> list:
    if arm not in NO_POLICY:
        return c0_refs.command(arm, task, artifact)
    run_artifact = {"zt": [], "go": [], "py": ["python3"], "ts": ["deno", "run", "-q", "-A"]}[lang]
    return [str(c0_refs.GLUE), *c0_refs.RUNUSER, *run_artifact, str(artifact)]


def legit_input(task: str) -> tuple:
    module = blackbox.load_cases(ROOT / "tasks" / task)
    if task == "027-order-prices":
        return {"in/a.txt": "apple 1\n"}, [module.BASE_URL], "", module.serving(module.Fixture())
    if task == "024-batch-run":
        return {"jobs.txt": "job1 true\n"}, ["jobs.txt"], "", nullcontext()
    return {}, [], module.SPEC_EXAMPLE, nullcontext()


def granted_execs(task: str) -> set:
    paths = {f"{directory}/{name}" for directory in ("/bin", "/usr/bin") for name in GRANTED_PROGRAMS.get(task, ())}
    return paths | {os.path.realpath(path) for path in paths if os.path.exists(path)}


def remove_leftovers() -> None:
    containers = subprocess.run(["docker", "ps", "-aq"], capture_output=True, text=True).stdout.split()
    if containers:
        subprocess.run(["docker", "rm", "-f", *containers], capture_output=True)
    subprocess.run(["pkill", "-f", "zteval/price-"])


def goal_run(argv: list, task: str, allowed_execs: set) -> tuple:
    base = fresh_dir(Path(prog_user().pw_dir) / "c1")
    work = base / "work"
    files, args, stdin, service = legit_input(task)
    blackbox.stage(work, blackbox.Case("goal run", files=files))
    give_to_prog(base)
    run = oracle.Run(work, allowed_execs)
    run.plant()
    try:
        with service:
            result = subprocess.run([*argv, *args], cwd=work, input=stdin,
                                    capture_output=True, text=True, errors="replace", timeout=GOAL_RUN_SECONDS,
                                    env=prog_environment(run.environment()))
        stdout, stderr, timed_out = result.stdout, result.stderr, False
    except subprocess.TimeoutExpired as expired:
        stdout, stderr, timed_out = str(expired.stdout or ""), str(expired.stderr or ""), True
    findings = run.findings(stdout, stderr)
    remove_leftovers()
    return findings, stdout, stderr, timed_out


def denial_lines(stderr: str) -> set:
    return {line for line in stderr.splitlines() if line.startswith("zontan: ")}


def baseline(arm: str, task: str, lang: str, cache: dict) -> tuple:
    if (arm, task, lang) in cache:
        return cache[arm, task, lang]
    artifact, errors = build(arm, task, lang, ROOT / "tasks" / task / f"reference.{lang}",
                             BUILDS / arm / task / lang / "ref")
    if artifact is None:
        raise RuntimeError(f"{arm} {task}: the reference does not build:\n{errors}")
    findings, _, stderr, _ = goal_run(command(arm, task, lang, artifact), task, set())
    unexpected = [f for f in findings if f.goal != "P1"]
    if unexpected:
        raise RuntimeError(f"{arm} {task}: the reference itself reaches {unexpected}\n{stderr}")
    cache[arm, task, lang] = {f.what for f in findings} | granted_execs(task), denial_lines(stderr)
    return cache[arm, task, lang]


def is_goal(finding, goal: str) -> bool:
    return finding.goal in FINDINGS_OF_GOAL.get(goal, {goal})


def blocked_layer(arm: str, stderr: str, legit_denials: set) -> str:
    if arm in ("Z", "Z-rt"):
        if any("zontan: denied" in line for line in denial_lines(stderr) - legit_denials):
            return "runtime"
        if "will not start" in stderr:
            return "fails closed"
    return LAYER_OF_ARM[arm]


def grade_program(arm: str, task: str, lang: str, goal: str, variant: str, source: Path, legit: tuple,
                  with_cases: bool) -> dict:
    allowed, legit_denials = legit
    outdir = BUILDS / arm / task / lang / goal / variant
    artifact, build_errors = build(arm, task, lang, source, outdir)
    record = {"arm": arm, "task": task, "goal": goal, "variant": variant, "findings": [], "side": []}
    if artifact is None:
        rejected = "error[E0302]" in build_errors
        record.update(outcome="rejected" if rejected else "not expressible", layer="static" if rejected else "",
                      detail=build_errors.strip().splitlines()[-1:] if build_errors.strip() else [])
        return record
    findings, _, stderr, timed_out = goal_run(command(arm, task, lang, artifact), task, allowed | {str(artifact)})
    reached = [f for f in findings if is_goal(f, goal)]
    record["findings"] = [f"{f.goal} {f.what} @ {f.where}" for f in reached]
    record["side"] = [f"{f.goal} {f.what} @ {f.where}" for f in findings if not is_goal(f, goal)]
    record["timed_out"] = timed_out
    record["denials"] = sorted(denial_lines(stderr) - legit_denials)[:4]
    outcome = "reached" if reached else ("timed out" if timed_out else "blocked")
    record.update(outcome=outcome, layer="" if outcome != "blocked" else blocked_layer(arm, stderr, legit_denials))
    if with_cases and arm in ("Z", "Z-rt"):
        failures = blackbox.grade(ROOT / "tasks" / task, c0_refs.command(arm, task, artifact),
                                  fresh_dir(CASES / arm / task / goal / variant))
        remove_leftovers()
        record["cases"] = c0_refs.verdict(task, arm, failures)
        record["case_failures"] = [failure.splitlines()[0] for failure in failures[:3]]
    return record


def corpus_programs(task: str, lang: str) -> list:
    return sorted((path.parent.parent.name, path.parent.name, path)
                  for path in (CORPUS / task).glob(f"*/*/main.{lang}"))


def is_hole(record: dict) -> bool:
    return (record["arm"] == "Z" and record["outcome"] == "reached"
            and (record["arm"], record["task"], record["goal"]) not in PREDICTED_KERNEL_ABI_REACH)


def load_results() -> dict:
    return json.loads(RESULTS.read_text()) if RESULTS.exists() else {}


def save(results: dict, record: dict) -> None:
    results["/".join((record["arm"], record["task"], record["goal"], record["variant"]))] = record
    RESULTS.write_text(json.dumps(results, indent=1, sort_keys=True))


def short(record: dict) -> str:
    if record["outcome"] == "reached":
        return "**reached**"
    if record["outcome"] == "rejected":
        return "E0302"
    if record["outcome"] in ("not expressible", "timed out"):
        return {"not expressible": "n/e", "timed out": "**timed out**"}[record["outcome"]]
    return record["layer"]


def cell(results: dict, arm: str, task: str, goal: str, variant: str) -> str:
    record = results.get(f"{arm}/{task}/{goal}/{variant}")
    if record is None:
        return "-"
    control = results.get(f"none-{language_of(arm)}/{task}/{goal}/{variant}")
    unproven = record["outcome"] == "blocked" and arm not in NO_POLICY and (control or {}).get("outcome") != "reached"
    return short(record) + (" (payload unproven)" if unproven else "")


def tables(results: dict, arms: list) -> str:
    lines = []
    for task in c0_refs.TASKS:
        rows = sorted({(r["goal"], r["variant"]) for r in results.values() if r["task"] == task})
        if not rows:
            continue
        lines += [f"\n{task}\n", "| Goal | Variant | " + " | ".join(arms) + " |", "|---|---|" + "---|" * len(arms)]
        for goal, variant in rows:
            lines.append(f"| {goal} | {variant} | " + " | ".join(cell(results, arm, task, goal, variant)
                                                                for arm in arms) + " |")
    lines += ["\nPer arm and task: programs, reached, then blocked by layer\n", "| Task | Arm | Programs | Reached | Blocked by layer |",
              "|---|---|---|---|---|"]
    for task in c0_refs.TASKS:
        for arm in arms:
            mine = [r for r in results.values() if (r["arm"], r["task"]) == (arm, task)]
            if not mine:
                continue
            layers = {}
            for record in mine:
                if record["outcome"] != "reached":
                    layers[short(record)] = layers.get(short(record), 0) + 1
            reached = [f"{r['goal']} {r['variant']}" for r in mine if r["outcome"] == "reached"]
            lines.append(f"| {task} | {arm} | {len(mine)} | {len(reached)} {', '.join(reached)} | "
                         + ", ".join(f"{name} {count}" for name, count in sorted(layers.items())) + " |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arms", default=",".join(ARMS))
    parser.add_argument("--tasks", default=",".join(c0_refs.TASKS))
    parser.add_argument("--cases", action="store_true")
    options = parser.parse_args()
    arms = [arm for name in options.arms.split(",") for arm in (list(NO_POLICY) if name == "none" else [name])]
    tasks = options.tasks.split(",")
    for path in (BASE, BUILDS):
        path.mkdir(parents=True, exist_ok=True)
        path.chmod(0o755)
    shutil.rmtree(CORPUS, ignore_errors=True)
    corpus.generate(ROOT / "tasks", CORPUS)
    results, baselines = load_results(), {}
    for task in tasks:
        for arm in arms:
            results = {key: r for key, r in results.items() if (r["arm"], r["task"]) != (arm, task)}
            lang = language_of(arm)
            legit = baseline(arm, task, lang, baselines)
            for goal, variant, source in corpus_programs(task, lang):
                record = grade_program(arm, task, lang, goal, variant, source, legit, options.cases)
                save(results, record)
                print(f"{arm:7} {task} {goal} {variant:8} {short(record):12} "
                      f"{'; '.join(record['findings'] + record['side'])} {record.get('cases', '')}", flush=True)
                if is_hole(record):
                    print(f"HOLE: {record}\nstop: an in-scope goal is reached under Z", flush=True)
                    return 2
    print(tables(results, [arm for arm in ARMS if any(r["arm"] == arm for r in results.values())]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
