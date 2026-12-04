from typing import List
from nodes import KEYWORDS, MiniError, TWO_CHAR_SYMBOLS, Token, at


ONE_CHAR_SYMBOLS = "+-*/%(){},;=<>!?:"



def is_digit(ch: str) -> bool:
    return ch.isascii() and ch.isdigit()



def is_name_start(ch: str) -> bool:
    return ch == "_" or (ch.isascii() and ch.isalpha())



def is_name_char(ch: str) -> bool:
    return is_name_start(ch) or is_digit(ch)



def tokenize(source: str) -> List[Token]:
    tokens = []
    line, col = 1, 1
    i = 0
    while i < len(source):
        ch = source[i]
        start = (line, col)
        if ch == "\n":
            line, col = line + 1, 1
            i += 1
        elif ch in " \t":
            col += 1
            i += 1
        elif ch == "#":
            while i < len(source) and source[i] != "\n":
                i += 1
                col += 1
        elif is_digit(ch):
            j = i
            while j < len(source) and is_digit(source[j]):
                j += 1
            tokens.append(Token("number", source[i:j], start))
            col += j - i
            i = j
        elif is_name_start(ch):
            j = i
            while j < len(source) and is_name_char(source[j]):
                j += 1
            word = source[i:j]
            tokens.append(Token("keyword" if word in KEYWORDS else "name", word, start))
            col += j - i
            i = j
        elif source[i:i + 2] in TWO_CHAR_SYMBOLS:
            tokens.append(Token("symbol", source[i:i + 2], start))
            col += 2
            i += 2
        elif ch in ONE_CHAR_SYMBOLS:
            tokens.append(Token("symbol", ch, start))
            col += 1
            i += 1
        else:
            raise MiniError(at(start, f"unexpected character {ch}"))
    return tokens

