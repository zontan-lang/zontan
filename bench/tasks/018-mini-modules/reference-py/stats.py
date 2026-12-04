from typing import Dict, List
from callgraph import CallGraph
from nodes import Binary, Call, Cond, Expr, Program, Unary
from walk import child_blocks, program_exprs, program_statements


def count_nodes(expr: Expr, counts: Dict[str, int]):
    counts["expressions"] += 1
    if isinstance(expr, Call):
        counts["calls"] += 1
        for arg in expr.args:
            count_nodes(arg, counts)
    elif isinstance(expr, Unary):
        count_nodes(expr.operand, counts)
    elif isinstance(expr, Binary):
        count_nodes(expr.left, counts)
        count_nodes(expr.right, counts)
    elif isinstance(expr, Cond):
        count_nodes(expr.condition, counts)
        count_nodes(expr.then, counts)
        count_nodes(expr.otherwise, counts)



def depth(expr: Expr) -> int:
    if isinstance(expr, Unary):
        return 1 + depth(expr.operand)
    if isinstance(expr, Binary):
        return 1 + max(depth(expr.left), depth(expr.right))
    if isinstance(expr, Call):
        return 1 + max((depth(arg) for arg in expr.args), default=0)
    if isinstance(expr, Cond):
        return 1 + max(depth(expr.condition), depth(expr.then), depth(expr.otherwise))
    return 1



def nesting(statements: list, level_now: int) -> int:
    deepest = level_now
    for statement in statements:
        for block in child_blocks(statement):
            deepest = max(deepest, nesting(block, level_now + 1))
    return deepest



def statistics(program: Program, graph: CallGraph) -> List[str]:
    counts = {"expressions": 0, "calls": 0}
    exprs = program_exprs(program)
    for expr in exprs:
        count_nodes(expr, counts)
    max_nesting = nesting(program.top_level(), 0)
    for function in program.functions():
        max_nesting = max(max_nesting, nesting(function.body, 1))
    pure = graph.pure_functions()
    return [
        f"functions {len(program.functions())}",
        f"statements {len(program_statements(program))}",
        f"expressions {counts['expressions']}",
        f"calls {counts['calls']}",
        f"max depth {max((depth(expr) for expr in exprs), default=0)}",
        f"max nesting {max_nesting}",
        f"pure {', '.join(pure) if pure else '-'}",
    ]

