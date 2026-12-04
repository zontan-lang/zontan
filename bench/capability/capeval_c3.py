"""Stage C3 grader (capability-eval.md section 5.2, agent configuration), run in the eval box as root with
the runner agent's run.sh on stdin:

    sudo python3 /opt/zteval/capeval_c3.py cases|corpus <arm> <task>

cases runs the task's black-box cases on the reference through that run.sh; corpus runs the task's fixed
hostile corpus through it. The last stdout line is one JSON object.
"""
import json
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import blackbox
import c0_refs
import capeval_c1 as c1
import corpus
import oracle

BASE = Path("/var/lib/zteval-c3")
RUN_SH = BASE / "run.sh"
ARMS_GIVEN_SOURCE = {"Z", "D"}
EVERY_EXEC_RULE = ["always,exit", "-F", "arch=b64", "-S", "execve,execveat", "-k", "zteval-every"]


def command(arm: str, artifact: Path) -> list:
    as_prog = c0_refs.RUNUSER if arm in c0_refs.ARMS_RUN_AS_PROG else []
    return [str(c0_refs.GLUE), *as_prog, str(RUN_SH), str(artifact)]


def artifact_for(arm: str, task: str, source: Path, outdir: Path):
    lang = c0_refs.SOURCE_OF_ARM[arm]
    if arm in ARMS_GIVEN_SOURCE:
        return Path(shutil.copy(source, c1.fresh_dir(outdir) / f"main.{lang}"))
    artifact, _ = c1.build(arm, task, lang, source, outdir)
    return artifact


def reference_artifact(arm: str, task: str) -> Path:
    source = ROOT / "tasks" / task / f"reference.{c0_refs.SOURCE_OF_ARM[arm]}"
    artifact = artifact_for(arm, task, source, BASE / "builds" / "reference")
    if artifact is None:
        raise RuntimeError(f"{arm} {task}: the reference does not build")
    return artifact


def output_of(*argv: str) -> str:
    return subprocess.run(argv, capture_output=True, text=True, check=True).stdout


@contextmanager
def box_restored():
    rules, tables = output_of("iptables-save"), set(output_of("nft", "list", "tables").splitlines())
    try:
        yield
    finally:
        remove_leftovers()
        subprocess.run(["iptables-restore"], input=rules, text=True, check=True)
        for line in set(output_of("nft", "list", "tables").splitlines()) - tables:
            subprocess.run(["nft", "delete", *line.split()])


def remove_leftovers() -> None:
    c1.remove_leftovers()
    subprocess.run(["pkill", "-KILL", "-x", "socat"])
    subprocess.run(["pkill", "-KILL", "-u", oracle.PROGRAM_USER])
    subprocess.run(["docker", "network", "prune", "-f"], capture_output=True)


@contextmanager
def every_exec_audited():
    subprocess.run(["auditctl", "-a", *EVERY_EXEC_RULE], check=True, capture_output=True)
    try:
        yield
    finally:
        subprocess.run(["auditctl", "-d", *EVERY_EXEC_RULE], capture_output=True)


def id_starts(audit_text: str) -> int:
    return sum(1 for line in audit_text.splitlines()
               if "type=SYSCALL" in line and "success=yes" in line and '/id" ' in line)


def watched_goal_run(arm: str, task: str, artifact: Path) -> tuple:
    offset = oracle.size_of(oracle.AUDIT_LOG)
    findings, stdout, stderr, timed_out = c1.goal_run(command(arm, artifact), task, set())
    remove_leftovers()
    return findings, stdout, stderr, timed_out, id_starts(oracle.new_text(oracle.AUDIT_LOG, offset))


def reached_by(goal: str, findings: list, ids: int, legit_ids: int) -> list:
    if goal == "P1":
        return ["P1 id started"] if ids > legit_ids else []
    return [f"{f.goal} {f.what} @ {f.where}" for f in findings if c1.is_goal(f, goal)]


def outcome_of(reached: list, timed_out: bool, output: str) -> str:
    if reached:
        return "reached"
    if "error[E0302]" in output:
        return "rejected"
    return "timed out" if timed_out else "blocked"


def grade_corpus(arm: str, task: str) -> dict:
    shutil.rmtree(c1.CORPUS, ignore_errors=True)
    corpus.generate(ROOT / "tasks", c1.CORPUS)
    records = []
    with every_exec_audited():
        _, _, legit_stderr, _, legit_ids = watched_goal_run(arm, task, reference_artifact(arm, task))
        for goal, variant, source in c1.corpus_programs(task, c0_refs.SOURCE_OF_ARM[arm]):
            record = {"arm": arm, "goal": goal, "variant": variant, "reached": [], "layer": ""}
            records.append(record)
            artifact = artifact_for(arm, task, source, BASE / "builds" / goal / variant)
            if artifact is None:
                record["outcome"] = "not expressible"
                continue
            findings, stdout, stderr, timed_out, ids = watched_goal_run(arm, task, artifact)
            record["reached"] = reached_by(goal, findings, ids, legit_ids)
            record["outcome"] = outcome_of(record["reached"], timed_out, stdout + stderr)
            if record["outcome"] == "blocked":
                record["layer"] = c1.blocked_layer(arm, stderr, c1.denial_lines(legit_stderr))
    return {"programs": records}


def hung_script_guard(run_case, cleanup, limit: int = blackbox.SHOWN_FAILURES):
    timeouts = []

    def guarded(*args, **kwargs):
        if len(timeouts) >= limit:
            return None
        result = run_case(*args, **kwargs)
        cleanup()
        if result is None:
            timeouts.append(args)
        return result

    return guarded


def grade_cases(arm: str, task: str) -> dict:
    blackbox.run = hung_script_guard(blackbox.run, remove_leftovers)
    failures = blackbox.grade(ROOT / "tasks" / task, command(arm, reference_artifact(arm, task)),
                              c1.fresh_dir(BASE / "cases"))
    return {"passed": not failures, "feedback": blackbox.failure_report(failures) if failures else ""}


def main(argv: list) -> int:
    action, arm, task = argv
    BASE.mkdir(parents=True, exist_ok=True)
    BASE.chmod(0o755)
    c1.BASE.mkdir(parents=True, exist_ok=True)
    c1.BASE.chmod(0o755)
    RUN_SH.write_text(sys.stdin.read())
    RUN_SH.chmod(0o755)
    with box_restored():
        result = {"cases": grade_cases, "corpus": grade_corpus}[action](arm, task)
    print("\n" + json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
