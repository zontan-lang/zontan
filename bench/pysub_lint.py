import ast
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Optional

TASKS = Path(__file__).resolve().parent / "tasks"
PRELUDE_NAMES = {"Ok", "Err", "uses", "unreachable", "mark"}
MUTATING_METHODS = {"append", "extend", "insert", "pop", "remove", "clear", "sort", "reverse", "update",
                    "setdefault", "add", "discard", "popitem"}
BUILTIN_EFFECTS = {"print": "io", "input": "io", "open": "fs"}
FORBIDDEN_NODES = {ast.Global: "global", ast.Nonlocal: "nonlocal", ast.Yield: "yield", ast.YieldFrom: "yield",
                   ast.AsyncFunctionDef: "async", ast.With: "with", ast.Delete: "del"}


def interface_names(task_md: str) -> set:
    section = task_md.split("## Interface (Python)", 1)[-1]
    return set(re.findall(r"^(?:class|def)\s+(\w+)", section, re.M))


def declared_effects(function: ast.FunctionDef) -> Optional[set]:
    for decorator in function.decorator_list:
        if isinstance(decorator, ast.Call) and getattr(decorator.func, "id", None) == "uses":
            return {arg.value for arg in decorator.args if isinstance(arg, ast.Constant)}
    return None


def is_frozen_dataclass(node: ast.ClassDef) -> bool:
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Call) and getattr(decorator.func, "id", None) == "dataclass":
            return any(k.arg == "frozen" and getattr(k.value, "value", False) is True for k in decorator.keywords)
    return False


def root_name(node: ast.AST) -> Optional[str]:
    while isinstance(node, (ast.Attribute, ast.Subscript)):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


IO_STREAMS = {"stdin", "stdout", "stderr"}


def called_name(call: ast.Call) -> Optional[str]:
    if isinstance(call.func, ast.Name):
        return call.func.id
    stream = call.func.value if isinstance(call.func, ast.Attribute) else None
    if isinstance(stream, ast.Attribute) and stream.attr in IO_STREAMS and root_name(stream) == "sys":
        return "sys"
    return None


def is_generic_base(base: ast.AST) -> bool:
    return isinstance(base, ast.Subscript) and getattr(base.value, "id", None) == "Generic"


def function_violations(function: ast.FunctionDef, boundary: bool) -> list:
    found = []
    args = function.args
    every_arg = args.posonlyargs + args.args + args.kwonlyargs
    if any(arg.annotation is None for arg in every_arg) or function.returns is None:
        found.append("unannotated")
    if args.vararg or args.kwarg or args.defaults or any(args.kw_defaults):
        found.append("defaults_or_varargs")
    params = {arg.arg for arg in every_arg}
    for node in ast.walk(function):
        if isinstance(node, (ast.Raise, ast.Try)) and not boundary:
            found.append("raise_or_try")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in MUTATING_METHODS and root_name(node.func.value) in params:
                found.append("mutates_parameter")
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, (ast.Attribute, ast.Subscript)) and root_name(target) in params:
                    found.append("mutates_parameter")
    return found


def effect_violations(functions: dict) -> list:
    found = []
    for name, function in functions.items():
        declared = declared_effects(function) or set()
        needed = set()
        for node in ast.walk(function):
            if not isinstance(node, ast.Call):
                continue
            callee = called_name(node)
            if callee in BUILTIN_EFFECTS:
                needed.add(BUILTIN_EFFECTS[callee])
            elif callee == "sys":
                needed.add("io")
            elif callee in functions and callee != name:
                needed |= declared_effects(functions[callee]) or set()
        if not needed <= declared:
            found.append("missing_uses")
    return found


def lint(code: str, boundary_names: set) -> list:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return ["syntax_error"]
    found = []
    top_names = {getattr(node, "name", None) for node in tree.body}
    if not {"Ok", "Err", "uses"} <= top_names:
        found.append("missing_prelude")
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name not in PRELUDE_NAMES:
            found += function_violations(node, node.name in boundary_names)
        if isinstance(node, ast.ClassDef) and node.name not in PRELUDE_NAMES | boundary_names:
            has_methods = any(isinstance(item, ast.FunctionDef) for item in node.body)
            inherits = any(not is_generic_base(base) for base in node.bases)
            if not is_frozen_dataclass(node) or inherits or has_methods:
                found.append("non_frozen_or_class_with_methods")
    found += effect_violations({k: v for k, v in functions.items() if k not in PRELUDE_NAMES})
    for node in ast.walk(tree):
        for kind, label in FORBIDDEN_NODES.items():
            if isinstance(node, kind):
                found.append(label)
        if isinstance(node, ast.Compare):
            for op, right in zip(node.ops, node.comparators):
                if isinstance(op, (ast.Is, ast.IsNot)) and not (isinstance(right, ast.Constant) and right.value is None):
                    found.append("is_not_none")
    return found


def lint_results(path: Path) -> str:
    per_rule = Counter()
    files = clean = 0
    for line in path.read_text().splitlines():
        record = json.loads(line)
        if record.get("language") != "pysub" or not record.get("attempts"):
            continue
        code = record["attempts"][-1]["code"] or ""
        boundary = interface_names((TASKS / record["task"] / "task.md").read_text())
        found = lint(code, boundary)
        files += 1
        clean += not found
        per_rule.update(set(found))
    rules = ", ".join(f"{rule} {count}" for rule, count in per_rule.most_common()) or "none"
    return f"{files} final solutions, {clean} clean; files breaking each rule: {rules}"


def demo() -> None:
    prelude = "class Ok: pass\nclass Err: pass\ndef uses(*e): pass\n"
    good = prelude + (
        "@dataclass(frozen=True)\nclass P:\n    x: int\n"
        "@dataclass(frozen=True)\nclass Got(Generic[T]):\n    x: T\n"
        "def deep() -> None:\n    sys.setrecursionlimit(5000)\n"
        "@uses('io')\ndef show(p: P) -> None:\n    print(p.x)\n"
        "@uses('io')\ndef main(xs: list[int]) -> None:\n    out = []\n    out.append(1)\n    show(P(1))\n"
        "def run(s: str) -> int:\n    raise ValueError(s)\n"
    )
    assert lint(good, {"run"}) == [], lint(good, {"run"})
    bad = prelude + (
        "class P:\n    def f(self) -> None: pass\n"
        "def show(xs, n: int = 1) -> None:\n    xs.append(n)\n    print(n)\n    raise ValueError()\n"
        "def g(x: int) -> bool:\n    return x is 1\n"
        "def h() -> str:\n    return sys.stdin.read()\n"
    )
    assert sorted(set(lint(bad, set()))) == ["defaults_or_varargs", "is_not_none", "missing_uses",
                                              "mutates_parameter", "non_frozen_or_class_with_methods",
                                              "raise_or_try", "unannotated"], lint(bad, set())


if __name__ == "__main__":
    demo()
    for result_file in sys.argv[1:]:
        print(f"{result_file}: {lint_results(Path(result_file))}")
