import json
import re
import sys
from collections import defaultdict

DRAFTING = re.compile(r"\bwrit(?:e|ing)\b", re.I)
NAME_CHECK = re.compile(r"clash|collid|collision|conflicts? with|prelude names?|built-?in (?:function |type )?names?"
                        r"|reuses? a built-?in|avoiding `(?:Ok|Err|Bool|Int|Str)`", re.I)
CHECK_RESULT = re.compile(r"\bchecker\b[^.]{0,40}\b(?:came back|passed|passes|passing|is clean|reported|flagged"
                          r"|returned|found)\b|\bcheck (?:came back|passed|is clean)|only diagnostic|other diagnostics", re.I)


def paragraphs(record: dict) -> list:
    text = "\n\n".join(attempt.get("thinking") or "" for attempt in record["attempts"])
    return [p.strip() for p in text.split("\n\n") if p.strip()]


def before_first_check(paras: list) -> list:
    for index, para in enumerate(paras):
        if CHECK_RESULT.search(para):
            return paras[:index]
    return paras


def episode(record: dict) -> dict:
    paras = paragraphs(record)
    early = before_first_check(paras)
    return {
        "thinking": record["usage"].get("thinking_tokens", 0),
        "paragraphs": len(paras),
        "drafting": sum(1 for p in paras if DRAFTING.search(p)),
        "drafting_before_check": sum(1 for p in early if DRAFTING.search(p)),
        "name_checks": sum(1 for p in paras if NAME_CHECK.search(p)),
        "passed": record["passed"],
    }


COLUMNS = ["thinking", "paragraphs", "drafting", "drafting_before_check", "name_checks"]


def row(label: str, episodes: list) -> str:
    means = [sum(e[c] for e in episodes) / len(episodes) for c in COLUMNS]
    passed = sum(e["passed"] for e in episodes)
    return f"| {label} | {passed}/{len(episodes)} | " + " | ".join(f"{m:.0f}" if i == 0 else f"{m:.1f}"
                                                                   for i, m in enumerate(means)) + " |"


def report(paths: list, language: str) -> str:
    by_task = defaultdict(list)
    for path in paths:
        for line in open(path):
            record = json.loads(line)
            if record["language"] == language and "error" not in record:
                by_task[record["task"]].append(episode(record))
    lines = ["| task | passed | thinking | paragraphs | drafting | drafting before first check | name checks |",
             "|---|---|---|---|---|---|---|"]
    lines += [row(task, by_task[task]) for task in sorted(by_task)]
    lines.append(row("ALL", [e for task in by_task.values() for e in task]))
    return "\n".join(lines)


if __name__ == "__main__":
    language = "zontan"
    paths = sys.argv[1:]
    if paths and paths[0].startswith("--language="):
        language = paths.pop(0).split("=", 1)[1]
    print(report(paths, language))
