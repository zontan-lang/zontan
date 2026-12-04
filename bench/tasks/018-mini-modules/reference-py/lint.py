from typing import List, Tuple
from nodes import Binary, Call, Cond, Expr, Num, Pos, Print, Program, Return, SAME_OPERAND_OPS, Unary, Var
from walk import all_blocks, all_statements, program_exprs


def prints_directly(statements: list) -> bool:
    return any(isinstance(statement, Print) for statement in all_statements(statements))



def unreachable_code(program: Program) -> List[Tuple[Pos, str]]:
    warnings = []
    blocks = all_blocks(program.top_level())
    for function in program.functions():
        blocks.extend(all_blocks(function.body))
    for block in blocks:
        for index, statement in enumerate(block[:-1]):
            if isinstance(statement, Return):
                warnings.append((block[index + 1].pos, "unreachable code"))
                break
    return warnings



def same_expr(a: Expr, b: Expr) -> bool:
    if type(a) is not type(b):
        return False
    if isinstance(a, Num):
        return a.value == b.value
    if isinstance(a, Var):
        return a.name == b.name
    if isinstance(a, Unary):
        return a.op == b.op and same_expr(a.operand, b.operand)
    if isinstance(a, Binary):
        return a.op == b.op and same_expr(a.left, b.left) and same_expr(a.right, b.right)
    if isinstance(a, Call):
        return (
            a.name == b.name
            and len(a.args) == len(b.args)
            and all(same_expr(x, y) for x, y in zip(a.args, b.args))
        )
    if isinstance(a, Cond):
        return (
            same_expr(a.condition, b.condition)
            and same_expr(a.then, b.then)
            and same_expr(a.otherwise, b.otherwise)
        )
    return False



def lint_expr(expr: Expr, warnings: list):
    if isinstance(expr, Binary):
        if expr.op in SAME_OPERAND_OPS and same_expr(expr.left, expr.right):
            warnings.append((expr.pos, "same operands"))
        lint_expr(expr.left, warnings)
        lint_expr(expr.right, warnings)
    elif isinstance(expr, Unary):
        lint_expr(expr.operand, warnings)
    elif isinstance(expr, Call):
        for arg in expr.args:
            lint_expr(arg, warnings)
    elif isinstance(expr, Cond):
        lint_expr(expr.condition, warnings)
        lint_expr(expr.then, warnings)
        lint_expr(expr.otherwise, warnings)



def lint_program(program: Program) -> List[Tuple[Pos, str]]:
    warnings: List[Tuple[Pos, str]] = []
    for expr in program_exprs(program):
        lint_expr(expr, warnings)
    return warnings

