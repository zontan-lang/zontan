from typing import Dict, List
from arith import apply_binary, apply_builtin, apply_unary
from nodes import Assign, BUILTINS, Binary, Call, CallStmt, Cond, Expr, If, Let, MiniError, Num, Print, Program, Return, Stmt, Unary, Var, While, at


STEP_LIMIT = 1000



CALL_DEPTH_LIMIT = 50



class ReturnSignal(Exception):
    def __init__(self, value: int):
        super().__init__(value)
        self.value = value



class Machine:
    def __init__(self, program: Program):
        self.functions = {f.name: f for f in reversed(program.functions())}
        self.output: List[str] = []
        self.steps = 0
        self.depth = 0

    def step(self):
        self.steps += 1
        if self.steps > STEP_LIMIT:
            raise MiniError("step limit")

    def run(self, program: Program) -> List[str]:
        try:
            self.block(program.top_level(), [])
        except MiniError as error:
            self.output.append(f"error {error.message}")
        return self.output

    def block(self, statements: list, scopes: List[Dict[str, int]]):
        scopes.append({})
        try:
            for statement in statements:
                self.statement(statement, scopes)
        finally:
            scopes.pop()

    def statement(self, statement: Stmt, scopes: List[Dict[str, int]]):
        self.step()
        if isinstance(statement, Let):
            scopes[-1][statement.name] = self.evaluate(statement.value, scopes)
        elif isinstance(statement, Assign):
            value = self.evaluate(statement.value, scopes)
            for scope in reversed(scopes):
                if statement.name in scope:
                    scope[statement.name] = value
                    break
        elif isinstance(statement, Print):
            self.output.append(str(self.evaluate(statement.value, scopes)))
        elif isinstance(statement, Return):
            raise ReturnSignal(self.evaluate(statement.value, scopes))
        elif isinstance(statement, CallStmt):
            self.evaluate(statement.call, scopes)
        elif isinstance(statement, If):
            if self.evaluate(statement.condition, scopes) != 0:
                self.block(statement.then_body, scopes)
            elif statement.else_body is not None:
                self.block(statement.else_body, scopes)
        elif isinstance(statement, While):
            while self.evaluate(statement.condition, scopes) != 0:
                self.block(statement.body, scopes)
                self.step()

    def call(self, call: Call, scopes: List[Dict[str, int]]) -> int:
        args = [self.evaluate(arg, scopes) for arg in call.args]
        if call.name in BUILTINS:
            return apply_builtin(call.name, args)
        if self.depth >= CALL_DEPTH_LIMIT:
            raise MiniError(at(call.pos, "call depth"))
        function = self.functions[call.name]
        frame = [{param.name: value for param, value in zip(function.params, args)}]
        self.depth += 1
        try:
            self.block(function.body, frame)
        except ReturnSignal as signal:
            return signal.value
        finally:
            self.depth -= 1
        return 0

    def evaluate(self, expr: Expr, scopes: List[Dict[str, int]]) -> int:
        if isinstance(expr, Num):
            return expr.value
        if isinstance(expr, Var):
            return lookup_value(expr.name, scopes)
        if isinstance(expr, Unary):
            return apply_unary(expr.op, self.evaluate(expr.operand, scopes))
        if isinstance(expr, Binary):
            return self.binary(expr, scopes)
        if isinstance(expr, Call):
            return self.call(expr, scopes)
        if isinstance(expr, Cond):
            chosen = expr.then if self.evaluate(expr.condition, scopes) != 0 else expr.otherwise
            return self.evaluate(chosen, scopes)
        raise AssertionError(f"cannot evaluate {expr!r}")

    def binary(self, expr: Binary, scopes: List[Dict[str, int]]) -> int:
        left = self.evaluate(expr.left, scopes)
        if expr.op == "&&" and left == 0:
            return 0
        if expr.op == "||" and left != 0:
            return 1
        right = self.evaluate(expr.right, scopes)
        if expr.op in ("/", "%") and right == 0:
            raise MiniError(at(expr.pos, "division by zero"))
        return apply_binary(expr.op, left, right)



def lookup_value(name: str, scopes: List[Dict[str, int]]) -> int:
    for scope in reversed(scopes):
        if name in scope:
            return scope[name]
    raise AssertionError(f"unbound {name}")

