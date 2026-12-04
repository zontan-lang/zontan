from typing import List, Optional, Tuple
from arith import apply_binary, apply_builtin, apply_unary
from nodes import Assign, BUILTINS, Binary, Call, CallStmt, Cond, Expr, FnDecl, If, Let, Num, Pos, Print, Program, Return, Stmt, Unary, While
from walk import program_exprs


def is_number(expr: Expr, value: Optional[int] = None) -> bool:
    return isinstance(expr, Num) and (value is None or expr.value == value)



def may_have_effects(expr: Expr) -> bool:
    if isinstance(expr, Call):
        return expr.name not in BUILTINS or any(may_have_effects(arg) for arg in expr.args)
    if isinstance(expr, Unary):
        return may_have_effects(expr.operand)
    if isinstance(expr, Binary):
        if expr.op in ("/", "%") and not (is_number(expr.right) and expr.right.value != 0):
            return True
        return may_have_effects(expr.left) or may_have_effects(expr.right)
    if isinstance(expr, Cond):
        return may_have_effects(expr.condition) or may_have_effects(expr.then) or may_have_effects(expr.otherwise)
    return False



def simplify(op: str, left: Expr, right: Expr, pos: Pos) -> Expr:
    if op == "+" and is_number(right, 0):
        return left
    if op == "+" and is_number(left, 0):
        return right
    if op == "-" and is_number(right, 0):
        return left
    if op == "*" and is_number(right, 1):
        return left
    if op == "*" and is_number(left, 1):
        return right
    if op == "*" and is_number(right, 0) and not may_have_effects(left):
        return Num(0)
    if op == "*" and is_number(left, 0) and not may_have_effects(right):
        return Num(0)
    if op == "/" and is_number(right, 1):
        return left
    if op == "%" and is_number(right, 1) and not may_have_effects(left):
        return Num(0)
    return Binary(op, left, right, pos)



def fold(expr: Expr, warnings: list) -> Expr:
    if isinstance(expr, Unary):
        operand = fold(expr.operand, warnings)
        if isinstance(operand, Num):
            return Num(apply_unary(expr.op, operand.value))
        return Unary(expr.op, operand)
    if isinstance(expr, Binary):
        left = fold(expr.left, warnings)
        right = fold(expr.right, warnings)
        divides_by_zero = expr.op in ("/", "%") and is_number(right, 0)
        if isinstance(left, Num) and isinstance(right, Num) and not divides_by_zero:
            return Num(apply_binary(expr.op, left.value, right.value))
        if expr.op == "&&" and is_number(left, 0):
            return Num(0)
        if expr.op == "||" and isinstance(left, Num) and left.value != 0:
            return Num(1)
        return simplify(expr.op, left, right, expr.pos)
    if isinstance(expr, Call):
        args = [fold(arg, warnings) for arg in expr.args]
        if expr.name in BUILTINS and all(isinstance(arg, Num) for arg in args):
            return Num(apply_builtin(expr.name, [arg.value for arg in args]))
        return Call(expr.name, args, expr.pos)
    if isinstance(expr, Cond):
        condition = fold(expr.condition, warnings)
        if isinstance(condition, Num):
            warnings.append((expr.pos, "constant condition"))
            return fold(expr.then if condition.value != 0 else expr.otherwise, warnings)
        return Cond(condition, fold(expr.then, warnings), fold(expr.otherwise, warnings), expr.pos)
    return expr



class Optimizer:
    def __init__(self):
        self.warnings: List[Tuple[Pos, str]] = []

    def fold_condition(self, condition: Expr, pos: Pos) -> Expr:
        folded = fold(condition, self.warnings)
        if isinstance(folded, Num):
            self.warnings.append((pos, "constant condition"))
        return folded

    def block(self, statements: list) -> list:
        return [self.statement(statement) for statement in statements]

    def statement(self, statement: Stmt) -> Stmt:
        if isinstance(statement, Let):
            return Let(statement.name, fold(statement.value, self.warnings), statement.pos, statement.name_pos)
        if isinstance(statement, Assign):
            return Assign(statement.name, fold(statement.value, self.warnings), statement.pos)
        if isinstance(statement, Print):
            return Print(fold(statement.value, self.warnings), statement.pos)
        if isinstance(statement, Return):
            return Return(fold(statement.value, self.warnings), statement.pos)
        if isinstance(statement, CallStmt):
            return CallStmt(fold(statement.call, self.warnings), statement.pos)
        if isinstance(statement, If):
            condition = self.fold_condition(statement.condition, statement.pos)
            else_body = None if statement.else_body is None else self.block(statement.else_body)
            return If(condition, self.block(statement.then_body), else_body, statement.pos)
        condition = self.fold_condition(statement.condition, statement.pos)
        return While(condition, self.block(statement.body), statement.pos)

    def program(self, program: Program) -> Program:
        items = []
        for item in program.items:
            if isinstance(item, FnDecl):
                items.append(FnDecl(item.name, item.params, self.block(item.body), item.pos))
            else:
                items.append(self.statement(item))
        return Program(items)



def zero_divisions(expr: Expr, warnings: list):
    if isinstance(expr, Unary):
        zero_divisions(expr.operand, warnings)
    elif isinstance(expr, Binary):
        if expr.op in ("/", "%") and is_number(expr.right, 0):
            warnings.append((expr.pos, "division by zero"))
        zero_divisions(expr.left, warnings)
        zero_divisions(expr.right, warnings)
    elif isinstance(expr, Call):
        for arg in expr.args:
            zero_divisions(arg, warnings)
    elif isinstance(expr, Cond):
        zero_divisions(expr.condition, warnings)
        zero_divisions(expr.then, warnings)
        zero_divisions(expr.otherwise, warnings)



def division_warnings(program: Program) -> List[Tuple[Pos, str]]:
    warnings: List[Tuple[Pos, str]] = []
    for expr in program_exprs(program):
        zero_divisions(expr, warnings)
    return warnings

