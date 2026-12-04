from typing import Optional

MAX_WHOLE_DIGITS = 15


class MoneyError(Exception):
    def __init__(self, kind: str, char: Optional[str] = None):
        super().__init__(kind, char)
        self.kind = kind
        self.char = char


def parse_cents(input: str) -> int:
    trimmed = input.strip()
    negative = trimmed.startswith("-")
    body = trimmed[1:] if negative else trimmed
    if body == "":
        raise MoneyError("empty")
    seen_dot = False
    for ch in body:
        if ch == "." and not seen_dot:
            seen_dot = True
        elif not ("0" <= ch <= "9"):
            raise MoneyError("invalid_char", ch)
    whole, _, fraction = body.partition(".")
    if whole == "" or (seen_dot and fraction == ""):
        raise MoneyError("invalid_format")
    if len(fraction) > 2:
        raise MoneyError("too_many_decimals")
    if len(whole) > MAX_WHOLE_DIGITS:
        raise MoneyError("overflow")
    cents = int(whole + fraction.ljust(2, "0"))
    return -cents if negative else cents
