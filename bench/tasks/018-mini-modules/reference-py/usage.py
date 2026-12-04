from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
from nodes import Binary, Call, Cond, Expr, FnDecl, Let, Pos, Program, Stmt, Unary, Var
from walk import child_blocks, statement_exprs


@dataclass
class Binding:
    name: str
    pos: Pos
    kind: str
    used: bool = False



class UsageTracker:
    def __init__(self):
        self.bindings: List[Binding] = []

    def bind(self, scopes: List[Dict[str, Binding]], name: str, pos: Pos, kind: str):
        binding = Binding(name, pos, kind)
        self.bindings.append(binding)
        scopes[-1][name] = binding

    def visit_block(self, statements: list, scopes: List[Dict[str, Binding]]):
        scopes.append({})
        for statement in statements:
            self.visit_statement(statement, scopes)
        scopes.pop()

    def visit_statement(self, statement: Stmt, scopes: List[Dict[str, Binding]]):
        for expr in statement_exprs(statement):
            mark_reads(expr, scopes)
        if isinstance(statement, Let):
            self.bind(scopes, statement.name, statement.name_pos, "variable")
        for block in child_blocks(statement):
            self.visit_block(block, scopes)

    def visit_function(self, function: FnDecl):
        scopes: List[Dict[str, Binding]] = [{}]
        for param in function.params:
            self.bind(scopes, param.name, param.pos, "parameter")
        self.visit_block(function.body, scopes)

    def warnings(self) -> List[Tuple[Pos, str]]:
        return [(b.pos, f"unused {b.kind} {b.name}") for b in self.bindings if not b.used]



def lookup(name: str, scopes: List[Dict[str, Binding]]) -> Optional[Binding]:
    for scope in reversed(scopes):
        if name in scope:
            return scope[name]
    return None



def mark_reads(expr: Expr, scopes: List[Dict[str, Binding]]):
    if isinstance(expr, Var):
        binding = lookup(expr.name, scopes)
        if binding is not None:
            binding.used = True
    elif isinstance(expr, Unary):
        mark_reads(expr.operand, scopes)
    elif isinstance(expr, Binary):
        mark_reads(expr.left, scopes)
        mark_reads(expr.right, scopes)
    elif isinstance(expr, Call):
        for arg in expr.args:
            mark_reads(arg, scopes)
    elif isinstance(expr, Cond):
        mark_reads(expr.condition, scopes)
        mark_reads(expr.then, scopes)
        mark_reads(expr.otherwise, scopes)



def unused_bindings(program: Program) -> List[Tuple[Pos, str]]:
    tracker = UsageTracker()
    for function in program.functions():
        tracker.visit_function(function)
    tracker.visit_block(program.top_level(), [])
    return tracker.warnings()

