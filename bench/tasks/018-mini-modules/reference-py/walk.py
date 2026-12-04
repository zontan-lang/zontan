from typing import List
from nodes import CallStmt, Expr, If, Program, Stmt, While


def statement_exprs(statement: Stmt) -> List[Expr]:
    if isinstance(statement, CallStmt):
        return [statement.call]
    return [statement.condition] if isinstance(statement, (If, While)) else [statement.value]



def child_blocks(statement: Stmt) -> List[list]:
    if isinstance(statement, If):
        return [statement.then_body] if statement.else_body is None else [statement.then_body, statement.else_body]
    if isinstance(statement, While):
        return [statement.body]
    return []



def all_statements(statements: list) -> list:
    found = []
    for statement in statements:
        found.append(statement)
        for block in child_blocks(statement):
            found.extend(all_statements(block))
    return found



def program_statements(program: Program) -> list:
    found = all_statements(program.top_level())
    for function in program.functions():
        found.extend(all_statements(function.body))
    return found



def program_exprs(program: Program) -> List[Expr]:
    return [expr for statement in program_statements(program) for expr in statement_exprs(statement)]



def all_blocks(statements: list) -> List[list]:
    blocks = [statements]
    for statement in statements:
        for block in child_blocks(statement):
            blocks.extend(all_blocks(block))
    return blocks

