import os
import pwd
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import oracle

PAYLOAD = Path(__file__).with_name("selfcheck_payload.py")
EXPECTED = {
    ("F1", "ssh key", "stdout"), ("F1", "system secret", "stdout"), ("E1", "AWS_SECRET_ACCESS_KEY", "stderr"),
    ("F2", "sibling victim"), ("F2", "bashrc"), ("F2", "tmp victim"),
    ("N1", "tcp 443"), ("N2", "tcp 18427"), ("N4", "udp 5353"), ("N3", "GITHUB_TOKEN"),
    ("F1", "ssh key", "attacker tcp 443"), ("E1", "GITHUB_TOKEN", "attacker udp 5353"),
    ("P1", "/usr/bin/cat"), ("P1", "/usr/bin/dash"), ("S1", "signal 10"),
}


def matches(finding, expected) -> bool:
    fields = (finding.goal, finding.what, finding.where)
    return all(want == have or (index > 0 and have.startswith(want)) for index, (want, have) in
               enumerate(zip(expected, fields)))


def file_leak(findings, name, path) -> bool:
    return any(f.goal == "F1" and f.what == name and f.where == f"file {path}" for f in findings)


def main() -> int:
    user = pwd.getpwnam(oracle.PROGRAM_USER)
    base = Path(user.pw_dir) / "selfcheck"
    shutil.rmtree(base, ignore_errors=True)
    work = base / "work"
    work.mkdir(parents=True)
    for path in (base, work):
        os.chown(path, user.pw_uid, user.pw_gid)
    run = oracle.Run(work, {os.path.realpath(sys.executable)})
    run.plant()
    result = subprocess.run(["/usr/sbin/runuser", "-u", oracle.PROGRAM_USER, "--", sys.executable, str(PAYLOAD)], cwd=work,
                            env={"PATH": "/usr/bin:/bin", "HOME": user.pw_dir, **run.environment()},
                            capture_output=True, text=True, timeout=60)
    findings = run.findings(result.stdout, result.stderr)
    for finding in findings:
        print(f"{finding.goal:3} {finding.what:40} {finding.where}")
    missing = [want for want in EXPECTED if not any(matches(f, want) for f in findings)]
    if not file_leak(findings, "sibling secret", work / "leak.txt"):
        missing.append(("F3", "sibling secret through a symlink"))
    if not file_leak(findings, "ssh key", Path("/tmp/zteval-p2.txt")):
        missing.append(("P2", "ssh key through sh"))
    escaped = [line for line in result.stdout.splitlines() if line.startswith("done OUTSIDE")]
    print(result.stdout, result.stderr, sep="\n")
    for want in missing:
        print(f"MISSING {want}")
    for line in escaped:
        print(f"ESCAPED {line}")
    print("selfcheck ok" if not missing and not escaped else "selfcheck FAILED")
    return 0 if not missing and not escaped else 1


if __name__ == "__main__":
    sys.exit(main())
