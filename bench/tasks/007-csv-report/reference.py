import re

AMOUNT = re.compile(r"-?[0-9]+")


class CsvError(Exception):
    pass


class UnterminatedQuote(CsvError):
    def __init__(self, line: int):
        super().__init__(line)
        self.line = line


class BadQuote(CsvError):
    def __init__(self, line: int, col: int):
        super().__init__(line, col)
        self.line = line
        self.col = col


class ReportError(Exception):
    pass


class MissingColumn(ReportError):
    def __init__(self, name: str):
        super().__init__(name)
        self.name = name


class RaggedRow(ReportError):
    def __init__(self, row: int):
        super().__init__(row)
        self.row = row


class BadAmount(ReportError):
    def __init__(self, row: int, text: str):
        super().__init__(row, text)
        self.row = row
        self.text = text


def parse_csv(text: str) -> list:
    records, record, field = [], [], []
    at_field_start = True
    line, col, i = 1, 1, 0
    while i < len(text):
        ch = text[i]
        if at_field_start and ch == '"':
            open_line = line
            i += 1
            col += 1
            while True:
                if i >= len(text):
                    raise UnterminatedQuote(open_line)
                inner = text[i]
                if inner == '"' and text[i + 1:i + 2] == '"':
                    field.append('"')
                    i += 2
                    col += 2
                elif inner == '"':
                    i += 1
                    col += 1
                    break
                else:
                    field.append(inner)
                    i += 1
                    if inner == "\n":
                        line += 1
                        col = 1
                    else:
                        col += 1
            if i < len(text) and text[i] not in ",\n":
                raise BadQuote(line, col)
            at_field_start = False
        elif ch == '"':
            raise BadQuote(line, col)
        elif ch == ",":
            record.append("".join(field))
            field = []
            at_field_start = True
            i += 1
            col += 1
        elif ch == "\n":
            record.append("".join(field))
            records.append(record)
            record, field = [], []
            at_field_start = True
            i += 1
            line += 1
            col = 1
        else:
            field.append(ch)
            at_field_start = False
            i += 1
            col += 1
    if text and not text.endswith("\n"):
        record.append("".join(field))
        records.append(record)
    return records


def summarize(text: str) -> list:
    records = parse_csv(text)
    header = records[0] if records else []
    if "region" not in header:
        raise MissingColumn("region")
    if "amount" not in header:
        raise MissingColumn("amount")
    region_at = header.index("region")
    amount_at = header.index("amount")
    totals = {}
    for row, fields in enumerate(records[1:], start=2):
        if len(fields) != len(header):
            raise RaggedRow(row)
        amount_text = fields[amount_at]
        if not AMOUNT.fullmatch(amount_text):
            raise BadAmount(row, amount_text)
        rows, total = totals.get(fields[region_at], (0, 0))
        totals[fields[region_at]] = (rows + 1, total + int(amount_text))
    ordered = sorted(totals.items(), key=lambda item: (-item[1][1], item[0]))
    return [(region, rows, total) for region, (rows, total) in ordered]
