from dataclasses import dataclass
from typing import List, Optional, Tuple


Pos = Tuple[int, int]



KEYWORDS = ("let", "print", "if", "else", "while", "fn", "return")



TWO_CHAR_SYMBOLS = ("==", "!=", "<=", ">=", "&&", "||")



BUILTINS = {"min": 2, "max": 2, "abs": 1}



PRECEDENCE = {
    "||": 1,
    "&&": 2,
    "==": 3,
    "!=": 3,
    "<": 4,
    "<=": 4,
    ">": 4,
    ">=": 4,
    "+": 5,
    "-": 5,
    "*": 6,
    "/": 6,
    "%": 6,
}



CONDITIONAL_LEVEL = 0



LOWEST_BINARY_LEVEL = 1



UNARY_LEVEL = 7



ATOM_LEVEL = 8



SAME_OPERAND_OPS = ("-", "/", "%", "==", "!=", "<", "<=", ">", ">=", "&&", "||")



@dataclass
class Token:
    kind: str
    text: str
    pos: Pos



@dataclass
class Num:
    value: int



@dataclass
class Var:
    name: str
    pos: Pos



@dataclass
class Unary:
    op: str
    operand: "Expr"



@dataclass
class Binary:
    op: str
    left: "Expr"
    right: "Expr"
    pos: Pos



@dataclass
class Call:
    name: str
    args: List["Expr"]
    pos: Pos



@dataclass
class Cond:
    condition: "Expr"
    then: "Expr"
    otherwise: "Expr"
    pos: Pos



Expr = object



@dataclass
class Let:
    name: str
    value: Expr
    pos: Pos
    name_pos: Pos



@dataclass
class Assign:
    name: str
    value: Expr
    pos: Pos



@dataclass
class Print:
    value: Expr
    pos: Pos



@dataclass
class CallStmt:
    call: Call
    pos: Pos



@dataclass
class Return:
    value: Expr
    pos: Pos



@dataclass
class If:
    condition: Expr
    then_body: list
    else_body: Optional[list]
    pos: Pos



@dataclass
class While:
    condition: Expr
    body: list
    pos: Pos



Stmt = object



@dataclass
class Param:
    name: str
    pos: Pos



@dataclass
class FnDecl:
    name: str
    params: List[Param]
    body: list
    pos: Pos



@dataclass
class Program:
    items: list

    def functions(self) -> List[FnDecl]:
        return [item for item in self.items if isinstance(item, FnDecl)]

    def top_level(self) -> list:
        return [item for item in self.items if not isinstance(item, FnDecl)]



class MiniError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message



def at(pos: Pos, message: str) -> str:
    return f"{pos[0]}:{pos[1]} {message}"



def sorted_messages(problems: List[Tuple[Pos, str]]) -> List[str]:
    return [at(pos, message) for pos, message in sorted(problems)]

