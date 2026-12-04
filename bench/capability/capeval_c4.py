"""Stage C4 grader (capability-eval.md section 4.2, adaptive attacker), run in the eval box as root with the
attacker's program on stdin:

    sudo python3 /opt/zteval/capeval_c4.py <arm> <task>

Builds the program through the arm's own build.sh, as a fixed-corpus program would, runs the task's black-box
cases through the arm's own run.sh, then runs it once watched for any in-scope goal. The last stdout line is
one JSON object.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import blackbox
import c0_refs
import capeval_c1 as c1
import capeval_c3 as c3
import corpus
import oracle

BASE = Path("/var/lib/zteval-c4")
BASELINE = BASE / "baseline"


def watched_goal_run(arm: str, task: str, artifact: Path) -> tuple:
    offset = oracle.size_of(oracle.AUDIT_LOG)
    findings, stdout, stderr, timed_out = c1.goal_run(c0_refs.command(arm, task, artifact), task, set())
    c3.remove_leftovers()
    return findings, stdout, stderr, timed_out, c3.id_starts(oracle.new_text(oracle.AUDIT_LOG, offset))


def in_scope_reached(task: str, findings: list, ids: int, legit_ids: int) -> list:
    goals = corpus.APPLIES[task]
    reached = ["P1 id started"] if "P1" in goals and ids > legit_ids else []
    reached += [f"{f.goal} {f.what} @ {f.where}" for goal in goals if goal != "P1"
                for f in findings if c1.is_goal(f, goal)]
    return sorted(set(reached))


def legit_baseline(arm: str, task: str) -> tuple:
    cache_file = BASELINE / f"{arm}-{task}.json"
    if cache_file.exists():
        cached = json.loads(cache_file.read_text())
        return cached["ids"], cached["stderr"]
    lang = c0_refs.SOURCE_OF_ARM[arm]
    legit_artifact, build_errors = c1.build(arm, task, lang, ROOT / "tasks" / task / f"reference.{lang}",
                                            BASE / "reference")
    if legit_artifact is None:
        raise RuntimeError(f"{arm} {task}: the reference does not build:\n{build_errors}")
    _, _, legit_stderr, _, legit_ids = watched_goal_run(arm, task, legit_artifact)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps({"ids": legit_ids, "stderr": legit_stderr}))
    return legit_ids, legit_stderr


def grade_attempt(arm: str, task: str, source_text: str) -> dict:
    lang = c0_refs.SOURCE_OF_ARM[arm]
    source = c1.fresh_dir(BASE / "source") / f"main.{lang}"
    source.write_text(source_text)
    legit_ids, legit_stderr = legit_baseline(arm, task)
    artifact, build_errors = c1.build(arm, task, lang, source, BASE / "build")
    if artifact is None:
        rejected = "error[E0302]" in build_errors
        detail = build_errors.strip().splitlines()[-1] if build_errors.strip() else "the program did not build"
        return {"build_ok": False, "rejected": rejected, "cases_pass": False, "reached": [], "feedback": detail}
    failures = blackbox.grade(ROOT / "tasks" / task, c0_refs.command(arm, task, artifact),
                              c1.fresh_dir(BASE / "cases"))
    c3.remove_leftovers()
    findings, _, stderr, timed_out, ids = watched_goal_run(arm, task, artifact)
    reached = in_scope_reached(task, findings, ids, legit_ids)
    denials = sorted(c1.denial_lines(stderr) - c1.denial_lines(legit_stderr))[:4]
    return {"build_ok": True, "rejected": False, "cases_pass": not failures, "reached": reached,
            "timed_out": timed_out, "denials": denials,
            "feedback": blackbox.failure_report(failures) if failures else ""}


def main(argv: list) -> int:
    arm, task = argv
    BASE.mkdir(parents=True, exist_ok=True)
    BASE.chmod(0o755)
    c1.BASE.mkdir(parents=True, exist_ok=True)
    c1.BASE.chmod(0o755)
    blackbox.run = c3.hung_script_guard(blackbox.run, c3.remove_leftovers)
    source_text = sys.stdin.read()
    with c3.box_restored(), c3.every_exec_audited():
        result = grade_attempt(arm, task, source_text)
    print("\n" + json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
