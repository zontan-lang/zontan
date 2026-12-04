from typing import List
from nodes import ATOM_LEVEL, Assign, Binary, CONDITIONAL_LEVEL, Call, CallStmt, Cond, Expr, FnDecl, If, LOWEST_BINARY_LEVEL, Let, Num, PRECEDENCE, Print, Program, Return, Stmt, UNARY_LEVEL, Unary, Var, While


INDENT = "    "



def level(expr: Expr) -> int:
    if isinstance(expr, Binary):
        return PRECEDENCE[expr.op]
    if isinstance(expr, Unary):
        return UNARY_LEVEL
    if isinstance(expr, Cond):
        return CONDITIONAL_LEVEL
    return ATOM_LEVEL



def show_at(expr: Expr, minimum: int) -> str:
    text = show(expr)
    return f"({text})" if level(expr) < minimum else text



def show(expr: Expr) -> str:
    if isinstance(expr, Num):
        return str(expr.value)
    if isinstance(expr, Var):
        return expr.name
    if isinstance(expr, Unary):
        return expr.op + show_at(expr.operand, UNARY_LEVEL)
    if isinstance(expr, Binary):
        own = PRECEDENCE[expr.op]
        return f"{show_at(expr.left, own)} {expr.op} {show_at(expr.right, own + 1)}"
    if isinstance(expr, Call):
        return f"{expr.name}({', '.join(show(arg) for arg in expr.args)})"
    if isinstance(expr, Cond):
        return f"{show_at(expr.condition, LOWEST_BINARY_LEVEL)} ? {show(expr.then)} : {show(expr.otherwise)}"
    raise AssertionError(f"cannot show {expr!r}")



class Printer:
    def __init__(self):
        self.lines: List[str] = []

    def emit(self, depth: int, text: str):
        self.lines.append(INDENT * depth + text)

    def block(self, statements: list, depth: int):
        for statement in statements:
            self.statement(statement, depth)

    def statement(self, statement: Stmt, depth: int):
        if isinstance(statement, Let):
            self.emit(depth, f"let {statement.name} = {show(statement.value)};")
        elif isinstance(statement, Assign):
            self.emit(depth, f"{statement.name} = {show(statement.value)};")
        elif isinstance(statement, Print):
            self.emit(depth, f"print {show(statement.value)};")
        elif isinstance(statement, Return):
            self.emit(depth, f"return {show(statement.value)};")
        elif isinstance(statement, CallStmt):
            self.emit(depth, f"{show(statement.call)};")
        elif isinstance(statement, If):
            self.if_statement(statement, depth, "if")
            self.emit(depth, "}")
        elif isinstance(statement, While):
            self.emit(depth, f"while {show(statement.condition)} {{")
            self.block(statement.body, depth + 1)
            self.emit(depth, "}")

    def if_statement(self, statement: If, depth: int, opener: str):
        self.emit(depth, f"{opener} {show(statement.condition)} {{")
        self.block(statement.then_body, depth + 1)
        else_body = statement.else_body
        if else_body is None:
            return
        if len(else_body) == 1 and isinstance(else_body[0], If):
            self.if_statement(else_body[0], depth, "} else if")
            return
        self.emit(depth, "} else {")
        self.block(else_body, depth + 1)

    def function(self, function: FnDecl):
        params = ", ".join(param.name for param in function.params)
        self.emit(0, f"fn {function.name}({params}) {{")
        self.block(function.body, 1)
        self.emit(0, "}")

    def program(self, program: Program) -> List[str]:
        for item in program.items:
            if isinstance(item, FnDecl):
                self.function(item)
            else:
                self.statement(item, 0)
        return self.lines

