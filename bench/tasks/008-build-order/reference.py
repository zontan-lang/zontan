NAME_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789_-")


class BuildError(Exception):
    pass


class BadLine(BuildError):
    def __init__(self, line: int):
        super().__init__(line)
        self.line = line


class DuplicateTarget(BuildError):
    def __init__(self, name: str, line: int):
        super().__init__(name, line)
        self.name = name
        self.line = line


class UnknownDependency(BuildError):
    def __init__(self, target: str, dependency: str):
        super().__init__(target, dependency)
        self.target = target
        self.dependency = dependency


class Cycle(BuildError):
    def __init__(self, names: list):
        super().__init__(names)
        self.names = names


class UnknownTarget(BuildError):
    def __init__(self, name: str):
        super().__init__(name)
        self.name = name


def is_name(name):
    return name != "" and set(name) <= NAME_CHARS


def parse_rules(text):
    rules = {}
    for line_number, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if line == "" or line.startswith("#"):
            continue
        target, has_colon, rest = line.partition(":")
        target = target.strip()
        deps = list(dict.fromkeys(piece for piece in rest.split(" ") if piece))
        if not has_colon or not is_name(target) or not all(is_name(dep) for dep in deps):
            raise BadLine(line_number)
        if target in rules:
            raise DuplicateTarget(target, line_number)
        rules[target] = deps
    for target, deps in rules.items():
        for dep in deps:
            if dep not in rules:
                raise UnknownDependency(target, dep)
    return rules


def order_rules(rules):
    built = []
    remaining = dict(rules)
    while remaining:
        ready = sorted(target for target, deps in remaining.items() if all(dep in built for dep in deps))
        if not ready:
            raise Cycle(sorted(remaining))
        built.append(ready[0])
        del remaining[ready[0]]
    return built


def build_order(text: str) -> list:
    return order_rules(parse_rules(text))


def affected(text: str, changed: list) -> list:
    rules = parse_rules(text)
    order = order_rules(rules)
    for name in changed:
        if name not in rules:
            raise UnknownTarget(name)
    hit = set()
    for target in order:
        if target in changed or any(dep in hit for dep in rules[target]):
            hit.add(target)
    return [target for target in order if target in hit]
