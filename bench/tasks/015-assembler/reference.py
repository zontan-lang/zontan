WHITESPACE = " \t"
REGISTERS = ("r0", "r1", "r2", "r3")
HEX_DIGITS = "0123456789abcdefABCDEF"
STACK_LIMIT = 16
STEP_LIMIT = 10000

SIGNATURES = {
    "nop": "", "halt": "", "ret": "",
    "mov": "RV", "add": "RV", "adc": "RV", "sub": "RV", "cmp": "RV", "and": "RV", "or": "RV", "xor": "RV",
    "ld": "RM", "st": "MR",
    "inc": "R", "dec": "R", "shl": "R", "shr": "R", "push": "R", "pop": "R",
    "jmp": "L", "jz": "L", "jnz": "L", "jc": "L", "jnc": "L", "jn": "L", "call": "L",
    "out": "V",
}
ALLOWED = {"R": ("reg",), "V": ("reg", "num", "name"), "M": ("mem",), "L": ("name",), "B": ("num",)}


class LineError(Exception):
    def __init__(self, kind):
        self.kind = kind


def is_label_name(text):
    if text == "" or text.lower() in REGISTERS:
        return False
    if not (text[0] == "_" or (text[0].isascii() and text[0].isalpha())):
        return False
    return all(c == "_" or (c.isascii() and c.isalnum()) for c in text)


def parse_number(text):
    if len(text) == 3 and text[0] == "'" and text[2] == "'" and 32 <= ord(text[1]) <= 126:
        return ord(text[1])
    if text.startswith("0x") and len(text) > 2 and all(c in HEX_DIGITS for c in text[2:]):
        return int(text[2:], 16)
    digits = text[1:] if text.startswith("-") else text
    if digits != "" and all(c in "0123456789" for c in digits):
        return int(text)
    return None


def classify(text):
    if text.lower() in REGISTERS:
        return ("reg", int(text[1]))
    number = parse_number(text)
    if number is not None:
        return ("num", number)
    if is_label_name(text):
        return ("name", text)
    if len(text) >= 2 and text[0] == "[" and text[-1] == "]":
        inner = text[1:-1].strip(WHITESPACE)
        if inner.lower() in REGISTERS:
            return ("mem", ("reg", int(inner[1])))
        number = parse_number(inner)
        if number is not None:
            return ("mem", ("num", number))
        if is_label_name(inner):
            return ("mem", ("name", inner))
    raise LineError("syntax")


def in_range(operand):
    kind, value = operand
    if kind == "num":
        return -128 <= value <= 255
    if kind == "mem" and value[0] == "num":
        return 0 <= value[1] <= 255
    return True


def split_line(text):
    text = text.split(";", 1)[0].strip(WHITESPACE)
    if text.count(":") > 1:
        raise LineError("syntax")
    if ":" in text:
        label, statement = text.split(":")
        label = label.strip(WHITESPACE)
        if not is_label_name(label):
            raise LineError("syntax")
        return label, statement.strip(WHITESPACE)
    return None, text


def split_statement(statement):
    cut = next((i for i, c in enumerate(statement) if c in WHITESPACE), len(statement))
    rest = statement[cut:].strip(WHITESPACE)
    pieces = [] if rest == "" else [piece.strip(WHITESPACE) for piece in rest.split(",")]
    return statement[:cut].lower(), pieces


class Line:
    def __init__(self, number):
        self.number = number
        self.label = None
        self.mnemonic = None
        self.pieces = []
        self.operands = []
        self.error = None
        self.address = 0


def check_operands(line):
    if line.mnemonic != ".byte" and line.mnemonic not in SIGNATURES:
        raise LineError("mnemonic")
    if any(piece == "" for piece in line.pieces):
        raise LineError("syntax")
    if line.mnemonic == ".byte":
        signature = "B" * max(1, len(line.pieces))
    else:
        signature = SIGNATURES[line.mnemonic]
    if len(line.pieces) != len(signature):
        raise LineError("operand")
    for piece, slot in zip(line.pieces, signature):
        operand = classify(piece)
        if operand[0] not in ALLOWED[slot]:
            raise LineError("operand")
        if not in_range(operand):
            raise LineError("range")
        line.operands.append(operand)
    if line.mnemonic == ".byte" and line.address + len(line.pieces) > 256:
        raise LineError("range")


def read_lines(source):
    lines = []
    defined = set()
    for number, text in enumerate(source.split("\n"), 1):
        line = Line(number)
        lines.append(line)
        try:
            label, statement = split_line(text)
        except LineError as error:
            line.error = error.kind
            continue
        if label is not None and label in defined:
            line.error = "label"
        elif label is not None:
            defined.add(label)
            line.label = label
        if statement != "":
            line.mnemonic, line.pieces = split_statement(statement)
    return lines


