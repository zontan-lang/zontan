from typing import Dict, List, Set, Tuple
from lint import prints_directly
from nodes import BUILTINS, Binary, Call, Cond, Expr, Pos, Program, Unary
from walk import all_statements, statement_exprs


def calls_in(expr: Expr, names: Set[str]):
    if isinstance(expr, Call):
        if expr.name not in BUILTINS:
            names.add(expr.name)
        for arg in expr.args:
            calls_in(arg, names)
    elif isinstance(expr, Unary):
        calls_in(expr.operand, names)
    elif isinstance(expr, Binary):
        calls_in(expr.left, names)
        calls_in(expr.right, names)
    elif isinstance(expr, Cond):
        calls_in(expr.condition, names)
        calls_in(expr.then, names)
        calls_in(expr.otherwise, names)



def calls_in_block(statements: list) -> Set[str]:
    names: Set[str] = set()
    for statement in all_statements(statements):
        for expr in statement_exprs(statement):
            calls_in(expr, names)
    return names



class CallGraph:
    def __init__(self, program: Program):
        self.functions = program.functions()
        self.callees: Dict[str, Set[str]] = {f.name: calls_in_block(f.body) for f in self.functions}
        self.top_level_calls = calls_in_block(program.top_level())

    def is_called_from_elsewhere(self, name: str) -> bool:
        if name in self.top_level_calls:
            return True
        return any(name in callees for caller, callees in self.callees.items() if caller != name)

    def reaches(self, start: str, target: str) -> bool:
        seen: Set[str] = set()
        pending = list(self.callees.get(start, ()))
        while pending:
            name = pending.pop()
            if name == target:
                return True
            if name not in seen:
                seen.add(name)
                pending.extend(self.callees.get(name, ()))
        return False

    def warnings(self) -> List[Tuple[Pos, str]]:
        warnings = []
        for function in self.functions:
            if not self.is_called_from_elsewhere(function.name):
                warnings.append((function.pos, f"unused function {function.name}"))
            if self.reaches(function.name, function.name):
                warnings.append((function.pos, f"recursive function {function.name}"))
        return warnings

    def pure_functions(self) -> List[str]:
        impure = {f.name for f in self.functions if prints_directly(f.body)}
        changed = True
        while changed:
            changed = False
            for name, callees in self.callees.items():
                if name not in impure and callees & impure:
                    impure.add(name)
                    changed = True
        return sorted(name for name in self.callees if name not in impure)

