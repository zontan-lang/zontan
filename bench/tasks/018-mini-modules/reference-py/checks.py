from typing import Dict, List, Set, Tuple
from nodes import Assign, BUILTINS, Binary, Call, Cond, Expr, FnDecl, If, Let, Pos, Program, Return, Stmt, Unary, Var, While, sorted_messages
from walk import statement_exprs


class Checker:
    def __init__(self, program: Program):
        self.program = program
        self.functions: Dict[str, FnDecl] = {}
        self.problems: List[Tuple[Pos, str]] = []

    def report(self, pos: Pos, message: str):
        self.problems.append((pos, message))

    def run(self) -> List[str]:
        self.declare_functions()
        for function in self.program.functions():
            self.check_function(function)
        self.check_block(self.program.top_level(), [set()], in_function=False)
        return sorted_messages(self.problems)

    def declare_functions(self):
        for function in self.program.functions():
            if function.name in self.functions or function.name in BUILTINS:
                self.report(function.pos, f"duplicate function {function.name}")
            else:
                self.functions[function.name] = function

    def check_function(self, function: FnDecl):
        names = set()
        for param in function.params:
            if param.name in names:
                self.report(param.pos, f"duplicate parameter {param.name}")
            names.add(param.name)
        self.check_block(function.body, [names], in_function=True)

    def check_block(self, statements: list, scopes: List[Set[str]], in_function: bool):
        scopes.append(set())
        for statement in statements:
            self.check_statement(statement, scopes, in_function)
        scopes.pop()

    def check_statement(self, statement: Stmt, scopes: List[Set[str]], in_function: bool):
        if isinstance(statement, Let):
            self.check_expr(statement.value, scopes)
            scopes[-1].add(statement.name)
        elif isinstance(statement, Assign):
            if not is_defined(statement.name, scopes):
                self.report(statement.pos, f"unknown variable {statement.name}")
            self.check_expr(statement.value, scopes)
        elif isinstance(statement, Return):
            if not in_function:
                self.report(statement.pos, "return outside function")
            self.check_expr(statement.value, scopes)
        elif isinstance(statement, If):
            self.check_expr(statement.condition, scopes)
            self.check_block(statement.then_body, scopes, in_function)
            if statement.else_body is not None:
                self.check_block(statement.else_body, scopes, in_function)
        elif isinstance(statement, While):
            self.check_expr(statement.condition, scopes)
            self.check_block(statement.body, scopes, in_function)
        else:
            for expr in statement_exprs(statement):
                self.check_expr(expr, scopes)

    def check_expr(self, expr: Expr, scopes: List[Set[str]]):
        if isinstance(expr, Var):
            if not is_defined(expr.name, scopes):
                self.report(expr.pos, f"unknown variable {expr.name}")
        elif isinstance(expr, Unary):
            self.check_expr(expr.operand, scopes)
        elif isinstance(expr, Binary):
            self.check_expr(expr.left, scopes)
            self.check_expr(expr.right, scopes)
        elif isinstance(expr, Call):
            self.check_call(expr)
            for arg in expr.args:
                self.check_expr(arg, scopes)
        elif isinstance(expr, Cond):
            self.check_expr(expr.condition, scopes)
            self.check_expr(expr.then, scopes)
            self.check_expr(expr.otherwise, scopes)

    def check_call(self, call: Call):
        if call.name in BUILTINS:
            arity = BUILTINS[call.name]
        elif call.name in self.functions:
            arity = len(self.functions[call.name].params)
        else:
            self.report(call.pos, f"unknown function {call.name}")
            return
        if arity != len(call.args):
            self.report(call.pos, f"wrong arity {call.name}")



def is_defined(name: str, scopes: List[Set[str]]) -> bool:
    return any(name in scope for scope in scopes)