def assign_places(lines):
    labels = {}
    pending = []
    index = 0
    address = 0
    for line in lines:
        if line.label is not None:
            pending.append(line.label)
        if line.mnemonic is None:
            continue
        line.address = address
        for label in pending:
            labels[label] = ("data", address) if line.mnemonic == ".byte" else ("code", index)
        pending = []
        if line.mnemonic == ".byte":
            address += len(line.pieces)
        else:
            index += 1
    for label in pending:
        labels[label] = ("code", index)
    return labels


def resolve(line, labels):
    slots = "B" * len(line.operands) if line.mnemonic == ".byte" else SIGNATURES[line.mnemonic]
    resolved = []
    for (kind, value), slot in zip(line.operands, slots):
        if kind == "name" or (kind == "mem" and value[0] == "name"):
            name = value if kind == "name" else value[1]
            wanted = "code" if slot == "L" else "data"
            place = labels.get(name)
            if place is None or place[0] != wanted:
                raise LineError("label")
            if kind == "name":
                resolved.append(("num", place[1]))
            else:
                resolved.append(("mem", ("num", place[1])))
        else:
            resolved.append((kind, value))
    line.operands = resolved


def assemble(source):
    lines = read_lines(source)
    labels = assign_places(lines)
    for line in lines:
        if line.error is not None or line.mnemonic is None:
            continue
        try:
            check_operands(line)
        except LineError as error:
            line.error = error.kind
    for line in lines:
        if line.error is not None or line.mnemonic is None:
            continue
        try:
            resolve(line, labels)
        except LineError as error:
            line.error = error.kind
    failed = [line for line in lines if line.error is not None]
    if failed:
        return None, None, f"error {failed[0].number}: {failed[0].error}"
    memory = [0] * 256
    program = []
    for line in lines:
        if line.mnemonic == ".byte":
            for offset, (_, value) in enumerate(line.operands):
                memory[line.address + offset] = value % 256
        elif line.mnemonic is not None:
            program.append(line)
    return program, memory, None


class Machine:
    def __init__(self, memory):
        self.regs = [0, 0, 0, 0]
        self.memory = memory
        self.z = False
        self.c = False
        self.n = False
        self.stack = []
        self.output = []

    def value(self, operand):
        kind, value = operand
        return self.regs[value] if kind == "reg" else value % 256

    def address(self, operand):
        return self.value(operand[1])

    def set_result(self, full):
        result = full % 256
        self.z = result == 0
        self.n = result >= 128
        return result


class StackError(Exception):
    pass


def step(m, line, pc):
    op = line.mnemonic
    args = line.operands
    if op == "halt":
        return None
    if op == "nop":
        return pc + 1
    if op == "mov":
        m.regs[args[0][1]] = m.value(args[1])
        return pc + 1
    if op == "ld":
        m.regs[args[0][1]] = m.memory[m.address(args[1])]
        return pc + 1
    if op == "st":
        m.memory[m.address(args[0])] = m.regs[args[1][1]]
        return pc + 1
    if op in ("add", "adc", "sub", "cmp", "and", "or", "xor"):
        a = m.regs[args[0][1]]
        b = m.value(args[1])
        if op in ("add", "adc"):
            full = a + b + (1 if op == "adc" and m.c else 0)
            m.c = full > 255
        elif op in ("sub", "cmp"):
            full = a - b
            m.c = a < b
        else:
            full = a & b if op == "and" else a | b if op == "or" else a ^ b
            m.c = False
        result = m.set_result(full)
        if op != "cmp":
            m.regs[args[0][1]] = result
        return pc + 1
    if op in ("inc", "dec", "shl", "shr"):
        r = args[0][1]
        a = m.regs[r]
        if op == "inc":
            full = a + 1
        elif op == "dec":
            full = a - 1
        elif op == "shl":
            m.c = a >= 128
            full = a * 2
        else:
            m.c = a % 2 == 1
            full = a // 2
        m.regs[r] = m.set_result(full)
        return pc + 1
    if op in ("push", "call"):
        if len(m.stack) == STACK_LIMIT:
            raise StackError()
        if op == "push":
            m.stack.append(m.regs[args[0][1]])
            return pc + 1
        m.stack.append(pc + 1)
        return args[0][1]
    if op in ("pop", "ret"):
        if not m.stack:
            raise StackError()
        top = m.stack.pop()
        if op == "ret":
            return top
        m.regs[args[0][1]] = top
        return pc + 1
    if op == "out":
        m.output.append(str(m.value(args[0])))
        return pc + 1
    taken = {"jmp": True, "jz": m.z, "jnz": not m.z, "jc": m.c, "jnc": not m.c, "jn": m.n}[op]
    return args[0][1] if taken else pc + 1


def run(source: str) -> list:
    program, memory, error = assemble(source)
    if error is not None:
        return [error]
    m = Machine(memory)
    pc = 0
    steps = 0
    while pc is not None and pc < len(program):
        line = program[pc]
        if steps == STEP_LIMIT:
            return m.output + [f"error {line.number}: limit"]
        steps += 1
        try:
            pc = step(m, line, pc)
        except StackError:
            return m.output + [f"error {line.number}: stack"]
    return m.output
