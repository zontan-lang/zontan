from typing import List, Optional
from lexer import tokenize
from nodes import Assign, Binary, Call, CallStmt, Cond, Expr, FnDecl, If, LOWEST_BINARY_LEVEL, Let, MiniError, Num, PRECEDENCE, Param, Print, Program, Return, Stmt, Token, UNARY_LEVEL, Unary, Var, While, at


class Parser:
    def __init__(self, tokens: List[Token]):
        self.tokens = tokens
        self.at = 0

    def peek(self, offset: int = 0) -> Optional[Token]:
        index = self.at + offset
        return self.tokens[index] if index < len(self.tokens) else None

    def next(self) -> Token:
        token = self.peek()
        if token is None:
            raise MiniError("unexpected end")
        self.at += 1
        return token

    def fail(self, token: Token):
        raise MiniError(at(token.pos, "unexpected token"))

    def is_symbol(self, text: str, offset: int = 0) -> bool:
        token = self.peek(offset)
        return token is not None and token.kind == "symbol" and token.text == text

    def is_keyword(self, text: str) -> bool:
        token = self.peek()
        return token is not None and token.kind == "keyword" and token.text == text

    def expect_symbol(self, text: str) -> Token:
        token = self.next()
        if token.kind != "symbol" or token.text != text:
            self.fail(token)
        return token

    def expect_name(self) -> Token:
        token = self.next()
        if token.kind != "name":
            self.fail(token)
        return token

    def program(self) -> Program:
        items = []
        while self.peek() is not None:
            if self.is_keyword("fn"):
                items.append(self.function())
            else:
                items.append(self.statement())
        return Program(items)

    def function(self) -> FnDecl:
        self.next()
        name = self.expect_name()
        self.expect_symbol("(")
        params = []
        if self.is_symbol(")"):
            self.next()
        else:
            while True:
                param = self.expect_name()
                params.append(Param(param.text, param.pos))
                token = self.next()
                if token.kind == "symbol" and token.text == ")":
                    break
                if token.kind != "symbol" or token.text != ",":
                    self.fail(token)
        body = self.block()
        return FnDecl(name.text, params, body, name.pos)

    def block(self) -> list:
        self.expect_symbol("{")
        statements = []
        while not self.is_symbol("}"):
            statements.append(self.statement())
        self.next()
        return statements

    def statement(self) -> Stmt:
        token = self.next()
        if token.kind == "keyword":
            if token.text == "let":
                name = self.expect_name()
                self.expect_symbol("=")
                value = self.expr()
                self.expect_symbol(";")
                return Let(name.text, value, token.pos, name.pos)
            if token.text == "print":
                value = self.expr()
                self.expect_symbol(";")
                return Print(value, token.pos)
            if token.text == "return":
                value = self.expr()
                self.expect_symbol(";")
                return Return(value, token.pos)
            if token.text == "if":
                return self.if_statement(token)
            if token.text == "while":
                condition = self.expr()
                body = self.block()
                return While(condition, body, token.pos)
            self.fail(token)
        if token.kind == "name":
            if self.is_symbol("="):
                self.next()
                value = self.expr()
                self.expect_symbol(";")
                return Assign(token.text, value, token.pos)
            if self.is_symbol("("):
                call = self.call(token)
                self.expect_symbol(";")
                return CallStmt(call, token.pos)
            self.fail(self.next())
        self.fail(token)

    def if_statement(self, keyword: Token) -> If:
        condition = self.expr()
        then_body = self.block()
        else_body = None
        if self.is_keyword("else"):
            self.next()
            if self.is_keyword("if"):
                else_body = [self.if_statement(self.next())]
            else:
                else_body = self.block()
        return If(condition, then_body, else_body, keyword.pos)

    def expr(self) -> Expr:
        condition = self.binary(LOWEST_BINARY_LEVEL)
        if not self.is_symbol("?"):
            return condition
        pos = self.next().pos
        then = self.expr()
        self.expect_symbol(":")
        otherwise = self.expr()
        return Cond(condition, then, otherwise, pos)

    def binary(self, level: int) -> Expr:
        if level == UNARY_LEVEL:
            return self.unary()
        left = self.binary(level + 1)
        while True:
            token = self.peek()
            if token is None or token.kind != "symbol" or PRECEDENCE.get(token.text) != level:
                return left
            self.next()
            right = self.binary(level + 1)
            left = Binary(token.text, left, right, token.pos)

    def unary(self) -> Expr:
        if self.is_symbol("-") or self.is_symbol("!"):
            op = self.next().text
            return Unary(op, self.unary())
        return self.primary()

    def primary(self) -> Expr:
        token = self.next()
        if token.kind == "number":
            return Num(int(token.text))
        if token.kind == "name":
            if self.is_symbol("("):
                return self.call(token)
            return Var(token.text, token.pos)
        if token.kind == "symbol" and token.text == "(":
            inner = self.expr()
            self.expect_symbol(")")
            return inner
        self.fail(token)

    def call(self, name: Token) -> Call:
        self.expect_symbol("(")
        args = []
        if self.is_symbol(")"):
            self.next()
            return Call(name.text, args, name.pos)
        while True:
            args.append(self.expr())
            token = self.next()
            if token.kind == "symbol" and token.text == ")":
                return Call(name.text, args, name.pos)
            if token.kind != "symbol" or token.text != ",":
                self.fail(token)



def parse(source: str) -> Program:
    return Parser(tokenize(source)).program()

